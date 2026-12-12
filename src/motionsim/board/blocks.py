"""What a board holds, block by block, and the board as it is drawn: for "Start from your board"
and for a board brought to any block's Import.

    recognised(board, described)   # board: board.load(...); described: board.describe(board)

The half bridges and their gate drive are what the reader already found (bridge.py, drive.py);
this adds a small mapping of the other parts to the design's blocks, read from their reference
designators, values and nets, never from a maker's name:
- the DC link: the capacitors across the supply the bridges were found on, their capacitance summed;
- the current shunts: the resistors in series with the low sides (bridge.py's "series");
- the controller: the largest IC that is not a driver or a regulator, the one on a crystal's net
  first, matched to its family in the MCU library by the name its value starts with;
- the auxiliary supply: ICs whose value says a regulator or converter, or that drive an inductor;
- the front end: a bridge rectifier, and a connector on the mains' nets.
What a board cannot give (the motor, the load, the control) is left to the design to propose.

The board's thermal path (its area and the copper under each switch) and its drawing (the
outline the copper spans and each part's box by its pads, with the block it lights) come with it.
Nothing here works a figure out from physics: the loop figures stay the reader's (induct.py).
"""

from __future__ import annotations

import re

from motionsim.board.model import Board, Component, Pad, Zone

IC = re.compile(r"^(U|IC)\d", re.IGNORECASE)
INDUCTOR = re.compile(r"^L\d", re.IGNORECASE)
CRYSTAL = re.compile(r"^(Y|XTAL|XT)\d", re.IGNORECASE)
CONNECTOR = re.compile(r"^(J|P|CN|CON|X)\d", re.IGNORECASE)
RECTIFIER = re.compile(r"^(BR|DB)\d|rectifier", re.IGNORECASE)
REGULATOR = re.compile(r"regulator|buck|ldo|dc-?dc|flyback|converter", re.IGNORECASE)
MAINS = re.compile(r"^(AC|LINE|NEUTRAL|MAINS)\b|^AC_|^(L|N)$|^(L|N)_?IN$", re.IGNORECASE)
VOLTS = re.compile(r"(?<![\d.])(\d{2,4})\s*V\b")
MARGIN = 3.0  # mm round the copper: where the outline is drawn
MOST_DRAWN = 4_000  # tracks drawn of the top copper: a picture, not the copper's figures
LEAST_MCU_PADS = 16  # an IC with fewer is not taken for the controller


def _volts(*values: str) -> float | None:
    """The largest voltage a part's value names (a 100 V switch, a 450 V capacitor), or None."""
    found = [float(m) for v in values for m in VOLTS.findall(v or "")]
    return max(found) if found else None


def _shares(a: Component, b: Component) -> bool:
    return bool((a.nets() & b.nets()) - {""})


def family_of(value: str) -> str | None:
    """The MCU library's family whose name the part's value starts with, or None. "made-up
    controller" is the made-up one; a family named "A / B" is matched by either name, or by its
    last word, and an x in a name stands for any character."""
    from motionsim.control.mcu_library import FAMILIES, MADE_UP

    def bare(s: str) -> str:
        return re.sub(r"[^a-z0-9]", "", s.lower())

    text = bare(value or "")
    if "madeupcontroller" in text:
        return MADE_UP
    for family in FAMILIES:
        for name in re.split(r"/", re.sub(r"\(.*?\)", "", family.name)):
            for word in {bare(name), bare(name.split()[-1]) if name.split() else ""}:
                # A family's name may follow a maker's two-letter prefix in a part's value.
                if len(word) >= 3 and re.match(r"[a-z]{0,2}" + word.replace("x", "[a-z0-9]"), text):
                    return family.id
    return None


def _switch(described: dict) -> dict:
    """The half bridges as the reader found them: switches, drivers, gate resistors, shunts."""
    bridges = described["bridges"]
    high = [r for b in bridges for r in b["high_side"]]
    low = [r for b in bridges for r in b["low_side"]]
    drives = [d for b in bridges for d in b["gate_drive"].values() if d.get("found")]
    drivers = sorted({d["driver"] for d in drives if d.get("driver")})
    resistors = sorted({r for d in drives for r in d.get("resistors") or []})
    shunts = sorted({r for b in bridges for r in b.get("series") or []})
    each = max(1, max((len(b["high_side"]) for b in bridges), default=1))
    legs = len(bridges)
    said = f"{len(high) + len(low)} switches in {legs} half bridge{'s' if legs != 1 else ''}"
    return {
        "found": bool(bridges),
        "refs": high + low,
        "legs": legs,
        "parallel": each,
        "drivers": drivers,
        "gate_resistors": resistors,
        "shunts": shunts,
        "said": said + (f", {each} in parallel a side" if each > 1 else ""),
        "drive_said": f"driven by {', '.join(drivers)}" if drivers else "no gate driver found",
        "shunts_said": f"{len(shunts)} low-side shunt{'s' if len(shunts) != 1 else ''}" if shunts else "",
    }


def _link(board: Board, described: dict) -> dict:
    """The capacitors across the supply the bridges are on: the DC link's bank."""
    caps = described["candidates"].get("capacitors") or []
    farads = sum(c["farads"] or 0.0 for c in caps)
    volts = _volts(*(c.get("value") or "" for c in caps))
    nets = described["nets"]
    said = f"{len(caps)} capacitor{'s' if len(caps) != 1 else ''} across {nets['dc_plus']} and {nets['dc_minus']}"
    return {
        "found": farads > 0,
        "refs": [c["ref"] for c in caps],
        "c_link_uf": round(farads * 1e6, 4) if farads else None,
        "v_rating": volts,
        "said": said + (f", {farads * 1e6:.4g} µF" if farads else ""),
    }


def _controller(board: Board, taken: set[str]) -> dict:
    """The controller: the IC on a crystal's net first, else the one with the most pads."""
    crystals = [c for c in board.components if CRYSTAL.match(c.ref)]
    ics = [c for c in board.components if IC.match(c.ref) and c.ref not in taken and len(c.pads) >= LEAST_MCU_PADS]
    if not ics:
        return {"found": False, "refs": [], "said": "no controller found"}
    best = max(ics, key=lambda c: (any(_shares(c, y) for y in crystals), len(c.pads)))
    from motionsim.control.mcu_library import BY_ID

    family = family_of(best.value)
    on_crystal = any(_shares(best, y) for y in crystals)
    why = f"{len(best.pads)} pins" + (", on the crystal's net" if on_crystal else "")
    named = BY_ID[family].name if family else None
    return {"found": True, "refs": [best.ref], "family": family, "family_name": named, "value": best.value,
            "said": f"{best.ref}, {why}"}  # fmt: skip


def _aux(board: Board, taken: set[str]) -> dict:
    """The auxiliary supply: regulators by their value, or ICs that drive an inductor."""
    inductors = [c for c in board.components if INDUCTOR.match(c.ref)]
    regs = [
        c
        for c in board.components
        if IC.match(c.ref)
        and c.ref not in taken
        and (REGULATOR.search(c.value or "") or any(_shares(c, ind) for ind in inductors))
    ]
    coils = [ind.ref for ind in inductors if any(_shares(r, ind) for r in regs)]
    refs = [r.ref for r in regs] + coils
    said = f"{len(regs)} regulator{'s' if len(regs) != 1 else ''}" + (f" with {', '.join(coils)}" if coils else "")
    return {"found": bool(regs), "refs": refs, "said": said if regs else "no auxiliary supply found"}


def _front_end(board: Board, described: dict) -> dict:
    """The mains' input: a bridge rectifier, and a connector on the mains' nets; a boost PFC
    where an inductor joins the rectifier's output to the link's supply."""
    rect = [c for c in board.components if RECTIFIER.search(c.ref) or RECTIFIER.search(c.value or "")]
    inlet = [c for c in board.components if CONNECTOR.match(c.ref) and any(MAINS.search(n) for n in c.nets())]
    if not rect and not inlet:
        return {"found": False, "refs": [], "said": "no mains input: fed from a DC supply"}
    plus = described["nets"]["dc_plus"]
    out = {n for r in rect for n in r.nets()} - {plus}
    pfc = [c.ref for c in board.components if INDUCTOR.match(c.ref) and c.nets() & out and plus not in c.nets()]
    circuit = "boost" if pfc else "rectifier"  # the front end's topologies, as front_end/stage.py names them
    found = [("a bridge rectifier", rect), ("a PFC inductor", pfc), ("a mains inlet", inlet)]
    said = ", ".join(what for what, refs in found if refs)
    return {"found": True, "refs": [c.ref for c in rect + inlet] + pfc, "circuit": circuit, "said": said}


def _area(ring: list[tuple[float, float]]) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1], strict=False))) / 2


def _inside(x: float, y: float, ring: list[tuple[float, float]]) -> bool:
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=False):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def _copper(board: Board, pad: Pad, tabs: list[Pad]) -> float:
    """mm², the copper a switch's largest pad spreads its heat into: the pours of its net on its
    layer that hold it, shared among the switches' pads they hold; else the pad alone."""
    pours: list[Zone] = [
        z for z in board.zones if z.net == pad.net and z.layer in pad.layers and _inside(pad.x, pad.y, z.outline)
    ]
    if not pours:
        return pad.w * pad.h
    area = sum(_area(z.outline) - sum(_area(h) for h in z.holes) for z in pours)
    sharing = sum(1 for t in tabs if any(_inside(t.x, t.y, z.outline) for z in pours))
    return max(area / max(sharing, 1), pad.w * pad.h)


def thermal(board: Board, switches: list[str], outline: dict) -> dict:
    """The board's thermal path, as the engine's cooling on a board takes it: the board's area
    and the least copper under one switch, cm²."""
    parts = [p for ref in switches if (p := board.component(ref)) is not None and p.pads]
    tabs = [max(p.pads, key=lambda q: q.w * q.h) for p in parts]
    copper = min((_copper(board, t, tabs) for t in tabs), default=None)
    board_cm2 = round(outline["w"] * outline["d"] / 100, 2)
    least = round(copper / 100, 3) if copper else None
    return {
        "board_cm2": board_cm2,
        "copper_cm2": least,
        "rests_on": [
            f"the board's outline as its copper spans it, {outline['w']:.0f} × {outline['d']:.0f} mm",
            "the least copper under a switch: the pours of its tab's net that hold the tab, shared among the "
            "switches on them, or the tab's own pad",
        ],
    }


def outline(board: Board) -> dict:
    """The board's outline as its copper spans it, with a margin: x, y, w, d in mm."""
    xs: list[float] = []
    ys: list[float] = []
    for c in board.components:
        for p in c.pads:
            xs += [p.x - p.w / 2, p.x + p.w / 2]
            ys += [p.y - p.h / 2, p.y + p.h / 2]
    for t in board.tracks:
        xs += [t.x1, t.x2]
        ys += [t.y1, t.y2]
    for z in board.zones:
        xs += [x for x, _ in z.outline]
        ys += [y for _, y in z.outline]
    if not xs:
        return {"x": 0.0, "y": 0.0, "w": 50.0, "d": 50.0}
    x0, y0 = min(xs) - MARGIN, min(ys) - MARGIN
    return {"x": round(x0, 3), "y": round(y0, 3), "w": round(max(xs) + MARGIN - x0, 3),
            "d": round(max(ys) + MARGIN - y0, 3)}  # fmt: skip


def _kind(c: Component) -> str:
    """How a part is drawn: a switch, a capacitor, an IC, a magnetic, a connector, or small."""
    if c.ref[:1].upper() == "Q":
        return "switch"
    if INDUCTOR.match(c.ref):
        return "magnetic"
    if CONNECTOR.match(c.ref):
        return "connector"
    if IC.match(c.ref) or RECTIFIER.search(c.ref):
        return "ic"
    big = re.search(r"CP_|Elec|Radial|can", c.footprint or "", re.IGNORECASE)
    return "can" if c.ref[:1].upper() == "C" and big else "small"


def drawing(board: Board, blocks: dict, frame: dict) -> list[dict]:
    """Each part's box by its pads, in the outline's frame, with the block it lights ("" none)."""
    block_of = {ref: b for b, found in blocks.items() for ref in found.get("refs") or []}
    for ref in blocks["switch"].get("drivers", []) + blocks["switch"].get("gate_resistors", []):
        block_of[ref] = "switch"
    for ref in blocks["switch"].get("shunts", []):
        block_of[ref] = "switch"
    out = []
    for c in board.components:
        if not c.pads:
            continue
        x0 = min(p.x - p.w / 2 for p in c.pads)
        y0 = min(p.y - p.h / 2 for p in c.pads)
        x1 = max(p.x + p.w / 2 for p in c.pads)
        y1 = max(p.y + p.h / 2 for p in c.pads)
        out.append({"ref": c.ref, "x": round(x0 - frame["x"], 3), "y": round(y0 - frame["y"], 3),
                    "w": round(x1 - x0, 3), "d": round(y1 - y0, 3), "kind": _kind(c),
                    "bottom": not c.layer.startswith("F"), "block": block_of.get(c.ref, "")})  # fmt: skip
    return out


def top_copper(board: Board, frame: dict) -> dict:
    """The top layer's tracks and pours, in the outline's frame, for the board's picture."""
    top = board.stackup.layers[0].name if board.stackup.layers else "F.Cu"
    x, y = frame["x"], frame["y"]
    tracks = [[round(t.x1 - x, 2), round(t.y1 - y, 2), round(t.x2 - x, 2), round(t.y2 - y, 2), t.width]
              for t in board.tracks if t.layer == top][:MOST_DRAWN]  # fmt: skip
    pours = []
    for z in board.zones:
        if z.layer == top and z.outline:
            xs, ys = [p[0] for p in z.outline], [p[1] for p in z.outline]
            pours.append([round(min(xs) - x, 2), round(min(ys) - y, 2), round(max(xs) - min(xs), 2),
                          round(max(ys) - min(ys), 2)])  # fmt: skip
    return {"tracks": tracks, "pours": pours[:200]}


def recognised(board: Board, described: dict) -> dict:
    """What the board holds for each block, what is left proposed, its thermal path and drawing."""
    switch = _switch(described)
    taken = set(switch["drivers"])
    aux = _aux(board, taken)
    controller = _controller(board, taken | set(aux["refs"]))
    blocks = {
        "switch": switch,
        "budget": _link(board, described),
        "front_end": _front_end(board, described),
        "supply": aux,
        "controller": controller,
    }
    frame = outline(board)
    v_class = _volts(*(c.value for ref in switch["refs"] if (c := board.component(ref)) is not None))
    return {
        "blocks": blocks,
        "proposed": ["motor", "control"],
        "v_class": v_class or blocks["budget"]["v_rating"],
        "thermal": thermal(board, switch["refs"], frame),
        "drawing": {"outline": {"w": frame["w"], "d": frame["d"]}, "parts": drawing(board, blocks, frame)}
        | top_copper(board, frame),
    }
