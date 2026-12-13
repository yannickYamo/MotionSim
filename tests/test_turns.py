"""An answer goes first on one server, and a search asked beside it waits: paused and gone on,
it finds what it would have found alone, and it stops once nobody reads it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from motionsim import page, transient
from motionsim.design.setup_file import starting_setup
from motionsim.service import remembered, turns
from motionsim.service.routes import dispatch, stream

SEARCH = "/api/load-proposal"
REQUESTS = Path(__file__).parent.parent / "perf" / "requests"


@pytest.fixture
def ws(tmp_path):
    remembered.forget()
    return page.Workspace(tmp_path)


def design(device: str, ws) -> dict:
    s = starting_setup(device, ws)
    return {
        "motor": s["motor"],
        "conditions": s["conditions"],
        "device": device,
        "supply": s["supply"],
        "application": s["load_kind"],
    }


def said(lines) -> list[dict]:
    return list(lines)


class Answers:
    """Answers asked beside a search, driven from the test with no thread and no clock: one is
    asked (`ask`), and it is given at the search's second look at whether it is still wanted.
    The first look finds it being worked out, so the search waits one whole look before it."""

    def __init__(self, monkeypatch) -> None:
        # Each wait of the search from an answer asked to its being given: whether it was given.
        self.waited: list[bool] = []
        self._asked = False
        self._stood = 0  # waits in a row that ended with nothing given
        self.given = 0
        self._looks = 0
        monkeypatch.setattr(turns, "BREATH", 0.0)
        monkeypatch.setattr(turns, "LOOK", 0.0)  # a look at every instant, a wait that returns at once
        wait_for = turns._turn.wait_for

        def watched(predicate, timeout=None):
            given = wait_for(predicate, timeout)
            self._stood = 0 if given else self._stood + 1
            assert self._stood < 5, "a wait that nothing ends"
            if self._asked:
                self.waited.append(given)
                self._asked = not given
            return given

        monkeypatch.setattr(turns._turn, "wait_for", watched)

    def ask(self) -> None:
        with turns._turn:
            turns._answers += 1
        self._looks = 0
        self._asked = True

    def look(self) -> bool:
        """The search's `gone`: never gone; the answer in hand is given at the second look."""
        if turns._answers:
            self._looks += 1
            if self._looks == 2:
                with turns._turn:
                    turns._answers -= 1
                    turns._turn.notify_all()
                self.given += 1
        return False


def test_a_search_paused_for_answers_and_gone_on_proposes_what_it_does_alone(ws, monkeypatch) -> None:
    data = design("example-gan", ws)
    alone = said(stream(SEARCH, data, ws))
    remembered.forget()

    # An answer is asked for at every twenty-fifth instant the search reaches: the search
    # stands still each time until it is given, and goes on.
    answers = Answers(monkeypatch)
    instants = 0
    give_way = turns.give_way

    def interrupted() -> None:
        nonlocal instants
        instants += 1
        if instants % 25 == 0:
            answers.ask()
        give_way()
        assert turns._answers == 0, "the search went on while an answer was being worked out"

    monkeypatch.setattr(turns, "give_way", interrupted)
    paused = said(stream(SEARCH, data, ws, answers.look))
    assert answers.given == instants // 25 > 5
    # Each time: one wait that ended with the answer still worked out, then one that it ended.
    assert answers.waited == [False, True] * answers.given
    assert paused == alone
    assert paused[-1]["status"] == 200


def test_a_search_waits_while_an_answer_is_worked_out_and_not_otherwise(monkeypatch) -> None:
    answers = Answers(monkeypatch)
    with turns.waiting(answers.look):
        turns.give_way()
        assert answers.waited == [], "a search waited with no answer being worked out"
        answers.ask()
        turns.give_way()
        assert answers.waited == [False, True] and answers.given == 1
        turns.give_way()
        assert len(answers.waited) == 2, "the search waited again after the answer was given"


def test_an_answer_itself_never_waits(monkeypatch) -> None:
    # What is not a waiting search asks nothing between instants and is held by nobody.
    assert transient.BETWEEN.get() is None
    answers = Answers(monkeypatch)
    with turns.answering():
        turns.give_way()
    assert answers.waited == [] and turns._answers == 0


def test_a_search_nobody_reads_stops_within_its_step_and_says_nothing_more(ws, monkeypatch) -> None:
    data = design("example-gan", ws)
    whole = said(stream(SEARCH, data, ws))
    remembered.forget()
    monkeypatch.setattr(turns, "LOOK", 0.0)  # it looks at every instant, so the count below is exact
    read: list[dict] = []
    gone = {"yes": False, "instants": 0}

    def left() -> bool:
        gone["instants"] += gone["yes"]
        return gone["yes"]

    lines = stream(SEARCH, data, ws, left)
    read.append(next(lines))
    gone["yes"] = True  # the page went away after the first step
    read.extend(lines)
    assert read == whole[:1], "a search nobody reads went on, or said something more"
    assert gone["instants"] == 1, "the search followed on after it was told nobody reads it"
    # Nothing was kept of it: asked again, it is worked out and given whole.
    assert said(stream(SEARCH, data, ws)) == whole


def test_a_search_waits_for_an_answer_asked_through_the_routes(ws, monkeypatch) -> None:
    data = design("example-gan", ws)
    seen: list[int] = []
    run = dispatch.__globals__["run"]

    def watched(route, request, workspace):
        seen.append(turns._answers)
        return run(route, request, workspace)

    monkeypatch.setitem(dispatch.__globals__, "run", watched)
    status, _ = dispatch("/api/setup", {}, ws)
    assert status == 200 and seen == [1] and turns._answers == 0
    assert said(stream(SEARCH, data, ws))[-1]["status"] == 200 and turns._answers == 0


def test_an_answer_nobody_waits_for_is_left_where_its_motion_was(ws) -> None:
    request = json.loads((REQUESTS / "example-gan--cycle.json").read_text(encoding="utf-8"))
    whole = dispatch("/api/cycle", request, ws)
    assert whole[0] == 200
    remembered.forget()
    asked = {"times": 0}

    def gone() -> bool:
        asked["times"] += 1
        return asked["times"] > 1  # there at the first look, gone at the next

    with pytest.raises(turns.Stopped):
        dispatch("/api/cycle", request, ws, gone)
    assert asked["times"] == 2  # left at the look that found nobody
    assert turns._answers == 0, "an answer left is still counted as being worked out"
    # Nothing of it was kept: asked again by somebody who waits, it is worked out and given.
    assert dispatch("/api/cycle", request, ws, lambda: False) == whole


def test_what_is_asked_beside_an_answer_is_not_begun_until_the_answer_is_given(monkeypatch) -> None:
    answers = Answers(monkeypatch)
    answers.ask()
    begun = []
    with turns.beside(answers.look):
        begun.append(turns._answers)
    # It stood until the answer was given (at its second look), and began with none.
    assert answers.given == 1 and begun == [0]
    # With no answer being worked out it is begun at once, and counts as no answer itself.
    with turns.beside(answers.look):
        assert turns._answers == 0
    assert answers.given == 1


def test_what_is_asked_beside_an_answer_stops_where_nobody_reads_it(monkeypatch) -> None:
    answers = Answers(monkeypatch)
    answers.ask()
    try:
        with pytest.raises(turns.Stopped), turns.beside(lambda: True):
            raise AssertionError("begun for nobody")
    finally:
        with turns._turn:
            turns._answers -= 1


def test_the_routes_read_beside_an_answer_wait_and_the_answers_do_not(ws, monkeypatch) -> None:
    from motionsim.service import routes

    turned: list[str] = []
    for name in ("beside", "answering"):
        real = getattr(turns, name)
        monkeypatch.setattr(turns, name, lambda gone=None, name=name, real=real: (turned.append(name), real(gone))[1])
    request = json.loads((REQUESTS / "example-gan--cycle.json").read_text(encoding="utf-8"))
    assert dispatch("/api/cycle", request, ws)[0] == 200
    assert (
        dispatch("/api/path", json.loads((REQUESTS / "example-gan--path.json").read_text(encoding="utf-8")), ws)[0]
        == 200
    )
    assert dispatch("/api/capability", request, ws)[0] == 200
    assert turned == ["answering", "answering", "beside"]
    # Every address read beside an answer is one the routes answer at.
    assert set(routes.ROUTES) >= routes.BESIDE
    # The bench day is one of them: it keeps no search standing while it is rehearsed.
    assert "/api/bench/plan" in routes.BESIDE


def test_an_answer_asked_a_moment_after_is_stood_for(monkeypatch) -> None:
    # No clock: the breath is a wait on the turn, here made to see an answer asked during it.
    monkeypatch.setattr(turns, "LOOK", 0.0)
    waits: list[float | None] = []
    wait_for = turns._turn.wait_for

    def watched(predicate, timeout=None):
        waits.append(timeout)
        if len(waits) == 1:
            turns._answers += 1  # asked while the breath passes
        if len(waits) == 3:
            turns._answers -= 1  # and given two looks later
        return wait_for(predicate, timeout)

    monkeypatch.setattr(turns._turn, "wait_for", watched)
    with turns.beside():
        assert turns._answers == 0
    assert waits == [turns.BREATH, 0.0, 0.0]
