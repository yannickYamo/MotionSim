"""A stage's commutation cell as a KiCad 9 schematic sheet, with its requirements as net classes
(the project file) and as custom design rules (the .kicad_dru beside it).

The sheet holds one leg: the two switches, their gate resistors, a gate driver with both
channels, the capacitors across the leg, a four-terminal shunt where the stage reads its current
by one, and three headers (control, bias, power). Its symbols are generic and embedded in the
sheet's own lib_symbols, every pin passive, and in a library file beside it (MotionSim.kicad_sym,
named by the project's own sym-lib-table) so that KiCad finds the library the sheet names. Every pin ends a short wire with a net label at its
other end, and every label is used at least twice, so that ERC finds nothing to say. A stage with
more legs repeats it: the sheet says how many.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass

LIB = "MotionSim"
VERSION = "20250114"  # KiCad 9's schematic format
LIB_VERSION = "20241209"  # and its symbol library's
GRID = 2.54
FONT = "(effects (font (size 1.27 1.27)))"
_SPACE = uuid.UUID("6f1e2b9c-3d4a-4e5f-8a7b-9c0d1e2f3a4b")

# Where each net's class comes from: the stage's power nets, the gate nets (at the power
# stage's potential), the shunt's sense lines (at it too), the control side, and the other side
# of a transformer's barrier (named SEC_* by the designer; not drawn on this sheet).
GATE_NETS = ("G_H", "G_L", "GH_DRV", "GL_DRV", "VDD_H", "VDD_L")
SENSE_NETS = ("ISNS_P", "ISNS_N")
CONTROL_NETS = ("PWM_H", "PWM_L", "VCC_CTRL", "GND_CTRL")
LEG_NETS = ("DC_P", "DC_N", "SW", "SH")


@dataclass(frozen=True)
class Pin:
    number: str
    name: str
    x: float
    y: float
    angle: int  # the way from its free end into the body: 0 right, 90 up, 180 left, 270 down


@dataclass(frozen=True)
class Kind:
    """A generic symbol: its name, its reference's letter, its body's half width and half height."""

    name: str
    prefix: str
    half: tuple[float, float]
    pins: tuple[Pin, ...]


def _two(name: str, prefix: str) -> Kind:
    return Kind(name, prefix, (1.016, 2.54), (Pin("1", "1", 0, 3.81, 270), Pin("2", "2", 0, -3.81, 90)))


SWITCH = Kind("Q_NMOS", "Q", (2.54, 2.54), (Pin("1", "D", 0, 5.08, 270), Pin("2", "G", -5.08, 0, 0),
                                            Pin("3", "S", 0, -5.08, 90)))  # fmt: skip
SHUNT = Kind("R_Shunt", "R", (2.54, 2.54), (Pin("1", "I+", 0, 5.08, 270), Pin("2", "I-", 0, -5.08, 90),
                                            Pin("3", "S+", 5.08, 1.27, 180), Pin("4", "S-", 5.08, -1.27, 180)))  # fmt: skip
_INPUTS = (("IN_H", 5.08), ("IN_L", 2.54), ("VCC", -2.54), ("GND", -5.08))
_OUTPUTS = (("VDD_H", 7.62), ("OUT_H", 5.08), ("VSS_H", 2.54), ("VDD_L", -2.54), ("OUT_L", -5.08), ("VSS_L", -7.62))
DRIVER = Kind(
    "Gate_Driver_Dual",
    "U",
    (7.62, 10.16),
    tuple(Pin(str(i + 1), n, -10.16, y, 0) for i, (n, y) in enumerate(_INPUTS))
    + tuple(Pin(str(i + 5), n, 10.16, y, 180) for i, (n, y) in enumerate(_OUTPUTS)),
)
RESISTOR = _two("R", "R")
CAPACITOR = _two("C", "C")


def header(name: str, count: int) -> Kind:
    """A header of `count` pins down its left side."""
    top = GRID * (count - 1) / 2
    pins = tuple(Pin(str(i + 1), f"{i + 1}", -5.08, top - GRID * i, 0) for i in range(count))
    return Kind(name, "J", (2.54, top + 1.27), pins)


def _n(v: float) -> str:
    text = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _q(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


class Sheet:
    """A sheet written as KiCad writes one: its uuids made from what each item is, so the same
    stage always gives the same file."""

    def __init__(self, project: str, title: str) -> None:
        self.project, self.title = project, title
        self.root = self.uid("root")
        self.kinds: dict[str, Kind] = {}
        self.items: list[str] = []
        self.labels: dict[str, int] = {}
        self.count = 0

    def uid(self, what: str) -> str:
        return str(uuid.uuid5(_SPACE, f"{self.project}/{what}"))

    def text(self, body: str, x: float, y: float) -> None:
        self.items.append(f"(text {_q(body)} (exclude_from_sim no) (at {_n(x)} {_n(y)} 0) (effects (font (size 1.27 1.27)) "
                          f"(justify left top)) (uuid {_q(self.uid(f'text/{x}/{y}'))}))")  # fmt: skip

    def place(self, kind: Kind, ref: str, value: str, at: tuple[float, float], nets: dict[str, str]) -> None:
        """A symbol at `at`, each pin's net named in `nets` by the pin's number."""
        self.kinds[kind.name] = kind
        x, y = at
        pins = " ".join(f'(pin "{p.number}" (uuid {_q(self.uid(f"{ref}/pin/{p.number}"))}))' for p in kind.pins)
        self.items.append(
            f'(symbol (lib_id "{LIB}:{kind.name}") (at {_n(x)} {_n(y)} 0) (unit 1) (exclude_from_sim no) (in_bom yes) '
            f"(on_board yes) (dnp no) (uuid {_q(self.uid(ref))}) "
            f'(property "Reference" {_q(ref)} (at {_n(x + kind.half[0] + 1.27)} {_n(y - 1.27)} 0) '
            f"(effects (font (size 1.27 1.27)) (justify left))) "
            f'(property "Value" {_q(value)} (at {_n(x + kind.half[0] + 1.27)} {_n(y + 1.27)} 0) '
            f"(effects (font (size 1.27 1.27)) (justify left))) "
            f'(property "Footprint" "" (at {_n(x)} {_n(y)} 0) (effects (font (size 1.27 1.27)) (hide yes))) '
            f'(property "Datasheet" "" (at {_n(x)} {_n(y)} 0) (effects (font (size 1.27 1.27)) (hide yes))) '
            f'{pins} (instances (project {_q(self.project)} (path "/{self.root}" (reference {_q(ref)}) (unit 1)))))'
        )
        for p in kind.pins:
            self._stub(ref, p, x + p.x, y - p.y, nets[p.number])

    def _stub(self, ref: str, p: Pin, x: float, y: float, net: str) -> None:
        """A short wire out of the pin's free end, away from the body, and the net's label on its end."""
        dx, dy, angle, justify = {0: (-GRID, 0, 180, "right"), 180: (GRID, 0, 0, "left"),
                                  270: (0, -GRID, 90, "left"), 90: (0, GRID, 270, "right")}[p.angle]  # fmt: skip
        ex, ey = x + dx, y + dy
        self.items.append(f"(wire (pts (xy {_n(x)} {_n(y)}) (xy {_n(ex)} {_n(ey)})) (stroke (width 0) (type default)) "
                          f"(uuid {_q(self.uid(f'{ref}/wire/{p.number}'))}))")  # fmt: skip
        self.items.append(f"(label {_q(net)} (at {_n(ex)} {_n(ey)} {angle}) (fields_autoplaced yes) "
                          f"(effects (font (size 1.27 1.27)) (justify {justify} bottom)) "
                          f"(uuid {_q(self.uid(f'{ref}/label/{p.number}'))}))")  # fmt: skip
        self.labels[net] = self.labels.get(net, 0) + 1

    def written(self) -> str:
        symbols = "\n".join(_lib_symbol(k, f"{LIB}:") for k in self.kinds.values())
        body = "\n  ".join(self.items)
        return (
            f'(kicad_sch (version {VERSION}) (generator "eeschema") (generator_version "9.0")\n'
            f'  (uuid {_q(self.root)})\n  (paper "A3")\n'
            f'  (title_block (title {_q(self.title)}) (company "MotionSim") '
            f'(comment 1 "Made up from the stage\'s requirements: confirm every part and figure"))\n'
            f"  (lib_symbols\n{symbols}\n  )\n  {body}\n"
            f'  (sheet_instances (path "/" (page "1")))\n  (embedded_fonts no)\n)\n'
        )


def _lib_symbol(kind: Kind, nickname: str = "") -> str:
    """The symbol as a library holds it: a box and passive pins. In the sheet its name carries
    the library's nickname; in the library file it does not."""
    w, h = kind.half
    hidden = "(effects (font (size 1.27 1.27)) (hide yes))"
    pins = "\n".join(
        f"        (pin passive line (at {_n(p.x)} {_n(p.y)} {p.angle}) (length {_n(_length(kind, p))}) "
        f"(name {_q(p.name)} {FONT}) (number {_q(p.number)} {FONT}))"
        for p in kind.pins
    )
    return (
        f'    (symbol "{nickname}{kind.name}" (pin_names (offset 0.254)) (exclude_from_sim no) (in_bom yes) '
        f"(on_board yes)\n"
        f'      (property "Reference" "{kind.prefix}" (at {_n(w + 1.27)} 1.27 0) {FONT})\n'
        f'      (property "Value" "{kind.name}" (at {_n(w + 1.27)} -1.27 0) {FONT})\n'
        f'      (property "Footprint" "" (at 0 0 0) {hidden})\n'
        f'      (property "Datasheet" "" (at 0 0 0) {hidden})\n'
        f'      (property "Description" "generic, made up: choose the real part" (at 0 0 0) {hidden})\n'
        f'      (symbol "{kind.name}_0_1" (rectangle (start {_n(-w)} {_n(h)}) (end {_n(w)} {_n(-h)}) '
        f"(stroke (width 0.254) (type default)) (fill (type background))))\n"
        f'      (symbol "{kind.name}_1_1"\n{pins})\n      (embedded_fonts no)\n    )'
    )


def library(kinds: list[Kind]) -> str:
    """The symbols as a KiCad 9 library file, MotionSim.kicad_sym."""
    symbols = "\n".join(_lib_symbol(k) for k in kinds)
    return (
        f'(kicad_symbol_lib (version {LIB_VERSION}) (generator "motionsim") (generator_version "9.0")\n{symbols}\n)\n'
    )


LIB_TABLE = (
    f'(sym_lib_table\n  (version 7)\n  (lib (name "{LIB}") (type "KiCad") (uri "${{KIPRJMOD}}/{LIB}.kicad_sym") '
    '(options "") (descr "generic symbols, made up"))\n)\n'
)


def _length(kind: Kind, p: Pin) -> float:
    """From the pin's free end to the body's edge."""
    w, h = kind.half
    return abs(p.x) - w if p.angle in (0, 180) else abs(p.y) - h


def _cell(sheet: Sheet, stage: dict, shunt: bool) -> None:
    """The leg: switches, gate resistors, driver, capacitors, the shunt where there is one, headers."""
    low = "SH" if shunt else "DC_N"
    gate = stage["gate_loop"]
    part = stage["part"]
    sheet.place(SWITCH, "Q1", part, (127.0, 76.2), {"1": "DC_P", "2": "G_H", "3": "SW"})
    sheet.place(SWITCH, "Q2", part, (127.0, 101.6), {"1": "SW", "2": "G_L", "3": low})
    rg = _value(gate.get("rg_off"), "Ω", "Rg")
    sheet.place(RESISTOR, "R1", rg, (106.68, 76.2), {"1": "GH_DRV", "2": "G_H"})
    sheet.place(RESISTOR, "R2", rg, (106.68, 101.6), {"1": "GL_DRV", "2": "G_L"})
    dec = stage["decoupling"]
    sheet.place(CAPACITOR, "C1", _value(dec.get("c_hf_uf"), "µF", "C_HF"), (160.02, 88.9), {"1": "DC_P", "2": "DC_N"})
    sheet.place(CAPACITOR, "C2", _value(dec.get("bulk_uf"), "µF", "C_BULK"), (177.8, 88.9), {"1": "DC_P", "2": "DC_N"})
    sheet.place(DRIVER, "U1", "isolated dual gate driver", (71.12, 88.9), {
        "1": "PWM_H", "2": "PWM_L", "3": "VCC_CTRL", "4": "GND_CTRL", "5": "VDD_H", "6": "GH_DRV", "7": "SW",
        "8": "VDD_L", "9": "GL_DRV", "10": low})  # fmt: skip
    control = ["PWM_H", "PWM_L", "VCC_CTRL", "GND_CTRL"] + (["ISNS_P", "ISNS_N"] if shunt else [])
    sheet.place(header("Conn_Control", len(control)), "J1", "control", (38.1, 88.9),
                {str(i + 1): n for i, n in enumerate(control)})  # fmt: skip
    sheet.place(header("Conn_Bias", 4), "J2", "gate bias", (71.12, 127.0),
                {"1": "VDD_H", "2": "SW", "3": "VDD_L", "4": low})  # fmt: skip
    sheet.place(header("Conn_Power", 3), "J3", "power", (205.74, 88.9), {"1": "DC_P", "2": "DC_N", "3": "SW"})
    if shunt:
        span = (stage.get("sensing") or {}).get("shunt_mohm")
        sheet.place(SHUNT, "R3", _value(span, "mΩ", "R_SHUNT"), (127.0, 124.46),
                    {"1": "SH", "2": "DC_N", "3": "ISNS_P", "4": "ISNS_N"})  # fmt: skip


def _value(fig: dict | None, unit: str, fallback: str) -> str:
    if not fig or fig.get("value") is None:
        return fallback
    return f"{fig['value']:g} {unit}"


def sheet(stage: dict, project: str) -> tuple[str, dict[str, int]]:
    """The stage's sheet, and how often each label is used."""
    s = stage.get("sensing") or {}
    shunt = s.get("kind") == "shunt"
    out = Sheet(project, f"{stage['name']}: one leg of {stage['at']['legs']}")
    out.text(_notes(stage), 20.32, 20.32)
    _cell(out, stage, shunt)
    return out.written(), dict(out.labels)


def project_files(stage: dict, project: str) -> dict[str, str]:
    """A stage's KiCad project by file name: the sheet, its net classes, its rules, its symbols."""
    s = stage.get("sensing") or {}
    out = Sheet(project, "")
    _cell(out, stage, s.get("kind") == "shunt")
    return {
        f"{project}.kicad_sch": sheet(stage, project)[0],
        f"{project}.kicad_pro": project_file(stage, project),
        f"{project}.kicad_dru": rules(stage),
        f"{LIB}.kicad_sym": library(list(out.kinds.values())),
        "sym-lib-table": LIB_TABLE,
    }


def _notes(stage: dict) -> str:
    """The requirements in short, on the sheet."""
    loop, gate, dec = stage["power_loop"], stage["gate_loop"], stage["decoupling"]
    lines = [f"{stage['name']} ({stage['part']}): one leg of {stage['at']['legs']}, repeat it for each"]
    for name, fig in (("power loop", loop.get("l_loop_nh")), ("gate loop", gate.get("l_gate_nh")),
                      ("shared source", gate.get("l_cs_nh")), ("decoupling", dec.get("c_hf_uf")),
                      ("its ESL", dec.get("esl_nh"))):  # fmt: skip
        if fig and fig.get("value") is not None:
            lines.append(f"{name}: {fig['bound']} {fig['value']:g} {fig['unit']}")
    for ins in stage["insulation"]:
        lines.append(f"{ins['between']}: {ins['kind']}, clearance {ins['clearance_mm']['value']:g} mm, "
                     f"creepage {ins['creepage_mm']['value']:g} mm")  # fmt: skip
    lines.append("Net classes and rules: the .kicad_pro and .kicad_dru beside this sheet")
    return "\n".join(lines)


def classes(stage: dict) -> dict[str, list[str]]:
    """Each net class and the nets it holds."""
    power = list(dict.fromkeys([*LEG_NETS, *(c["net"] for c in stage["copper"])]))
    return {"POWER": power, "GATE": list(GATE_NETS), "SENSE": list(SENSE_NETS), "CONTROL": list(CONTROL_NETS),
            "SECONDARY": ["SEC_*"], "EARTH": ["PE*"]}  # fmt: skip


def _spacings(stage: dict) -> dict[str, tuple[float, float, str]]:
    """The largest clearance and creepage each role asks, mm, with what asked it."""
    out: dict[str, tuple[float, float, str]] = {}
    for ins in stage["insulation"]:
        c, k = ins["clearance_mm"]["value"], ins["creepage_mm"]["value"]
        have = out.get(ins["role"])
        if have is None or (c, k) > have[:2]:
            out[ins["role"]] = (c, k, f"{ins['between']}: {ins['kind']}")
    return out


def project_file(stage: dict, project: str) -> str:
    """The .kicad_pro holding the net classes, their nets by pattern, and their widths."""
    width = {c["net"]: c["width_mm"]["value"] for c in stage["copper"]}
    space = _spacings(stage)
    power = space.get("power", (0.2, 0.2, ""))
    made = []
    for name, nets in classes(stage).items():
        w = max([width.get(n, 0.25) or 0.25 for n in nets] + [0.25]) if name == "POWER" else 0.25
        made.append({
            "name": name, "clearance": max(power[0], 0.2) if name == "POWER" else 0.2, "track_width": min(w, 25.0),
            "via_diameter": 0.8, "via_drill": 0.4, "microvia_diameter": 0.3, "microvia_drill": 0.1,
            "diff_pair_width": 0.2, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25, "wire_width": 6,
            "bus_width": 12, "line_style": 0, "schematic_color": "rgba(0, 0, 0, 0.000)",
            "pcb_color": "rgba(0, 0, 0, 0.000)",
        })  # fmt: skip
    default = dict(made[0], name="Default", clearance=0.2, track_width=0.25)
    patterns = [{"netclass": name, "pattern": n} for name, nets in classes(stage).items() for n in nets]
    doc = {
        "meta": {"filename": f"{project}.kicad_pro", "version": 1},
        "net_settings": {"classes": [default, *made], "meta": {"version": 3}, "net_colors": None,
                         "netclass_assignments": None, "netclass_patterns": patterns},
        "text_variables": {},
    }  # fmt: skip
    return json.dumps(doc, indent=2) + "\n"


def rules(stage: dict) -> str:
    """The .kicad_dru: each power net's width, and each insulation's spacing between classes,
    the creepage on the outer layers (along the surface) and the clearance inside."""
    lines = ["(version 1)", f"# {stage['name']} ({stage['part']}): from MotionSim's board requirements"]
    for c in stage["copper"]:
        w = c["width_mm"]["value"]
        lines.append(f"# {c['net']}: {c['i_rms']:g} A rms on {c['copper_oz']} oz copper" + (
            ", past a track: a busbar or an inlay" if c["busbar"] else ""))  # fmt: skip
        lines.append(f"(rule \"{c['net']} width\" (condition \"A.NetName == '{c['net']}'\") "
                     f"(constraint track_width (min {_n(min(w, 25.0))}mm)))")  # fmt: skip
    pairs = {"power": ("POWER", "POWER"), "control": ("POWER|GATE|SENSE", "CONTROL"),
             "barrier": ("POWER|GATE|SENSE", "SECONDARY"), "earth": ("POWER", "EARTH")}  # fmt: skip
    for role, (clr, creep, why) in _spacings(stage).items():
        mine, theirs = pairs.get(role, pairs["power"])
        cond = " || ".join(f"A.NetClass == '{a}'" for a in mine.split("|"))
        cond = f"({cond}) && B.NetClass == '{theirs}'" + (" && A.NetName != B.NetName" if role == "power" else "")
        lines.append(f"# {why}")
        lines.append(f"(rule \"{role}: surface\" (layer outer) (condition \"{cond}\") "
                     f"(constraint clearance (min {_n(max(clr, creep))}mm)))")  # fmt: skip
        lines.append(f"(rule \"{role}: inside\" (layer inner) (condition \"{cond}\") "
                     f"(constraint clearance (min {_n(clr)}mm)))")  # fmt: skip
    return "\n".join(lines) + "\n"
