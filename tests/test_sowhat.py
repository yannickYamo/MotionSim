"""Each block's "so what": every application has its blocks, every figure a sentence names is a
slot the page fills and every fact one it tells, the voice holds, and the page's test reads the
text as it is served."""

from __future__ import annotations

import itertools
import json
import re
from pathlib import Path

import pytest

from motionsim.service import presets
from motionsim.service.practice import PRACTICE
from motionsim.service.sowhat import DRIVES, FACTS, SLOTS, SO_WHAT, said, slots_of
from motionsim.service.unit.defaults import APPLICATIONS

FIXTURE = Path(__file__).parent.parent / "web" / "tests" / "fixtures" / "sowhat.json"
BLOCKS = [(app, name, block) for app, blocks in SO_WHAT.items() for name, block in blocks.items()]
LINES = [(app, name, line) for app, name, block in BLOCKS for line in block.lines]


def test_every_application_has_its_blocks() -> None:
    assert set(DRIVES) == set(PRACTICE)
    for app, blocks in DRIVES.items():
        mains = "mains" in PRACTICE[app].supply.what
        want = {"budget", "switch", "motor", "supply", "controller", "control"} | ({"front_end"} if mains else set())
        assert set(blocks) == want, app
    for app, unit in APPLICATIONS.items():
        stages = {"pack", "inverter", "loads"} | {
            stage
            for stage, key in (("boost", "boost"), ("solar", "solar"), ("charger", "chargers"), ("aux", "aux"))
            if unit.get(key)
        }
        assert stages <= set(SO_WHAT[app]), app


def test_every_slot_and_fact_is_one_the_page_fills() -> None:
    used = set()
    for app, name, line in LINES:
        used |= set(slots_of(line.text))
        assert set(slots_of(line.text)) <= SLOTS, (app, name, line.text)
        assert "{" not in re.sub(r"\{[a-z0-9_.]+\}", "", line.text), (app, name, line.text)
        for fact, value in line.when.items():
            assert fact in FACTS and (not FACTS[fact] or value in FACTS[fact]), (app, name, fact, value)
    for app, name, block in BLOCKS:
        assert set(block.holds) <= set(FACTS), (app, name)
    assert used == SLOTS  # none listed that no sentence names


def test_a_block_says_two_or_three_sentences_whichever_way_its_facts_go() -> None:
    for app, name, block in BLOCKS:
        named = sorted({fact for s in block.lines for fact in s.when})
        for values in itertools.product(*(FACTS[fact] for fact in named)):
            design = dict(zip(named, values, strict=True))
            shown = [s for s in block.lines if all(design[k] == v for k, v in s.when.items())]
            assert 2 <= len(shown) <= 3, (app, name, design, [s.text for s in shown])


@pytest.mark.parametrize("word", ["!", "?", "—", "ensure", "leverag", "seamless", "phase leg"])
def test_the_voice_holds(word: str) -> None:
    for app, name, line in LINES:
        assert word not in line.text.lower(), (app, name, line.text)
        assert line.text.endswith(".") and line.text[0] not in " \t", (app, name, line.text)


def test_the_page_is_given_the_text_and_its_test_reads_it_as_served(tmp_path) -> None:
    from motionsim.service.workspace import Workspace

    served = presets.setup(Workspace(tmp_path))["so_what"]
    assert served == said()
    assert json.loads(FIXTURE.read_text(encoding="utf-8"))["text"] == json.loads(json.dumps(served))


@pytest.mark.parametrize("app", sorted(APPLICATIONS))
@pytest.mark.parametrize("made", [{"boost": "yes", "dcdc": "dab"}, {"boost": "yes", "dcdc": "cllc"}, {"boost": "no"}])
def test_only_a_boost_is_called_a_boost(app: str, made: dict[str, str]) -> None:
    for name in ("pack", "boost", "bus", "controller", "control"):
        shown = [s.text for s in SO_WHAT[app][name].lines if all(made.get(k, v) == v for k, v in s.when.items())]
        assert shown, (app, name)
        for text in shown:
            assert "boost" not in re.sub(r"\{[a-z0-9_.]+\}", "", text).lower(), (app, name, text)
    if made["boost"] == "yes":
        want = "shift between its two bridges" if made["dcdc"] == "dab" else "its switching frequency"
        assert any(want in s.text for s in SO_WHAT[app]["boost"].lines if s.when == {"dcdc": made["dcdc"]}), app
