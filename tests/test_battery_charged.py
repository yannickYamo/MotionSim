"""A battery is held to its voltage at full charge, not the nominal one its losses are worked
at: a lithium-ion cell charges to 4.2 V against the 3.6 V it is named by."""

from __future__ import annotations

import pytest

from motionsim import page
from motionsim.design import starting_setup
from motionsim.errors import Refusal
from motionsim.service.validate import conditions

POINT = {"v_dc": 36.0, "f_sw": 2e4, "t_sink": 60}


def test_a_battery_reaches_its_full_charge_and_a_power_supply_does_not() -> None:
    assert conditions(POINT, supply="battery").v_dc_peak == pytest.approx(42.0)
    assert conditions(POINT, supply="one-way").v_dc_peak is None
    assert conditions(POINT | {"v_charged": 40.8}, supply="battery").v_top == pytest.approx(40.8)
    with pytest.raises(Refusal) as refused:
        conditions(POINT | {"v_charged": 30}, supply="battery")
    assert refused.value.field == "v_charged"


def test_the_voltage_check_is_on_the_battery_charged(tmp_path) -> None:
    """A 36 V pack on a 40 V part: 90 % of its rating nominal is already past the room an
    overshoot needs, and charged to 42 V it is past the rating itself."""
    ws = page.Workspace(tmp_path)
    start = starting_setup("example-mosfet-40v", ws)
    asked = {"devices": ["example-mosfet-40v"], "motor": start["motor"], "supply": "battery"}
    on_36 = page.proposal(asked | {"conditions": start["conditions"] | {"v_dc": 36}}, ws)["candidates"][0]
    voltage = [c for c in on_36["checks"] if c["topic"] == "voltage"]
    assert on_36["level"] == "fail" and "full charge, 42 V" in voltage[0]["message"], voltage
    # Its own 18 V pack charges to 21 V: about half the rating.
    on_18 = page.proposal(asked | {"conditions": start["conditions"]}, ws)["candidates"][0]
    (said,) = [c for c in on_18["checks"] if c["topic"] == "voltage" and "full charge" in c["message"]]
    assert said["level"] == "ok" and "21 V" in said["message"]


def test_the_power_tools_common_practice_names_the_part_for_each_pack() -> None:
    from motionsim.service.practice import PRACTICE

    tool = PRACTICE["example-mosfet-40v"]
    assert "18 V" in tool.supply.what and "60 to 80 V on 36 V" in tool.switch.what


def test_every_motor_with_buried_magnets_has_its_reluctance_torque(tmp_path) -> None:
    """A motor with its magnets buried has a cross axis of more inductance than the magnet's
    own, and the reluctance torque that gives: every one the tool offers carries both axes to
    the design, never one inductance for both."""
    from motionsim.motor_class import APPLICATION_MOTORS, CLASSES

    buried = {k: c for k, c in (CLASSES | APPLICATION_MOTORS).items() if c.figures.get("magnets") == "interior"}
    assert buried
    assert all(c.figures["lq"] >= 1.5 * c.figures["ld"] for c in buried.values()), buried
    for part in ("example-sic", "example-sic-module"):
        motor = starting_setup(part, page.Workspace(tmp_path / part))["motor"]
        assert motor["magnets"] == "interior" and motor["lq"] > motor["ld"], motor
