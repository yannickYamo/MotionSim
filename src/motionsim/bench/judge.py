"""A test's envelope held against the bench: what each item must cover, and where it does not,
the failure with its figure and its fix, one press away where a figure of the bench is the lever.
"""

from __future__ import annotations

import math
from typing import Any

from motionsim.bench.equipment import FIGURES, KIND_SAID, Item, usual
from motionsim.text import written


def shown(item: Item, name: str, value: float) -> str:
    """A figure in the unit it is shown in: '60 A', '20 mΩ'."""
    _, _, unit, factor = FIGURES[item.kind][name]
    return f"{written(value / factor, 3)} {unit}".replace(" %", "%")


def down(x: float) -> float:
    """Two figures, rounded down: a 'most' never rounds past what was asked."""
    if x <= 0:
        return x
    k = 10.0 ** (math.floor(math.log10(x)) - 1)
    return math.floor(x / k) * k


class Envelope:
    """One test's needs of the bench, gathered with the failures they find."""

    def __init__(self, test: str, items: list[Item]):
        self.test = test
        self.by_id = {it.id: it for it in items}
        self.rows: list[dict[str, Any]] = []
        self.fails: list[dict[str, Any]] = []

    def need(self, item_id: str, name: str, needed: float, why: str, *, most: bool = False) -> bool:
        """`item_id`'s `name` must be at least `needed` (at most, with `most`), for `why`.
        Where it is not, a failure with the figure the bench needs, set in one press."""
        it = self.by_id.get(item_id)
        if it is None or not math.isfinite(needed):
            return True
        have, needed = float(it[name]), float(needed)
        ok = bool(have <= needed if most else have >= needed * (1 - 1e-9))
        self.rows.append(
            {"item": item_id, "figure": name, "needed": needed, "have": have, "most": most, "ok": ok,
             "said": f"{KIND_SAID[it.kind]} {FIGURES[it.kind][name][0]} {'at most' if most else 'at least'} "
                     f"{shown(it, name, needed)}: {why}"}
        )  # fmt: skip
        if not ok:
            target = down(needed) if most else usual(needed)
            self.fail(
                item_id, name, needed,
                f"the {KIND_SAID[it.kind]}'s {FIGURES[it.kind][name][0]} is {shown(it, name, have)}, and {why} "
                f"asks {'at most' if most else 'at least'} {shown(it, name, needed)}",
                (f"set the {KIND_SAID[it.kind]}'s {FIGURES[it.kind][name][0]} to {shown(it, name, target)}", target),
            )  # fmt: skip
        return ok

    def fail(self, item_id: str, name: str, needed: float, said: str, fix: tuple[str, float | None]) -> None:
        """A failure in words, with its fix: a figure of the bench to set (one press), or None
        where the fix is not the bench's."""
        it = self.by_id[item_id]
        words, target = fix
        self.fails.append(
            {"test": self.test, "item": item_id, "figure": name, "have": float(it[name]), "needed": float(needed),
             "said": said, "fix": words, "set": None if target is None else {f"{item_id}.{name}": float(target)}}
        )  # fmt: skip
