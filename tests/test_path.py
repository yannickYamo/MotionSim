"""The power path of every application, on its made-up part: the stages from the source to the
shaft, and the link's parts proposed from what the design is and judged on its figures."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from motionsim import design, page
from motionsim.errors import Refusal
from motionsim.power import link
from motionsim.service import routes
from motionsim.service.path import path
from motionsim.service.presets import suggest
from motionsim.service.workspace import USES


@pytest.fixture(scope="module")
def ws():
    return page.Workspace(Path(tempfile.mkdtemp()))


def opened(key: str, ws) -> dict:
    """A made-up part's application as the page opens it."""
    s = suggest({"device": key}, ws)
    kind = next(k for k, m in s["motors"].items() if m["fit"] == "recommended")
    m, use = s["motors"][kind], USES[key]
    request = {"motor": {"type": kind, **m["values"]}, "conditions": {**m["start"], "t_sink": 60}, "device": key}
    if use.mains:
        return request | {"supply": "mains", "mains": {"v": 230, "phases": 1}}
    if use.supply == "battery":
        request["conditions"]["pack"] = dict(use.pack or {})
        return request | {"supply": "battery"}
    return request


@pytest.fixture(scope="module")
def paths(ws):
    return {USES[key].application: path(opened(key, ws), ws) for key in USES}


def test_every_application_s_path_passes_on_its_made_up_part_with_nothing_to_put_right(paths) -> None:
    for app, p in paths.items():
        (lnk,) = [s for s in p["stages"] if s["id"] == "link"]
        assert p["level"] == "ok", (app, [c for b in lnk["blocks"] for c in b["checks"] if c["level"] != "ok"])
        assert [s["id"] for s in p["stages"]][-2:] == ["inverter", "motor"]


def test_the_link_s_parts_follow_what_the_source_is(paths) -> None:
    def parts(app: str) -> set[str]:
        (lnk,) = [s for s in paths[app]["stages"] if s["id"] == "link"]
        return {b["id"] for b in lnk["blocks"]}

    # On the mains: an inrush limiter a relay shorts, and the front end in front of the link.
    for app in ("drum", "compressor"):
        assert parts(app) == {"precharge", "contactor", "fuse", "sensing"}
        assert [s["id"] for s in paths[app]["stages"]][:2] == ["source", "front_end"]
        (relay,) = [b for s in paths[app]["stages"] if s["id"] == "link" for b in s["blocks"] if b["id"] == "contactor"]
        assert relay["name"] == "Relay"
    # A car's 800 V pack, past what a person may touch: a precharge and a contactor.
    assert parts("vehicle") == {"precharge", "contactor", "fuse", "sensing"}
    # Under 60 V no contactor: the pack's own switches connect it.
    for app in ("joint", "tool", "vacuum", "drone"):
        assert "contactor" not in parts(app)


def test_under_60_v_a_soft_start_is_proposed_only_where_the_inrush_passes_what_the_switches_make(ws) -> None:
    request = opened("example-mosfet", ws)
    p = path(request, ws)
    (lnk,) = [s for s in p["stages"] if s["id"] == "link"]
    i_rms = p["drawn"]["i_rms"]
    inrush = float(lnk["said"].split("with a soft start: ")[1].split(" A")[0].replace(",", ""))
    assert inrush > link.MAKE * link.rating(max(i_rms, 60.0))  # the pack's BMS gives 60 A
    # Told there is none, there is none: the request's word wins over practice.
    told = path({**request, "link": {"precharge": False}}, ws)
    (lnk,) = [s for s in told["stages"] if s["id"] == "link"]
    assert "precharge" not in {b["id"] for b in lnk["blocks"]}


def test_a_figure_given_for_a_link_part_is_used_and_no_longer_assumed(ws) -> None:
    request = {**opened("example-sic-module", ws), "link": {"fuse_a": 40, "precharge_time": 0.1}}
    p = path(request, ws)
    blocks = {b["id"]: b for s in p["stages"] if s["id"] == "link" for b in s["blocks"]}
    assert blocks["fuse"]["figures"]["rating"] == 40 and blocks["fuse"]["level"] == "fail"
    assert blocks["precharge"]["figures"]["t95"] == pytest.approx(0.1)
    assert "the precharge's time" not in p["assumed"]
    assert p["level"] == "fail"


def test_the_path_answers_at_its_route_and_in_a_design_run(ws) -> None:
    request = opened("example-mosfet", ws)
    assert routes.known("/api/path")
    assert routes.run("/api/path", request, ws)["level"] == "ok"
    setup = {k: v for k, v in request.items() if k != "device"} | {"devices": [request["device"]]}
    whole = design.run(setup, ws, steps=("verdict", "path"))
    assert whole["path"]["level"] == "ok"


def test_the_drive_s_own_precharge_field_is_the_link_s_precharge(ws) -> None:
    request = opened("example-sic-module", ws)
    given = path({**request, "precharge": 47}, ws)
    (pre,) = [b for s in given["stages"] if s["id"] == "link" for b in s["blocks"] if b["id"] == "precharge"]
    assert pre["figures"]["ohm"] == 47 and "the precharge's time" not in given["assumed"]
    none = path({**request, "precharge": 0}, ws)
    (pre,) = [b for s in none["stages"] if s["id"] == "link" for b in s["blocks"] if b["id"] == "precharge"]
    assert "inrush" in pre["figures"] and pre["level"] == "fail"


def test_a_link_part_that_fails_fails_the_whole_design(ws) -> None:
    request = opened("example-sic-module", ws)
    setup = {k: v for k, v in request.items() if k != "device"} | {"devices": [request["device"]]}
    good = design.run(setup, ws, steps=("verdict", "path"))
    assert good["outcome"] == "passes"
    bad = design.run({**setup, "link": {"precharge": False}}, ws, steps=("verdict", "path"))
    assert bad["path"]["level"] == "fail" and bad["outcome"] == "does not pass"


def test_the_front_end_s_switch_is_proposed_and_ranked_on_its_own_duty(ws) -> None:
    from motionsim.service.front_end import parts

    request = opened("example-sic", ws) | {"front_end": {"topology": "totem_pole"}}
    found = parts(request, ws)
    assert found["switches"] and found["topology"] == "totem_pole"
    rows = found["parts"]
    # Ranked: those that pass first, those of the stage's class before the others, then by what
    # they lose; a part that cannot stand the link last. A 390 V link on one phase is built with
    # 650 V discrete parts: the 650 V SiC is proposed, the module and the 1200 V part said beside.
    assert found["class"] == "650 V discrete parts"
    passing = [r for r in rows if r["level"] == "ok" and "refused" not in r]
    keys = [(r["note"] is not None, r["loss"]) for r in passing]
    assert passing and keys == sorted(keys)
    assert found["proposed"] == passing[0]["id"] == "example-sic" and passing[0]["note"] is None
    notes = {r["id"]: r["note"] for r in rows}
    assert notes["example-sic-module"] == (
        "a 1200 V part, above the 650 V such a stage is built with; a module, where such a stage uses discrete parts"
    )
    low = next(r for r in rows if r["id"] == "example-mosfet-40v")
    assert low["level"] == "fail" and low["refused"] == "Rated 40 V, under the 390 V this stage switches"
    # Until another is chosen the front end runs on the inverter's own part: that one is in use.
    assert [r["id"] for r in rows if r["current"]] == ["example-sic"]
    # A rectifier switches nothing: no part to choose.
    assert parts(request | {"front_end": {"topology": "rectifier"}}, ws)["switches"] is False
    # Given parts are compared, at most five.
    given = parts(request | {"front_end": {"topology": "totem_pole", "devices": ["example-sic", "example"]}}, ws)
    assert {r["id"] for r in given["parts"]} == {"example-sic", "example"}


def test_a_front_end_switch_that_switches_from_its_charges_is_given_a_gate_drive_of_its_own(ws) -> None:
    """The washing machine's IGBT pack has measured switching energies, so its design sets no
    gate drive; on the mains every part switching from its charges was refused for want of one.
    Each is now given a gate drive chosen for it, and all are ranked."""
    from motionsim.service.front_end import parts

    request = opened("example", ws) | {"supply": "mains", "mains": {"v": 230, "phases": 1}}
    found = parts(request | {"front_end": {"topology": "boost"}}, ws)
    rows = {r["id"]: r for r in found["parts"]}
    assert "refused" not in rows["example-sic"] and rows["example-sic"]["level"] == "ok"
    assert found["proposed"] == "example-sic"


def test_every_path_carries_its_control_supplies_chosen_by_what_the_design_is(paths) -> None:
    aux = {app: next(s for s in p["stages"] if s["id"] == "aux") for app, p in paths.items()}
    assert all(a["level"] == "ok" for a in aux.values())
    # A low bus feeds bucks; the mains and the car's pack a flyback.
    for app in ("joint", "tool", "drone", "vacuum"):
        assert aux[app]["rails"][0]["kind"] == "buck"
    for app in ("drum", "compressor", "vehicle"):
        assert aux[app]["rails"][0]["kind"] == "flyback"
    # SiC is driven below nought through an isolated bias; the rest are bootstrapped.
    assert {app for app, a in aux.items() if a["gate"] == "isolated"} == {"compressor", "vehicle"}


def test_every_link_s_capacitors_are_a_bank_of_the_kind_its_bus_calls_for(paths) -> None:
    banks = {app: next(s for s in p["stages"] if s["id"] == "link")["bank"] for app, p in paths.items()}
    assert all(b["level"] == "ok" for b in banks.values())
    assert banks["vehicle"]["kind"] == "film"
    assert {banks[a]["kind"] for a in ("drum", "compressor")} == {"snap_in"}
    for app in ("joint", "tool", "vacuum", "drone"):
        assert banks[app]["kind"] in ("radial", "polymer")
    # The link's capacitance is the bank's, and no longer assumed as one figure.
    for p in paths.values():
        (lnk,) = [s for s in p["stages"] if s["id"] == "link"]
        assert lnk["capacitance"] == pytest.approx(lnk["bank"]["capacitance"])


def test_a_shaping_front_end_s_inductor_is_designed_on_its_duty(paths) -> None:
    for app in ("drum", "compressor"):
        (front,) = [s for s in paths[app]["stages"] if s["id"] == "front_end"]
        ind = front["inductor"]
        assert ind["level"] == "ok" and ind["turns"] > 0
        # Proposed on the way that takes least room among those that pass, its flux under its material's.
        assert 0 < ind["b_peak"] <= ind["b_max"] <= 0.80
        assert ind["loss"] > 0 and ind["volume"] > 0


def test_a_link_figure_the_path_refuses_refuses_the_design_run_as_the_page_does(ws) -> None:
    request = opened("example-sic-module", ws)
    setup = {k: v for k, v in request.items() if k != "device"} | {"devices": [request["device"]]}
    out = design.run({**setup, "link": {"fuse_a": 0.01}}, ws, steps=("verdict", "path"))
    assert "refused" in out["path"] and out["outcome"] == "refused"
    assert out["field"] == "link.fuse_a"


def test_a_three_level_front_end_s_switches_are_judged_on_half_the_link(ws) -> None:
    """A Vienna rectifier's switches each block half the link: on 400 V three-phase (a link of about
    680 V) such a stage is built with 650 V discrete parts, never refused as under the link."""
    from motionsim.service.front_end import parts

    request = opened("example-sic", ws) | {"mains": {"v": 400, "f": 50, "phases": 3}}
    found = parts(request | {"front_end": {"topology": "vienna"}}, ws)
    rows = {r["id"]: r for r in found["parts"]}
    assert found["class"] == "650 V discrete parts"
    assert "refused" not in rows["example-sic"] or "Rated" not in rows["example-sic"]["refused"]
    assert rows["example-mosfet-40v"]["refused"].startswith("Rated 40 V, under the 34")


def test_a_design_file_s_own_front_end_part_is_brought_in_as_its_devices_are(tmp_path) -> None:
    """The page writes the front end's own part by its file; reading the design brings it in."""
    import shutil

    from motionsim.service.workspace import MADE_UP, Workspace

    shutil.copy(MADE_UP["example-sic"], tmp_path / "mine.device.yaml")
    (tmp_path / "design.yaml").write_text(
        "devices: [example-sic]\nfront_end: {topology: totem_pole, device: mine.device.yaml}\n", encoding="utf-8"
    )
    ws = Workspace(tmp_path / "ws")
    setup = design.load_setup(tmp_path / "design.yaml", ws)
    brought = setup["front_end"]["device"]
    assert brought in ws.paths() and brought not in MADE_UP
    assert setup["front_end"]["topology"] == "totem_pole"


def test_a_path_s_efficiency_counts_every_stage_and_the_supplies(paths) -> None:
    for app, p in paths.items():
        aux = next(s for s in p["stages"] if s["id"] == "aux")
        # What the supplies draw: what their rails lose and what the gates and the logic use.
        assert p["losses"]["supplies"] == aux["drawn"] > aux["loss"] > 0, app
        assert ("front_end" in p["losses"]) == (app in ("drum", "compressor"))
        total = sum(p["losses"].values())
        shaft = total * p["efficiency"] / (1 - p["efficiency"])
        # Without the supplies the same shaft power would read better by their share.
        assert p["efficiency"] < shaft / (shaft + total - aux["drawn"])


def test_a_holding_scheme_keeps_a_high_side_on_for_its_share_of_the_period() -> None:
    from types import SimpleNamespace as N

    from motionsim.engine.modulation import Pwm
    from motionsim.service.path import _held_on

    def at(f: float) -> N:
        return N(stage=N(f_out=f))

    # Each leg held for 60 degrees around its peak: a sixth of a 50 Hz period, 3.33 ms.
    assert _held_on(N(pwm=Pwm.discontinuous), at(50.0)) == pytest.approx(1 / 300)
    # One leg always at the positive rail: each for a third of the period.
    assert _held_on(N(pwm=Pwm.discontinuous_high), at(-50.0)) == pytest.approx(1 / 150)
    # A scheme that switches every period, or one that holds the low side, keeps none on.
    assert _held_on(N(pwm=Pwm.space_vector), at(0.0)) == 0.0
    assert _held_on(N(pwm=Pwm.discontinuous_low), at(50.0)) == 0.0
    # At rest a holding scheme never lets go.
    assert _held_on(N(pwm=Pwm.discontinuous), at(0.0)) == float("inf")


def test_the_mains_drives_hold_their_relay_and_ride_a_missing_period(paths) -> None:
    for app in ("drum", "compressor"):
        fed = next(s for s in paths[app]["stages"] if s["id"] == "aux")["rails"][0]
        assert "relay coil" in fed["feeds"]
        assert [c["level"] for c in fed["checks"] if c["topic"] == "hold-up"] == ["ok"]
    # A pack's contactor is its own management's: the car's supplies do not hold it.
    car = next(s for s in paths["vehicle"]["stages"] if s["id"] == "aux")
    assert not any("coil" in f for r in car["rails"] for f in r["feeds"])


def test_a_rail_is_served_with_the_ways_it_can_be_made_and_takes_the_one_entered(ws) -> None:
    key = next(k for k in USES if USES[k].application == "joint")
    data = opened(key, ws)
    aux = next(s for s in path(data, ws)["stages"] if s["id"] == "aux")
    gate = aux["rails"][0]
    assert gate["way"] == "three_level" and [c["id"] for c in gate["beside"]] == ["three_level", "buck", "divided"]
    assert [c["proposed"] for c in gate["beside"]] == [True, False, False]
    assert len(aux["sequence"]) == 3
    mine = next(s for s in path(data | {"supplies": {"gate_rail": {"way": "buck"}}}, ws)["stages"]
                if s["id"] == "aux")  # fmt: skip
    assert mine["rails"][0]["way"] == "buck"
    assert mine["rails"][0]["loss"] == gate["beside"][1]["loss"]
    with pytest.raises(Refusal):
        path(data | {"supplies": {"gate_rail": {"way": "resonant"}}}, ws)


def test_a_supply_of_your_own_is_served_judged_and_said_to_be_yours(ws) -> None:
    key = next(k for k in USES if USES[k].application == "drum")
    data = opened(key, ws)
    usual = next(s for s in path(data, ws)["stages"] if s["id"] == "aux")
    assert usual["rails"][0]["kind"] == "flyback" and not any("own" in r for r in usual["rails"])
    own = {"v_out": 15, "amps": 0.01, "efficiency": 0.8, "v_in_min": 85, "v_in_max": 400}
    answer = path(data | {"supplies": {"flyback": {"own": own}}}, ws)
    mine = next(s for s in answer["stages"] if s["id"] == "aux")
    first = mine["rails"][0]
    assert first["own"] is True and first["kind"] == "own" and "your figures, judged with our checks" in first["said"]
    # Rated for 10 mA, it is loaded past it: the supplies fail with the number, its limit and the fix.
    (rating,) = [c for c in first["checks"] if c["topic"] == "rating"]
    assert (
        rating["level"] == "fail" and "10 mA it is rated for" in rating["message"] and "take one" in rating["message"]
    )
    assert mine["level"] == "fail"
    assert any("your figures, judged with our checks" in a for a in answer["assumed"])
    with pytest.raises(Refusal):
        path(data | {"supplies": {"flyback": {"own": {"v_out": 15}}}}, ws)


def test_the_link_s_bank_is_served_with_each_kind_weighed_and_takes_the_kind_asked(ws) -> None:
    key = next(k for k in USES if USES[k].application == "joint")
    data = opened(key, ws)
    bank = next(s for s in path(data, ws)["stages"] if s["id"] == "link")["bank"]
    kinds = [c["id"] for c in bank["beside"]]
    assert len(kinds) == 2 and [c["taken"] for c in bank["beside"]] == [c["proposed"] for c in bank["beside"]]
    other = next(c for c in bank["beside"] if not c["taken"])
    mine = next(s for s in path(data | {"link": {"kind": other["id"]}}, ws)["stages"] if s["id"] == "link")["bank"]
    assert mine["kind"] == other["id"] and mine["loss"] == other["loss"] and mine["volume"] == other["volume"]
    assert [c["id"] for c in mine["beside"] if c["proposed"]] == [bank["kind"]]
    # A kind not made for this bus is not refused: the proposed kind is taken, and said to be.
    stale = path(data | {"link": {"kind": "film"}}, ws)
    assert next(s for s in stale["stages"] if s["id"] == "link")["bank"]["kind"] == bank["kind"]
    assert "film capacitors are not made for this bus: the proposed kind is taken" in stale["assumed"]


def test_the_inverter_s_frequency_stands_beside_half_of_it_and_twice_it(paths) -> None:
    for key, p in paths.items():
        by = {s["id"]: s for s in p["stages"]}
        points = by["inverter"]["at"]
        taken = [x for x in points if x["taken"]]
        assert len(taken) == 1, key
        f = taken[0]["f_sw"]
        # The point taken is the answer's own: what its inverter and its motor lose.
        assert taken[0]["loss"] == pytest.approx(p["losses"]["inverter"] + p["losses"]["motor"]), key
        assert taken[0]["volume"] == pytest.approx(by["link"]["bank"]["volume"]), key
        assert taken[0]["parts"] == 6 + by["link"]["bank"]["series"] * by["link"]["bank"]["parallel"], key
        others = [x for x in points if not x["taken"]]
        assert {round(x["f_sw"] / f, 6) for x in others} <= {0.5, 2.0} and others, key
        assert [x["f_sw"] for x in points] == sorted(x["f_sw"] for x in points)
        for x in others:
            assert x["loss"] > 0 and x["volume"] > 0 and x["name"] == f"at {x['f_sw'] / 1e3:g} kHz"
    # A faster bridge loses more in its switches: on the low-voltage drive, where the motor's
    # ripple is small beside it, twice the frequency loses more than half of it.
    low = {
        x["f_sw"]: x["loss"]
        for x in {s["id"]: s for s in paths[USES["example-mosfet"].application]["stages"]}["inverter"]["at"]
    }
    assert low[max(low)] > low[min(low)]
