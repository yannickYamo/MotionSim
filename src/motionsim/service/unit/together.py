"""The unit's stages on the one bus they share, run at once (control/shared_bus.py): how they
fight over it, as one finding of the answer. Where one leaves its limits, or the bus is short
of room from swinging (stability.bus_margin), the least larger bank of bus capacitors that
holds it is the fix, asked by the page after the answer (D340, D341)."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from dataclasses import replace

from motionsim import workers
from motionsim.control import shared_bus as sb
from motionsim.errors import Refusal
from motionsim.power import system
from motionsim.power.system import capacitors, stability
from motionsim.service.workspace import Workspace

SECONDS = 0.25  # past the motor's start at 0.1 s by as long again and more
NAMES = {"bus stage": "the bus stage", "inverter": "the inverter", "12 V supply": "the 12 V supply"}


_RUNS: dict[str, sb.Together | None] = {}  # the last runs, by the unit as merged: the answer's, for the fix
_LOCK = threading.Lock()


def _key(unit: system.Unit, u: dict) -> str:
    return json.dumps([u, unit.bank], sort_keys=True, default=str)


def _ran(unit: system.Unit, u: dict) -> sb.Together | None:
    try:
        return sb.run_together(unit, u, SECONDS, sb.events_of(unit, u))
    except Refusal:
        return None


def begun(unit: system.Unit, u: dict) -> Callable[[], sb.Together | None]:
    """The run begun on a worker process while the answer goes on (D344): the callable gives
    it, kept as `together` keeps it."""
    key = _key(unit, u)
    with _LOCK:
        if key in _RUNS:
            t = _RUNS[key]
            return lambda: t
    later = workers.aside(_ran, unit, u)

    def got() -> sb.Together | None:
        return _kept(key, later())

    return got


def together(unit: system.Unit, u: dict) -> sb.Together | None:
    """The run, or None where the unit cannot be run at once (said by the stages' own runs)."""
    key = _key(unit, u)
    with _LOCK:
        if key in _RUNS:
            return _RUNS[key]
    return _kept(key, _ran(unit, u))


def _kept(key: str, t: sb.Together | None) -> sb.Together | None:
    with _LOCK:
        if len(_RUNS) >= 16:
            _RUNS.pop(next(iter(_RUNS)))
        _RUNS[key] = t
    return t


def bank(data: dict, ws: Workspace) -> dict:
    """The route: the fix for the unit asked, {"fix": None} where it needs none or none is found."""
    from motionsim.service.unit.answer import worst_duty
    from motionsim.service.unit.model import unit_of

    unit, u = unit_of(data, ws)
    return {"fix": fix(unit, u, worst_duty(u)[0])}


MORE = (1.5, 2.0, 3.0, 4.0)  # the banks tried, times the one built: the least that holds is the fix


def _holds(unit: system.Unit, u: dict, kw: float) -> bool:
    """Every stage within its limits run at once on the bus (a unit not run at once: by its
    margin alone), and the bus with room from swinging where a boost holds it."""
    t = together(unit, u)
    m = stability.bus_margin(unit, kw)
    return (t is None or t.ok) and (m is None or m.level.name == "ok")


def fix(unit: system.Unit, u: dict, kw: float) -> dict | None:
    """Where the bus does not hold (`_holds`, kw W drawn), the least larger bank of bus
    capacitors with which it does (the unit retuned on it, as taking it does), as a take; None
    where it holds, or no bank up to four times holds it."""
    if _holds(unit, u, kw):
        return None
    built = capacitors.bus_capacitance(unit)
    for k in MORE:
        bank = round(unit.bank * k, 2)
        if bank > 10:
            break
        if _holds(replace(unit, bank=bank), u, kw):
            uf = 1e6 * built * k
            said = f"bus capacitors of {uf:.0f} µF, {k:g} times the {1e6 * built:.0f} µF now"
            return {"take": {"inverter": {"bus_bank": bank}}, "said": said}
    return None


def _time(s: float) -> str:
    return f"{1e3 * s:.1f} ms" if s < 0.01 else f"{1e3 * s:.0f} ms"


def finding(t: sb.Together | None, motor: bool, fixed: dict | None = None) -> dict | None:
    """The stages on one bus, as the answer says a place where they meet."""
    if t is None:
        return None
    when = "with the motor started across the output" if motor else "through a step of the load"
    figure = {"value": t.v_min, "unit": "V"}
    if not t.ok:
        out = [NAMES.get(k, f"the {k}") for k, ok in t.within.items() if not ok]
        lost = "the bus is lost" if t.collapsed else f"the bus falls to {t.v_min:.0f} V"
        names = " and ".join(out) if out else "the bus stage"
        said = f"every stage run at once, {when}: {lost}, and {names} leave{'s' if len(out) == 1 else ''} its limits"
        if len(out) > 1:
            said = said.replace(" its limits", " their limits")
        out_ = {"id": "together", "title": "The stages on one bus", "level": "fail", "said": said, "figure": figure}
        return out_ | ({"fix": fixed} if fixed else {})
    said = f"every stage run at once, {when}: the bus dips to {t.v_min:.0f} V ({100 * t.dip:.0f} %)"
    if t.settle is None:
        said += " and is not back within 1 % in the run; each stage stays within its limits"
        level = "caution"
    else:
        said += f" and is back within 1 % in {_time(t.settle)}; each stage stays within its limits"
        level = "ok"
    return {"id": "together", "title": "The stages on one bus", "level": level, "said": said, "figure": figure}
