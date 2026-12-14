"""The bench in the twin: the equipment the design is brought up on, the procedure in order
for every stage with each test's predicted trace (as the scope will show it), its band, its
stops, its firmware mode and its envelope, and the run as a script.

"The first bench day passes, because the twin already failed what would have failed there":
every test is held against the equipment before the bench is reached, and a failure carries
its figure and its fix.
"""

from __future__ import annotations

from typing import Any

from motionsim.bench.equipment import Item, edited, item_out

__all__ = ["Item", "answer", "edited", "item_out"]


def _lead(tests: list[dict], fails: list[dict]) -> str:
    """The plan in one sentence: how many tests were twinned, how many of all would fail on this
    equipment and the first of them, and how many could not be twinned. A test not twinned is
    never counted among those that pass: nothing was simulated for it."""
    failing = sorted({f["test"] for f in fails}, key=[t["id"] for t in tests].index)
    ran = [t for t in tests if not t.get("untwinned")]
    left = len(tests) - len(ran)
    rest = f" {left} could not be twinned: its row says why." if left else ""
    head = f"The rehearsal ran the bench day's {len(ran)} tests on this bench"
    if not failing:
        return f"{head}: every one passes on its equipment.{rest}"
    first = next(t for t in tests if t["id"] == failing[0])
    title = first["title"][0].lower() + first["title"][1:]
    return f"{head}: {len(failing)} would fail there, first {title}. Each failure carries its figure and its fix.{rest}"


def answer(items: list[Item], tests: list[dict]) -> dict[str, Any]:
    """The plan as the route gives it: the equipment, the tests in order, every failure."""
    fails = [f for t in tests for f in t["fails"]]
    return {
        "equipment": [item_out(it) for it in items],
        "tests": tests,
        "fails": fails,
        "lead": _lead(tests, fails),
        "note": "Each trace is the twin's, taken through the probe and the scope as they are set here (their "
        "bandwidths, the delay left after deskew, the sample rate and the bits). A band is the run at the corners "
        "of the stated tolerances; it is not measured. The stops are the bench's: the script checks those it can "
        "read between steps.",
    }
