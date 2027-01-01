"""Ground-segment access for procedures, the alarm monitor and the campaign runner.

Two interchangeable backends expose the same four calls:

    values(names)                 -> {name: engineering value}   (enumerations as labels)
    command(name, args, timeout)  -> (success, detail)           (waits for on-board completion)
    subscribe_alarms(callback)    -> callback(name, severity, value, process_ok)
    mission_time()                -> on-board time in seconds (OBT)

YamcsBackend  : the real thing, through yamcs-client and the Yamcs realtime processor.
DirectBackend : a minimal ground station that listens to the simulator's TM port itself, applies the
                limits of db/elfo_db.py and verifies telecommands the same way the XTCE verifiers do.
                It is used for tests and when Yamcs is not running. Never run both at once: they
                listen on the same UDP port.
"""
import math
import os
import socket
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from db import elfo_db as db  # noqa: E402

ITEMS = {p['name']: p for _, p in db.all_parameters()}


def limit_level(item, value):
    """Monitoring level of one value according to the database: None, 'warning' or 'critical'."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if item.get('alarm'):
        return item['alarm'].get(value)
    if 'crit' in item and not item['crit'][0] <= value <= item['crit'][1]:
        return 'critical'
    if 'warn' in item and not item['warn'][0] <= value <= item['warn'][1]:
        return 'warning'
    return None


# Parameters the ground monitors (limits or enumeration alarms in the database)
MONITORED = [n for n, p in ITEMS.items() if p.get('alarm') or 'warn' in p or 'crit' in p]


RANK = {None: 0, 'warning': 1, 'critical': 2}
DEADBAND = 0.02         # fraction of the in-limit range a value must re-enter before its alarm clears


class LevelTracker:
    """Turns per-sample monitoring levels into alarm transitions.

    An alarm is raised after the database's minViolations consecutive samples. It clears (or drops from
    critical to warning) after as many better samples, and an analogue value must also be back inside the
    limit by a small deadband, so a noisy value near its limit does not toggle the alarm.
    The callback gets (name, 'warning' | 'critical' | 'normal', value, back_in_limits)."""

    def __init__(self):
        self.levels, self.violations, self.callbacks = {}, {}, []
        self.better, self.side = {}, {}
        self.lock = threading.Lock()

    def update(self, samples):
        """samples: iterable of (name, level or None, value). Calls the callbacks outside the lock."""
        events = []
        with self.lock:
            for k, lvl, v in samples:
                need, now = ITEMS[k].get('min_violations', 1), self.levels.get(k)
                n = self.violations[k] = self.violations.get(k, 0) + 1 if lvl else 0
                m = self.better[k] = self.better.get(k, 0) + 1 \
                    if RANK[lvl] < RANK[now] and self.settled(k, now, v) else 0
                if lvl == now or (n if RANK[lvl] > RANK[now] else m) < need:
                    continue                             # no change, or not confirmed yet
                events.append((k, lvl or 'normal', v, lvl is None))
                self.levels[k], self.better[k] = lvl, 0
                limits = ITEMS[k].get('crit' if lvl == 'critical' else 'warn')
                if lvl and limits:
                    self.side[k] = 'low' if v < limits[0] else 'high'
            callbacks = list(self.callbacks)
        for e in events:
            for cb in callbacks:
                cb(*e)

    def settled(self, k, level, v):
        item = ITEMS[k]
        limits = item.get('crit' if level == 'critical' else 'warn')
        if item['eng'] != 'float' or not limits or not isinstance(v, (int, float)) or math.isnan(v):
            return True
        band = DEADBAND * (limits[1] - limits[0])
        return v >= limits[0] + band if self.side.get(k) == 'low' else v <= limits[1] - band


class YamcsBackend:
    name = 'yamcs'

    def __init__(self, sat='A1', url='localhost:8090'):
        from yamcs.client import YamcsClient
        self.sat = sat
        self.client = YamcsClient(url)
        self.proc = self.client.get_processor(instance=f'elfo-{sat.lower()}', processor='realtime')
        self.conn = None
        self.sub = None
        self.tracker = LevelTracker()
        self.cmd_lock = threading.Lock()           # one telecommand in flight at a time

    def values(self, names):
        pvs = self.proc.get_parameter_values([db.qualified(n) for n in names], from_cache=True, timeout=10)
        return {n: (pv.eng_value if pv is not None else None) for n, pv in zip(names, pvs)}

    def command(self, name, args=None, timeout=60):
        with self.cmd_lock:
            from yamcs.client import YamcsError
            if self.conn is None:
                self.conn = self.proc.create_command_connection()
            try:
                cmd = self.conn.issue(db.qualified(name), args=args or {})
            except YamcsError as e:                      # refused by Yamcs (argument range, link, ...)
                return False, f'refused by Yamcs: {e}'
            try:
                cmd.await_complete(timeout=timeout)
            except TimeoutError:
                return False, 'no completion within the verification window'
            if cmd.is_success():
                return True, ''
            v = self.values(['LAST_TC_STATUS', 'LAST_TC_REASON'])
            if v['LAST_TC_STATUS'] == 'REJECTED':
                return False, f'rejected on board: {v["LAST_TC_REASON"]}'
            return False, cmd.error or 'verification failed'

    def subscribe_alarms(self, callback):
        """Limit transitions from the monitoring result Yamcs attaches to every parameter sample.

        The Yamcs alarm server is not used for this: it re-sends every active alarm each second, and an
        unacknowledged alarm that returned to normal stays open with processOK latched, so a second
        violation of the same parameter would not be seen as a new alarm. The monitoring result is
        Yamcs' own per-sample limit check against the XTCE database."""
        self.tracker.callbacks.append(callback)
        if self.sub is None:
            def on_data(data):
                samples = []
                for pv in data.parameters:
                    name = pv.name.split('/')[-1]
                    if name in ITEMS:
                        r = pv.monitoring_result
                        lvl = None if r in (None, 'IN_LIMITS', 'DISABLED') else \
                            'critical' if r in ('CRITICAL', 'SEVERE', 'DISTRESS') else 'warning'
                        samples.append((name, lvl, pv.eng_value))
                self.tracker.update(samples)
            self.sub = self.proc.create_parameter_subscription([db.qualified(n) for n in MONITORED], on_data=on_data)
        return callback

    def unsubscribe(self, handle):
        with self.tracker.lock:
            if handle in self.tracker.callbacks:
                self.tracker.callbacks.remove(handle)

    def mission_time(self):
        return self.values(['OBT'])['OBT']

    def close(self):
        for x in (self.sub, self.conn):
            try:
                x and x.cancel()
            except Exception:  # noqa: BLE001
                pass


class DirectBackend:
    name = 'direct'

    def __init__(self, sat='A1', host='127.0.0.1'):
        from sim.codec import decode_tm, encode_tc
        self.decode_tm, self.encode_tc = decode_tm, encode_tc
        self.sat = sat
        ports = db.SATELLITES[sat]
        self.tc_addr = (host, ports['tc_port'])
        self.rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.rx.bind((host, ports['tm_port']))
        self.rx.settimeout(0.5)
        self.tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.latest = {}
        self.tracker = LevelTracker()
        self.seq = int(time.time())                # a new ground session does not repeat the counts of the last one
        self.lock = threading.Lock()
        self.cmd_lock = threading.Lock()
        self.alive = True
        threading.Thread(target=self._receive, daemon=True).start()

    def _receive(self):
        while self.alive:
            try:
                data, _ = self.rx.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                _, vals = self.decode_tm(data)
            except Exception:  # noqa: BLE001 - ignore foreign packets
                continue
            samples = []
            with self.lock:
                for k, v in vals.items():
                    item = ITEMS[k]
                    labels = db.enum_of(item)
                    if labels:
                        v = labels.get(v, v)
                    self.latest[k] = v
                    if k in MONITORED:
                        samples.append((k, limit_level(item, v), v))
            self.tracker.update(samples)

    def values(self, names):
        with self.lock:
            return {n: self.latest.get(n) for n in names}

    def command(self, name, args=None, timeout=60):
        with self.cmd_lock:
            return self._command(name, args, timeout)

    def _command(self, name, args, timeout):
        self.seq = (self.seq + 1) & 0x3FFF
        if self.seq == self.values(['LAST_TC_SEQ'])['LAST_TC_SEQ']:
            self.seq = (self.seq + 1) & 0x3FFF       # the old acknowledgement must not verify the new command
        seq = self.seq
        self.tx.sendto(self.encode_tc(name, args or {}, seq), self.tc_addr)
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            v = self.values(['LAST_TC_SEQ', 'LAST_TC_STATUS', 'LAST_TC_REASON'])
            if v['LAST_TC_SEQ'] == seq:
                if v['LAST_TC_STATUS'] == 'COMPLETED':
                    return True, ''
                if v['LAST_TC_STATUS'] == 'REJECTED':
                    return False, f'rejected on board: {v["LAST_TC_REASON"]}'
            time.sleep(0.2)
        return False, 'no completion within the verification window'

    def subscribe_alarms(self, callback):
        with self.tracker.lock:
            self.tracker.callbacks.append(callback)
        return callback

    def unsubscribe(self, handle):
        with self.tracker.lock:
            if handle in self.tracker.callbacks:
                self.tracker.callbacks.remove(handle)

    def mission_time(self):
        return self.values(['OBT'])['OBT']

    def close(self):
        self.alive = False
        self.rx.close()


def connect(kind, sat='A1', url='localhost:8090'):
    return YamcsBackend(sat, url) if kind == 'yamcs' else DirectBackend(sat)
