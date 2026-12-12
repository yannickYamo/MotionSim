"""A layout judged against what its stage asks of it (board/requirements.py): each requirement
with a level, what the board has against the limit, and the fix in words.

    judged(board, described, stage)   # board: board.load(...); described: board.describe(board)

What is judged: each leg's commutation loop, gate loop and shared source path, and its
decoupling, from the figures the reader works out; each power net's narrowest track against
its current on the copper it is on; the spacing between the copper of different nets on one
layer against the insulation the stage asks; the thermal vias in each switch's largest pad.
"""

from __future__ import annotations

import math

import numpy as np

from motionsim.board import standards
from motionsim.board.model import Board
from motionsim.board.requirements import RISE

MOST_PAIRS = 4_000_000  # pairs of pieces of copper compared on one layer: past it, said and not judged
FIX = {
    "loop": "bring the capacitors to the switches and run the return on the layer right under the outgoing "
    "copper (a plane), so the loop encloses the least area",
    "gate": "put the driver nearer the switch and run the gate and its return as a pair, one over the other",
    "shared": "take the driver's return from a Kelvin source pin, or from the source pad itself, never from the "
    "copper the power current runs in",
    "esl": "more capacitors in parallel, or smaller cases, which have less inductance of their own",
}

NAMES = {"l_gate_nh": "gate loop", "l_cs_nh": "shared source path", "esl_nh": "the capacitors' own inductance"}


def _level(value: float | None, limit: float | None, worst: float | None = None, most: bool = True) -> str:
    """ok within the limit; caution between it and `worst`; fail past both."""
    if value is None or limit is None:
        return "undecided"
    inside = value <= limit if most else value >= limit
    if inside:
        return "ok"
    if worst is not None and (value <= worst if most else value >= worst):
        return "caution"
    return "fail"


def _row(what: str, level: str, measured: float | None, limit: float | None, unit: str, fix: str) -> dict:
    shown = None if measured is None else float(f"{measured:.4g}")
    return {"requirement": what, "level": level, "measured": shown, "limit": limit, "unit": unit,
            "fix": fix if level in ("caution", "fail") else ""}  # fmt: skip


def _value(fig: dict | None) -> float | None:
    return None if not fig else fig.get("value")


def legs(described: dict, stage: dict) -> list[dict]:
    """Each leg's loop, gate loop, shared source path and decoupling."""
    loop, gate, dec = stage["power_loop"], stage["gate_loop"], stage["decoupling"]
    out = []
    for b in described["bridges"]:
        f, leg = b["figures"], b["leg"]
        lim, worst = _value(loop.get("l_loop_nh")), _value(loop.get("l_loop_fail_nh"))
        got = f["l_loop_nh"]["value"]
        out.append(_row(f"{leg}: power loop", _level(got, lim, worst), got, lim, "nH", FIX["loop"]))
        for key, req, fix in (("l_gate_nh", gate.get("l_gate_nh"), FIX["gate"]),
                              ("l_cs_nh", gate.get("l_cs_nh"), FIX["shared"]),
                              ("esl_nh", dec.get("esl_nh"), FIX["esl"])):  # fmt: skip
            if req:
                got = f[key]["value"]
                out.append(_row(f"{leg}: {NAMES[key]}", _level(got, req["value"]), got, req["value"], "nH", fix))
        need = _value(dec.get("c_hf_uf"))
        if need is not None:
            got = f["c_dc_uf"]["value"]
            short = f"add {need - (got or 0):.3g} µF of capacitors across the leg, inside its loop"
            out.append(_row(f"{leg}: capacitance at the switch", _level(got, need, most=False), got, need, "µF", short))
    return out


def _board_nets(described: dict, stage: dict) -> dict[str, list[str]]:
    """Each requirement's net as the board names it: the supply's two by what the reader found,
    the switch node by each leg's, any other by its own name."""
    nets = described["nets"]
    by = {"DC_P": [nets["dc_plus"]], "DC_N": [nets["dc_minus"]], "SW": [b["switch_node"] for b in described["bridges"]]}
    return {c["net"]: by.get(c["net"], [c["net"]]) for c in stage["copper"]}


def _touches(x: float, y: float, pads: list) -> bool:
    return any(abs(x - p.x) <= p.w / 2 and abs(y - p.y) <= p.h / 2 for p in pads)


def _ends(t) -> set[tuple[float, float]]:
    return {(round(t.x1, 3), round(t.y1, 3)), (round(t.x2, 3), round(t.y2, 3))}


def _parts(described: dict) -> tuple[set[str], set[str]]:
    """The parts the power current runs through, and those of the gate drives."""
    power: set[str] = set()
    signal: set[str] = set()
    for b in described["bridges"]:
        power |= {*b["high_side"], *b["low_side"], *b["capacitors"], *b["series"]}
        for drive in b["gate_drive"].values():
            signal |= {drive.get("driver") or "", *(drive.get("resistors") or [])}
    return power, signal


def power_tracks(board: Board, described: dict, net: str) -> list:
    """The tracks of a net the power current runs in: those reached from a pad of a leg's
    switch, capacitor or shunt, through track ends and vias, never through a gate driver's or a
    gate resistor's pad (a driver's return is the net's too, and carries none of it)."""
    power, signal = _parts(described)
    pads = [p for c in board.components for p in c.pads if p.net == net]
    hot = [p for p in pads if p.ref in power]
    cold = [p for p in pads if p.ref in signal]
    tracks = [
        t for t in board.tracks if t.net == net and not (_touches(t.x1, t.y1, cold) or _touches(t.x2, t.y2, cold))
    ]
    vias = {(round(v.x, 3), round(v.y, 3)) for v in board.vias if v.net == net}
    taken = {i for i, t in enumerate(tracks) if _touches(t.x1, t.y1, hot) or _touches(t.x2, t.y2, hot)}
    reached = {end for i in taken for end in _ends(tracks[i])}
    grew = True
    while grew:
        grew = False
        for i, t in enumerate(tracks):
            if i not in taken and _ends(t) & (reached | vias):
                taken.add(i)
                reached |= _ends(t)
                grew = True
    return [tracks[i] for i in sorted(_pruned(tracks, taken, hot, vias))]


def _pruned(tracks: list, taken: set[int], hot: list, vias: set) -> set[int]:
    """The tracks left once every branch that ends nowhere the power current goes (a pad of
    another part, a track's open end) is taken off, from its end inwards."""
    kept = set(taken)
    while True:
        count: dict[tuple[float, float], int] = {}
        for i in kept:
            for end in _ends(tracks[i]):
                count[end] = count.get(end, 0) + 1
        dead = {
            i
            for i in kept
            for end in _ends(tracks[i])
            if count[end] == 1 and end not in vias and not _touches(*end, hot)
        }
        if not dead:
            return kept
        kept -= dead


def widths(board: Board, described: dict, stage: dict) -> list[dict]:
    """Each power net's narrowest track in the power current's way, against its current on the
    copper it is on."""
    out = []
    thick = {layer.name: layer.thickness for layer in board.stackup.layers}
    for c in stage["copper"]:
        for net in _board_nets(described, stage)[c["net"]]:
            tracks = power_tracks(board, described, net)
            what = f"{c['net']} ({net}): copper for {c['i_rms']:g} A rms"
            if not tracks:
                out.append(_row(what, "undecided", None, c["i_rms"], "A", "") | {"said": "no track in the power "
                           "current's way: carried by pours and pads, not judged by width"})  # fmt: skip
                continue
            t = min(tracks, key=lambda t: t.width * thick.get(t.layer, 0.035))
            carries = standards.track_current(t.width, RISE, thick.get(t.layer, 0.035), outer=True)
            need = standards.track_width(c["i_rms"], RISE, thick.get(t.layer, 0.035))
            fix = f"widen {net} on {t.layer} to {need:.3g} mm, or carry it on a pour or another layer as well"
            out.append(_row(what, _level(carries, c["i_rms"], most=False), carries, c["i_rms"], "A", fix)
                       | {"said": f"its narrowest track in the power current's way, {t.width:g} mm on {t.layer}, "
                                  f"carries {carries:.3g} A at a {RISE:g} K rise"})  # fmt: skip
    return out


def _pieces(board: Board, layer: str) -> tuple[np.ndarray, list[str]]:
    """Every piece of copper on a layer as a segment with a radius: tracks, pads' edges, vias,
    pours' edges; with the net of each."""
    rows: list[tuple[float, float, float, float, float]] = []
    nets: list[str] = []
    for t in board.tracks:
        if t.layer == layer and t.net:
            rows.append((t.x1, t.y1, t.x2, t.y2, t.width / 2))
            nets.append(t.net)
    for part in board.components:
        for p in part.pads:
            if p.net and (layer in p.layers or p.drill > 0):
                x0, x1, y0, y1 = p.x - p.w / 2, p.x + p.w / 2, p.y - p.h / 2, p.y + p.h / 2
                for edge in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
                    rows.append((*edge, 0.0))
                    nets.append(p.net)
    for v in board.vias:
        if v.net:
            rows.append((v.x, v.y, v.x, v.y, v.size / 2))
            nets.append(v.net)
    for z in board.zones:
        if z.layer == layer and z.net:
            for ring in (z.outline, *z.holes):
                for a, b in zip(ring, ring[1:] + ring[:1], strict=False):
                    rows.append((a[0], a[1], b[0], b[1], 0.0))
                    nets.append(z.net)
    return np.array(rows, dtype=float).reshape(-1, 5), nets


def _point_segment(px, py, s: np.ndarray) -> np.ndarray:
    """Distance from points (column vectors) to segments (rows of s)."""
    dx, dy = s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]
    length = dx * dx + dy * dy
    t = np.where(length > 0, ((px - s[:, 0]) * dx + (py - s[:, 1]) * dy) / np.where(length > 0, length, 1), 0)
    t = np.clip(t, 0, 1)
    return np.hypot(px - (s[:, 0] + t * dx), py - (s[:, 1] + t * dy))


def gaps(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The copper's gap between every piece of a and every piece of b, mm (nought where they meet)."""
    ends = [_point_segment(a[:, 0:1], a[:, 1:2], b), _point_segment(a[:, 2:3], a[:, 3:4], b),
            _point_segment(b[:, 0:1], b[:, 1:2], a).T, _point_segment(b[:, 2:3], b[:, 3:4], a).T]  # fmt: skip
    d = np.minimum(np.minimum(ends[0], ends[1]), np.minimum(ends[2], ends[3]))

    def side(p, q, r):
        return np.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))

    a1, a2 = (a[:, 0:1], a[:, 1:2]), (a[:, 2:3], a[:, 3:4])
    b1, b2 = (b[:, 0], b[:, 1]), (b[:, 2], b[:, 3])
    crossed = (side(a1, a2, b1) * side(a1, a2, b2) < 0) & (side(b1, b2, a1) * side(b1, b2, a2) < 0)
    return np.maximum(np.where(crossed, 0.0, d) - a[:, 4:5] - b[:, 4], 0.0)


def _closest(board: Board, layer: str, mine: set[str], others: set[str]) -> tuple[float, str, str] | None:
    """The least gap on a layer between copper of one set of nets and another's, with the two nets."""
    rows, nets = _pieces(board, layer)
    if not len(rows):
        return None
    names = np.array(nets)
    best: tuple[float, str, str] | None = None
    for net in sorted(mine & set(nets)):
        a = rows[names == net]
        theirs = np.array([n != net and n in others for n in nets])
        if not theirs.any():
            continue
        if len(a) * int(theirs.sum()) > MOST_PAIRS:
            raise OverflowError(layer)
        d = gaps(a, rows[theirs])
        at = np.unravel_index(int(np.argmin(d)), d.shape)
        if best is None or d[at] < best[0]:
            best = (float(d[at]), net, str(names[theirs][at[1]]))
    return best


def spacing(board: Board, described: dict, stage: dict) -> list[dict]:
    """The power nets' copper apart from other nets', on each layer, against the insulation the
    power nets ask among themselves (the creepage on an outer layer, the clearance inside)."""
    asked = [i for i in stage["insulation"] if i["role"] == "power"]
    if not asked:
        return []
    clr = max(i["clearance_mm"]["value"] for i in asked)
    creep = max(i["creepage_mm"]["value"] for i in asked)
    power = {n for nets in _board_nets(described, stage).values() for n in nets}
    everything = set(board.nets()) | {t.net for t in board.tracks} | {z.net for z in board.zones}
    names = board.stackup.names()
    out = []
    for i, layer in enumerate(names):
        limit = max(clr, creep) if i in (0, len(names) - 1) else clr
        try:
            found = _closest(board, layer, power, everything - {""})
        except OverflowError:
            out.append(_row(f"spacing on {layer}", "undecided", None, limit, "mm", "")
                       | {"said": "too much copper on the layer to compare piece by piece"})  # fmt: skip
            continue
        if found is None:
            continue
        gap, a, b = found
        fix = f"move {a} and {b} apart on {layer} to {limit:g} mm, or cut a slot between them"
        out.append(_row(f"spacing on {layer}", _level(gap, limit, most=False), gap, limit, "mm", fix)
                   | {"said": f"{a} to {b}, the closest a power net comes to another net"})  # fmt: skip
    return out


def _inside(x: float, y: float, pad) -> bool:
    return abs(x - pad.x) <= pad.w / 2 and abs(y - pad.y) <= pad.h / 2


def vias(board: Board, described: dict, stage: dict) -> list[dict]:
    """The vias in each switch's largest pad, against those the thermal path asks."""
    need = _value(stage["thermal"].get("vias"))
    if need is None:
        return []
    out = []
    for b in described["bridges"]:
        for ref in [*b["high_side"], *b["low_side"]]:
            part = board.component(ref)
            if part is None or not part.pads:
                continue
            pad = max(part.pads, key=lambda p: p.w * p.h)
            got = sum(1 for v in board.vias if v.net == pad.net and _inside(v.x, v.y, pad))
            fix = (
                f"add {math.ceil(need - got)} vias under {ref}'s pad, or cool it another way (the thermal requirement)"
            )
            out.append(_row(f"{ref}: thermal vias", _level(got, need, most=False), got, need, "", fix))
    return out


def judged(board: Board, described: dict, stage: dict) -> dict:
    """Every requirement the layout can be judged on, and the worst level among them."""
    rows = [*legs(described, stage), *widths(board, described, stage), *spacing(board, described, stage),
            *vias(board, described, stage)]  # fmt: skip
    order = ("ok", "undecided", "caution", "fail")
    worst = max((r["level"] for r in rows), key=order.index, default="undecided")
    return {
        "stage": stage["id"],
        "level": worst,
        "rows": rows,
        "not_judged": [
            "the insulation to the control, across a transformer's barrier and to earth: the stage's .kicad_dru "
            "holds them for KiCad's own check, by the net classes its project file names"
        ],
    }
