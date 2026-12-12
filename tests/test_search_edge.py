"""The edge of what a unit holds is found on a fixed grid and depends on the design alone: a
search from the ends, one started next to the last edge, one started at the far end, and a part
swapped and swapped back all end on the same point, the float the bisection always gave."""

from __future__ import annotations

import ast
import random
import tempfile
from pathlib import Path

import pytest

from motionsim.power import system
from motionsim.power.system import edge, spells
from motionsim.service.unit import unit_of
from motionsim.service.workspace import Workspace


def _bisection(top: float, passes) -> float:
    """The search as it was written before the grid: 14 halvings from 0 and top."""
    if passes(top):
        return top
    low, high = 0.0, top
    for _ in range(14):
        middle = (low + high) / 2
        low, high = (middle, high) if passes(middle) else (low, middle)
    return low


@pytest.mark.parametrize("seed", range(6))
def test_wherever_it_starts_it_ends_on_the_point_the_bisection_gave(seed) -> None:
    rnd = random.Random(seed)
    top = rnd.uniform(1e3, 5e4)
    for line in (rnd.uniform(-0.1, 1.1) * top for _ in range(12)):
        passes = lambda p, line=line: p <= line
        want = _bisection(top, passes)
        for hint in (None, 0, 1, edge.N // 2, edge.N - 1, edge.N, rnd.randrange(edge.N)):
            edge.forget()
            if hint is not None:
                edge._last["k"] = hint
            k, value = edge.edge(top, passes, "k")
            assert value(k) == want  # the same float, not a close one


def test_an_edge_that_has_not_moved_takes_two_tries_and_the_check() -> None:
    tries = []

    def passes(p: float) -> bool:
        tries.append(p)
        return p <= 1234.5

    edge.edge(1e4, passes, "same")
    cold = len(tries)
    tries.clear()
    edge.edge(1e4, passes, "same")
    # Two around the edge, and the first points of a search from the ends it is checked against.
    assert len(tries) <= 2 + edge.CHECKED < cold


def test_a_check_that_turns_twice_is_searched_from_the_ends_whatever_was_asked_before() -> None:
    """Passing up to 100 and again from 9000 to 9100: from the ends the search ends at 100, and a
    search started at 9100, which by itself would end there, is found out and made again."""
    n, top = edge.N, float(edge.N)  # the grid's points are then the whole numbers themselves

    def passes(p: float) -> bool:
        return p <= 100 or 9000 <= p <= 9100

    edge.forget()
    cold, _ = edge.edge(top, passes, "twice")
    assert cold == 100
    edge._last["twice"] = 9100
    assert edge.edge(top, passes, "twice")[0] == cold
    assert n > 9100


@pytest.fixture(scope="module")
def units():
    ws = Workspace(Path(tempfile.mkdtemp()))
    usual, _ = unit_of({}, ws)
    other, _ = unit_of({"aux": {"device_low": "example-mosfet-80v"}}, ws)
    return usual, other


def test_the_most_load_held_is_the_same_cold_from_far_and_after_a_swap_and_back(units) -> None:
    usual, other = units
    case = system.Case(0.9, 0.2, -10.0, 45.0)
    edge.forget()
    cold = system.held(usual, case)
    for hint in (1, edge.N - 1):
        for key in list(edge._last):
            edge._last[key] = hint
        assert system.held(usual, case) == cold
    system.held(other, case)
    assert system.held(usual, case) == cold


VARIANTS = {
    "usual": {},
    "no boost, 230 V": {"boost": None, "output": {"v_ll": 230, "rated_kva": 80}},
    "a GaN 12 V supply": {"aux": {"device": "example-gan"}},
}


def _once(verdicts: list[bool]) -> bool:
    return verdicts == sorted(verdicts, reverse=True)  # every pass before every fail


CASE = system.Case(0.9, 0.2, -10.0, 45.0)


def _loads(unit, low: float = 0.0) -> list[float]:
    """Across the span a search goes over, and close around where it ends."""
    top = 3.0 * unit.rated_va * 0.9
    held, _ = system.held(unit, CASE)
    near = [held * (1 + d) for d in (-0.02, -0.005, 0.005, 0.02)]
    return sorted(p for p in [low + (top - low) * k / 24 for k in range(1, 25)] + near if p > low)


def _held(unit) -> list[bool]:
    return [system.run(unit, p, CASE).first is None for p in _loads(unit)]


def _plugged(unit) -> list[bool]:
    ac = system.charge_ac(unit, 25.0, 30.0)
    if ac is None or ac.p_pack <= 0:
        return []
    ran = [system.run(unit, p, system.Case(0.9, 0.5, 25.0, 30.0)) for p in _loads(unit)]
    return [r.first is None and r.p_pack <= ac.p_pack for r in ran]


def _spell(unit) -> list[bool]:
    most, _ = system.held(unit, CASE)
    before = system.run(unit, min(unit.rated_va * 0.9, most), CASE)
    verdicts = []
    for seconds in spells.SPELLS[:-1]:
        ran = [system.run(unit, p, CASE) for p in _loads(unit, low=most)]
        verdicts.append([spells._spell(unit, before, r, seconds, spells.SINK_TAU) is None for r in ran])
    return verdicts


# Every search that finds its edge on the grid, by the name it is kept under, and the scan of its
# check. A search added without one fails the test below it.
SCANS = {"held": _held, "plugged": _plugged, "spell": _spell}


def test_every_search_on_the_grid_has_its_check_scanned() -> None:
    """A new search on the grid comes with a scan of its check across its span, in the same
    change: one that turned more than once would be searched from the ends only, and recorded."""
    root = Path(__file__).parent.parent / "src" / "motionsim"
    named = set()
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", None)) == "edge":
                key = node.args[2] if len(node.args) > 2 else None
                assert isinstance(key, ast.Tuple), f"{path.name}: a search on the grid is kept under a named key"
                named.add(key.elts[0].value)  # type: ignore[attr-defined]
    assert named == set(SCANS)


@pytest.mark.parametrize("search", SCANS)
@pytest.mark.parametrize("variant", VARIANTS)
def test_each_check_a_search_finds_the_edge_of_passes_below_it_and_fails_above_it(variant, search) -> None:
    """What lets a search start anywhere and end on the same point: each check turns once, from
    passing to failing, as the load rises (tried across the span and around the edge)."""
    unit, _ = unit_of(VARIANTS[variant], Workspace(Path(tempfile.mkdtemp())))
    found = SCANS[search](unit)
    for verdicts in found if found and isinstance(found[0], list) else [found]:
        assert _once(verdicts)
