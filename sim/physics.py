"""Orbit and geometry for one ELFO relay satellite.

Physics is a line-by-line port of ELFO_Final_Analiz/sim.cpp (the team's merged 8-year propagator):
Moon point mass + lunar J2 about the moving spin axis, Earth and Sun third-body perturbations
from ERFA ephemerides, fixed-step RK4, conical lunar and terrestrial shadows. The only difference
is that the ephemeris table is built on the fly for the simulated window instead of read from
bodies.bin, so the simulator needs no pre-generated files.

Frame: Moon-centred, J2000 equatorial axes, km and km/s. Time: seconds since 2030-01-01T00:00 TT.
"""
from math import sin, cos, sqrt, asin, acos, pi
from datetime import date

import numpy as np
import erfa

MU = 4902.8            # km3/s2, Moon
R_MOON = 1737.4        # km
J2 = 0.0002027
MU_E = 398600.436
MU_S = 132712440018.0
R_SUN = 695700.0
R_EARTH = 6378.1
D = pi / 180
J2000 = 2451545.0
AU = 149597870.7
D0 = (date(2030, 1, 1) - date(2000, 1, 1)).days - 0.5      # days from J2000 to the epoch
LIMB_MARGIN = 50.0     # km added to the lunar radius for the Earth link (terrain and antenna pattern)
NODE_EPOCH = (125.04455 - 0.05295376 * 10957.5) * D         # Moon's node at 2030-01-01


# ---------------------------------------------------------------- small vector helpers (tuples)
def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def mul(a, k): return (a[0] * k, a[1] * k, a[2] * k)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def norm(a): return sqrt(dot(a, a))
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def rx(v, a): return (v[0], cos(a) * v[1] - sin(a) * v[2], sin(a) * v[1] + cos(a) * v[2])
def rz(v, a): return (cos(a) * v[0] - sin(a) * v[1], sin(a) * v[0] + cos(a) * v[1], v[2])


class Ephemeris:
    """Hourly Earth and Sun positions seen from the Moon plus the lunar pole, Catmull-Rom interpolated."""

    def __init__(self, t_start, span_days=40):
        self.build(t_start, span_days)

    def build(self, t_start, span_days):
        h0 = int(t_start // 3600) - 2
        hours = np.arange(h0, h0 + int(span_days * 24) + 6)
        d = D0 + hours / 24.0
        r_moon = erfa.moon98(J2000, d)['p'] * AU
        sun = -erfa.epv00(J2000, d)[0]['p'] * AU - r_moon
        node = np.deg2rad(125.04455 - 0.05295376 * d)
        i, eps = np.deg2rad(-1.543), np.deg2rad(23.4392911)       # Cassini-state lunar pole
        x, y, z = np.sin(i) * np.sin(node), -np.sin(i) * np.cos(node), np.cos(i) * np.ones_like(node)
        pole = np.stack((x, y * np.cos(eps) - z * np.sin(eps), y * np.sin(eps) + z * np.cos(eps)), axis=-1)
        self.h0 = h0
        self.tab = np.hstack((-r_moon, sun, pole)).tolist()
        self.h_end = h0 + len(self.tab) - 3

    def get(self, t):
        """Returns (earth, sun, pole) at t seconds (vectors seen from the Moon)."""
        hour = t / 3600.0
        if hour < self.h0 + 1 or hour >= self.h_end:
            self.build(t, 40)
        i = int(hour - self.h0)
        u = hour - self.h0 - i
        a, b, c, d = self.tab[i - 1], self.tab[i], self.tab[i + 1], self.tab[i + 2]
        s = [b[k] + u * .5 * (c[k] - a[k] + u * (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k] + u * (3 * (b[k] - c[k]) + d[k] - a[k])))
             for k in range(9)]
        return (s[0], s[1], s[2]), (s[3], s[4], s[5]), (s[6], s[7], s[8])


def point(x, m):
    s = dot(x, x)
    return mul(x, m / (s * sqrt(s)))


def accel(x, body):
    ear, sun, p = body
    r = norm(x)
    z = dot(x, p)
    j = mul(sub(mul(x, 5 * z * z / r / r - 1), mul(p, 2 * z)), 1.5 * MU * J2 * R_MOON * R_MOON / r ** 5)
    acc = add(point(x, -MU), j)
    acc = add(acc, sub(point(sub(ear, x), MU_E), point(ear, MU_E)))
    acc = add(acc, sub(point(sub(sun, x), MU_S), point(sun, MU_S)))
    return acc


def elements_to_state(a, e, inc_deg, raan_deg, M_deg, omega_deg=90.0):
    """EP-frame elements (x = Moon's node on the ecliptic, z = Moon orbit normal) -> inertial state.
    Same rotation chain as sim.cpp init(); omega = 90 deg puts apolune over the south pole."""
    M, inc, Om = M_deg * D, inc_deg * D, raan_deg * D
    E = M
    for _ in range(60):
        E -= (E - e * sin(E) - M) / (1 - e * cos(E))
    n = sqrt(MU / a ** 3)
    den = 1 - e * cos(E)
    xp = (a * (cos(E) - e), a * sqrt(1 - e * e) * sin(E), 0.0)
    vp = (-a * n * sin(E) / den, a * n * sqrt(1 - e * e) * cos(E) / den, 0.0)

    def rot(q):
        q = rz(q, omega_deg * D)
        q = rx(q, inc)
        q = rz(q, Om)
        q = rx(q, 5.145 * D)
        q = rz(q, NODE_EPOCH)
        return rx(q, 23.4392911 * D)
    return rot(xp), rot(vp)


def shade(s, b, rad):
    """0 = sunlit, 1 = penumbra, 2 = umbra for an occulting body at b (s = Sun), both seen from the satellite."""
    l = norm(b)
    if dot(s, b) / l < 0:
        return 0
    d = norm(sub(b, mul(s, dot(s, b) / dot(s, s))))
    bs = R_SUN * l / norm(s)
    r = rad * sqrt(1 - R_SUN * R_SUN / dot(s, s))
    bs *= sqrt(1 - rad * rad / (l * l))
    return 2 if d < r - bs else 1 if d < r + bs else 0


def fractional(s, b, rad, level):
    """Occulted fraction of a uniform solar disc."""
    if level == 0:
        return 0.0
    if level == 2:
        return 1.0
    u, v = norm(s), norm(b)
    r, Rb = asin(R_SUN / u), asin(rad / v)
    z = acos(min(1.0, dot(s, b) / (u * v)))
    if z >= r + Rb:
        return 0.0
    if z <= Rb - r:
        return 1.0
    t = acos(min(1., max(-1., (z * z + r * r - Rb * Rb) / (2 * z * r))))
    w = acos(min(1., max(-1., (z * z + Rb * Rb - r * r) / (2 * z * Rb))))
    return (r * r * (t - .5 * sin(2 * t)) + Rb * Rb * (w - .5 * sin(2 * w))) / (pi * r * r)


class Orbit:
    def __init__(self, a, e, inc, raan, M, t0=0.0, t_start=0.0, step=60.0, log=None):
        self.eph = Ephemeris(t0)
        self.x, self.v = elements_to_state(a, e, inc, raan, M)
        self.t = t0
        self.step = step
        self.perilunes = 0
        self._rdot = dot(self.x, self.v)
        if t_start > t0:
            if log:
                log(f'pre-propagating {(t_start - t0) / 86400:.1f} days to the start epoch ...')
            self.advance(t_start - t0)                      # same step as sim.cpp: same trajectory
            self.perilunes = 0
        self.update_geometry()

    def advance(self, dt, h=None):
        h = h or self.step
        end = self.t + dt
        while self.t < end - 1e-9:
            hh = min(h, end - self.t)
            b, c, d = self.eph.get(self.t), self.eph.get(self.t + hh / 2), self.eph.get(self.t + hh)
            x, v = self.x, self.v
            g = accel(x, b)
            v2 = add(v, mul(g, hh * .5))
            g2 = accel(add(x, mul(v, hh * .5)), c)
            v3 = add(v, mul(g2, hh * .5))
            g3 = accel(add(x, mul(v2, hh * .5)), c)
            v4 = add(v, mul(g3, hh))
            g4 = accel(add(x, mul(v3, hh)), d)
            self.x = add(x, mul(add(add(v, mul(add(v2, v3), 2)), v4), hh / 6))
            self.v = add(v, mul(add(add(g, mul(add(g2, g3), 2)), g4), hh / 6))
            self.t += hh
            rdot = dot(self.x, self.v)
            if self._rdot < 0 <= rdot:
                self.perilunes += 1
            self._rdot = rdot

    def update_geometry(self):
        ear, sun, p = self.eph.get(self.t)
        x = self.x
        sv = sub(sun, x)
        m = shade(sv, mul(x, -1.0), R_MOON)
        w = shade(sv, sub(ear, x), R_EARTH)
        self.moon_shadow = fractional(sv, mul(x, -1.0), R_MOON, m)
        self.earth_shadow = fractional(sv, sub(ear, x), R_EARTH, w)
        up = mul(p, -1.0)                                   # south pole direction
        rel = sub(x, mul(up, R_MOON))
        self.pole_elev = asin(dot(rel, up) / norm(rel)) / D
        self.user_range = norm(rel)
        to_e = sub(ear, x)
        self.earth_range = norm(to_e)
        # Earth occulted by the Moon? closest approach of the satellite->Earth line to the Moon centre
        k = -dot(x, to_e) / dot(to_e, to_e)
        self.earth_visible = not (0 < k < 1 and norm(add(x, mul(to_e, k))) < R_MOON + LIMB_MARGIN)
        self.altitude = norm(x) - R_MOON
        # osculating true anomaly
        r, v2 = norm(x), dot(self.v, self.v)
        ev = mul(sub(mul(x, v2 - MU / r), mul(self.v, dot(x, self.v))), 1 / MU)
        e = norm(ev)
        cos_nu = max(-1.0, min(1.0, dot(ev, x) / (e * r)))
        nu = acos(cos_nu) / D
        self.true_anom = nu if dot(x, self.v) >= 0 else 360.0 - nu
        self.sun_dir = mul(sv, 1 / norm(sv))
        self.earth_dir = mul(to_e, 1 / self.earth_range)


def find_events(sat, days, start_day=0.0, step=60.0):
    """Shadow events of one satellite: list of (kind, start_day, duration_min, depth)."""
    from db import elfo_db as db
    s = db.SATELLITES[sat]
    o = db.ORBIT
    orb = Orbit(o['a'] + s['da'], o['e'], o['i'], s['raan'], s['M'], t0=0.0, t_start=start_day * 86400)
    events, cur = [], {}
    t_end = orb.t + days * 86400
    while orb.t < t_end:
        orb.advance(step)
        orb.update_geometry()
        for kind, f in (('MOON', orb.moon_shadow), ('EARTH', orb.earth_shadow)):
            if f > 0:
                c = cur.setdefault(kind, [orb.t - step, 0.0, 0.0])
                c[1] += step
                c[2] = max(c[2], f)
            elif kind in cur:
                t0, dur, depth = cur.pop(kind)
                events.append((kind, t0 / 86400, dur / 60, depth))
    return events
