# ELFO simulation campaign report

Satellite A1, backend `direct`, simulator speed x120, run 2027-01-01 23:21. Times are mission (on-board) time.

| ID | Scenario | Result | Detection | First limit alarm | Response | Recovered |
|---|---|---|---|---|---|---|
| SC-01 | Relay service activation (routine) | **PASS** | - | - | FCP-001 (ok) | +0.33 h |
| SC-02 | Momentum build-up (predictive unloading) | **PASS** | +0.97 h (advisory PREDICT_RW1_SPEED) | - | FCP-002 (ok) | +1.03 h |
| SC-03 | Battery heater nominal line failure | **PASS** | +2.80 h (advisory HEATER_INEFFECTIVE) | - | CRP-002 (ok) | +3.10 h |
| SC-04 | Solar array string loss (3 of 10) | **PASS** | +0.03 h (alarm SA_STRINGS_OK) | +0.03 h | CRP-003 (ok) | +0.60 h |
| SC-05 | Payload radiator degradation | **PASS** | +0.47 h (advisory PREDICT_T_PAYLOAD) | +2.13 h | CRP-004 (ok), CRP-004 (ok), FCP-001 (ok) | +3.70 h |
| SC-06 | Reaction wheel 3 bearing friction | **PASS** | +0.47 h (advisory PREDICT_POINT_ERR) | - | CRP-005 (ok), CRP-005 (ok) | +1.43 h |
| SC-07 | Unattended wheel failure, safe mode recovery | **PASS** | +0.80 h (advisory PREDICT_POINT_ERR) | +2.13 h | CRP-001 (ok) | +11.60 h |
| SC-08 | Earth eclipse pass (325 min, special operations) | **PASS** | +3.73 h (alarm LINK_STATUS) | +3.73 h | FCP-001 (ok) | +11.00 h |
| SC-09 | Battery cell short (8S to 7S) | **PASS** | +0.03 h (alarm BATT_CELLS_OK) | +0.03 h | CRP-003 (ok) | +0.60 h |
| SC-10 | Unattended payload over-temperature | **PASS** | +0.47 h (advisory PREDICT_T_PAYLOAD) | +1.23 h | CRP-001 (ok) | +4.33 h |

Detection is counted from the fault injection (or the scenario start). An advisory is the trend monitor warning before a database limit is crossed.

## SC-01 Relay service activation (routine)

**Objective.** Operator-initiated FCP-001 takes the satellite from NOMINAL to RELAY with all checks GO.

**Set-up.** Start 2030-04-06 00:00, initial state {'mode': 'NOMINAL'}.

**Pass criteria.** `SC_MODE == 'RELAY'`; `PAYLOAD_SERVICE != 'OFF'` (held 1 h) — never: `SC_MODE == 'SAFE'` — must complete: `FCP-001` — no procedure aborted, all checks GO.

**Result: PASS** — all success criteria met and held 1 h.

Range during the run: BATT_SOC 98.19 .. 99.99, T_BATT 9.83 .. 11.84, T_PAYLOAD 7.18 .. 18.43, POINT_ERR 0.02 .. 0.02.

```
22:56:21 [2030-04-06 00:24] OPERATOR  runs FCP-001
          22:56:21 OBT  95.0167 d        >>> FCP-001 Relay service activation
          22:56:21 OBT  95.0167 d 1      CHECK Spacecraft is not in SAFE mode (use CRP-001 first): SC_MODE != 'SAFE'  (SC_MODE=NOMINAL)  [GO]
          22:56:21 OBT  95.0167 d 2      IF    Relay service already active: SC_MODE == 'RELAY'  [FALSE]
          22:56:21 OBT  95.0167 d   2.e1   CHECK No latched FDIR event: FDIR_EVENT == 'NONE'  (FDIR_EVENT=NONE)  [GO]
          22:56:21 OBT  95.0167 d   2.e2   CHECK Battery state of charge at least 60 %: BATT_SOC >= 60  (BATT_SOC=99.134)  [GO]
          22:56:21 OBT  95.0167 d   2.e3   CHECK Payload baseplate within switch-on range: -20 <= T_PAYLOAD <= 40  (T_PAYLOAD=7.793)  [GO]
          22:56:21 OBT  95.0167 d   2.e4   CHECK AOCS in pole pointing: AOCS_MODE == 'POLE_POINTING'  (AOCS_MODE=POLE_POINTING)  [GO]
          22:56:21 OBT  95.0167 d   2.e5   WAIT  Pointing error at most 0.1 deg (Ka beam 1.0 deg): POINT_ERR <= 0.1  [MET]
          22:56:21 OBT  95.0167 d   2.e6   IF    Power subsystem healthy: SA_STRINGS_OK == 10 and BATT_CELLS_OK == 8  [TRUE]
          22:56:21 OBT  95.0181 d     2.e6.1 SEND  SET_S_BAND_POWER {'POWER': 15} - S-band to 15 W per channel  [COMPLETED]
          22:56:22 OBT  95.0194 d   2.e7   SEND  SET_KA_EARTH {'STATE': 'ON'} - Ka-band Earth trunk on  [COMPLETED]
          22:56:23 OBT  95.0208 d   2.e8   SEND  SET_MODE {'MODE': 'RELAY'} - Command RELAY mode  [COMPLETED]
          22:56:23 OBT  95.0208 d   2.e9   WAIT  Mode reported RELAY: SC_MODE == 'RELAY'  [MET]
          22:56:23 OBT  95.0208 d   2.e10  WAIT  Relay service FULL or REDUCED: PAYLOAD_SERVICE != 'OFF'  [MET]
          22:56:23 OBT  95.0208 d   2.e11  WAIT  Link status reported: LINK_STATUS in ('NOMINAL', 'NO_USER', 'DEGRADED')  [MET]
          22:56:23 OBT  95.0208 d   2.e12  CHECK Load within the 550 W budget plus margin: LOAD_POWER <= 600  (LOAD_POWER=459.293)  [GO]
          22:56:23 OBT  95.0208 d        <<< FCP-001 completed  [OK]
```

## SC-02 Momentum build-up (predictive unloading)

**Objective.** The trend monitor predicts RW1 reaching 4500 rpm and unloads (FCP-002) before the limit alarm.

**Set-up.** Start 2030-01-31 00:00, initial state {'rw_speed': [4300, -900, 1200, -600]}.

**Pass criteria.** `max(abs(RW1_SPEED), abs(RW2_SPEED), abs(RW3_SPEED), abs(RW4_SPEED)) < 2000`; `H_TOTAL < 1`; `UNLOAD_ACTIVE == 'NO'` (held 1 h) — never: `SC_MODE == 'SAFE'` — no limit alarm on: `RW1_SPEED`, `RW2_SPEED`, `RW3_SPEED`, `RW4_SPEED` — must complete: `FCP-002` — no procedure aborted.

**Result: PASS** — all success criteria met and held 1 h.

Range during the run: BATT_SOC 96.60 .. 100.00, T_BATT 8.89 .. 11.69, T_PAYLOAD 22.37 .. 23.93, POINT_ERR 0.01 .. 0.08.

```
22:57:30 [2030-01-31 01:08] ADVS ADVISORY  PREDICT_RW1_SPEED 4347 trending +41.9/h, reaches warning limit 4500 in 3.7 h  -> FCP-002
22:57:30 [2030-01-31 01:08] AUTO      starting FCP-002 (trigger: ADVISORY PREDICT_RW1_SPEED)
          22:57:30 OBT  30.0472 d        >>> FCP-002 Reaction wheel momentum unloading
          22:57:30 OBT  30.0472 d 1      CHECK Not in SAFE mode: SC_MODE != 'SAFE'  (SC_MODE=RELAY)  [GO]
          22:57:30 OBT  30.0472 d 2      CHECK Propellant above 12 kg (disposal reserve 10.4 kg): PROP_MASS > 12  (PROP_MASS=18.000)  [GO]
          22:57:30 OBT  30.0472 d 3      CHECK No unloading in progress: UNLOAD_ACTIVE == 'NO'  (UNLOAD_ACTIVE=NO)  [GO]
          22:57:30 OBT  30.0472 d 4      NOTE  Record H_TOTAL before the manoeuvre.
          22:57:31 OBT  30.0500 d 5      SEND  WHEEL_UNLOAD {'DURATION': 120} - Unload for 120 s  [COMPLETED]
          22:57:31 OBT  30.0500 d 6      WAIT  Unloading finished: UNLOAD_ACTIVE == 'NO'  [MET]
          22:57:31 OBT  30.0500 d 7      CHECK All wheels below 2000 rpm: max(abs(RW1_SPEED), abs(RW2_SPEED), abs(RW3_SPEED), abs(RW4_SPEED)) < 2000  (RW1_SPEED=801, RW2_SPEED=-799, RW3_SPEED=799, RW4_SPEED=-799)  [GO]
          22:57:31 OBT  30.0500 d 8      WAIT  Pointing settled: POINT_ERR <= 0.1  [MET]
          22:57:31 OBT  30.0500 d        <<< FCP-002 completed  [OK]
```

## SC-03 Battery heater nominal line failure

**Objective.** "Heater ON but battery cooling" is detected and CRP-002 switches to the redundant line.

**Set-up.** Start 2030-01-31 00:00, fault `battery_heater_fail` injected 30 min after start.

**Pass criteria.** `HTR_BATT_LINE == 'REDUNDANT'`; `T_BATT >= 8` (held 1 h) — never: `SC_MODE == 'SAFE'` — must complete: `CRP-002` — no procedure aborted.

**Result: PASS** — all success criteria met and held 1 h.

Range during the run: BATT_SOC 96.33 .. 100.00, T_BATT 7.34 .. 11.72, T_PAYLOAD 22.34 .. 24.17, POINT_ERR 0.01 .. 0.02.

```
22:58:21 [2030-01-31 00:38] INJECT    battery_heater_fail
22:59:46 [2030-01-31 03:26] ADVS ADVISORY  HEATER_INEFFECTIVE battery heater ON but T_BATT falling -1.15 degC/h  -> CRP-002
22:59:46 [2030-01-31 03:26] AUTO      starting CRP-002 (trigger: ADVISORY HEATER_INEFFECTIVE)
          22:59:46 OBT  30.1431 d        >>> CRP-002 Battery heater line switch-over
          22:59:46 OBT  30.1431 d 1      CHECK Battery below the thermostat band (8-12 degC): T_BATT < 9  (T_BATT=7.336)  [GO]
          22:59:46 OBT  30.1431 d 2      CHECK Heater commanded ON - a failed line is the likely cause: HTR_BATT_STATE == 'ON'  (HTR_BATT_STATE=ON)  [GO]
          22:59:46 OBT  30.1444 d 3      SEND  SELECT_HEATER_LINE {'ZONE': 'BATTERY', 'LINE': 'REDUNDANT'} - Switch to the redundant line  [COMPLETED]
          22:59:46 OBT  30.1444 d 4      IF    Heater not under thermostat control: HTR_BATT_MODE != 'AUTO'  [FALSE]
          22:59:54 OBT  30.1556 d 5      WAIT  Battery back in the thermostat band: T_BATT >= 8  [MET]
          22:59:54 OBT  30.1556 d 6      NOTE  Flag the nominal battery heater line as failed in the spacecraft status log.
          22:59:54 OBT  30.1556 d        <<< CRP-002 completed  [OK]
```

## SC-04 Solar array string loss (3 of 10)

**Objective.** CRP-003 sheds S-band power so the array again covers the load in sunlight, without losing the relay.

**Set-up.** Start 2030-04-06 00:00, fault `sa_string_loss` injected 30 min after start.

**Pass criteria.** `S_BAND_PWR <= 7`; `SC_MODE == 'RELAY'`; `SA_POWER - LOAD_POWER > 0` (held 1 h) — never: `SC_MODE == 'SAFE'` — must complete: `CRP-003` — no procedure aborted.

**Result: PASS** — all success criteria met and held 1 h.

Range during the run: BATT_SOC 97.13 .. 100.00, T_BATT 8.77 .. 11.69, T_PAYLOAD 17.82 .. 23.16, POINT_ERR 0.01 .. 0.02.

```
23:00:47 [2030-04-06 00:44] INJECT    sa_string_loss
23:00:48 [2030-04-06 00:46] CRIT ALARM     SA_STRINGS_OK    value 7 outside (8, 10)  -> CRP-003
23:00:48 [2030-04-06 00:46] AUTO      starting CRP-003 (trigger: ALARM SA_STRINGS_OK)
          23:00:48 OBT  95.0319 d        >>> CRP-003 Negative power balance
          23:00:48 OBT  95.0319 d 1      CHECK Not in SAFE (FDIR already shed the payload): SC_MODE != 'SAFE'  (SC_MODE=RELAY)  [GO]
          23:00:49 OBT  95.0333 d 2      SEND  SET_S_BAND_POWER {'POWER': 7} - S-band to 7 W per channel (saves ~69 W)  [COMPLETED]
          23:01:04 OBT  95.0542 d 3      WAIT  Wait 30 min of mission time  [DONE]
          23:01:04 OBT  95.0542 d 4      WAIT  In full sunlight, so the balance can be judged: MOON_SHADOW == 0 and EARTH_SHADOW == 0  [MET]
          23:01:04 OBT  95.0542 d 5      IF    Still negative in sunlight: SA_POWER - LOAD_POWER < 0  [FALSE]
          23:01:04 OBT  95.0542 d 6      WAIT  State of charge above the critical limit: BATT_SOC > 20  [MET]
          23:01:04 OBT  95.0542 d        <<< CRP-003 completed  [OK]
```

## SC-05 Payload radiator degradation

**Objective.** CRP-004 reduces dissipation before the on-board FDIR switches the payload off at 60 degC.

**Set-up.** Start 2030-01-31 00:00, fault `payload_radiator_degraded` injected 30 min after start.

**Pass criteria.** `T_PAYLOAD < 45`; `SC_MODE == 'RELAY'` (held 1 h) — never: `FDIR_EVENT == 'PAYLOAD_TEMP'` — must complete: `CRP-004` — no procedure aborted.

**Result: PASS** — all success criteria met and held 1 h.

Range during the run: BATT_SOC 96.60 .. 100.00, T_BATT 7.95 .. 12.03, T_PAYLOAD 22.37 .. 48.65, POINT_ERR 0.01 .. 0.02.

```
23:01:57 [2030-01-31 00:40] INJECT    payload_radiator_degraded
23:02:11 [2030-01-31 01:08] ADVS ADVISORY  PREDICT_T_PAYLOAD 33.134 trending +21.3/h, reaches warning limit 45 in 0.6 h  -> CRP-004
23:02:11 [2030-01-31 01:08] AUTO      starting CRP-004 (trigger: ADVISORY PREDICT_T_PAYLOAD)
          23:02:11 OBT  30.0472 d        >>> CRP-004 Payload over-temperature
          23:02:11 OBT  30.0472 d 1      CHECK Payload hot or heating up: T_PAYLOAD > 35  (T_PAYLOAD=33.134)  [NO-GO]
          23:02:11 OBT  30.0486 d 2      SEND  SET_S_BAND_POWER {'POWER': 7} - S-band to 7 W per channel (-45 W dissipation)  [COMPLETED]
          23:02:41 OBT  30.0903 d 3      WAIT  Wait 60 min of mission time  [DONE]
          23:02:41 OBT  30.0903 d 4      IF    Still above 45 degC: T_PAYLOAD > 45  [FALSE]
          23:02:41 OBT  30.0903 d 5      WAIT  Payload below 45 degC: T_PAYLOAD < 45  [MET]
          23:02:41 OBT  30.0903 d        <<< CRP-004 completed  [OK]
23:03:00 [2030-01-31 02:48] WARN ALARM     T_PAYLOAD        value 45.181 outside (-20, 45)  -> CRP-004
23:03:00 [2030-01-31 02:48] AUTO      starting CRP-004 (trigger: ALARM T_PAYLOAD)
          23:03:00 OBT  30.1167 d        >>> CRP-004 Payload over-temperature
          23:03:00 OBT  30.1167 d 1      CHECK Payload hot or heating up: T_PAYLOAD > 35  (T_PAYLOAD=45.181)  [GO]
          23:03:01 OBT  30.1181 d 2      SEND  SET_S_BAND_POWER {'POWER': 7} - S-band to 7 W per channel (-45 W dissipation)  [COMPLETED]
          23:03:31 OBT  30.1597 d 3      WAIT  Wait 60 min of mission time  [DONE]
          23:03:31 OBT  30.1597 d 4      IF    Still above 45 degC: T_PAYLOAD > 45  [TRUE]
          23:03:32 OBT  30.1611 d   4.1    SEND  SET_KA_EARTH {'STATE': 'OFF'} - Ka-band Earth trunk off (-60 W dissipation)  [COMPLETED]
          23:03:32 OBT  30.1611 d   4.2    NOTE  Earth trunk traffic falls back to the other satellites in view.
23:03:34 [2030-01-31 03:56] WARN ALARM     LINK_STATUS      value DEGRADED  -> FCP-001
          23:03:47 OBT  30.1819 d 5      WAIT  Payload below 45 degC: T_PAYLOAD < 45  [MET]
          23:03:47 OBT  30.1819 d        <<< CRP-004 completed  [OK]
23:03:53 [2030-01-31 04:32] AUTO      starting FCP-001 (trigger: ALARM LINK_STATUS)
          23:03:53 OBT  30.1889 d        >>> FCP-001 Relay service activation
          23:03:53 OBT  30.1889 d 1      CHECK Spacecraft is not in SAFE mode (use CRP-001 first): SC_MODE != 'SAFE'  (SC_MODE=RELAY)  [GO]
          23:03:53 OBT  30.1889 d 2      IF    Relay service already active: SC_MODE == 'RELAY'  [TRUE]
          23:03:53 OBT  30.1889 d   2.1    CHECK Link healthy or no user in view: LINK_STATUS in ('NOMINAL', 'NO_USER')  (LINK_STATUS=DEGRADED)  [NO-GO]
          23:03:53 OBT  30.1889 d        <<< FCP-001 completed  [OK]
23:03:54 [2030-01-31 04:36]  OK  ALARM     T_PAYLOAD        back in limits (43.340)
```

## SC-06 Reaction wheel 3 bearing friction

**Objective.** The rising RW3 current is caught and CRP-005 isolates the wheel before the pointing FDIR trips.

**Set-up.** Start 2030-04-06 00:00, fault `rw3_friction` injected 30 min after start.

**Pass criteria.** `RW_ENABLED == 11`; `POINT_ERR < 0.1`; `SC_MODE == 'RELAY'` (held 1 h) — never: `SC_MODE == 'SAFE'` — must complete: `CRP-005` — no procedure aborted.

**Result: PASS** — all success criteria met and held 1 h.

Range during the run: BATT_SOC 97.13 .. 100.00, T_BATT 8.07 .. 11.69, T_PAYLOAD 22.49 .. 24.08, POINT_ERR 0.02 .. 0.09.

```
23:04:41 [2030-04-06 00:44] INJECT    rw3_friction
23:04:55 [2030-04-06 01:12] ADVS ADVISORY  PREDICT_POINT_ERR 0.033 trending +0.0316/h, reaches warning limit 0.1 in 2.1 h  -> CRP-005
23:04:55 [2030-04-06 01:12] AUTO      starting CRP-005 (trigger: ADVISORY PREDICT_POINT_ERR)
          23:04:55 OBT  95.0500 d        >>> CRP-005 Reaction wheel anomaly
          23:04:55 OBT  95.0500 d 1      IF    RW1 current, corrected for its speed, is more than 0.15 A above the other wheels: RW1_CURR - 0.00005 * abs(RW1_SPEED) - max(RW2_CURR - 0.00005 * abs(RW2_SPEED), RW3_CURR - 0.00005 * abs(RW3_SPEED), RW4_CURR - 0.00005 * abs(RW4_SPEED)) > 0.15 and RW_ENABLED & 1  [FALSE]
          23:04:55 OBT  95.0500 d 2      IF    RW2 current, corrected for its speed, is more than 0.15 A above the other wheels: RW2_CURR - 0.00005 * abs(RW2_SPEED) - max(RW1_CURR - 0.00005 * abs(RW1_SPEED), RW3_CURR - 0.00005 * abs(RW3_SPEED), RW4_CURR - 0.00005 * abs(RW4_SPEED)) > 0.15 and RW_ENABLED & 2  [FALSE]
          23:04:55 OBT  95.0500 d 3      IF    RW3 current, corrected for its speed, is more than 0.15 A above the other wheels: RW3_CURR - 0.00005 * abs(RW3_SPEED) - max(RW1_CURR - 0.00005 * abs(RW1_SPEED), RW2_CURR - 0.00005 * abs(RW2_SPEED), RW4_CURR - 0.00005 * abs(RW4_SPEED)) > 0.15 and RW_ENABLED & 4  [FALSE]
          23:04:55 OBT  95.0500 d 4      IF    RW4 current, corrected for its speed, is more than 0.15 A above the other wheels: RW4_CURR - 0.00005 * abs(RW4_SPEED) - max(RW1_CURR - 0.00005 * abs(RW1_SPEED), RW2_CURR - 0.00005 * abs(RW2_SPEED), RW3_CURR - 0.00005 * abs(RW3_SPEED)) > 0.15 and RW_ENABLED & 8  [FALSE]
          23:04:55 OBT  95.0500 d 5      CHECK At least three wheels enabled: bin(RW_ENABLED).count("1") >= 3  (RW_ENABLED=15)  [GO]
          23:04:55 OBT  95.0500 d 6      IF    Pole pointing active (in SAFE the Sun-pointing error is about 2 deg by design): SC_MODE != 'SAFE'  [TRUE]
          23:04:55 OBT  95.0500 d   6.1    WAIT  Pointing back within 0.1 deg: POINT_ERR <= 0.1  [MET]
          23:04:55 OBT  95.0500 d 7      IF    No wheel isolated: RW_ENABLED == 15  [TRUE]
          23:04:55 OBT  95.0500 d   7.1    NOTE  No wheel stands out yet: keep monitoring, the next alarm or advisory runs this procedure again.
          23:04:55 OBT  95.0500 d        <<< CRP-005 completed  [OK]
23:05:23 [2030-04-06 02:08] ADVS ADVISORY  RW3_CURRENT_RISE RW3 current rising +0.100 A/h  -> CRP-005
23:05:23 [2030-04-06 02:08] AUTO      starting CRP-005 (trigger: ADVISORY RW3_CURRENT_RISE)
          23:05:23 OBT  95.0889 d        >>> CRP-005 Reaction wheel anomaly
          23:05:23 OBT  95.0889 d 1      IF    RW1 current, corrected for its speed, is more than 0.15 A above the other wheels: RW1_CURR - 0.00005 * abs(RW1_SPEED) - max(RW2_CURR - 0.00005 * abs(RW2_SPEED), RW3_CURR - 0.00005 * abs(RW3_SPEED), RW4_CURR - 0.00005 * abs(RW4_SPEED)) > 0.15 and RW_ENABLED & 1  [FALSE]
          23:05:23 OBT  95.0889 d 2      IF    RW2 current, corrected for its speed, is more than 0.15 A above the other wheels: RW2_CURR - 0.00005 * abs(RW2_SPEED) - max(RW1_CURR - 0.00005 * abs(RW1_SPEED), RW3_CURR - 0.00005 * abs(RW3_SPEED), RW4_CURR - 0.00005 * abs(RW4_SPEED)) > 0.15 and RW_ENABLED & 2  [FALSE]
          23:05:23 OBT  95.0889 d 3      IF    RW3 current, corrected for its speed, is more than 0.15 A above the other wheels: RW3_CURR - 0.00005 * abs(RW3_SPEED) - max(RW1_CURR - 0.00005 * abs(RW1_SPEED), RW2_CURR - 0.00005 * abs(RW2_SPEED), RW4_CURR - 0.00005 * abs(RW4_SPEED)) > 0.15 and RW_ENABLED & 4  [TRUE]
          23:05:23 OBT  95.0903 d   3.1    SEND  SET_WHEEL {'WHEEL': 3, 'STATE': 'DISABLE'} - Disable RW3, continue on 3 wheels  [COMPLETED]
          23:05:23 OBT  95.0903 d 4      IF    RW4 current, corrected for its speed, is more than 0.15 A above the other wheels: RW4_CURR - 0.00005 * abs(RW4_SPEED) - max(RW1_CURR - 0.00005 * abs(RW1_SPEED), RW2_CURR - 0.00005 * abs(RW2_SPEED), RW3_CURR - 0.00005 * abs(RW3_SPEED)) > 0.15 and RW_ENABLED & 8  [FALSE]
          23:05:23 OBT  95.0903 d 5      CHECK At least three wheels enabled: bin(RW_ENABLED).count("1") >= 3  (RW_ENABLED=11)  [GO]
          23:05:23 OBT  95.0903 d 6      IF    Pole pointing active (in SAFE the Sun-pointing error is about 2 deg by design): SC_MODE != 'SAFE'  [TRUE]
          23:05:23 OBT  95.0903 d   6.1    WAIT  Pointing back within 0.1 deg: POINT_ERR <= 0.1  [MET]
          23:05:23 OBT  95.0903 d 7      IF    No wheel isolated: RW_ENABLED == 15  [FALSE]
          23:05:23 OBT  95.0903 d   7.e1   NOTE  Three-wheel mode: momentum capacity reduced, schedule unloading more often.
          23:05:23 OBT  95.0903 d        <<< CRP-005 completed  [OK]
```

## SC-07 Unattended wheel failure, safe mode recovery

**Objective.** No ground response until the on-board FDIR enters SAFE; CRP-001 then isolates RW3 and restores the relay.

**Set-up.** Start 2030-04-06 00:00, fault `rw3_friction` injected 30 min after start, ground response only when `SC_MODE == 'SAFE'`.

**Pass criteria.** `SC_MODE == 'RELAY'`; `FDIR_EVENT == 'NONE'`; `RW_ENABLED == 11` (held 1 h) — must occur: `FDIR_EVENT == 'POINTING'` — must complete: `CRP-001`, `CRP-005` — no procedure aborted.

**Result: PASS** — all success criteria met and held 1 h.

Range during the run: BATT_SOC 98.65 .. 100.00, T_BATT 7.95 .. 12.00, T_PAYLOAD 10.14 .. 24.26, POINT_ERR 0.02 .. 2.17.

```
23:06:09 [2030-04-06 00:56] INJECT    rw3_friction
23:06:20 [2030-04-06 01:44] ADVS ADVISORY  PREDICT_POINT_ERR 0.053 trending +0.0388/h, reaches warning limit 0.1 in 1.2 h  -> CRP-005
23:06:30 [2030-04-06 02:24] ADVS ADVISORY  RW3_CURRENT_RISE RW3 current rising +0.095 A/h  -> CRP-005
23:06:40 [2030-04-06 03:04] WARN ALARM     POINT_ERR        value 0.109 outside (0, 0.1)  -> CRP-005
23:07:16 [2030-04-06 05:24] ADVS ADVISORY  RW3_CURRENT_RISE RW3 current rising +0.119 A/h  -> CRP-005
23:07:29 [2030-04-06 06:20] WARN ALARM     RW3_CURR         value 0.801 outside (0, 0.8)  -> CRP-005
23:08:01 [2030-04-06 08:24] ADVS ADVISORY  RW3_CURRENT_RISE RW3 current rising +0.119 A/h  -> CRP-005
23:08:06 [2030-04-06 08:48] WARN ALARM     LINK_STATUS      value DEGRADED  -> FCP-001
23:08:19 [2030-04-06 09:40] CRIT ALARM     RW3_CURR         value 1.208 outside (0, 1.2)  -> CRP-005
23:08:31 [2030-04-06 10:28] CRIT ALARM     POINT_ERR        value 0.504 outside (0, 0.5)  -> CRP-005
23:08:34 [2030-04-06 10:40] WARN ALARM     POINT_ERR        value 0.417 outside (0, 0.1)  -> CRP-005
23:08:45 [2030-04-06 11:24] CRIT ALARM     POINT_ERR        value 0.575 outside (0, 0.5)  -> CRP-005
23:08:46 [2030-04-06 11:24] ADVS ADVISORY  RW3_CURRENT_RISE RW3 current rising +0.120 A/h  -> CRP-005
23:08:48 [2030-04-06 11:36] WARN ALARM     POINT_ERR        value 0.449 outside (0, 0.1)  -> CRP-005
23:08:54 [2030-04-06 12:00] CRIT ALARM     POINT_ERR        value 0.563 outside (0, 0.5)  -> CRP-005
23:08:56 [2030-04-06 12:08] CRIT ALARM     SC_MODE          value SAFE  -> CRP-001
23:08:56 [2030-04-06 12:08] AUTO      starting CRP-001 (trigger: ALARM SC_MODE)
23:08:56 [2030-04-06 12:08] CRIT ALARM     FDIR_EVENT       value POINTING  -> CRP-001
          23:08:56 OBT  95.5056 d        >>> CRP-001 Safe mode recovery
          23:08:56 OBT  95.5056 d 1      CHECK Safe mode or FDIR event present: SC_MODE == 'SAFE' or FDIR_EVENT != 'NONE'  (FDIR_EVENT=POINTING, SC_MODE=SAFE)  [GO]
          23:08:56 OBT  95.5056 d 2      NOTE  Read FDIR_EVENT to identify the trigger.
          23:08:56 OBT  95.5056 d 3      IF    Trigger: pointing error: FDIR_EVENT == 'POINTING'  [TRUE]
          23:08:56 OBT  95.5056 d   3.1    CALL  CRP-005 Wheel anomaly isolation
          23:08:56 OBT  95.5056 d            >>> CRP-005 Reaction wheel anomaly
          23:08:56 OBT  95.5056 d     1      IF    RW1 current, corrected for its speed, is more than 0.15 A above the other wheels: RW1_CURR - 0.00005 * abs(RW1_SPEED) - max(RW2_CURR - 0.00005 * abs(RW2_SPEED), RW3_CURR - 0.00005 * abs(RW3_SPEED), RW4_CURR - 0.00005 * abs(RW4_SPEED)) > 0.15 and RW_ENABLED & 1  [FALSE]
          23:08:56 OBT  95.5056 d     2      IF    RW2 current, corrected for its speed, is more than 0.15 A above the other wheels: RW2_CURR - 0.00005 * abs(RW2_SPEED) - max(RW1_CURR - 0.00005 * abs(RW1_SPEED), RW3_CURR - 0.00005 * abs(RW3_SPEED), RW4_CURR - 0.00005 * abs(RW4_SPEED)) > 0.15 and RW_ENABLED & 2  [FALSE]
          23:08:56 OBT  95.5056 d     3      IF    RW3 current, corrected for its speed, is more than 0.15 A above the other wheels: RW3_CURR - 0.00005 * abs(RW3_SPEED) - max(RW1_CURR - 0.00005 * abs(RW1_SPEED), RW2_CURR - 0.00005 * abs(RW2_SPEED), RW4_CURR - 0.00005 * abs(RW4_SPEED)) > 0.15 and RW_ENABLED & 4  [TRUE]
23:08:57 [2030-04-06 12:12]  OK  ALARM     RW3_CURR         back in limits (0.000)
          23:08:57 OBT  95.5083 d       3.1    SEND  SET_WHEEL {'WHEEL': 3, 'STATE': 'DISABLE'} - Disable RW3, continue on 3 wheels  [COMPLETED]
          23:08:57 OBT  95.5083 d     4      IF    RW4 current, corrected for its speed, is more than 0.15 A above the other wheels: RW4_CURR - 0.00005 * abs(RW4_SPEED) - max(RW1_CURR - 0.00005 * abs(RW1_SPEED), RW2_CURR - 0.00005 * abs(RW2_SPEED), RW3_CURR - 0.00005 * abs(RW3_SPEED)) > 0.15 and RW_ENABLED & 8  [FALSE]
          23:08:57 OBT  95.5083 d     5      CHECK At least three wheels enabled: bin(RW_ENABLED).count("1") >= 3  (RW_ENABLED=11)  [GO]
          23:08:57 OBT  95.5083 d     6      IF    Pole pointing active (in SAFE the Sun-pointing error is about 2 deg by design): SC_MODE != 'SAFE'  [FALSE]
          23:08:57 OBT  95.5083 d     7      IF    No wheel isolated: RW_ENABLED == 15  [FALSE]
          23:08:57 OBT  95.5083 d       7.e1   NOTE  Three-wheel mode: momentum capacity reduced, schedule unloading more often.
          23:08:57 OBT  95.5083 d            <<< CRP-005 completed  [OK]
          23:08:57 OBT  95.5083 d   3.2    IF    A wheel is at its speed limit: max(abs(RW1_SPEED), abs(RW2_SPEED), abs(RW3_SPEED), abs(RW4_SPEED)) > 5500  [FALSE]
          23:08:57 OBT  95.5083 d 4      IF    Trigger: battery temperature: FDIR_EVENT == 'BATT_TEMP'  [FALSE]
          23:08:57 OBT  95.5083 d 5      IF    Trigger: battery discharged: FDIR_EVENT in ('LOW_SOC', 'UNDERVOLTAGE')  [FALSE]
          23:08:57 OBT  95.5083 d 6      IF    Trigger: payload over-temperature (relay already off): FDIR_EVENT == 'PAYLOAD_TEMP'  [FALSE]
23:08:58 [2030-04-06 12:16]  OK  ALARM     FDIR_EVENT       back in limits (NONE)
23:08:58 [2030-04-06 12:16]  OK  ALARM     LINK_STATUS      back in limits (OFF)
          23:08:58 OBT  95.5111 d   6.e1   SEND  CLEAR_FDIR  - Clear the latched FDIR event  [COMPLETED]
          23:08:58 OBT  95.5111 d   6.e2   IF    Still in SAFE: SC_MODE == 'SAFE'  [TRUE]
23:08:59 [2030-04-06 12:20]  OK  ALARM     SC_MODE          back in limits (NOMINAL)
          23:08:59 OBT  95.5139 d     6.e2.1 SEND  SET_MODE {'MODE': 'NOMINAL'} - Command NOMINAL mode  [COMPLETED]
          23:08:59 OBT  95.5139 d     6.e2.2 WAIT  AOCS back in pole pointing: AOCS_MODE == 'POLE_POINTING'  [MET]
          23:08:59 OBT  95.5139 d   6.e3   WAIT  Pointing error at most 0.1 deg: POINT_ERR <= 0.1  [MET]
          23:08:59 OBT  95.5139 d   6.e4   CALL  FCP-001 Restore the relay service
          23:08:59 OBT  95.5139 d            >>> FCP-001 Relay service activation
          23:08:59 OBT  95.5139 d     1      CHECK Spacecraft is not in SAFE mode (use CRP-001 first): SC_MODE != 'SAFE'  (SC_MODE=NOMINAL)  [GO]
          23:08:59 OBT  95.5139 d     2      IF    Relay service already active: SC_MODE == 'RELAY'  [FALSE]
          23:08:59 OBT  95.5139 d       2.e1   CHECK No latched FDIR event: FDIR_EVENT == 'NONE'  (FDIR_EVENT=NONE)  [GO]
          23:08:59 OBT  95.5139 d       2.e2   CHECK Battery state of charge at least 60 %: BATT_SOC >= 60  (BATT_SOC=100.000)  [GO]
          23:08:59 OBT  95.5139 d       2.e3   CHECK Payload baseplate within switch-on range: -20 <= T_PAYLOAD <= 40  (T_PAYLOAD=14.588)  [GO]
          23:08:59 OBT  95.5139 d       2.e4   CHECK AOCS in pole pointing: AOCS_MODE == 'POLE_POINTING'  (AOCS_MODE=POLE_POINTING)  [GO]
          23:08:59 OBT  95.5139 d       2.e5   WAIT  Pointing error at most 0.1 deg (Ka beam 1.0 deg): POINT_ERR <= 0.1  [MET]
          23:08:59 OBT  95.5139 d       2.e6   IF    Power subsystem healthy: SA_STRINGS_OK == 10 and BATT_CELLS_OK == 8  [TRUE]
          23:09:00 OBT  95.5167 d         2.e6.1 SEND  SET_S_BAND_POWER {'POWER': 15} - S-band to 15 W per channel  [COMPLETED]
23:09:01 [2030-04-06 12:28]  OK  ALARM     POINT_ERR        back in limits (0.048)
          23:09:01 OBT  95.5194 d       2.e7   SEND  SET_KA_EARTH {'STATE': 'ON'} - Ka-band Earth trunk on  [COMPLETED]
          23:09:02 OBT  95.5222 d       2.e8   SEND  SET_MODE {'MODE': 'RELAY'} - Command RELAY mode  [COMPLETED]
          23:09:02 OBT  95.5222 d       2.e9   WAIT  Mode reported RELAY: SC_MODE == 'RELAY'  [MET]
          23:09:02 OBT  95.5222 d       2.e10  WAIT  Relay service FULL or REDUCED: PAYLOAD_SERVICE != 'OFF'  [MET]
          23:09:02 OBT  95.5222 d       2.e11  WAIT  Link status reported: LINK_STATUS in ('NOMINAL', 'NO_USER', 'DEGRADED')  [MET]
          23:09:02 OBT  95.5222 d       2.e12  CHECK Load within the 550 W budget plus margin: LOAD_POWER <= 600  (LOAD_POWER=516.693)  [GO]
          23:09:02 OBT  95.5222 d            <<< FCP-001 completed  [OK]
          23:09:02 OBT  95.5222 d        <<< CRP-001 completed  [OK]
```

## SC-08 Earth eclipse pass (325 min, special operations)

**Objective.** The longest shadow of the year passes in reduced service with the battery above 40 % and no FDIR, and full service returns after it.

**Set-up.** Start 2030-11-10 00:00.

**Pass criteria.** `SC_MODE == 'RELAY'`; `PAYLOAD_SERVICE == 'FULL'`; `S_BAND_PWR == 15`; `EARTH_SHADOW == 0`; `SA_POWER - LOAD_POWER > 0` (at the end) — must occur: `EARTH_SHADOW == 1` — never: `SC_MODE == 'SAFE'`, `BATT_SOC < 40` — no procedure aborted.

**Result: PASS** — event seen, end state met after the observation window.

Range during the run: BATT_SOC 58.11 .. 100.00, T_BATT 7.95 .. 12.06, T_PAYLOAD -14.96 .. 24.11, EARTH_SHADOW 0.00 .. 1.00.

```
23:11:22 [2030-11-10 03:54] WARN ALARM     LINK_STATUS      value DEGRADED  -> FCP-001
23:11:22 [2030-11-10 03:54] AUTO      starting FCP-001 (trigger: ALARM LINK_STATUS)
          23:11:22 OBT 313.1625 d        >>> FCP-001 Relay service activation
          23:11:22 OBT 313.1625 d 1      CHECK Spacecraft is not in SAFE mode (use CRP-001 first): SC_MODE != 'SAFE'  (SC_MODE=RELAY)  [GO]
          23:11:22 OBT 313.1625 d 2      IF    Relay service already active: SC_MODE == 'RELAY'  [TRUE]
          23:11:22 OBT 313.1625 d   2.1    CHECK Link healthy or no user in view: LINK_STATUS in ('NOMINAL', 'NO_USER')  (LINK_STATUS=DEGRADED)  [NO-GO]
          23:11:22 OBT 313.1625 d        <<< FCP-001 completed  [OK]
23:14:04 [2030-11-10 09:18]  OK  ALARM     LINK_STATUS      back in limits (NOMINAL)
```

## SC-09 Battery cell short (8S to 7S)

**Objective.** CRP-003 reduces the load on the weakened battery and the relay service continues.

**Set-up.** Start 2030-04-06 00:00, fault `battery_cell_short` injected 30 min after start.

**Pass criteria.** `BATT_CELLS_OK == 7`; `S_BAND_PWR <= 7`; `SC_MODE == 'RELAY'`; `BATT_VOLT > 27` (held 1 h) — never: `SC_MODE == 'SAFE'` — must complete: `CRP-003` — no procedure aborted.

**Result: PASS** — all success criteria met and held 1 h.

Range during the run: BATT_SOC 96.87 .. 100.00, T_BATT 8.80 .. 11.69, T_PAYLOAD 17.85 .. 23.10, POINT_ERR 0.01 .. 0.02.

```
23:15:23 [2030-04-06 00:42] INJECT    battery_cell_short
23:15:23 [2030-04-06 00:44] CRIT ALARM     BATT_CELLS_OK    value 7 outside (8, 8)  -> CRP-003
23:15:23 [2030-04-06 00:44] AUTO      starting CRP-003 (trigger: ALARM BATT_CELLS_OK)
          23:15:23 OBT  95.0306 d        >>> CRP-003 Negative power balance
          23:15:23 OBT  95.0306 d 1      CHECK Not in SAFE (FDIR already shed the payload): SC_MODE != 'SAFE'  (SC_MODE=RELAY)  [GO]
          23:15:24 OBT  95.0319 d 2      SEND  SET_S_BAND_POWER {'POWER': 7} - S-band to 7 W per channel (saves ~69 W)  [COMPLETED]
          23:15:39 OBT  95.0528 d 3      WAIT  Wait 30 min of mission time  [DONE]
          23:15:39 OBT  95.0528 d 4      WAIT  In full sunlight, so the balance can be judged: MOON_SHADOW == 0 and EARTH_SHADOW == 0  [MET]
          23:15:39 OBT  95.0528 d 5      IF    Still negative in sunlight: SA_POWER - LOAD_POWER < 0  [FALSE]
          23:15:39 OBT  95.0528 d 6      WAIT  State of charge above the critical limit: BATT_SOC > 20  [MET]
          23:15:39 OBT  95.0528 d        <<< CRP-003 completed  [OK]
```

## SC-10 Unattended payload over-temperature

**Objective.** No ground response until the on-board FDIR switches the relay off at 60 degC; CRP-001 then restores it at reduced power, and with the radiator still degraded the payload stays cool.

**Set-up.** Start 2030-01-31 00:00, fault `payload_radiator_degraded` injected 30 min after start, ground response only when `FDIR_EVENT != 'NONE'`.

**Pass criteria.** `SC_MODE == 'RELAY'`; `FDIR_EVENT == 'NONE'`; `T_PAYLOAD < 45` (held 6 h) — must occur: `FDIR_EVENT == 'PAYLOAD_TEMP'` — must complete: `CRP-001`, `CRP-004`, `FCP-003` — no procedure aborted.

**Result: PASS** — all success criteria met and held 6 h.

Range during the run: BATT_SOC 96.60 .. 100.00, T_BATT 7.88 .. 12.03, T_PAYLOAD 22.37 .. 59.94, POINT_ERR 0.01 .. 0.02.

```
23:16:31 [2030-01-31 00:40] INJECT    payload_radiator_degraded
23:16:45 [2030-01-31 01:08] ADVS ADVISORY  PREDICT_T_PAYLOAD 33.134 trending +21.3/h, reaches warning limit 45 in 0.6 h  -> CRP-004
23:17:08 [2030-01-31 01:54] WARN ALARM     T_PAYLOAD        value 45.059 outside (-20, 45)  -> CRP-004
23:17:40 [2030-01-31 02:58] CRIT ALARM     T_PAYLOAD        value 55.198 outside (-30, 55)  -> CRP-004
23:18:06 [2030-01-31 03:50] WARN ALARM     FDIR_EVENT       value PAYLOAD_TEMP  -> CRP-001
23:18:06 [2030-01-31 03:50] AUTO      starting CRP-001 (trigger: ALARM FDIR_EVENT)
          23:18:06 OBT  30.1597 d        >>> CRP-001 Safe mode recovery
          23:18:06 OBT  30.1597 d 1      CHECK Safe mode or FDIR event present: SC_MODE == 'SAFE' or FDIR_EVENT != 'NONE'  (FDIR_EVENT=PAYLOAD_TEMP, SC_MODE=NOMINAL)  [GO]
          23:18:06 OBT  30.1597 d 2      NOTE  Read FDIR_EVENT to identify the trigger.
          23:18:06 OBT  30.1597 d 3      IF    Trigger: pointing error: FDIR_EVENT == 'POINTING'  [FALSE]
          23:18:06 OBT  30.1597 d 4      IF    Trigger: battery temperature: FDIR_EVENT == 'BATT_TEMP'  [FALSE]
          23:18:06 OBT  30.1597 d 5      IF    Trigger: battery discharged: FDIR_EVENT in ('LOW_SOC', 'UNDERVOLTAGE')  [FALSE]
          23:18:06 OBT  30.1597 d 6      IF    Trigger: payload over-temperature (relay already off): FDIR_EVENT == 'PAYLOAD_TEMP'  [TRUE]
          23:18:06 OBT  30.1597 d   6.1    CALL  CRP-004 
          23:18:06 OBT  30.1597 d            >>> CRP-004 Payload over-temperature
          23:18:06 OBT  30.1597 d     1      CHECK Payload hot or heating up: T_PAYLOAD > 35  (T_PAYLOAD=59.291)  [GO]
          23:18:07 OBT  30.1611 d     2      SEND  SET_S_BAND_POWER {'POWER': 7} - S-band to 7 W per channel (-45 W dissipation)  [COMPLETED]
23:18:11 [2030-01-31 04:00] WARN ALARM     T_PAYLOAD        value 52.769 outside (-20, 45)  -> CRP-004
23:18:19 [2030-01-31 04:16]  OK  ALARM     T_PAYLOAD        back in limits (43.401)
          23:18:37 OBT  30.2028 d     3      WAIT  Wait 60 min of mission time  [DONE]
          23:18:37 OBT  30.2028 d     4      IF    Still above 45 degC: T_PAYLOAD > 45  [FALSE]
          23:18:37 OBT  30.2028 d     5      WAIT  Payload below 45 degC: T_PAYLOAD < 45  [MET]
          23:18:37 OBT  30.2028 d            <<< CRP-004 completed  [OK]
23:18:38 [2030-01-31 04:54]  OK  ALARM     FDIR_EVENT       back in limits (NONE)
          23:18:38 OBT  30.2042 d   6.2    SEND  CLEAR_FDIR  - Clear the latched FDIR event  [COMPLETED]
          23:18:38 OBT  30.2042 d   6.3    CALL  FCP-003 Return to the relay service at reduced power
          23:18:38 OBT  30.2042 d            >>> FCP-003 Relay service activation, reduced power
          23:18:38 OBT  30.2042 d     1      CHECK Spacecraft in NOMINAL mode: SC_MODE == 'NOMINAL'  (SC_MODE=NOMINAL)  [GO]
          23:18:38 OBT  30.2042 d     2      CHECK No latched FDIR event: FDIR_EVENT == 'NONE'  (FDIR_EVENT=NONE)  [GO]
          23:18:38 OBT  30.2042 d     3      CHECK Battery state of charge at least 60 %: BATT_SOC >= 60  (BATT_SOC=100.000)  [GO]
          23:18:38 OBT  30.2042 d     4      CHECK Payload baseplate within switch-on range: -20 <= T_PAYLOAD <= 40  (T_PAYLOAD=25.976)  [GO]
          23:18:38 OBT  30.2042 d     5      CHECK AOCS in pole pointing: AOCS_MODE == 'POLE_POINTING'  (AOCS_MODE=POLE_POINTING)  [GO]
          23:18:38 OBT  30.2042 d     6      WAIT  Pointing error at most 0.1 deg (Ka beam 1.0 deg): POINT_ERR <= 0.1  [MET]
          23:18:39 OBT  30.2056 d     7      SEND  SET_S_BAND_POWER {'POWER': 7} - S-band to 7 W per channel  [COMPLETED]
          23:18:40 OBT  30.2069 d     8      SEND  SET_KA_EARTH {'STATE': 'OFF'} - Ka-band Earth trunk off  [COMPLETED]
          23:18:41 OBT  30.2083 d     9      SEND  SET_MODE {'MODE': 'RELAY'} - Command RELAY mode  [COMPLETED]
          23:18:41 OBT  30.2083 d     10     WAIT  Mode reported RELAY: SC_MODE == 'RELAY'  [MET]
          23:18:41 OBT  30.2083 d     11     WAIT  Relay service FULL or REDUCED: PAYLOAD_SERVICE != 'OFF'  [MET]
          23:18:41 OBT  30.2083 d     12     WAIT  Link status reported: LINK_STATUS in ('NOMINAL', 'NO_USER', 'DEGRADED')  [MET]
          23:18:41 OBT  30.2083 d     13     CHECK Load within the 550 W budget plus margin: LOAD_POWER <= 600  (LOAD_POWER=310.849)  [GO]
          23:18:41 OBT  30.2083 d     14     NOTE  Earth trunk traffic falls back to the other satellites in view. Full power only after the fault is cleared.
          23:18:41 OBT  30.2083 d            <<< FCP-003 completed  [OK]
          23:18:41 OBT  30.2083 d        <<< CRP-001 completed  [OK]
23:18:43 [2030-01-31 05:04] WARN ALARM     LINK_STATUS      value DEGRADED  -> FCP-001
```
