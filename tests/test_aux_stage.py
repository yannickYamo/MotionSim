"""A switching rail's power stage built from parts chosen, held to figures worked out by hand: a
buck's and a flyback's typed MOSFET and diode, a part under-rated in voltage, a hot part, and the
integrated converter left exactly as it was."""

from __future__ import annotations

import math

import pytest

from motionsim import guard
from motionsim.errors import Refusal
from motionsim.fit.typed import from_figures
from motionsim.power import auxparts, auxstage
from motionsim.power import auxrail as aux
from motionsim.power import flybackbuilt as fb

# A MOSFET typed from a datasheet, its on-resistance the same hot as cold so the arithmetic below
# holds at any junction temperature.
FIGURES = {"technology": "Si MOSFET", "rth_jc": 3, "rds_on_hot": None, "rds_hot_tj": 125, "v_th": 3, "v_plateau": 5,
           "q_gs": 2, "q_gd": 1, "q_g_v": 10}  # fmt: skip
LOW = FIGURES | {"part_number": "typed 100 V MOSFET", "v_rated": 100, "i_rated": 10, "rds_on": 100, "rds_on_hot": 100,
                 "q_g": 6, "q_oss": 4, "oss_v": 48}  # fmt: skip
HIGH = FIGURES | {"part_number": "typed 800 V MOSFET", "v_rated": 800, "i_rated": 2, "rds_on": 3000,
                  "rds_on_hot": 3000, "q_g": 8, "q_oss": 10, "oss_v": 100}  # fmt: skip
SCHOTTKY = {"name": "typed 100 V 3 A Schottky diode", "v_rated": 100, "i_rated": 3, "v_f": 0.5, "rth_jc": 5}
OUT = aux.Output(12.0, 1.0, ["gate drivers"])
# The edges of both typed parts: the gate moves Qgs − Qg(th) + Qgd = 2 − 2·3/5 + 1 = 1.8 nC, through
# 10 Ω from a 10 V drive over a 5 V plateau at turn-on and 5 Ω from the plateau to nought at turn-off.
T_ON = 1.8e-9 * 10 / (10 - 5)  # 3.6 ns
T_OFF = 1.8e-9 * 5 / 5  # 1.8 ns


def _buck(how: aux.How, v_in=(48.0, 48.0), t_air=40.0) -> aux.Rail:
    return aux.buck("gate_rail", "Buck to 12 V", v_in, OUT, t_air, how)


def _part(rail: aux.Rail, role: str) -> dict:
    assert rail.stage is not None
    return next(p for p in rail.stage["parts"] if p["role"] == role)


def test_a_buck_s_typed_mosfet_and_diode_lose_what_the_arithmetic_says() -> None:
    how = aux.entered({"gate_rail": {"build": "diode", "henry": 47e-6, "switch": LOW, "rectifier": SCHOTTKY}})
    rail = _buck(how["gate_rail"])
    # 12 V from 48 V at 500 kHz: on a quarter of the period; 47 µH swings 12·0.75/(47 µH·500 kHz) =
    # 0.383 A about the 1 A load, so the switch turns on at 0.8085 A and off at 1.1915 A.
    ripple = 12 * 0.75 / (47e-6 * 500e3)
    switch, diode = _part(rail, "switch"), _part(rail, "rectifier")
    # Conduction: 0.1 Ω · (1² + 0.383²/12) A² · 0.25 = 25.3 mW.
    assert switch["conduction"] == pytest.approx(0.1 * (1 + ripple**2 / 12) * 0.25, rel=1e-6)
    assert switch["conduction"] == pytest.approx(0.02531, abs=1e-5)
    # Switching: on, ½·48 V·0.8085 A·3.6 ns + 4 nC·48 V = 261.9 nJ; off, ½·48 V·1.1915 A·1.8 ns =
    # 51.5 nJ; 313.3 nJ at 500 kHz is 156.7 mW.
    e_on = 0.5 * 48 * (1 - ripple / 2) * T_ON + 4e-9 * 48
    e_off = 0.5 * 48 * (1 + ripple / 2) * T_OFF
    assert switch["switching"] == pytest.approx((e_on + e_off) * 500e3, rel=1e-6)
    assert switch["switching"] == pytest.approx(0.1567, abs=1e-4)
    # Its gate: 6 nC at 10 V, 500 000 times a second: 30 mW, lost in the controller.
    assert switch["gate"] == pytest.approx(0.030, rel=1e-9)
    # The diode carries the 1 A for three quarters of the period at 0.5 V: 375 mW.
    assert diode["conduction"] == pytest.approx(0.375, rel=1e-9)
    # Junctions: 40 °C + 182 mW · (3 + 40) K/W = 47.8 °C; 40 °C + 375 mW · (5 + 40) K/W = 56.9 °C.
    assert switch["tj"] == pytest.approx(40 + (0.02531 + 0.1567) * 43, abs=0.01)
    assert diode["tj"] == pytest.approx(56.875, rel=1e-9)
    # The rail loses its parts', their gate's drive, the controller's own 2 mA at 48 V and its inductor's.
    coil = next(p.loss for p in rail.parts if p.id == "inductor")
    assert rail.loss == pytest.approx(0.02531 + 0.1567 + 0.030 + 0.375 + 0.002 * 48 + coil, abs=2e-4)
    assert rail.level == guard.Level.ok
    assert [p.name for p in rail.parts][-2:] == ["Switch", "Diode"]


def test_a_second_mosfet_takes_the_diode_s_place_and_its_drop() -> None:
    rail = _buck(aux.entered({"gate_rail": {"build": "sync", "henry": 47e-6, "switch": LOW, "rectifier": LOW}})[
        "gate_rail"])  # fmt: skip
    low = _part(rail, "rectifier")
    # Its channel carries the 1 A for three quarters of the period but for two dead times of 20 ns
    # (2 % of it), when its body diode drops the usual 0.8 V at the 1.006 A the ripple's rms is.
    ripple = 12 * 0.75 / (47e-6 * 500e3)
    rms = math.sqrt(1 + ripple**2 / 12)
    assert low["conduction"] == pytest.approx(0.1 * rms**2 * (0.75 - 0.02) + 0.02 * rms * 0.8, rel=1e-6)
    assert low["conduction"] == pytest.approx(0.0900, abs=1e-4)
    assert low["gate"] == pytest.approx(0.030, rel=1e-9)
    assert rail.loss < _buck(aux.How(henry=47e-6, stage=auxstage.Stage("diode", from_figures(LOW)))).loss


def test_a_flyback_s_typed_mosfet_turns_on_in_the_valley_and_off_against_the_spike() -> None:
    ask = fb.Ask((290.0, 358.0), ((15.0, 0.12), (5.0, 0.34)), 450.0, 40.0)
    built = fb.built(ask)
    stage = auxstage.Stage("diode", from_figures(HIGH), auxstage.Diode("typed 60 V 1 A Schottky diode", 60, 1, 0.4, 5))
    made, at = auxstage.flyback(stage, ask, built)
    high = built.at[1]  # at 358 V: 65 kHz, a 0.137 A peak for 16.2 % of the period, 193 V reflected
    assert (high.f, built.reflected) == (65e3, pytest.approx(193.33, abs=0.01))
    assert (high.i_peak, high.duty) == (pytest.approx(0.13683, abs=1e-5), pytest.approx(0.16201, abs=1e-5))
    # Conduction: 3 Ω · 0.13683² A² · 0.16201 / 3 = 3.03 mW on the primary's triangle from nought.
    conduction = 3.0 * high.i_peak**2 * high.duty / 3
    assert conduction == pytest.approx(0.003033, abs=1e-6)
    # Turn-on in the valley, 358 − 193.33/2 = 261.3 V, with no current: its output charge there,
    # 10 nC·√(261.3/100) = 16.17 nC, times the valley: 4.225 µJ. Turn-off at the peak against
    # 358 + 1.5·193.33 = 648 V: ½·648 V·0.13683 A·1.8 ns = 79.8 nJ. Together at 65 kHz: 279.8 mW.
    valley = 358 - built.reflected / 2
    e_on = 10e-9 * math.sqrt(valley / 100) * valley
    e_off = 0.5 * (358 + 1.5 * built.reflected) * high.i_peak * T_OFF
    assert (e_on + e_off) * 65e3 == pytest.approx(0.27979, abs=1e-5)
    # The gate: 8 nC at 10 V and 65 kHz, 5.2 mW; each output's diode drops 0.4 V on its current.
    assert at[1].switch == pytest.approx(conduction + (e_on + e_off) * 65e3 + 8e-9 * 10 * 65e3, rel=1e-6)
    assert at[1].rectifiers == pytest.approx(0.4 * (0.12 + 0.34), rel=1e-9)
    assert made.drive == pytest.approx(0.0052, rel=1e-9)
    # The transformer and the clamp stay the class's.
    assert (at[1].clamp, at[1].transformer) == (high.clamp, high.transformer)
    switch = next(p for p in made.parts if p["role"] == "switch")
    assert switch["tj"] == pytest.approx(40 + (conduction + 0.27979) * 43, abs=0.01)


def test_a_part_under_rated_in_voltage_fails_with_the_number_and_the_fix() -> None:
    small = from_figures(LOW | {"part_number": "typed 60 V MOSFET", "v_rated": 60})
    rail = _buck(aux.How(stage=auxstage.Stage("diode", small)), v_in=(44.0, 54.0))
    assert rail.level == guard.Level.fail
    said = next(c.message for c in rail.checks if c.topic == "switch voltage")
    assert said == ("its switch (typed 60 V MOSFET) sees 54 V, against 80 % of the 60 V it is rated for: 6 V over; "
                    "take a part rated 80 V or more")  # fmt: skip
    # A flyback's switch is held against the input, the reflected voltage and the clamp's spike.
    d = aux.Drive("igbt", 0, 50e-9, 15, 0, 16e3, 6, 3, 0.9, 0, 290, 358)
    low = from_figures(HIGH | {"part_number": "typed 600 V MOSFET", "v_rated": 600})
    fly = aux.tree(d, entered={"flyback": aux.How(stage=auxstage.Stage("sync", low))}).rails[0]
    said = next(c.message for c in fly.checks if c.topic == "switch voltage")
    assert said == ("its switch (typed 600 V MOSFET) sees 648 V (the 358 V input, 193 V reflected and the clamp's "
                    "spike at 1.5 times it), against 90 % of the 600 V it is rated for: 108 V over; take a part "
                    "rated 800 V or more")  # fmt: skip
    assert fly.level == guard.Level.fail and not any(c.topic == "switch" for c in fly.checks)


def test_a_hot_part_is_a_caution_and_says_what_cools_it() -> None:
    # 3.5 Ω carrying the ampere for a quarter of the period loses 0.89 W on top of its edges: in
    # 85 °C air on 43 K/W it settles within 25 °C of the 150 °C it is rated for.
    hot = from_figures(LOW | {"part_number": "typed 3.5 Ω MOSFET", "rds_on": 3500, "rds_on_hot": 3500, "i_rated": 2,
                              "tj_max": 150})  # fmt: skip
    rail = _buck(aux.How(henry=47e-6, stage=auxstage.Stage("diode", hot)), t_air=85.0)
    check = next(c for c in rail.checks if c.topic == "switch temperature")
    tj = 85 + (3.5 * (1 + (12 * 0.75 / 23.5) ** 2 / 12) * 0.25 + 0.1567) * 43
    assert _part(rail, "switch")["tj"] == pytest.approx(tj, abs=0.05) and 125 < tj < 150
    assert check.level == guard.Level.caution
    assert check.message.endswith("within 25 °C of it; a part of lower on-resistance or less charge, or more copper "
                                  "under it, cools it")  # fmt: skip
    assert rail.tj == pytest.approx(tj, abs=0.05)


# The drives the default is held on: a 48 V pack (bucks) and a rectified mains with a relay (a flyback).
PACK = aux.Drive("mosfet", 0.0, 60e-9, 12.0, 0.0, 20e3, 6, 3, 0.9, 0.0, 44.0, 54.0)
MAINS = aux.Drive("igbt", 0.0, 80e-9, 15.0, 0.0, 16e3, 6, 3, 0.9, 0.0, 290.0, 358.0, coil=0.4, store=100e-6)


@pytest.mark.parametrize("d", [PACK, MAINS])
def test_the_integrated_converter_is_what_it_was_and_the_proposed_parts_pass(d: aux.Drive) -> None:
    usual = aux.tree(d)
    assert all(r.stage is None for r in usual.rails)
    asked = aux.tree(d, entered=aux.entered({r.id: {"build": "integrated"} for r in usual.rails}))
    assert [(r.loss, r.tj, [c.message for c in r.checks]) for r in asked.rails] == [
        (r.loss, r.tj, [c.message for c in r.checks]) for r in usual.rails
    ]
    beside = auxparts.builds(lambda how: aux.tree(d, entered=how), {}, usual)
    assert set(beside) == {r.id for r in usual.rails if r.kind in ("buck", "flyback")}
    for rail, rows in beside.items():
        assert [(b["id"], b["taken"], b["proposed"]) for b in rows] == [
            ("integrated", True, True), ("diode", False, False), ("sync", False, False)]  # fmt: skip
        assert rows[0]["loss"] == next(r.loss for r in usual.rails if r.id == rail)
        # A part proposed by rule passes with nothing to act on, and is named by its class alone.
        assert all(b["level"] == guard.Level.ok for b in rows), rail
        for build in ("diode", "sync"):
            made = aux.tree(d, entered=aux.entered({rail: {"build": build}}))
            mine = next(r for r in made.rails if r.id == rail)
            assert made.level == guard.Level.ok and mine.stage is not None
            assert all(p["proposed"] and p["name"].startswith("made-up ") for p in mine.stage["parts"])
            assert made.drawn == pytest.approx(made.loads + sum(r.loss for r in made.rails))


def test_what_cannot_be_built_is_refused_in_words() -> None:
    with pytest.raises(Refusal, match="built as one of integrated, diode, sync"):
        aux.entered({"gate_rail": {"build": "resonant"}})
    with pytest.raises(Refusal, match="an integrated converter, whose switches are inside it"):
        aux.entered({"gate_rail": {"switch": LOW}})
    with pytest.raises(Refusal, match="gate-drain charge is needed"):
        aux.entered({"gate_rail": {"build": "diode", "switch": {k: v for k, v in LOW.items() if k != "q_gd"}}})
    with pytest.raises(Refusal, match="its v_f lies between"):
        aux.entered({"gate_rail": {"build": "diode", "rectifier": SCHOTTKY | {"v_f": 50}}})
    with pytest.raises(Refusal, match="no part is held here by a name"):
        aux.entered({"gate_rail": {"build": "sync", "switch": "my-part"}})
    held = aux.entered({"gate_rail": {"build": "sync", "switch": "my-part"}}, lambda name: from_figures(LOW))
    assert held["gate_rail"].stage.switch.part_number == "typed 100 V MOSFET"
    with pytest.raises(Refusal, match="a three_level is an integrated part here"):
        _buck(aux.How(way="three_level", stage=auxstage.Stage("diode")))
    slow = from_figures(LOW | {"v_th": 9, "v_plateau": 11, "q_g_v": 18})
    with pytest.raises(Refusal, match="drives a gate to 10 V, and the typed 100 V MOSFET's plateau lies at 11 V"):
        _buck(aux.How(stage=auxstage.Stage("diode", slow)))


def test_every_application_passes_on_the_proposed_parts_whichever_way_a_rail_is_built(tmp_path) -> None:
    from test_path import opened

    from motionsim import page
    from motionsim.service.path import path
    from motionsim.service.workspace import USES

    ws = page.Workspace(tmp_path)
    for key in USES:
        data = opened(key, ws)
        usual = path(data, ws)
        asked = path(data, ws, builds=True)
        (aux_,) = [s for s in asked["stages"] if s["id"] == "aux"]
        switching = [r for r in aux_["rails"] if "builds" in r]
        assert switching and all(r["kind"] in ("buck", "flyback") for r in switching), key
        # The builds are beside the answer, never in it: asked without them it is the answer it was.
        for r in switching:
            del r["builds"]
        assert asked == usual, key
        for build in ("diode", "sync"):
            made = path(data | {"supplies": {r["id"]: {"build": build} for r in switching}}, ws)
            (mine,) = [s for s in made["stages"] if s["id"] == "aux"]
            raised = [c for r in mine["rails"] for c in r["checks"] if c["level"] != "ok"]
            assert made["level"] == "ok" and not raised, (key, build, raised)
            assert all(r["stage"]["build"] == build for r in mine["rails"] if r["id"] in {x["id"] for x in switching})
