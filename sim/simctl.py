#!/usr/bin/env python3
"""Simulation officer console: talks to a running elfo_sim.py over its control port.

  python3 sim/simctl.py status
  python3 sim/simctl.py faults
  python3 sim/simctl.py inject battery_heater_fail
  python3 sim/simctl.py clear battery_heater_fail
  python3 sim/simctl.py speed 120
  python3 sim/simctl.py advance 6            # fast-forward 6 simulated hours
  python3 sim/simctl.py reset --start-day 313 --state '{"mode": "NOMINAL", "rw_speed": [4400, -900, 1200, -600]}'

Add --sat B1 (etc.) to address another satellite.
"""
import argparse
import json
import os
import socket
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from db import elfo_db as db  # noqa: E402


def send(sat, msg, host='127.0.0.1', timeout=120.0):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    s.sendto(json.dumps(msg).encode(), (host, db.SATELLITES[sat]['ctl_port']))
    data, _ = s.recvfrom(65536)
    return json.loads(data.decode())


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('op', choices=['status', 'faults', 'inject', 'clear', 'speed', 'advance', 'reset'])
    p.add_argument('value', nargs='?')
    p.add_argument('--sat', default='A1', choices=sorted(db.SATELLITES))
    p.add_argument('--start-day', type=float)
    p.add_argument('--state', default='{}', help='JSON initial-state overrides for reset')
    a = p.parse_args()
    msg = {'op': a.op}
    if a.op in ('inject', 'clear'):
        msg['fault'] = a.value
    elif a.op == 'speed':
        msg['value'] = float(a.value)
    elif a.op == 'advance':
        msg['hours'] = float(a.value)
    elif a.op == 'reset':
        msg['state'] = json.loads(a.state)
        if a.start_day is not None:
            msg['start_day'] = a.start_day
    try:
        print(json.dumps(send(a.sat, msg), indent=2))
    except socket.timeout:
        sys.exit(f'no answer from simulator {a.sat} on port {db.SATELLITES[a.sat]["ctl_port"]} - is it running?')


if __name__ == '__main__':
    main()
