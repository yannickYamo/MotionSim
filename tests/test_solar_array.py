"""An array of like modules, held to the module: voltage times the number in series, current
times the number of strings, and the two figures an inverter's input is judged on, by hand."""

from __future__ import annotations

import numpy as np
import pytest

from motionsim.solar.array import Array
from motionsim.solar.modules import example


def test_series_multiplies_voltage_and_parallel_multiplies_current_exactly() -> None:
    m = example("roof_400")
    array = Array(m, series=10, strings=3)
    v = np.linspace(0.0, 40.0, 17)
    assert np.array_equal(array.current(10 * v, 700.0, 40.0), 3 * m.current(v, 700.0, 40.0))
    v_m, i_m, p_m = m.mpp(700.0, 40.0)
    assert array.mpp(700.0, 40.0) == (10 * v_m, 3 * i_m, 30 * p_m)
    assert array.v_oc(700.0, 40.0) == 10 * m.v_oc(700.0, 40.0)
    assert array.i_sc(700.0, 40.0) == 3 * m.i_sc(700.0, 40.0)
    curve_v, curve_i = array.curve(700.0, 40.0, points=50)
    module_v, module_i = m.curve(700.0, 40.0, points=50)
    assert np.array_equal(curve_v, 10 * module_v) and np.array_equal(curve_i, 3 * module_i)


def test_the_array_at_standard_conditions_is_the_datasheet_scaled() -> None:
    array = Array(example("roof_400"), series=10, strings=2)
    v, i, p = array.mpp()
    # 10 × 31.0 V, 2 × 12.91 A, 20 × 400.2 W.
    assert v == pytest.approx(310.0, rel=1e-6)
    assert i == pytest.approx(25.82, rel=1e-6)
    assert p == pytest.approx(8004.2, rel=1e-6)
    assert array.power_available([1000.0, 1000.0], [25.0, 25.0]) == pytest.approx([8004.2, 8004.2])


def test_the_coldest_open_circuit_voltage_is_the_coefficients_by_hand() -> None:
    array = Array(example("roof_400"), series=10, strings=2)
    # 35 K under 25 °C at −0.27 %/K: 371 V × (1 + 0.0945) = 406.06 V.
    assert array.v_oc_coldest(-10.0) == pytest.approx(406.06, rel=0.005)
    assert array.v_oc_coldest(-10.0) > array.v_oc() > array.v_oc_coldest(60.0)
    # In weaker light it is lower, so full light is the case to judge on.
    assert array.v_oc_coldest(-10.0, irradiance=200.0) < array.v_oc_coldest(-10.0)


def test_the_hottest_short_circuit_current_is_the_coefficients_by_hand() -> None:
    array = Array(example("roof_400"), series=10, strings=2)
    # 45 K over 25 °C at +0.05 %/K: 27.5 A × 1.0225 = 28.12 A.
    assert array.i_sc_hottest(70.0) == pytest.approx(28.12, rel=0.002)
    assert array.i_sc_hottest(70.0) > array.i_sc()
