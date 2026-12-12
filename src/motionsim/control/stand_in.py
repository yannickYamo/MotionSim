"""The controller a unit's stage is stepped by in a run: its own, or one stood in its place.

Each stage's run (power_loops.bus_through, forming_through, three_level_loops.forming3_through,
bridge_loops.dab_through and cllc_through) and the run of every stage on one bus
(shared_bus.run_together) make their controllers through `made`, naming the stage: "bus" (the
boost or the bridges holding the bus), "inverter" (the output), "aux" (the 12 V side) or
"charger". Within `standing_in(stage, make)` that stage's controller is `make(kind, gains)`
instead: the user's own C stepped over a pipe (codegen/own_stage.py), or ours recording what it
was given, with nothing else of the run changed. Outside it, every run is as it was.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, TypeVar

T = TypeVar("T")
STAGES = ("bus", "inverter", "aux", "charger")

_STAGE: ContextVar[str | None] = ContextVar("stage", default=None)
_STANDING: ContextVar[dict[str, Callable[[Any, Any], Any]] | None] = ContextVar("standing", default=None)


def made(kind: Callable[[Any], T], gains: Any, stage: str | None = None) -> T:
    """The controller a run steps for `stage` (or the stage being made, `making`): `kind(gains)`,
    or what stands in for it."""
    standing = _STANDING.get()
    name = stage or _STAGE.get()
    if standing and name in standing:
        return standing[name](kind, gains)
    return kind(gains)


@contextmanager
def making(stage: str) -> Iterator[None]:
    """The controllers made within are the stage's (where the code that makes them serves several)."""
    token = _STAGE.set(stage)
    try:
        yield
    finally:
        _STAGE.reset(token)


@contextmanager
def standing_in(stage: str, make: Callable[[Any, Any], Any]) -> Iterator[None]:
    """Within: the stage's controller made by `make(kind, gains)`."""
    token = _STANDING.set({**(_STANDING.get() or {}), stage: make})
    try:
        yield
    finally:
        _STANDING.reset(token)
