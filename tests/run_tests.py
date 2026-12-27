#!/usr/bin/env python3
"""Fast offline tests (no Yamcs, no network): python3 tests/run_tests.py"""
import math
import os
import re
import subprocess
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
from db import elfo_db as db                              # noqa: E402
from sim.physics import Orbit, norm, sub                  # noqa: E402
from sim.spacecraft import Spacecraft, MODES              # noqa: E402
from ops.backend import limit_level                       # noqa: E402
from ops import fop                                       # noqa: E402

failures = []


def test(fn):
    try:
        fn()
        print(f'PASS  {fn.__name__}')
    except AssertionError as e:
        failures.append(fn.__name__)
        print(f'FAIL  {fn.__name__}: {e}')
    return fn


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
    sc, first = fly(313.0, 8)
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
    sc.execute(1, {}, 12, 0)                                  # another command while unloading
    for _ in range(3):
        sc.step(60, orb)
    assert (sc.last_seq, sc.last_status) == (10, 2), (sc.last_seq, sc.last_status)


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


print(f'\n{"all tests passed" if not failures else f"{len(failures)} failed: {failures}"}')
sys.exit(1 if failures else 0)
