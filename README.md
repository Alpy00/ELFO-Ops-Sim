# ELFO Relay Ops Sim

Mission control set-up for a lunar relay satellite: a spacecraft simulator, a Yamcs mission control
system, a spacecraft database, executable flight procedures, automated alarm and trend monitoring,
and a simulation campaign with pass/fail reports.

The spacecraft is one satellite of the **4-satellite lunar south pole relay constellation** designed
in the ITU UZM 508E *Spacecraft Architecture and Subsystems Design* course project (24 h elliptical
lunar frozen orbits, 2 planes × 2 satellites, a = 9750.73 km, e = 0.6383, i = 54.33°, ω = 90°).
All subsystem numbers come from the project's Baseline Freeze v1.0 budgets.

![Operator overview in Yamcs after the loss of three solar array strings](docs/img/overview_sa_string_loss.png)

*Operator overview in Yamcs shortly after injecting `sa_string_loss`: array power drops from about 700 W to 490 W and
`SA_STRINGS_OK` goes into alarm.*

```mermaid
flowchart LR
    DB[(db/elfo_db.py<br/>spacecraft database)] -->|gen_xtce.py| XTCE[Yamcs MDB<br/>elfo.xml]
    DB --> CODEC[simulator<br/>TM/TC codec]
    DB --> DOCS[docs/DATABASE.md]
    subgraph Space segment - simulated
        SIM[elfo_sim.py<br/>orbit, EPS, thermal,<br/>AOCS, payload, FDIR]
    end
    subgraph Ground segment
        Y[Yamcs 5.13<br/>archive, alarms,<br/>command verification]
        MON[alarm_monitor.py<br/>limits + trend rules]
        FOP[fop.py<br/>FCP / CRP procedures]
        CAMP[campaign.py<br/>scenarios + report]
    end
    SIM -- CCSDS TM / UDP --> Y
    Y -- CCSDS TC / UDP --> SIM
    Y <--> MON
    MON -->|recommends / runs| FOP
    FOP -->|commands via yamcs-client| Y
    CAMP -->|fault injection| SIM
    CAMP --> MON
    XTCE --> Y
```

## What it does

| Part | What it is | Where |
|---|---|---|
| Spacecraft database | One Python definition of 6 telemetry packets (76 parameters with calibrations and limits) and 9 telecommands. The Yamcs XTCE file, the simulator codec and the database document are generated from it, so they cannot drift apart. | `db/`, `tools/gen_xtce.py`, `docs/DATABASE.md` |
| Spacecraft simulator | Flies the satellite in real or accelerated time. The orbit uses the same force model and the same 60 s RK4 step as the project's 8-year propagator and matches it to 2 mm over 250 days. EPS, thermal, AOCS, relay payload, OBC and on-board FDIR models follow the Freeze budgets. When the Moon hides the Earth there is no link (LOS). | `sim/` |
| Mission control | Yamcs project: one instance per satellite, UDP links, archive, limit alarms, command verifiers driven by the on-board acknowledgement and an operator overview display generated from the database. | `yamcs/`, `tools/gen_displays.py` |
| Flight procedures | 2 routine (FCP) and 5 contingency (CRP) procedures written as data: the same definition is executed against the spacecraft and rendered as the procedure sheet. | `ops/fop.py`, `docs/PROCEDURES.md` |
| Automated monitoring | Logs every limit alarm with its recommended procedure and adds trend rules that warn before a limit is reached: negative power in sunlight, heater ON while the battery cools, rising wheel current, predicted limit crossings. Optional automatic response. | `ops/monitor.py`, `ops/alarm_monitor.py` |
| Simulation campaign | 8 scenarios (routine operation, 5 failures, an unattended safe-mode recovery and the 325-min Earth eclipse of November 2030). Each run gives a Markdown report with detection and recovery times. | `ops/campaign.py`, `reports/` |

## Quick start (macOS)

Requirements: Java 21+ (`brew install openjdk@21`), Python 3.10+.

```sh
python3 -m pip install -r requirements.txt

# 1. Mission control (first start downloads Maven and Yamcs, a few minutes)
cd yamcs && ./mvnw yamcs:run          # web UI: http://localhost:8090, instance elfo-a1

# 2. Spacecraft, in a second terminal (x60: one wall-clock minute = one mission hour)
python3 sim/elfo_sim.py --sat A1 --speed 60

# 3. Monitoring, in a third terminal
python3 ops/alarm_monitor.py --auto
```

Then, in a fourth terminal:

```sh
python3 sim/simctl.py inject battery_heater_fail    # watch the advisory, CRP-002 and the recovery
python3 ops/run_procedure.py FCP-002                # run a procedure by hand
python3 ops/campaign.py                             # full campaign (stop alarm_monitor.py first)
```

In the Yamcs web UI: *Telemetry → Displays → ELFO_Overview.opi* for the operator overview (status strip,
one panel per packet with alarm colours, power / temperature / wheel-speed trends) and *ELFO_Monitored.par* for a
table of every limit-checked parameter; *Telemetry → Parameters* for single values and plots, *Alarms* for limit
violations, *Commanding → Send a command* for manual commands (`/ELFO/SET_MODE` etc.) with their
verifier stages, *Archive* for history.

Without Yamcs, every ops tool also runs against the simulator directly: add `--backend direct`.

## Satellites and ports

| Satellite | Plane / phase | TM to Yamcs | TC to simulator | Simulator control |
|---|---|---|---|---|
| A1 | A, M = 0° | 10015 | 10025 | 10035 |
| A2 | A, M = 180° | 10115 | 10125 | 10135 |
| B1 | B, M = 0° | 10215 | 10225 | 10235 |
| B2 | B, M = 180° | 10315 | 10325 | 10335 |

The constellation uses the mean-motion-matched semi-major axes of the 8-year analysis. Only A1 is
configured by default; `python3 tools/gen_yamcs_config.py A1 A2 B1 B2` creates all four instances.

## Faults the simulation officer can inject

| Fault | Signature in telemetry | Response |
|---|---|---|
| `battery_heater_fail` | Heater ON, `HTR_POWER` drops, `T_BATT` falls, warning at 5 °C after ~6 h | CRP-002 redundant heater line |
| `battery_cell_short` | `BATT_CELLS_OK` 7, voltage −1 cell, capacity −12.5 % | CRP-003 power saving |
| `rw3_friction` | `RW3_CURR` rises 0.12 A/h, pointing degrades, link margin falls, FDIR SAFE after ~12 h | CRP-005 wheel isolation, CRP-001 if in SAFE |
| `sa_string_loss` | `SA_STRINGS_OK` 7, load exceeds array power in sunlight | CRP-003 S-band to 7 W |
| `payload_radiator_degraded` | `T_PAYLOAD` rises toward 68 °C, FDIR switches the relay off at 60 °C | CRP-004 reduce dissipation |

## Regenerating

```sh
python3 tools/gen_xtce.py                 # database -> yamcs/src/main/yamcs/mdb/elfo.xml
python3 tools/xtce_check.py               # independent XTCE <-> simulator consistency check
python3 tools/db_report.py > docs/DATABASE.md
python3 tools/gen_displays.py             # database -> yamcs/src/main/yamcs/displays/ (web displays)
python3 ops/fop.py > docs/PROCEDURES.md
python3 tests/run_tests.py
```

## Verification

- **Orbit.** The Python propagator reproduces the team's C++ propagator (`sim.cpp`, Moon + J2 + Earth + Sun, ERFA ephemerides): position difference below 2 mm after 1, 10, 30, 100 and 250 days (checked against a fresh `sim.cpp` build). The simulator pre-propagates to its start day with the same 60 s step, so it flies the team's trajectory (a test checks this).
- **Database.** `tools/xtce_check.py` parses only the generated XTCE, decodes 3,240 simulator parameter values and encodes all 9 telecommands as Yamcs would; everything matches the simulator.
- **Displays.** The overview was checked in Chrome against live telemetry, including the alarm colours; a test checks that it covers every database parameter and has the widget properties the Yamcs renderer requires.
- **Operations.** All 8 campaign scenarios pass end to end both through Yamcs and with `--backend direct` (reports in `reports/`). Where a limit was eventually crossed (SC-05, SC-06, SC-07) the trend monitor warned 1.3–1.6 h before the first database limit alarm; in SC-02 and SC-03 it acted before any limit was crossed. No scenario except the deliberately unattended SC-07 reached an on-board FDIR action.
- **Yamcs.** Verified with Yamcs 5.13.7 on macOS (Java 21, arm64): the generated MDB loads without warnings, all six packets are decoded, limit and enumeration alarms fire, and the command verifiers (Accepted / Complete / Failed via `LAST_TC_SEQ` against `/yamcs/cmdHist/ccsds-seqcount`) report on-board completion, on-board rejection with its reason, and the delayed completion of `WHEEL_UNLOAD`. Out-of-range arguments are refused by Yamcs before release. The ground monitor follows Yamcs' per-sample monitoring result rather than the alarm server, because an unacknowledged alarm that returned to normal stays open and a second violation of the same parameter would not show up as a new alarm.

## Model limits

Lumped thermal nodes, an ideal battery model, constant solar-radiation torque per wheel and a Sun-tracking array without the seasonal 1/r² change of the solar flux. No
high-order lunar gravity, solar pressure on the orbit, ground-station visibility from Earth or
on-board storage and dump. The goal is operationally realistic behaviour, not flight-qualified
models.

The Maven project in `yamcs/` is based on the official [yamcs/quickstart](https://github.com/yamcs/quickstart).

## Concepts mirrored from operational ground segments

| Here | Typical operational counterpart |
|---|---|
| `db/elfo_db.py` → XTCE | Spacecraft operational database (MIB) maintained in a database tool |
| `ops/fop.py` | Flight operations procedures prepared in a procedure tool, executed by an automation engine |
| Yamcs | Mission control system (SCOS-2000 / EGS-CC class) |
| `sim/elfo_sim.py` + `simctl.py` | Operational spacecraft simulator with simulation-officer fault injection |
| `ops/campaign.py` | Simulation campaigns for flight control team training and procedure validation |
