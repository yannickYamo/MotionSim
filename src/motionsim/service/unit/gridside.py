"""A unit's inverter on the grid: its current's distortion beside the limits, the loss of the
grid with the backup loads behind it, and the controllers of that side as C (the phase-locked
loop, the current control, the link's loop and the array's tracker)."""

from __future__ import annotations

import numpy as np

from motionsim.control import grid_loops as gl
from motionsim.power import system
from motionsim.power.system.solar import Solar
from motionsim.solar import mppt

RECORD = 4000  # samples of a run kept for its replay


def inverter_of(unit: system.Unit) -> gl.Inverter:
    """The unit's inverter as the grid's loops take it: its rating, its bus and its switching,
    behind the filter such an inverter has on a grid."""
    grid = gl.Grid(3, unit.output.v_ll, unit.output.f)
    kva = unit.rated_va / 1e3
    v_bus = unit.boost.v_bus if unit.boost else unit.pack.v_full
    return gl.Inverter(grid, kva, v_bus, unit.inverter.f_sw or 16e3, gl.following_filter(kva, grid))


def _one(iid: str, title: str, level: str, said: str, figure: dict) -> dict:
    return {"id": iid, "title": title, "level": level, "said": said, "figure": figure}


def _current(inv: gl.Inverter) -> dict:
    f = gl.following_figures(inv)
    worst = max(f.rated.total, f.fifth.total)
    within = f.rated.within and f.fifth.within and f.clear
    over = sorted({*f.rated.over, *f.fifth.over})
    said = (
        f"on a grid with a fifth and a seventh harmonic the current's distortion is {100 * f.rated.total:.2g} % of the "
        f"rated current at full power and {100 * f.fifth.total:.2g} % at a fifth of it, against 5 %"
        + ("" if not over else f"; harmonics {', '.join(str(n) for n in over)} are past their limits")
        + f"; {f.said}. Limits as grid codes commonly give them, not a certification"
    )
    figure = {"thd_rated": f.rated.thd, "thd_fifth": f.fifth.thd, "total": worst, "settle": f.settle}
    return _one("grid_current", "The current given to the grid", "ok" if within else "caution", said, figure)


def _switch_over(inv: gl.Inverter, g: dict) -> dict:
    kw = float(g["backup_kw"])
    b = gl.backup_through(inv, inv.kva * 1e3, kw)
    figure = {"switch_over": b.switch_over, "dip": b.dip, "under_shallow": b.under_shallow, "rides": b.rides}
    if not b.detected or b.switch_over is None:
        said = (f"with the inverter's power near the {kw:g} kW of backup loads the loss of the grid does not show in "
                "the voltage or the frequency: it is not found by watching them alone")  # fmt: skip
        return _one("switch_over", "The switch to backup", "caution", said, figure)
    said = (
        f"the grid lost at full power into it: the inverter makes the {kw:g} kW of backup loads' AC "
        f"{1e3 * b.switch_over:.0f} ms later (finding the loss, then the relay); the voltage is under nine tenths "
        f"for {1e3 * b.under_shallow:.0f} ms, and loads that stand that "
        + ("ride through" if b.rides else "do not ride through")
    )
    return _one("switch_over", "The switch to backup", "ok" if b.rides else "caution", said, figure)


def findings(unit: system.Unit, u: dict) -> list[dict]:
    """What the grid side adds to a unit's findings; nothing where the unit has no grid."""
    g = u.get("grid")
    if not g:
        return []
    inv = inverter_of(unit)
    return [_current(inv), *([_switch_over(inv, g)] if g.get("backup_kw") else [])]


def files(unit: system.Unit, solar: Solar | None, lines: list[str]) -> dict[str, str]:
    """The grid side's controllers as C, each with a run of its own beside it to replay."""
    from motionsim.control.codegen import grid_loops as cg

    inv = inverter_of(unit)
    rated = inv.kva * 1e3
    g = gl.pll_tuned(inv.grid, inv.f_sw)
    events = (gl.Event(0.02, jump=0.5), gl.Event(0.05, f_step=1.0), gl.Event(0.08, dip=0.2))
    locked = gl.pll_through(g, inv.grid, events, 0.12, record=RECORD)
    made = cg.pll_files(g, 3, locked.recorded, lines)
    asked = gl.Asked(np.array([0.0, 0.03, 0.06]), np.array([0.2, 1.0, 1.0]) * rated, np.array([0.0, 0.0, 0.3]) * rated)
    followed = gl.following_through(inv, asked, record=RECORD)
    made |= cg.following_files(gl.following_tuned(inv), 3, followed.recorded, lines)
    capacitance = gl.usual_link(inv)
    v = unit.pack.ocv(0.5)
    store = gl.Store(v * unit.pack.i_discharge if unit.pack.i_discharge else rated,
                     v * unit.pack.i_charge if unit.pack.i_charge else rated)  # fmt: skip
    link = gl.link_tuned(inv, capacitance, store)
    site = gl.Site(
        time=np.array([0.0, 0.03, 0.08]), p_pv=np.array([0.8, 0.3, 0.8]) * rated, p_load=np.array([0.1, 0.1, 0.1]) * rated,
        export=np.array([1.0, 1.0, 0.0]) * rated, p_batt=np.zeros(3),
    )  # fmt: skip
    made |= cg.link_files(link, gl.link_through(link, capacitance, site, record=RECORD).recorded, lines)
    if solar is not None:
        tracker = mppt.Tracker(mppt.perturb_observe, 0.004 * solar.array.v_oc())
        light = gl.Light(np.array([0.0, 0.2, 0.5, 0.7, 0.7001, 1.0]), np.array([400.0, 400.0, 1e3, 1e3, 500.0, 500.0]))
        tracked = gl.mppt_through(tracker, solar.array, light, gl.PvStage(100e-6), record=RECORD)
        made |= cg.mppt_files(tracker, tracked.recorded, lines)
    return made
