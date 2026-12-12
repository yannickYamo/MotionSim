"""The unit's capacitor banks: each sized and its currents worked out by hand, built once and
judged at each load, and what they lose drawn from the cells."""

from __future__ import annotations

import math
import tempfile
from pathlib import Path

import numpy as np
import pytest

from motionsim import guard, page
from motionsim.pack import LOW
from motionsim.power import capacitor, system
from motionsim.power.passives import Wound
from motionsim.power.system import capacitors, steady
from motionsim.service.unit.model import unit_of


@pytest.fixture(scope="module")
def unit():
    return unit_of({}, page.Workspace(Path(tempfile.mkdtemp())))[0]


USUAL = system.Case(0.8, 0.5, 25.0, 40.0)


@pytest.mark.parametrize(("m", "pf"), [(0.4, 1.0), (0.8, 0.8), (1.0, 0.3), (1.0, 1.0)])
def test_what_an_inverter_leaves_on_its_bus_is_its_legs_switched_currents_less_their_mean(m, pf) -> None:
    """The closed form against three legs switched on a triangle carrier, sampled."""
    n_line, n_carrier = 360, 400
    phi = math.acos(pf)
    square = total = 0.0
    carrier = 2 * np.abs(2 * ((np.arange(n_carrier) + 0.5) / n_carrier) - 1) - 1  # −1 to 1
    for k in range(n_line):
        theta = 2 * math.pi * (k + 0.5) / n_line
        i_dc = np.zeros(n_carrier)
        for leg in range(3):
            at = theta - leg * 2 * math.pi / 3
            i_dc += np.where(m * math.cos(at) > carrier, math.sqrt(2) * math.cos(at - phi), 0.0)
        square += float(np.mean(i_dc**2))
        total += float(np.mean(i_dc))
    expected = math.sqrt(square / n_line - (total / n_line) ** 2)
    assert capacitors.inverter_ripple(1.0, m, pf) == pytest.approx(expected, rel=0.01)


def test_the_bus_s_bank_holds_a_quarter_millisecond_of_the_rated_power_within_a_tenth(unit) -> None:
    c = capacitors.bus_capacitance(unit)
    v = unit.boost.v_bus
    # The energy between the bus and nine tenths of it is the rated power for 0.25 ms.
    assert c * (v**2 - (0.9 * v) ** 2) / 2 == pytest.approx(unit.rated_va * 2.5e-4)
    r = steady.run(unit, 80e3, USUAL)
    bus = r.capacitors["inverter"][0]
    assert bus.id == "bus_capacitor" and bus.figures["farad"] >= c and bus.level == guard.Level.ok
    # It carries what the inverter and the boost leave on it, which do not keep step.
    inv = r.inverter
    i = math.hypot(capacitors.inverter_ripple(inv.i_rms, inv.modulation_index, inv.power_factor), r.boost.cap_b)
    assert bus.figures["i_can"] == pytest.approx(i / bus.count, rel=1e-9)


def test_a_bank_is_the_same_cans_at_every_load_and_air_and_loses_more_under_more(unit) -> None:
    light, usual, hot = (
        steady.run(unit, p, system.Case(0.8, 0.5, 25.0, t)) for p, t in ((20e3, 40.0), (80e3, 40.0), (80e3, 55.0))
    )
    for stage, banks in usual.capacitors.items():
        for at, other in zip(banks, light.capacitors[stage], strict=True):
            assert at.figures["core"] == other.figures["core"] and at.count == other.count
        for at, other in zip(banks, hot.capacitors[stage], strict=True):
            assert at.figures["core"] == other.figures["core"]
            assert other.figures["t_hot"] == pytest.approx(at.figures["t_hot"] + 15.0, abs=0.5)
            assert other.figures["life"] < at.figures["life"]
    assert light.capacitors["inverter"][0].loss < usual.capacitors["inverter"][0].loss


def test_what_the_banks_lose_is_drawn_from_the_cells(unit) -> None:
    r = steady.run(unit, 80e3, USUAL)
    battery = sum(w.loss for w in r.capacitors["boost"])
    rest = sum(w.loss for k, ws in r.capacitors.items() if k != "boost" for w in ws)
    assert rest > 1.0
    # The boost draws what the bus asks; the banks behind it are given through its efficiency.
    # And the unit's own control supplies, from the pack itself.
    own = r.supplies.drawn
    assert r.p_pack == pytest.approx(r.boost.p_in + battery + rest / r.boost.efficiency + own, rel=1e-12)
    assert capacitors.drawn(r, r.capacitors) == pytest.approx(battery + rest / r.boost.efficiency)
    assert r.efficiency == pytest.approx(80e3 / r.p_pack)


def test_the_filter_s_capacitors_carry_the_line_s_current_and_the_inductor_s_ripple(unit) -> None:
    r = steady.run(unit, 80e3, USUAL)
    f = r.capacitors["inverter"][1]
    inv = r.inverter
    assert (f.id, f.count) == ("filter_capacitor", 3)
    v_phase = unit.output.v_ll / math.sqrt(3)
    line = v_phase * 2 * math.pi * unit.output.f * inv.filter.farad
    ripple = inv.v_bus / (6 * inv.op.f_sw * inv.filter.henry) / math.sqrt(12)
    assert f.figures["i_can"] == pytest.approx(math.hypot(line, ripple), rel=1e-9)
    # On a line a film can's class is twice the line's peak, with the usual fifth kept: 900 V on 400 V.
    assert "900 V" in str(f.figures["core"]) and f.figures["farad"] == pytest.approx(3 * inv.filter.farad)
    # A film can's resistance is its loss angle over ωC at 10 kHz.
    esr = capacitor.FILM.tan_delta / (2 * math.pi * capacitor.FILM.f_ref * inv.filter.farad)
    assert f.loss == pytest.approx(3 * math.hypot(line, ripple) ** 2 * esr, rel=1e-9)


def test_the_battery_side_s_bank_is_built_for_a_phase_s_own_ripple(unit) -> None:
    r = steady.run(unit, 80e3, USUAL)
    (bank,) = r.capacitors["boost"]
    v_low, phases = unit.pack.ocv(LOW), unit.boost.phases
    swing = 0.3 * unit.rated_va / (phases * v_low)
    # One phase's triangle, shared by the phases: ΔI / √12 / phases; held to a hundredth of the pack's voltage.
    i = swing / math.sqrt(12) / phases
    farad = math.sqrt(12) * i / (8 * phases * r.boost.f_sw * 0.01 * v_low)
    # A few µF: one can of the bus's class holds far more, and carries the ripple.
    assert 1e-6 < farad < bank.figures["farad"] and bank.count == 1
    assert bank.figures["i_can"] == pytest.approx(r.boost.cap_a)
    assert bank.level == guard.Level.ok


def test_a_charger_s_link_holds_the_mains_rhythm_to_a_twentieth(unit) -> None:
    # 13 A rms at 100 Hz on 390 V: its peak is √2 · 13 A, and C = I_peak / (ω · ΔV / 2).
    farad = capacitors.link_capacitance(390.0, (1e-3, 13.0), (65e3, 50.0))
    swing = 2 * math.sqrt(2) * 13.0 / (2 * math.pi * 100 * farad)
    assert swing == pytest.approx(0.05 * 390.0)
    c = system.charge_ac(unit, 25.0, 40.0)
    (bank,) = c.capacitors
    assert bank.id == "link_capacitor" and bank.level == guard.Level.ok
    assert c.p_drawn == pytest.approx((c.pfc.p_in + bank.loss) * unit.chargers.count)


def test_a_can_takes_the_room_its_energy_asks_of_its_kind() -> None:
    can = capacitor.can_of(capacitor.FILM, 900.0)
    assert can.volume == pytest.approx(can.c * 900.0**2 / 2 / 0.15e6)
    assert capacitor.can_of(capacitor.SNAP_IN, 450.0).volume == pytest.approx(
        capacitor.can_of(capacitor.SNAP_IN, 450.0).c * 450.0**2 / 2 / 1e6
    )


def test_a_bank_s_checks_are_the_unit_s_limits() -> None:
    w = Wound("bus_capacitor", "bus capacitors", 4, 1.0, 1e-3, "", {}, (
        guard.Check(guard.Level.fail, "ripple current", "40 A a can", "capacitor"),
        guard.Check(guard.Level.caution, "hot spot", "98 °C", "capacitor"),
        guard.Check(guard.Level.fail, "life", "9,000 h", "capacitor"),
    ))  # fmt: skip
    out: list[system.Limit] = []
    capacitors.checks({"inverter": [w]}, out)
    assert [(x.stage, x.topic) for x in out] == [
        ("inverter", "ripple current"), ("inverter", "temperature"), ("inverter", "temperature"),
    ]  # fmt: skip
    assert out[0].words == "the bus capacitors: 40 A a can"


def test_a_bank_is_never_short_of_the_capacitance_it_was_built_for() -> None:
    for k in range(4000):
        farad = 1e-3 * (1 + 1.5 * k / 4000)
        ask = capacitors._Ask(("bus_capacitor", "bus capacitors"), 800.0, farad, 5.0, 800.0, 5.0)
        bank = capacitors._bank(ask, 40.0)
        assert bank.level == guard.Level.ok, (farad, [c.message for c in bank.checks if c.level != guard.Level.ok])
        assert bank.figures["farad"] >= farad


def test_an_output_over_the_highest_class_of_can_is_said_not_crashed(unit) -> None:
    from dataclasses import replace

    from motionsim.power import ac_out

    high = replace(unit, output=ac_out.Output(800.0, 50.0), boost=replace(unit.boost, v_bus=1300.0))
    r = steady.run(high, 40e3, USUAL)
    assert r.inverter is not None
    f = r.capacitors["inverter"][1]
    # Twice the peak of 462 V a phase is 1307 V: over four fifths of the 1500 V a can is made for.
    voltage = next(c for c in f.checks if c.topic == "voltage")
    assert voltage.level == guard.Level.fail and "1500 V" in voltage.message
    assert any(x.topic == "voltage" and "filter capacitors" in x.words for x in r.limits)


def test_each_bank_s_checks_name_what_it_stands_on(unit) -> None:
    r = steady.run(unit, 80e3, USUAL)
    said = {w.id: w.checks[0].message for ws in r.capacitors.values() for w in ws}
    # The boost holds the bus: its cans stand it at nine tenths of their rating.
    assert said["bus_capacitor"].startswith("the boost holds the bus at 800 V, against 90 % of the 1 × 900 V")
    assert said["filter_capacitor"].startswith("on this line a film can is taken at 653 V")
    assert said["low_capacitor"].startswith("the 12 V side reaches 14 V")
    assert said["battery_capacitor"].startswith("the pack reaches")


def test_a_charger_s_link_is_electrolytic_where_that_passes_in_less_room(unit) -> None:
    from motionsim.power.system import charging

    c = charging.charge_ac(unit, 25.0, 40.0)
    (bank,) = [w for w in c.capacitors if w.id == "link_capacitor"]
    assert "450 V aluminium electrolytic, snap-in" in bank.said and bank.level == guard.Level.ok
    assert bank.checks[0].message.startswith("the link is held at 390 V, against 90 % of the 1 × 450 V")
    # Each charger's bank takes under half a litre; the film bank it replaces took 5.9 L.
    assert bank.volume < 0.5e-3
