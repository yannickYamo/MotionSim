"""A photovoltaic module from its datasheet: the single-diode model fitted to the figures at
standard test conditions, and its current at any voltage, light and cell temperature.

The model is one diode with a series and a shunt resistance:

    I = I_ph − I_0 (exp((V + I R_s) / a) − 1) − (V + I R_s) G_sh,    a = n N_s k T / q

The five parameters are fitted by De Soto's method (De Soto, Klein and Beckman, 2006): the
curve passes through the short-circuit point, the open-circuit point and the maximum power
point, the power's slope is zero there, and the open-circuit voltage falls with temperature
by the datasheet's coefficient. Away from standard conditions the parameters move as De Soto
has them: the photocurrent with the light and with the short-circuit coefficient, the
saturation current with the cube of temperature and the band gap, the diode's voltage `a`
with temperature, the shunt conductance with the light, the series resistance not at all.

Assumed: every cell alike and equally lit (no partial shading, no bypass diodes), crystalline
silicon's band gap, no spectral or angle-of-incidence loss, no reverse breakdown.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.optimize import brentq

G_STC = 1000.0  # W/m², the light at standard test conditions
T_STC = 25.0  # °C, the cell there
KELVIN = 273.15  # K at 0 °C
K_EV = 8.617333e-5  # eV/K, Boltzmann's constant
E_GAP = 1.121  # eV, silicon's band gap at 25 °C
E_GAP_SLOPE = -0.0002677  # 1/K, how the band gap moves with temperature, of itself
IDEALITY = (0.75, 2.0)  # the diode ideality factors a fit is looked for between
FIT_SPAN = 10.0  # K each side of 25 °C, over which the open-circuit coefficient is matched
NEWTON_MOST = 200  # steps; a voltage far over open circuit takes the most
BISECTIONS = 60  # halvings of the span the maximum power point is looked for in
EXP_MOST = 600.0  # the largest exponent taken, so a voltage far out of range stays a number

Floats = NDArray[np.float64]


@dataclass(frozen=True)
class Datasheet:
    """A module's figures at standard test conditions, as its datasheet gives them."""

    name: str
    v_oc: float  # V, open circuit
    i_sc: float  # A, short circuit
    v_mp: float  # V at maximum power
    i_mp: float  # A at maximum power
    cells: int  # in series
    alpha_isc: float  # 1/K, the short-circuit current's coefficient, of itself
    beta_voc: float  # 1/K, the open-circuit voltage's, of itself (negative)
    gamma_pmax: float  # 1/K, the maximum power's, of itself (negative)
    noct: float = 45.0  # °C, the nominal operating cell temperature

    @property
    def p_max(self) -> float:
        return self.v_mp * self.i_mp


@dataclass(frozen=True)
class Parameters:
    """The five parameters at one light and temperature, or at a series of them."""

    i_ph: Floats  # A, photocurrent
    i_0: Floats  # A, the diode's saturation current
    a: Floats  # V, the diode's voltage: n N_s k T / q
    r_s: float  # Ω in series
    g_sh: Floats  # S across the diode

    def diode(self, vd: Floats) -> tuple[Floats, Floats]:
        """The terminal current with `vd` across the diode, and its slope against `vd`."""
        grown = np.exp(np.minimum(vd / self.a, EXP_MOST))
        return self.i_ph - self.i_0 * (grown - 1.0) - self.g_sh * vd, -self.i_0 / self.a * grown - self.g_sh


def current(p: Parameters, v: ArrayLike) -> Floats:
    """A at the terminals at `v`. The diode's own voltage is found by Newton's method from above
    it, where each step lands above it again, so it cannot overshoot."""
    v = np.asarray(v, dtype=float)
    vd = v + p.r_s * p.i_ph
    for _ in range(NEWTON_MOST):
        i, slope = p.diode(vd)
        step = (vd - v - p.r_s * i) / (1.0 - p.r_s * slope)
        vd = vd - step
        if np.all(np.abs(step) <= 1e-12 * (1.0 + np.abs(vd))):
            break
    return p.diode(vd)[0]


def current_at(p: tuple[float, float, float, float, float], v: float) -> float:
    """`current` for one voltage and one set of (i_ph, i_0, a, r_s, g_sh) in plain numbers: what
    a loop stepping through a day calls, a hundred thousand times."""
    i_ph, i_0, a, r_s, g_sh = p
    vd = v + r_s * i_ph
    i = i_ph
    for _ in range(NEWTON_MOST):
        grown = math.exp(min(vd / a, EXP_MOST))
        i = i_ph - i_0 * (grown - 1.0) - g_sh * vd
        step = (vd - v - r_s * i) / (1.0 + r_s * (i_0 / a * grown + g_sh))
        vd -= step
        if abs(step) <= 1e-12 * (1.0 + abs(vd)):
            break
    return i_ph - i_0 * (math.exp(min(vd / a, EXP_MOST)) - 1.0) - g_sh * vd


def open_circuit(p: Parameters) -> Floats:
    """V at no current, by Newton's method down from the voltage an unshunted diode would reach."""
    v = p.a * np.log1p(p.i_ph / p.i_0)
    for _ in range(NEWTON_MOST):
        i, slope = p.diode(v)
        step = i / slope
        v = v - step
        if np.all(np.abs(step) <= 1e-12 * (1.0 + np.abs(v))):
            break
    return np.asarray(v, dtype=float)


def _power_slope(p: Parameters, vd: Floats) -> Floats:
    """dP/dVd, the power's slope against the diode's voltage: it has the sign of dP/dV."""
    i, slope = p.diode(vd)
    return (1.0 - p.r_s * slope) * i + (vd - p.r_s * i) * slope


def max_power(p: Parameters) -> tuple[Floats, Floats]:
    """(V, A) at the maximum power point: where the power's slope crosses zero between short
    and open circuit, by bisection on the diode's voltage."""
    low = np.zeros_like(np.asarray(p.i_ph, dtype=float))
    high = open_circuit(p) + low
    for _ in range(BISECTIONS):
        mid = (low + high) / 2
        rising = _power_slope(p, mid) > 0
        low, high = np.where(rising, mid, low), np.where(rising, high, mid)
    vd = (low + high) / 2
    i = p.diode(vd)[0]
    return vd - p.r_s * i, i


@dataclass(frozen=True)
class Module:
    """A module: its datasheet and the five parameters fitted to it at standard conditions."""

    sheet: Datasheet
    ref: Parameters

    @property
    def ideality(self) -> float:
        """The diode's ideality factor n."""
        return float(self.ref.a) / (self.sheet.cells * K_EV * (T_STC + KELVIN))

    def at(self, irradiance: ArrayLike = G_STC, t_cell: ArrayLike = T_STC) -> Parameters:
        """The five parameters at this light (W/m²) and cell temperature (°C), as De Soto."""
        light = np.maximum(np.asarray(irradiance, dtype=float), 0.0) / G_STC
        t = np.asarray(t_cell, dtype=float) + KELVIN
        t_ref = T_STC + KELVIN
        gap = E_GAP * (1.0 + E_GAP_SLOPE * (t - t_ref))
        i_0 = self.ref.i_0 * (t / t_ref) ** 3 * np.exp(E_GAP / (K_EV * t_ref) - gap / (K_EV * t))
        i_ph = light * (self.ref.i_ph + self.sheet.alpha_isc * self.sheet.i_sc * (t - t_ref))
        i_ph, i_0, a, g_sh = np.broadcast_arrays(i_ph, i_0, self.ref.a * t / t_ref, self.ref.g_sh * light)
        return Parameters(i_ph, i_0, a, self.ref.r_s, g_sh)

    def current(self, v: ArrayLike, irradiance: ArrayLike = G_STC, t_cell: ArrayLike = T_STC) -> Floats:
        """A at `v`; negative over open circuit, where the diode takes more than the light gives."""
        return current(self.at(irradiance, t_cell), v)

    def curve(self, irradiance: float = G_STC, t_cell: float = T_STC, points: int = 200) -> tuple[Floats, Floats]:
        """(V, A) from short circuit to open circuit, evenly spaced in voltage."""
        p = self.at(irradiance, t_cell)
        v = np.linspace(0.0, float(open_circuit(p)), points)
        return v, current(p, v)

    def v_oc(self, irradiance: float = G_STC, t_cell: float = T_STC) -> float:
        return float(open_circuit(self.at(irradiance, t_cell)))

    def i_sc(self, irradiance: float = G_STC, t_cell: float = T_STC) -> float:
        return float(current(self.at(irradiance, t_cell), 0.0))

    def mpp(self, irradiance: float = G_STC, t_cell: float = T_STC) -> tuple[float, float, float]:
        """(V, A, W) at the maximum power point."""
        v, i = max_power(self.at(irradiance, t_cell))
        return float(v), float(i), float(v * i)

    def power_available(self, irradiance: ArrayLike, t_cell: ArrayLike) -> Floats:
        """W at the maximum power point, for a series of lights and cell temperatures."""
        v, i = max_power(self.at(irradiance, t_cell))
        return v * i


def _through_the_points(sheet: Datasheet, a: float, r_s: float) -> Parameters:
    """The photocurrent, saturation current and shunt conductance that put the curve through
    short circuit, open circuit and the maximum power point, for a given `a` and R_s: three
    equations, linear in the three. The saturation current is solved as I_0 exp(V_oc / a), so
    the numbers stay near one."""
    at = np.array([sheet.i_sc * r_s, sheet.v_oc, sheet.v_mp + sheet.i_mp * r_s])  # V across the diode
    grown = np.exp((at - sheet.v_oc) / a) - math.exp(-sheet.v_oc / a)
    rows = np.column_stack([np.ones(3), -grown, -at])
    i_ph, scaled, g_sh = np.linalg.solve(rows, np.array([sheet.i_sc, 0.0, sheet.i_mp]))
    return Parameters(
        np.asarray(i_ph), np.asarray(scaled * math.exp(-sheet.v_oc / a)), np.asarray(a), r_s, np.asarray(g_sh)
    )


def _flat_at_mpp(sheet: Datasheet, a: float) -> Parameters | None:
    """Those parameters with the R_s that makes the power's slope zero at the maximum power
    point, or None where no R_s does with a shunt that conducts."""
    vd = np.asarray(sheet.v_mp)

    def slope(r_s: float) -> float:
        return float(_power_slope(_through_the_points(sheet, a, r_s), vd + sheet.i_mp * r_s))

    most = (sheet.v_oc - sheet.v_mp) / sheet.i_mp
    grid = np.linspace(0.0, most, 41)[:-1]
    signs = [slope(r) for r in grid]
    for low, high, s_low, s_high in zip(grid, grid[1:], signs, signs[1:], strict=False):
        if s_low * s_high <= 0:
            found = _through_the_points(sheet, a, brentq(slope, low, high, xtol=1e-14))
            if found.g_sh >= 0 and found.i_0 > 0:
                return found
    return None


def _voc_slope(module: Module) -> float:
    """V/K the fitted model's open-circuit voltage moves at standard conditions."""
    return (module.v_oc(G_STC, T_STC + FIT_SPAN) - module.v_oc(G_STC, T_STC - FIT_SPAN)) / (2 * FIT_SPAN)


def fitted(sheet: Datasheet) -> Module:
    """The module with its five parameters fitted to the datasheet, by De Soto's method: for
    each ideality the other four are set by the three points and the flat power at the maximum,
    and the ideality is the one whose open-circuit voltage falls with temperature as stated."""
    thermal = sheet.cells * K_EV * (T_STC + KELVIN)
    target = sheet.beta_voc * sheet.v_oc

    def missed(n: float) -> float | None:
        found = _flat_at_mpp(sheet, n * thermal)
        return None if found is None else _voc_slope(Module(sheet, found)) - target

    tried = [(n, missed(n)) for n in np.linspace(*IDEALITY, 41)]
    held = [(n, m) for n, m in tried if m is not None]
    for (n_low, m_low), (n_high, m_high) in zip(held, held[1:], strict=False):
        if m_low * m_high <= 0:
            n = brentq(lambda x: missed(x) or 0.0, n_low, n_high, xtol=1e-10)
            found = _flat_at_mpp(sheet, n * thermal)
            assert found is not None
            return Module(sheet, found)
    raise ValueError(
        f"{sheet.name}: no single-diode model passes through these figures with an open-circuit "
        f"coefficient of {100 * sheet.beta_voc:.2f} %/K; check the datasheet's figures against each other"
    )
