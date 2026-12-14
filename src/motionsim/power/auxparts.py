"""A switching rail's power stage as it is entered and said: the build chosen and its parts read
from what was given (a MOSFET as the main switch is brought, a diode by a few figures), each
part's line among what the rail is built with, and the builds a rail could have beside the one
taken, each worked out with the parts proposed. What the parts lose is auxstage's."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from pydantic import ValidationError

from motionsim import guard
from motionsim.device.schema import Device
from motionsim.errors import Refusal
from motionsim.fit.typed import Mistyped, from_figures
from motionsim.power.auxrail import How, Rail, Tree
from motionsim.power.auxstage import BUILDS, Diode, Made, Stage


def parts_said(made: Made) -> list[tuple[str, str, str, float]]:
    """Each part of the stage as a rail lists what it is built with: its id, what it is, its
    name with what it loses and how hot it settles, and its loss."""
    found = []
    for p in made.parts:
        what = "Switch" if p["role"] == "switch" else "Diode" if p["diode"] else "Synchronous MOSFET"
        what += ", one on each output" if p.get("each", 1) > 1 else ""
        whose = ", proposed and not a real part" if p["proposed"] else ""
        lost = f"{1e3 * p['conduction']:.0f} mW conducting" + (
            f", {1e3 * p['switching']:.0f} mW switching" if p["switching"] else ""
        )
        found.append(
            (p["role"], what, f"{p['name']}{whose}: {lost}, {p['tj']:.0f} °C", p["conduction"] + p["switching"])
        )
    return found


# A diode's figures as they are entered, in the units a datasheet prints, each with what it can be.
DIODE_FIGURES = {"v_rated": (5.0, 20000.0), "i_rated": (0.05, 1000.0), "v_f": (0.1, 5.0), "rth_jc": (0.05, 200.0),
                 "q_rr": (0.0, 1e5), "tj_max": (100.0, 300.0)}  # fmt: skip
DIODE_NEEDS = ("v_rated", "i_rated", "v_f", "rth_jc")


def _diode(rail: str, x: object) -> Diode:
    """A diode read from its figures (V, A, V, K/W, with its recovery charge in nC and its
    highest junction temperature where given), or refused in words."""
    at = f"supplies.{rail}.rectifier"
    if not isinstance(x, dict) or set(x) - {"name", *DIODE_FIGURES} or any(k not in x for k in DIODE_NEEDS):
        raise Refusal(f"the rail {rail}'s diode takes its voltage rating (v_rated), its current rating (i_rated), its "
                      "forward voltage (v_f) and its junction-to-case resistance (rth_jc), with its recovery charge "
                      "(q_rr, nC) and its highest junction temperature (tj_max) where given", field=at)  # fmt: skip
    v = {}
    for key, (lo, hi) in DIODE_FIGURES.items():
        raw = x.get(key)
        if raw in (None, ""):
            continue
        if isinstance(raw, bool) or not isinstance(raw, int | float) or not lo <= raw <= hi:
            raise Refusal(f"the rail {rail}'s diode: its {key} lies between {lo:g} and {hi:g}, and {raw} was given",
                          f"give its {key} from its datasheet", f"{at}.{key}")  # fmt: skip
        v[key] = float(raw)
    name = str(x.get("name") or f"{v['v_rated']:g} V {v['i_rated']:g} A diode")
    return Diode(name, v["v_rated"], v["i_rated"], v["v_f"], v["rth_jc"], 1e-9 * v.get("q_rr", 0.0),
                 v.get("tj_max", 150.0))  # fmt: skip


def _mosfet(rail: str, role: str, x: object, part: Callable[[str], Device] | None) -> Device:
    """A MOSFET as the main switch is brought: a part held by its name, a device as a file holds
    it, or the figures typed from its datasheet."""

    from motionsim.errors import Refusal

    at = f"supplies.{rail}.{role}"
    if isinstance(x, str):
        if part is None:
            raise Refusal(f"the rail {rail}'s {role} is named {x}, and no part is held here by a name",
                          "give its figures as a typed part's, or its device file's content", at)  # fmt: skip
        return part(x)
    try:
        return Device.model_validate(x) if isinstance(x, dict) and "ratings" in x else from_figures(x)  # type: ignore[arg-type]
    except (Mistyped, ValidationError) as e:
        said = str(e) if isinstance(e, Mistyped) else "its device file is not one"
        raise Refusal(f"the rail {rail}'s {role}: {said}", "give its figures from its datasheet", at) from None


def stage_of(rail: str, x: dict, part: Callable[[str], Device] | None = None) -> Stage | None:
    """How a rail's power stage is built, read from what was entered: its build, and its switch
    and its rectifier where they are not the proposed ones. None for the integrated converter."""
    build, switch, rectifier = x.get("build") or "integrated", x.get("switch"), x.get("rectifier")
    if build not in BUILDS:
        raise Refusal(f"the rail {rail}'s power stage is built as one of {', '.join(BUILDS)}, and {build} was given",
                      field=f"supplies.{rail}.build")  # fmt: skip
    if build == "integrated":
        if switch is not None or rectifier is not None:
            raise Refusal(f"the rail {rail} is an integrated converter, whose switches are inside it",
                          "build it with a diode (build: diode) or a second MOSFET (build: sync) to choose its parts",
                          f"supplies.{rail}.build")  # fmt: skip
        return None
    if rectifier is not None:
        rectifier = _diode(rail, rectifier) if build == "diode" else _mosfet(rail, "rectifier", rectifier, part)
    return Stage(build, None if switch is None else _mosfet(rail, "switch", switch, part), rectifier)


def _build_said(build: str, rail: Rail, base: float) -> str:
    """What a build is good and bad at on this rail, in a line with its figures."""
    loss, checks, stage = rail.loss, rail.checks, rail.stage or {}
    failed = next((c.message for c in checks if c.level == guard.Level.fail), None)
    if failed:
        return f"does not pass here: {failed}"
    if build == "integrated":
        return f"{loss:.2f} W lost with the fewest parts; its switches are the class's, not yours to choose"
    more = loss - base
    beside = (f"{more:.2f} W more than" if more >= 0 else f"{-more:.2f} W less than") + " the integrated converter"
    if build == "diode":
        drop = next(p["conduction"] for p in stage["parts"] if p["role"] == "rectifier")
        return f"{loss:.2f} W lost, {beside}; the simplest to drive, and a diode's drop is {drop:.2f} W of that"
    return f"{loss:.2f} W lost, {beside}; no diode's drop, for a second gate to drive and a dead time to keep"


def builds(remake: Callable[[dict[str, How]], Tree], how: dict[str, How], t: Tree) -> dict[str, list[dict]]:
    """Each switching rail's builds beside the one taken, worked out on the whole tree with the
    parts proposed: what each loses and what the supplies then draw, with a line on what it is
    good and bad at here. The integrated converter is the one proposed."""
    found = {}
    for r in t.rails:
        if r.kind not in ("buck", "flyback") or r.own is not None:
            continue
        mine = how.get(r.id) or How()
        taken = mine.stage.build if mine.stage else "integrated"
        made = {}
        for b in BUILDS:
            if b == taken:
                made[b] = (t, r)
                continue
            stage = None if b == "integrated" else Stage(b)
            other = remake({**how, r.id: replace(mine, way="" if stage else mine.way, stage=stage)})
            made[b] = (other, next(x for x in other.rails if x.id == r.id))
        base = made["integrated"][1].loss
        found[r.id] = [
            {"id": b, "name": BUILDS[b], "taken": b == taken, "proposed": b == "integrated", "loss": rail.loss,
             "drawn": tree.drawn, "level": rail.level, "said": _build_said(b, rail, base)}
            for b, (tree, rail) in made.items()
        ]  # fmt: skip
    return found
