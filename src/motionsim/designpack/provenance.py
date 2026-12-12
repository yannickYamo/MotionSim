"""Where every figure of a pack comes from: the version that made it and its source revision
where it has one, the inputs, every assumption marked as assumed, and the data each figure is
read from (the parts' files by their hash, the application's figures, the standards)."""

from __future__ import annotations

import functools
import hashlib
import subprocess
from pathlib import Path

from motionsim import __version__
from motionsim.designpack.corners import FLUX, HOTTER, SUPPLY, WINDING
from motionsim.designpack.solve import Solved
from motionsim.service.workspace import MADE_UP, Workspace

DEVICE_KEYS = ("device", "device_low")  # where a unit's sections name their parts


@functools.cache
def git_sha() -> str | None:
    """The source revision the package runs from, where it runs from a checkout (and git is here)."""
    here = Path(__file__).resolve().parent
    try:
        done = subprocess.run(["git", "-C", str(here), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    sha = done.stdout.strip()
    return sha if done.returncode == 0 and len(sha) == 40 else None


def devices_of(s: Solved) -> list[str]:
    """The parts the design names, in its order."""
    if s.design.of == "drive":
        setup = s.answer["setup"]
        front = (setup.get("front_end") or {}).get("device")
        return list(dict.fromkeys([*s.answer["devices"], *([front] if isinstance(front, str) else [])]))
    sections = s.answer.get("unit") or {}
    found = [v.get(k) for v in sections.values() if isinstance(v, dict) for k in DEVICE_KEYS]
    return list(dict.fromkeys(d for d in found if isinstance(d, str)))


def _source(key: str, ws: Workspace) -> dict:
    path = ws.paths()[key]
    summary = ws.summary(key, ws.device(key))
    return {
        "id": key, "name": summary["name"], "made_up": key in MADE_UP,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "switching": summary.get("switching"), "support": summary.get("support"),
    }  # fmt: skip


def _assumed(s: Solved, board: dict) -> list[dict]:
    a = s.answer
    out: list[dict] = []

    def said(text: str, where: str) -> None:
        out.append({"said": text, "assumed": True, "where": where})

    if s.design.of == "drive":
        if a.get("assumed"):
            said(f"the {a['assumed']} is the starting one, sized to the part, not the user's own", "design")
        chosen = next(c for c in a["verdict"]["candidates"] if c["id"] == a["followed"])
        for text in (chosen.get("result") or {}).get("assumptions", []):
            said(str(text), "design point")
        said(f"corners: supply ±{SUPPLY:.0%}, {HOTTER:g} K hotter, winding ×{WINDING:g}, flux ±{FLUX:.0%}", "corners")
    else:
        for text in a.get("assumed") or []:
            said(text, "unit")
    for stage in board.get("stages", []):
        for group in ("power_loop", "gate_loop", "decoupling"):
            for key, fig in (stage.get(group) or {}).items():
                if isinstance(fig, dict) and fig.get("assumed"):
                    said(f"{key}: {fig.get('source', '')}", f"board, {stage['id']}")
    return out


def provenance(s: Solved, ws: Workspace, board: dict, inputs_file: str) -> dict:
    """The pack's provenance, as provenance.json holds it."""
    from motionsim.service.applications import APPLICATIONS

    app = APPLICATIONS.get(str(s.design.inputs.get("load_kind") or ""))
    return {
        "motionsim": __version__,
        "git_sha": git_sha(),
        "of": s.design.of,
        "application": s.design.application,
        "inputs": inputs_file,
        "assumed": _assumed(s, board),
        "sources": {
            "parts": [_source(key, ws) for key in devices_of(s)],
            "application": list(app.why) if app is not None else [],
            "standards": list(board.get("standards", [])),
        },
    }
