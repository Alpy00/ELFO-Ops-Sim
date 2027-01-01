# ELFO operational database 1.1.0

Generated from `db/elfo_db.py`, the single source of the Yamcs XTCE database, the simulator codec and this document. W = warning (in-limit range), C = critical (in-limit range).

## Telemetry packets

| APID | Packet | Content | Parameters | Bytes |
|---|---|---|---|---|
| 100 | HK_SYSTEM | On-board computer, modes, command acknowledgement and FDIR | 13 | 28 |
| 101 | HK_EPS | Electrical power: solar array, battery, bus | 11 | 38 |
| 102 | HK_THERMAL | Thermal control: thermistors and heater lines | 15 | 31 |
| 103 | HK_AOCS | Attitude control, reaction wheels, propulsion | 16 | 53 |
| 104 | HK_PAYLOAD | Relay payload: links, margins and throughput | 15 | 54 |
| 105 | HK_ORBIT | Orbit state (Moon-centred, J2000 equatorial axes) | 11 | 50 |

## Parameters

| Mnemonic | Packet | Raw | Engineering | Unit | Calibration | Limits | Procedure | Description |
|---|---|---|---|---|---|---|---|---|
| OBT | HK_SYSTEM | u32 | int | s |  |  |  | On-board time, seconds since 2030-01-01T00:00 TT |
| SC_MODE | HK_SYSTEM | u8 | enum SC_MODE |  |  | C SAFE | CRP-001 | Spacecraft mode |
| PAYLOAD_SERVICE | HK_SYSTEM | u8 | enum SERVICE |  |  |  |  | Relay service level |
| TC_ACC_CNT | HK_SYSTEM | u16 | int |  |  |  |  | Accepted telecommand counter |
| TC_REJ_CNT | HK_SYSTEM | u16 | int |  |  |  |  | Rejected telecommand counter |
| LAST_TC_OPCODE | HK_SYSTEM | u8 | int |  |  |  |  | Opcode of the last telecommand received |
| LAST_TC_SEQ | HK_SYSTEM | u16 | int |  |  |  |  | CCSDS sequence count of the last telecommand |
| LAST_TC_STATUS | HK_SYSTEM | u8 | enum TC_STATUS |  |  |  |  | Execution status of the last telecommand |
| LAST_TC_REASON | HK_SYSTEM | u8 | enum TC_REASON |  |  |  |  | Rejection reason of the last telecommand |
| FDIR_EVENT | HK_SYSTEM | u8 | enum FDIR_EVENT |  |  | C LOW_SOC<br>C BATT_TEMP<br>C POINTING<br>W PAYLOAD_TEMP<br>C UNDERVOLTAGE | CRP-001 | Last on-board FDIR event (latched until cleared) |
| FDIR_SAFE_CNT | HK_SYSTEM | u8 | int |  |  |  |  | Number of autonomous safe-mode entries |
| CPU_LOAD | HK_SYSTEM | u8 | int | % |  | W 0 .. 80<br>C 0 .. 95 |  | OBC processor load |
| TM_PKT_CNT | HK_SYSTEM | u32 | int |  |  |  |  | Telemetry packets generated |
| SA_POWER | HK_EPS | f32 | float | W |  |  |  | Solar array power available (before the shunt regulator) |
| LOAD_POWER | HK_EPS | f32 | float | W |  |  |  | Total spacecraft load |
| BATT_SOC | HK_EPS | f32 | float | % |  | W 35 .. 101<br>C 20 .. 101 | CRP-003 (low) | Battery state of charge |
| BATT_VOLT | HK_EPS | u16 | float | V | 0.001·x^1 | W 27.0 .. 33.4<br>C 25.6 .. 33.8 | CRP-003 (low) | Battery voltage (8S Li-ion) |
| BATT_CURR | HK_EPS | i16 | float | A | 0.01·x^1 |  |  | Battery current, positive = charging |
| BUS_VOLT | HK_EPS | u16 | float | V | 0.001·x^1 | W 27.5 .. 28.5<br>C 26.5 .. 29.0 |  | Regulated 28 V bus |
| SA_STRINGS_OK | HK_EPS | u8 | int |  |  | W 10 .. 10<br>C 8 .. 10 | CRP-003 | Healthy solar array strings (of 10) |
| BATT_CELLS_OK | HK_EPS | u8 | int |  |  | C 8 .. 8 | CRP-003 | Healthy battery cells in series (of 8) |
| MOON_SHADOW | HK_EPS | f32 | float |  |  |  |  | Fraction of the Sun hidden by the Moon (0-1) |
| EARTH_SHADOW | HK_EPS | f32 | float |  |  |  |  | Fraction of the Sun hidden by the Earth (0-1) |
| T_BATT | HK_THERMAL | u16 | float | degC | -60 + 0.03·x^1 + 1e-07·x^2 | W 5 .. 30<br>C 0 .. 40 | CRP-002 (low) | Battery temperature (thermistor, 2nd-order calibration) |
| T_PROP | HK_THERMAL | u16 | float | degC | -60 + 0.03·x^1 + 1e-07·x^2 | W 5 .. 40<br>C -5 .. 50 |  | Propellant tank temperature |
| T_PAYLOAD | HK_THERMAL | u16 | float | degC | -60 + 0.03·x^1 + 1e-07·x^2 | W -20 .. 45<br>C -30 .. 55 | CRP-004 (high) | Payload amplifier baseplate temperature |
| T_OBC | HK_THERMAL | u16 | float | degC | -60 + 0.03·x^1 + 1e-07·x^2 | W 0 .. 45<br>C -10 .. 55 |  | OBC temperature |
| HTR_BATT_STATE | HK_THERMAL | u8 | enum ON_OFF |  |  |  |  | Battery heater output |
| HTR_BATT_MODE | HK_THERMAL | u8 | enum HTR_MODE |  |  |  |  | Battery heater control mode |
| HTR_BATT_LINE | HK_THERMAL | u8 | enum HTR_LINE |  |  |  |  | Battery heater active line |
| HTR_PROP_STATE | HK_THERMAL | u8 | enum ON_OFF |  |  |  |  | Propulsion heater output |
| HTR_PROP_MODE | HK_THERMAL | u8 | enum HTR_MODE |  |  |  |  | Propulsion heater control mode |
| HTR_PROP_LINE | HK_THERMAL | u8 | enum HTR_LINE |  |  |  |  | Propulsion heater active line |
| HTR_PL_STATE | HK_THERMAL | u8 | enum ON_OFF |  |  |  |  | Payload heater output |
| HTR_PL_MODE | HK_THERMAL | u8 | enum HTR_MODE |  |  |  |  | Payload heater control mode |
| HTR_PL_LINE | HK_THERMAL | u8 | enum HTR_LINE |  |  |  |  | Payload heater active line |
| HTR_POWER | HK_THERMAL | f32 | float | W |  |  |  | Total heater power |
| AOCS_MODE | HK_AOCS | u8 | enum AOCS_MODE |  |  |  |  | AOCS mode |
| POINT_ERR | HK_AOCS | f32 | float | deg |  | W 0 .. 0.1<br>C 0 .. 0.5 | CRP-005 | Antenna pointing error |
| RW1_SPEED | HK_AOCS | i16 | int | rpm |  | W -4500 .. 4500<br>C -5500 .. 5500 | FCP-002 | Reaction wheel 1 speed |
| RW2_SPEED | HK_AOCS | i16 | int | rpm |  | W -4500 .. 4500<br>C -5500 .. 5500 | FCP-002 | Reaction wheel 2 speed |
| RW3_SPEED | HK_AOCS | i16 | int | rpm |  | W -4500 .. 4500<br>C -5500 .. 5500 | FCP-002 | Reaction wheel 3 speed |
| RW4_SPEED | HK_AOCS | i16 | int | rpm |  | W -4500 .. 4500<br>C -5500 .. 5500 | FCP-002 | Reaction wheel 4 speed |
| RW1_CURR | HK_AOCS | f32 | float | A |  | W 0 .. 0.8<br>C 0 .. 1.2 | CRP-005 | Reaction wheel 1 motor current |
| RW2_CURR | HK_AOCS | f32 | float | A |  | W 0 .. 0.8<br>C 0 .. 1.2 | CRP-005 | Reaction wheel 2 motor current |
| RW3_CURR | HK_AOCS | f32 | float | A |  | W 0 .. 0.8<br>C 0 .. 1.2 | CRP-005 | Reaction wheel 3 motor current |
| RW4_CURR | HK_AOCS | f32 | float | A |  | W 0 .. 0.8<br>C 0 .. 1.2 | CRP-005 | Reaction wheel 4 motor current |
| RW_ENABLED | HK_AOCS | u8 | int |  |  |  |  | Enabled-wheel bit mask (bit0 = RW1) |
| H_TOTAL | HK_AOCS | f32 | float | Nms |  |  |  | Total stored wheel momentum (vector sum, pyramid wheel axes) |
| UNLOAD_ACTIVE | HK_AOCS | u8 | enum YES_NO |  |  |  |  | Momentum unloading in progress |
| PROP_MASS | HK_AOCS | f32 | float | kg |  | W 12 .. 200<br>C 10.5 .. 200 |  | Remaining propellant (disposal reserve 10.4 kg) |
| TANK_PRESS | HK_AOCS | f32 | float | bar |  | W 16 .. 20<br>C 14 .. 22 |  | Propellant tank pressure |
| KA_EARTH_STATE | HK_PAYLOAD | u8 | enum ON_OFF |  |  |  |  | Ka-band Earth trunk link transmitter |
| KA_USER_STATE | HK_PAYLOAD | u8 | enum ON_OFF |  |  |  |  | K/Ka-band user (surface) link |
| S_BAND_PWR | HK_PAYLOAD | f32 | float | W |  |  |  | S-band RF power per channel, as transmitted (at most 7 W in reduced service) |
| POLE_ELEV | HK_PAYLOAD | f32 | float | deg |  |  |  | Elevation of this satellite seen from the south pole |
| EARTH_VISIBLE | HK_PAYLOAD | u8 | enum YES_NO |  |  |  |  | Earth not occulted by the Moon (real-time telemetry stops while it is) |
| USER_RANGE | HK_PAYLOAD | f32 | float | km |  |  |  | Range to the south-pole user |
| EARTH_RANGE | HK_PAYLOAD | f32 | float | km |  |  |  | Range to Earth |
| MARGIN_HAB_KA | HK_PAYLOAD | f32 | float | dB |  |  |  | Habitat -> relay Ka 60 Mbps, margin above 3 dB (NaN when the Ka user link is off or no user is in view) |
| MARGIN_EARTH_KA | HK_PAYLOAD | f32 | float | dB |  |  |  | Relay -> Earth Ka 60 Mbps, margin above 3 dB (NaN when the trunk is off or Earth is occulted) |
| MARGIN_S_FWD | HK_PAYLOAD | f32 | float | dB |  |  |  | Relay -> rover S 36 kbps, margin above 3 dB |
| RETURN_RATE | HK_PAYLOAD | f32 | float | Mbps |  |  |  | Surface -> relay return rate |
| EARTH_RATE | HK_PAYLOAD | f32 | float | Mbps |  |  |  | Relay -> Earth trunk rate |
| DATA_VOLUME | HK_PAYLOAD | f32 | float | GB |  |  |  | Data relayed since start |
| LINK_STATUS | HK_PAYLOAD | u8 | enum LINK_STATUS |  |  | W DEGRADED<br>C LOST | FCP-001 | Relay link status |
| POS_X | HK_ORBIT | f32 | float | km |  |  |  | Position X |
| POS_Y | HK_ORBIT | f32 | float | km |  |  |  | Position Y |
| POS_Z | HK_ORBIT | f32 | float | km |  |  |  | Position Z |
| VEL_X | HK_ORBIT | f32 | float | km/s |  |  |  | Velocity X |
| VEL_Y | HK_ORBIT | f32 | float | km/s |  |  |  | Velocity Y |
| VEL_Z | HK_ORBIT | f32 | float | km/s |  |  |  | Velocity Z |
| ALTITUDE | HK_ORBIT | f32 | float | km |  | W 1100 .. 20000<br>C 800 .. 20000 |  | Altitude above the mean lunar radius |
| TRUE_ANOM | HK_ORBIT | f32 | float | deg |  |  |  | Osculating true anomaly |
| MISSION_DAY | HK_ORBIT | f32 | float | d |  |  |  | Days since 2030-01-01T00:00 TT |
| ORBIT_NUM | HK_ORBIT | u32 | int |  |  |  |  | Perilune passages since simulation start |

## Enumerations

- **SC_MODE**: 0 = SAFE, 1 = NOMINAL, 2 = RELAY
- **SERVICE**: 0 = OFF, 1 = FULL, 2 = REDUCED
- **TC_STATUS**: 0 = NONE, 1 = ACCEPTED, 2 = COMPLETED, 3 = REJECTED
- **TC_REASON**: 0 = OK, 1 = UNKNOWN_OPCODE, 2 = BAD_ARGUMENT, 3 = FDIR_ACTIVE, 4 = LOW_SOC, 5 = MODE_TRANSITION, 6 = NO_PROPELLANT, 7 = WHEELS_INSUFFICIENT, 8 = BUSY
- **FDIR_EVENT**: 0 = NONE, 1 = LOW_SOC, 2 = BATT_TEMP, 3 = POINTING, 4 = PAYLOAD_TEMP, 5 = UNDERVOLTAGE
- **ON_OFF**: 0 = OFF, 1 = ON
- **YES_NO**: 0 = NO, 1 = YES
- **HTR_MODE**: 0 = AUTO, 1 = FORCED_ON, 2 = FORCED_OFF
- **HTR_LINE**: 0 = NOMINAL, 1 = REDUNDANT
- **AOCS_MODE**: 0 = SUN_SAFE, 1 = POLE_POINTING
- **LINK_STATUS**: 0 = OFF, 1 = NO_USER, 2 = NOMINAL, 3 = DEGRADED, 4 = LOST
- **ZONE**: 0 = BATTERY, 1 = PROP, 2 = PAYLOAD
- **ENABLE**: 0 = DISABLE, 1 = ENABLE

## Telecommands (APID 200)

| Opcode | Command | Arguments | Significance | Description |
|---|---|---|---|---|
| 1 | NO_OP | - | normal | Connection test, no action |
| 2 | SET_MODE | MODE (SC_MODE) | vital | Change spacecraft mode (SAFE -> NOMINAL -> RELAY) |
| 3 | SET_HEATER | ZONE (ZONE), STATE (HTR_MODE) | normal | Heater control mode for one zone |
| 4 | SELECT_HEATER_LINE | ZONE (ZONE), LINE (HTR_LINE) | vital | Switch a heater zone to its nominal or redundant line |
| 5 | WHEEL_UNLOAD | DURATION (int 10..600) | vital | Momentum unloading with thrusters |
| 6 | SET_WHEEL | WHEEL (int 1..4), STATE (ENABLE) | critical | Enable or disable one reaction wheel |
| 7 | SET_S_BAND_POWER | POWER (int 7..15) | normal | S-band RF power per channel |
| 8 | SET_KA_EARTH | STATE (ON_OFF) | normal | Ka-band Earth trunk transmitter on/off |
| 9 | CLEAR_FDIR | - | normal | Clear the latched FDIR event |

Every command carries three verifiers built from `HK_SYSTEM`: Accepted (sequence count echoed and status not REJECTED), Complete (status COMPLETED) and Failed (status REJECTED).
