"""A test's predicted trace: the ideal, its band, and the scope's view of it. A trace holds
numbers only: where the simulation gave a sample that is not one, the test has no trace and is
not twinned (see `trace` and `figured`)."""

from __future__ import annotations

import functools
import math
from collections.abc import Callable
from typing import Any

import numpy as np

from motionsim.bench.equipment import Item
from motionsim.bench.scope import HIDDEN, Chain, hidden_share, seen, thinned

# A logger on a thermocouple: about a second's lag, a sample a second, sixteen bits.
LOGGER = Chain(probe_bw=0.16, scope_bw=10.0, delay=0.0, rate=1.0, record=1e6, bits=16)


def chain(items: dict[str, Item], probe: str | None) -> Chain:
    """The chain of a channel: the probe named (none: the scope's input alone) and the scope."""
    s = items["scope"]
    p = items.get(probe) if probe else None
    return Chain(
        probe_bw=p["bw"] if p else s["bw"] * 10.0,
        scope_bw=s["bw"],
        delay=p["delay"] if p and "delay" in p.figures else 0.0,
        rate=s["rate"],
        record=s["record"],
        bits=int(s["bits"]),
    )


def band(t: list[float], runs: list[tuple[list[float], list[float]]]) -> tuple[list[float], list[float]]:
    """The lowest and highest of the runs at each instant of t."""
    ys = np.array([np.interp(t, rt, ry) for rt, ry in runs])
    return ys.min(axis=0).tolist(), ys.max(axis=0).tolist()


def _clean(values: list[float]) -> list[float]:
    """The samples to six figures, as the page and the script are given them."""
    return [float(f"{v:.6g}") for v in values]


class Unfigured(Exception):
    """A trace has a sample that is not a number. `test` is the test that owns it, already
    marked not twinned with the reason: whoever was making it hands that back as it stands."""

    def __init__(self, test: dict) -> None:
        super().__init__(test["untwinned"])
        self.test = test


def figured(make: Callable[..., Any]) -> Callable[..., Any]:
    """A function that makes one test, so that a trace with a sample that is not a number ends
    it there: the test comes back not twinned, with no trace and nothing judged on one."""

    @functools.wraps(make)
    def made(*args: Any, **kwargs: Any) -> Any:
        try:
            return make(*args, **kwargs)
        except Unfigured as left:
            return left.test

    return made


def trace(
    test: dict,
    what: tuple[str, str, str],
    ideal: tuple[list[float], list[float]],
    bounds: tuple[list[float], list[float]],
    view: Chain,
    settled: float | None = None,
) -> dict[str, Any]:
    """The test's trace for the page and the script, kept as test["trace"] and returned: `what`
    is (quantity, unit, the band's source in words); the ideal (t, y) and its band (low, high at
    the ideal's instants), and the ideal as the chain `view` shows it. With `settled`, the share
    of the overshoot past it the scope hides, and the peaks.

    A sample that is not a number (the simulation ran away, or divided by nothing) is not drawn
    as nought and not judged as if it were measured: the test is marked not twinned, with the
    reason ahead of its settings, and Unfigured is raised for `figured` to hand it back. So no
    NaN reaches the plan's JSON."""
    quantity, unit, spread = what
    t, y = ideal
    if not all(math.isfinite(v) for values in (t, y, *bounds) for v in values):
        why = f"the simulation gave no figure for part of this trace ({quantity})"
        test["untwinned"], test["trace"] = why, None
        left = "run this test on the bench: nothing here says it passes or fails"
        test["setup"]["settings"] = [f"not twinned: {why}", left, *test["setup"]["settings"]]
        raise Unfigured(test)
    st, sy = seen(t, y, view)
    it, iy = thinned(t, y)
    lt, low = thinned(t, bounds[0])
    ht, high = thinned(t, bounds[1])
    out: dict[str, Any] = {
        "quantity": quantity, "unit": unit, "band_from": spread,
        "t": _clean(it), "ideal": _clean(iy), "scope_t": _clean(st), "scope": _clean(sy),
        "low_t": _clean(lt), "low": _clean(low), "high_t": _clean(ht), "high": _clean(high),
        "ideal_peak": float(max(y)), "scope_peak": float(max(sy)),
        "ideal_least": float(min(y)), "scope_least": float(min(sy)),
    }  # fmt: skip
    if settled is not None:
        out["hidden"] = float(hidden_share(y, sy, settled))
        out["hides"] = bool(out["hidden"] > HIDDEN)
    test["trace"] = out
    return out
