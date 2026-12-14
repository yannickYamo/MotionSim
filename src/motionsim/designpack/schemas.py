"""The JSON schemas of what a pack holds: its manifest, its key figures and its provenance; with
the board requirements' (board/deliverables.py), they are what an outside tool reads a pack by,
and the MCP server's resources."""

from __future__ import annotations

BASE = "https://motionsim.local/schemas"
LEVEL = {"enum": ["ok", "caution", "undecided", "fail"]}

MANIFEST = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{BASE}/pack-manifest.json",
    "title": "MotionSim Design Pack manifest",
    "type": "object",
    "required": ["pack", "motionsim", "of", "application", "outcome", "files", "sections"],
    "properties": {
        "pack": {"const": 1},
        "motionsim": {"type": "string"},
        "git_sha": {"type": ["string", "null"]},
        "of": {"enum": ["drive", "unit"]},
        "application": {"type": ["string", "null"]},
        "outcome": {"type": "string"},
        "sections": {"type": "object", "additionalProperties": {"type": "object"}},
        "files": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["path", "sha256", "bytes"],
                "properties": {
                    "path": {"type": "string"},
                    "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                    "bytes": {"type": "integer", "minimum": 0},
                },
            },
        },
    },
}

FIGURES = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{BASE}/pack-figures.json",
    "title": "MotionSim Design Pack key figures, as `pack verify` holds a pack to them",
    "type": "object",
    "required": ["levels", "figures", "tolerance"],
    "properties": {
        "levels": {"type": "object", "additionalProperties": {"type": "string"}},
        "figures": {"type": "object", "additionalProperties": {"type": ["number", "null"]}},
        "tolerance": {
            "type": "object",
            "required": ["relative", "absolute"],
            "properties": {"relative": {"type": "number"}, "absolute": {"type": "number"}},
        },
    },
}

PROVENANCE = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{BASE}/pack-provenance.json",
    "title": "MotionSim Design Pack provenance",
    "type": "object",
    "required": ["motionsim", "git_sha", "of", "inputs", "assumed", "sources"],
    "properties": {
        "motionsim": {"type": "string"},
        "git_sha": {"type": ["string", "null"]},
        "of": {"enum": ["drive", "unit"]},
        "inputs": {"type": "string"},
        "assumed": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["said", "assumed", "where"],
                "properties": {"said": {"type": "string"}, "assumed": {"const": True}, "where": {"type": "string"}},
            },
        },
        "sources": {"type": "object", "required": ["parts", "application", "standards"]},
    },
}

VERIFIED = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{BASE}/pack-verified.json",
    "title": "MotionSim Design Pack verified: each check, pass, fail or not run, with the reason",
    "type": "object",
    "required": ["level", "checks"],
    "properties": {
        "level": {"enum": ["pass", "fail", "incomplete"]},
        "said": {"type": "string"},
        "checks": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["check", "level", "said", "seconds"],
                "properties": {
                    "check": {"enum": ["manifest", "solved again", "C replayed", "KiCad ERC"]},
                    "level": {"enum": ["pass", "fail", "not run"]},
                    "said": {"type": "string"},
                    "seconds": {"type": "number"},
                },
            },
        },
    },
}


def every() -> dict[str, dict]:
    """Every schema by its name, the board requirements' among them."""
    from motionsim.board.deliverables import SCHEMA as BOARD

    return {
        "pack-manifest": MANIFEST,
        "pack-figures": FIGURES,
        "pack-provenance": PROVENANCE,
        "pack-verified": VERIFIED,
        "board-requirements": BOARD,
    }
