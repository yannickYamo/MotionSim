"""The product's datasheet at its duty, per stage and for the system: what it does at its
design point and through its duty, each figure's least, typical and most over the corners
(corners.py) with the corner that sets each end, and what it rests on."""

from __future__ import annotations

from motionsim.designpack.catalogue import label_of
from motionsim.designpack.solve import Solved
from motionsim.designpack.text import checks, n, table

HEAD = ["Figure", "Min", "Typ", "Max", "Unit", "Least at", "Most at"]


def _spread_rows(figures: list[dict]) -> list[list[str]]:
    rows = []
    for f in figures:
        share = f["figure"] == "efficiency"  # said as a percentage
        unit = "%" if share else ""
        rows.append([f["what"], n(f["min"], unit), n(f["typ"], unit), n(f["max"], unit),
                     "" if share else (f["unit"] or "–"), f["min_at"] or "–", f["max_at"] or "–"])  # fmt: skip
    return rows


def _corners_said(corners: list[dict]) -> list[str]:
    out = ["The corners:"]
    for c in corners:
        if "skipped" in c:
            out.append(f"- {c['corner']}: {c['said']}; not run, {c['skipped']}")
        elif "refused" in c:
            out.append(f"- {c['corner']}: {c['said']}; **cannot be solved**: {c['refused']}")
        else:
            out.append(f"- {c['corner']}: {c['said']} ({c['level']})")
    return out


def _khz(f) -> str:
    return n(f / 1e3, "kHz") if isinstance(f, (int, float)) else "–"


# The path's losses by the name they are counted under, where it is not the stage's id.
LOSS_OF = {"aux": "supplies"}


def _drive_head(s: Solved) -> list[str]:
    a = s.answer
    setup, c = a["setup"], a["setup"]["conditions"]
    part = a["devices"][a["followed"]]["name"]
    return [
        f"# Datasheet: {label_of(s.design)} drive, at its duty",
        "",
        f"{part} · {setup['motor']['type']} motor · {setup['supply']} supply at {n(c.get('v_dc'), 'V')} · "
        f"switching at {_khz(c.get('f_sw'))}",
        "",
        f"**{s.headline}**",
        "",
        "## Design point",
        "",
        *table(
            ["Speed", "Torque", "Supply", "Switching", "Cooling"],
            [
                [
                    n(c.get("rpm"), "rpm"),
                    n(c.get("torque"), "N·m"),
                    n(c.get("v_dc"), "V"),
                    _khz(c.get("f_sw")),
                    str(c.get("cooling", "held")),
                ]
            ],
        ),
    ]


def _duty(a: dict) -> list[str]:
    m = a.get("motion") or {}
    s = m.get("summary")
    if not s:
        return ["## Through its duty", "", "The design moves no load: it is judged at its design point."]
    rows = [
        ["hottest junction through the duty", n(s.get("peak"), "°C")],
        ["its top across the thermal assumptions", n(s.get("peak_top"), "°C")],
        ["the junction's limit", n(s.get("tj_max"), "°C")],
        ["mean power stage loss", n(s.get("mean_loss"), "W")],
        ["energy to the shaft / lost, a duty", f"{n(s.get('shaft_energy'), 'J')} / {n(s.get('loss_energy'), 'J')}"],
        ["the duty's length", n(s.get("duration"), "s")],
        ["link capacitor current, worst", n(s.get("capacitor_rms_worst"), "A")],
    ]
    life = m.get("life") or {}
    if life.get("hours") is not None:
        rows.append(["the junction's life by its swings", n(life.get("hours"), "h")])
    return ["## Through its duty", "", *table(["Figure", "Value"], rows), "", *checks(m.get("checks"))]


def _path(a: dict) -> list[str]:
    p = a.get("path") or {}
    if "stages" not in p:
        return []
    losses = p.get("losses") or {}
    rows = [[st["name"], st.get("level", "–"), n(losses.get(LOSS_OF.get(st["id"], st["id"])), "W"), st.get("said", "")]
            for st in p["stages"]]  # fmt: skip
    return ["## Per stage", "", *table(["Stage", "Level", "Loss", "Said"], rows), "",
            f"The path from the source to the shaft: {n(p.get('efficiency'), '%')} efficient."]  # fmt: skip


def drive_sheet(s: Solved) -> str:
    a = s.answer
    chosen = next(x for x in a["verdict"]["candidates"] if x["id"] == a["followed"])
    lines = [
        *_drive_head(s),
        "",
        "## The power stage at its design point, over its corners",
        "",
        *table(HEAD, _spread_rows(s.corners["figures"])),
        "",
        "The hottest junction's least and most fold in its range across the thermal assumptions.",
        "",
        *_corners_said(s.corners["corners"]),
        "",
        *checks(chosen.get("checks")),
        "",
        *_duty(a),
        "",
        *_path(a),
        "",
        "Every corner's span is common practice, assumed: see provenance.json.",
    ]
    return "\n".join(lines) + "\n"


def _unit_head(s: Solved) -> list[str]:
    a, f = s.answer, s.answer["figures"]
    label = label_of(s.design).capitalize()
    rows = [
        ["load", n(f.get("kw"), "kW")], ["output", n(f.get("v_ll"), "V")],
        ["rated", n(f.get("rated_kw"), "kW")], ["held in hot air", n(f.get("held_kw"), "kW")],
        ["energy", n(f.get("energy_kwh"), "kWh")], ["hours at the load", n(f.get("hours"), "h")],
        ["charged from the mains in", n(f.get("charge_hours"), "h")], ["fast charged in", n(f.get("fast_hours"), "h")],
    ]  # fmt: skip
    return [
        f"# Datasheet: {label}, at its duty",
        "",
        a["said"],
        "",
        f"**{s.headline}**",
        "",
        "## The system",
        "",
        *table(["Figure", "Value"], rows),
    ]


def _unit_stages(s: Solved) -> list[str]:
    out = ["## Per stage, over its corners", ""]
    for st in s.answer["stages"]:
        out += [f"### {st['name']}", "", f"{st['part']}: {st['said']} (**{st['level']}**)", ""]
        mine = [r for r in s.corners.get("stages", []) if r["stage"] == st["id"] and r["typ"] is not None]
        if mine:
            out += [*table(HEAD, _spread_rows(mine)), ""]
        out += [*checks(st.get("checks")), ""]
    return out


def unit_sheet(s: Solved) -> str:
    a = s.answer
    meets = [f"- **{x['level']}** {x['title']}: {x['said']}" for x in a["interactions"]]
    lines = [
        *_unit_head(s),
        "",
        "## The system over its corners",
        "",
        *table(HEAD, _spread_rows(s.corners["figures"])),
        "",
        *_corners_said(s.corners["corners"]),
        "",
        "## Where the stages meet",
        "",
        *meets,
        "",
        *_unit_stages(s),
        "Assumed: " + "; ".join(a.get("assumed") or ["nothing past the usual unit's figures"]) + ".",
    ]
    return "\n".join(lines) + "\n"


def datasheet(s: Solved) -> dict[str, str]:
    """The datasheet's files: DATASHEET.md, and its figures over the corners as JSON."""
    from motionsim.designpack.text import as_json

    sheet = unit_sheet(s) if s.design.of == "unit" else drive_sheet(s)
    return {"DATASHEET.md": sheet, "datasheet/corners.json": as_json(s.corners)}
