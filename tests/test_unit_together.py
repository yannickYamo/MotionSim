"""The unit's stages on their one bus as a finding of the answer, and the bank that fixes them
where a stage leaves its limits there (D340)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from motionsim.power.system import capacitors
from motionsim.service.unit.model import unit_of
from motionsim.service.unit.together import bank, finding, together

DAB = {"boost": {"kind": "dab", "bridges": 2}}


@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    from motionsim import page

    return page.Workspace(tmp_path_factory.mktemp("ws"))


def test_the_usual_unit_holds_on_one_bus_and_says_how_far_it_dips(ws) -> None:
    unit, u = unit_of({}, ws)
    t = together(unit, u)
    f = finding(t, motor=True)
    assert t is not None and f is not None
    assert f["level"] == "ok" and f["figure"]["value"] == pytest.approx(t.v_min)
    assert f"{t.v_min:.0f} V" in f["said"] and "motor" in f["said"]
    assert bank({}, ws) == {"fix": None}


def test_bridges_that_let_the_bus_fall_at_a_motor_start_fail_and_a_larger_bank_fixes_them(ws) -> None:
    unit, u = unit_of(DAB, ws)
    f = finding(together(unit, u), motor=True)
    assert f is not None and f["level"] == "fail" and "the inverter leaves its limits" in f["said"]
    fix = bank(DAB, ws)["fix"]
    assert fix is not None
    k = fix["take"]["inverter"]["bus_bank"]
    assert k > 1
    # Taken, the unit holds on its bus, and the bank is what the fix said.
    taken = DAB | fix["take"]
    unit2, u2 = unit_of(taken, ws)
    assert finding(together(unit2, u2), motor=True)["level"] == "ok"  # type: ignore[index]
    assert f"{1e6 * capacitors.bus_capacitance(unit2):.0f} µF" in fix["said"]
    # The least that holds: the step below it does not.
    if k > 1.5:
        assert not together(replace(unit, bank=1.5), u).ok  # type: ignore[union-attr]


def test_the_bank_asked_scales_the_bus_capacitors_everywhere(ws) -> None:
    unit, _ = unit_of({}, ws)
    more, _ = unit_of({"inverter": {"bus_bank": 2}}, ws)
    assert capacitors.bus_capacitance(more) == pytest.approx(2 * capacitors.bus_capacitance(unit))


def test_the_time_view_draws_the_stages_at_once_first_as_the_answer_found_them(ws) -> None:
    from motionsim.service.unit import control

    unit, u = unit_of({}, ws)
    ran = control({}, ws)
    assert next(iter(ran)) == "together"
    assert ran["together"]["figures"]["v_min"] == pytest.approx(together(unit, u).v_min)  # type: ignore[union-attr]
    assert ran["together"]["traces"]["names"] == ["bus voltage", "output voltage"]


def test_a_bus_short_of_room_from_swinging_is_given_the_least_bank_that_gives_it_room(ws, monkeypatch) -> None:
    """The usual unit's bus is 0.88 from swinging; held to 0.9, the least bank that reaches it
    is offered (the loops retuned on it, D341)."""
    from motionsim.power.system import stability

    monkeypatch.setattr(stability, "ENOUGH", 0.9)
    fix = bank({}, ws)["fix"]
    assert fix is not None
    k = fix["take"]["inverter"]["bus_bank"]
    unit, _ = unit_of(fix["take"], ws)
    assert stability.bus_margin(unit, 80e3).vector >= 0.9  # type: ignore[union-attr]
    smaller, _ = unit_of({"inverter": {"bus_bank": 1.5}}, ws)
    assert k == 1.5 or stability.bus_margin(smaller, 80e3).vector < 0.9  # type: ignore[union-attr]
