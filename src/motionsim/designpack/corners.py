"""The corner runner: the design solved again at the corners that move its answer, and each
figure said as its least, its typical and its most, with the corner that sets each end.

A drive is solved at its design point (the verdict's own step) at seven corners: as given, its
supply 10 % under and over, its heatsink or air 10 K hotter, its winding's resistance 20 %
up (a winding about 50 K hotter), and its magnets' flux 5 % under and over. The junction's
own range across the thermal assumptions (low, typical, high; engine/solver.py) is folded into
each corner's temperature. A unit is run at three: full and mild, the answer's usual case
(half charged, rated air) and its worst (nearly empty, cold cells, hot air).

The spans are common practice, assumed, and said so beside the figures; a corner that cannot
be solved (the motor's reach on a low supply) is said with its reason, never left out.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from functools import partial

from motionsim.service.answers import refusal_of
from motionsim.service.workspace import Workspace

SUPPLY = 0.10  # of the design voltage, either way
HOTTER = 10.0  # K on the heatsink or the air
WINDING = 1.20  # times the winding's resistance
FLUX = 0.05  # of the magnets' flux, either way

# Each motor's figure for its winding's resistance and for its flux (a speed constant is its inverse).
RESISTANCE = ("rs", "r")
FLUX_FIGURES = (("kv", -1), ("kt", 1), ("psi", 1), ("flux", 1))

# The drive's figures at each corner: name, what it is, unit, its key in the verdict's result.
DRIVE_FIGURES = (
    ("loss", "power stage loss", "W"),
    ("conduction", "of it, conduction", "W"),
    ("switching", "of it, switching", "W"),
    ("efficiency", "power stage efficiency", ""),
    ("tj_peak", "hottest junction", "°C"),
)


def _scaled(motor: dict, keys: tuple[str, ...], factor: float) -> dict | None:
    """The motor with the first of these figures it gives scaled, or None where it gives none."""
    for key in keys:
        value = motor.get(key)
        if isinstance(value, (int, float)) and value:
            return {**motor, key: value * factor}
    return None


def _flux(motor: dict, share: float) -> dict | None:
    for key, power in FLUX_FIGURES:
        value = motor.get(key)
        if isinstance(value, (int, float)) and value:
            return {**motor, key: value * (1 + share) ** power}
    return None


def _hotter(base: dict) -> dict:
    c = dict(base["conditions"])
    key = "t_sink" if c.get("cooling", "held") == "held" else "t_ambient"
    given = c.get(key)
    c[key] = (float(given) if given not in (None, "") else (60.0 if key == "t_sink" else 40.0)) + HOTTER
    return {**base, "conditions": c}


def drive_corners(base: dict) -> list[tuple[str, str, dict | None]]:
    """The drive's corners: name, what is changed, and the request, or None where the motor
    has no figure to change."""
    c, motor = base["conditions"], base["motor"]

    def supply(factor: float) -> dict | None:
        v = c.get("v_dc")
        return {**base, "conditions": {**c, "v_dc": float(v) * factor}} if isinstance(v, (int, float)) else None

    def motor_as(m: dict | None) -> dict | None:
        return None if m is None else {**base, "motor": m}

    return [
        ("typical", "the design as given", base),
        ("supply low", f"the supply {SUPPLY:.0%} under its design voltage", supply(1 - SUPPLY)),
        ("supply high", f"the supply {SUPPLY:.0%} over its design voltage", supply(1 + SUPPLY)),
        ("hot", f"the heatsink (or the air) {HOTTER:g} K hotter", _hotter(base)),
        ("winding hot", f"the winding's resistance {WINDING - 1:.0%} up, about 50 K hotter",
         motor_as(_scaled(motor, RESISTANCE, WINDING))),
        ("flux low", f"the magnets' flux {FLUX:.0%} under", motor_as(_flux(motor, -FLUX))),
        ("flux high", f"the magnets' flux {FLUX:.0%} over", motor_as(_flux(motor, FLUX))),
    ]  # fmt: skip


def _drive_row(answer: dict, device: str) -> dict:
    """One corner's figures: the part's level, its result's figures, its junction's range."""
    c = next(x for x in answer["candidates"] if x["id"] == device)
    r = c.get("result") or {}
    row = {"level": c["level"], **{k: r.get(k) for k, _, _ in DRIVE_FIGURES}}
    low_high = r.get("tj_range")
    row["tj_low"], row["tj_high"] = (low_high[0], low_high[1]) if low_high else (r.get("tj_peak"), r.get("tj_peak"))
    return row


def _solved(work: Callable[[], dict]) -> dict:
    try:
        return work()
    except Exception as exc:
        refusal = refusal_of(exc)
        if refusal is None:
            raise
        return {"refused": refusal["refused"], "fix": refusal.get("fix", "")}


def run_drive(setup: dict, device: str, ws: Workspace) -> dict:
    """The drive at each corner, and each figure's least, typical and most."""
    from motionsim.design import _base
    from motionsim.service.verdict import proposal

    base = _base(setup)
    rows = []
    for name, said, asked in drive_corners(base):
        if asked is None:
            rows.append({"corner": name, "said": said, "skipped": "the motor gives no such figure"})
            continue
        found = _solved(partial(proposal, {**asked, "devices": [device]}, ws))
        row = {"refused": found["refused"]} if "refused" in found else _drive_row(found, device)
        rows.append({"corner": name, "said": said, **row})
    return {"corners": rows, "figures": spread(rows, DRIVE_FIGURES, low_key={"tj_peak": "tj_low"},
                                               high_key={"tj_peak": "tj_high"})}  # fmt: skip


def spread(rows: list[dict], figures: tuple, low_key: dict | None = None, high_key: dict | None = None) -> list[dict]:
    """Each figure's least, typical (the first corner's) and most over the corners solved, and
    the corner that sets each end."""
    solved = [r for r in rows if "refused" not in r and "skipped" not in r]
    out = []
    for key, what, unit in figures:
        lows = [(r.get((low_key or {}).get(key, key)), r["corner"]) for r in solved]
        highs = [(r.get((high_key or {}).get(key, key)), r["corner"]) for r in solved]
        lows = [(v, c) for v, c in lows if isinstance(v, (int, float)) and math.isfinite(v)]
        highs = [(v, c) for v, c in highs if isinstance(v, (int, float)) and math.isfinite(v)]
        typ = solved[0].get(key) if solved and solved[0]["corner"] in ("typical", "usual") else None
        least, most = (min(lows) if lows else (None, None)), (max(highs) if highs else (None, None))
        out.append({"figure": key, "what": what, "unit": unit, "min": least[0], "min_at": least[1], "typ": typ,
                    "max": most[0], "max_at": most[1]})  # fmt: skip
    return out


UNIT_FIGURES = (
    ("efficiency", "efficiency, the pack to the outlets", ""),
    ("hours", "hours at the load", "h"),
    ("v_pack", "pack voltage", "V"),
    ("i_pack", "pack current", "A"),
    ("p_pack", "power from the pack", "W"),
)


def _unit_row(name: str, said: str, running, unit) -> dict:
    from motionsim.power import system
    from motionsim.service.unit.answer import _stages

    stages = {s["id"]: {k: s.get(k) for k in ("loss", "efficiency", "tj_peak")} for s in _stages(unit, running, None)}
    return {
        "corner": name, "said": said, "level": "fail" if running.first is not None else "ok",
        "efficiency": running.efficiency, "hours": system.hours(unit, running) if running.first is None else None,
        "v_pack": running.v_pack, "i_pack": running.i_pack, "p_pack": running.p_pack, "stages": stages,
        **({"first": running.first.words} if running.first is not None else {}),
    }  # fmt: skip


def run_unit(inputs: dict, ws: Workspace) -> dict:
    """The unit at its three corners, and each figure's least, typical and most; each stage's
    loss, efficiency and hottest junction at each."""
    from motionsim import pack as packs
    from motionsim.power import system
    from motionsim.service.unit import unit_of, worst_duty

    unit, u = unit_of(inputs, ws)
    kw, pf, rated_air, hot_air, cold = worst_duty(u)
    cases = (
        ("full", f"full, cells at 25 °C, {rated_air:g} °C air", system.Case(pf, 1.0, 25.0, rated_air)),
        ("usual", f"half charged, {rated_air:g} °C air", system.Case(pf, 0.5, 25.0, rated_air)),
        ("worst", f"nearly empty, cells at {cold:g} °C, {hot_air:g} °C air", system.Case(pf, packs.LOW, cold, hot_air)),
    )
    rows = [_unit_row(name, said, system.run(unit, kw, case), unit) for name, said, case in cases]
    rows = [rows[1], rows[0], rows[2]]  # the usual case is the typical one
    stage_figures = []
    for stage in rows[0]["stages"]:
        per = [{"corner": r["corner"], **r["stages"].get(stage, {})} for r in rows]
        stage_figures += [{"stage": stage, **row} for row in spread(per, STAGE_FIGURES)]
    return {"corners": rows, "figures": spread(rows, UNIT_FIGURES), "stages": stage_figures}


STAGE_FIGURES = (("loss", "loss", "W"), ("efficiency", "efficiency", ""), ("tj_peak", "hottest junction", "°C"))
