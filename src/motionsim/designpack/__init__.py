"""The Design Pack: one zip for the whole product, which a board tool, a test platform and a
reviewer all work from. For any application of the catalogue, a drive's design or a unit.

    pack = build(design_of({"application": "joint"}, ws), ws)   # pack.name, pack.raw, pack.manifest
    verify(pack.raw)                                            # {"level", "checks": [...]}

What it holds, per stage and for the system (each section made from the one answer the page
gives the design; nothing is worked out here that the page does not work out):

    README.md               what is where, and each section in a line
    DATASHEET.md            the product at its duty: min/typ/max over its corners (corners.py)
    datasheet/corners.json  every corner and every figure at it
    PARTS.md                the parts decided, with the answer's own reasons
    MAGNETICS.md, .json     each inductor and transformer as it is built
    control/                the C bundle and firmware template as the export makes them, its replay
                            and the chip-step finding (replay.json)
    board/                  board requirements and deliverables (board/deliverables.py)
    bench/                  the bench twin's plan: equipment, procedure with stops and bands, what
                            it fails with fixes, the SCPI script bench_run.py (bench_part.py)
    design.json | unit.json the inputs; inputs/devices/ the user's own parts the design names
    answer.json             the design's whole answer
    figures.json            the levels and key figures `verify` holds the pack to, with tolerances
    provenance.json         version, git SHA, inputs, every assumption marked, data sources
    schemas/                the JSON schemas of the manifest, figures, provenance, verify, board
    manifest.json           every other file with its SHA-256

POST /api/pack answers {"name", "size", "base64", "manifest"}; POST /api/pack/verify takes
{"base64"} and answers verify's checks.
"""

from __future__ import annotations

import base64
import binascii

from motionsim.designpack.build import Pack, build
from motionsim.designpack.catalogue import Design, catalogue, design_of, from_path
from motionsim.designpack.verify import verify
from motionsim.errors import Refusal
from motionsim.service.workspace import Workspace

__all__ = ["Design", "Pack", "build", "catalogue", "design_of", "from_path", "route", "route_verify", "verify"]

MOST_BYTES = 64 * 1024 * 1024  # a pack given to verify, at the most


def route(data: dict, ws: Workspace) -> dict:
    """POST /api/pack: the pack of an application, a unit or a drive's design, in base64."""
    pack = build(design_of(data, ws), ws)
    return {
        "name": pack.name,
        "size": len(pack.raw),
        "base64": base64.b64encode(pack.raw).decode(),
        "outcome": pack.solved.outcome,
        "manifest": pack.manifest,
    }


def route_verify(data: dict, _ws: Workspace) -> dict:
    """POST /api/pack/verify: a pack given in base64, held to itself."""
    given = data.get("base64") if isinstance(data, dict) else None
    if not isinstance(given, str) or not given:
        raise Refusal("no pack is given", "give the pack's zip in base64 under base64", "base64")
    if len(given) > MOST_BYTES * 4 // 3 + 4:
        raise Refusal("the pack is larger than any Design Pack", "give the zip `pack build` wrote", "base64")
    try:
        raw = base64.b64decode(given, validate=True)
    except (binascii.Error, ValueError):
        raise Refusal("the pack is not base64", "give the zip's bytes in base64", "base64") from None
    return verify(raw)
