"""A drive judged from its battery: the pack's voltage under the motion's peak nearly empty, the
BMS's limits, braking into it full or freezing, and how long one charge runs the motion."""

from __future__ import annotations

import math
import tempfile
from pathlib import Path

import pytest

from motionsim import pack, page
from motionsim.design import starting_setup
from motionsim.errors import Refusal
from motionsim.guard import Level
from motionsim.service.motion.follow import cycle
from motionsim.service.validate import conditions

LI = pack.CHEMISTRIES["li-ion"]


def _pack(**given) -> pack.Pack:
    return pack.Pack(LI, **({"series": 10, "capacity": 10.0, "resistance": 0.1} | given))


def test_the_terminal_voltage_is_the_root_of_the_power_drawn_through_the_resistance() -> None:
    """Half charged, ten lithium-ion cells stand at 37.2 V open circuit; drawing 100 W through
    0.1 Ω the terminals sit where v·(37.2 − v) = 10."""
    p = _pack()
    v = p.terminal(100.0, 0.5)
    assert v == pytest.approx(36.929, abs=1e-3)
    assert v * (37.2 - v) == pytest.approx(10.0)
    # More than e²/4R cannot be drawn at all.
    assert p.terminal(37.2**2 / 0.4 * 1.01, 0.5) is None
    # Returned power lifts the terminals above the open-circuit voltage.
    assert p.terminal(-100.0, 0.5) > 37.2


def test_cold_cells_are_stiffer_and_freezing_ones_take_no_charge() -> None:
    warm, cold, frozen = _pack(), _pack(temperature=0.0), _pack(temperature=-10.0)
    # About twice the resistance at 0 °C, about three times at -10 °C.
    assert 1.8 < cold.r(0.5) / warm.r(0.5) < 2.5
    assert 2.6 < frozen.r(0.5) / warm.r(0.5) < 3.6
    assert cold.accepts(0.5) == 0.0 and frozen.accepts(0.5) == 0.0
    # A full warm pack takes what keeps a cell under 4.25 V: 10 × 0.05 V over 0.1 Ω.
    assert warm.accepts(1.0) == pytest.approx(5.0)
    assert _pack(i_charge=2.0).accepts(0.5) == pytest.approx(2.0)


def test_one_charge_holds_the_cells_energy_from_full_to_the_last_tenth() -> None:
    p = pack.Pack(LI, series=10, capacity=10.0)
    # Between 36 and 40 V a cell's mean over that range: close to 37 V × 9 Ah.
    assert 37.0 * 9 * 3600 * 0.97 < p.energy < 37.0 * 9 * 3600 * 1.03
    d = pack.drawn(p, [370.0, 370.0], [1.0, 1.0])
    assert d.runs(p) == pytest.approx(p.energy / 740.0 * 2.0)


def test_the_bms_limits_and_braking_are_said_with_what_to_do() -> None:
    p = _pack(i_discharge=5.0, i_charge=10.0)
    heavy = pack.checks(p, pack.drawn(p, [300.0, -50.0], [1.0, 1.0]))
    (peak,) = [c for c in heavy if "peak" in c.message]
    assert peak.level is Level.fail and "cuts the drive off" in peak.message
    # Braking past what a full pack takes: a caution with the resistor's size, unless something takes it.
    strong = pack.drawn(p, [100.0, -1000.0], [1.0, 1.0])
    (brake,) = [c for c in pack.checks(p, strong) if c.message.startswith("braking")]
    assert brake.level is Level.caution and "braking resistor of 1 kW" in brake.message
    for absorber in ("resistor", "brakes"):
        held = _pack(i_charge=10.0, absorber=absorber)
        (said,) = [
            c for c in pack.checks(held, pack.drawn(held, [100.0, -1000.0], [1.0, 1.0])) if "braking" in c.message
        ]
        assert said.level is Level.ok
    # A pack sagged under the cut-off nearly empty is a fail, said with its voltages.
    weak = _pack(resistance=1.0)
    (sag,) = [c for c in pack.checks(weak, pack.drawn(weak, [200.0], [1.0])) if "peak" in c.message]
    assert sag.level is Level.fail and "28 V its BMS cuts off at" in sag.message


def test_a_pack_of_iron_phosphate_cells_is_held_to_their_own_full_charge() -> None:
    point = {"v_dc": 51.2, "f_sw": 2e4, "t_sink": 60}
    assert conditions(point | {"pack": {"chemistry": "lfp"}}, supply="battery").v_dc_peak == pytest.approx(58.4)
    assert conditions(point, supply="battery").v_dc_peak == pytest.approx(59.7)


def _tool(pack_figures: dict | None) -> dict:
    ws = page.Workspace(Path(tempfile.mkdtemp()))
    start = starting_setup("example-mosfet-40v", ws)
    asked = start | {"device": "example-mosfet-40v"}
    if pack_figures is not None:
        asked["conditions"] = start["conditions"] | {"pack": pack_figures}
    return cycle(asked, ws)


def test_a_power_tool_is_judged_from_the_pack_its_application_carries() -> None:
    usual = _tool(None)
    said = [c for c in usual["checks"] if c["topic"] == "battery"]
    assert said and all(c["level"] == "ok" for c in said), said
    assert any("runs the motion for" in c["message"] for c in said)
    # A pack of one small cell a step cannot hold the tool's peak.
    small = _tool({"capacity": 1.0})
    assert any(c["topic"] == "battery" and c["level"] == "fail" for c in small["checks"]), small["checks"]
    # Without a capacity the supply is a voltage alone, as before.
    bare = _tool({"chemistry": "li-ion"})
    assert not any(c["topic"] == "battery" for c in bare["checks"])


def test_a_pack_figure_out_of_reach_is_refused_at_its_box() -> None:
    with pytest.raises(Refusal) as refused:
        _tool({"capacity": -2})
    assert refused.value.field == "pack_capacity"
    with pytest.raises(Refusal) as refused:
        _tool({"capacity": 5, "chemistry": "lead"})
    assert refused.value.field == "pack_chemistry"


def test_every_battery_application_opens_with_its_pack() -> None:
    from motionsim.service.workspace import USES

    on_batteries = {part: use for part, use in USES.items() if use.supply == "battery"}
    assert on_batteries and all(use.pack and use.pack["capacity"] > 0 for use in on_batteries.values())
    ws = page.Workspace(Path(tempfile.mkdtemp()))
    for part, use in on_batteries.items():
        assert starting_setup(part, ws)["conditions"]["pack"] == use.pack
    assert math.isfinite(pack.Pack(LI, 5, 5.0).energy)
