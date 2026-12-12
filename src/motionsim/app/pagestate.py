"""The page's design, as the server reads and writes it for a coding agent.

The page keeps what was entered as one object (`web/src/state.ts`, `State`), and the shared
session holds it as the page wrote it. This module reads it the way the page does: the
request the page sends the engine (`request`, `motion_request`, as in state.ts), the design
file `motionsim design run` takes (`design_of`), the design the control lab simulates
(`lab_body`, as `designOfPage` in control/entry.ts), and a first state where the page has
never been opened (`initial`). And it writes it the way the page's boxes do: a figure set is
the user's own from then on, so that the starting point that follows the part leaves it be
(`settle`, as in follow.ts).

What is here mirrors the page's code, function by function; tests/test_mcp_pagestate.py
holds it to what state.ts answers for the same states.

The parts are in `motionsim.app.page`: the figures and their labels, the state itself, the
requests read from it, and the writes; every name is still had from here.
"""

from __future__ import annotations

from motionsim.app.page.figures import (
    FIELDS,
    KEPT,
    LOAD_LABELS,
    NUM,
    OTHER_LABELS,
    POINT_KEYS,
    SUPPLY_WORDS,
    TEXT,
    UNIT_LABELS,
    WHOLE,
    WORD,
    labels_of,
    number,
)
from motionsim.app.page.js import _js_number, js_stringify
from motionsim.app.page.requests import (
    _f,
    _given,
    _turning,
    assumed_names,
    design_of,
    lab_body,
    lab_key,
    link_request,
    motion_request,
    request,
)
from motionsim.app.page.state import (
    APPLICATION,
    DEVICE,
    LINK_PARTS,
    LOAD,
    MOTOR,
    PATH,
    RESULTS,
    STEP_NAMES,
    SUPPLY,
    UNITS,
    VIEW,
    WALK,
    _unit_summary,
    content,
    initial,
    lead_of,
    parts_held,
    summary,
)
from motionsim.app.page.writes import (
    _at,
    _checked,
    _own,
    _segments,
    _set_motor,
    apply_preset,
    get_field,
    set_fields,
    settle,
)

__all__ = [
    "APPLICATION",
    "DEVICE",
    "FIELDS",
    "KEPT",
    "LINK_PARTS",
    "LOAD",
    "LOAD_LABELS",
    "MOTOR",
    "NUM",
    "OTHER_LABELS",
    "PATH",
    "POINT_KEYS",
    "RESULTS",
    "STEP_NAMES",
    "SUPPLY",
    "SUPPLY_WORDS",
    "TEXT",
    "UNITS",
    "UNIT_LABELS",
    "VIEW",
    "WALK",
    "WHOLE",
    "WORD",
    "_at",
    "_checked",
    "_f",
    "_given",
    "_js_number",
    "_own",
    "_segments",
    "_set_motor",
    "_turning",
    "_unit_summary",
    "apply_preset",
    "assumed_names",
    "content",
    "design_of",
    "get_field",
    "initial",
    "js_stringify",
    "lab_body",
    "lab_key",
    "labels_of",
    "lead_of",
    "link_request",
    "motion_request",
    "number",
    "parts_held",
    "request",
    "set_fields",
    "settle",
    "summary",
]
