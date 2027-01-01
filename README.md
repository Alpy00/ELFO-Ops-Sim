# ELFO Relay Ops Sim

Mission control set-up for a lunar relay satellite: a spacecraft simulator, a Yamcs mission control
system, a spacecraft database, executable flight procedures, automated alarm and trend monitoring,
and a simulation campaign with pass/fail reports.

The spacecraft is one satellite of the **4-satellite lunar south pole relay constellation** designed
in the ITU UZM 508E *Spacecraft Architecture and Subsystems Design* course project (24 h elliptical
lunar frozen orbits, 2 planes × 2 satellites, a = 9750.73 km, e = 0.6383, i = 54.33°, ω = 90°).
Power, battery, link and propellant figures come from the project's Baseline Freeze v1.0 budgets; thermal, wheel and
tank parameters that the budgets do not give are plausible assumptions, listed at the top of `sim/spacecraft.py`.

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
| Spacecraft simulator | Flies the satellite in real or accelerated time. The orbit uses the same force model and the same 60 s RK4 step as the project's 8-year propagator and reproduces it to 2 mm over 250 days. EPS (battery at end-of-life capacity), thermal, AOCS with wheel momentum balance, relay payload, OBC and on-board FDIR models run at any simulation speed with the same result. When the Moon hides the Earth there is no link (LOS). | `sim/` |
| Mission control | Yamcs project: one instance per satellite, UDP links, archive, limit alarms, command verifiers driven by the on-board acknowledgement and an operator overview display generated from the database. | `yamcs/`, `tools/gen_displays.py` |
| Flight procedures | 3 routine (FCP) and 5 contingency (CRP) procedures written as data: the same definition is executed against the spacecraft and rendered as the procedure sheet. | `ops/fop.py`, `docs/PROCEDURES.md` |
| Automated monitoring | Logs every limit alarm with its recommended procedure and adds trend rules that warn before a limit is reached: negative power in sunlight, heater ON while the battery cools, rising wheel current, predicted limit crossings. Optional automatic response; an alarm that arrives while a procedure is running waits for its turn. | `ops/monitor.py`, `ops/alarm_monitor.py` |
| Simulation campaign | 10 scenarios (routine operation, momentum build-up, 5 attended failures, 2 unattended failures recovered after the on-board FDIR has acted, and the 325-min Earth eclipse of November 2030). Each run gives a Markdown report with detection and recovery times. | `ops/campaign.py`, `reports/` |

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
| `battery_heater_fail` | Heater ON, `HTR_POWER` drops, `T_BATT` falls, warning at 5 °C after ~5 h | CRP-002 redundant heater line |
| `battery_cell_short` | `BATT_CELLS_OK` 7, voltage −1 cell, capacity −12.5 % | CRP-003 power saving, CRP-001 after an undervoltage |
| `rw3_friction` | `RW3_CURR` rises 0.12 A/h, pointing degrades (0.1° after ~2 h), link margin falls, FDIR SAFE after ~11 h | CRP-005 wheel isolation, CRP-001 if in SAFE |
| `sa_string_loss` | `SA_STRINGS_OK` 7, array power drops to ~490 W, about the mean load, so nothing is left for charging | CRP-003 S-band to 7 W |
| `payload_radiator_degraded` | `T_PAYLOAD` passes 45 °C after ~1 h, FDIR switches the relay off at 60 °C after ~3 h | CRP-004 reduce dissipation, CRP-001 with FCP-003 after the FDIR |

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

- **Orbit.** The Python propagator reproduces the team's C++ propagator (`sim.cpp`, Moon + J2 + Earth + Sun, ERFA ephemerides): position difference below 2 mm after 1, 10, 30, 100 and 250 days (checked against a fresh `sim.cpp` build). This is agreement between two implementations, not accuracy: against a much smaller step, the 60 s step itself is off by about 0.1 km after 30 days and 0.8 km after 95 days. The simulator pre-propagates to its start day with the same 60 s step, so it flies the team's trajectory (a test checks this).
- **Models.** 30 offline tests. Besides the nominal and fault behaviour they check that the wheel momentum is conserved
  without external torque, that unloading uses the propellant that the removed momentum requires, that results do not
  depend on the simulation step, that malformed telecommands are rejected, that every acknowledgement reaches telemetry,
  and that each safe-mode recovery branch leads back to a stable relay service.
- **Database.** `tools/xtce_check.py` parses only the generated XTCE, decodes 3,240 simulator parameter values and encodes all 9 telecommands as Yamcs would; everything matches the simulator.
- **Displays.** The overview was checked in Chrome against live telemetry, including the alarm colours; a test checks that it covers every database parameter and has the widget properties the Yamcs renderer requires.
- **Operations.** All 10 campaign scenarios pass end to end both through Yamcs and with `--backend direct` (reports in `reports/`). A scenario passes only if the expected procedure completed, none was aborted, and the end state was held. In SC-02, SC-03 and SC-06 the trend monitor acted before any limit was crossed. Where a limit was crossed after an advisory, the advisory came 0.8–1.7 h earlier (SC-05, SC-07, SC-10). Loss of array strings or a battery cell is a step change that only the limit alarm can report. Only the deliberately unattended SC-07 and SC-10 reached an on-board FDIR action.
- **Yamcs.** Verified with Yamcs 5.13.7 on macOS (Java 21, arm64): the generated MDB loads without warnings, all six packets are decoded, limit and enumeration alarms fire, and the command verifiers (Accepted / Complete / Failed via `LAST_TC_SEQ` against `/yamcs/cmdHist/ccsds-seqcount`) report on-board completion, on-board rejection with its reason, and the delayed completion of `WHEEL_UNLOAD`. The command sequence count starts from the clock, so after a server restart an old acknowledgement cannot verify a new command. Out-of-range arguments are refused by Yamcs before release. The ground monitor follows Yamcs' per-sample monitoring result rather than the alarm server, because an unacknowledged alarm that returned to normal stays open and a second violation of the same parameter would not show up as a new alarm. Its alarms clear only after the value is back inside the limit by a 2 % deadband.

## Model limits

Lumped thermal nodes, a battery with a fixed resistance and no ageing during a run, a solar-radiation torque that is
constant in the body frame (the attitude itself is not propagated) and a Sun-tracking array without the seasonal 1/r²
change of the solar flux. The mean load in sunlight is about 495 W against a budget of 500 W. No high-order lunar
gravity, solar pressure on the orbit, ground-station visibility from Earth or on-board storage and dump. The goal is
operationally realistic behaviour, not flight-qualified models.

The numbers follow Baseline Freeze v1.0. The later v1.1 draft (750 W array, 440 W operations, other antennas) is not
implemented.

The Maven project in `yamcs/` is based on the official [yamcs/quickstart](https://github.com/yamcs/quickstart).

## Concepts mirrored from operational ground segments

| Here | Typical operational counterpart |
|---|---|
| `db/elfo_db.py` → XTCE | Spacecraft operational database (MIB) maintained in a database tool |
| `ops/fop.py` | Flight operations procedures prepared in a procedure tool, executed by an automation engine |
| Yamcs | Mission control system (SCOS-2000 / EGS-CC class) |
| `sim/elfo_sim.py` + `simctl.py` | Operational spacecraft simulator with simulation-officer fault injection |
| `ops/campaign.py` | Simulation campaigns for flight control team training and procedure validation |
