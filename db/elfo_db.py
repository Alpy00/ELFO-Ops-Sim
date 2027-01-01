"""ELFO relay satellite operational database (single source of truth).

Everything the ground and the simulator must agree on lives here: packet layouts, parameter
encodings, calibration curves, monitoring limits and telecommands. Three things are generated
from it, so they can never drift apart:

  * the Yamcs mission database        (tools/gen_xtce.py  -> yamcs/src/main/yamcs/mdb/elfo.xml)
  * the simulator's TM/TC codec        (sim/codec.py imports this module)
  * the human-readable database report (tools/db_report.py -> docs/DATABASE.md)

This mirrors how an operational spacecraft database (an SCOS-2000 MIB or a DABYS export) is the
one reference that the control system, the simulator and the procedures all depend on.

Numbers come from the UZM 508E Baseline Freeze v1.0 budgets (ELFO_Final_Analiz/budgets.py):
700 W EOL array, 3.2 kWh battery (80 % at end of life), 500/550/300/150 W power modes, 680 m/s delta-v design value.
"""

DB_VERSION = '1.1.0'
SPACE_SYSTEM = 'ELFO'

# ----------------------------------------------------------------------------------------------
# Enumerations (value -> label). Labels are what operators and procedures see.
# ----------------------------------------------------------------------------------------------
ENUMS = {
    'SC_MODE': {0: 'SAFE', 1: 'NOMINAL', 2: 'RELAY'},
    'SERVICE': {0: 'OFF', 1: 'FULL', 2: 'REDUCED'},
    'TC_STATUS': {0: 'NONE', 1: 'ACCEPTED', 2: 'COMPLETED', 3: 'REJECTED'},
    'TC_REASON': {0: 'OK', 1: 'UNKNOWN_OPCODE', 2: 'BAD_ARGUMENT', 3: 'FDIR_ACTIVE', 4: 'LOW_SOC',
                  5: 'MODE_TRANSITION', 6: 'NO_PROPELLANT', 7: 'WHEELS_INSUFFICIENT', 8: 'BUSY'},
    'FDIR_EVENT': {0: 'NONE', 1: 'LOW_SOC', 2: 'BATT_TEMP', 3: 'POINTING', 4: 'PAYLOAD_TEMP', 5: 'UNDERVOLTAGE'},
    'ON_OFF': {0: 'OFF', 1: 'ON'},
    'YES_NO': {0: 'NO', 1: 'YES'},
    'HTR_MODE': {0: 'AUTO', 1: 'FORCED_ON', 2: 'FORCED_OFF'},
    'HTR_LINE': {0: 'NOMINAL', 1: 'REDUNDANT'},
    'AOCS_MODE': {0: 'SUN_SAFE', 1: 'POLE_POINTING'},
    'LINK_STATUS': {0: 'OFF', 1: 'NO_USER', 2: 'NOMINAL', 3: 'DEGRADED', 4: 'LOST'},
    'ZONE': {0: 'BATTERY', 1: 'PROP', 2: 'PAYLOAD'},
    'ENABLE': {0: 'DISABLE', 1: 'ENABLE'},
}

# Healthy reaction wheel motor current, A = RW_IDLE_CURR + RW_SPEED_CURR * |rpm|. The simulator flies it and
# CRP-005 subtracts the speed term, so a fast wheel is not taken for one with bearing friction.
RW_IDLE_CURR = 0.10
RW_SPEED_CURR = 5e-5

# ----------------------------------------------------------------------------------------------
# Telemetry parameters
#   enc   : on-board encoding  u8 u16 u32 i16 f32
#   eng   : engineering type   float | int | enum:<ENUM>
#   cal   : polynomial raw -> engineering  [c0, c1, c2, ...]   (only for raw integer encodings)
#   warn / crit : in-limit range (lo, hi) for numeric parameters; outside -> alarm
#   alarm : {label: 'warning' | 'critical'} for enumerations
#   proc  : recommended procedure when the parameter is out of limits (used by the alarm monitor)
#   proc_side : 'low' or 'high' if the procedure applies to one side of the limits only
#   min_violations : consecutive out-of-limit samples before an alarm is raised (noisy parameters)
# ----------------------------------------------------------------------------------------------
P = dict  # short alias for readability

PACKETS = [
    P(name='HK_SYSTEM', apid=100, desc='On-board computer, modes, command acknowledgement and FDIR', params=[
        P(name='OBT', enc='u32', eng='int', unit='s', desc='On-board time, seconds since 2030-01-01T00:00 TT'),
        P(name='SC_MODE', enc='u8', eng='enum:SC_MODE', desc='Spacecraft mode', alarm={'SAFE': 'critical'},
          proc='CRP-001'),
        P(name='PAYLOAD_SERVICE', enc='u8', eng='enum:SERVICE', desc='Relay service level'),
        P(name='TC_ACC_CNT', enc='u16', eng='int', desc='Accepted telecommand counter'),
        P(name='TC_REJ_CNT', enc='u16', eng='int', desc='Rejected telecommand counter'),
        P(name='LAST_TC_OPCODE', enc='u8', eng='int', desc='Opcode of the last telecommand received'),
        P(name='LAST_TC_SEQ', enc='u16', eng='int', desc='CCSDS sequence count of the last telecommand'),
        P(name='LAST_TC_STATUS', enc='u8', eng='enum:TC_STATUS', desc='Execution status of the last telecommand'),
        P(name='LAST_TC_REASON', enc='u8', eng='enum:TC_REASON', desc='Rejection reason of the last telecommand'),
        P(name='FDIR_EVENT', enc='u8', eng='enum:FDIR_EVENT', desc='Last on-board FDIR event (latched until cleared)',
          alarm={'LOW_SOC': 'critical', 'BATT_TEMP': 'critical', 'POINTING': 'critical',
                 'PAYLOAD_TEMP': 'warning', 'UNDERVOLTAGE': 'critical'}, proc='CRP-001'),
        P(name='FDIR_SAFE_CNT', enc='u8', eng='int', desc='Number of autonomous safe-mode entries'),
        P(name='CPU_LOAD', enc='u8', eng='int', unit='%', desc='OBC processor load', warn=(0, 80), crit=(0, 95)),
        P(name='TM_PKT_CNT', enc='u32', eng='int', desc='Telemetry packets generated'),
    ]),
    P(name='HK_EPS', apid=101, desc='Electrical power: solar array, battery, bus', params=[
        P(name='OBT', enc='u32', eng='int', unit='s', desc='On-board time'),
        P(name='SA_POWER', enc='f32', eng='float', unit='W', desc='Solar array power available (before the shunt regulator)'),
        P(name='LOAD_POWER', enc='f32', eng='float', unit='W', desc='Total spacecraft load'),
        P(name='BATT_SOC', enc='f32', eng='float', unit='%', desc='Battery state of charge',
          warn=(35, 101), crit=(20, 101), proc='CRP-003', proc_side='low'),
        P(name='BATT_VOLT', enc='u16', eng='float', unit='V', cal=[0.0, 0.001], desc='Battery voltage (8S Li-ion)',
          warn=(27.0, 33.4), crit=(25.6, 33.8), proc='CRP-003', proc_side='low'),
        P(name='BATT_CURR', enc='i16', eng='float', unit='A', cal=[0.0, 0.01],
          desc='Battery current, positive = charging'),
        P(name='BUS_VOLT', enc='u16', eng='float', unit='V', cal=[0.0, 0.001], desc='Regulated 28 V bus',
          warn=(27.5, 28.5), crit=(26.5, 29.0)),
        P(name='SA_STRINGS_OK', enc='u8', eng='int', desc='Healthy solar array strings (of 10)',
          warn=(10, 10), crit=(8, 10), proc='CRP-003'),
        P(name='BATT_CELLS_OK', enc='u8', eng='int', desc='Healthy battery cells in series (of 8)',
          crit=(8, 8), proc='CRP-003'),
        P(name='MOON_SHADOW', enc='f32', eng='float', desc='Fraction of the Sun hidden by the Moon (0-1)'),
        P(name='EARTH_SHADOW', enc='f32', eng='float', desc='Fraction of the Sun hidden by the Earth (0-1)'),
    ]),
    P(name='HK_THERMAL', apid=102, desc='Thermal control: thermistors and heater lines', params=[
        P(name='OBT', enc='u32', eng='int', unit='s', desc='On-board time'),
        P(name='T_BATT', enc='u16', eng='float', unit='degC', cal=[-60.0, 0.03, 1.0e-7],
          desc='Battery temperature (thermistor, 2nd-order calibration)', warn=(5, 30), crit=(0, 40),
          proc='CRP-002', proc_side='low'),
        P(name='T_PROP', enc='u16', eng='float', unit='degC', cal=[-60.0, 0.03, 1.0e-7],
          desc='Propellant tank temperature', warn=(5, 40), crit=(-5, 50)),
        P(name='T_PAYLOAD', enc='u16', eng='float', unit='degC', cal=[-60.0, 0.03, 1.0e-7],
          desc='Payload amplifier baseplate temperature', warn=(-20, 45), crit=(-30, 55), proc='CRP-004',
          proc_side='high'),
        P(name='T_OBC', enc='u16', eng='float', unit='degC', cal=[-60.0, 0.03, 1.0e-7],
          desc='OBC temperature', warn=(0, 45), crit=(-10, 55)),
        P(name='HTR_BATT_STATE', enc='u8', eng='enum:ON_OFF', desc='Battery heater output'),
        P(name='HTR_BATT_MODE', enc='u8', eng='enum:HTR_MODE', desc='Battery heater control mode'),
        P(name='HTR_BATT_LINE', enc='u8', eng='enum:HTR_LINE', desc='Battery heater active line'),
        P(name='HTR_PROP_STATE', enc='u8', eng='enum:ON_OFF', desc='Propulsion heater output'),
        P(name='HTR_PROP_MODE', enc='u8', eng='enum:HTR_MODE', desc='Propulsion heater control mode'),
        P(name='HTR_PROP_LINE', enc='u8', eng='enum:HTR_LINE', desc='Propulsion heater active line'),
        P(name='HTR_PL_STATE', enc='u8', eng='enum:ON_OFF', desc='Payload heater output'),
        P(name='HTR_PL_MODE', enc='u8', eng='enum:HTR_MODE', desc='Payload heater control mode'),
        P(name='HTR_PL_LINE', enc='u8', eng='enum:HTR_LINE', desc='Payload heater active line'),
        P(name='HTR_POWER', enc='f32', eng='float', unit='W', desc='Total heater power'),
    ]),
    P(name='HK_AOCS', apid=103, desc='Attitude control, reaction wheels, propulsion', params=[
        P(name='OBT', enc='u32', eng='int', unit='s', desc='On-board time'),
        P(name='AOCS_MODE', enc='u8', eng='enum:AOCS_MODE', desc='AOCS mode'),
        P(name='POINT_ERR', enc='f32', eng='float', unit='deg', desc='Antenna pointing error',
          warn=(0, 0.10), crit=(0, 0.50), proc='CRP-005', min_violations=3),
        P(name='RW1_SPEED', enc='i16', eng='int', unit='rpm', desc='Reaction wheel 1 speed',
          warn=(-4500, 4500), crit=(-5500, 5500), proc='FCP-002'),
        P(name='RW2_SPEED', enc='i16', eng='int', unit='rpm', desc='Reaction wheel 2 speed',
          warn=(-4500, 4500), crit=(-5500, 5500), proc='FCP-002'),
        P(name='RW3_SPEED', enc='i16', eng='int', unit='rpm', desc='Reaction wheel 3 speed',
          warn=(-4500, 4500), crit=(-5500, 5500), proc='FCP-002'),
        P(name='RW4_SPEED', enc='i16', eng='int', unit='rpm', desc='Reaction wheel 4 speed',
          warn=(-4500, 4500), crit=(-5500, 5500), proc='FCP-002'),
        P(name='RW1_CURR', enc='f32', eng='float', unit='A', desc='Reaction wheel 1 motor current',
          warn=(0, 0.8), crit=(0, 1.2), proc='CRP-005'),
        P(name='RW2_CURR', enc='f32', eng='float', unit='A', desc='Reaction wheel 2 motor current',
          warn=(0, 0.8), crit=(0, 1.2), proc='CRP-005'),
        P(name='RW3_CURR', enc='f32', eng='float', unit='A', desc='Reaction wheel 3 motor current',
          warn=(0, 0.8), crit=(0, 1.2), proc='CRP-005'),
        P(name='RW4_CURR', enc='f32', eng='float', unit='A', desc='Reaction wheel 4 motor current',
          warn=(0, 0.8), crit=(0, 1.2), proc='CRP-005'),
        P(name='RW_ENABLED', enc='u8', eng='int', desc='Enabled-wheel bit mask (bit0 = RW1)'),
        P(name='H_TOTAL', enc='f32', eng='float', unit='Nms', desc='Total stored wheel momentum (vector sum, pyramid wheel axes)'),
        P(name='UNLOAD_ACTIVE', enc='u8', eng='enum:YES_NO', desc='Momentum unloading in progress'),
        P(name='PROP_MASS', enc='f32', eng='float', unit='kg', desc='Remaining propellant (disposal reserve 10.4 kg)',
          warn=(12, 200), crit=(10.5, 200)),
        P(name='TANK_PRESS', enc='f32', eng='float', unit='bar', desc='Propellant tank pressure',
          warn=(16, 20), crit=(14, 22)),
    ]),
    P(name='HK_PAYLOAD', apid=104, desc='Relay payload: links, margins and throughput', params=[
        P(name='OBT', enc='u32', eng='int', unit='s', desc='On-board time'),
        P(name='KA_EARTH_STATE', enc='u8', eng='enum:ON_OFF', desc='Ka-band Earth trunk link transmitter'),
        P(name='KA_USER_STATE', enc='u8', eng='enum:ON_OFF', desc='K/Ka-band user (surface) link'),
        P(name='S_BAND_PWR', enc='f32', eng='float', unit='W', desc='S-band RF power per channel, as transmitted (at most 7 W in reduced service)'),
        P(name='POLE_ELEV', enc='f32', eng='float', unit='deg', desc='Elevation of this satellite seen from the south pole'),
        P(name='EARTH_VISIBLE', enc='u8', eng='enum:YES_NO', desc='Earth not occulted by the Moon (real-time telemetry stops while it is)'),
        P(name='USER_RANGE', enc='f32', eng='float', unit='km', desc='Range to the south-pole user'),
        P(name='EARTH_RANGE', enc='f32', eng='float', unit='km', desc='Range to Earth'),
        P(name='MARGIN_HAB_KA', enc='f32', eng='float', unit='dB', desc='Habitat -> relay Ka 60 Mbps, margin above 3 dB (NaN when the Ka user link is off or no user is in view)'),
        P(name='MARGIN_EARTH_KA', enc='f32', eng='float', unit='dB', desc='Relay -> Earth Ka 60 Mbps, margin above 3 dB (NaN when the trunk is off or Earth is occulted)'),
        P(name='MARGIN_S_FWD', enc='f32', eng='float', unit='dB', desc='Relay -> rover S 36 kbps, margin above 3 dB'),
        P(name='RETURN_RATE', enc='f32', eng='float', unit='Mbps', desc='Surface -> relay return rate'),
        P(name='EARTH_RATE', enc='f32', eng='float', unit='Mbps', desc='Relay -> Earth trunk rate'),
        P(name='DATA_VOLUME', enc='f32', eng='float', unit='GB', desc='Data relayed since start'),
        P(name='LINK_STATUS', enc='u8', eng='enum:LINK_STATUS', desc='Relay link status',
          alarm={'DEGRADED': 'warning', 'LOST': 'critical'}, proc='FCP-001', min_violations=3),
    ]),
    P(name='HK_ORBIT', apid=105, desc='Orbit state (Moon-centred, J2000 equatorial axes)', params=[
        P(name='OBT', enc='u32', eng='int', unit='s', desc='On-board time'),
        P(name='POS_X', enc='f32', eng='float', unit='km', desc='Position X'),
        P(name='POS_Y', enc='f32', eng='float', unit='km', desc='Position Y'),
        P(name='POS_Z', enc='f32', eng='float', unit='km', desc='Position Z'),
        P(name='VEL_X', enc='f32', eng='float', unit='km/s', desc='Velocity X'),
        P(name='VEL_Y', enc='f32', eng='float', unit='km/s', desc='Velocity Y'),
        P(name='VEL_Z', enc='f32', eng='float', unit='km/s', desc='Velocity Z'),
        P(name='ALTITUDE', enc='f32', eng='float', unit='km', desc='Altitude above the mean lunar radius',
          warn=(1100, 20000), crit=(800, 20000)),
        P(name='TRUE_ANOM', enc='f32', eng='float', unit='deg', desc='Osculating true anomaly'),
        P(name='MISSION_DAY', enc='f32', eng='float', unit='d', desc='Days since 2030-01-01T00:00 TT'),
        P(name='ORBIT_NUM', enc='u32', eng='int', desc='Perilune passages since simulation start'),
    ]),
]

# ----------------------------------------------------------------------------------------------
# Telecommands. All share APID 200: CCSDS primary header + OPCODE (u8) + arguments.
#   significance : Yamcs consequence level (normal | vital | critical)
#   complete_s   : time the Complete verifier waits for on-board execution
# ----------------------------------------------------------------------------------------------
TC_APID = 200
COMMANDS = [
    P(name='NO_OP', opcode=1, desc='Connection test, no action', args=[]),
    P(name='SET_MODE', opcode=2, desc='Change spacecraft mode (SAFE -> NOMINAL -> RELAY)', significance='vital',
      args=[P(name='MODE', enc='u8', eng='enum:SC_MODE')]),
    P(name='SET_HEATER', opcode=3, desc='Heater control mode for one zone',
      args=[P(name='ZONE', enc='u8', eng='enum:ZONE'), P(name='STATE', enc='u8', eng='enum:HTR_MODE')]),
    P(name='SELECT_HEATER_LINE', opcode=4, desc='Switch a heater zone to its nominal or redundant line',
      significance='vital', args=[P(name='ZONE', enc='u8', eng='enum:ZONE'), P(name='LINE', enc='u8', eng='enum:HTR_LINE')]),
    P(name='WHEEL_UNLOAD', opcode=5, desc='Momentum unloading with thrusters', significance='vital', complete_s=900,
      args=[P(name='DURATION', enc='u16', eng='int', unit='s', range=(10, 600))]),
    P(name='SET_WHEEL', opcode=6, desc='Enable or disable one reaction wheel', significance='critical',
      args=[P(name='WHEEL', enc='u8', eng='int', range=(1, 4)), P(name='STATE', enc='u8', eng='enum:ENABLE')]),
    P(name='SET_S_BAND_POWER', opcode=7, desc='S-band RF power per channel',
      args=[P(name='POWER', enc='u8', eng='int', unit='W', range=(7, 15))]),
    P(name='SET_KA_EARTH', opcode=8, desc='Ka-band Earth trunk transmitter on/off',
      args=[P(name='STATE', enc='u8', eng='enum:ON_OFF')]),
    P(name='CLEAR_FDIR', opcode=9, desc='Clear the latched FDIR event', args=[]),
]

# ----------------------------------------------------------------------------------------------
# Satellites of the constellation (baseline: 2 planes x 2, 24 h ELFO, EP frame).
# Mean-motion matching offsets da from ELFO_Final_Analiz/results/tune_baseline.out.
# Ports: Yamcs TM in = tm_port, simulator TC in = tc_port, simulator control = ctl_port.
# ----------------------------------------------------------------------------------------------
ORBIT = P(a=9750.73, e=0.6383, i=54.33, omega=90.0)
SATELLITES = {
    'A1': P(raan=0.0, M=0.0, da=14.666, tm_port=10015, tc_port=10025, ctl_port=10035),
    'A2': P(raan=0.0, M=180.0, da=-14.976, tm_port=10115, tc_port=10125, ctl_port=10135),
    'B1': P(raan=180.0, M=0.0, da=16.819, tm_port=10215, tc_port=10225, ctl_port=10235),
    'B2': P(raan=180.0, M=180.0, da=-16.509, tm_port=10315, tc_port=10325, ctl_port=10335),
}


# ----------------------------------------------------------------------------------------------
# Helpers shared by the generators and the codec
# ----------------------------------------------------------------------------------------------
def enum_of(item):
    eng = item['eng']
    return ENUMS[eng.split(':', 1)[1]] if eng.startswith('enum:') else None


def label_to_value(item, label):
    for v, l in enum_of(item).items():
        if l == label:
            return v
    raise KeyError(f"{item['name']}: no enumeration label {label!r}")


def packet(name):
    return next(p for p in PACKETS if p['name'] == name)


def command(name):
    return next(c for c in COMMANDS if c['name'] == name)


def all_parameters():
    """Unique parameters (OBT appears in every packet but is one parameter)."""
    seen, out = set(), []
    for pkt in PACKETS:
        for p in pkt['params']:
            if p['name'] not in seen:
                seen.add(p['name'])
                out.append((pkt['name'], p))
    return out


def qualified(name):
    return f'/{SPACE_SYSTEM}/{name}'
