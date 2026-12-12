"""How a stage's or a case's level is said: the worst of several, a limit as the page reads it, and the order levels rank in."""

from __future__ import annotations

from motionsim import guard
from motionsim.power import system


def _level(*levels: guard.Level) -> str:
    worst = max(levels, key=lambda x: x.value) if levels else guard.Level.ok
    return worst.name


def _limit(x: system.Limit | None) -> dict | None:
    return None if x is None else {"stage": x.stage, "topic": x.topic, "words": x.words, "level": x.level.name}


def _rank(level: str) -> int:
    return {"ok": 0, "caution": 1, "undecided": 2, "fail": 3}.get(level, 0)
