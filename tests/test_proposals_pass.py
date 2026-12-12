"""Every application, its every proposal kept, passes block by block: the power budget and the
supply (the path), the power switch and the motor (the part's verdict at the design point), the
controller (its step on the made-up controller proposed, with margin), and each stage of an
energy product. A proposed design with a block in caution fails here, not in front of a user."""

from __future__ import annotations

import pytest
from test_control_bench import started, workspace
from test_path import opened

from motionsim.control import mcu
from motionsim.design import run as design_run
from motionsim.service import routes
from motionsim.service.unit.answer import answer as unit_answer
from motionsim.service.unit.defaults import APPLICATIONS as UNITS
from motionsim.service.workspace import USES

DRIVES = sorted(USES)


@pytest.fixture(scope="module")
def ws():
    return workspace()


def proposed(key: str, ws) -> dict:
    """The design as the page proposes it: the part's starting design, on its application's supply."""
    request = started(key, ws)
    supply = {k: v for k, v in opened(key, ws).items() if k in ("supply", "mains")}
    if supply.get("supply") == "battery":
        request["conditions"].setdefault("pack", opened(key, ws)["conditions"].get("pack"))
    return request | supply


@pytest.mark.parametrize("key", DRIVES)
def test_a_drive_proposed_for_its_application_passes_every_block(ws, key) -> None:
    request = proposed(key, ws)
    path = routes.run("/api/path", request, ws)
    assert path["level"] == "ok", key
    assert all(s.get("level") in (None, "ok") for s in path["stages"]), (key, path["stages"])
    setup = {k: v for k, v in request.items() if k != "device"} | {"devices": [key]}
    (part,) = design_run(setup, ws, steps=("verdict",))["verdict"]["candidates"]
    assert part["level"] == "ok", (key, part["level"])
    step = routes.run("/api/controller", request, ws)["chosen"]["step"]
    # Measured, or estimated with its whole band, within the proposal's margin of the period.
    assert step["stands"] == "fits" and step["high"] <= mcu.PROPOSED_SHARE, (key, step)
    # On the measured class, but for the compressor, whose solver asks the faster one.
    assert step["measured"] == (key != "example-sic"), (key, step)


def test_the_compressor_is_proposed_the_faster_class_and_says_why(ws) -> None:
    answer = routes.run("/api/controller", proposed("example-sic", ws), ws)
    assert answer["chosen"]["id"] == answer["proposed"]["id"] == "made_up_fast"
    assert not answer["chosen"]["step"]["measured"]
    assert answer["proposed"]["why"] == (
        "its current reference is solved every step: a 170 MHz class would need 155 % of the period"
    )


@pytest.mark.parametrize("application", sorted(UNITS))
def test_an_energy_product_proposed_for_its_application_passes_every_stage(ws, application) -> None:
    a = unit_answer({"application": application}, ws)
    assert a["level"] == "ok", application
    assert all(s.get("level") == "ok" for s in a["stages"]), (application, a["stages"])
