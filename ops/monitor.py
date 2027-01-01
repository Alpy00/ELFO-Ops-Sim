"""Automated ground monitoring for one ELFO satellite.

Two layers on top of the limit alarms that Yamcs raises from the mission database:

1. Alarm handling: every alarm is logged with the procedure the database recommends for it.
2. Trend rules, evaluated on mission time (OBT), that warn before a limit is crossed:
     R1 POWER_NEGATIVE   array power below load in full sunlight for 30 min          -> CRP-003
     R2 HEATER_INEFFECTIVE battery heater ON but the battery keeps cooling in sunlight -> CRP-002
     R3 WHEEL_CURRENT_RISE one wheel's current rising faster than 0.05 A/h for 1 h     -> CRP-005
     R4 LIMIT_PREDICTION  linear trend reaches a warning limit within 6 h             -> per-parameter procedure

In automatic mode the monitor also runs the recommended procedure (one at a time, each procedure at
most once per 3 h of mission time for the same trigger). A response that is due while another procedure
runs waits for its turn and is dropped if its cause has gone by then. The campaign runner uses this to measure detection and recovery.
"""
import collections
import csv
from math import exp, log
import os
import sys
import threading
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from db import elfo_db as db                 # noqa: E402
from ops.fop import ProcedureRunner           # noqa: E402

ITEMS = {p['name']: p for _, p in db.all_parameters()}
WATCH = ['OBT', 'SC_MODE', 'FDIR_EVENT', 'SA_POWER', 'LOAD_POWER', 'BATT_SOC', 'MOON_SHADOW', 'EARTH_SHADOW',
         'PAYLOAD_SERVICE',
         'T_BATT', 'HTR_BATT_STATE', 'HTR_BATT_LINE', 'T_PAYLOAD', 'POINT_ERR', 'RW_ENABLED',
         'RW1_SPEED', 'RW2_SPEED', 'RW3_SPEED', 'RW4_SPEED', 'RW1_CURR', 'RW2_CURR', 'RW3_CURR', 'RW4_CURR']
# Parameters with a predictive check and the limit side that matters. Battery temperature is left to
# rule R2: a linear trend inside an eclipse is not a useful prediction.
PREDICT = {'BATT_SOC': 'low', 'T_PAYLOAD': 'high', 'POINT_ERR': 'high',
           'RW1_SPEED': 'both', 'RW2_SPEED': 'both', 'RW3_SPEED': 'both', 'RW4_SPEED': 'both'}
EPOCH = datetime(2030, 1, 1)
SAMPLE_S = 20           # shortest spacing of stored samples: the trend windows need the same memory at any speed
HORIZON_H = 6           # prediction horizon of rule R4
RANK = {'critical': 0, 'warning': 1, 'advisory': 2}


def mtime(obt):
    return (EPOCH + timedelta(seconds=obt)).strftime('%Y-%m-%d %H:%M') if obt is not None else '----'


def slope(samples, min_span_s=1800):
    """Least-squares slope (unit per hour) of [(t_s, value)]; None if the data span is too short."""
    n = len(samples)
    if n < 5 or samples[-1][0] - samples[0][0] < min_span_s:
        return None
    t = [s[0] / 3600 for s in samples]
    v = [s[1] for s in samples]
    tm, vm = sum(t) / n, sum(v) / n
    den = sum((x - tm) ** 2 for x in t)
    return sum((x - tm) * (y - vm) for x, y in zip(t, v)) / den if den > 0 else None


class Monitor:
    def __init__(self, backend, auto=False, log=print, csv_path=None, auto_gate=None, stall_s=ProcedureRunner.STALL_S):
        self.b = backend
        self.auto = auto
        self.auto_gate = auto_gate             # optional expression that must be true before responding
        self.log = log
        self.stall_s = stall_s
        self.events = []                       # (obt, kind, name, severity, detail, procedure)
        self.hist = collections.defaultdict(lambda: collections.deque(maxlen=800))
        self.rule_since = {}
        self.fired = {}                        # rule/alarm key -> obt of last firing
        self.proc_last = {}                    # procedure -> obt of last run
        self.last_obt = None
        self.service = (None, -1e12)           # relay service level and the time it last changed
        self.active = {}                       # alarm name -> procedure, while out of limits
        self.pending = {}                      # (procedure, trigger) -> severity, waiting for the running procedure
        self.released = 0.0                    # wall-clock end of the last procedure
        self.busy = threading.Lock()
        self.proc_results = []                 # (obt_start, obt_end, proc, ok, trigger)
        self.alive = True
        self.csv = None
        if csv_path:
            os.makedirs(os.path.dirname(csv_path) or '.', exist_ok=True)
            new = not os.path.exists(csv_path)
            self.csv_file = open(csv_path, 'a', newline='')
            self.csv = csv.writer(self.csv_file)
            if new:
                self.csv.writerow(['wall_time', 'mission_time', 'kind', 'name', 'severity', 'detail', 'procedure'])

    # ------------------------------------------------------------------ events
    def emit(self, kind, name, severity, detail, proc):
        obt = self.b.mission_time()
        self.events.append((obt, kind, name, severity, detail, proc))
        tag = {'critical': 'CRIT', 'warning': 'WARN', 'normal': ' OK ', 'advisory': 'ADVS'}.get(severity, severity[:4].upper())
        self.log(f'{time.strftime("%H:%M:%S")} [{mtime(obt)}] {tag} {kind:9s} {name:16s} {detail}'
                 + (f'  -> {proc}' if proc else ''))
        if self.csv:
            self.csv.writerow([datetime.now().isoformat(timespec='seconds'), mtime(obt), kind, name, severity, detail, proc or ''])
            self.csv_file.flush()
        if proc and self.auto and severity != 'normal':
            self.respond(proc, f'{kind} {name}', severity)

    def on_alarm(self, name, severity, value, process_ok):
        item = ITEMS.get(name)
        if item is None:
            return
        if process_ok or severity == 'normal':
            self.active.pop(name, None)
            self.emit('ALARM', name, 'normal', f'back in limits ({_fmt(value)})', None)
            return
        sev = 'critical' if severity in ('critical', 'severe', 'distress') else 'warning'
        lim = item.get('crit' if sev == 'critical' else 'warn')
        proc = item.get('proc')
        if proc and item.get('proc_side') and lim and isinstance(value, (int, float)):
            side = 'high' if value > lim[1] else 'low'
            proc = proc if side == item['proc_side'] else None
        self.active[name] = proc
        self.emit('ALARM', name, sev, f'value {_fmt(value)}' + (f' outside {lim}' if lim else ''), proc)

    # ------------------------------------------------------------------ automatic response
    def sync(self, obt):
        """A simulator reset to an earlier day makes everything remembered from the old run meaningless."""
        if self.last_obt is not None and obt < self.last_obt - 1800:      # (threads may read times a few samples apart)
            self.service = (None, -1e12)
            self.log(f'on-board time went back to {mtime(obt)}: trend history and response timers cleared')
            for memory in (self.hist, self.rule_since, self.fired, self.proc_last, self.pending):
                memory.clear()
        self.last_obt = obt

    def still_due(self, proc, trigger):
        kind, name = trigger.split(' ', 1)
        return self.active.get(name) == proc if kind == 'ALARM' else name in self.rule_since

    def dispatch(self):
        """Start the most severe waiting response once the running procedure has ended and its telemetry settled."""
        if not self.auto or self.busy.locked() or time.monotonic() - self.released < 5:
            return
        for (proc, trigger), severity in sorted(self.pending.items(), key=lambda kv: RANK.get(kv[1], 3)):
            self.pending.pop((proc, trigger), None)
            if self.still_due(proc, trigger):
                self.respond(proc, trigger, severity)
                return

    def respond(self, proc, trigger, severity='warning'):
        obt = self.b.mission_time() or 0
        self.sync(obt)
        if self.auto_gate:
            from ops.fop import evaluate, mnemonics
            if not evaluate(self.auto_gate, self.b.values(mnemonics(self.auto_gate))):
                return
        key = (proc, trigger)                  # an alarm may re-run a procedure an advisory already ran
        if obt - self.proc_last.get(key, -1e12) < 3 * 3600:
            return
        if not self.busy.acquire(blocking=False):
            self.pending[key] = severity
            return
        self.proc_last[key] = obt

        def work():
            try:
                self.log(f'{time.strftime("%H:%M:%S")} [{mtime(obt)}] AUTO      starting {proc} (trigger: {trigger})')
                ok = ProcedureRunner(self.b, log=lambda line: self.log('          ' + line), stall_s=self.stall_s).run(proc)
                self.proc_results.append((obt, self.b.mission_time(), proc, ok, trigger))
            finally:
                self.released = time.monotonic()
                self.busy.release()
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------ trend rules
    def rule(self, key, active, hold_s, obt, severity, detail, proc, rearm_s=3 * 3600):
        if not active:
            self.rule_since.pop(key, None)
            return
        since = self.rule_since.setdefault(key, obt)
        if obt - since >= hold_s and obt - self.fired.get(key, -1e12) >= rearm_s:
            self.fired[key] = obt
            self.emit('ADVISORY', key, 'advisory', detail, proc)

    def poll(self):
        v = self.b.values(WATCH)
        obt = v['OBT']
        if obt is None:
            return
        self.sync(obt)
        self.dispatch()
        for k in WATCH[1:]:
            if isinstance(v[k], (int, float)) and not isinstance(v[k], bool):
                h = self.hist[k]
                if not h or obt >= h[-1][0] + SAMPLE_S:
                    h.append((obt, float(v[k])))
        if v['PAYLOAD_SERVICE'] != self.service[0]:
            self.service = (v['PAYLOAD_SERVICE'], obt if self.service[0] is not None else -1e12)
        sunlit = v['MOON_SHADOW'] == 0 and v['EARTH_SHADOW'] == 0
        if v['SA_POWER'] is not None and v['LOAD_POWER'] is not None:
            deficit = v['LOAD_POWER'] - v['SA_POWER']
            self.rule('POWER_NEGATIVE', sunlit and deficit > 5 and v['SC_MODE'] != 'SAFE', 1800, obt, 'advisory',
                      f'load exceeds array power by {deficit:.0f} W in full sunlight', 'CRP-003')

        def recent(name, window_s):
            return [s for s in self.hist[name] if s[0] >= obt - window_s]
        tb = slope(recent('T_BATT', 3600))
        lit_1h = (max((x for _, x in recent('MOON_SHADOW', 3600)), default=1) == 0 and
                  max((x for _, x in recent('EARTH_SHADOW', 3600)), default=1) == 0)
        self.rule('HEATER_INEFFECTIVE', lit_1h and v['HTR_BATT_STATE'] == 'ON' and tb is not None and tb < -0.3, 1800, obt,
                  'advisory', f'battery heater ON but T_BATT falling {tb if tb is not None else 0:+.2f} degC/h', 'CRP-002')
        for k in range(1, 5):
            enabled = (v['RW_ENABLED'] or 0) & (1 << (k - 1))
            s = slope(recent(f'RW{k}_CURR', 3 * 3600))
            self.rule(f'RW{k}_CURRENT_RISE', bool(enabled) and s is not None and s > 0.05, 3600, obt, 'advisory',
                      f'RW{k} current rising {s if s is not None else 0:+.3f} A/h', 'CRP-005')
        for name, side in PREDICT.items():
            item = ITEMS[name]
            val = v.get(name)
            hours, limit, rate = None, None, None
            if val is not None and 'warn' in item and item['warn'][0] <= val <= item['warn'][1]:
                # Charging and heating up again after a shadow or a service change is not a trend: both
                # windows must lie in steady conditions.
                quiet = name not in ('BATT_SOC', 'T_PAYLOAD') or (lit_1h and obt - self.service[1] >= 3600)
                if quiet and not (name.startswith('RW') and abs(val) < 2500):
                    hours, limit, rate = self.predict(name, val, side, item['warn'], obt)
            self.rule(f'PREDICT_{name}', hours is not None and 0 < hours < HORIZON_H, 600, obt, 'advisory',
                      f'{_fmt(val)} trending {rate or 0:+.3g}/h, reaches warning limit {limit} in {hours or 0:.1f} h',
                      item.get('proc'))

    def predict(self, name, val, side, warn, obt):
        """Hours until a warning limit is reached, using two consecutive 30-min trends.

        Both windows must trend the same way (a step change such as a mode switch is not a trend).
        If the trend is slowing down (same sign, smaller magnitude) the parameter is treated as a
        first-order response. The two slopes belong to the middle of their windows, 0.5 h apart and the
        later one 0.25 h ago, so tau = 0.5 h / ln(s1/s2), slope now = s2 * exp(-0.25 h / tau) and
        equilibrium = value + slope now * tau. A thermal node
        settling after a mode change then gives no false alarm, while a node heading for a new
        equilibrium beyond the limit is still caught."""
        h = self.hist[name]
        s1 = slope([x for x in h if obt - 3600 <= x[0] < obt - 1800], 900)
        s2 = slope([x for x in h if x[0] >= obt - 1800], 900)
        if s1 is None or s2 is None or s1 * s2 <= 0:
            return None, None, None                                      # no established trend yet
        lo, hi = warn
        limit = hi if s2 > 0 else lo
        if side != 'both' and side != ('high' if s2 > 0 else 'low'):
            return None, None, None
        if abs(limit - val) >= HORIZON_H * abs(s2):                     # too far away even on a straight line
            return None, limit, s2
        if abs(s2) < 0.9 * abs(s1):                                    # decelerating: first-order model
            tau = 0.5 / log(s1 / s2)
            rest = s2 * exp(-0.25 / tau) * tau                         # change still to come
            if (limit - val) / rest >= 1:                              # settles before the limit
                return None, limit, s2
            return -tau * log(1 - (limit - val) / rest), limit, s2
        return (limit - val) / s2, limit, s2

    # ------------------------------------------------------------------ main loop
    def start(self):
        self.sub = self.b.subscribe_alarms(self.on_alarm)

        def loop():
            while self.alive:
                try:
                    self.poll()
                except Exception as e:  # noqa: BLE001 - keep monitoring
                    self.log(f'monitor poll error: {e}')
                time.sleep(1.0)
        threading.Thread(target=loop, daemon=True).start()
        return self

    def stop(self):
        self.alive = False
        self.auto = False
        self.b.unsubscribe(self.sub)
        if self.csv:
            self.csv = None
            self.csv_file.close()


def _fmt(x):
    return f'{x:.3f}' if isinstance(x, float) else str(x)
