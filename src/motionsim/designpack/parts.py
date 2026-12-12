"""The parts decided, each with the answer's own reasons, and the magnetics (Step 3's wound
parts) as they are built: nothing is decided here that the answer did not decide."""

from __future__ import annotations

from motionsim.designpack.solve import Solved
from motionsim.designpack.text import as_json, checks, n

WOUND = ("turns", "turns_a")  # what a wound part's figures hold, and a capacitor's do not


def _drive_switch(a: dict) -> list[str]:
    chosen = next(c for c in a["verdict"]["candidates"] if c["id"] == a["followed"])
    d = a["devices"][a["followed"]]
    gate = chosen.get("gate") or {}
    return [
        f"## The switch: {d['name']}",
        "",
        f"{d['technology']}, {n(d['v_max'], 'V')}, {n(d['i_nominal'], 'A')} rated, junction to {n(d['tj_max'], '°C')}: "
        f"**{chosen['level']}**.",
        "",
        *(f"- {line}" for line in a["verdict"].get("explain", [])),
        *(f"- {line}" for line in chosen.get("needs", [])),
        *(f"- the gate: {line}" for line in gate.get("lines", [])),
        f"- its data: {d.get('switching', '')}; {d.get('support', '')}",
    ]


def _build(a: dict) -> list[str]:
    items = (a.get("build") or {}).get("items") or []
    out = ["## Decided around it", ""]
    for item in items:
        out += [f"### {item['topic'].capitalize()}", "", *(f"- {line}" for line in item.get("lines", [])), ""]
    return out


def _path_parts(a: dict) -> list[str]:
    out = ["## On the power path", ""]
    for st in (a.get("path") or {}).get("stages", []):
        said = [st.get("said")] if st.get("said") else []
        bank = st.get("bank") or {}
        said += [f"the bank: {bank['said']}"] if bank.get("said") else []
        said += [f"{b['name']}: {b['said']}" for b in st.get("blocks", []) if b.get("said")]
        said += [f"{r['name']}: {r['said']}" for r in st.get("rails", []) if r.get("said")]
        if said:
            out += [f"### {st['name']}", "", *(f"- {line}" for line in said), *checks(bank.get("checks")), ""]
    return out


def _unit_parts(a: dict) -> list[str]:
    out = []
    for st in a["stages"]:
        out += [f"## {st['name'].capitalize()}: {st['part']}", "", f"{st['said']} (**{st['level']}**)", ""]
        out += checks(st.get("checks"))
        caps = [p for p in st.get("passives", []) if not any(k in p for k in WOUND)]
        out += [f"- {p['name']}: {p['said']}" for p in caps]
        out += [f"- {r['name']}: {r['said']}" for r in st.get("rails", []) if r.get("said")]
        out.append("")
    return out


def parts(s: Solved) -> dict[str, str]:
    """PARTS.md: each part decided and why, in the answer's own words."""
    a = s.answer
    if s.design.of == "unit":
        body = _unit_parts(a)
    else:
        body = [*_drive_switch(a), "", *_build(a), *_path_parts(a)]
    return {"PARTS.md": "\n".join(["# The parts, decided", "", *body]).rstrip() + "\n"}


def _wound_in(value, where: str, found: list[dict]) -> None:
    """Every wound part an answer holds, with where it sits."""
    if isinstance(value, dict):
        if any(k in value for k in WOUND) and value.get("said"):
            found.append({"stage": where, **value})
            return
        for inner in value.values():
            _wound_in(inner, str(value.get("id") or where), found)
    elif isinstance(value, list):
        for inner in value:
            _wound_in(inner, where, found)


def magnetics(s: Solved) -> dict[str, str]:
    """MAGNETICS.md and magnetics.json: each inductor and transformer as it is built, its core,
    turns, gap, flux against its material's limit, loss and rise, with its checks."""
    found: list[dict] = []
    if s.design.of == "unit":
        for st in s.answer["stages"]:
            _wound_in(st.get("passives", []), st["id"], found)
    else:
        _wound_in(s.answer.get("front_end"), "front_end", found)
        _wound_in(s.answer.get("path"), "path", found)
    lines = ["# Magnetics", ""]
    if not found:
        lines.append("No wound part stands on this design's power path: its link is held by capacitors alone.")
    for w in found:
        lines += [f"## {w['stage']}: {w.get('name', 'inductor')}", "", w["said"], ""]
        lines += [f"- {k}: {n(w.get(k))}" for k in ("henry", "turns", "turns_a", "turns_b", "gap", "b_peak", "b_max",
                                                     "loss", "rise", "volume") if w.get(k) is not None]  # fmt: skip
        lines += [*checks(w.get("checks")), ""]
    return {"MAGNETICS.md": "\n".join(lines).rstrip() + "\n", "magnetics.json": as_json(found)}
