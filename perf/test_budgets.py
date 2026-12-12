"""The engine's speed, held: each timed action within its budget, and never more
than a fifth slower than the baseline recorded on this machine. The budgets are for a running
server; the same actions asked of a process that has done nothing yet are timed for information.

Run on their own, one at a time, so that nothing else on the machine skews them:
    .venv/bin/python -m pytest perf -p no:xdist -p no:cacheprovider
Record this machine's baseline after a change that is meant to move the timings:
    .venv/bin/python -m pytest perf -p no:xdist -p no:cacheprovider --perf-record
"""

from __future__ import annotations

import json
import os
import resource
import subprocess
import sys
import time

import machine
import pytest
from bench import ACTIONS, HERE
from machine import tag

BASELINES = HERE / "baselines.json"
# Slower than the baseline by more than this is a regression, plus a floor for the shortest.
ALLOWANCE, FLOOR = 1.2, 0.05

# The budgets for the engine's part of each action, in seconds. The
# washing machine alone follows a whole programme, at full accuracy: its answer after a change
# has 2 s, and its load search, which runs behind a final headline, a ceiling of 20 s that
# catches a regression (D319).
BUDGETS = {
    **{name: 3.0 for name in ACTIONS if name.startswith("first answer")},
    **{name: 1.5 for name in ACTIONS if name.startswith("drive answer after a change")},
    "drive answer after a change, example": 2.0,
    "unit answer, cold": 5.0,
    "unit answer, asked again": 0.5,
    "unit, a part swapped": 2.0,
    # A unit with the sun follows a day and a year of it with the grid side's loops (D330).
    "unit with the sun, cold": 5.0,
    "unit with the sun, after a change": 2.0,
    # The stages' other ways come after the answer, each chart's place held meanwhile (D329).
    "unit, the stages' other ways": 3.0,
    # Each charted way judged as the whole unit, behind the charts, with its progress shown:
    # accepted at 25 to 33 s, held to a ceiling that catches a regression (D338).
    "unit, the stages' ways judged": 40.0,
    "unit, a stage's parts ranked": 2.0,
    "washing machine, load margin": 20.0,
    "washing machine, front end's parts ranked": 2.0,
}
# Not met yet: each is held strictly, so that the day one is met the mark has to go.
NOT_YET: dict[str, str] = {}


# Busier than this and a timing says too little of the engine to judge a budget by or to record:
# with four or five cores taken by other work the unit's swap took a tenth longer, and went over
# its budget or under it by chance. Counted in cores busy with other work over the timing
# itself: all the machine's processor time through it, less the timed process's own. (The
# one-minute load average also counts the timings themselves, and passes two within half a
# minute of this job on an idle machine; a look before and after misses a burst in between.)
# In the page's walk, 1 to 1.8 cores of other work took the unit's answer from 1.9 s to 3.3 s
# and its swap from 1.2 s to 2.1 s on this machine, whose fast cores are two: one core is the
# most that leaves a timing its own.
BUSY = 1.0
WINDOW = 0.5  # s: the look before a timing, so that a long one is not run for nothing


def _busy_seconds() -> float:
    """The processor time the whole machine has spent at work so far, s (Linux)."""
    with open("/proc/stat", encoding="ascii") as stat:
        fields = [int(x) for x in stat.readline().split()[1:]]
    return (sum(fields[:8]) - fields[3] - fields[4]) / os.sysconf("SC_CLK_TCK")


def _own_seconds() -> float:
    """The processor time of the processes this one has run and waited for, s."""
    spent = resource.getrusage(resource.RUSAGE_CHILDREN)
    return spent.ru_utime + spent.ru_stime


def other_work(run=lambda: (time.sleep(WINDOW), 0.0)) -> tuple[float, object]:
    """How many cores' worth of work other than `run`'s own the machine did while it ran, and
    what it returned. `run` gives its result and the processor time of work done for it by
    processes that are not this one's children (a server's worker processes), which is its own
    too. With nothing to run: over half a second."""
    busy, own, started = _busy_seconds(), _own_seconds(), time.perf_counter()
    out, elsewhere = run()
    lasted = time.perf_counter() - started
    others = (_busy_seconds() - busy) - (_own_seconds() - own) - elsewhere
    return max(others, 0.0) / lasted, out


def _not_measured(cores: float) -> None:
    pytest.skip(f"not measured: the machine is busy ({cores:.1f} cores at other work)")


def seconds(name: str, *more: str) -> float:
    return _bench(name, *more)[0]


def _bench(name: str, *more: str) -> tuple[float, float]:
    """An action's seconds, and the processor time its worker processes spent."""
    done = subprocess.run(
        [sys.executable, str(HERE / "bench.py"), name, *more], capture_output=True, text=True, timeout=600, check=False
    )
    assert done.returncode == 0, done.stderr[-2000:]
    said = json.loads(done.stdout.strip().splitlines()[-1])
    return float(said["seconds"]), float(said.get("workers", 0.0))


def timed(name: str, *more: str) -> float:
    """An action's seconds, taken on a quiet machine only: on a busy one it is not measured,
    never passed, failed or recorded."""
    before, _ = other_work()
    if before > BUSY:
        _not_measured(before)
    through, took = other_work(lambda: _bench(name, *more))
    if through > BUSY:
        _not_measured(through)
    return float(took)  # type: ignore[arg-type]


@pytest.fixture(scope="session")
def baselines() -> dict:
    return json.loads(BASELINES.read_text(encoding="utf-8")) if BASELINES.exists() else {}


@pytest.fixture(scope="session")
def measured(request, baselines):
    found: dict[str, float] = {}
    yield found
    if request.config.getoption("--perf-record") and found:
        baselines[tag()] = {**baselines.get(tag(), {}), **{k: round(v, 3) for k, v in found.items()}}
        BASELINES.write_text(json.dumps(baselines, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def _marked(name: str):
    why = NOT_YET.get(name)
    return pytest.param(name, marks=pytest.mark.xfail(reason=why, strict=True)) if why else name


@pytest.mark.parametrize("name", [_marked(n) for n in ACTIONS])
def test_within_the_budget_and_no_slower_than_before(name, baselines, measured) -> None:
    took = timed(name)
    measured[name] = took
    before = baselines.get(tag(), {}).get(name)
    # A baseline from another machine says nothing of this one: only this machine's is held.
    if before is not None:
        assert took <= before * ALLOWANCE + FLOOR, f"{name}: {took:.2f} s, the baseline is {before:.2f} s"
    assert took <= BUDGETS[name], f"{name}: {took:.2f} s, the budget is {BUDGETS[name]:g} s"


# Asked of a process that has done nothing yet, imports and all: what the first press after
# `motionsim serve` waits for. For information: recorded beside the baselines, held to nothing.
COLD = [name for name in ACTIONS if name.startswith("first answer")] + ["unit answer, cold"]


@pytest.mark.parametrize("name", COLD)
def test_a_process_that_has_done_nothing_is_timed_for_information(name, measured) -> None:
    measured[f"from nothing: {name}"] = timed(name, "--cold")


# Left where the machine puts it, for information: held to nothing, never a gate.
UNPINNED = ["drive answer after a change, example", "unit answer, cold"]


@pytest.mark.parametrize("name", UNPINNED)
def test_a_process_left_where_the_machine_puts_it_is_timed_for_information(name, measured, monkeypatch) -> None:
    monkeypatch.setenv(machine.UNPINNED, "1")
    measured[f"not held to the fast cores: {name}"] = timed(name)


def test_every_action_has_a_budget() -> None:
    assert set(BUDGETS) == set(ACTIONS) and set(NOT_YET) <= set(ACTIONS)
