"""Render the operational database as Markdown: python3 tools/db_report.py > docs/DATABASE.md"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from db import elfo_db as db  # noqa: E402


def lim(p):
    out = []
    if 'warn' in p:
        out.append(f'W {p["warn"][0]} .. {p["warn"][1]}')
    if 'crit' in p:
        out.append(f'C {p["crit"][0]} .. {p["crit"][1]}')
    if p.get('alarm'):
        out += [f'{lvl[0].upper()} {lab}' for lab, lvl in p['alarm'].items()]
    return '<br>'.join(out)


def cal(p):
    if not p.get('cal'):
        return ''
    return ' + '.join(f'{c:g}·x^{k}' if k else f'{c:g}' for k, c in enumerate(p['cal']) if c)


print(f'# ELFO operational database {db.DB_VERSION}\n')
print('Generated from `db/elfo_db.py`, the single source of the Yamcs XTCE database, the simulator codec '
      'and this document. W = warning (in-limit range), C = critical (in-limit range).\n')
print('## Telemetry packets\n')
print('| APID | Packet | Content | Parameters | Bytes |')
print('|---|---|---|---|---|')
size = {'u8': 1, 'u16': 2, 'u32': 4, 'i16': 2, 'f32': 4}
for pk in db.PACKETS:
    print(f'| {pk["apid"]} | {pk["name"]} | {pk["desc"]} | {len(pk["params"])} | '
          f'{6 + sum(size[p["enc"]] for p in pk["params"])} |')
print('\n## Parameters\n')
print('| Mnemonic | Packet | Raw | Engineering | Unit | Calibration | Limits | Procedure | Description |')
print('|---|---|---|---|---|---|---|---|---|')
for pk, p in db.all_parameters():
    eng = p['eng'].replace('enum:', 'enum ')
    print(f'| {p["name"]} | {pk} | {p["enc"]} | {eng} | {p.get("unit", "")} | {cal(p)} | {lim(p)} | '
          f'{p.get("proc", "")}{" (" + p["proc_side"] + ")" if p.get("proc_side") else ""} | {p["desc"]} |')
print('\n## Enumerations\n')
for k, v in db.ENUMS.items():
    print(f'- **{k}**: ' + ', '.join(f'{n} = {lab}' for n, lab in v.items()))
print(f'\n## Telecommands (APID {db.TC_APID})\n')
print('| Opcode | Command | Arguments | Significance | Description |')
print('|---|---|---|---|---|')
for c in db.COMMANDS:
    args = ', '.join(f'{a["name"]} ({a["eng"].replace("enum:", "")}'
                     + (f' {a["range"][0]}..{a["range"][1]}' if 'range' in a else '') + ')' for a in c['args'])
    print(f'| {c["opcode"]} | {c["name"]} | {args or "-"} | {c.get("significance", "normal")} | {c["desc"]} |')
print('\nEvery command carries three verifiers built from `HK_SYSTEM`: Accepted (sequence count echoed and status '
      'not REJECTED), Complete (status COMPLETED) and Failed (status REJECTED).')
