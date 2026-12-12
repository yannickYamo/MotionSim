"""What each application must do, left as it is proposed, changes nothing: for all eleven
applications, the loads, duties, usual motors, starting points and unit files built with no
requirements, and with every requirement given at its proposed value, are today's to the last
digit. A tripwire as test_golden is: a change meant to move one rewrites the file with
`--update-golden` and says why."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from test_golden import differences

from motionsim.service.applications import APPLICATIONS, Point
from motionsim.service.presets import load_presets, suggest
from motionsim.service.requirements import DRIVES, SIZED, needs_of, proposed
from motionsim.service.unit.defaults import APPLICATIONS as UNITS
from motionsim.service.unit.defaults import _merged
from motionsim.service.workspace import USES, Workspace
from motionsim.text import rounded

GOLDEN = Path(__file__).parent / "golden" / "requirements.json"

# Design points the sized loads are built at: a joint's, a washer's, a drone's, a car's and a tool's.
POINTS = ((3000, 4.74), (1400, 2.76), (50000, 0.202), (4500, 156.0), (3000, 2.16))


def at(rpm: float, torque: float) -> Point:
    """The design point as load_presets makes it."""
    w = max(abs(rpm), 1.0) * math.pi / 30
    t = max(abs(torque), 1e-6)
    return Point(rpm=rpm, w=w, t=t, n=max(abs(rpm), 1.0), rotor=rounded(0.05 * t * 0.1 / w))


def recommended(s: dict) -> str:
    return next(k for k, m in s["motors"].items() if m["fit"] == "recommended")


def figures(ws: Workspace, asked=lambda app, point=None, unit=None: None) -> dict:
    """Every figure an application's requirements reach, built with `asked(app)` given."""
    out: dict = {"tiles": {}, "build": {}, "unit": {}}
    for device, use in USES.items():
        first = suggest({"device": device}, ws)
        start = first["motors"][recommended(first)]["start"]
        given = asked(use.application, at(start["rpm"], start["torque"]))
        extra = {} if given is None else {"requirements": given}
        s = suggest({"device": device, **extra}, ws)
        kind = recommended(s)
        start = s["motors"][kind]["start"]
        offered = load_presets(kind, start["rpm"], start["torque"], start["v_dc"], s["motors"][kind]["values"], **extra)
        out["tiles"][device] = {"suggest": s, "loads": offered}
    for key, app in APPLICATIONS.items():
        out["build"][key] = {}
        for rpm, torque in POINTS:
            p = at(rpm, torque)
            given = asked(key, p)
            own = (
                None if given is None else {k.partition(".")[2]: v for k, v in given.items() if k.startswith(f"{key}.")}
            )
            built = app.build(p) if not own else app.build(p, own)
            out["build"][key][f"{rpm}/{torque}"] = built
    for key in UNITS:
        given = asked(key, None, _merged({"application": key}))
        out["unit"][key] = _merged({"application": key, **({} if given is None else {"requirements": given})})
    return json.loads(json.dumps(out, default=float))


@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    return Workspace(tmp_path_factory.mktemp("req"))


def test_no_requirement_given_builds_todays_figures(ws, request) -> None:
    now = figures(ws)
    if request.config.getoption("--update-golden"):
        GOLDEN.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        pytest.skip("golden figures rewritten")
    moved = differences(now, json.loads(GOLDEN.read_text(encoding="utf-8")))
    assert not moved, f"{len(moved)} figures moved, the first of them:\n" + "\n".join(moved[:12])


def as_proposed(app: str, point: Point | None = None, unit: dict | None = None) -> dict | None:
    """Every requirement of an application given, at its proposal."""
    if app in UNITS:
        return {r["key"]: r["value"] for r in needs_of(app, {"unit": unit})} if unit else None
    if app not in DRIVES or (app in SIZED and point is None):
        return None
    return {f"{app}.{k}": v for k, v in proposed(app, point).items()}


def test_every_requirement_given_at_its_proposal_builds_todays_figures(ws) -> None:
    now = figures(ws, as_proposed)
    moved = differences(now, json.loads(GOLDEN.read_text(encoding="utf-8")))
    assert not moved, f"{len(moved)} figures moved, the first of them:\n" + "\n".join(moved[:12])
