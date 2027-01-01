#!/usr/bin/env python3
"""Fast offline tests (no Yamcs, no network): python3 tests/run_tests.py"""
import concurrent.futures
import math
import os
import re
import struct
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
from db import elfo_db as db                              # noqa: E402
from sim.physics import Orbit, norm, sub                  # noqa: E402
from sim.spacecraft import Spacecraft, MODES, wheel_momentum   # noqa: E402
from sim.codec import TcError, decode_tc, encode_tc       # noqa: E402
from ops.backend import DirectBackend, LevelTracker, limit_level   # noqa: E402
from ops import fop, monitor                              # noqa: E402

TESTS = {}


def test(fn):
    TESTS[fn.__name__] = fn
    return fn


def run_one(name):
    try:
        TESTS[name]()
        return None
    except Exception as e:  # noqa: BLE001 - a crash is a failure too
        return f'{type(e).__name__}: {e}'


def sunlit_orbit(**over):
    """Initial geometry of A1 without shadow; attributes can be overridden."""
    orb = Orbit(9765.396, .6383, 54.33, 0.0, 0.0)
    orb.moon_shadow = orb.earth_shadow = 0.0
    for k, v in over.items():
        setattr(orb, k, v)
    return orb


@test
def propagator_matches_team_simcpp():
    ref = [list(map(float, l.split())) for l in open(os.path.join(ROOT, 'tests', 'ref_simcpp_A1.txt')) if l[0] != '#']
    orb = Orbit(9765.396, .6383, 54.33, 0.0, 0.0, step=60)
    for row in ref:
        orb.advance(row[0] - orb.t)
        d = norm(sub(orb.x, tuple(row[1:4])))
        assert d < 1e-3, f'day {row[0] / 86400:.0f}: {d:.4f} km from sim.cpp'


@test
def xtce_consistent_with_simulator():
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'xtce_check.py')], capture_output=True, text=True)
    assert r.returncode == 0 and 'consistency: OK' in r.stdout, r.stdout[-500:] + r.stderr[-2000:]


def fly(start_day, hours, fault=None, over=None, cmds=()):
    o, s = db.ORBIT, db.SATELLITES['A1']
    orb = Orbit(o['a'] + s['da'], o['e'], o['i'], s['raan'], s['M'], t_start=start_day * 86400)
    sc = Spacecraft('A1')
    sc.reset(**(over or {}))
    t0, first, items = orb.t, {}, {p['name']: p for _, p in db.all_parameters()}
    while orb.t < t0 + hours * 3600:
        h = (orb.t - t0) / 3600
        if fault and h >= 0.5 and fault not in sc.faults:
            sc.inject(fault)
        for th, name, args in cmds:
            if abs(h - th) < 1e-9:
                c = db.command(name)
                sc.execute(c['opcode'], {k: (db.label_to_value(next(a for a in c['args'] if a['name'] == k), v)
                                             if isinstance(v, str) else v) for k, v in args.items()}, 1, orb.t)
        orb.advance(30)
        orb.update_geometry()
        sc.step(30, orb)
        tm = sc.telemetry(orb, orb.t)
        for pkt, vals in tm.items():
            for k, v in vals.items():
                labels = db.enum_of(items[k])
                lvl = limit_level(items[k], labels[v] if labels else v)
                if lvl:
                    first.setdefault((k, lvl), h)
    return sc, first


@test
def nominal_relay_has_no_alarms_for_two_days():
    sc, first = fly(95, 48)
    assert not first, f'unexpected alarms: {first}'
    assert MODES[sc.mode] == 'RELAY'


@test
def earth_eclipse_survived_in_reduced_service():
    sc, first = fly(313.0, 11)                                # the 325-min shadow lasts from +3.8 h to +9.2 h
    assert sc.soc > 0.4 and sc.links['status'] != 0
    assert MODES[sc.mode] == 'RELAY' and sc.fdir_safe_cnt == 0
    assert set(first) <= {('LINK_STATUS', 'warning')}, first


@test
def fault_signatures():
    expect = {
        'battery_heater_fail': (('T_BATT', 'warning'), 4, 8),
        'battery_cell_short': (('BATT_CELLS_OK', 'critical'), 0.5, 0.6),
        'rw3_friction': (('RW3_CURR', 'warning'), 4, 8),
        'sa_string_loss': (('SA_STRINGS_OK', 'critical'), 0.5, 0.6),
        'payload_radiator_degraded': (('T_PAYLOAD', 'warning'), 1, 3),
    }
    for fault, (key, lo, hi) in expect.items():
        start = 30 if fault in ('battery_heater_fail', 'payload_radiator_degraded') else 95
        _, first = fly(start, hi + 0.5, fault)
        assert key in first and lo <= first[key] <= hi, f'{fault}: {key} at {first.get(key)} h, expected {lo}-{hi} h'


@test
def recovery_commands_work():
    sc, _ = fly(30, 30, 'battery_heater_fail', cmds=[(7.0, 'SELECT_HEATER_LINE', {'ZONE': 'BATTERY', 'LINE': 'REDUNDANT'})])
    assert sc.batt.T > 8, sc.batt.T
    sc, _ = fly(95, 36, 'sa_string_loss', cmds=[(4.0, 'SET_S_BAND_POWER', {'POWER': 7})])
    assert sc.soc > 0.95, sc.soc


@test
def onboard_command_interlocks():
    sc = Spacecraft('A1')
    sc.reset(mode='SAFE')
    assert sc.execute(2, {'MODE': 2}, 1, 0)[1] == 5, 'SAFE -> RELAY must be refused'
    sc.reset(mode='NOMINAL')
    sc.fdir_event = 3
    assert sc.execute(2, {'MODE': 2}, 2, 0)[1] == 3, 'RELAY with latched FDIR must be refused'
    sc.reset()
    sc.execute(6, {'WHEEL': 1, 'STATE': 0}, 3, 0)
    assert sc.execute(6, {'WHEEL': 2, 'STATE': 0}, 4, 0)[0] == 3, 'fewer than 3 wheels must be refused'


@test
def simulator_start_epoch_matches_team_simcpp():
    # the simulator pre-propagates to its start day; that must give the same trajectory as sim.cpp
    ref = {int(float(l.split()[0])): tuple(map(float, l.split()[1:4]))
           for l in open(os.path.join(ROOT, 'tests', 'ref_simcpp_A1.txt')) if l[0] != '#'}
    o, s = db.ORBIT, db.SATELLITES['A1']
    orb = Orbit(o['a'] + s['da'], o['e'], o['i'], s['raan'], s['M'], t_start=30 * 86400)
    d = norm(sub(orb.x, ref[30 * 86400]))
    assert d < 1e-3, f'{d:.4f} km from sim.cpp at the start epoch'


@test
def wheel_unload_completion_and_busy():
    sc = Spacecraft('A1')
    sc.reset()
    orb = Orbit(9765.396, .6383, 54.33, 0.0, 0.0)
    orb.update_geometry()
    assert sc.execute(5, {'DURATION': 120}, 10, 0) == (1, 0)
    assert sc.execute(5, {'DURATION': 120}, 11, 0) == (3, 8), 'second unload while busy must be refused'
    for _ in range(3):
        sc.step(60, orb)
    sc.execute(1, {}, 12, 0)                                  # handled in the cycle in which the unloading ends
    acks = []
    for _ in range(5):
        tm = sc.telemetry(orb, 0)['HK_SYSTEM']
        acks.append((tm['LAST_TC_SEQ'], tm['LAST_TC_STATUS']))
    assert acks == [(10, 1), (11, 3), (10, 2), (12, 2), (12, 2)], f'every acknowledgement must reach telemetry: {acks}'


@test
def undervoltage_fdir_reachable_with_shorted_cell():
    sc = Spacecraft('A1')
    sc.reset(soc=17)
    sc.inject('battery_cell_short')
    orb = Orbit(9765.396, .6383, 54.33, 0.0, 0.0)
    orb.update_geometry()
    orb.moon_shadow = 1.0                                     # discharging in shadow
    sc.step(60, orb)
    assert sc.fdir_event == 5, (sc.fdir_event, sc.batt_v)


@test
def propulsion_heater_cycles_in_sunlight():
    sc = Spacecraft('A1')
    sc.reset()
    orb = Orbit(9765.396, .6383, 54.33, 0.0, 0.0)
    orb.update_geometry()
    orb.moon_shadow = orb.earth_shadow = 0.0
    states = []
    for _ in range(48 * 60):
        sc.step(60, orb)
        states.append(sc.prop.out)
    assert 0 < sum(states) < len(states) and any(a and not b for a, b in zip(states, states[1:])), \
        'heater never switches off in sunlight'


@test
def displays_match_database():
    import json
    import xml.etree.ElementTree as ET
    d = os.path.join(ROOT, 'yamcs', 'src', 'main', 'yamcs', 'displays')
    known = {db.qualified(p['name']) for _, p in db.all_parameters()}
    root = ET.parse(os.path.join(d, 'ELFO_Overview.opi')).getroot()
    pvs = {e.text for e in root.iter() if e.tag.endswith('pv_name') or (e.tag.startswith('trace_') and e.tag.endswith('_y_pv'))}
    pvs.discard(None)
    assert pvs <= known, f'display refers to unknown parameters: {sorted(pvs - known)}'
    shown = {db.qualified(p['name']) for pkt in db.PACKETS for p in pkt['params'] if p['name'] != 'OBT'}
    assert shown <= pvs, f'parameters missing from the overview (rerun tools/gen_displays.py): {sorted(shown - pvs)}'
    # The Yamcs renderer has no default for these; one missing property leaves the whole display blank.
    required = {'auto_size', 'font', 'format_type', 'horizontal_alignment', 'precision', 'precision_from_pv',
                'rotation_angle', 'vertical_alignment', 'wrap_words'}
    for w in root.iter('widget'):
        if w.findtext('widget_type') == 'Text Update':
            missing = required - {c.tag for c in w}
            assert not missing, f'{w.findtext("pv_name")}: missing {sorted(missing)}'
    table = json.load(open(os.path.join(d, 'ELFO_Monitored.par')))['parameters']
    assert set(table) <= known


@test
def procedures_reference_valid_database_items():
    params = {p['name'] for _, p in db.all_parameters()}

    def walk(steps):
        for s in steps:
            expr = getattr(s, 'expr', None)
            if expr:
                bare = re.sub(r"'[^']*'|\"[^\"]*\"", '', expr)          # ignore enumeration labels
                for n in fop.NAME.findall(bare):
                    assert n in params or n in fop.SAFE_FUNCS, f'unknown mnemonic {n} in {expr!r}'
            if isinstance(s, fop.Send):
                c = db.command(s.command)
                for a in c['args']:
                    v = s.args[a['name']]
                    if isinstance(v, str):
                        db.label_to_value(a, v)
                    else:
                        assert a['range'][0] <= v <= a['range'][1], (s.command, a['name'], v)
            if isinstance(s, fop.Call):
                assert s.proc in fop.PROCEDURES
            if isinstance(s, fop.If):
                walk(s.then)
                walk(s.otherwise)
    for p in fop.PROCEDURES.values():
        walk(p.steps)


@test
def trend_prediction():
    from ops.monitor import Monitor

    class Stub:
        def mission_time(self):
            return 0
    m = Monitor(Stub())

    def predict(name, f, side, warn, t_end=4000):
        m.hist[name].clear()
        for t in range(0, t_end + 1, 60):
            m.hist[name].append((t, f(t)))
        return m.predict(name, f(t_end), side, warn, t_end)[0]
    assert predict('T_PAYLOAD', lambda t: 24 - 17 * math.exp(-t / 3600), 'high', (-10, 45)) is None
    h = predict('T_PAYLOAD', lambda t: 68 - 44 * math.exp(-t / 6667), 'high', (-10, 45), 3000)
    assert h is not None and abs(h - 0.368) < 0.1, h
    h = predict('RW1_SPEED', lambda t: 4300 + 35 * t / 3600, 'both', (-4500, 4500))
    assert abs(h - 4.603) < 0.01, h


@test
def unpowered_payload_raises_no_false_temperature_alarm():
    sc, orb = Spacecraft('A1'), sunlit_orbit()
    sc.reset(mode='NOMINAL')
    for _ in range(24 * 60):
        sc.step(60, orb)
        assert limit_level(db.packet('HK_THERMAL')['params'][3], sc.payload.T) is None, sc.payload.T
    off = -20 + 10 / 6                                       # 10 W of electronics over 6 W/K, heater off
    assert off < sc.payload.T < -5, sc.payload.T


@test
def models_do_not_depend_on_the_step():
    speeds, trips = [], []
    for dt in (1, 10, 60):
        sc, orb = Spacecraft('A1'), sunlit_orbit()
        sc.reset(rw_speed=[4300, -900, 1200, -600])
        sc.execute(5, {'DURATION': 10}, 1, 0)
        for _ in range(60 // dt):
            sc.step(dt, orb)
        speeds.append(sc.rw_speed[0])
    assert max(speeds) - min(speeds) < 2, f'10 s of unloading: {speeds}'
    for dt in (1, 10, 60):
        sc, orb, t = Spacecraft('A1'), sunlit_orbit(), 0
        sc.inject('rw3_friction')
        while sc.mode != 0 and t < 16 * 3600:
            sc.step(dt, orb)
            t += dt
        trips.append(round(t / 3600, 2))
    assert max(trips) < 13 and max(trips) - min(trips) < 1, f'pointing FDIR after {trips} h'


@test
def wheel_momentum_is_conserved():
    size = lambda v: math.sqrt(sum(c * c for c in v))                            # noqa: E731
    sc, dark = Spacecraft('A1'), sunlit_orbit(moon_shadow=1.0)
    sc.reset(rw_speed=[3000, -2000, 3000, -3000])
    h0 = wheel_momentum(sc.rw_speed)
    sc.execute(6, {'WHEEL': 3, 'STATE': 0}, 1, 0)
    for _ in range(180):
        sc.step(60, dark)
    assert size([a - b for a, b in zip(h0, wheel_momentum(sc.rw_speed))]) < 1e-9, 'no external torque, no change'
    for speeds in ([300, 200, 250, 150], [4300, -900, 1200, -600]):
        sc.reset(rw_speed=speeds)
        h0, m0 = size(wheel_momentum(sc.rw_speed)), sc.prop_mass
        sc.execute(5, {'DURATION': 120}, 2, 0)
        for _ in range(3):
            sc.step(60, dark)
        h1 = size(wheel_momentum(sc.rw_speed))
        assert h1 < 1e-9, f'unloading {speeds} leaves {h1} N m s'
        assert abs((m0 - sc.prop_mass) * 0.5 * 9.80665 * 220 - h0) < 1e-6 * h0, 'propellant must match the momentum removed'


@test
def malformed_telecommands_are_rejected():
    sc = Spacecraft('A1')
    for opcode, args in ((2, {'MODE': 7}), (2, {}), (3, {'ZONE': 5, 'STATE': 0}), (3, {'ZONE': 0, 'STATE': 9}),
                         (5, {'DURATION': 9}), (6, {'WHEEL': 0, 'STATE': 1}), (7, {'POWER': 16})):
        assert sc.execute(opcode, args, 1, 0) == (3, 2), (opcode, args)
    assert sc.execute(99, {}, 1, 0) == (3, 1)
    good = encode_tc('SET_MODE', {'MODE': 'NOMINAL'}, 7)
    assert decode_tc(good) == (2, {'MODE': 1}, 7)
    for bad in (b'', good[:5], good[:7], good + b'\0', good[:4] + b'\0\0' + good[6:],
                good[:4] + struct.pack('>H', 0) + good[6:7]):
        try:
            decode_tc(bad)
        except TcError:
            continue
        raise AssertionError(f'accepted {bad.hex()}')


@test
def alarms_have_hysteresis():
    tr, got = LevelTracker(), []
    tr.callbacks.append(lambda *e: got.append(e[1]))
    for v in (5.2, 4.98, 5.03, 4.97, 5.1, 4.99, 5.4, 5.6, 5.7):
        tr.update([('T_BATT', limit_level(db.packet('HK_THERMAL')['params'][1], v), v)])
    assert got == ['warning', 'normal'], got
    got.clear()
    for lvl in ('warning', None, 'warning', 'warning', 'warning', None, 'warning', None, None, None):
        tr.update([('LINK_STATUS', lvl, lvl)])
    assert got == ['warning', 'normal'], got


@test
def stale_acknowledgement_does_not_verify_a_lost_command():
    b = DirectBackend.__new__(DirectBackend)
    b.lock, b.cmd_lock, b.encode_tc, b.tc_addr = threading.Lock(), threading.Lock(), encode_tc, None
    b.tx, b.seq = SimpleNamespace(sendto=lambda *a: None), 41
    b.latest = {'LAST_TC_SEQ': 42, 'LAST_TC_STATUS': 'COMPLETED', 'LAST_TC_REASON': 'OK'}
    assert b.command('NO_OP', timeout=0.5)[0] is False


class GroundStub:
    """Telemetry source for the monitor: a dictionary of values."""
    quiet = dict(SC_MODE='RELAY', PAYLOAD_SERVICE='FULL', FDIR_EVENT='NONE', SA_POWER=700., LOAD_POWER=500., BATT_SOC=95., MOON_SHADOW=0.,
                 EARTH_SHADOW=0., T_BATT=10., HTR_BATT_STATE='OFF', HTR_BATT_LINE='NOMINAL', T_PAYLOAD=22., POINT_ERR=.02,
                 RW_ENABLED=15, RW1_SPEED=1500, RW2_SPEED=-900, RW3_SPEED=1200, RW4_SPEED=-600,
                 RW1_CURR=.2, RW2_CURR=.2, RW3_CURR=.2, RW4_CURR=.2)

    def __init__(self):
        self.v = {}

    def set(self, t, **over):
        self.v = {**self.quiet, 'OBT': t, **over}

    def mission_time(self):
        return self.v.get('OBT')

    def values(self, names):
        return {n: self.v.get(n) for n in names}


@test
def trend_rules_work_at_every_speed_and_after_a_reset():
    def fired(mon, b, t0, step, hours):
        n = len(mon.events)
        for t in range(t0, t0 + int(hours * 3600), step):
            h = (t - t0) / 3600
            b.set(t, RW3_CURR=.2 + .12 * h, RW1_SPEED=4300 + 35 * h)
            mon.poll()
        return {e[2] for e in mon.events[n:]}
    want = {'PREDICT_RW1_SPEED', 'RW3_CURRENT_RISE'}
    for step in (1, 60, 240):
        b = GroundStub()
        mon = monitor.Monitor(b, log=lambda *_: None)
        assert fired(mon, b, 95 * 86400, step, 2) == want, f'step {step} s'
    assert fired(mon, b, 30 * 86400, 60, 2) == want, 'after a reset to an earlier day'


@test
def warming_up_after_an_eclipse_is_no_over_temperature():
    b = GroundStub()
    mon = monitor.Monitor(b, log=lambda *_: None)
    for t in range(0, 6 * 3600, 60):
        lit = max(0, t - 2 * 3600)                            # shadow until +2 h, then back to 24 degC
        b.set(t, EARTH_SHADOW=float(t < 7200), PAYLOAD_SERVICE='REDUCED' if t < 7200 else 'FULL',
              T_PAYLOAD=24 - 36 * math.exp(-lit / 3333))
        mon.poll()
    assert not [e for e in mon.events if 'T_PAYLOAD' in e[2]], mon.events


@test
def alarm_during_a_procedure_is_answered_afterwards():
    ran = []

    class Runner:
        STALL_S = 1

        def __init__(self, *a, **k):
            pass

        def run(self, proc):
            ran.append(proc)
            time.sleep(0.2)
            return True
    monitor.ProcedureRunner = Runner
    b = GroundStub()
    b.set(1000)
    mon = monitor.Monitor(b, auto=True, log=lambda *_: None)
    mon.on_alarm('SA_STRINGS_OK', 'critical', 7, False)        # starts CRP-003
    mon.on_alarm('RW1_SPEED', 'warning', 4501, False)          # must wait
    mon.on_alarm('T_BATT', 'warning', 4.9, False)              # waits, but is gone before its turn
    mon.on_alarm('T_BATT', 'normal', 6.0, True)
    mon.on_alarm('SC_MODE', 'critical', 'SAFE', False)         # most severe: next in line
    for _ in range(4):
        time.sleep(0.4)
        mon.released -= 10                                     # skip the settling time
        mon.dispatch()
    assert ran == ['CRP-003', 'CRP-001', 'FCP-002'], ran


@test
def prediction_survives_rounding_level_slopes():
    mon = monitor.Monitor(GroundStub())
    step = 0.030000000000001137                                # thermistor quantisation around a steady value
    for k in range(2 ** 15):
        h = mon.hist['T_PAYLOAD']
        h.clear()
        for j in range(15):
            h.append((j * 240, 24.0811729 + step * (k >> j & 1)))
        mon.predict('T_PAYLOAD', h[-1][1], 'high', (-20, 45), 14 * 240)


class VirtualGround:
    """Runs a procedure against the spacecraft model on a virtual clock (speed = simulated s per wall s)."""

    def __init__(self, sc, speed, orb=None):
        self.sc, self.speed, self.orb = sc, speed, orb or sunlit_orbit()
        self.wall, self.t, self.link, self.labels = 0.0, 86400.0, True, {p['name']: db.enum_of(p) for _, p in db.all_parameters()}
        fop.time = SimpleNamespace(monotonic=lambda: self.wall, sleep=self.sleep, strftime=time.strftime)
        self.sleep(1)

    def sleep(self, seconds):
        self.wall += seconds
        left = seconds * self.speed
        while left > 1e-9:
            dt = min(60, left)
            self.sc.step(dt, self.orb)
            self.t += dt
            left -= dt
        if self.link:
            tm = {k: v for pkt in self.sc.telemetry(self.orb, self.t).values() for k, v in pkt.items()}
            self.tm = {k: self.labels[k][v] if self.labels[k] else v for k, v in tm.items()}

    def values(self, names):
        return {n: self.tm.get(n) for n in names}

    def mission_time(self):
        return self.tm['OBT']

    def command(self, name, args=None, timeout=60):
        cmd = db.command(name)
        raw = {a['name']: db.label_to_value(a, args[a['name']]) if isinstance(args[a['name']], str) else args[a['name']]
               for a in cmd['args']}
        status, reason = self.sc.execute(cmd['opcode'], raw, 1, self.t)
        self.sleep(1)
        while status == 1 and self.sc.unload_left > 0:
            self.sleep(1)
        return status != 3, db.ENUMS['TC_REASON'][reason]

    def run(self, proc):
        runner = fop.ProcedureRunner(self, log=lambda *_: None, stall_s=100)
        return runner.run(proc), '\n'.join(runner.record[-12:])


def relay_after_recovery(sc, speed=60, orb=None, settle_h=12):
    g = VirtualGround(sc, speed, orb)
    while not sc.fdir_event:
        g.sleep(1)
    event = db.ENUMS['FDIR_EVENT'][sc.fdir_event]
    ok, tail = g.run('CRP-001')
    assert ok, f'{event}:\n{tail}'
    g.sleep(settle_h * 3600 / speed)
    assert MODES[sc.mode] == 'RELAY' and sc.fdir_event == 0, f'{event}: {MODES[sc.mode]}, FDIR {sc.fdir_event}'
    return event


@test
def recovery_from_payload_over_temperature_is_stable():
    sc = Spacecraft('A1')
    sc.inject('payload_radiator_degraded')
    assert relay_after_recovery(sc) == 'PAYLOAD_TEMP' and sc.payload.T < 45, sc.payload.T


@test
def recovery_from_undervoltage_recharges_first():
    sc = Spacecraft('A1')
    sc.reset(soc=17)
    sc.inject('battery_cell_short')
    dark = sunlit_orbit(moon_shadow=1.0)
    sc.step(60, dark)
    assert relay_after_recovery(sc) == 'UNDERVOLTAGE' and sc.soc > 0.6 and sc.s_power == 7, (sc.soc, sc.s_power)


@test
def recovery_from_wheel_saturation_keeps_all_wheels():
    sc = Spacecraft('A1')
    sc.reset(rw_speed=[5990, -900, 1200, -600])
    assert relay_after_recovery(sc) == 'POINTING' and sc.rw_enabled == [True] * 4, sc.rw_enabled


@test
def wheel_isolation_takes_the_wheel_with_friction_only():
    sc = Spacecraft('A1')
    sc.reset(rw_speed=[4510, 992, -1208, 432])                # fast but healthy
    g = VirtualGround(sc, 60)
    assert g.run('CRP-005')[0] and sc.rw_enabled == [True] * 4, sc.rw_enabled
    sc.inject('rw3_friction')
    g.sleep(120)                                              # 2 h
    assert g.run('CRP-005')[0] and sc.rw_enabled == [True, True, False, True], sc.rw_enabled


@test
def thermal_recovery_works_in_real_time():
    for speed in (1, 60):
        sc = Spacecraft('A1')
        sc.inject('battery_heater_fail')
        sc.batt.T = 5.0
        ok, tail = VirtualGround(sc, speed).run('CRP-002')    # ends on the first noisy sample at 8 degC
        assert ok and sc.batt.T >= 7.5, f'x{speed}:\n{tail}'


@test
def procedure_gives_up_when_telemetry_stops():
    g = VirtualGround(Spacecraft('A1'), 60)
    g.sleep(1)
    send = g.command

    def command(*a, **k):
        r = send(*a, **k)
        g.link = False                                        # no telemetry after the first command
        return r
    g.command = command
    ok, tail = g.run('CRP-003')
    assert not ok and 'telemetry stopped' in tail, tail


if __name__ == '__main__':
    failures = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        for name, error in zip(TESTS, pool.map(run_one, TESTS)):
            print(f'PASS  {name}' if error is None else f'FAIL  {name}: {error}', flush=True)
            if error is not None:
                failures.append(name)
    print(f'\n{f"all {len(TESTS)} tests passed" if not failures else f"{len(failures)} failed: {failures}"}')
    sys.exit(1 if failures else 0)
