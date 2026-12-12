"""A supply of the person's own in a control-supply rail's place, and the logic rail's own
voltage: read from what was entered, and judged with the checks the proposed rails already have.

A supply is given by a few of its figures: the voltage it gives, the current it is rated for, its
efficiency (or what it loses), and the input range it takes, with the voltage it starts from
where that is given. Given an input range it is a bought-in supply fed where the rail it replaces
was fed; given none, it is a rail the product already has, fed from outside the drive's supplies.

Nothing here is new physics. It is judged on its load against its rating (past 80 % of it, as the
isolated bias's module is), its input range against where its input goes (the bus at its low
and high ends, or the rail ahead of it), the gate drivers' lockout where it feeds them, and what it
loses at its efficiency, counted in what the supplies draw. Every answer that uses one says these
are the person's figures, judged with our checks.
"""

from __future__ import annotations

import math

from motionsim import guard
from motionsim.errors import Refusal
from motionsim.power.auxrail import DRIVER_UVLO_SHARE, Output, Own, Rail

YOURS = "your figures, judged with our checks"
RATED_SHARE = 0.8  # of its rating, what a supply is loaded to at most for margin
VOLTS_OFF = 0.05  # of the rail's voltage, how far a supply's may lie from it
OWN_KEYS = {"v_out", "amps", "efficiency", "loss", "v_in_min", "v_in_max", "start"}
# The rails a voltage of the person's own is taken for, with the range it may lie in.
VOLTS = {"rail_33": (1.2, 5.0)}
GATE_RAILS = ("gate_rail", "flyback")


def _number(rail: str, key: str, x: object, span: tuple[float, float]) -> float:
    """A figure entered, inside what it can be, or refused in words."""
    lo, hi = span
    if not (isinstance(x, int | float) and not isinstance(x, bool) and math.isfinite(x) and lo <= x <= hi):
        raise Refusal(f"your supply on {rail}: its {key} lies between {lo:g} and {hi:g}, and {x} was given",
                      f"give its {key} from its datasheet", f"supplies.{rail}.own.{key}")  # fmt: skip
    return float(x)


def _input(rail: str, x: dict) -> tuple[float, float] | None:
    """Its input range: both ends or neither (a rail the product already has)."""
    lo, hi = x.get("v_in_min"), x.get("v_in_max")
    if lo is None and hi is None:
        return None
    if lo is None or hi is None:
        raise Refusal(f"your supply on {rail}: its input range takes both ends", "give v_in_min and v_in_max, or "
                      "neither for a rail the product already has", f"supplies.{rail}.own")  # fmt: skip
    found = _number(rail, "v_in_min", lo, (0.0, 1500.0)), _number(rail, "v_in_max", hi, (0.0, 1500.0))
    if found[0] > found[1]:
        raise Refusal(f"your supply on {rail}: its input range starts at {found[0]:g} V, over its end at "
                      f"{found[1]:g} V", "give the least first", f"supplies.{rail}.own")  # fmt: skip
    return found


def own_of(rail: str, x: object) -> Own | None:
    """A supply of the person's own for a rail, read from what was entered, or refused in words."""
    if x is None:
        return None
    if not isinstance(x, dict) or set(x) - OWN_KEYS:
        raise Refusal(f"your supply on {rail} takes its output (v_out), its rating (amps), its efficiency or "
                      "loss, and its input range (v_in_min, v_in_max) with its start where given",
                      field=f"supplies.{rail}.own")  # fmt: skip
    if "v_out" not in x or "amps" not in x:
        raise Refusal(f"your supply on {rail} needs the voltage it gives and the current it is rated for",
                      "give v_out and amps from its datasheet", f"supplies.{rail}.own")  # fmt: skip
    efficiency = loss = None
    if x.get("efficiency") is not None:
        efficiency = _number(rail, "efficiency", x["efficiency"], (0.3, 1.0))
    elif x.get("loss") is not None:
        loss = _number(rail, "loss", x["loss"], (0.0, 100.0))
    else:
        raise Refusal(f"your supply on {rail} needs its efficiency or what it loses, for its heat",
                      "give its efficiency (0.3 to 1) or its loss in W", f"supplies.{rail}.own")  # fmt: skip
    start = None if x.get("start") is None else _number(rail, "start", x["start"], (0.0, 1500.0))
    return Own(_number(rail, "v_out", x["v_out"], (0.5, 100.0)), _number(rail, "amps", x["amps"], (1e-3, 100.0)),
               efficiency, loss, _input(rail, x), start)  # fmt: skip


def volts_of(rail: str, x: object) -> float | None:
    """A rail's own voltage, where the design allows one; refused in words where it does not."""
    if x is None:
        return None
    if rail in GATE_RAILS:
        raise Refusal("the gate-drive rail's voltage is the gate drive voltage", "set it under the design's "
                      "conditions (v_drive): the stage and its supplies are worked out at it", "conditions.v_drive")  # fmt: skip
    if rail not in VOLTS:
        raise Refusal(f"the rail {rail} holds the voltage its loads need; only the logic rail (rail_33) takes "
                      "one of yours", field=f"supplies.{rail}.volts")  # fmt: skip
    return _number(rail, "volts", x, VOLTS[rail])


def _ma(a: float) -> str:
    return f"{1e3 * a:.0f} mA" if a < 1 else f"{a:.3g} A"


def _rated(mine: Own, i: float) -> guard.Check:
    """Its load against its rating: past 80 % of it a caution, past all of it a fail."""
    share = i / mine.amps
    level = guard.Level.ok if share <= RATED_SHARE else guard.Level.caution if share <= 1 else guard.Level.fail
    said = f"its loads draw {_ma(i)}, {100 * share:.0f} % of the {_ma(mine.amps)} it is rated for"
    fix = {guard.Level.ok: "", guard.Level.caution: f"; past {100 * RATED_SHARE:.0f} % it has no margin: one rated "
           f"for {_ma(i / RATED_SHARE)} keeps it", guard.Level.fail: f"; take one rated for {_ma(i / RATED_SHARE)} "
           "or more, or move a load to another rail"}[level]  # fmt: skip
    return guard.Check(level, "rating", said + fix, "aux.own")


def _volts(mine: Own, need: float, gates: float | None) -> guard.Check:
    """The voltage it gives against what its loads need: the gate drivers' lockout and the gate
    drive voltage where it feeds them, the rail's own voltage elsewhere."""
    v = mine.v_out
    if gates is None:
        off = abs(v - need) > VOLTS_OFF * need
        said = f"it gives {v:g} V where its loads need {need:g} V" + (f"; take a {need:g} V supply" if off else "")
        return guard.Check(guard.Level.fail if off else guard.Level.ok, "voltage", said, "aux.own")
    lockout = DRIVER_UVLO_SHARE * gates
    if v <= lockout:
        said = (f"it gives {v:g} V, under the gate drivers' {lockout:.3g} V lockout: they never let the gates go; "
                f"take a {gates:g} V supply")  # fmt: skip
        return guard.Check(guard.Level.fail, "lockout", said, "aux.own")
    if abs(v - gates) > VOLTS_OFF * gates:
        said = (f"it gives {v:g} V where the gates are driven at {gates:g} V: set the gate drive voltage to {v:g} V "
                f"so the stage is worked out at it, or take a {gates:g} V supply")  # fmt: skip
        return guard.Check(guard.Level.caution, "lockout", said, "conditions.v_drive")
    said = f"it gives {v:g} V to gates driven at {gates:g} V, over the drivers' {lockout:.3g} V lockout"
    return guard.Check(guard.Level.ok, "lockout", said, "aux.own")


def _fed(mine: Own, fed: tuple[float, float]) -> list[guard.Check]:
    """Its input range (and its start) against where its input goes."""
    ok, fail = guard.Level.ok, guard.Level.fail
    if mine.v_in is None:
        return [guard.Check(ok, "input", "a rail the product already has: its input is the product's, not judged "
                            "here", "aux.own")]  # fmt: skip
    lo, hi = fed
    least = max(mine.v_in[0], mine.start or 0.0)
    starts = f"the {least:g} V it starts from" if mine.start and mine.start > mine.v_in[0] else f"its {least:g} V least"
    under = f"; take one whose input reaches down to {lo:.3g} V" if lo < least else ""
    over = f"; take one whose input reaches {hi:.3g} V" if hi > mine.v_in[1] else ""
    return [
        guard.Check(fail if under else ok, "input", f"its input falls to {lo:.3g} V, against {starts}{under}",
                    "aux.input"),
        guard.Check(fail if over else ok, "voltage", f"its input reaches {hi:.3g} V, against the {mine.v_in[1]:g} V "
                    f"its range ends at{over}", "aux.input"),
    ]  # fmt: skip


def own_rail(named: tuple[str, str], fed: tuple[float, float], out: Output, mine: Own, gates: float | None) -> Rail:
    """The person's own supply in a rail's place, judged: its rating, its voltage (the gate
    drivers' lockout where it feeds them, `gates` the gate drive voltage), its input range against
    `fed`, and what it loses at its efficiency."""
    rid, was = named
    i = out.i
    p_out = mine.v_out * i
    loss = mine.loss if mine.loss is not None else p_out * (1 / (mine.efficiency or 1.0) - 1)
    share = f"{100 * mine.efficiency:.0f} %" if mine.efficiency is not None else "the loss you gave"
    heat = guard.Check(guard.Level.ok, "loss", f"it loses {loss:.2f} W at {share}, counted in what the supplies draw",
                       "aux.own")  # fmt: skip
    checks = [_rated(mine, i), _volts(mine, out.v, gates), *_fed(mine, fed), heat]
    source = (f"{mine.v_in[0]:g} to {mine.v_in[1]:g} V in" if mine.v_in
              else "a rail the product already has")  # fmt: skip
    said = f"your supply in place of the {was[:1].lower()}{was[1:]}: {mine.v_out:g} V rated {_ma(mine.amps)}, {source}; {YOURS}"
    name = f"Your supply, {mine.v_out:g} V"
    rail = Rail(rid, name, "own", fed, mine.v_out, i, loss, None, said, out.feeds, checks)
    rail.own, rail.why = mine, YOURS
    return rail
