"""The unit's answer given a step at a time: its key figures first, as each is found, never with a
level or a verdict word (D270), each the figure the whole answer then gives; then the whole
answer, the same as asked at once. Asked again, it is given at once, with no steps."""

from __future__ import annotations

import json

import pytest

from motionsim import page
from motionsim.service import remembered, routes

VERDICT_WORDS = ("pass", "fail", "caution", "undecided", "level", "outcome", "not held")


@pytest.fixture()
def workspace(tmp_path) -> page.Workspace:
    return page.Workspace(tmp_path)


def test_the_key_figures_come_first_without_a_verdict_and_are_the_answers_own(workspace) -> None:
    lines = list(routes.stream("/api/unit", {}, workspace))
    steps, final = [x["probe"] for x in lines[:-1]], lines[-1]
    assert final["status"] == 200 and len(steps) == 2
    said = json.dumps(steps)
    assert not any(word in said for word in VERDICT_WORDS)
    figures = final["body"]["figures"]
    for step in steps:
        for name, value in step["figures"].items():
            assert figures[name] == value, name
    assert "held_kw" in steps[-1]["figures"]


def test_the_streamed_answer_is_the_one_asked_at_once_and_asked_again_comes_with_no_steps(workspace) -> None:
    streamed = list(routes.stream("/api/unit", {}, workspace))[-1]["body"]
    remembered.forget()
    status, plain = routes.dispatch("/api/unit", {}, workspace)
    assert status == 200 and plain == streamed
    again = list(routes.stream("/api/unit", {}, workspace))
    assert len(again) == 1 and again[0]["body"] == streamed  # the plain ask kept it


def test_a_unit_given_as_null_is_streamed_as_itself(workspace) -> None:
    usual = list(routes.stream("/api/unit", {}, workspace))[-1]["body"]
    without = list(routes.stream("/api/unit", {"boost": None}, workspace))
    assert len(without) > 1 and without[-1]["body"] != usual
