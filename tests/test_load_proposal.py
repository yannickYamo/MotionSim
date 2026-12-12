"""The load proposed for a part: the application's own load made as heavy as the part carries
with every check of the motion passing and the junction 25 K under its rating, what stops it
going further named, kept for the design once worked out, and refused where nothing passes."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from motionsim import page
from motionsim.design.setup_file import starting_setup
from motionsim.errors import Refusal
from motionsim.service import remembered
from motionsim.service.motion import proposed
from motionsim.service.motion.follow import cycle
from motionsim.service.routes import dispatch, stream

ROOT = Path(__file__).parent.parent

# What stops each made-up part's application on its starting design: the motor sized to the
# part (its current limit at 0.9 of the part's rating) is reached before the junction, the
# washer's spin is past the motor's reach on its supply first, and the compressor, sealed and
# so started open loop, is past what its start lifts from rest first. The robot joint's battery,
# 56 V at full charge, leaves its 100 V part the least room: a heavier joint's turn-off overshoot
# passes four fifths of the rating before its motor reaches its limit.
LIMITS = {
    "example": "motor voltage",
    "example-mosfet": "voltage",
    # Its 5 Ah pack nearly empty sags under its BMS cut-off before the motor reaches its limit.
    "example-mosfet-40v": "battery",
    "example-mosfet-80v": "motor current",
    "example-gan": "motor current",
    "example-sic": "start",
    "example-sic-module": "motor current",
}


LONG = ("example",)  # the washer's programme, followed instant by instant


def design(device: str, ws) -> dict:
    """The design the page starts a made-up part on, its load left for the proposal."""
    s = starting_setup(device, ws)
    return {
        "motor": s["motor"],
        "conditions": s["conditions"],
        "device": device,
        "supply": s["supply"],
        "application": s["load_kind"],
    }


def followed(data: dict, preset: dict, ws) -> dict:
    """A preset's load followed through its motion in full, as the results follow it."""
    return cycle({**data, "load": preset["load"], "profile": preset["profile"]}, ws)


def holds(out: dict, light: Counter) -> bool:
    """Whether a motion passes as the proposal is held to: nothing fails or is undecided, the
    junction is the margin under its rating, and no check that tightens with the load has a
    caution more than `light`."""
    checks = out["checks"]
    if any(c["level"] in ("fail", "undecided") for c in checks):
        return False
    if any(c["topic"] == "temperature" and c["level"] != "ok" for c in checks):
        return False
    now = Counter(c["topic"] for c in checks if c["level"] == "caution" and c["topic"] in proposed.GROWING)
    return all(n <= light.get(t, 0) for t, n in now.items())


@pytest.fixture
def ws(tmp_path):
    remembered.forget()
    return page.Workspace(tmp_path)


@pytest.mark.parametrize("device", sorted(LIMITS))
def test_each_made_up_part_is_proposed_a_load_that_passes_and_one_slightly_heavier_does_not(ws, device) -> None:
    data = design(device, ws)
    answer = proposed.load_proposal(data, ws)
    assert answer["application"] == data["application"]
    assert answer["binding"]["limit"] == LIMITS[device]
    assert answer["binding"]["check"] and answer["binding"]["words"]
    assert answer["margin"]["junction"] >= proposed.MARGIN
    assert answer["figures"]["tj_max"] - answer["figures"]["tj_top"] == pytest.approx(answer["margin"]["junction"])
    # The proposal's load is the application's own made k times as heavy, its motion the same.
    usual = proposed._preset(data)
    assert answer["preset"]["profile"] == usual["profile"]
    assert answer["preset"] == proposed.scaled_preset(usual, answer["scale"])
    # Every check of the motion passes at the proposal, worked out in full as the results are.
    if device in LONG:
        # A duty of half an hour: the proposal's own checks are those of its full motion, and
        # following it twice more would be most of the suite's time on its own.
        assert holds({"checks": answer["checks"]}, Counter(c["topic"] for c in answer["checks"]))
        assert answer["scale"] < answer["binding"]["scale"] <= 1.05 * answer["scale"]  # a load that failed
        return
    at = followed(data, answer["preset"], ws)
    light = Counter(c["topic"] for c in at["checks"] if c["level"] == "caution" and c["topic"] in proposed.GROWING)
    assert holds(at, light), [c for c in at["checks"] if c["level"] != "ok"]
    assert at["checks"] == answer["checks"]
    # A little heavier, something gives: the motion, or the open-loop start.
    heavier = proposed.scaled_preset(usual, answer["scale"] * 1.05)
    if answer["binding"]["limit"] == "start":
        assert not lifted(data, heavier, ws)
    else:
        assert not holds(followed(data, heavier, ws), light)


def recommended(data: dict, preset: dict, ws):
    """The control lab's design for a load, and the scheme recommended for it (presets.chosen)."""
    from motionsim.control.presets import BUILDERS, chosen
    from motionsim.service.control.design import _designed

    built, _ = _designed({**data, "load": preset["load"], "profile": preset["profile"]}, ws)
    return built, BUILDERS[chosen(built)[0]](built)


def starts_open_loop(scheme) -> bool:
    return any(b.kind == "if_startup" for b in scheme.blocks)


def lifted(data: dict, preset: dict, ws) -> bool:
    """Whether the open-loop start lifts a load from rest, by presets.chosen's own rule: the
    torque of the drive's current limit above what the load asks of a shaft leaving rest."""
    from motionsim.control.sensorless import rest_load, starting_torque

    built, _ = recommended(data, preset, ws)
    return starting_torque(built, built.limit) > rest_load(built)


@pytest.mark.parametrize("device", sorted(LIMITS))
def test_where_the_scheme_recommended_starts_open_loop_the_proposal_is_one_its_start_lifts(ws, device) -> None:
    """The compressor at 1.48 times passed every check of the motion, but its sensorless
    scheme's start makes 3.80 N·m at the current limit against the 4.37 N·m that load asks of
    a shaft leaving rest: the proposal has to include the start."""
    data = design(device, ws)
    usual = proposed._preset(data)
    _, scheme = recommended(data, usual, ws)
    answer = proposed.load_proposal(data, ws)
    if not starts_open_loop(scheme):
        assert answer["binding"]["limit"] != "start"
        return
    assert lifted(data, answer["preset"], ws)
    # The scheme recommended for the proposal is still the one that starts open loop.
    assert starts_open_loop(recommended(data, answer["preset"], ws)[1])
    if answer["binding"]["limit"] == "start":
        assert answer["binding"]["words"] == "the open-loop start"
        assert "open-loop start makes at most" in answer["binding"]["check"]
        assert not lifted(data, proposed.scaled_preset(usual, answer["binding"]["scale"]), ws)


def test_the_compressor_is_held_by_its_start_not_by_the_motion(ws) -> None:
    """The figures worked by hand: 3.80 N·m from the start at the drive's current limit, the
    usual compressor asking 2.95 N·m of a shaft leaving rest, so no more than 1.29 times."""
    from motionsim.control.sensorless import rest_load, starting_torque

    data = design("example-sic", ws)
    built, scheme = recommended(data, proposed._preset(data), ws)
    assert starts_open_loop(scheme)
    gives, asks = starting_torque(built, built.limit), rest_load(built)
    assert gives == pytest.approx(3.80, abs=0.01) and asks == pytest.approx(2.95, abs=0.01)
    answer = proposed.load_proposal(data, ws)
    assert answer["binding"]["limit"] == "start"
    assert 0.98 * gives / asks <= answer["scale"] < gives / asks


def test_the_proposal_is_kept_for_the_design_and_handed_back_without_a_search(ws) -> None:
    data = design("example-mosfet", ws)
    first = list(stream("/api/load-proposal", data, ws))
    assert len(first) > 3 and all("probe" in x for x in first[:-1])
    assert first[-1]["status"] == 200
    hits = remembered.counts["hits"]
    # The load the page holds, or none, is no part of the design the proposal is for.
    again = list(stream("/api/load-proposal", {**data, "load": {"inertia": 9.0}, "profile": None}, ws))
    assert again == [first[-1]]
    assert remembered.counts["hits"] == hits + 1
    assert dispatch("/api/load-proposal", data, ws) == (200, first[-1]["body"])
    # Another design is another proposal.
    other = {**data, "conditions": {**data["conditions"], "t_sink": 90}}
    assert proposed.design_of(other) != proposed.design_of(data)
    assert remembered.held(proposed.ROUTE, proposed.design_of(other), ws) is None


def test_another_application_is_proposed_on_its_own_load(ws) -> None:
    data = design("example-mosfet", ws)
    answer = proposed.load_proposal({**data, "application": "fan"}, ws)
    assert answer["application"] == "fan"
    assert answer["margin"]["junction"] >= proposed.MARGIN


def test_a_part_of_the_users_own_is_proposed_a_load(ws) -> None:
    text = (ROOT / "examples/synthetic_mosfet_100v_100a.yaml").read_text(encoding="utf-8")
    device = page.add_device("mine.device.yaml", text, ws)["device"]["id"]
    data = design(device, ws)
    answer = proposed.load_proposal(data, ws)
    assert answer["binding"]["limit"] in proposed.WORDS
    assert answer["margin"]["junction"] >= proposed.MARGIN
    assert holds(followed(data, answer["preset"], ws), Counter(c["topic"] for c in answer["checks"]))


def test_a_design_on_which_no_load_passes_is_refused_in_words(ws) -> None:
    data = design("example-mosfet", ws)
    # A heatsink held 10 K under the junction's rating: no load leaves 25 K.
    hot = {**data, "conditions": {**data["conditions"], "t_sink": 165}}
    with pytest.raises(Refusal, match="no load of this kind passes on this design"):
        proposed.load_proposal(hot, ws)
    status, body = dispatch("/api/load-proposal", hot, ws)
    assert status == 422 and "no load of this kind" in body["refused"]


def test_an_application_this_motor_is_not_offered_is_refused_by_name(ws) -> None:
    data = design("example-mosfet", ws)
    with pytest.raises(Refusal, match="no load called"):
        proposed.load_proposal({**data, "application": "spaceship"}, ws)


def test_a_request_without_a_device_is_refused_before_anything_is_worked_out(ws) -> None:
    data = design("example-mosfet", ws)
    status, body = dispatch("/api/load-proposal", {k: v for k, v in data.items() if k != "device"}, ws)
    assert status == 422 and body["field"] == "device"


# The applications the motor itself stops, and quick to follow: a heavier load is past its reach.
REACHED = ("example-gan", "example-mosfet-80v", "example-sic-module")


def searched(data: dict, ws, monkeypatch, reach_first: bool) -> tuple[dict, list[dict], list[tuple[bool, int]]]:
    """A proposal searched afresh: its answer, its probes, and for each motion asked whether it
    was followed (True) or stopped at an instant past the motor's reach before any was (False),
    with how many probes had been said by then."""
    remembered.forget()
    monkeypatch.setattr(proposed, "REACH_FIRST", reach_first)
    asked: list[tuple[bool, int]] = []
    probes: list[dict] = []

    def counted(request, workspace, **how):
        try:
            out = cycle(request, workspace, **how)
        except proposed.NotReached:
            asked.append((False, len(probes)))
            raise
        asked.append((True, len(probes)))
        return out

    monkeypatch.setattr(proposed, "cycle", counted)
    search = proposed.search(data, ws)
    while True:
        try:
            probes.append(next(search))
        except StopIteration as done:
            return done.value, probes, asked


@pytest.mark.parametrize("device", REACHED)
def test_a_load_past_the_motors_reach_is_not_followed_and_the_proposal_is_the_same(ws, device, monkeypatch) -> None:
    data = design(device, ws)
    plain, plain_probes, plain_asked = searched(data, ws, monkeypatch, reach_first=False)
    quick, quick_probes, quick_asked = searched(data, ws, monkeypatch, reach_first=True)
    assert all(followed for followed, _ in plain_asked)
    assert quick == plain  # the load, what stops it, its check's words, its figures: to the letter

    def path(probes: list[dict]) -> list[tuple]:
        return [(p["scale"], p["passes"], p["full"], p["low"], p["high"]) for p in probes]

    assert path(quick_probes) == path(plain_probes)  # the same loads tried, in the same order
    # Fewer motions followed to the end, and the loads stopped short are said as not reached.
    assert sum(f for f, _ in quick_asked) < len(plain_asked) and not all(f for f, _ in quick_asked)
    short = [q for q, p in zip(quick_probes, plain_probes, strict=True) if q != p]
    assert short and all(q["peak"] is None and q["why"].startswith("the motor cannot follow") for q in short)
    assert all(q["limit"].startswith("motor") for q in short)
    # The load the answer names as the one that fails is followed after all, once the search
    # is over, where the search itself had stopped it short.
    named = [q for q in quick_probes if not q["passes"] and q["scale"] == quick["binding"]["scale"]][-1]
    after = [followed for followed, said in quick_asked if said == len(quick_probes)]
    assert after == ([True] if named in short else [])


def test_a_load_stopped_short_is_followed_before_the_answer_names_its_check(ws, monkeypatch) -> None:
    s = proposed._Bounds({}, {}, ws, None)
    short = proposed._Tried(
        1.3, False, {"level": "fail", "topic": "motion", "message": "the motor's word"}, None, "motor"
    )
    short.short = False  # stopped short on the motion in full
    other = {"level": "undecided", "topic": "voltage", "message": "a check earlier in the motion's"}
    asked: list[tuple] = []

    def followed(drive, k, light, coarse=True, quick=False):
        asked.append((k, coarse, quick))
        return proposed._Tried(k, False, other, {"checks": [other]}, "voltage")

    monkeypatch.setattr(proposed, "_try", followed)
    whole = s.whole(short)
    assert asked == [(1.3, False, False)]  # the same load, as it was tried, followed this time
    assert (whole.stop, whole.limit, whole.short) == (other, "voltage", None)
    # One that was followed is itself; none is none; and nothing is followed for either.
    plain = proposed._Tried(1.2, False, other, {"checks": [other]}, "voltage")
    assert s.whole(plain) is plain and s.whole(None) is None and len(asked) == 1
    # A refusal says "undecided" in its own words: it reads the followed load's check.
    assert "undecided" in proposed._refused(whole).reason


def heavy(device: str, ws, more: dict | None = None) -> dict:
    """A made-up part's application at three times its usual load, past its motor's reach."""
    data = design(device, ws)
    preset = proposed.scaled_preset(proposed._preset(data), 3.0)
    return {**data, "load": preset["load"], "profile": preset["profile"], **(more or {})}


def test_the_motor_asked_first_says_what_the_motion_followed_says(ws) -> None:
    from motionsim.service.motion.follow import cannot_follow
    from motionsim.transient import NotReached

    request = heavy("example-mosfet-80v", ws)
    followed_out = cycle(request, ws)
    said = next(c["message"] for c in followed_out["checks"] if c["topic"] == "motion")
    with pytest.raises(NotReached) as stopped:
        cycle(request, ws, reach_first=True)
    assert cannot_follow(stopped.value.problem) == said


def test_a_motion_within_reach_is_followed_the_same_with_the_motor_asked_first(ws) -> None:
    data = design("example-mosfet-80v", ws)
    preset = proposed._preset(data)
    request = {**data, "load": preset["load"], "profile": preset["profile"]}
    assert cycle(request, ws, reach_first=True) == cycle(request, ws)


def test_where_the_heatsink_warms_through_the_motion_it_is_followed_whatever_the_motor_says_first(ws) -> None:
    # What the motor reaches depends on the devices' drop, and so on the heatsink's temperature:
    # where that moves, asking the motor first at one temperature would not be the motion's word.
    warming = {"heatsink": {"rth": 0.5, "capacity": 200.0, "t_ambient": 40.0}}
    request = heavy("example-mosfet-80v", ws, warming)
    followed_out = cycle(request, ws)
    assert any(c["topic"] == "motion" and c["level"] == "fail" for c in followed_out["checks"])
    assert cycle(request, ws, reach_first=True) == followed_out


def closed(data: dict, ws, only: bool, monkeypatch) -> tuple[dict, list[dict]]:
    """The search's answer and its probes, with coarse trials within the motor's reach taken to
    hold (`only`) or every trial followed. Past what is remembered: each is worked out."""
    monkeypatch.setattr(proposed, "REACH_ONLY", only)
    found, probes = proposed._search(proposed.design_of(data), ws), []
    while True:
        try:
            probes.append(next(found))
        except StopIteration as done:
            return done.value, probes


def hot(data: dict) -> dict:
    """The design on a heatsink held at 110 °C: the junction is what stops its load."""
    return {**data, "conditions": {**data["conditions"], "cooling": "held", "t_sink": 110}}


def in_air(data: dict) -> dict:
    """The design on a small heatsink in air, which warms through the motion."""
    return {**data, "conditions": {**data["conditions"], "cooling": "heatsink", "rth_sink": 3.0, "t_sink": 40}}


QUICK = [d for d in LIMITS if d not in LONG]
# Designs whose coarse motion passes at a load heavier than one it fails (see the test below).
UNEVEN = {("hot heatsink", "example-mosfet-80v")}


@pytest.mark.parametrize("device", QUICK)
@pytest.mark.parametrize("variant", [lambda d: d, hot, in_air], ids=["as started", "hot heatsink", "heatsink in air"])
def test_taking_reachable_trials_to_hold_gives_the_answer_of_following_every_trial(
    ws, device, variant, monkeypatch, request
) -> None:
    data = variant(design(device, ws))
    try:
        whole, every = closed(data, ws, False, monkeypatch)
    except (Refusal, proposed.ThermalRunaway):
        pytest.skip("nothing to propose on this design")
    quick, some = closed(data, ws, True, monkeypatch)
    # The load proposed, its figures and its checks are the same on every design.
    for key in ("scale", "open", "preset", "figures", "checks", "margin"):
        assert quick[key] == whole[key], key
    if (request.node.callspec.id.split("-")[0], device) in UNEVEN:
        # What stops a heavier load is the same check, met one step of the search apart.
        assert quick["binding"]["limit"] == whole["binding"]["limit"]
        assert quick["binding"]["scale"] == pytest.approx(whole["binding"]["scale"], rel=0.02)
        return
    assert quick == whole
    # The edges are the same ones: the last probe closes on the same loads.
    assert (some[-1]["low"], some[-1]["high"]) == (every[-1]["low"], every[-1]["high"])


def test_the_one_design_that_differs_passes_at_a_load_heavier_than_one_it_fails(ws) -> None:
    """Why UNEVEN is not empty: on the drone's drive held hot, the coarse motion fails a turn-off
    overshoot check at 1.4466 times the usual load and passes at 1.4646. A search that halves
    between two loads takes passing to end once and for all, so which trials it happens to
    follow moves the edge it closes on; the load proposed is the same."""
    d = proposed.design_of(hot(design("example-mosfet-80v", ws)))
    preset = proposed._preset(d)
    drive = proposed._Drive(d, preset, ws, proposed._start_of(d, preset, ws))
    assert not proposed._try(drive, 1.4466, Counter(), True, True).holds
    assert proposed._try(drive, 1.4646, Counter(), True, True).holds


def test_a_junction_limited_search_is_done_again_with_every_trial_followed(ws, monkeypatch) -> None:
    data = hot(design("example-mosfet", ws))
    whole, every = closed(data, ws, False, monkeypatch)
    quick, some = closed(data, ws, True, monkeypatch)
    assert whole["binding"]["limit"] == "junction" and quick == whole
    # It first took trials to hold (no junction read), met the junction in full, and started over.
    assert [p["scale"] for p in some[-len(every) :]] == [p["scale"] for p in every]
    assert any(p["passes"] and p["tj_max"] is None for p in some[: -len(every)])


def test_a_search_the_motor_ends_follows_fewer_trials_and_never_starts_over(ws, monkeypatch) -> None:
    data = design("example-mosfet-80v", ws)
    whole, every = closed(data, ws, False, monkeypatch)
    quick, some = closed(data, ws, True, monkeypatch)
    assert whole["binding"]["limit"] == "motor current" and quick == whole
    assert [p["scale"] for p in some] == [p["scale"] for p in every]
    assert sum(p["tj_max"] is None for p in some if p["passes"]) > sum(
        p["tj_max"] is None for p in every if p["passes"]
    )


def test_an_open_ended_search_is_the_same_and_starts_over_where_its_edge_does_not_hold(ws, monkeypatch) -> None:
    data = design("example-mosfet-80v", ws)
    # Nothing looked for past 1.2 times the usual load: the search ends open, its edge followed in full.
    monkeypatch.setattr(proposed, "MOST", 1.2)
    whole, _ = closed(data, ws, False, monkeypatch)
    quick, _ = closed(data, ws, True, monkeypatch)
    assert whole["open"] and quick == whole
    # The same with a junction that gives way just over the usual load, which no reach check
    # sees: the edge taken to hold fails in full, and the search is the one that follows all.
    real = proposed._followed

    def capped(request, k, light, ws_, coarse, quick_):
        t = real(request, k, light, ws_, coarse, quick_)
        if t.assumed or not t.holds or k <= 1.05:
            return t
        return proposed._Tried(
            k, False, {"level": "fail", "topic": "temperature", "message": "capped"}, t.out, "junction"
        )

    monkeypatch.setattr(proposed, "_followed", capped)
    whole, every = closed(data, ws, False, monkeypatch)
    quick, some = closed(data, ws, True, monkeypatch)
    assert not whole["open"] and 1.0 <= whole["scale"] <= 1.05 and whole["binding"]["limit"] == "junction"
    assert quick == whole and len(some) > len(every)


def test_a_usual_load_only_the_coarse_motion_fails_is_followed_in_full_and_its_margin_is_at_least_one(
    ws, monkeypatch
) -> None:
    # The coarse motion can be harder on a check than the full one (the washer's braking, on a
    # small link capacitor): made so here from the usual load up, and the full motion as it is.
    data = design("example-mosfet-80v", ws)
    real = proposed._followed
    braking = {"level": "fail", "topic": "braking", "message": "the coarse motion's braking"}

    def harsher(request, k, light, ws_, coarse, quick_):
        t = real(request, k, light, ws_, coarse, quick_)
        return proposed._Tried(k, False, braking, t.out, "braking") if coarse and k >= 0.8 else t

    monkeypatch.setattr(proposed, "_followed", harsher)
    answer, probes = closed(data, ws, False, monkeypatch)
    # The usual load holds in full: the margin is not under one, and what stops a heavier load
    # is what the full motion reaches, as the search that follows every trial in full names it.
    assert answer["scale"] >= 1.0
    assert answer["binding"]["limit"] == LIMITS["example-mosfet-80v"] and "coarse" not in answer["binding"]["check"]
    assert all(p["full"] for p in probes)
