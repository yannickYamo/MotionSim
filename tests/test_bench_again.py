"""The pack's bench plan made again: the check says the rehearsal reproduces, with what the tests
came to, and never reads as the bench day passing where it does not."""

from __future__ import annotations

import json

from motionsim.designpack import bench_part


def _plan(words: dict[str, str]) -> dict:
    tests = [{"id": k} | ({"untwinned": "no event"} if w == "not twinned" else {}) for k, w in words.items()]
    return {"tests": tests, "fails": [{"test": k} for k, w in words.items() if w == "fails"]}


def _again(monkeypatch, kept: dict[str, str], now: dict[str, str]) -> tuple[str, str]:
    monkeypatch.setattr(bench_part, "planned", lambda request, ws: _plan(now))
    return bench_part.again({bench_part.REQUEST: "{}", bench_part.PLAN: json.dumps(_plan(kept))}, None)


def test_a_day_that_passes_and_comes_out_the_same_is_said_to_reproduce_with_its_counts(monkeypatch) -> None:
    words = {"a": "passes", "b": "passes", "c": "passes"}
    assert _again(monkeypatch, words, words) == (
        "pass",
        "the rehearsal reproduces: made again, each of its 3 tests has the verdict stored in the pack "
        "(3 pass, 0 fail, 0 not twinned)",
    )


def test_a_day_with_failures_that_reproduces_is_not_said_to_pass_the_bench(monkeypatch) -> None:
    words = {"a": "passes", "b": "fails", "c": "not twinned", "d": "not twinned"}
    level, said = _again(monkeypatch, words, words)
    assert level == "pass" and "(1 pass, 1 fail, 2 not twinned)" in said
    assert said.endswith("this holds the pack to itself and does not say the bench day passes: see bench/BENCH.md")
    for one in ({"a": "passes", "b": "fails"}, {"a": "passes", "b": "not twinned"}):
        assert "does not say the bench day passes" in _again(monkeypatch, one, one)[1]


def test_a_test_that_comes_out_otherwise_fails_the_check_by_name(monkeypatch) -> None:
    level, said = _again(monkeypatch, {"a": "passes", "b": "passes"}, {"a": "passes", "b": "not twinned"})
    assert (level, said) == ("fail", "b: passes in the pack, not twinned again")
    assert bench_part.again({}, None) == ("not run", "the pack holds no bench plan")
