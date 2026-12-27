#!/usr/bin/env python3
"""Alarm and trend monitor for one ELFO satellite.

  python3 ops/alarm_monitor.py                 # watch satellite A1 through Yamcs, advise only
  python3 ops/alarm_monitor.py --auto          # also run the recommended procedures
  python3 ops/alarm_monitor.py --backend direct  # without Yamcs (listens on the TM port itself)

Every alarm and advisory is appended to logs/alarm_log_<sat>.csv.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from db import elfo_db as db                # noqa: E402
from ops.backend import connect              # noqa: E402
from ops.monitor import Monitor              # noqa: E402


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--sat', default='A1', choices=sorted(db.SATELLITES))
    p.add_argument('--backend', default='yamcs', choices=['yamcs', 'direct'])
    p.add_argument('--url', default='localhost:8090')
    p.add_argument('--auto', action='store_true', help='run recommended procedures automatically')
    a = p.parse_args()
    b = connect(a.backend, a.sat, a.url)
    log = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'logs', f'alarm_log_{a.sat}.csv')
    print(f'monitoring {a.sat} via {a.backend} ({"automatic response" if a.auto else "advisory only"}), log: {os.path.normpath(log)}')
    m = Monitor(b, auto=a.auto, csv_path=log).start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        m.stop()
        b.close()


if __name__ == '__main__':
    main()
