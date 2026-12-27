"""Subsystem models of one ELFO relay satellite: power, thermal, AOCS, payload, OBC and FDIR.

The models are deliberately simple (lumped nodes, first-order dynamics) but every number is tied to
the Baseline Freeze v1.0 budgets so that the telemetry behaves like the designed spacecraft:

  power modes (W): operations 500 / Moon shadow 550 / Earth shadow 300 / safe 150
  array 700 W EOL (10 strings), battery 3.2 kWh Li-ion (8S), charge eff. 0.85, discharge eff. 0.90
  links: Ka habitat 60 Mbps, Ka Earth 60 Mbps, S 3 x 36 kbps at 15 W (7 W in Earth shadow)
  propellant after capture and phasing: 18.5 kg (station keeping, collision avoidance, 10.4 kg disposal)
"""
import random
from math import log10, pi, sqrt, sin, cos, radians

from db import elfo_db as db

MODES = db.ENUMS['SC_MODE']
SAFE, NOMINAL, RELAY = 0, 1, 2

# ---------------------------------------------------------------- link budget (from budgets.py)
C_LIGHT = 0.299792458
K_DB = 228.60
T_SYS = 500.0
L_SURF = 10.0            # 2 dB misc + 8 dB multipath
EBN0 = 4.1
DESIGN_MARGIN = 3.0


def db10(x):
    return 10 * log10(x)


def dish_gain(d_m, f_ghz, eff=0.60):
    return db10(eff * (pi * d_m * f_ghz / C_LIGHT) ** 2)


def cn0(range_km, f_ghz, p_w, g_tx, g_rx, t_sys, loss_db):
    fspl = 20 * log10(4 * pi * range_km * 1e3 * f_ghz / C_LIGHT)
    return db10(p_w) + g_tx + g_rx - fspl - loss_db - db10(t_sys) + K_DB


def pointing_loss(err_deg, d_m, f_ghz):
    bw = 70 * (C_LIGHT / f_ghz) / d_m                 # 3 dB beamwidth, deg
    return 12 * (err_deg / bw) ** 2


def extra_margin(c, rate):
    return c - db10(rate) - EBN0 - DESIGN_MARGIN


# ---------------------------------------------------------------- reaction wheels
# Four wheels in the standard pyramid: spin axes 54.74 deg from body +Z, 90 deg apart in azimuth.
RW_INERTIA = 0.018       # kg m2 rotor
_BETA = radians(54.7356)
RW_AXES = [(sin(_BETA) * cos(radians(az)), sin(_BETA) * sin(radians(az)), cos(_BETA)) for az in (0, 90, 180, 270)]
UNDERVOLTAGE_V = 24.5    # battery terminal voltage that trips FDIR (ground critical limit is 25.6 V)

# ---------------------------------------------------------------- battery open-circuit voltage
OCV = [(0.0, 3.30), (0.1, 3.55), (0.2, 3.62), (0.5, 3.72), (0.8, 3.90), (0.9, 4.00), (1.0, 4.10)]


def ocv(soc):
    soc = min(1.0, max(0.0, soc))
    for (s0, v0), (s1, v1) in zip(OCV, OCV[1:]):
        if soc <= s1:
            return v0 + (v1 - v0) * (soc - s0) / (s1 - s0)
    return OCV[-1][1]


class ThermalNode:
    """C dT/dt = Q_int + Q_htr - G (T - T_sink), sink depends on illumination."""

    def __init__(self, T, C, G, sink_sun, sink_shadow, htr_w, on_below, off_above):
        self.T, self.C, self.G = T, C, G
        self.sink_sun, self.sink_shadow = sink_sun, sink_shadow
        self.htr_w, self.on_below, self.off_above = htr_w, on_below, off_above
        self.mode = 0            # AUTO / FORCED_ON / FORCED_OFF
        self.line = 0            # NOMINAL / REDUNDANT
        self.out = False         # heater commanded on
        self.failed_lines = set()

    def control(self):
        if self.mode == 1:
            self.out = True
        elif self.mode == 2:
            self.out = False
        elif self.T < self.on_below:
            self.out = True
        elif self.T > self.off_above:
            self.out = False

    def heater_power(self):
        """Electrical power drawn (a failed line draws nothing and heats nothing)."""
        return self.htr_w if self.out and self.line not in self.failed_lines else 0.0

    def step(self, dt, q_int, lit):
        sink = self.sink_shadow + (self.sink_sun - self.sink_shadow) * lit
        q = q_int + self.heater_power() - self.G * (self.T - sink)
        self.T += q * dt / self.C


class Spacecraft:
    def __init__(self, sat, seed=1):
        self.sat = sat
        self.rng = random.Random(seed)
        self.faults = set()
        self.reset()

    # ------------------------------------------------------------------ initial conditions
    def reset(self, **over):
        self.mode = RELAY
        self.ka_earth_on = True
        self.s_power = 15.0
        self.soc = 0.95
        self.batt_cap_wh = 3200.0
        self.cells_ok = 8
        self.strings_ok = 10
        self.batt_i = 0.0
        self.batt_v = 8 * ocv(self.soc)
        self.sa_power = self.load_power = 0.0
        self.batt = ThermalNode(12.0, 30000, 1.0, -5, -30, 30, 8, 12)
        # sunlit equilibrium with the heater on is 0 + 30/2 = 15 degC: the off threshold must lie below it
        self.prop = ThermalNode(15.0, 150000, 2.0, 0, -30, 30, 10, 14)
        self.payload = ThermalNode(22.0, 20000, 6.0, -20, -30, 60, 0, 5)
        self.t_obc = 24.0
        self.rw_speed = [1500.0, -900.0, 1200.0, -600.0]
        self.rw_enabled = [True] * 4
        self.rw_extra_curr = [0.0] * 4
        self.drift = [35.0, 22.0, -28.0, 12.0]            # rpm per sunlit hour (solar radiation torque)
        self.unload_left = 0.0
        self.prop_mass = 18.5
        self.point_err = 0.02
        self.point_bad_s = 0.0
        self.fdir_event = 0
        self.fdir_safe_cnt = 0
        self.tc_acc = self.tc_rej = 0
        self.last_op, self.last_seq, self.last_status, self.last_reason = 0, 0xFFFF, 0, 0
        self.unload_seq = None                             # sequence count of the WHEEL_UNLOAD in progress
        self.data_gb = 0.0
        self.tm_count = 0
        self.links = dict(margin_hab=float('nan'), margin_earth=float('nan'), margin_s=float('nan'), ret=0.0, earth=0.0,
                          status=0, user_vis=False)
        for k, v in over.items():
            if k == 'mode':
                self.mode = {l: k for k, l in MODES.items()}[v] if isinstance(v, str) else v
            elif k == 'rw_speed':
                self.rw_speed = [float(x) for x in v]
            elif k == 'soc':
                self.soc = v / 100.0
            else:
                setattr(self, k, v)
        self.faults.clear()

    # ------------------------------------------------------------------ faults (simulator control)
    FAULTS = {
        'battery_heater_fail': 'Battery heater nominal line open circuit',
        'battery_cell_short': 'One battery cell shorted (8S -> 7S)',
        'rw3_friction': 'Reaction wheel 3 bearing friction (motor current rise, degraded torque authority)',
        'sa_string_loss': 'Loss of 3 of 10 solar array strings',
        'payload_radiator_degraded': 'Payload radiator conductance halved',
    }

    def inject(self, fault):
        if fault not in self.FAULTS:
            raise KeyError(fault)
        self.faults.add(fault)
        if fault == 'battery_heater_fail':
            self.batt.failed_lines.add(0)
        elif fault == 'battery_cell_short':
            self.cells_ok = 7
            self.batt_cap_wh = 3200.0 * 7 / 8
        elif fault == 'sa_string_loss':
            self.strings_ok = 7
        elif fault == 'payload_radiator_degraded':
            self.payload.G = 3.0

    def clear(self, fault):
        self.faults.discard(fault)
        if fault == 'battery_heater_fail':
            self.batt.failed_lines.discard(0)
        elif fault == 'battery_cell_short':
            self.cells_ok, self.batt_cap_wh = 8, 3200.0
        elif fault == 'sa_string_loss':
            self.strings_ok = 10
        elif fault == 'payload_radiator_degraded':
            self.payload.G = 6.0
        elif fault == 'rw3_friction':
            self.rw_extra_curr[2] = 0.0

    # ------------------------------------------------------------------ telecommands
    def execute(self, opcode, args, seq, t):
        """Returns (status, reason). Status 1 ACCEPTED (completion later), 2 COMPLETED, 3 REJECTED."""
        cmd = next((c for c in db.COMMANDS if c['opcode'] == opcode), None)
        self.last_op, self.last_seq = opcode, seq
        status, reason = 2, 0
        if cmd is None:
            status, reason = 3, 1
        else:
            name = cmd['name']
            try:
                status, reason = getattr(self, 'tc_' + name.lower())(t, seq, **args)
            except (KeyError, ValueError, TypeError):
                status, reason = 3, 2
        self.last_status, self.last_reason = status, reason
        if status == 3:
            self.tc_rej += 1
        else:
            self.tc_acc += 1
        return status, reason

    def tc_no_op(self, t, seq):
        return 2, 0

    def tc_set_mode(self, t, seq, MODE):
        if MODE == RELAY:
            if self.fdir_event:
                return 3, 3
            if self.mode == SAFE:
                return 3, 5                                 # SAFE -> RELAY must pass through NOMINAL
            if self.soc < 0.30:
                return 3, 4
            if sum(self.rw_enabled) < 3:
                return 3, 7
        if MODE == NOMINAL and self.mode == SAFE and sum(self.rw_enabled) < 3:
            return 3, 7
        self.mode = MODE
        return 2, 0

    def tc_set_heater(self, t, seq, ZONE, STATE):
        [self.batt, self.prop, self.payload][ZONE].mode = STATE
        return 2, 0

    def tc_select_heater_line(self, t, seq, ZONE, LINE):
        [self.batt, self.prop, self.payload][ZONE].line = LINE
        return 2, 0

    def tc_wheel_unload(self, t, seq, DURATION):
        if not 10 <= DURATION <= 600:
            return 3, 2
        if self.prop_mass < 0.5:
            return 3, 6
        if self.unload_left > 0:
            return 3, 8                                      # one unloading at a time
        self.unload_left = float(DURATION)
        self.unload_seq = seq
        return 1, 0                                          # completes when the unloading ends

    def tc_set_wheel(self, t, seq, WHEEL, STATE):
        if not 1 <= WHEEL <= 4:
            return 3, 2
        if STATE == 0 and sum(self.rw_enabled) <= 3 and self.rw_enabled[WHEEL - 1]:
            return 3, 7                                      # never fewer than 3 wheels
        self.rw_enabled[WHEEL - 1] = bool(STATE)
        return 2, 0

    def tc_set_s_band_power(self, t, seq, POWER):
        if not 7 <= POWER <= 15:
            return 3, 2
        self.s_power = float(POWER)
        return 2, 0

    def tc_set_ka_earth(self, t, seq, STATE):
        self.ka_earth_on = bool(STATE)
        return 2, 0

    def tc_clear_fdir(self, t, seq):
        self.fdir_event = 0
        self.point_bad_s = 0.0
        return 2, 0

    # ------------------------------------------------------------------ dynamics
    def enter_safe(self, event):
        if self.mode != SAFE:
            self.fdir_safe_cnt += 1
        self.mode = SAFE
        self.fdir_event = event

    def service(self, orb):
        if self.mode != RELAY:
            return 0
        return 2 if orb.earth_shadow > 0 else 1

    def step(self, dt, orb):
        rng = self.rng
        lit = 1.0 - max(orb.moon_shadow, orb.earth_shadow)
        service = self.service(orb)

        # ---------------- AOCS
        n_on = sum(self.rw_enabled)
        if 'rw3_friction' in self.faults:
            self.rw_extra_curr[2] = min(1.5, self.rw_extra_curr[2] + 0.12 * dt / 3600)   # +0.12 A per hour
        for k in range(4):
            if not self.rw_enabled[k]:
                self.rw_speed[k] -= self.rw_speed[k] * min(1.0, dt / 1800)               # spins down
                continue
            # Bearing friction is an internal torque: the wheel controller compensates it with motor
            # current, so it does not change the momentum the wheels must store.
            rate = self.drift[k] * (4 / n_on) * lit
            self.rw_speed[k] += rate * dt / 3600
            if self.unload_left > 0:
                target = 800.0 if self.rw_speed[k] >= 0 else -800.0
                self.rw_speed[k] += max(-60 * dt, min(60 * dt, target - self.rw_speed[k]))
        if self.unload_left > 0:
            used = min(dt, self.unload_left)
            self.unload_left -= used
            self.prop_mass = max(0.0, self.prop_mass - 0.0005 * used)
            if self.unload_left <= 0 and self.unload_seq is not None:
                # report the completion in the acknowledgement slot even if other commands came meanwhile
                self.last_op, self.last_seq = db.command('WHEEL_UNLOAD')['opcode'], self.unload_seq
                self.last_status, self.last_reason = 2, 0
                self.unload_seq = None
        saturated = any(abs(s) > 6000 for s in self.rw_speed)
        if self.mode == SAFE:
            self.point_err = 2.0 + rng.gauss(0, 0.2)
        else:
            base = 0.02 if n_on == 4 else 0.045
            if self.unload_left > 0:
                base += 0.06
            if saturated:
                base += 0.8
            if 'rw3_friction' in self.faults and self.rw_enabled[2]:
                base += 0.35 * self.rw_extra_curr[2]
            self.point_err = abs(base + rng.gauss(0, base * 0.1))
            self.point_bad_s = self.point_bad_s + dt if self.point_err > 0.5 else 0.0

        # ---------------- payload and links
        if self.mode == RELAY:
            self.links = self.link_budget(orb, service)
        else:
            nan = float('nan')
            self.links = dict(margin_hab=nan, margin_earth=nan, margin_s=nan, ret=0.0, earth=0.0, status=0,
                              user_vis=orb.pole_elev >= 20)

        # ---------------- loads (Freeze v1.0 power table)
        safe = self.mode == SAFE
        bus = 20 + (20 if safe else 45) + (15 if safe else 25) + (15 if safe else 20)    # TT&C, ADCS, OBC, PDU
        digital = 61 if service == 1 else 40 if service == 2 else 10
        ka = (80 + (80 if self.ka_earth_on else 0)) if service == 1 else 0
        s_band = 3 * (self.s_power if service == 1 else 7.0) / 0.35 if service else 0
        unload_w = 15 if self.unload_left > 0 else 0
        for node in (self.batt, self.prop, self.payload):
            node.control()
        heaters = sum(n.heater_power() for n in (self.batt, self.prop, self.payload))
        self.load_power = bus + digital + ka + s_band + unload_w + heaters + rng.gauss(0, 2)

        # ---------------- power
        self.sa_power = 700.0 * self.strings_ok / 10 * lit * (1 + rng.gauss(0, 0.003))
        net = self.sa_power - self.load_power
        if net >= 0:
            taper = min(1.0, (1.0 - self.soc) * 20)          # constant-voltage taper above 95 % SoC
            charge = min(net, 640.0 * taper) * 0.85 if self.soc < 1.0 else 0.0
            self.soc = min(1.0, self.soc + charge * dt / 3600 / self.batt_cap_wh)
            p_batt = charge / 0.85 if charge else 0.0
        else:
            self.soc = max(0.0, self.soc + net / 0.90 * dt / 3600 / self.batt_cap_wh)
            p_batt = net / 0.90
        v_oc = self.cells_ok * ocv(self.soc)
        self.batt_i = p_batt / v_oc
        self.batt_v = v_oc + self.batt_i * 0.05

        # ---------------- thermal
        q_batt = 3.0 + 0.05 * self.batt_i ** 2              # self-heating + I^2 R
        q_pl = (s_band - 3 * (self.s_power if service == 1 else 7.0)) + ka * 0.75 + digital
        self.batt.step(dt, q_batt, lit)
        self.prop.step(dt, 0.0, lit)
        self.payload.step(dt, q_pl, lit)
        self.t_obc += (24.0 + (4 if self.mode == RELAY else 0) - self.t_obc) * min(1.0, dt / 3600) + rng.gauss(0, 0.05)

        # ---------------- data volume
        if self.links['status'] in (2, 3):
            self.data_gb += min(self.links['ret'], self.links['earth']) * dt / 8 / 1000

        # ---------------- on-board FDIR
        if self.soc < 0.15:
            self.enter_safe(1)
        elif self.batt_v < UNDERVOLTAGE_V:                  # reachable with a shorted cell (7S) at low SoC
            self.enter_safe(5)
        elif self.batt.T < -3 or self.batt.T > 45:
            self.enter_safe(2)
        elif self.point_bad_s > 300:
            self.enter_safe(3)
        elif self.payload.T > 60 and self.mode == RELAY:
            self.mode = NOMINAL
            self.fdir_event = 4

    def link_budget(self, orb, service):
        user_vis = orb.pole_elev >= 20.0
        pl_ka = pointing_loss(self.point_err, 0.75, 27.25)
        pl_e = pointing_loss(self.point_err, 0.50, 26.0)
        r_user = max(orb.user_range, 100.0)
        c_hab = cn0(r_user, 27.25, 20, dish_gain(.60, 27.25), dish_gain(.75, 27.25), T_SYS, L_SURF + pl_ka)
        c_s = cn0(r_user, 2.06, self.s_power if service == 1 else 7.0, dish_gain(1.2, 2.06), 13, T_SYS, L_SURF)
        c_e = cn0(orb.earth_range, 26.0, 20, dish_gain(.50, 26.0), 50 + db10(T_SYS), T_SYS, 3 + pl_e)
        m_hab, m_s = extra_margin(c_hab, 60e6), extra_margin(c_s, 36e3)
        m_earth = extra_margin(c_e, 60e6)
        max_ret = 10 ** ((c_hab - EBN0 - DESIGN_MARGIN) / 10) / 1e6
        ka_user = service == 1
        ret = min(60.0, max_ret) if user_vis and ka_user else (0.108 if user_vis else 0.0)
        earth_ok = orb.earth_visible and self.ka_earth_on and service == 1
        earth_rate = min(60.0, 10 ** ((c_e - EBN0 - DESIGN_MARGIN) / 10) / 1e6) if earth_ok else (0.108 if orb.earth_visible else 0.0)
        if not user_vis:
            status = 1
        else:
            worst = min(m_hab if ka_user else m_s, m_earth if earth_ok else 99.0, m_s)
            if not orb.earth_visible or worst < 0:
                status = 4
            elif worst < 1.0 or service == 2:
                status = 3
            else:
                status = 2
        nan = float('nan')                                   # margins are undefined without a user in view
        return dict(margin_hab=m_hab if user_vis else nan, margin_earth=m_earth if earth_ok else nan,
                    margin_s=m_s if user_vis else nan,
                    ret=ret, earth=earth_rate, status=status, user_vis=user_vis)

    # ------------------------------------------------------------------ telemetry values
    def telemetry(self, orb, t):
        rng = self.rng
        obt = int(t)
        L = self.links
        mask = sum(1 << k for k in range(4) if self.rw_enabled[k])
        curr = [0.0 if not self.rw_enabled[k] else 0.10 + 0.00005 * abs(self.rw_speed[k]) + self.rw_extra_curr[k]
                + abs(rng.gauss(0, 0.01)) for k in range(4)]
        h_vec = [sum(s * 2 * pi / 60 * RW_INERTIA * a[i] for s, a in zip(self.rw_speed, RW_AXES)) for i in range(3)]
        h_total = sqrt(sum(c * c for c in h_vec))           # magnitude of the vector sum in the body frame
        heaters = (self.batt, self.prop, self.payload)
        return {
            'HK_SYSTEM': dict(OBT=obt, SC_MODE=self.mode, PAYLOAD_SERVICE=self.service(orb),
                              TC_ACC_CNT=self.tc_acc & 0xFFFF, TC_REJ_CNT=self.tc_rej & 0xFFFF,
                              LAST_TC_OPCODE=self.last_op, LAST_TC_SEQ=self.last_seq, LAST_TC_STATUS=self.last_status,
                              LAST_TC_REASON=self.last_reason, FDIR_EVENT=self.fdir_event,
                              FDIR_SAFE_CNT=self.fdir_safe_cnt & 0xFF,
                              CPU_LOAD=int(min(100, 22 + (14 if self.mode == RELAY else 0) + rng.gauss(0, 2))),
                              TM_PKT_CNT=self.tm_count),
            'HK_EPS': dict(OBT=obt, SA_POWER=self.sa_power, LOAD_POWER=self.load_power, BATT_SOC=100 * self.soc,
                           BATT_VOLT=self.batt_v, BATT_CURR=self.batt_i, BUS_VOLT=28.0 + rng.gauss(0, 0.02),
                           SA_STRINGS_OK=self.strings_ok, BATT_CELLS_OK=self.cells_ok,
                           MOON_SHADOW=orb.moon_shadow, EARTH_SHADOW=orb.earth_shadow),
            'HK_THERMAL': dict(OBT=obt, T_BATT=self.batt.T + rng.gauss(0, 0.05), T_PROP=self.prop.T + rng.gauss(0, 0.05),
                               T_PAYLOAD=self.payload.T + rng.gauss(0, 0.05), T_OBC=self.t_obc,
                               HTR_BATT_STATE=int(self.batt.out), HTR_BATT_MODE=self.batt.mode, HTR_BATT_LINE=self.batt.line,
                               HTR_PROP_STATE=int(self.prop.out), HTR_PROP_MODE=self.prop.mode, HTR_PROP_LINE=self.prop.line,
                               HTR_PL_STATE=int(self.payload.out), HTR_PL_MODE=self.payload.mode, HTR_PL_LINE=self.payload.line,
                               HTR_POWER=sum(n.heater_power() for n in heaters)),
            'HK_AOCS': dict(OBT=obt, AOCS_MODE=0 if self.mode == SAFE else 1, POINT_ERR=self.point_err,
                            RW1_SPEED=int(self.rw_speed[0]), RW2_SPEED=int(self.rw_speed[1]),
                            RW3_SPEED=int(self.rw_speed[2]), RW4_SPEED=int(self.rw_speed[3]),
                            RW1_CURR=curr[0], RW2_CURR=curr[1], RW3_CURR=curr[2], RW4_CURR=curr[3],
                            RW_ENABLED=mask, H_TOTAL=h_total, UNLOAD_ACTIVE=int(self.unload_left > 0),
                            PROP_MASS=self.prop_mass, TANK_PRESS=18.0 + 0.02 * (self.prop.T - 15) + rng.gauss(0, 0.01)),
            'HK_PAYLOAD': dict(OBT=obt, KA_EARTH_STATE=int(self.ka_earth_on and self.service(orb) == 1),
                               KA_USER_STATE=int(self.service(orb) == 1), S_BAND_PWR=self.s_power if self.mode == RELAY else 0.0,
                               POLE_ELEV=orb.pole_elev, EARTH_VISIBLE=int(orb.earth_visible),
                               USER_RANGE=orb.user_range, EARTH_RANGE=orb.earth_range,
                               MARGIN_HAB_KA=L['margin_hab'], MARGIN_EARTH_KA=L['margin_earth'], MARGIN_S_FWD=L['margin_s'],
                               RETURN_RATE=L['ret'], EARTH_RATE=L['earth'], DATA_VOLUME=self.data_gb, LINK_STATUS=L['status']),
            'HK_ORBIT': dict(OBT=obt, POS_X=orb.x[0], POS_Y=orb.x[1], POS_Z=orb.x[2],
                             VEL_X=orb.v[0], VEL_Y=orb.v[1], VEL_Z=orb.v[2], ALTITUDE=orb.altitude,
                             TRUE_ANOM=orb.true_anom, MISSION_DAY=t / 86400, ORBIT_NUM=orb.perilunes),
        }
