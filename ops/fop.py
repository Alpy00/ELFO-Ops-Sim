"""Flight Operations Procedures (FOP) for the ELFO relay satellites.

Procedures are written as data (steps), not as free code, so the same definition is
  * executed against the spacecraft by ProcedureRunner (python3 ops/run_procedure.py FCP-001), and
  * rendered as the procedure sheet an operator reads (python3 ops/fop.py > docs/PROCEDURES.md).
This is the idea behind procedure tools such as MOIS: one source for the executable procedure and
its documentation.

Timeouts are wall-clock for anything the ground or the computer does (telecommand verification, mode
reports) and mission time for physical processes (heating, recharging), so a procedure behaves the
same at every simulation speed.

Conditions are Python expressions over telemetry mnemonics, e.g. "BATT_SOC >= 60" or
"SC_MODE == 'NOMINAL'". Enumerated parameters are compared by label.

FCP = Flight Control Procedure (routine), CRP = Contingency Recovery Procedure.
"""
import os
import re
import sys
import time
from dataclasses import dataclass, field

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from db import elfo_db as db  # noqa: E402

NAME = re.compile(r'\b[A-Z][A-Z0-9_]{2,}\b')
SAFE_FUNCS = {'abs': abs, 'min': min, 'max': max, 'round': round}


def mnemonics(expr):
    known = {p['name'] for _, p in db.all_parameters()}
    return sorted({n for n in NAME.findall(expr) if n in known})


def evaluate(expr, values):
    if any(values.get(n) is None for n in mnemonics(expr)):
        return None
    return bool(eval(expr, {'__builtins__': {}, **SAFE_FUNCS}, dict(values)))  # noqa: S307 - expressions are ours


# ------------------------------------------------------------------------------------- step types
@dataclass
class Check:
    expr: str
    text: str
    on_fail: str = 'abort'            # abort | warn


@dataclass
class Send:
    command: str
    args: dict = field(default_factory=dict)
    text: str = ''
    timeout: float = 60


@dataclass
class Wait:
    expr: str
    text: str
    timeout: float = 120              # wall-clock seconds
    on_timeout: str = 'abort'
    hours: float = 0                  # if set: timeout in mission hours instead (physical processes)


@dataclass
class WaitSim:
    minutes: float
    text: str


@dataclass
class If:
    expr: str
    text: str
    then: list
    otherwise: list = field(default_factory=list)


@dataclass
class Call:
    proc: str
    text: str = ''


@dataclass
class Note:
    text: str


@dataclass
class Procedure:
    id: str
    title: str
    purpose: str
    trigger: str
    steps: list


def wheel_isolation():
    steps = []
    for k in range(1, 5):
        friction = [f'RW{j}_CURR - {db.RW_SPEED_CURR:.5f} * abs(RW{j}_SPEED)' for j in range(1, 5)]
        others = ', '.join(friction[j - 1] for j in range(1, 5) if j != k)
        steps.append(If(f'{friction[k - 1]} - max({others}) > 0.15 and RW_ENABLED & {1 << (k - 1)}',
                        f'RW{k} current, corrected for its speed, is more than 0.15 A above the other wheels',
                        then=[Send('SET_WHEEL', {'WHEEL': k, 'STATE': 'DISABLE'}, f'Disable RW{k}, continue on 3 wheels')]))
    return steps


ALL_WHEELS = 'max(abs(RW1_SPEED), abs(RW2_SPEED), abs(RW3_SPEED), abs(RW4_SPEED))'


def relay_on(power_steps):
    """Common part of the relay activation procedures; they differ in the RF configuration only."""
    return [
        Check("FDIR_EVENT == 'NONE'", 'No latched FDIR event'),
        Check('BATT_SOC >= 60', 'Battery state of charge at least 60 %'),
        Check('-20 <= T_PAYLOAD <= 40', 'Payload baseplate within switch-on range'),
        Check("AOCS_MODE == 'POLE_POINTING'", 'AOCS in pole pointing'),
        Wait('POINT_ERR <= 0.1', 'Pointing error at most 0.1 deg (Ka beam 1.0 deg)', timeout=120),
        *power_steps,
        Send('SET_MODE', {'MODE': 'RELAY'}, 'Command RELAY mode'),
        Wait("SC_MODE == 'RELAY'", 'Mode reported RELAY', timeout=30),
        Wait("PAYLOAD_SERVICE != 'OFF'", 'Relay service FULL or REDUCED', timeout=30),
        Wait("LINK_STATUS in ('NOMINAL', 'NO_USER', 'DEGRADED')", 'Link status reported', timeout=60),
        Check('LOAD_POWER <= 600', 'Load within the 550 W budget plus margin', on_fail='warn'),
    ]


PROCEDURES = {p.id: p for p in [
    Procedure(
        'FCP-001', 'Relay service activation',
        'Bring the satellite from NOMINAL to RELAY and confirm the surface and Earth links.',
        'Routine, after commissioning or after a safe-mode recovery. Also recommended on LINK_STATUS alarms.',
        [
            Check("SC_MODE != 'SAFE'", 'Spacecraft is not in SAFE mode (use CRP-001 first)'),
            If("SC_MODE == 'RELAY'", 'Relay service already active', then=[
                Check("LINK_STATUS in ('NOMINAL', 'NO_USER')", 'Link healthy or no user in view', on_fail='warn')],
               otherwise=relay_on([
                   If('SA_STRINGS_OK == 10 and BATT_CELLS_OK == 8', 'Power subsystem healthy',
                      then=[Send('SET_S_BAND_POWER', {'POWER': 15}, 'S-band to 15 W per channel')],
                      otherwise=[Send('SET_S_BAND_POWER', {'POWER': 7}, 'S-band stays at 7 W per channel (CRP-003)')]),
                   Send('SET_KA_EARTH', {'STATE': 'ON'}, 'Ka-band Earth trunk on')])),
        ]),
    Procedure(
        'FCP-002', 'Reaction wheel momentum unloading',
        'Remove stored momentum with the thrusters before any wheel reaches its speed limit.',
        'Any wheel above 4500 rpm (warning) or predicted to reach it within 6 h.',
        [
            Check("SC_MODE != 'SAFE'", 'Not in SAFE mode'),
            Check('PROP_MASS > 12', 'Propellant above 12 kg (disposal reserve 10.4 kg)'),
            Check("UNLOAD_ACTIVE == 'NO'", 'No unloading in progress'),
            Note('Record H_TOTAL before the manoeuvre.'),
            Send('WHEEL_UNLOAD', {'DURATION': 120}, 'Unload for 120 s', timeout=600),
            Wait("UNLOAD_ACTIVE == 'NO'", 'Unloading finished', timeout=120),
            Check(f'{ALL_WHEELS} < 2000', 'All wheels below 2000 rpm'),
            Wait('POINT_ERR <= 0.1', 'Pointing settled', timeout=120),
        ]),
    Procedure(
        'FCP-003', 'Relay service activation, reduced power',
        'Return to RELAY with S-band at 7 W per channel and the Ka-band Earth trunk off.',
        'Called by CRP-001 after a payload over-temperature, while the cooling fault is still present.',
        [
            Check("SC_MODE == 'NOMINAL'", 'Spacecraft in NOMINAL mode'),
            *relay_on([Send('SET_S_BAND_POWER', {'POWER': 7}, 'S-band to 7 W per channel'),
                       Send('SET_KA_EARTH', {'STATE': 'OFF'}, 'Ka-band Earth trunk off')]),
            Note('Earth trunk traffic falls back to the other satellites in view. Full power only after the fault is cleared.'),
        ]),
    Procedure(
        'CRP-001', 'Safe mode recovery',
        'Identify why the on-board FDIR entered SAFE, isolate the cause, return to NOMINAL and then RELAY.',
        'SC_MODE = SAFE or FDIR_EVENT not NONE.',
        [
            Check("SC_MODE == 'SAFE' or FDIR_EVENT != 'NONE'", 'Safe mode or FDIR event present'),
            Note('Read FDIR_EVENT to identify the trigger.'),
            If("FDIR_EVENT == 'POINTING'", 'Trigger: pointing error', then=[
                Call('CRP-005', 'Wheel anomaly isolation'),
                If(f'{ALL_WHEELS} > 5500', 'A wheel is at its speed limit', then=[
                    Send('WHEEL_UNLOAD', {'DURATION': 120}, 'Unload for 120 s', timeout=600)])]),
            If("FDIR_EVENT == 'BATT_TEMP'", 'Trigger: battery temperature', then=[
                If('T_BATT < 20', 'Battery too cold', then=[
                    Send('SELECT_HEATER_LINE', {'ZONE': 'BATTERY', 'LINE': 'REDUNDANT'}, 'Battery heater to redundant line'),
                    Wait('T_BATT >= 5', 'Battery back above 5 degC', hours=12)],
                   otherwise=[
                    Send('SET_HEATER', {'ZONE': 'BATTERY', 'STATE': 'FORCED_OFF'}, 'Battery heater off'),
                    Wait('T_BATT <= 25', 'Battery back below 25 degC', hours=24),
                    Send('SET_HEATER', {'ZONE': 'BATTERY', 'STATE': 'AUTO'}, 'Battery heater back to its thermostat')])]),
            If("FDIR_EVENT in ('LOW_SOC', 'UNDERVOLTAGE')", 'Trigger: battery discharged', then=[
                Wait('BATT_SOC >= 65', 'Recharge to 65 % in SAFE mode', hours=24)]),
            If("FDIR_EVENT == 'PAYLOAD_TEMP'", 'Trigger: payload over-temperature (relay already off)', then=[
                Call('CRP-004'),
                Send('CLEAR_FDIR', {}, 'Clear the latched FDIR event'),
                Call('FCP-003', 'Return to the relay service at reduced power')],
               otherwise=[
                Send('CLEAR_FDIR', {}, 'Clear the latched FDIR event'),
                If("SC_MODE == 'SAFE'", 'Still in SAFE', then=[
                    Send('SET_MODE', {'MODE': 'NOMINAL'}, 'Command NOMINAL mode'),
                    Wait("AOCS_MODE == 'POLE_POINTING'", 'AOCS back in pole pointing', timeout=60)]),
                Wait('POINT_ERR <= 0.1', 'Pointing error at most 0.1 deg', timeout=180),
                Call('FCP-001', 'Restore the relay service')]),
        ]),
    Procedure(
        'CRP-002', 'Battery heater line switch-over',
        'Recover battery thermal control when the active heater line has failed.',
        'T_BATT below 5 degC, or heater ON while the battery keeps cooling (monitor advisory).',
        [
            Check('T_BATT < 9', 'Battery below the thermostat band (8-12 degC)'),
            Check("HTR_BATT_STATE == 'ON'", 'Heater commanded ON - a failed line is the likely cause', on_fail='warn'),
            Send('SELECT_HEATER_LINE', {'ZONE': 'BATTERY', 'LINE': 'REDUNDANT'}, 'Switch to the redundant line'),
            If("HTR_BATT_MODE != 'AUTO'", 'Heater not under thermostat control',
               then=[Send('SET_HEATER', {'ZONE': 'BATTERY', 'STATE': 'AUTO'}, 'Heater to AUTO')]),
            Wait('T_BATT >= 8', 'Battery back in the thermostat band', hours=12),
            Note('Flag the nominal battery heater line as failed in the spacecraft status log.'),
        ]),
    Procedure(
        'CRP-003', 'Negative power balance',
        'Restore a positive energy balance after a loss of array power or a battery anomaly.',
        'SA_STRINGS_OK or BATT_CELLS_OK below nominal, BATT_SOC low, or power negative in sunlight.',
        [
            Check("SC_MODE != 'SAFE'", 'Not in SAFE (FDIR already shed the payload)'),
            Send('SET_S_BAND_POWER', {'POWER': 7}, 'S-band to 7 W per channel (saves ~69 W)'),
            WaitSim(30, 'Wait 30 min of mission time'),
            Wait('MOON_SHADOW == 0 and EARTH_SHADOW == 0', 'In full sunlight, so the balance can be judged', hours=8),
            If('SA_POWER - LOAD_POWER < 0', 'Still negative in sunlight', then=[
                Send('SET_MODE', {'MODE': 'NOMINAL'}, 'Shed the relay payload (service interruption)'),
                Note('Escalate to the flight director: relay service suspended on this satellite.')]),
            Wait('BATT_SOC > 20', 'State of charge above the critical limit', timeout=60, on_timeout='warn'),
        ]),
    Procedure(
        'CRP-004', 'Payload over-temperature',
        'Reduce payload dissipation before the on-board FDIR switches the relay off at 60 degC.',
        'T_PAYLOAD above 45 degC.',
        [
            Check('T_PAYLOAD > 35', 'Payload hot or heating up', on_fail='warn'),
            Send('SET_S_BAND_POWER', {'POWER': 7}, 'S-band to 7 W per channel (-45 W dissipation)'),
            WaitSim(60, 'Wait 60 min of mission time'),
            If('T_PAYLOAD > 45', 'Still above 45 degC', then=[
                Send('SET_KA_EARTH', {'STATE': 'OFF'}, 'Ka-band Earth trunk off (-60 W dissipation)'),
                Note('Earth trunk traffic falls back to the other satellites in view.')]),
            Wait('T_PAYLOAD < 45', 'Payload below 45 degC', hours=12),
        ]),
    Procedure(
        'CRP-005', 'Reaction wheel anomaly',
        'Isolate a wheel whose motor current rises (bearing friction) and continue on three wheels.',
        'RWx_CURR above 0.8 A, rising wheel current, or POINT_ERR above 0.1 deg.',
        [
            *wheel_isolation(),
            Check('bin(RW_ENABLED).count("1") >= 3', 'At least three wheels enabled'),
            If("SC_MODE != 'SAFE'", 'Pole pointing active (in SAFE the Sun-pointing error is about 2 deg by design)',
               then=[Wait('POINT_ERR <= 0.1', 'Pointing back within 0.1 deg', timeout=180)]),
            If('RW_ENABLED == 15', 'No wheel isolated', then=[
                Note('No wheel stands out yet: keep monitoring, the next alarm or advisory runs this procedure again.')],
               otherwise=[
                Note('Three-wheel mode: momentum capacity reduced, schedule unloading more often.')]),
        ]),
]}
SAFE_FUNCS['bin'] = bin


class Abort(Exception):
    pass


class ProcedureRunner:
    STALL_S = 5400                    # wall-clock seconds without new telemetry before a wait gives up

    def __init__(self, backend, log=print, stall_s=STALL_S):
        """The default stall time covers the longest loss of signal (72 min) at real-time speed."""
        self.b = backend
        self.stall_s = stall_s
        self.nogo = 0                 # checks that were not GO, including the "warn only" ones
        self.log = log
        self.depth = 0
        self.record = []

    def values_for(self, expr):
        return self.b.values(mnemonics(expr))

    def say(self, num, text, status=''):
        t = self.b.mission_time()
        stamp = time.strftime('%H:%M:%S')
        mt = f'OBT {t / 86400:8.4f} d' if t is not None else 'OBT   ----    '
        line = f'{stamp} {mt} {"  " * self.depth}{num:6s} {text}' + (f'  [{status}]' if status else '')
        self.record.append(line)
        self.log(line)

    def run(self, proc_id):
        p = PROCEDURES[proc_id]
        self.say('', f'>>> {p.id} {p.title}')
        try:
            self.steps(p.steps, '')
            self.say('', f'<<< {p.id} completed', 'OK')
            return True
        except Abort as e:
            self.say('', f'<<< {p.id} ABORTED: {e}', 'ABORT')
            return False

    def steps(self, steps, prefix):
        for k, s in enumerate(steps, 1):
            self.step(s, f'{prefix}{k}')

    @staticmethod
    def clock(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            yield

    def until(self, mission_s):
        """Yields until mission_s seconds of on-board time have passed, or telemetry has stopped for too long."""
        t0 = last = self.b.mission_time()
        seen = time.monotonic()
        while t0 is not None and last < t0 + mission_s and time.monotonic() - seen < self.stall_s:
            yield
            t = self.b.mission_time()
            if t != last:
                last, seen = t, time.monotonic()

    def step(self, s, num):
        if isinstance(s, Note):
            self.say(num, f'NOTE  {s.text}')
        elif isinstance(s, Check):
            v = self.values_for(s.expr)
            ok = evaluate(s.expr, v)
            shown = ', '.join(f'{k}={_fmt(x)}' for k, x in v.items())
            self.say(num, f'CHECK {s.text}: {s.expr}  ({shown})', 'GO' if ok else 'NO-GO')
            self.nogo += not ok
            if not ok and s.on_fail == 'abort':
                raise Abort(f'step {num} failed: {s.text}')
        elif isinstance(s, Send):
            ok, detail = self.b.command(s.command, s.args, timeout=s.timeout)
            self.say(num, f'SEND  {s.command} {s.args or ""} - {s.text}', 'COMPLETED' if ok else f'FAILED {detail}')
            if not ok:
                raise Abort(f'step {num}: {s.command} not completed ({detail})')
        elif isinstance(s, Wait):
            for _ in self.until(s.hours * 3600) if s.hours else self.clock(s.timeout):
                if evaluate(s.expr, self.values_for(s.expr)):
                    self.say(num, f'WAIT  {s.text}: {s.expr}', 'MET')
                    return
                time.sleep(1.0)
            v = self.values_for(s.expr)
            self.say(num, f'WAIT  {s.text}: {s.expr}  ({", ".join(f"{k}={_fmt(x)}" for k, x in v.items())})', 'TIMEOUT')
            if s.on_timeout == 'abort':
                raise Abort(f'step {num} timed out: {s.text}')
        elif isinstance(s, WaitSim):
            t0 = self.b.mission_time()
            for _ in self.until(s.minutes * 60):
                time.sleep(0.5)
            now = self.b.mission_time()
            if t0 is None or now < t0 + s.minutes * 60:
                raise Abort(f'step {num}: telemetry stopped while waiting')
            self.say(num, f'WAIT  {s.text}', 'DONE')
        elif isinstance(s, If):
            v = self.values_for(s.expr)
            branch = evaluate(s.expr, v)
            self.say(num, f'IF    {s.text}: {s.expr}', 'TRUE' if branch else 'FALSE')
            self.depth += 1
            self.steps(s.then if branch else s.otherwise, f'{num}.' if branch else f'{num}.e')
            self.depth -= 1
        elif isinstance(s, Call):
            self.say(num, f'CALL  {s.proc} {s.text}')
            self.depth += 1
            ok = self.run(s.proc)
            self.depth -= 1
            if not ok:
                raise Abort(f'step {num}: {s.proc} aborted')


def _fmt(x):
    return f'{x:.3f}' if isinstance(x, float) else str(x)


# ------------------------------------------------------------------------------------- documentation
def render_markdown():
    out = ['# ELFO Flight Operations Procedures', '',
           f'Generated from `ops/fop.py` (database {db.DB_VERSION}). The same definitions are executed by '
           '`ops/run_procedure.py` and by the alarm monitor in automatic mode.', '',
           '| ID | Title | Trigger |', '|---|---|---|']
    for p in PROCEDURES.values():
        out.append(f'| {p.id} | {p.title} | {p.trigger} |')

    def rows(steps, prefix):
        r = []
        for k, s in enumerate(steps, 1):
            n = f'{prefix}{k}'
            if isinstance(s, Check):
                r.append(f'| {n} | Check | {s.text} | `{s.expr}` | {"abort if false" if s.on_fail == "abort" else "warn only"} |')
            elif isinstance(s, Send):
                args = ', '.join(f'{a}={v}' for a, v in s.args.items())
                r.append(f'| {n} | Send | {s.text} | `{s.command}({args})` | complete verifier |')
            elif isinstance(s, Wait):
                limit = f'timeout {s.hours:g} h mission time' if s.hours else f'timeout {s.timeout:.0f} s wall clock'
                r.append(f'| {n} | Wait | {s.text} | `{s.expr}` | {limit} |')
            elif isinstance(s, WaitSim):
                r.append(f'| {n} | Wait | {s.text} | mission time +{s.minutes:.0f} min | |')
            elif isinstance(s, If):
                r.append(f'| {n} | If | {s.text} | `{s.expr}` | |')
                r += rows(s.then, f'{n}.')
                if s.otherwise:
                    r.append(f'| {n} | Else | | | |')
                    r += rows(s.otherwise, f'{n}.e')
            elif isinstance(s, Call):
                r.append(f'| {n} | Call | {s.text} | {s.proc} | |')
            elif isinstance(s, Note):
                r.append(f'| {n} | Note | {s.text} | | |')
        return r

    for p in PROCEDURES.values():
        out += ['', f'## {p.id} {p.title}', '', f'**Purpose.** {p.purpose}', '', f'**Trigger.** {p.trigger}', '',
                '| Step | Type | Action | Condition / command | Verification |', '|---|---|---|---|---|']
        out += rows(p.steps, '')
    return '\n'.join(out) + '\n'


if __name__ == '__main__':
    print(render_markdown(), end='')
