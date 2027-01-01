#!/usr/bin/env python3
"""ELFO relay satellite simulator for Yamcs.

Flies one satellite of the 4-satellite ELFO constellation in real (or accelerated) time and talks
to Yamcs like a real spacecraft through its ground station:

  TM  : CCSDS packets over UDP to Yamcs (6 housekeeping packets, 1 Hz wall-clock)
  TC  : CCSDS packets over UDP from Yamcs, executed on board and acknowledged in HK_SYSTEM
  CTL : JSON over UDP for the simulation officer (fault injection, time control) -> sim/simctl.py

While the Earth is hidden behind the Moon there is no link: no telemetry, telecommands are lost.

Usage:  python3 sim/elfo_sim.py --sat A1 --speed 60 --start-day 95
"""
import argparse
import json
import os
import queue
import socket
import sys
import threading
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from db import elfo_db as db                       # noqa: E402
from sim.physics import Orbit                       # noqa: E402
from sim.spacecraft import Spacecraft, MODES        # noqa: E402
from sim.codec import TcError, TmEncoder, decode_tc # noqa: E402

EPOCH = datetime(2030, 1, 1)
STATUS = db.ENUMS['TC_STATUS']
REASON = db.ENUMS['TC_REASON']
FDIR = db.ENUMS['FDIR_EVENT']


def ts(t):
    return (EPOCH + timedelta(seconds=t)).strftime('%Y-%m-%d %H:%M')


class Simulator:
    def __init__(self, a):
        self.a = a
        self.sat = a.sat
        self.speed = float(a.speed)
        self.enc = TmEncoder()
        self.tc_q = queue.Queue()
        self.ctl_q = queue.Queue()
        self.tm_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.ctl_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.ctl_sock.bind((a.bind, a.ctl_port))
        self.tc_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.tc_sock.bind((a.bind, a.tc_port))
        self.tc_lost = 0
        self.sent = 0
        self.start(a.start_day)

    def log(self, msg):
        print(f'[{self.sat} {ts(self.orb.t) if hasattr(self, "orb") else "----------------"}] {msg}', flush=True)

    def start(self, start_day, **over):
        o, s = db.ORBIT, db.SATELLITES[self.sat]
        sc = Spacecraft(self.sat, seed=self.a.seed)
        sc.reset(**over)                                     # refuses unknown states before anything changes
        print(f'[{self.sat}] building orbit, start day {start_day} ({ts(start_day * 86400)}) ...', flush=True)
        self.orb = Orbit(o['a'] + s['da'], o['e'], o['i'], s['raan'], s['M'], t0=0.0,
                         t_start=start_day * 86400.0, step=self.a.step,
                         log=lambda m: print(f'[{self.sat}] {m}', flush=True))
        self.sc = sc
        self.prev = self.snapshot()

    def snapshot(self):
        return (self.sc.mode, self.sc.fdir_event, self.orb.earth_visible,
                self.orb.moon_shadow > 0, self.orb.earth_shadow > 0, self.sc.unload_left > 0)

    # ------------------------------------------------------------------ network threads
    def rx_tc(self):
        while True:
            data, _ = self.tc_sock.recvfrom(4096)
            self.tc_q.put(data)

    def rx_ctl(self):
        while True:
            data, addr = self.ctl_sock.recvfrom(65536)
            self.ctl_q.put((data, addr))

    # ------------------------------------------------------------------ control (simulation officer)
    def handle_ctl(self, data, addr):
        try:
            msg = json.loads(data.decode())
            op = msg.get('op')
            reply = {'ok': True}
            if op == 'status':
                reply.update(self.status())
            elif op == 'inject':
                self.sc.inject(msg['fault'])
                self.log(f'SIMOPS fault injected: {msg["fault"]} ({self.sc.FAULTS[msg["fault"]]})')
            elif op == 'clear':
                self.sc.clear(msg['fault'])
                self.log(f'SIMOPS fault cleared: {msg["fault"]}')
            elif op == 'speed':
                self.speed = float(msg['value'])
                self.log(f'SIMOPS speed x{self.speed:g}')
            elif op == 'advance':
                hours = float(msg['hours'])
                self.log(f'SIMOPS fast-forward {hours:g} h (no telemetry while advancing)')
                self.run(hours * 3600, send=False)
            elif op == 'reset':
                over = msg.get('state', {})
                self.start(float(msg.get('start_day', self.a.start_day)), **over)
                self.log(f'SIMOPS reset, initial state overrides: {over or "none"}')
            elif op == 'faults':
                reply['available'] = self.sc.FAULTS
            else:
                reply = {'ok': False, 'error': f'unknown op {op!r}'}
        except Exception as e:  # noqa: BLE001 - report anything back to the caller
            reply = {'ok': False, 'error': f'{type(e).__name__}: {e}'}
        self.ctl_sock.sendto(json.dumps(reply).encode(), addr)

    def status(self):
        sc, orb = self.sc, self.orb
        return {'sat': self.sat, 'time': ts(orb.t), 'mission_day': round(orb.t / 86400, 4), 'speed': self.speed,
                'mode': MODES[sc.mode], 'fdir': FDIR[sc.fdir_event], 'soc': round(100 * sc.soc, 1),
                'earth_visible': orb.earth_visible, 'moon_shadow': round(orb.moon_shadow, 3),
                'earth_shadow': round(orb.earth_shadow, 3), 'pole_elev': round(orb.pole_elev, 1),
                'altitude_km': round(orb.altitude), 'faults': sorted(sc.faults), 'tm_sent': self.sent,
                'tc_lost_in_los': self.tc_lost}

    # ------------------------------------------------------------------ telecommands
    def handle_tc(self, data):
        if not self.orb.earth_visible:
            self.tc_lost += 1
            self.log('TC lost: Earth occulted by the Moon (no link)')
            return
        try:
            opcode, args, seq = decode_tc(data)
        except TcError as e:
            self.sc.reject_malformed(e.opcode, e.seq)
            self.log(f'TC rejected at decoding: {e}')
            return
        cmd = next((c for c in db.COMMANDS if c['opcode'] == opcode), None)
        name = cmd['name'] if cmd else f'opcode {opcode}'
        status, reason = self.sc.execute(opcode, args, seq, self.orb.t)
        shown = {}
        for arg in (cmd['args'] if cmd else []):
            labels = db.enum_of(arg)
            v = args.get(arg['name'])
            shown[arg['name']] = labels.get(v, v) if labels else v
        self.log(f'TC {name} {shown} seq={seq} -> {STATUS[status]}' + (f' ({REASON[reason]})' if reason else ''))

    # ------------------------------------------------------------------ simulation
    def run(self, dt, send=True):
        h = min(self.a.step, dt) if dt > 0 else 0
        done = 0.0
        while done < dt - 1e-9:
            hh = min(h, dt - done)
            self.orb.advance(hh)
            self.orb.update_geometry()
            self.sc.step(hh, self.orb)
            done += hh
            self.report_changes()

    def report_changes(self):
        now = self.snapshot()
        mode, fdir, vis, msh, esh, unl = now
        pm, pf, pv, pmsh, pesh, punl = self.prev
        if mode != pm:
            self.log(f'MODE {MODES[pm]} -> {MODES[mode]}')
        if fdir != pf and fdir:
            self.log(f'FDIR event {FDIR[fdir]}')
        if vis != pv:
            self.log('AOS: Earth in view, link restored' if vis else 'LOS: Earth occulted by the Moon')
        if msh != pmsh:
            self.log('Moon shadow entry' if msh else 'Moon shadow exit')
        if esh != pesh:
            self.log('Earth shadow entry' if esh else 'Earth shadow exit')
        if unl != punl:
            self.log('Momentum unloading started' if unl else 'Momentum unloading finished')
        self.prev = now

    def send_tm(self):
        values = self.sc.telemetry(self.orb, self.orb.t)
        for name in ('HK_SYSTEM', 'HK_EPS', 'HK_THERMAL', 'HK_AOCS', 'HK_PAYLOAD', 'HK_ORBIT'):
            pkt = self.enc.encode(name, values[name])
            self.tm_sock.sendto(pkt, (self.a.yamcs_host, self.a.tm_port))
            self.sent += 1
            self.sc.tm_count += 1

    def loop(self):
        threading.Thread(target=self.rx_tc, daemon=True).start()
        threading.Thread(target=self.rx_ctl, daemon=True).start()
        self.log(f'running x{self.speed:g}: TM -> {self.a.yamcs_host}:{self.a.tm_port}, TC <- :{self.a.tc_port}, '
                 f'control <- :{self.a.ctl_port}')
        nxt = time.monotonic()
        last_line = 0.0
        while True:
            while not self.ctl_q.empty():
                self.handle_ctl(*self.ctl_q.get())
            while not self.tc_q.empty():
                self.handle_tc(self.tc_q.get())
            self.run(self.speed)
            if self.orb.earth_visible:
                self.send_tm()
            if not self.a.quiet and time.monotonic() - last_line > 10:
                s = self.status()
                print(f'[{self.sat} {s["time"]}] mode {s["mode"]:7s} SoC {s["soc"]:5.1f}% '
                      f'pole elev {s["pole_elev"]:6.1f} deg  alt {s["altitude_km"]:6d} km  '
                      f'{"LOS " if not s["earth_visible"] else ""}TM sent {s["tm_sent"]}', flush=True)
                last_line = time.monotonic()
            nxt += 1.0
            time.sleep(max(0.0, nxt - time.monotonic()))
            if time.monotonic() - nxt > 5:
                nxt = time.monotonic()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--sat', default='A1', choices=sorted(db.SATELLITES))
    p.add_argument('--speed', type=float, default=60, help='simulated seconds per wall-clock second (default 60)')
    p.add_argument('--start-day', type=float, default=95.0,
                   help='days after 2030-01-01 (default 95: inside a Moon-shadow season)')
    p.add_argument('--step', type=float, default=60.0,
                   help='integration step, s (default 60: the step of the team\'s sim.cpp, so the orbit is identical)')
    p.add_argument('--yamcs-host', default='127.0.0.1')
    p.add_argument('--bind', default='127.0.0.1')
    p.add_argument('--tm-port', type=int)
    p.add_argument('--tc-port', type=int)
    p.add_argument('--ctl-port', type=int)
    p.add_argument('--seed', type=int, default=1)
    p.add_argument('--quiet', action='store_true')
    a = p.parse_args()
    ports = db.SATELLITES[a.sat]
    a.tm_port = a.tm_port or ports['tm_port']
    a.tc_port = a.tc_port or ports['tc_port']
    a.ctl_port = a.ctl_port or ports['ctl_port']
    try:
        Simulator(a).loop()
    except KeyboardInterrupt:
        print()


if __name__ == '__main__':
    main()
