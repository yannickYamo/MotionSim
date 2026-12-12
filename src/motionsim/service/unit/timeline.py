"""The unit's control through time, and that control as C."""

from __future__ import annotations

import numpy as np

from motionsim.control import power_loops as loops
from motionsim.control import shared_bus, unit_bridges
from motionsim.control import three_level_loops as tl
from motionsim.control.codegen import bridge_loops as bridge_cg
from motionsim.control.codegen import three_level_loops as tl_cg
from motionsim.engine.point import ThermalRunaway
from motionsim.errors import Refusal
from motionsim.power import system
from motionsim.service.unit import gridside
from motionsim.service.unit.model import unit_of
from motionsim.service.unit.sun import solar_of
from motionsim.service.unit.together import together
from motionsim.service.workspace import Workspace

# --- Through time, and as C ------------------------------------------------------------------

RECORD = 4000  # the controller's samples kept for each C's replay


def _boost_run(unit: system.Unit, u: dict, record: int = 0):
    """The bus through a step to the full load, nearly empty and cold, then power coming back
    into a full pack: the boost's two hardest moments."""
    assert unit.boost is not None
    full = 1e3 * float(u["load"]["kw"])
    g, stage, battery = shared_bus.boost_stage(unit, float(u.get("cells_cold") or 0))
    time = np.array([0.0, 0.01, 0.06])
    power = np.array([0.0, full, full])
    return g, loops.bus_through(
        g, stage, battery, loops.Draw(time, power), v_clamp=1.1 * unit.boost.v_bus, record=record
    )


def _bridge_run(unit: system.Unit, u: dict, record: int = 0):
    """The bus held by its bridges through a step to the full load, nearly empty and cold."""
    return unit_bridges.bus_run(unit, 1e3 * float(u["load"]["kw"]), float(u.get("cells_cold") or 0), record=record)


def _forming_run(unit: system.Unit, u: dict, record: int = 0):
    """The output through a step of the load, then a motor started across the line: on
    three-level legs, the halves of the bus with it (`_three_run`)."""
    if unit.legs != "two":
        g3, v_bus, ran3 = _three_run(unit, u, record)
        return g3, v_bus, ran3.ac
    v_bus = shared_bus.bus_voltage(unit)
    g = shared_bus.forming_stage(unit)
    load = u["load"]
    loads = (loops.LinearLoad(0.5 * float(load["kw"]), float(load["pf"]), at=0.02),)
    motors = (
        (loops.motor_for(float(load["motor_kw"]), 4, unit.output.v_ll, unit.output.f, at=0.1),)
        if load.get("motor_kw")
        else ()
    )
    return g, v_bus, loops.forming_through(g, v_bus, 1.0, loops.Connected(loads, motors), record=record)


def _three_run(unit: system.Unit, u: dict, record: int = 0):
    """The output on three-level legs through the same run, its neutral point held by the
    controller: the gains, the bus and the run with its halves."""
    v_bus = shared_bus.bus_voltage(unit)
    g, c_half = shared_bus.forming3_stage(unit)
    load = u["load"]
    loads = (loops.LinearLoad(0.5 * float(load["kw"]), float(load["pf"]), at=0.02),)
    motors = (
        (loops.motor_for(float(load["motor_kw"]), 4, unit.output.v_ll, unit.output.f, at=0.1),)
        if load.get("motor_kw")
        else ()
    )
    return (
        g,
        v_bus,
        tl.forming3_through(g, tl.Halves(v_bus, c_half), 1.0, loops.Connected(loads, motors), record=record),
    )


def _thin(t: np.ndarray, *ys: np.ndarray, most: int = 600) -> dict:
    step = max(1, t.size // most)
    return {"t": t[::step].tolist(), "y": [np.asarray(y)[::step].tolist() for y in ys]}


def control(data: dict, ws: Workspace) -> dict:
    """Each stage through its hardest moment, with its figures: every stage at once on the one
    bus (D340), the bus stage, the inverter, the 12 V supply and a charger (`_own_runs`)."""
    unit, u = unit_of(data, ws)
    out: dict = _together(unit, u)
    if unit.boost is not None:
        out["boost"] = bus_part(unit, u)
    out["inverter"] = inverter_part(unit, u)
    return out | _own_runs(unit)


def bus_part(unit: system.Unit, u: dict) -> dict:
    """The bus stage through its run (`_bridge_run` or `_boost_run`): its figures and traces."""
    assert unit.boost is not None
    if unit.boost.bridged:
        _, held = _bridge_run(unit, u)
        return bridge_part(held, held.v_out, held.i_a, ["bus voltage", "pack current"], ["V", "A"])
    _, bus = _boost_run(unit, u)
    return {
        "figures": {
            "v_ref": bus.v_ref, "v_min": bus.v_min, "v_max": bus.v_max, "settle": bus.settle, "i_peak": bus.i_peak,
            "collapsed": bus.collapsed,
        },
        "traces": _thin(bus.t, bus.v_bus, bus.i_pack) | {"names": ["bus voltage", "pack current"], "units": ["V", "A"]},
    }  # fmt: skip


def bridge_part(held, first: np.ndarray, second: np.ndarray, names: list[str], units: list[str]) -> dict:
    """A bridge's run (bus stage, 12 V side or charger): its figures and two traces."""
    return {
        "figures": unit_bridges.figures(held),
        "traces": _thin(held.t, first, second) | {"names": names, "units": units},
    }


def inverter_part(unit: system.Unit, u: dict) -> dict:
    """The inverter through its run, from one run of it (on three-level legs, its neutral too)."""
    if unit.legs != "two":
        _, _, ran3 = _three_run(unit, u)
        ran, n = ran3.ac, ran3.neutral
    else:
        _, _, ran = _forming_run(unit, u)
        n = None
    out = {
        "figures": {
            "dip": ran.dip, "recover": ran.recover, "started": ran.started, "start_time": ran.start_time,
            "i_peak": ran.i_peak, "i_limit": ran.i_limit,
        },
        "traces": _thin(ran.t, ran.v_rms, np.broadcast_to(ran.speed, ran.t.shape))
        | {"names": ["output voltage", "motor speed"], "units": ["V", ""]},
    }  # fmt: skip
    if n is not None:
        out["neutral"] = {
            "swing": n.swing, "peak": n.peak, "most": n.most, "band": n.band, "back": n.back,
            "balanced": n.back is not None,
        }  # fmt: skip
    return out


def _together(unit: system.Unit, u: dict) -> dict:
    """The stages run at once on their bus: the bus and the output's line voltage on one time base."""
    t = together(unit, u)
    return {} if t is None else {"together": together_part(t)}


def together_part(t) -> dict:
    """A run of the stages at once (shared_bus.Together): its figures and traces."""
    v_out = np.interp(t.t, t.output.t, t.output.v_rms)
    return {
        "figures": {"v_ref": t.v_ref, "v_min": t.v_min, "settle": t.settle, "ok": t.ok},
        "traces": _thin(t.t, t.v_bus, v_out) | {"names": ["bus voltage", "output voltage"], "units": ["V", "V"]},
    }


def _own_runs(unit: system.Unit) -> dict:
    """The 12 V supply through a step of its load, and a charger starting into a nearly empty
    pack: each held by its own bridge's loops."""
    out: dict = {}
    for name, run in (("aux", _aux_run), ("charger", _charger_run)):
        try:
            out |= run(unit)
        except (Refusal, ThermalRunaway) as e:  # the other stages' runs stand without it
            out[name] = {"refused": str(e)}
    return out


def _aux_run(unit: system.Unit) -> dict:
    out: dict = {}
    if unit.aux is not None:
        out["aux"] = aux_part(unit)
    return out


def _charger_run(unit: system.Unit) -> dict:
    out: dict = {}
    if unit.chargers is not None:
        out["charger"] = charger_part(unit)
    return out


def aux_part(unit: system.Unit) -> dict:
    """The 12 V supply through a step of its load."""
    _, h = unit_bridges.aux_run(unit)
    return bridge_part(h, h.v_out, h.i_m, ["12 V side", "current"], ["V", "A"])


def charger_part(unit: system.Unit) -> dict:
    """A charger starting into a nearly empty pack."""
    _, h = unit_bridges.charger_run(unit)
    return bridge_part(h, h.i_m, h.v_out, ["charging current", "pack voltage"], ["A", "V"])


def export_c(data: dict, ws: Workspace) -> dict[str, str]:
    """Each stage's controller as C, each with a replay of a run beside it: the boost, the
    inverter, the grid side where there is one, and the chargers' front end."""
    from motionsim.control.codegen import power_loops as cg

    unit, u = unit_of(data, ws)
    lines = [f"unit: {unit.rated_va / 1e3:g} kVA at {unit.output.v_ll:g} V, {unit.pack.series} cells in series"]
    files: dict[str, str] = {}
    if unit.boost is not None and unit.boost.bridged:
        gb, held = _bridge_run(unit, u, record=RECORD)
        files |= bridge_cg.files(f"bus_{unit.boost.kind}", gb, held.recorded, lines)
    elif unit.boost is not None:
        g, bus = _boost_run(unit, u, record=RECORD)
        files |= cg.boost_files(g, bus.recorded, lines)
    if unit.legs != "two":
        g3, _, ran3 = _three_run(unit, u, record=RECORD)
        files |= tl_cg.forming3_files(g3, ran3.ac.recorded, lines)
    else:
        g2, _, ran = _forming_run(unit, u, record=RECORD)
        files |= cg.forming_files(g2, ran.recorded, lines)
    if u.get("grid"):
        files |= gridside.files(unit, solar_of(u, ws, unit), lines)
    return files | _own_files(unit, lines)


def _own_files(unit: system.Unit, lines: list[str]) -> dict[str, str]:
    """The chargers' and the 12 V supply's C. A stage whose run fails gives a note of why in its
    folder, and the others stand."""
    from motionsim.service.unit.charger_c import charger_files

    files: dict[str, str] = {}
    for folder, made in (("charger_pfc", lambda: charger_files(unit, lines)), *_bridge_makers(unit, lines)):
        try:
            files |= made()
        except (Refusal, ThermalRunaway) as e:
            files[f"{folder}/NOT_MADE.txt"] = f"This stage's run does not hold, so its C is not made: {e}\n"
    return files


def _bridge_makers(unit: system.Unit, lines: list[str]) -> list[tuple]:
    out: list[tuple] = []
    if unit.chargers is not None:
        name = f"charger_{unit.chargers.kind}"

        def charger() -> dict[str, str]:
            gc, charged = unit_bridges.charger_run(unit, record=RECORD)
            return bridge_cg.files(name, gc, charged.recorded, lines)

        out.append((name, charger))
    if unit.aux is not None:

        def aux() -> dict[str, str]:
            ga, twelve = unit_bridges.aux_run(unit, record=RECORD)
            return bridge_cg.files("aux_dab", ga, twelve.recorded, lines)

        out.append(("aux_dab", aux))
    return out


def bundle(data: dict, ws: Workspace) -> dict:
    """The C as a zip, with the replay of each controller against its run: the bytes, their
    name, the files' names and what the replay found."""
    import io
    import zipfile

    files = export_c(data, ws)
    replayed = replay(files)
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(f"unit_c/{name}", date_time=(2026, 1, 1, 0, 0, 0))
            z.writestr(info, files[name])
    return {"name": "unit_c.zip", "files": sorted(files), "replay": replayed, "zip": raw.getvalue()}


def replay(files: dict[str, str]) -> dict:
    """Each controller of the unit's C (export_c's files, by their paths) replayed against the
    run recorded beside it: what the bundle says, and what a Design Pack is verified by."""
    from motionsim.control.codegen import grid_loops as grid_cg
    from motionsim.control.codegen import power_loops as cg
    from motionsim.service.unit.charger_c import FOLDER
    from motionsim.service.unit.charger_c import replay as charger_replay

    folders = {name.split("/", 1)[0] for name in files if name.endswith(".c")}
    every = (*cg.CONTROLLERS, *grid_cg.CONTROLLERS, *bridge_cg.CONTROLLERS, *tl_cg.CONTROLLERS)
    replayed = cg.replay(files, tuple(c for c in every if c[0] in folders))
    charger = charger_replay(files)
    if charger is not None and replayed.get("ran") and charger.get("ran"):
        replayed["controllers"][FOLDER] = charger["precisions"]
        replayed["passed"] = bool(replayed["passed"] and charger["passed"])
        replayed["said"] = f"{replayed.get('said', '')} The charger's front end: {charger.get('said', '')}".strip()
    return replayed


def route_export_c(data: dict, ws: Workspace) -> dict:
    """POST /api/unit/export_c: the bundle in base64 beside the replay's result."""
    import base64

    made = bundle(data, ws)
    raw = made.pop("zip")
    return made | {"bundle": {"name": made["name"], "size": len(raw), "base64": base64.b64encode(raw).decode()}}
