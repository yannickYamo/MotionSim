"""What a board designer, or a board agent, is handed for a design: the requirements as JSON
with its schema and as markdown, a KiCad sheet with its net classes and rules for each stage
(board/kicad_sheet.py), an atopile module, and a prompt block.

    name, raw, files = bundle(needs)   # needs: the answer of POST /api/board/requirements

Why atopile and not tscircuit: atopile's .ato is a small declarative language whose modules,
signals and asserted figures with their units and tolerances say a requirement as it is said
here (a capacitance at least, a rating at least), and it is one Python package; tscircuit is
React components in TypeScript, a whole JavaScript toolchain away from a Python product. The
module is written to atopile's syntax as of its 0.15 compiler (import, component, module, new,
~, units with +/-, assert); it is not built here, because building picks real parts.
"""

from __future__ import annotations

import io
import json
import re
import zipfile

from motionsim.board import kicad_sheet

ROOT = "board"
STAMP = (1980, 1, 1, 0, 0, 0)  # every file's time in the zip: the same stage, the same bytes

SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://motionsim.local/schemas/board-requirements.json",
    "title": "MotionSim board requirements",
    "type": "object",
    "required": ["of", "stages", "standards"],
    "properties": {
        "of": {"enum": ["drive", "unit"]},
        "standards": {"type": "array", "items": {"type": "string"}},
        "said": {"type": "string"},
        "stages": {"type": "array", "items": {"$ref": "#/$defs/stage"}},
    },
    "$defs": {
        "figure": {
            "type": "object",
            "required": ["value", "unit", "bound", "source"],
            "properties": {
                "value": {"type": ["number", "null"]},
                "unit": {"type": "string"},
                "bound": {"enum": ["at most", "at least", "is"]},
                "source": {"type": "string"},
                "assumed": {"type": "boolean"},
            },
        },
        "figures": {"type": "object", "additionalProperties": {"$ref": "#/$defs/figure"}},
        "stage": {
            "type": "object",
            "required": [
                "id",
                "name",
                "kind",
                "part",
                "at",
                "power_loop",
                "gate_loop",
                "decoupling",
                "copper",
                "thermal",
                "insulation",
                "sensing",
                "pins",
            ],
            "properties": {
                "id": {"type": "string"},
                "name": {"type": "string"},
                "kind": {"type": "string"},
                "part": {"type": "string"},
                "at": {"type": "object"},
                "power_loop": {"$ref": "#/$defs/figures"},
                "gate_loop": {"type": "object"},
                "decoupling": {"$ref": "#/$defs/figures"},
                "copper": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["net", "i_rms", "copper_oz", "width_mm", "busbar"],
                        "properties": {"width_mm": {"$ref": "#/$defs/figure"}},
                    },
                },
                "thermal": {"type": "object"},
                "insulation": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["between", "kind", "v_working", "category", "role", "clearance_mm", "creepage_mm"],
                        "properties": {
                            "kind": {"enum": ["functional", "basic", "reinforced"]},
                            "role": {"enum": ["power", "control", "barrier", "earth"]},
                            "clearance_mm": {"$ref": "#/$defs/figure"},
                            "creepage_mm": {"$ref": "#/$defs/figure"},
                        },
                    },
                },
                "sensing": {"type": ["object", "null"]},
                "pins": {"type": ["object", "null"]},
            },
        },
    },
}


def _shown(fig: dict | None) -> str:
    if not fig or fig.get("value") is None:
        return "not worked out"
    return f"{fig['bound']} {fig['value']:g} {fig['unit']}".replace("  ", " ")


def _rows(stage: dict) -> list[tuple[str, dict]]:
    """The stage's single figures, by what each is."""
    loop, gate, dec = stage["power_loop"], stage["gate_loop"], stage["decoupling"]
    rows = [("Power loop", loop.get("l_loop_nh")), ("Power loop, past it the rating", loop.get("l_loop_fail_nh")),
            ("Board's share of the loop", loop.get("board_nh")), ("di/dt at turn-off", loop.get("di_dt")),
            ("Gate loop", gate.get("l_gate_nh")), ("Shared source path", gate.get("l_cs_nh")),
            ("Gate resistor, on", gate.get("rg_on")), ("Gate resistor, off", gate.get("rg_off")),
            ("Capacitance at the switch", dec.get("c_hf_uf")), ("Its own inductance", dec.get("esl_nh")),
            ("Capacitors' rating", dec.get("v_rating")), ("Bulk capacitance", dec.get("bulk_uf"))]  # fmt: skip
    return [(name, fig) for name, fig in rows if fig]


def _stage_md(stage: dict) -> list[str]:
    at = stage["at"]
    lines = [
        f"## {stage['name']}: {stage['part']}",
        "",
        f"{at['v_bus']:g} V bus, {at['v_top']:g} V at the most, {at['i_off']:g} A turned off at the most"
        + (f", {at['f_sw']:g} Hz" if at.get("f_sw") else "")
        + f"; {at['legs']} leg(s), {at['parallel']} switch(es) in parallel.",
        "",
        "| Requirement | Figure | From |",
        "|---|---|---|",
        *[f"| {name} | {_shown(fig)} | {fig['source']} |" for name, fig in _rows(stage)],
        *[f"| {c['net']} width | {_shown(c['width_mm'])} on {c['copper_oz']} oz | {c['width_mm']['source']} |"
          for c in stage["copper"]],
        *[f"| {i['between']}: {i['kind']} | clearance {_shown(i['clearance_mm'])}, creepage "
          f"{_shown(i['creepage_mm'])} | {i['clearance_mm']['source']}; {i['creepage_mm']['source']} |"
          for i in stage["insulation"]],
        "",
        f"Gate resistors: {stage['gate_loop']['placement']}.",
    ]  # fmt: skip
    lines += _thermal_md(stage["thermal"]) + _sensing_md(stage["sensing"]) + _pins_md(stage["pins"])
    return [*lines, ""]


def _thermal_md(t: dict) -> list[str]:
    said = t.get("said") or (_shown(t["vias"]) + " thermal vias: " + t["vias"]["source"] if "vias" in t else "")
    return [f"Thermal: {said}."] if said else []


def _sensing_md(s: dict | None) -> list[str]:
    if not s:
        return []
    corner = f"{s['corner_low_hz']['value']:g} to {s['corner_high_hz']['value']:g} Hz"
    shunt = f", {_shown(s['shunt_mohm'])}" if "shunt_mohm" in s else ""
    return [f"Sensing: {s['what']}, by {s['kind']}{shunt}, ±{s['span_a']['value']:g} A; {s['kelvin']}; "
            f"the ADC's filter corner {corner}."]  # fmt: skip


def _pins_md(p: dict | None) -> list[str]:
    if not p:
        return []
    return [f"Microcontroller pins, {p['source']}: " + ", ".join(f"{x['pin']} {x['function']} ({x['for']})"
                                                                for x in p["pins"]) + "."]  # fmt: skip


def markdown(needs: dict) -> str:
    """The requirements as a short document."""
    lines = [f"# Board requirements: the {needs['of']}", "", needs.get("said", ""), ""]
    for stage in needs["stages"]:
        lines += _stage_md(stage)
    lines += ["## Read from", "", *[f"- {s}" for s in needs["standards"]], ""]
    return "\n".join(lines)


def prompt(needs: dict) -> str:
    """The requirements in short, as plain text a board agent is given."""
    lines = [
        f"You are laying out the power board of a {needs['of']}. Hold every requirement below; each figure is a bound "
        "('at most', 'at least'). Name the nets as given (DC_P, DC_N, SW, ...). When done, export the board as "
        ".kicad_pcb so it can be checked against these.",
    ]
    for stage in needs["stages"]:
        lines.append(f"\n[{stage['id']}] {stage['name']}: {stage['part']}, {stage['at']['legs']} leg(s)")
        lines += [f"- {name}: {_shown(fig)}" for name, fig in _rows(stage) if fig.get("value") is not None]
        lines += [f"- {c['net']} copper: {_shown(c['width_mm'])} wide on {c['copper_oz']} oz"
                  + (" (a busbar or inlay)" if c["busbar"] else "") for c in stage["copper"]]  # fmt: skip
        lines += [f"- {i['between']}: {i['kind']}, clearance {_shown(i['clearance_mm'])}, creepage "
                  f"{_shown(i['creepage_mm'])}" for i in stage["insulation"]]  # fmt: skip
        lines += _thermal_md(stage["thermal"]) + _sensing_md(stage["sensing"]) + _pins_md(stage["pins"])
    return "\n".join(lines) + "\n"


def _ident(text: str) -> str:
    word = re.sub(r"[^0-9A-Za-z]+", "_", text).strip("_")
    return word if word and not word[0].isdigit() else f"_{word}"


def _ato_figure(fig: dict | None, unit: str) -> str | None:
    if not fig or fig.get("value") is None:
        return None
    return f"{fig['value']:g}{unit}"


def _ato_stage(stage: dict) -> list[str]:
    """One stage's leg as an atopile module: its nets, its parts, its figures asserted."""
    name = _ident(stage["id"]).title().replace("_", "")
    dec, gate = stage["decoupling"], stage["gate_loop"]
    c_hf = _ato_figure(dec.get("c_hf_uf"), "uF")
    v_cap = _ato_figure(dec.get("v_rating"), "V")
    rg = _ato_figure(gate.get("rg_off"), "ohm")
    lines = [f"module {name}Leg:", f'    """{stage["name"]}: one leg of {stage["at"]["legs"]}, {stage["part"]}."""']
    lines += [f"    signal {n.lower()}" for n in ("DC_P", "DC_N", "SW", "G_H", "G_L")]
    lines += ["    q_high = new PowerSwitch", "    q_low = new PowerSwitch", "    q_high.d ~ dc_p",
              "    q_high.g ~ g_h", "    q_high.s ~ sw", "    q_low.d ~ sw", "    q_low.g ~ g_l", "    q_low.s ~ dc_n",
              "    c_hf = new Capacitor", "    c_hf.unnamed[0] ~ dc_p", "    c_hf.unnamed[1] ~ dc_n"]  # fmt: skip
    if c_hf:
        lines += [f"    c_hf.capacitance = {c_hf} +/- 20%", f"    assert c_hf.capacitance >= {c_hf}"]
    if v_cap:
        lines += [f"    c_hf.max_voltage = {v_cap}"]
    for side in ("high", "low"):
        lines += [f"    r_gate_{side} = new Resistor", f"    r_gate_{side}.unnamed[1] ~ g_{side[0]}"]
        if rg:
            lines.append(f"    r_gate_{side}.resistance = {rg} +/- 1%")
    lines.append("    # Layout figures the language does not hold, for the board's own rules (the .kicad_dru):")
    for label, fig in _rows(stage):
        lines.append(f"    # {label}: {_shown(fig)}")
    for c in stage["copper"]:
        lines.append(f"    # {c['net']}: {_shown(c['width_mm'])} on {c['copper_oz']} oz")
    for i in stage["insulation"]:
        lines.append(f"    # {i['between']}: {i['kind']}, clearance {_shown(i['clearance_mm'])}, "
                     f"creepage {_shown(i['creepage_mm'])}")  # fmt: skip
    return lines


def atopile(needs: dict) -> str:
    """The stages' legs as an atopile module file."""
    lines = [
        f"# MotionSim board requirements: the {needs['of']}'s stages, one leg each. Each part is generic:",
        "# choose real ones that meet the asserted figures. Layout figures are comments, held by the KiCad rules.",
        "import Resistor",
        "import Capacitor",
        "",
        "component PowerSwitch:",
        '    """A switch of a leg: drain, gate, source."""',
        "    signal d ~ pin 1",
        "    signal g ~ pin 2",
        "    signal s ~ pin 3",
        '    designator_prefix = "Q"',
    ]
    for stage in needs["stages"]:
        lines += ["", *_ato_stage(stage)]
    return "\n".join(lines) + "\n"


def files(needs: dict) -> dict[str, str]:
    """Every file, by its path in the bundle."""
    out = {
        f"{ROOT}/requirements.json": json.dumps(needs, indent=1, ensure_ascii=False) + "\n",
        f"{ROOT}/requirements.schema.json": json.dumps(SCHEMA, indent=1) + "\n",
        f"{ROOT}/REQUIREMENTS.md": markdown(needs),
        f"{ROOT}/prompt.txt": prompt(needs),
        f"{ROOT}/motionsim_board.ato": atopile(needs),
    }
    for stage in needs["stages"]:
        if stage["kind"] == "front_end":
            continue  # no leg switches at the line's frequency: its rules are the insulation's alone
        project = _ident(stage["id"])
        for name, text in kicad_sheet.project_files(stage, project).items():
            out[f"{ROOT}/kicad/{project}/{name}"] = text
    return out


def bundle(needs: dict) -> tuple[str, bytes, list[str]]:
    """The files zipped, the same bytes for the same requirements: its name, its bytes, its paths."""
    made = files(needs)
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(made):
            info = zipfile.ZipInfo(path, STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, made[path].encode("utf-8"))
    return f"board_{needs['of']}.zip", raw.getvalue(), sorted(made)
