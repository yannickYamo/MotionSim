"""A module's single-diode model, held to its datasheet: the four figures at standard test
conditions, the flat power at the maximum, and the three temperature coefficients; and the
solved current held to the diode's own equation."""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

from motionsim.solar import module as pv
from motionsim.solar.modules import DATASHEETS, example

KEYS = sorted(DATASHEETS)


@pytest.mark.parametrize("key", KEYS)
def test_the_fitted_curve_passes_through_the_datasheet_points(key: str) -> None:
    m, sheet = example(key), DATASHEETS[key]
    assert m.i_sc() == pytest.approx(sheet.i_sc, rel=0.005)
    assert m.v_oc() == pytest.approx(sheet.v_oc, rel=0.005)
    v, i, p = m.mpp()
    assert v == pytest.approx(sheet.v_mp, rel=0.005)
    assert i == pytest.approx(sheet.i_mp, rel=0.005)
    assert p == pytest.approx(sheet.v_mp * sheet.i_mp, rel=0.005)
    # The curve itself, asked at the datasheet's voltage, with no search for the maximum.
    assert float(m.current(sheet.v_mp)) == pytest.approx(sheet.i_mp, rel=0.005)
    assert float(m.current(sheet.v_oc)) == pytest.approx(0.0, abs=0.005 * sheet.i_sc)


@pytest.mark.parametrize("key", KEYS)
def test_the_power_is_flat_at_the_datasheet_maximum_and_nowhere_higher(key: str) -> None:
    m, sheet = example(key), DATASHEETS[key]
    h = 1e-3
    power = lambda v: v * float(m.current(v))
    slope = (power(sheet.v_mp + h) - power(sheet.v_mp - h)) / (2 * h)
    # At short circuit the slope is I_sc; at the maximum it is a thousandth of that or less.
    assert abs(slope) < 1e-3 * sheet.i_sc
    assert abs((power(0.9 * sheet.v_mp + h) - power(0.9 * sheet.v_mp - h)) / (2 * h)) > 0.1 * sheet.i_sc
    v, i = m.curve(points=2001)
    assert (v * i).max() <= sheet.v_mp * sheet.i_mp * (1 + 1e-9)
    assert (v * i).max() == pytest.approx(sheet.v_mp * sheet.i_mp, rel=1e-5)


@pytest.mark.parametrize("key", KEYS)
def test_the_parameters_are_those_of_a_real_module(key: str) -> None:
    m = example(key)
    assert 0.8 < m.ideality < 1.3
    assert m.ref.r_s > 0 and float(m.ref.g_sh) > 0 and float(m.ref.i_0) > 0
    # The photocurrent is the short-circuit current and the little the resistances take.
    assert float(m.ref.i_ph) == pytest.approx(m.sheet.i_sc, rel=0.01)
    assert float(m.ref.i_ph) > m.sheet.i_sc


@pytest.mark.parametrize(("irradiance", "t_cell"), [(1000.0, 25.0), (200.0, 5.0), (800.0, 65.0)])
def test_the_solved_current_satisfies_the_diode_equation(irradiance: float, t_cell: float) -> None:
    m = example("roof_400")
    p = m.at(irradiance, t_cell)
    v = np.linspace(-5.0, 1.3 * m.sheet.v_oc, 60)
    i = m.current(v, irradiance, t_cell)
    vd = v + i * p.r_s
    model = p.i_ph - p.i_0 * np.expm1(vd / p.a) - vd * p.g_sh
    assert i == pytest.approx(model, abs=1e-9)
    assert np.all(np.diff(i) < 0)  # more voltage, less current, everywhere
    one = (float(p.i_ph), float(p.i_0), float(p.a), p.r_s, float(p.g_sh))
    assert [pv.current_at(one, float(x)) for x in v] == pytest.approx(i, abs=1e-9)


def test_the_parameters_move_with_light_and_temperature_as_de_soto() -> None:
    m = example("roof_400")
    ref, hot = m.ref, m.at(500.0, 50.0)
    t_ref, t = 298.15, 323.15
    assert float(hot.a) == pytest.approx(float(ref.a) * t / t_ref)
    assert float(hot.g_sh) == pytest.approx(float(ref.g_sh) / 2)
    # Half the light, and 25 K at 0.05 %/K of 13.75 A: (I_ph + 0.172) / 2.
    assert float(hot.i_ph) == pytest.approx((float(ref.i_ph) + 0.0005 * 13.75 * 25) / 2)
    # The band gap at 50 °C is 1.121 × (1 − 0.0002677 × 25) = 1.1135 eV.
    k = 8.617333e-5
    grown = (t / t_ref) ** 3 * math.exp(1.121 / (k * t_ref) - 1.1135 / (k * t))
    assert float(hot.i_0) == pytest.approx(float(ref.i_0) * grown, rel=1e-3)
    assert 20 < grown < 60  # a saturation current grows some thirtyfold in 25 K


@pytest.mark.parametrize("key", KEYS)
def test_voltage_falls_and_current_rises_with_temperature_by_the_datasheet(key: str) -> None:
    m, sheet = example(key), DATASHEETS[key]
    span = 20.0
    beta = (m.v_oc(1000.0, 25.0 + span) - m.v_oc()) / span / sheet.v_oc
    alpha = (m.i_sc(1000.0, 25.0 + span) - m.i_sc()) / span / sheet.i_sc
    gamma = (m.mpp(1000.0, 25.0 + span)[2] - m.mpp()[2]) / span / sheet.p_max
    assert beta < 0 < alpha
    assert beta == pytest.approx(sheet.beta_voc, rel=0.05)
    assert alpha == pytest.approx(sheet.alpha_isc, rel=0.05)
    assert gamma == pytest.approx(sheet.gamma_pmax, rel=0.10)


def test_short_circuit_current_is_linear_in_the_light() -> None:
    m = example("field_550")
    light = np.array([100.0, 250.0, 500.0, 1000.0])
    i_sc = m.current(0.0, light)
    # The shunt takes 0.1 % of it in full light and less in less, so the line is that straight.
    assert i_sc / i_sc[-1] == pytest.approx(light / 1000.0, rel=2e-3)
    assert m.i_sc(0.0) == 0.0 and m.v_oc(0.0) == 0.0
    assert m.mpp(0.0) == (0.0, 0.0, 0.0)


def test_less_light_lowers_the_open_circuit_voltage_by_the_diode_law() -> None:
    m = example("roof_400")
    # A tenth of the light takes a·ln 10 off, less the little the shunt adds back.
    fall = m.v_oc() - m.v_oc(100.0)
    assert fall == pytest.approx(float(m.ref.a) * math.log(10), rel=0.05)


def test_the_available_power_over_a_series_is_each_points_maximum() -> None:
    m = example("portable_100")
    light, t_cell = np.array([0.0, 300.0, 1000.0]), np.array([10.0, 30.0, 60.0])
    each = [m.mpp(float(g), float(t))[2] for g, t in zip(light, t_cell, strict=True)]
    assert m.power_available(light, t_cell) == pytest.approx(each)
    assert each[0] == 0.0 and each[2] < 100.0 < 1.2 * each[2]


def test_the_made_up_modules_are_named_as_examples_and_give_their_power() -> None:
    for key, watts in (("roof_400", 400), ("field_550", 550), ("portable_100", 100)):
        sheet = DATASHEETS[key]
        assert sheet.name.startswith("example ") and str(watts) in sheet.name
        assert sheet.p_max == pytest.approx(watts, rel=0.005)
        assert 0.60 < sheet.v_oc / sheet.cells < 0.76  # V a silicon cell shows at open circuit


def test_figures_no_diode_can_give_are_refused_in_words() -> None:
    # A silicon cell's voltage falls by 0.2 to 0.4 %/K: 0.05 %/K would take an ideality of 0.6,
    # and a voltage that rises with temperature no diode gives.
    for beta in (-0.0005, 0.001):
        odd = dataclasses.replace(DATASHEETS["roof_400"], beta_voc=beta)
        with pytest.raises(ValueError, match="open-circuit coefficient"):
            pv.fitted(odd)
