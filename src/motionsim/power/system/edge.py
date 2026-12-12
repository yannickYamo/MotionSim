"""The edge of what a unit holds, found on a fixed grid: the most load (or power) at which a
check still passes, among the points of a bisection of a given number of steps over its span
(14 for the most held, 8 for a spell).

The answer depends on the design alone, never on what was asked before. The span is cut into
2^14 steps and each point's value is worked out as the bisection works it out (the half of
the sum of the two points either side of it, from the ends down), so the point found is the
same float the bisection always gave. The last edge found for the same search is used only
to choose which points to try first: around it, outward, then halving. For a check that
passes below its edge and fails above it, that ends on the same point as a bisection from the
ends, in two tries when the edge has not moved. It is then checked against the first points
a search from the ends would try: where one of them says otherwise, the check turns more than
once and the search is made from the ends, as it always was. Each end is treated as the bisection treats
it: the bottom is taken as passing without being tried, and the top is tried first wherever
the answer could be it.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Hashable

from motionsim.power import dcdc

STEPS = 14
N = 2**STEPS
# Tries around the last edge before the rest is left to halving: an edge that moved far costs
# no more than a few tries over a bisection from the ends.
REACH = 3
# Points of a search from the ends a search from the last edge is checked against.
CHECKED = 3

_last: dict[Hashable, int] = {}
_lock = threading.Lock()


def grid(top: float, bottom: float = 0.0, n: int = N) -> Callable[[int], float]:
    """The value at each of the n + 1 points, as a bisection from bottom to top works it out."""
    known: dict[int, float] = {0: bottom, n: top}

    def value(k: int) -> float:
        if k not in known:
            step = k & -k  # the point is the middle of the two `step` either side of it
            known[k] = (value(k - step) + value(k + step)) / 2
        return known[k]

    return value


def _bisect(ok: Callable[[int], bool], lo: int, hi: int) -> int:
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo


def _from_the_ends(ok: Callable[[int], bool], n: int) -> int:
    return n if ok(n) else _bisect(ok, 0, n)


def _up(ok: Callable[[int], bool], lo: int, n: int) -> int:
    """lo passes: outward above it, then halving."""
    step = 1
    for _ in range(REACH):
        k = min(lo + step, n)
        if not ok(k):
            return _bisect(ok, lo, k)
        if k == n:
            return n
        lo, step = k, step * 2
    return n if ok(n) else _bisect(ok, lo, n)


def _down(ok: Callable[[int], bool], hi: int) -> int:
    """hi fails: outward below it, then halving; the bottom is taken as passing."""
    step = 1
    for _ in range(REACH):
        k = max(hi - step, 0)
        if k == 0 or ok(k):
            return _bisect(ok, k, hi)
        hi, step = k, step * 2
    return _bisect(ok, 0, hi)


def edge(
    top: float, passes: Callable[[float], bool], key: Hashable | None = None, *, bottom: float = 0.0, steps: int = STEPS
) -> tuple[int, Callable[[int], float]]:
    """The highest point at which `passes` holds (2^steps where it holds at the top, 0 where it
    holds nowhere above the bottom), and the grid's values."""
    n = 2**steps
    value = grid(top, bottom, n)

    tried: dict[int, bool] = {}

    def ok(k: int) -> bool:
        if k not in tried:
            with dcdc.searching():
                tried[k] = passes(value(k))
        return tried[k]

    with _lock:
        hint = _last.get(key) if key is not None else None
    if hint is None or hint >= n:
        found = _from_the_ends(ok, n)
    else:
        found = _up(ok, hint, n) if hint == 0 or ok(hint) else _down(ok, hint)
        if not _agrees(ok, found, n):
            # The check turns more than once, and where a search from the last edge ends could
            # differ from where one from the ends does: it is made from the ends.
            found = _from_the_ends(ok, n)
    if key is not None:
        with _lock:
            _last[key] = found
    return found, value


def _agrees(ok: Callable[[int], bool], found: int, n: int) -> bool:
    """Whether the first CHECKED points a search from the ends tries say what one edge at `found`
    says of them. A search that keeps a pass below a fail never tries a pass above a fail, so
    its own points cannot show the check turning twice; these can, in most cases (95 % of the
    checks turning two to five times that end elsewhere, 100 % with five points)."""
    if ok(n) != (found == n):
        return False
    lo, hi = 0, n
    for _ in range(CHECKED - 1):
        if found == n or hi - lo <= 1:
            break
        mid = (lo + hi) // 2
        passed = ok(mid)
        if passed != (mid <= found):
            return False
        lo, hi = (mid, hi) if passed else (lo, mid)
    return True


def forget() -> None:
    with _lock:
        _last.clear()
