"""Parts for each stage: ranked on the stage's own duty, the stage's class first."""

from __future__ import annotations

import math

from motionsim import front_end as fe
from motionsim import pack as packs
from motionsim.engine.point import ThermalRunaway
from motionsim.errors import Refusal
from motionsim.power import system
from motionsim.service import stageclass
from motionsim.service.unit.answer import _stages, worst_duty
from motionsim.service.unit.defaults import USUAL, _merged
from motionsim.service.unit.levels import _rank
from motionsim.service.unit.model import unit_of
from motionsim.service.workspace import Workspace

# --- Parts for each stage ----------------------------------------------------------------------

# Each stage's part, where it sits in the unit's file, and the stage row that judges it.
STAGE_PARTS: dict[str, tuple[str, str, str]] = {
    "inverter": ("inverter", "device", "inverter"),
    "boost": ("boost", "device", "boost"),
    "aux": ("aux", "device", "aux"),
    "aux_low": ("aux", "device_low", "aux"),
    "charger": ("chargers", "device", "charger"),
}
MOST_PARTS = 5
_ORDER = {"ok": 0, "caution": 1, "undecided": 2, "fail": 3}


def _on_duty(data: dict, ws: Workspace, stage: str) -> dict:
    """One stage with the part the request gives it, on the duty that sizes it: the worst case
    (nearly empty, cold cells, hot air, the full load) for the stages the load runs through, and
    charging from the AC point for the chargers. Its row as the answer gives it, or what stopped
    the stage."""
    unit, u = unit_of(data, ws)
    kw, pf, rated_air, hot_air, cold = worst_duty(u)
    row_id = STAGE_PARTS[stage][2]
    if stage == "charger":
        charging = system.charge_ac(unit, 25.0, rated_air)
        r = system.Running(0.0, 1.0, 0.5, 25.0, rated_air)
        duty = f"charging from the AC point in {rated_air:g} °C air"
    else:
        charging = None
        r = system.run(unit, kw, system.Case(pf, packs.LOW, cold, hot_air))
        duty = f"{kw / 1e3:g} kW nearly empty, cells at {cold:g} °C, {hot_air:g} °C air"
    rows = [x for x in _stages(unit, r, charging) if x["id"] == row_id]
    if not rows:
        stopped = r.first or next(iter(r.limits), None)
        words = stopped.words if stopped else "the stage was not worked out"
        return {"level": "fail", "refused": sentence_of(words), "duty": duty}
    row = rows[0]
    keep = ("loss", "efficiency", "tj_peak", "tj_max", "checks", "level")
    found = {k: row[k] for k in keep} | {"duty": duty}
    if stage in ("aux", "aux_low") and r.aux is not None and unit.aux is not None:
        # Each side of the 12 V supply on its own bridge: its loss, its junction, its checks.
        # The supply's efficiency is the whole supply's.
        side = 0 if stage == "aux" else 1
        bridge, part = r.aux.bridges[side], (unit.aux.part, unit.aux.part_low)[side]
        limits: list[system.Limit] = []
        system.stage_checks(system.AUX, part.device, bridge.op, bridge.stage, limits)
        checks = [{"level": x.level.name, "topic": x.topic, "message": x.words} for x in limits]
        found |= {
            "loss": float(bridge.stage.p_inverter), "tj_peak": float(bridge.stage.tj_switch_peak),
            "tj_max": float(part.device.ratings.tj_max), "checks": checks,
            "level": max((x["level"] for x in checks), key=_rank, default="ok"),
        }  # fmt: skip
    return found


def _stage_class(stage: str, unit: system.Unit) -> stageclass.StageClass:
    """The class of part a stage of this unit is built with: its bus and its position's peak
    current, the figures `unit_of` sizes the stage's part on."""
    v_bus = unit.boost.v_bus if unit.boost else unit.pack.v_full
    if stage == "inverter":
        return stageclass.of(v_bus, math.sqrt(2) * unit.rated_va / (math.sqrt(3) * unit.output.v_ll))
    if stage == "boost" and unit.boost is not None:
        return stageclass.of(v_bus, 1.2 * unit.rated_va / unit.pack.ocv(packs.LOW) / unit.boost.phases)
    if stage == "aux" and unit.aux is not None:
        return stageclass.of(v_bus, 3 * unit.aux.watts / v_bus)
    if stage == "aux_low" and unit.aux is not None:
        return stageclass.of(system.TWELVE, unit.aux.watts / 10)
    assert stage == "charger" and unit.chargers is not None
    c = unit.chargers
    return stageclass.of(max(fe.link_voltage(c.mains, "totem_pole"), unit.pack.v_full), 2 * c.each / c.mains.v_rms)


def sentence_of(words: str) -> str:
    return words[:1].upper() + words[1:] if words else words


def parts(data: dict, ws: Workspace) -> dict:
    """POST /api/unit/parts: a stage's part, chosen as the drive's is. The parts given
    (`devices`, at most five) or every made-up part the workspace holds, each put in the stage
    and judged on the stage's own duty, ranked by level and then by what they lose. The one
    proposed is the first that passes with nothing to put right."""
    from motionsim.service.workspace import MADE_UP

    stage = data.get("stage")
    if stage not in STAGE_PARTS:
        raise Refusal(f"a stage is one of {', '.join(STAGE_PARTS)}", "choose the stage", field="stage")
    section, key, _ = STAGE_PARTS[stage]
    merged = _merged(data)
    if merged.get(section) is None:
        raise Refusal(f"this unit has no {section}", "put the stage back first", field=section)
    given = data.get("devices") or []
    keys = list(dict.fromkeys(given))[:MOST_PARTS] if given else [k for k in MADE_UP if k in ws.paths()]
    current = merged[section][key]
    # A part this workspace does not hold, on any stage, is ranked around: the usual unit's part
    # stands in for it, so the stage that needs a new part can still be given one.
    held = set(ws.paths())
    data = dict(data)
    for sec, slot, _ in STAGE_PARTS.values():
        part = (merged.get(sec) or {}).get(slot)
        if part is not None and part not in held and USUAL.get(sec):
            data[sec] = {**merged[sec], **(data.get(sec) or {}), slot: USUAL[sec][slot]}
            merged = _merged(data)
    kind = _stage_class(stage, unit_of(data, ws)[0])
    rows: list[dict] = []
    duty = ""
    for k in keys:
        if k not in held:
            rows.append({"id": k, "name": k, "current": k == current, "note": None, "level": "fail",
                         "refused": f"No part called {k} is here"})  # fmt: skip
            continue
        device = ws.device(k)
        row = {
            "id": k, "name": f"{device.vendor} {device.part_number}", "technology": device.technology,
            "v_max": float(device.ratings.v_max), "current": k == current, "note": kind.note(device),
        }  # fmt: skip
        if float(device.ratings.v_max) < kind.v_bus:
            # A part rated under the stage's bus cannot be put there: said, not worked out.
            said = f"Rated {float(device.ratings.v_max):g} V, under the {kind.v_bus:.0f} V this stage switches"
            rows.append(row | {"level": "fail", "refused": said})
            continue
        trial = {**data, section: {**merged[section], key: k}}
        try:
            found = _on_duty(trial, ws, stage)
        except (Refusal, ThermalRunaway) as exc:
            rows.append(row | {"level": "fail", "refused": sentence_of(str(exc))})
            continue
        duty = duty or found.pop("duty")
        found.pop("duty", None)
        rows.append(row | found)
    # Ranked by level, then the stage's own class first, then by what they lose. The one proposed
    # is the first that passes, which the order puts in the class; another class only where none passes.
    rows.sort(key=lambda x: (_ORDER.get(x["level"], 3), "refused" in x, x["note"] is not None, x.get("loss") or 0.0))
    passing = [x for x in rows if x["level"] == "ok" and "refused" not in x]
    proposed = passing[0]["id"] if passing else None
    return {"stage": stage, "class": kind.said(), "duty": duty, "parts": rows, "proposed": proposed}
