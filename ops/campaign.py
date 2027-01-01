#!/usr/bin/env python3
"""Simulation campaign for the ELFO flight control team.

Each scenario resets the simulator to a known state, injects a failure (or runs a routine
operation), lets the monitor detect it and the procedures respond, and checks pass/fail criteria.
The result is a Markdown report with detection and recovery times on mission time.

  python3 ops/campaign.py                       # all scenarios through Yamcs, satellite A1
  python3 ops/campaign.py --only SC-03 SC-05    # selected scenarios
  python3 ops/campaign.py --backend direct      # without Yamcs
  python3 ops/campaign.py --speed 120           # faster (default x60: 1 min wall = 1 h mission)

The simulator must be running (python3 sim/elfo_sim.py --sat A1).

A scenario passes only if, besides its success conditions (held for `hold_h` mission hours):
  needs      every listed procedure ran to completion at least once, and no procedure was aborted
  all_go     no check of the operator's procedure was NO-GO, not even a "warn only" one
  no_alarm   none of these parameters raised a limit alarm
  seen       each of these conditions was true at some time (the event under test did happen)
  never      none of these conditions was true at any time
"""
import argparse
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from db import elfo_db as db                       # noqa: E402
from ops.backend import connect                     # noqa: E402
from ops.fop import ProcedureRunner, evaluate, mnemonics   # noqa: E402
from ops.monitor import Monitor, mtime              # noqa: E402
from sim.simctl import send as simctl               # noqa: E402

ALL_WHEELS = 'max(abs(RW1_SPEED), abs(RW2_SPEED), abs(RW3_SPEED), abs(RW4_SPEED))'
SCENARIOS = [
    dict(id='SC-01', title='Relay service activation (routine)', start_day=95, state={'mode': 'NOMINAL'},
         action='FCP-001', needs=['FCP-001'], all_go=True, success=["SC_MODE == 'RELAY'", "PAYLOAD_SERVICE != 'OFF'"],
         never=["SC_MODE == 'SAFE'"], timeout_h=3,
         goal='Operator-initiated FCP-001 takes the satellite from NOMINAL to RELAY with all checks GO.'),
    dict(id='SC-02', title='Momentum build-up (predictive unloading)', start_day=30,
         state={'rw_speed': [4300, -900, 1200, -600]},
         needs=['FCP-002'], no_alarm=['RW1_SPEED', 'RW2_SPEED', 'RW3_SPEED', 'RW4_SPEED'],
         success=[f'{ALL_WHEELS} < 2000', 'H_TOTAL < 1', "UNLOAD_ACTIVE == 'NO'"], never=["SC_MODE == 'SAFE'"], timeout_h=10,
         goal='The trend monitor predicts RW1 reaching 4500 rpm and unloads (FCP-002) before the limit alarm.'),
    dict(id='SC-03', title='Battery heater nominal line failure', start_day=30, inject='battery_heater_fail',
         needs=['CRP-002'], success=["HTR_BATT_LINE == 'REDUNDANT'", 'T_BATT >= 8'], never=["SC_MODE == 'SAFE'"], timeout_h=14,
         goal='"Heater ON but battery cooling" is detected and CRP-002 switches to the redundant line.'),
    dict(id='SC-04', title='Solar array string loss (3 of 10)', start_day=95, inject='sa_string_loss',
         needs=['CRP-003'], success=['S_BAND_PWR <= 7', "SC_MODE == 'RELAY'", 'SA_POWER - LOAD_POWER > 0'],
         never=["SC_MODE == 'SAFE'"], timeout_h=8,
         goal='CRP-003 sheds S-band power so the array again covers the load in sunlight, without losing the relay.'),
    dict(id='SC-05', title='Payload radiator degradation', start_day=30, inject='payload_radiator_degraded',
         needs=['CRP-004'], success=['T_PAYLOAD < 45', "SC_MODE == 'RELAY'"], never=["FDIR_EVENT == 'PAYLOAD_TEMP'"], timeout_h=10,
         goal='CRP-004 reduces dissipation before the on-board FDIR switches the payload off at 60 degC.'),
    dict(id='SC-06', title='Reaction wheel 3 bearing friction', start_day=95, inject='rw3_friction',
         needs=['CRP-005'], success=['RW_ENABLED == 11', 'POINT_ERR < 0.1', "SC_MODE == 'RELAY'"],
         never=["SC_MODE == 'SAFE'"], timeout_h=12,
         goal='The rising RW3 current is caught and CRP-005 isolates the wheel before the pointing FDIR trips.'),
    dict(id='SC-07', title='Unattended wheel failure, safe mode recovery', start_day=95, inject='rw3_friction',
         gate="SC_MODE == 'SAFE'", needs=['CRP-001', 'CRP-005'], seen=["FDIR_EVENT == 'POINTING'"],
         success=["SC_MODE == 'RELAY'", "FDIR_EVENT == 'NONE'", 'RW_ENABLED == 11'],
         timeout_h=20, speed_factor=2,
         goal='No ground response until the on-board FDIR enters SAFE; CRP-001 then isolates RW3 and restores the relay.'),
    dict(id='SC-08', title='Earth eclipse pass (325 min, special operations)', start_day=313.0,
         observe_h=11, never=["SC_MODE == 'SAFE'", 'BATT_SOC < 40'], seen=['EARTH_SHADOW == 1'],
         success=["SC_MODE == 'RELAY'", "PAYLOAD_SERVICE == 'FULL'", 'S_BAND_PWR == 15', 'EARTH_SHADOW == 0', 'SA_POWER - LOAD_POWER > 0'],
         track=['BATT_SOC', 'T_BATT', 'T_PAYLOAD', 'EARTH_SHADOW'],
         goal='The longest shadow of the year passes in reduced service with the battery above 40 % and no FDIR, '
              'and full service returns after it.'),
    dict(id='SC-09', title='Battery cell short (8S to 7S)', start_day=95, inject='battery_cell_short',
         needs=['CRP-003'], success=['BATT_CELLS_OK == 7', 'S_BAND_PWR <= 7', "SC_MODE == 'RELAY'", 'BATT_VOLT > 27'],
         never=["SC_MODE == 'SAFE'"], timeout_h=8,
         goal='CRP-003 reduces the load on the weakened battery and the relay service continues.'),
    dict(id='SC-10', title='Unattended payload over-temperature', start_day=30, inject='payload_radiator_degraded',
         gate="FDIR_EVENT != 'NONE'", needs=['CRP-001', 'CRP-004', 'FCP-003'], seen=["FDIR_EVENT == 'PAYLOAD_TEMP'"],
         success=["SC_MODE == 'RELAY'", "FDIR_EVENT == 'NONE'", 'T_PAYLOAD < 45'], hold_h=6, timeout_h=20,
         goal='No ground response until the on-board FDIR switches the relay off at 60 degC; CRP-001 then restores it at '
              'reduced power, and with the radiator still degraded the payload stays cool.'),
]
TRACK = ['BATT_SOC', 'T_BATT', 'T_PAYLOAD', 'POINT_ERR']
HOLD_H = 1.0          # mission hours the pass criteria must hold continuously
STALL_S = 600         # wall-clock seconds without telemetry before a scenario is given up


def run_scenario(b, sc, speed, log):
    log(f'\n=== {sc["id"]} {sc["title"]}')
    simctl(b.sat, {'op': 'speed', 'value': speed * sc.get('speed_factor', 1)})
    r = simctl(b.sat, {'op': 'reset', 'start_day': sc['start_day'], 'state': sc.get('state', {})})
    if not r.get('ok'):
        raise RuntimeError(r)
    t_lo = sc['start_day'] * 86400
    end_wait = time.monotonic() + 60
    while time.monotonic() < end_wait:                       # wait for telemetry of the new run
        t = b.mission_time()
        if t is not None and t_lo <= t < t_lo + 6 * 3600:
            break
        time.sleep(0.5)
    else:
        raise RuntimeError('no telemetry after reset - is the link up?')
    time.sleep(3)
    lines = []

    def slog(line):
        lines.append(line)
        log(line)
    mon = Monitor(b, auto=True, log=slog, auto_gate=sc.get('gate'), stall_s=STALL_S).start()
    t0 = b.mission_time()
    inject_t = None
    action_done = False
    extremes = {}
    track = sc.get('track', TRACK)
    result, reason, success_t = 'FAIL', 'timeout', None
    met_since = None
    hold_h = sc.get('hold_h', HOLD_H)
    seen = set()
    nogo = 0
    last_tm = (t0, time.monotonic())
    deadline = t0 + sc.get('observe_h', sc.get('timeout_h', 8)) * 3600
    names = sorted({n for e in sc.get('success', []) + sc.get('never', []) + sc.get('seen', []) for n in mnemonics(e)} | set(track))
    while True:
        time.sleep(1.0)
        now = b.mission_time()
        v = b.values(names)
        if now != last_tm[0]:
            last_tm = (now, time.monotonic())
        elif time.monotonic() - last_tm[1] > STALL_S:
            reason = 'telemetry stopped'
            break
        seen |= {e for e in sc.get('seen', []) if evaluate(e, v)}
        for k in track:
            if isinstance(v.get(k), (int, float)):
                lo, hi = extremes.get(k, (v[k], v[k]))
                extremes[k] = (min(lo, v[k]), max(hi, v[k]))
        if sc.get('inject') and inject_t is None and now >= t0 + 0.5 * 3600:
            inject_t = now
            slog(f'{time.strftime("%H:%M:%S")} [{mtime(now)}] INJECT    {sc["inject"]}')
            simctl(b.sat, {'op': 'inject', 'fault': sc['inject']})
        if sc.get('action') and not action_done and now >= t0 + 0.2 * 3600:
            action_done = True
            slog(f'{time.strftime("%H:%M:%S")} [{mtime(now)}] OPERATOR  runs {sc["action"]}')
            with mon.busy:                                    # no automatic response meanwhile
                runner = ProcedureRunner(b, log=lambda line: slog('          ' + line), stall_s=STALL_S)
                ok = runner.run(sc['action'])
                nogo = runner.nogo
            mon.proc_results.append((now, b.mission_time(), sc['action'], ok, 'operator'))
        bad = [f'forbidden condition: {e}' for e in sc.get('never', []) if evaluate(e, v)]
        bad += [f'limit alarm on {e[2]}' for e in list(mon.events)
                if e[1] == 'ALARM' and e[3] != 'normal' and e[2] in sc.get('no_alarm', [])]
        bad += [f'{p[2]} aborted' for p in mon.proc_results if not p[3]]
        if sc.get('all_go') and nogo:
            bad.append(f'{nogo} check(s) NO-GO')
        if bad:
            result, reason = 'FAIL', bad[0]
            break
        missing = [f'{p} did not run' for p in sc.get('needs', []) if p not in completed(lines)] \
            + [f'{e} was not seen' for e in sc.get('seen', []) if e not in seen]
        if not sc.get('observe_h') and not missing and not mon.busy.locked() \
                and all(evaluate(e, v) for e in sc['success']):
            met_since = met_since if met_since is not None else now
            if now - met_since >= hold_h * 3600:           # criteria must hold, not just touch
                result, reason, success_t = 'PASS', f'all success criteria met and held {hold_h:g} h', met_since
                break
        else:
            met_since = None
        if now >= deadline:
            if sc.get('observe_h'):
                missing += [f'{e} not met at the end' for e in sc['success'] if not evaluate(e, v)]
                result, reason = ('FAIL', missing[0]) if missing else ('PASS', 'event seen, end state met after the observation window')
                success_t = None if missing else now
            elif missing:
                reason = f'timeout: {missing[0]}'
            break
    while mon.busy.locked():
        time.sleep(0.5)
    mon.stop()
    ref = inject_t if inject_t is not None else t0
    first = next(((e[0] - ref) / 3600 for e in mon.events if e[0] is not None and e[0] >= ref and e[3] != 'normal'), None)
    first_ev = next((e for e in mon.events if e[0] is not None and e[0] >= ref and e[3] != 'normal'), None)
    first_alarm = next(((e[0] - ref) / 3600 for e in mon.events if e[1] == 'ALARM' and e[3] != 'normal'
                        and e[0] is not None and e[0] >= ref), None)
    res = dict(sc=sc, result=result, reason=reason, t0=t0, inject_t=inject_t,
               detect_h=first, first_event=first_ev, first_alarm_h=first_alarm,
               recover_h=(success_t - ref) / 3600 if success_t else None,
               procs=list(mon.proc_results), events=list(mon.events), extremes=extremes, log=lines)
    log(f'--- {sc["id"]}: {result} ({reason})')
    return res


def completed(lines):
    """Procedures that ran to completion, including the ones called by other procedures."""
    return {line.split('<<< ')[1].split()[0] for line in lines if '<<< ' in line and ' completed' in line}


def report(results, path, backend, speed):
    out = ['# ELFO simulation campaign report', '',
           f'Satellite {backend.sat}, backend `{backend.name}`, simulator speed x{speed:g}, '
           f'run {datetime.now().strftime("%Y-%m-%d %H:%M")}. Times are mission (on-board) time.', '',
           '| ID | Scenario | Result | Detection | First limit alarm | Response | Recovered |',
           '|---|---|---|---|---|---|---|']

    def h(x):
        return f'+{x:.2f} h' if x is not None else '-'
    for r in results:
        sc = r['sc']
        fe = r['first_event']
        det = f'{h(r["detect_h"])} ({fe[1].lower()} {fe[2]})' if fe else '-'
        procs = ', '.join(f'{p[2]} ({"ok" if p[3] else "aborted"})' for p in r['procs']) or '-'
        out.append(f'| {sc["id"]} | {sc["title"]} | **{r["result"]}** | {det} | {h(r["first_alarm_h"])} | {procs} | '
                   f'{h(r["recover_h"])} |')
    out += ['', 'Detection is counted from the fault injection (or the scenario start). An advisory is the trend '
            'monitor warning before a database limit is crossed.']
    for r in results:
        sc = r['sc']
        out += ['', f'## {sc["id"]} {sc["title"]}', '', f'**Objective.** {sc["goal"]}', '',
                f'**Set-up.** Start {mtime(sc["start_day"] * 86400)}'
                + (f', initial state {sc["state"]}' if sc.get('state') else '')
                + (f', fault `{sc["inject"]}` injected 30 min after start' if sc.get('inject') else '')
                + (f', ground response only when `{sc["gate"]}`' if sc.get('gate') else '') + '.', '',
                f'**Pass criteria.** ' + '; '.join(f'`{e}`' for e in sc.get('success', []))
                + (f' (held {sc.get("hold_h", HOLD_H):g} h)' if not sc.get('observe_h') else ' (at the end)')
                + ''.join(f' — {text}: ' + ', '.join(f'`{e}`' for e in sc[key]) for key, text in
                          (('seen', 'must occur'), ('never', 'never'), ('no_alarm', 'no limit alarm on'),
                           ('needs', 'must complete')) if sc.get(key))
                + ' — no procedure aborted' + (', all checks GO' if sc.get('all_go') else '') + '.', '',
                f'**Result: {r["result"]}** — {r["reason"]}.', '']
        if r['extremes']:
            out.append('Range during the run: ' + ', '.join(f'{k} {lo:.2f} .. {hi:.2f}' for k, (lo, hi) in r['extremes'].items()) + '.')
            out.append('')
        out += ['```'] + r['log'] + ['```']
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write('\n'.join(out) + '\n')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--sat', default='A1', choices=sorted(db.SATELLITES))
    p.add_argument('--backend', default='yamcs', choices=['yamcs', 'direct'])
    p.add_argument('--url', default='localhost:8090')
    p.add_argument('--speed', type=float, default=60)
    p.add_argument('--only', nargs='*')
    a = p.parse_args()
    b = connect(a.backend, a.sat, a.url)
    chosen = [s for s in SCENARIOS if not a.only or s['id'] in a.only]
    results = []
    try:
        for sc in chosen:
            results.append(run_scenario(b, sc, a.speed, print))
    finally:
        if results:
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'reports',
                                f'campaign_{a.sat}_{datetime.now().strftime("%Y%m%d_%H%M")}.md')
            report(results, path, b, a.speed)
            print(f'\nreport: {os.path.normpath(path)}')
            for r in results:
                print(f'  {r["sc"]["id"]}  {r["result"]:4s}  {r["sc"]["title"]}')
        simctl(a.sat, {'op': 'speed', 'value': a.speed})
        b.close()


if __name__ == '__main__':
    main()
