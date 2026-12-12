"""How the pack writes its figures and tables: the same text for the same figures, always."""

from __future__ import annotations

import json
import math


def n(value, unit: str = "", digits: int = 4) -> str:
    """A figure to `digits` significant figures with its unit, or a dash where there is none."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return "–"
    if unit == "":
        return f"{value:.{digits}g}"
    if unit == "%":
        return f"{100 * value:.{max(digits - 1, 1)}g} %"
    return f"{value:.{digits}g} {unit}"


def table(head: list[str], rows: list[list[str]]) -> list[str]:
    """A Markdown table; a cell's pipes escaped."""
    clean = [[str(c).replace("|", "\\|").replace("\n", " ") for c in row] for row in rows]
    return [
        "| " + " | ".join(head) + " |",
        "|" + "|".join("---" for _ in head) + "|",
        *("| " + " | ".join(row) + " |" for row in clean),
    ]


def as_json(value) -> str:
    """JSON as the pack writes it: one form for the same content."""
    return json.dumps(value, indent=1, ensure_ascii=False, allow_nan=False) + "\n"


def checks(items: list[dict] | None) -> list[str]:
    """A list of checks, each with its level."""
    return [f"- **{c.get('level')}** {c.get('topic', '')}: {c.get('message', '')}" for c in items or []]
