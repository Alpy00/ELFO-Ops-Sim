# ELFO Flight Operations Procedures

Generated from `ops/fop.py` (database 1.0.0). The same definitions are executed by `ops/run_procedure.py` and by the alarm monitor in automatic mode.

| ID | Title | Trigger |
|---|---|---|
| FCP-001 | Relay service activation | Routine, after commissioning or after a safe-mode recovery. Also recommended on LINK_STATUS alarms. |
| FCP-002 | Reaction wheel momentum unloading | Any wheel above 4500 rpm (warning) or predicted to reach it within 6 h. |
| CRP-001 | Safe mode recovery | SC_MODE = SAFE or FDIR_EVENT not NONE. |
| CRP-002 | Battery heater line switch-over | T_BATT below 5 degC, or heater ON while the battery keeps cooling (monitor advisory). |
| CRP-003 | Negative power balance | SA_STRINGS_OK or BATT_CELLS_OK below nominal, BATT_SOC low, or power negative in sunlight. |
| CRP-004 | Payload over-temperature | T_PAYLOAD above 45 degC. |
| CRP-005 | Reaction wheel anomaly | RWx_CURR above 0.8 A, rising wheel current, or POINT_ERR above 0.1 deg. |

## FCP-001 Relay service activation

**Purpose.** Bring the satellite from NOMINAL to RELAY and confirm the surface and Earth links.

**Trigger.** Routine, after commissioning or after a safe-mode recovery. Also recommended on LINK_STATUS alarms.

| Step | Type | Action | Condition / command | Verification |
|---|---|---|---|---|
| 1 | Check | Spacecraft is not in SAFE mode (use CRP-001 first) | `SC_MODE != 'SAFE'` | abort if false |
| 2 | If | Relay service already active | `SC_MODE == 'RELAY'` | |
| 2.1 | Check | Link healthy or no user in view | `LINK_STATUS in ('NOMINAL', 'NO_USER')` | warn only |
| 2 | Else | | | |
| 2.e1 | Check | No latched FDIR event | `FDIR_EVENT == 'NONE'` | abort if false |
| 2.e2 | Check | Battery state of charge at least 60 % | `BATT_SOC >= 60` | abort if false |
| 2.e3 | Check | Payload baseplate within switch-on range | `-20 <= T_PAYLOAD <= 40` | abort if false |
| 2.e4 | Check | AOCS in pole pointing | `AOCS_MODE == 'POLE_POINTING'` | abort if false |
| 2.e5 | Wait | Pointing error at most 0.1 deg (Ka beam 1.0 deg) | `POINT_ERR <= 0.1` | timeout 120 s |
| 2.e6 | Send | S-band to 15 W per channel | `SET_S_BAND_POWER(POWER=15)` | complete verifier |
| 2.e7 | Send | Ka-band Earth trunk on | `SET_KA_EARTH(STATE=ON)` | complete verifier |
| 2.e8 | Send | Command RELAY mode | `SET_MODE(MODE=RELAY)` | complete verifier |
| 2.e9 | Wait | Mode reported RELAY | `SC_MODE == 'RELAY'` | timeout 30 s |
| 2.e10 | Wait | Relay service FULL or REDUCED | `PAYLOAD_SERVICE != 'OFF'` | timeout 30 s |
| 2.e11 | Wait | Link status reported | `LINK_STATUS in ('NOMINAL', 'NO_USER', 'DEGRADED')` | timeout 60 s |
| 2.e12 | Check | Load within the 550 W budget plus margin | `LOAD_POWER <= 600` | warn only |

## FCP-002 Reaction wheel momentum unloading

**Purpose.** Remove stored momentum with the thrusters before any wheel reaches its speed limit.

**Trigger.** Any wheel above 4500 rpm (warning) or predicted to reach it within 6 h.

| Step | Type | Action | Condition / command | Verification |
|---|---|---|---|---|
| 1 | Check | Not in SAFE mode | `SC_MODE != 'SAFE'` | abort if false |
| 2 | Check | Propellant above 12 kg (disposal reserve 10.4 kg) | `PROP_MASS > 12` | abort if false |
| 3 | Check | No unloading in progress | `UNLOAD_ACTIVE == 'NO'` | abort if false |
| 4 | Note | Record H_TOTAL before the manoeuvre. | | |
| 5 | Send | Unload for 120 s | `WHEEL_UNLOAD(DURATION=120)` | complete verifier |
| 6 | Wait | Unloading finished | `UNLOAD_ACTIVE == 'NO'` | timeout 120 s |
| 7 | Check | All wheels below 2000 rpm | `max(abs(RW1_SPEED), abs(RW2_SPEED), abs(RW3_SPEED), abs(RW4_SPEED)) < 2000` | abort if false |
| 8 | Wait | Pointing settled | `POINT_ERR <= 0.1` | timeout 120 s |

## CRP-001 Safe mode recovery

**Purpose.** Identify why the on-board FDIR entered SAFE, isolate the cause, return to NOMINAL and then RELAY.

**Trigger.** SC_MODE = SAFE or FDIR_EVENT not NONE.

| Step | Type | Action | Condition / command | Verification |
|---|---|---|---|---|
| 1 | Check | Safe mode or FDIR event present | `SC_MODE == 'SAFE' or FDIR_EVENT != 'NONE'` | abort if false |
| 2 | Note | Read FDIR_EVENT to identify the trigger. | | |
| 3 | If | Trigger: pointing error | `FDIR_EVENT == 'POINTING'` | |
| 3.1 | Call | Wheel anomaly isolation | CRP-005 | |
| 4 | If | Trigger: battery temperature | `FDIR_EVENT == 'BATT_TEMP'` | |
| 4.1 | Send | Battery heater to redundant line | `SELECT_HEATER_LINE(ZONE=BATTERY, LINE=REDUNDANT)` | complete verifier |
| 4.2 | Wait | Battery back above 5 degC | `T_BATT >= 5` | timeout 600 s |
| 5 | If | Trigger: low state of charge | `FDIR_EVENT == 'LOW_SOC'` | |
| 5.1 | Wait | Recharge to 60 % in SAFE mode | `BATT_SOC >= 60` | timeout 900 s |
| 6 | If | Trigger: payload over-temperature | `FDIR_EVENT == 'PAYLOAD_TEMP'` | |
| 6.1 | Call |  | CRP-004 | |
| 7 | Send | Clear the latched FDIR event | `CLEAR_FDIR()` | complete verifier |
| 8 | If | Still in SAFE | `SC_MODE == 'SAFE'` | |
| 8.1 | Send | Command NOMINAL mode | `SET_MODE(MODE=NOMINAL)` | complete verifier |
| 8.2 | Wait | AOCS back in pole pointing | `AOCS_MODE == 'POLE_POINTING'` | timeout 60 s |
| 9 | Wait | Pointing error at most 0.1 deg | `POINT_ERR <= 0.1` | timeout 180 s |
| 10 | Call | Restore the relay service | FCP-001 | |

## CRP-002 Battery heater line switch-over

**Purpose.** Recover battery thermal control when the active heater line has failed.

**Trigger.** T_BATT below 5 degC, or heater ON while the battery keeps cooling (monitor advisory).

| Step | Type | Action | Condition / command | Verification |
|---|---|---|---|---|
| 1 | Check | Battery below the thermostat band (8-12 degC) | `T_BATT < 9` | abort if false |
| 2 | Check | Heater commanded ON - a failed line is the likely cause | `HTR_BATT_STATE == 'ON'` | warn only |
| 3 | Send | Switch to the redundant line | `SELECT_HEATER_LINE(ZONE=BATTERY, LINE=REDUNDANT)` | complete verifier |
| 4 | If | Heater not under thermostat control | `HTR_BATT_MODE != 'AUTO'` | |
| 4.1 | Send | Heater to AUTO | `SET_HEATER(ZONE=BATTERY, STATE=AUTO)` | complete verifier |
| 5 | Wait | Battery back in the thermostat band | `T_BATT >= 8` | timeout 600 s |
| 6 | Note | Flag the nominal battery heater line as failed in the spacecraft status log. | | |

## CRP-003 Negative power balance

**Purpose.** Restore a positive energy balance after a loss of array power or a battery anomaly.

**Trigger.** SA_STRINGS_OK or BATT_CELLS_OK below nominal, BATT_SOC low, or power negative in sunlight.

| Step | Type | Action | Condition / command | Verification |
|---|---|---|---|---|
| 1 | Check | Not in SAFE (FDIR already shed the payload) | `SC_MODE != 'SAFE'` | abort if false |
| 2 | Send | S-band to 7 W per channel (saves ~69 W) | `SET_S_BAND_POWER(POWER=7)` | complete verifier |
| 3 | Wait | Wait 30 min of mission time | mission time +30 min | |
| 4 | If | Still negative in sunlight | `MOON_SHADOW == 0 and EARTH_SHADOW == 0 and SA_POWER - LOAD_POWER < 0` | |
| 4.1 | Send | Shed the relay payload (service interruption) | `SET_MODE(MODE=NOMINAL)` | complete verifier |
| 4.2 | Note | Escalate to the flight director: relay service suspended on this satellite. | | |
| 5 | Wait | State of charge above the critical limit | `BATT_SOC > 20` | timeout 60 s |

## CRP-004 Payload over-temperature

**Purpose.** Reduce payload dissipation before the on-board FDIR switches the relay off at 60 degC.

**Trigger.** T_PAYLOAD above 45 degC.

| Step | Type | Action | Condition / command | Verification |
|---|---|---|---|---|
| 1 | Check | Payload hot or heating up | `T_PAYLOAD > 35` | warn only |
| 2 | Send | S-band to 7 W per channel (-46 W dissipation) | `SET_S_BAND_POWER(POWER=7)` | complete verifier |
| 3 | Wait | Wait 60 min of mission time | mission time +60 min | |
| 4 | If | Still above 45 degC | `T_PAYLOAD > 45` | |
| 4.1 | Send | Ka-band Earth trunk off (-60 W dissipation) | `SET_KA_EARTH(STATE=OFF)` | complete verifier |
| 4.2 | Note | Earth trunk traffic falls back to the other satellites in view. | | |
| 5 | Wait | Payload below 45 degC | `T_PAYLOAD < 45` | timeout 900 s |

## CRP-005 Reaction wheel anomaly

**Purpose.** Isolate a wheel whose motor current rises (bearing friction) and continue on three wheels.

**Trigger.** RWx_CURR above 0.8 A, rising wheel current, or POINT_ERR above 0.1 deg.

| Step | Type | Action | Condition / command | Verification |
|---|---|---|---|---|
| 1 | If | RW1 current is more than 0.15 A above the other wheels | `RW1_CURR - max(RW2_CURR, RW3_CURR, RW4_CURR) > 0.15 and RW_ENABLED & 1` | |
| 1.1 | Send | Disable RW1, continue on 3 wheels | `SET_WHEEL(WHEEL=1, STATE=DISABLE)` | complete verifier |
| 2 | If | RW2 current is more than 0.15 A above the other wheels | `RW2_CURR - max(RW1_CURR, RW3_CURR, RW4_CURR) > 0.15 and RW_ENABLED & 2` | |
| 2.1 | Send | Disable RW2, continue on 3 wheels | `SET_WHEEL(WHEEL=2, STATE=DISABLE)` | complete verifier |
| 3 | If | RW3 current is more than 0.15 A above the other wheels | `RW3_CURR - max(RW1_CURR, RW2_CURR, RW4_CURR) > 0.15 and RW_ENABLED & 4` | |
| 3.1 | Send | Disable RW3, continue on 3 wheels | `SET_WHEEL(WHEEL=3, STATE=DISABLE)` | complete verifier |
| 4 | If | RW4 current is more than 0.15 A above the other wheels | `RW4_CURR - max(RW1_CURR, RW2_CURR, RW3_CURR) > 0.15 and RW_ENABLED & 8` | |
| 4.1 | Send | Disable RW4, continue on 3 wheels | `SET_WHEEL(WHEEL=4, STATE=DISABLE)` | complete verifier |
| 5 | Check | At least three wheels enabled | `bin(RW_ENABLED).count("1") >= 3` | abort if false |
| 6 | If | Pole pointing active (in SAFE the Sun-pointing error is about 2 deg by design) | `SC_MODE != 'SAFE'` | |
| 6.1 | Wait | Pointing back within 0.1 deg | `POINT_ERR <= 0.1` | timeout 180 s |
| 7 | Note | Three-wheel mode: momentum capacity reduced, schedule unloading more often. | | |
