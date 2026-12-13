"""The worker processes: where a motion's instants are solved changes nothing of what is
found. The same answers to the last bit with the processes and without, on every recorded
request; work done in place when there are none, or when they fail; none left running."""

from __future__ import annotations

import json
import operator
import os
import signal
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest
from test_transient import BASE, PMSM, device, steady

from motionsim import transient, workers
from motionsim.load import Load, Profile, Segment
from motionsim.service import remembered
from motionsim.service.routes import dispatch
from motionsim.service.workspace import Workspace
from motionsim.transient import Heatsink, Standing, Travel

REQUESTS = Path(__file__).parent.parent / "perf" / "requests"
ROUTE = {
    "cycle": "/api/cycle",
    "path": "/api/path",
    "front-end": "/api/front-end",
    "front-end_parts": "/api/front-end/parts",
    "load-proposal_stream": "/api/load-proposal",
    "unit": "/api/unit",
    "unit_parts": "/api/unit/parts",
}
# Requests that follow a motion of hundreds of instants: the processes must have solved them,
# or the comparison below compares the same thing twice.
FOLLOWED = ("example--cycle", "example--load-proposal_stream")
NAMES = sorted(f.stem for f in REQUESTS.glob("*.json"))


@pytest.fixture
def pool():
    assert workers.start(2) == 2
    yield
    workers.stop()


def answered(name: str, folder: Path) -> str:
    remembered.forget()
    status, answer = dispatch(
        ROUTE[name.split("--")[1]], json.loads((REQUESTS / f"{name}.json").read_text()), Workspace(folder)
    )
    return json.dumps([status, answer], sort_keys=True, default=str)


def test_every_kind_of_recorded_request_is_compared() -> None:
    assert len(NAMES) == 21 and {name.split("--")[1] for name in NAMES} == set(ROUTE)


# The load search is the one long case: two whole searches, one with the processes and one
# without. It is given the time a busy machine takes over both; no figure is judged by it.
@pytest.mark.timeout(900)
@pytest.mark.parametrize("name", NAMES)
def test_a_recorded_request_is_answered_the_same_to_the_last_bit_with_the_processes(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    handed: list[int] = []
    each = workers.each

    def counted(work, shared, items, between=None):
        found = each(work, shared, items, between)
        if found is not None:
            handed.append(len(items))
        return found

    monkeypatch.setattr(workers, "each", counted)
    taken = transient._Follower.taken
    assert workers.start(2) == 2
    try:
        pooled = answered(name, tmp_path)
    finally:
        workers.stop()
    solved_there, used = sum(handed), transient._Follower.taken - taken
    alone = answered(name, tmp_path)
    assert (sum(handed), transient._Follower.taken - taken) == (solved_there, used), "the second is worked out in place"
    assert pooled == alone
    if name in FOLLOWED:
        # What the processes found is what the answer was made of: every instant they solved
        # was taken, or nothing was compared.
        assert solved_there > 100 and used == solved_there


def test_with_no_processes_the_work_is_left_to_the_caller() -> None:
    assert workers.count() == 0
    assert workers.each(operator.add, workers.Shared.of(10), list(range(40))) is None


def test_the_processes_give_each_piece_in_the_order_asked(pool) -> None:
    items = list(range(41))
    assert workers.each(operator.add, workers.Shared.of(10), items) == [10 + k for k in items]
    assert workers.each(operator.add, workers.Shared.of(-1), items) == [k - 1 for k in items]  # another job


def test_one_piece_aside_is_done_on_a_process_or_in_place(pool) -> None:
    import os

    assert workers.aside(operator.add, 2, 3)() == 5
    assert workers.aside(os.getpid)() != os.getpid()  # done elsewhere while the caller went on


def test_pieces_are_not_queued_behind_work_begun_aside_which_holds_the_processes(pool) -> None:
    items, add = list(range(8)), workers.Shared.of(1)
    held = [workers.aside(time.sleep, 0.5) for _ in range(2)]
    assert workers.each(operator.add, add, items) is None  # left to the caller, not waited for
    for done in held:
        done()
    deadline = time.perf_counter() + 5.0
    while workers.each(operator.add, add, items) is None and time.perf_counter() < deadline:
        time.sleep(0.01)  # the processes are let go a moment after their work is read
    assert workers.each(operator.add, add, items) == list(range(1, 9))


def test_one_piece_aside_with_no_processes_is_done_in_place() -> None:
    assert workers.count() == 0
    assert workers.aside(operator.add, 2, 3)() == 5


def test_a_few_pieces_are_not_worth_a_process(pool) -> None:
    assert workers.each(operator.add, workers.Shared.of(10), list(range(2 * workers.LEAST_EACH - 1))) is None


def test_a_piece_that_fails_there_is_left_to_the_caller_and_the_processes_stay(pool) -> None:
    assert workers.each(operator.truediv, workers.Shared.of(1.0), [1.0] * 20 + [0.0]) is None
    assert workers.count() == 2
    assert workers.each(operator.add, workers.Shared.of(1), list(range(20))) == list(range(1, 21))


def test_processes_that_die_are_not_asked_again_and_the_motion_is_still_followed(
    pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    load = Load(constant_torque=4.0, inertia=0.01)
    profile = Profile(segments=[Segment(duration=2.0, speed_start=100, speed_end=1500)])
    handed: list[int] = []
    each = workers.each
    monkeypatch.setattr(workers, "each", lambda *asked: handed.append(len(asked[2])) or each(*asked))
    taken = transient._Follower.taken
    _, with_them = transient.follow(device(), PMSM, BASE, transient.Travel(load, profile, per_segment=40))
    assert handed == [40] and transient._Follower.taken - taken == 40
    for pid in list(workers._pool._processes):  # type: ignore[union-attr]
        os.kill(pid, signal.SIGKILL)
    _, after = transient.follow(device(), PMSM, BASE, transient.Travel(load, profile, per_segment=40))
    assert handed == [40, 40] and workers.count() == 0
    _, alone = transient.follow(device(), PMSM, BASE, transient.Travel(load, profile, per_segment=40))
    assert handed == [40, 40], "nothing is asked of processes that died"
    assert alone.tj.tobytes() == with_them.tj.tobytes()
    assert after.tj.tobytes() == with_them.tj.tobytes()


def test_stopping_leaves_no_process_running() -> None:
    assert workers.start(2) == 2
    assert workers.ready(60.0)
    assert workers.each(operator.add, workers.Shared.of(1), list(range(20))) is not None
    processes = list(workers._pool._processes.values())  # type: ignore[union-attr]
    assert len(processes) >= 1
    workers.stop()
    assert workers.count() == 0 and not any(p.is_alive() for p in processes)
    workers.stop()  # and stopping twice is nothing


def test_how_many_processes_a_server_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MOTIONSIM_WORKERS", raising=False)
    for cores, most in ((1, 0), (2, 0), (3, 0), (4, 2), (6, 4), (64, 4)):
        monkeypatch.setattr(workers, "_cores", lambda cores=cores: cores)
        assert workers.usual() == most
    monkeypatch.setenv("MOTIONSIM_WORKERS", "0")
    assert workers.usual() == 0 and workers.start() == 0 and workers.count() == 0
    monkeypatch.setenv("MOTIONSIM_WORKERS", "3")
    assert workers.usual() == 3
    # One process only moves the work somewhere else: it is none.
    monkeypatch.setenv("MOTIONSIM_WORKERS", "1")
    assert workers.usual() == 0 and workers.start() == 0 and workers.start(1) == 0


def test_an_instant_solved_ahead_is_taken_only_by_the_instant_that_asks_exactly_the_same() -> None:
    """Two instants a rounding apart share a key, and the first to be reached is the one
    solved. One solved ahead for the other's torque is not taken for it: the answer never
    depends on what was looked ahead at."""
    samples = transient.sample(Load(constant_torque=4.0), steady(1500, 2.0), 12)
    s = samples[len(samples) // 2]
    near = replace(s, motor_torque=s.motor_torque * (1 + 1e-13))
    follower = transient._Follower(device(), PMSM, BASE, None, None, False)
    ask, other = follower._ask(s, BASE.t_sink), follower._ask(near, BASE.t_sink)
    assert ask.key == other.key and ask != other
    theirs = (None, "solved for the other instant")
    follower.found[ask.key] = (other, theirs)
    assert follower.solved(s, BASE.t_sink)[0].point is not None
    follower.cache.clear()
    follower.found[ask.key] = (ask, theirs)
    assert follower.solved(s, BASE.t_sink)[0].problem == theirs[1]
    # A torque of nought and of minus nought are two asks, though they compare equal.
    nought, minus = replace(ask, torque=0.0), replace(ask, torque=-0.0)
    assert nought == minus and nought.exactly() != minus.exactly()


def test_a_heatsink_that_is_followed_hands_nothing_over_and_cooled_to_air_gives_the_same(
    pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    load = Load(constant_torque=4.0, inertia=0.01)
    travel = Travel(load, Profile(segments=[Segment(duration=2.0, speed_start=100, speed_end=1500)]), per_segment=40)
    handed: list[int] = []
    each = workers.each
    monkeypatch.setattr(workers, "each", lambda *asked: handed.append(len(asked[2])) or each(*asked))
    sink = Standing(Heatsink(rth=0.5, capacity=40.0, t_ambient=40.0))
    _, followed = transient.follow(device(), PMSM, BASE, travel, sink)
    assert handed == []  # what an instant asks moves with the heatsink: nothing is looked ahead at
    in_air = replace(BASE, t_sink=40.0, rth_sink=0.5)
    _, pooled = transient.follow(device(), PMSM, in_air, travel)
    assert handed and all(n == 40 for n in handed)  # each pass on the temperature it settles at
    workers.stop()
    _, alone = transient.follow(device(), PMSM, in_air, travel)
    assert pooled.tj.tobytes() == alone.tj.tobytes() and pooled.t_sink.tobytes() == alone.t_sink.tobytes()
    _, cold = transient.follow(device(), PMSM, BASE, travel, sink)
    assert cold.tj.tobytes() == followed.tj.tobytes()


def test_a_caller_told_to_stop_while_it_waits_stops_at_once_and_takes_its_work_back(pool) -> None:
    class Stop(BaseException):
        pass

    looks: list[float] = []

    def between() -> None:
        looks.append(time.perf_counter())
        raise Stop

    began = time.perf_counter()
    with pytest.raises(Stop):
        # 800 pieces of 5 ms are two seconds on two processes, handed over 32 at a time.
        workers.each(_slept, workers.Shared.of(0.005), list(range(800)), between)
    assert looks and looks[0] - began < 0.5  # a look, not the whole of the work
    # What was not begun was taken back: the processes are free again once the few handfuls
    # already with them are through, not after the two seconds.
    again = time.perf_counter()
    assert workers.each(operator.add, workers.Shared.of(1), list(range(8))) == list(range(1, 9))
    # Timed where a process is made by forking: one made afresh takes its own second to start.
    if sys.platform == "linux":
        assert time.perf_counter() - again < 1.2


def _slept(seconds: float, item: int) -> int:
    time.sleep(seconds)
    return item


SERVER = """
import sys, time
from motionsim import workers
with workers.running(2):
    workers.ready(60.0)
    print(*workers._pool._processes, flush=True)
    time.sleep(120)
"""


@pytest.mark.parametrize("how", [signal.SIGTERM, signal.SIGKILL])
def test_a_server_that_is_ended_or_killed_leaves_no_process_behind(how: signal.Signals) -> None:
    with subprocess.Popen([sys.executable, "-c", SERVER], stdout=subprocess.PIPE, text=True) as server:
        assert server.stdout is not None
        pids = [int(pid) for pid in server.stdout.readline().split()]
        assert len(pids) == 2
        server.send_signal(how)
        server.wait(30)
        left = pids
        for _ in range(100):  # ten seconds at most; a worker goes within one look
            left = [pid for pid in left if _alive(pid)]
            if not left:
                break
            time.sleep(0.1)
        assert not left


def _alive(pid: int) -> bool:
    try:
        status = Path(f"/proc/{pid}/stat").read_text(encoding="ascii").rsplit(")", 1)[1].split()[0]
    except OSError:
        return False
    return status != "Z"
