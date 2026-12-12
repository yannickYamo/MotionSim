"""A Design Pack built: the design solved once, each section made from that answer, every
file listed in the manifest with its SHA-256, all of it zipped the same bytes for the same
design."""

from __future__ import annotations

import hashlib
import io
import zipfile
from dataclasses import dataclass

from motionsim import __version__
from motionsim.designpack import schemas
from motionsim.designpack.bench_part import bench_section
from motionsim.designpack.catalogue import Design, label_of
from motionsim.designpack.control_part import control_section
from motionsim.designpack.parts import magnetics, parts
from motionsim.designpack.provenance import devices_of, git_sha, provenance
from motionsim.designpack.sheets import datasheet
from motionsim.designpack.solve import Solved, key_figures, solve
from motionsim.designpack.text import as_json
from motionsim.service.workspace import MADE_UP, Workspace

STAMP = (1980, 1, 1, 0, 0, 0)  # every file's time in the zip: the same design, the same bytes
MANIFEST = "manifest.json"
INPUTS = {"drive": "design.json", "unit": "unit.json"}
DEVICES = "inputs/devices"  # the user's own parts the design names, as their files are


@dataclass(frozen=True)
class Pack:
    name: str
    raw: bytes
    manifest: dict
    solved: Solved


def _board(s: Solved, ws: Workspace) -> tuple[dict[str, str], dict]:
    from motionsim.board.deliverables import files as board_files
    from motionsim.design import _base
    from motionsim.service.board_needs import requirements_of

    if s.design.of == "unit":
        request: dict = {"unit": s.design.inputs}
    else:
        request = _base(s.answer["setup"]) | {"device": s.answer["followed"]}
    needs = requirements_of(request, ws)
    return board_files(needs), needs


def _inputs(s: Solved, ws: Workspace) -> dict[str, str]:
    out = {INPUTS[s.design.of]: as_json(s.design.inputs)}
    for key in devices_of(s):
        if key not in MADE_UP:
            out[f"{DEVICES}/{key}.device.yaml"] = ws.paths()[key].read_text(encoding="utf-8")
    return out


def _readme(s: Solved, sections: dict) -> str:
    label = label_of(s.design)
    lines = [
        f"# Design Pack: {label}",
        "",
        f"**{s.headline}.** Made by MotionSim {__version__}.",
        "",
        "- DATASHEET.md: the product at its duty, each figure's least, typical and most over its corners",
        "- PARTS.md, MAGNETICS.md: the parts decided, with their reasons; the wound parts as built",
        "- control/: the C, the firmware template and the replay of the C against the lab's run",
        "- board/: the board's requirements per stage, a KiCad sheet with its rules, a module, a prompt",
        "- bench/: the bench twin's plan: the equipment, the procedure with its stops, what fails, bench_run.py",
        f"- {INPUTS[s.design.of]}: the inputs, solved again by `motionsim pack verify`",
        "- provenance.json: the version, the inputs, every assumption, the data sources",
        "- figures.json: the levels and key figures a verify holds the pack to",
        "- manifest.json: every file with its SHA-256",
        "",
        "## In short",
        "",
        *(f"- {line}" for line in _in_short(sections)),
    ]
    return "\n".join(lines) + "\n"


def _in_short(sections: dict) -> list[str]:
    """Each section in a sentence a reviewer reads: what it holds and what was checked, with no
    internal names. The full figures are in the section's own files and in manifest.json."""
    corners, control, stages = sections["datasheet"]["corners"], sections["control"], sections["board"]["stages"]
    lines = [f"Datasheet: each figure's least, typical and most over {corners} corners of supply, air and parts."]
    held = control.get("passed")
    lines.append(
        "Control: the exported C steps as the lab's control does, in double and in single precision "
        "(control/replay.json has each run)."
        if held
        else "Control: the exported C does not hold the lab's run in every precision; control/replay.json says where."
        if held is False
        else f"Control: {control.get('said') or 'no C is exported for this design'}."
    )
    if control.get("chip_step"):
        lines.append(f"On the chip: {control['chip_step']}.")
    lines.append(f"Board: requirements and a KiCad project for {len(stages)} stage{'s' if len(stages) != 1 else ''}.")
    bench = sections["bench"]
    if not bench.get("tests"):
        lines.append(f"Bench: {bench.get('said', 'no bench plan')}.")
    else:
        failing = bench.get("failing", 0)
        lines.append(
            f"Bench: {bench['tests']} tests in order; {failing} would fail on the bench equipment as proposed. "
            "These are the bench's settings, not the design's: each carries the setting that clears it "
            "(bench/BENCH.md)."
            if failing
            else f"Bench: {bench['tests']} tests in order, each passing in the twin on the bench as proposed."
        )
    return lines


def _control_summary(said: dict) -> dict:
    replay = said.get("replay") or {}
    out = {"passed": replay.get("passed"), "said": replay.get("said") or said.get("not_made", "")}
    found = said.get("chip_step") or []
    return out | ({"chip_step": found[0].get("said")} if found else {})


def files_of(s: Solved, ws: Workspace) -> tuple[dict[str, str], dict]:
    """Every file of the pack but its manifest, and each section's summary."""
    control, said = control_section(s, ws)
    board, needs = _board(s, ws)
    bench, bench_said = bench_section(s, ws)
    sections = {
        "datasheet": {"corners": len(s.corners["corners"])},
        "control": _control_summary(said),
        "board": {"stages": [st["id"] for st in needs["stages"]]},
        "bench": bench_said,
    }
    files = {
        **_inputs(s, ws), **datasheet(s), **parts(s), **magnetics(s), **control, **board, **bench,
        "answer.json": as_json(s.answer),
        "figures.json": as_json(key_figures(s)),
        "provenance.json": as_json(provenance(s, ws, needs, INPUTS[s.design.of])),
        **{f"schemas/{name}.schema.json": as_json(schema) for name, schema in schemas.every().items()},
    }  # fmt: skip
    files["README.md"] = _readme(s, sections)
    return files, sections


def zipped(files: dict[str, str | bytes]) -> bytes:
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(files):
            info = zipfile.ZipInfo(path, STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            body = files[path]
            z.writestr(info, body.encode("utf-8") if isinstance(body, str) else body)
    return raw.getvalue()


def manifest_of(s: Solved, files: dict[str, str], sections: dict) -> dict:
    listed = []
    for path in sorted(files):
        body = files[path].encode("utf-8")
        listed.append({"path": path, "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)})
    return {
        "pack": 1, "motionsim": __version__, "git_sha": git_sha(), "of": s.design.of,
        "application": s.design.application, "outcome": s.outcome, "sections": sections, "files": listed,
    }  # fmt: skip


def build(design: Design, ws: Workspace) -> Pack:
    """The pack of a design: solved, each section made, listed and zipped."""
    s = solve(design, ws)
    files, sections = files_of(s, ws)
    manifest = manifest_of(s, files, sections)
    name = f"design_pack_{design.application or design.of}.zip"
    return Pack(name, zipped({**files, MANIFEST: as_json(manifest)}), manifest, s)
