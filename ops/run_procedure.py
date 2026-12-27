#!/usr/bin/env python3
"""Execute one flight operations procedure against a satellite.

  python3 ops/run_procedure.py FCP-001                 # through Yamcs, satellite A1
  python3 ops/run_procedure.py CRP-002 --sat A1 --backend direct
  python3 ops/run_procedure.py --list
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from db import elfo_db as db                       # noqa: E402
from ops.backend import connect                     # noqa: E402
from ops.fop import PROCEDURES, ProcedureRunner     # noqa: E402


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('procedure', nargs='?', choices=sorted(PROCEDURES))
    p.add_argument('--sat', default='A1', choices=sorted(db.SATELLITES))
    p.add_argument('--backend', default='yamcs', choices=['yamcs', 'direct'])
    p.add_argument('--url', default='localhost:8090')
    p.add_argument('--list', action='store_true')
    a = p.parse_args()
    if a.list or not a.procedure:
        for k, v in PROCEDURES.items():
            print(f'{k}  {v.title:36s} {v.trigger}')
        return
    b = connect(a.backend, a.sat, a.url)
    if a.backend == 'direct':
        import time
        time.sleep(2.5)                                  # collect a few telemetry packets first
    ok = ProcedureRunner(b).run(a.procedure)
    b.close()
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
