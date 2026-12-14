"""A unit with the sun: its array and tracking stage read from the request, and what the answer
says of them: the stage at the day's noon, the strings against the coldest morning and the
hottest day, a day of sun and household load, an evening without the grid, and the battery's
cycles over a year."""

from __future__ import annotations

import numpy as np

from motionsim import guard
from motionsim.errors import Refusal
from motionsim.power import system
from motionsim.power.system import day as days
from motionsim.power.system import solar as pv
from motionsim.service.unit import gridside
from motionsim.service.unit.model import _Duty, _n, _part
from motionsim.service.workspace import Workspace
from motionsim.solar import sky
from motionsim.solar.array import Array
from motionsim.solar.modules import DATASHEETS, example

KWH = 3.6e6  # J
MOST = 96  # points of a day's traces the page is given


def solar_of(u: dict, ws: Workspace, unit: system.Unit) -> pv.Solar | None:
    """The array and its tracking stage as the request gives them; none where it has no sun."""
    s = u.get("solar")
    if not s:
        return None
    if unit.boost is None:
        raise Refusal("the solar stage feeds the bus a boost holds, and this unit has none", field="boost")
    module = s.get("module")
    if module not in DATASHEETS:
        raise Refusal(f"the modules are one of {', '.join(DATASHEETS)}", field="solar.module")
    array = Array(
        example(module),
        int(_n(s, "series", "modules in series", 1, 60, "solar")),
        int(_n(s, "strings", "strings in parallel", 1, 40, "solar")),
    )
    f = _n(s, "f_sw", "solar stage switching", 1e3, 1e6, "solar")
    _, i_mpp, _ = array.mpp()
    part = _part(ws, s, "solar", _Duty(unit.boost.v_bus, f, 1.3 * i_mpp))
    return pv.Solar(array, part, int(s.get("phases") or 1))


def _site_day(s: dict) -> tuple[sky.Site, sky.Day]:
    site = sky.Site(_n(s, "latitude", "latitude", -66, 66, "solar"), _n(s, "tilt", "the modules' tilt", 0, 90, "solar"))
    air = _n(s, "air", "air through the day", -30, 55, "solar")
    return site, sky.clear_day(site, _n(s, "day", "day of the year", 1, 365, "solar"), t_ambient=air, step=300.0)


def _policy(u: dict) -> days.Policy:
    g = u.get("grid")
    air = float(u["air"]["rated"])
    if not g:
        return days.Policy(grid=False, t_air=air)
    export = g.get("export_kw")
    return days.Policy(
        t_air=air,
        reserve=_n(g, "reserve", "the pack's reserve", 0, 90, "grid") / 100.0,
        export_most=np.inf if export in (None, "") else 1e3 * _n(g, "export_kw", "most given to the grid", 0, 1e4, "grid"),
    )  # fmt: skip


def _thin(tr: days.Traces) -> dict:
    """A day's traces for the page: hours, and kW at about a quarter-hour's step."""
    every = max(1, tr.time.size // MOST)
    pick = slice(None, None, every)
    kw = lambda x: [round(float(v) / 1e3, 4) for v in x[pick]]  # noqa: E731
    return {
        "hours": [round(float(t) / sky.HOUR, 3) for t in tr.time[pick]], "pv": kw(tr.pv), "load": kw(tr.load),
        "battery": kw(tr.battery), "grid": kw(tr.grid), "soc": [round(float(v), 4) for v in tr.soc[pick]],
    }  # fmt: skip


def _stage(v_bus: float, solar: pv.Solar, s: dict, day: sky.Day) -> tuple[dict, list[system.Limit]]:
    """The tracking stage at the day's brightest hour in its air, and the strings' checks."""
    noon = int(np.argmax(day.irradiance))
    light = pv.Light(float(day.irradiance[noon]), float(np.max(day.t_ambient)))
    h = pv.harvest(v_bus, solar, light)
    extremes = pv.Extremes(_n(s, "cold", "coldest morning's cells", -50, 25, "solar"),
                           _n(s, "hot", "hottest day's air", 0, 60, "solar"))  # fmt: skip
    limits = [*pv.checks(v_bus, solar, extremes, day), *h.limits]
    hot = max((b.stage.tj_switch_peak for b in h.stage.bridges), default=None) if h.stage else None
    level = max((x.level for x in limits), default=guard.Level.ok)
    a = solar.array
    return {
        "id": "solar", "name": "solar stage", "part": solar.part.device.part_number,
        "loss": h.p_mpp * h.tracking - h.p_bus, "efficiency": h.p_bus / h.p_mpp if h.p_mpp > 0 else None,
        "tj_peak": hot, "tj_max": float(solar.part.device.ratings.tj_max),
        "said": f"{a.series} modules in series, {a.strings} strings: {h.p_mpp / 1e3:.3g} kW at {h.v_mpp:.0f} V "
                f"at the day's brightest, boosted to the bus",
        "checks": [{"level": x.level.name, "topic": x.topic, "message": x.words} for x in limits],
        "level": level.name,
    }, limits  # fmt: skip


def _day(run: days.DayRun) -> dict:
    e = run.energy
    return {
        "sun_kwh": e.sun / KWH, "load_kwh": e.load / KWH, "imported_kwh": e.imported / KWH,
        "exported_kwh": e.exported / KWH, "curtailed_kwh": e.curtailed / KWH, "lost_kwh": e.lost / KWH,
        "self_consumption": e.self_consumption, "self_sufficiency": e.self_sufficiency, "round_trip": e.round_trip,
        "cycles": e.cycles, "traces": _thin(run.traces),
    }  # fmt: skip


def _backup(b: days.Backup, g: dict) -> dict:
    hours = float(g["outage_hours"])
    said = (
        f"the grid gone from {float(g['outage_from']):g} h for {hours:g} h: {float(g['backup_kw']):g} kW of loads are "
        f"carried through, the pack from {100 * b.soc_start:.0f} % to {100 * b.soc_end:.0f} %"
        if b.carried
        else f"the grid gone from {float(g['outage_from']):g} h: the loads stop at {b.stopped_at:.1f} h, {b.stopped_by}"
    )
    return {"id": "backup", "title": "An evening without the grid", "level": "ok" if b.carried else "fail",
            "said": said, "figure": {"carried": b.carried, "soc_start": b.soc_start, "soc_end": b.soc_end,
                                     "stopped_at": b.stopped_at}}  # fmt: skip


def sunlit(unit: system.Unit, u: dict, ws: Workspace) -> dict | None:
    """What the sun adds to a unit's answer; nothing where the unit has no array."""
    solar = solar_of(u, ws, unit)
    if solar is None or unit.boost is None:
        return None
    s, home, g = u["solar"], u.get("home") or {}, u.get("grid") or {}
    site, day = _site_day(s)
    stage, _ = _stage(unit.boost.v_bus, solar, s, day)
    load = days.household(
        str(home.get("shape") or "evening"), _n(home, "kwh", "the home's energy a day", 0.1, 1e4, "home")
    )
    policy = _policy(u)
    run = days.a_day(unit, solar, day, load, policy)
    found = []
    if g.get("backup_kw"):
        kept = days.household("flat", 24.0 * _n(g, "backup_kw", "backup loads", 0.01, 1e4, "grid"))
        outage = days.Outage(_n(g, "outage_from", "outage from", 0, 23, "grid"),
                             _n(g, "outage_hours", "outage's hours", 0.25, 24, "grid"), kept)  # fmt: skip
        found.append(_backup(days.backup(unit, solar, day, load, outage, policy), g))
    life = days.cycles_a_year(unit, solar, days.seasons(site), load, policy,
                              _n(g, "cycle_life", "the cells' cycle life", 100, 1e5, "grid") if g.get("cycle_life")
                              else unit.pack.chemistry.cycles)  # fmt: skip
    found += gridside.findings(unit, u)
    return {
        "stage": stage, "day": _day(run), "findings": found,
        "life": {"cycles": life.cycles, "cycle_life": life.cycle_life, "years": life.years},
        "limits": [{"level": x.level.name, "topic": x.topic, "message": x.words} for x in run.limits],
    }  # fmt: skip
