"""The small supplies of a drive, held to figures worked out by hand: a bootstrap's charge, droop
and refresh, a gate drive's power, a buck's losses and the rails' choice by the bus."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from motionsim import guard
from motionsim.errors import Refusal
from motionsim.power import auxrail as aux

# A 48 V joint's MOSFET bridge: six switches of 100 nC, driven 0 to 12 V at 20 kHz, the high side
# on at most 95 % of a period; the pack sags to 36 V at its cut-off and reaches 54.6 V full.
JOINT = aux.Drive("mosfet", 0.0, 100e-9, 12.0, 0.0, 20e3, 6, 3, 0.95, 0.0, 36.0, 54.6)


def test_a_gate_drive_gives_each_gate_its_charge_every_period() -> None:
    # 100 nC × 12 V × 20 kHz × 6 switches = 0.144 W.
    assert aux.gate_power(JOINT) == pytest.approx(0.144)


def test_a_bootstrap_is_sized_to_its_droop_and_settles_above_the_lockout() -> None:
    boot = aux.bootstrap(JOINT)
    # Each period it gives the gate 100 nC and the driver 0.3 mA for 47.5 µs, 14.25 nC: 114.25 nC.
    # Ten times that over 0.3 V is 3.81 µF; the next E6 value is 4.7 µF, which loses 24.3 mV.
    assert boot.said.startswith("4.7 µF")
    assert "24 mV" in boot.said
    # Refreshed for 2.5 µs through 2 Ω × 4.7 µF = 9.4 µs: 1 − e^(−2.5/9.4) = 23.4 % a period comes
    # back, so it settles 24.3 mV / 0.234 = 104 mV under 12 − 0.7 = 11.3 V: 11.2 V, over the
    # lockout of a driver chosen for 12 V, 70 % of it: 8.4 V.
    settled = 11.3 - (114.25e-9 / 4.7e-6) / (1 - math.exp(-2.5e-6 / 9.4e-6))
    assert f"{settled:.2f} V" in boot.checks[0].message
    assert boot.level == guard.Level.ok


def test_a_high_side_held_on_empties_its_bootstrap() -> None:
    held = aux.bootstrap(aux.Drive(**{**JOINT.__dict__, "held_on": 1.0}))
    # 4.7 µF from 11.3 V down to the 8.4 V lockout at 0.3 mA: 4.7e-6 × 2.9 / 3e-4 = 45.4 ms.
    (hold,) = [c for c in held.checks if c.topic == "hold"]
    assert "45.4 ms" in hold.message and hold.level == guard.Level.fail


def test_a_low_bus_feeds_bucks_and_a_high_one_a_flyback() -> None:
    low = aux.tree(JOINT)
    assert [r.kind for r in low.rails] == ["buck", "buck", "ldo", "bootstrap"]
    assert low.gate == "bootstrap" and low.level == guard.Level.ok
    car = aux.Drive("sic", 600.0, 1.2e-6, 18.0, -4.0, 10e3, 6, 3, 0.95, 0.0, 550.0, 820.0)
    high = aux.tree(car)
    assert [r.kind for r in high.rails] == ["flyback", "ldo", "isolated"]
    assert high.gate == "isolated" and "SiC" in high.why


def test_the_gate_rail_sags_out_of_regulation_when_the_pack_falls_too_far() -> None:
    # A pack sagging to 12 V cannot hold a 12 V rail through a buck: it needs 12/0.95 + a drop.
    sagged = aux.tree(aux.Drive(**{**JOINT.__dict__, "v_bus_min": 12.0}))
    (gate,) = [r for r in sagged.rails if r.id == "gate_rail"]
    (inp,) = [c for c in gate.checks if c.topic == "input"]
    assert inp.level == guard.Level.fail and "falls to 12 V" in inp.message


def test_a_buck_s_loss_is_its_conduction_its_switching_and_its_own_draw() -> None:
    rail = aux.buck("x", "x", (36.0, 54.6), aux.Output(12.0, 0.5, []), 40.0, aux.How("buck"))
    # 0.5² × 0.15 + 54.6 × 0.5 × 10 ns × 500 kHz + 2 mA × 54.6 = 0.0375 + 0.1365 + 0.1092 = 0.2832 W
    # in the regulator, which alone heats its junction; its inductor's loss is the rail's too.
    assert rail.loss == pytest.approx(0.0375 + 0.1365 + 0.1092 + rail.parts[0].loss)
    assert 0.0 < rail.parts[0].loss <= 0.04 * 12.0 * 0.5
    assert rail.tj == pytest.approx(40 + 0.2832 * 40)


def test_a_linear_regulator_burns_what_it_drops() -> None:
    rail = aux.ldo("x", "x", 5.0, aux.Output(3.3, 0.15, []), 40.0)
    # 1.7 V × 0.15 A + 1 mA × 5 V = 0.26 W, 15.6 K over the air at 60 K/W.
    assert rail.loss == pytest.approx(0.26)
    assert rail.tj == pytest.approx(55.6)
    too_close = aux.ldo("x", "x", 3.6, aux.Output(3.3, 0.15, []), 40.0)
    assert too_close.level == guard.Level.fail


# A mains drive's bridge: six IGBTs of 60 nC driven 0 to 15 V at 16 kHz, on a link between 263 V
# (the low line) and 358 V.
DRUM = aux.Drive("igbt", 0.0, 60e-9, 15.0, 0.0, 16e3, 6, 3, 0.95, 0.0, 263.0, 358.0)


def test_the_mains_relay_s_coil_is_held_from_the_gate_drive_rail() -> None:
    plain = aux.tree(DRUM).rails[0]
    held = aux.tree(aux.Drive(**{**DRUM.__dict__, "coil": 0.4})).rails[0]
    # 0.4 W at 15 V is 26.7 mA more on the flyback's 15 V output, which loses more for it: its
    # rectifier 0.5 V × 26.7 mA, and its clamp and its switch their share.
    assert "relay coil" in held.feeds and "relay coil" not in plain.feeds
    assert held.i_out - plain.i_out == pytest.approx(0.4 / 15)
    assert 0.5 * 0.4 / 15 < held.loss - plain.loss < 0.25 * 0.4
    # A gate driven at 5 V cannot hold a coil: it gets a 12 V buck of its own from the bus.
    low = aux.tree(aux.Drive(**{**JOINT.__dict__, "v_on": 5.0, "coil": 0.4}))
    (own,) = [r for r in low.rails if r.id == "rail_coil"]
    assert own.v_out == 12.0 and own.i_out == pytest.approx(0.4 / 12)


def test_the_link_keeps_the_supplies_up_through_a_missing_mains_period() -> None:
    # 470 µF from 263 V down to the 70 V a flyback starts from: ½ × 470e-6 × (263² − 70²) = 15.1 J.
    stored = 0.5 * 470e-6 * (263.0**2 - 70.0**2)
    fed = aux.tree(aux.Drive(**{**DRUM.__dict__, "store": 470e-6})).rails[0]
    (check,) = [c for c in fed.checks if c.topic == "hold-up"]
    drawn = fed.v_out * fed.i_out + fed.loss
    assert f"{stored / drawn:.3g} s" in check.message and check.level == guard.Level.ok
    # 1 µF holds 32 mJ: at the same draw it is short of 20 ms, and said.
    thin = aux.tree(aux.Drive(**{**DRUM.__dict__, "store": 1e-6})).rails[0]
    (short,) = [c for c in thin.checks if c.topic == "hold-up"]
    assert 0.5e-6 * (263.0**2 - 70.0**2) / drawn < 0.02 and short.level == guard.Level.caution
    # A pack has no dip to ride through: nothing is judged.
    assert not [c for r in aux.tree(JOINT).rails for c in r.checks if c.topic == "hold-up"]


def test_a_high_side_held_on_at_rest_is_never_refreshed() -> None:
    import math

    rest = aux.bootstrap(aux.Drive(**{**JOINT.__dict__, "held_on": math.inf}))
    (hold,) = [c for c in rest.checks if c.topic == "hold"]
    assert hold.level == guard.Level.fail and "no end" in hold.message


def test_every_high_side_s_isolated_bias_is_counted() -> None:
    car = aux.Drive("sic", 600.0, 1.2e-6, 18.0, -4.0, 10e3, 6, 3, 0.95, 0.0, 550.0, 820.0)
    bias = aux.isolated(car)
    # One high side: 1.2 µC × 22 V × 10 kHz + 0.3 mA × 18 V = 0.2694 W; three of them at 75 %
    # lose 3 × 0.2694 / 3 = 0.2694 W.
    each = 1.2e-6 * 22 * 10e3 + 0.3e-3 * 18
    assert bias.loss == pytest.approx(3 * each * (1 / 0.75 - 1))
    assert bias.efficiency == pytest.approx(0.75)


def test_the_supplies_draw_what_their_loads_use_and_what_their_rails_lose() -> None:
    t = aux.tree(JOINT)
    # The gates' charge 0.144 W and their drivers' 6 × 0.3 mA × 12 V; the logic 3.3 V × 0.15 A
    # and 5 V × 0.19 A.
    loads = 0.144 + 6 * 0.3e-3 * 12 + 3.3 * 0.15 + 5.0 * 0.19
    assert t.loads == pytest.approx(loads)
    assert t.drawn == pytest.approx(loads + sum(r.loss for r in t.rails))


def test_a_product_s_other_stages_are_driven_from_the_same_rail_each_with_its_own_high_sides() -> None:
    boost = aux.Drive("sic", 0.0, 80e-9, 18.0, -4.0, 50e3, 4, 2, 0.95, 0.0, 36.0, 54.6, name="boost")
    alone, both = aux.tree(JOINT), aux.tree(JOINT, more=(boost,))
    # 80 nC × 22 V × 50 kHz × 4 switches = 0.352 W more to the gates, and their drivers' draw.
    assert both.loads - alone.loads == pytest.approx(0.352 + 4 * 0.3e-3 * 18)
    (own,) = [r for r in both.rails if r.id == "isolated_boost"]
    assert own.name.endswith(", boost") and own.feeds == ["boost's high-side gate drivers"]
    assert [r.id for r in alone.rails] == [r.id for r in both.rails if r.id != "isolated_boost"]


FED = ((36.0, 54.6), aux.Output(12.0, 0.5, []))


def test_a_three_level_buck_s_inductor_sees_half_the_input_at_twice_the_frequency() -> None:
    from motionsim.power import buckfilter

    rail = aux.buck("x", "x", *FED, 40.0, aux.How("three_level"))
    coil = buckfilter.proposed(buckfilter.Ask((18.0, 27.3), 12.0, 0.5, 1e6, 40.0))
    assert rail.way == "three_level" and rail.figures["henry"] == coil.henry
    # At 54.6 V: 0.5² × 0.15 Ω; half of 54.6 × 0.5 × 10 ns × 500 kHz; 1.5 × 2 mA × 54.6 V.
    assert rail.loss == pytest.approx(0.0375 + 0.06825 + 0.1638 + coil.loss[1])
    # The flying capacitor carries 0.5 A for half a period within 5 % of 27.3 V: 366 nF, so 470 nF.
    (flying,) = [p for p in rail.parts if p.id == "flying"]
    assert flying.said.startswith("470 nF of ceramic rated 50 V") and flying.volume == pytest.approx(
        6e-7 * 470e-9 * 2500
    )
    assert rail.volume == pytest.approx(coil.volume + flying.volume)


def test_a_divider_ahead_halves_the_input_at_its_class_s_efficiency() -> None:
    from motionsim.power import buckfilter

    rail = aux.buck("x", "x", *FED, 40.0, aux.How("divided"))
    coil = buckfilter.proposed(buckfilter.Ask((18.0, 27.3), 12.0, 0.5, 500e3, 40.0))
    # 0.5² × 0.15 Ω; a quarter of 54.6 × 0.5 × 10 ns × 500 kHz; 2 × 2 mA × 54.6 V.
    inside = 0.0375 + 0.034125 + 0.2184 + coil.loss[1]
    assert rail.loss == pytest.approx(inside + (6.0 + inside) * (1 / 0.98 - 1))


def test_the_way_with_the_best_score_is_proposed_and_the_others_stand_beside_it() -> None:
    rail = aux.buck("x", "x", *FED, 40.0)
    common = aux.buck("x", "x", *FED, 40.0, aux.How("buck"))
    # About the same loss in a quarter of the room: the three-level buck is proposed and taken.
    assert [(c.id, c.taken, c.proposed) for c in rail.beside] == [
        ("three_level", True, True), ("buck", False, False), ("divided", False, False),
    ]  # fmt: skip
    assert [(c.id, c.taken, c.proposed) for c in common.beside] == [
        ("buck", True, False), ("three_level", False, True), ("divided", False, False),
    ]  # fmt: skip
    # A score is the loss and half the room, each against the common way's.
    by = {c.id: c for c in rail.beside}
    assert by["buck"].score == pytest.approx(1.5)
    assert by["three_level"].score == pytest.approx(rail.loss / common.loss + 0.5 * rail.volume / common.volume)
    assert by["three_level"].score < by["buck"].score < by["divided"].score
    assert by["buck"].loss == common.loss and by["buck"].said.endswith("the common way")
    # Why, in a line: what the taken way gives against the common one; chosen back, what the
    # proposal would give against it. The same figures, said from either side.
    figures = f"{common.loss - rail.loss:.2f} W less, {1e9 * rail.volume:.0f} mm³ of passives against 258 mm³"
    assert rail.why == f"proposed over the common synchronous buck: {figures}"
    assert common.why == f"chosen; the proposed three-level buck would give {figures}"
    assert 0.04 < common.loss - rail.loss < 0.06 and 1e9 * common.volume == pytest.approx(258, abs=0.5)
    alone = aux.buck("x", "x", (10.0, 10.0), aux.Output(5.0, 0.34, []), 40.0)
    assert alone.why == "proposed: the common way, and no other scores better here"
    # From 10 V, half the input cannot hold 5 V: the two ways that halve it stand beside, said
    # not to pass, and neither is proposed.
    beside = aux.buck("x", "x", (10.0, 10.0), aux.Output(5.0, 0.34, []), 40.0).beside
    assert [(c.id, c.passes, c.proposed) for c in beside] == [
        ("buck", True, True), ("three_level", False, False), ("divided", False, False),
    ]  # fmt: skip
    assert all(c.said.startswith("does not pass here: its input, halved, falls to 5 V") for c in beside[1:])


def test_a_value_entered_is_held_on_every_way_and_the_best_way_of_using_it_is_proposed() -> None:
    out = aux.Output(12.0, 0.2, [])
    free = aux.buck("gate_rail", "x", (36.0, 58.0), out, 40.0)
    held = aux.buck("gate_rail", "x", (36.0, 58.0), out, 40.0, aux.How("", 1e-3, None))
    # Nothing was chosen: what is taken is what is proposed, and it carries the inductance entered.
    assert held.figures["henry"] == 1e-3 and free.figures["henry"] != 1e-3
    assert [c.id for c in held.beside if c.taken] == [c.id for c in held.beside if c.proposed] == [held.way]
    assert held.why.startswith("proposed")
    # A way chosen beside it keeps the same inductance.
    mine = aux.buck("gate_rail", "x", (36.0, 58.0), out, 40.0, aux.How("divided", 1e-3, None))
    assert mine.way == "divided" and mine.figures["henry"] == 1e-3 and mine.why.startswith("chosen; the proposed")


def test_where_no_way_passes_every_way_still_stands_beside_and_none_is_called_better() -> None:
    # 12 V from a bus that falls to 11 V: no step-down holds it.
    rail = aux.buck("x", "x", (11.0, 30.0), aux.Output(12.0, 0.2, []), 40.0, aux.How("divided"))
    assert rail.why == "no way of making it passes here"
    assert [(c.id, c.taken, c.passes) for c in rail.beside] == [
        ("divided", True, False), ("buck", False, False), ("three_level", False, False),
    ]  # fmt: skip
    assert [c.id for c in rail.beside if c.proposed] == ["buck"]


def test_an_active_clamp_is_proposed_on_a_flyback_and_the_clamp_that_burns_stands_beside() -> None:
    def flyback(way: str = "") -> aux.Rail:
        return aux.flyback((263.0, 358.0), [(15.0, 0.1), (5.0, 0.34)], 40.0, [], aux.How(way))

    proposed, clamped = flyback(), flyback("clamped")
    assert proposed.way == "active_clamp" and proposed.loss < 0.8 * clamped.loss
    said = proposed.beside[1].said
    assert f"{clamped.loss - proposed.loss:.2f} W more" in said and "mm³" not in said  # the same passives
    assert clamped.beside[1].proposed and " W less" in clamped.beside[1].said


def test_an_inductor_and_capacitors_entered_are_taken_as_given_and_judged() -> None:
    rail = aux.buck("x", "x", (10.0, 10.0), aux.Output(5.0, 0.34, []), 40.0, aux.How("", 4.7e-6, 4.7e-6))
    # 5 V × ½ / (4.7 µH × 500 kHz) = 1.064 A of ripple; on 0.6 × 4.7 µF and 5 mΩ: 94.3 + 5.3 mV.
    assert rail.figures["henry"] == 4.7e-6 and rail.figures["farad"] == 4.7e-6
    assert rail.figures["ripple"] == pytest.approx(1.0638 / (8 * 500e3 * 2.82e-6) + 1.0638 * 5e-3, rel=1e-4)
    assert {c.topic for c in rail.checks if c.level == guard.Level.fail} == {"ripple", "load step"}


def test_what_is_entered_for_the_rails_is_read_or_refused_in_words() -> None:
    assert aux.entered(None) == {}
    assert aux.entered({"rail_5": {"way": "three_level", "henry": 1e-5}}) == {"rail_5": aux.How("three_level", 1e-5)}
    for bad in ("x", {"rail_5": 3}, {"rail_5": {"turns": 3}}, {"rail_5": {"henry": -1}}, {"rail_5": {"farad": "big"}}):
        with pytest.raises(Refusal):
            aux.entered(bad)
    with pytest.raises(Refusal, match="buck, three_level, divided"):
        aux.buck("x", "x", *FED, 40.0, aux.How("resonant"))
    # Values entered with no way are the proposed way's.
    assert aux.buck("x", "x", *FED, 40.0, aux.How("", 1e-4)).way == "three_level"


def test_a_way_entered_for_one_rail_changes_that_rail_alone() -> None:
    usual, mine = aux.tree(JOINT), aux.tree(JOINT, entered={"gate_rail": aux.How("buck")})
    assert [r.way for r in usual.rails][:2] == ["three_level", "three_level"]
    assert [r.way for r in mine.rails][:2] == ["buck", "three_level"]
    assert [r.loss for r in mine.rails[2:]] == [r.loss for r in usual.rails[2:]]
    assert mine.loads == usual.loads


def test_the_rails_come_up_in_order_and_the_gates_after_the_logic() -> None:
    # 12 V gates: their driver's lockout, 8.4 V, lies over the 5.26 V where the 5 V buck starts.
    assert aux.tree(JOINT).sequence == [
        # Made three-level, its switches see half the bus: 12 V / 0.95 / 0.5 = 25.3 V.
        "Buck to 12 V starts once the bus passes 25.3 V", "5 V follows, then 3.3 V once 5 V passes 3.8 V",
        "the gate drivers are let go at 8.4 V on their rail, after the logic is up (with 5.26 V on it)",
    ]  # fmt: skip
    # 5 V gates share the logic's rail: the lockout, 3.5 V, lies under 3.8 V.
    gan = aux.Drive("gan", 0.0, 5e-9, 5.0, 0.0, 100e3, 6, 3, 0.95, 0.0, 18.0, 25.2)
    assert "held off by the controller's reset" in aux.tree(gan).sequence[2]


def test_a_high_side_s_supply_draws_what_it_loses_through_the_rail_that_feeds_it() -> None:
    sic = replace(JOINT, technology="sic")  # SiC parts: each high side has an isolated bias, which loses
    t = aux.tree(sic)
    gate, five, top = t.rails[0], t.rails[1], t.rails[-1]
    assert gate.id == "gate_rail" and five.id == "rail_5" and top.kind == "isolated" and top.loss > 0
    # The gate-drive rail gives the gates' power, the drivers' own draw, the 5 V buck's input
    # and what the high sides' supply loses.
    gates = aux.gate_power(sic) + aux.DRIVER_IQ * sic.v_on * sic.switches
    given = gates + 5.0 * five.i_out + five.loss + top.loss
    assert gate.v_out * gate.i_out == pytest.approx(given, rel=1e-9)
    # Counted once: what the supplies draw is their loads and every rail's loss.
    assert t.drawn == pytest.approx(t.loads + sum(r.loss for r in t.rails), rel=1e-12)


# A mains washer's IGBT bridge: 15 V gates, the bus between the low line's 290 V and 373 V,
# a relay's coil on the gate-drive rail and a link that holds the supplies through a dip.
WASHER = aux.Drive("igbt", 0.0, 120e-9, 15.0, 0.0, 16e3, 6, 3, 0.95, 0.0, 290.0, 373.0, coil=0.4, store=470e-6)


def _own(rail: str, **figures: object) -> dict[str, aux.How]:
    return aux.entered({rail: {"own": figures}})


def test_nothing_entered_is_today_s_supplies_exactly() -> None:
    for d in (JOINT, WASHER, replace(JOINT, technology="gan", v_on=5.0, q_g=5e-9)):
        usual, empty = aux.tree(d), aux.tree(d, entered=aux.entered({}))
        assert [(r.id, r.kind, r.loss, r.said, [c.message for c in r.checks]) for r in usual.rails] == [
            (r.id, r.kind, r.loss, r.said, [c.message for c in r.checks]) for r in empty.rails
        ]
        assert usual.sequence == empty.sequence and usual.drawn == empty.drawn and not any(r.own for r in usual.rails)


def test_a_bought_in_supply_on_the_bus_is_judged_with_our_checks_and_said_to_be_yours() -> None:
    mine = aux.tree(WASHER, entered=_own("flyback", v_out=15, amps=0.3, efficiency=0.8, v_in_min=85, v_in_max=400))
    first = mine.rails[0]
    assert first.id == "flyback" and first.kind == "own" and first.own is not None
    # One output: the gates' rail; 5 V by a buck from it and 3.3 V from 5 V, as on a low bus.
    assert [r.id for r in mine.rails[:3]] == ["flyback", "rail_5", "rail_33"]
    assert "your figures, judged with our checks" in first.said and first.why == "your figures, judged with our checks"
    assert any("your figures, judged with our checks" in a for a in mine.assumed)
    # Its loss at 80 %: what it gives × (1/0.8 − 1), counted in what the supplies draw.
    assert first.loss == pytest.approx(15 * first.i_out * 0.25)
    assert mine.drawn == pytest.approx(mine.loads + sum(r.loss for r in mine.rails), rel=1e-12)
    assert {c.topic: c.level for c in first.checks} == {"rating": guard.Level.ok, "lockout": guard.Level.ok,
                                                       "input": guard.Level.ok, "voltage": guard.Level.ok,
                                                       "loss": guard.Level.ok, "hold-up": guard.Level.ok}  # fmt: skip
    # It starts from its least input: 85 V, where the hold-up and the order of the rails begin.
    assert mine.sequence[0] == "Your supply, 15 V starts once the bus passes 85 V"


def test_an_own_supply_loaded_past_its_rating_fails_with_the_number_its_limit_and_the_fix() -> None:
    usual = aux.tree(WASHER, entered=_own("flyback", v_out=15, amps=10, efficiency=0.8, v_in_min=85, v_in_max=400))
    drawn = usual.rails[0].i_out
    rated = 0.5 * drawn  # rated for half what its loads draw
    mine = aux.tree(WASHER, entered=_own("flyback", v_out=15, amps=rated, efficiency=0.8, v_in_min=85, v_in_max=400))
    (rating,) = [c for c in mine.rails[0].checks if c.topic == "rating"]
    assert rating.level == guard.Level.fail and mine.level == guard.Level.fail
    assert f"{1e3 * drawn:.0f} mA" in rating.message and "200 %" in rating.message
    assert f"{1e3 * rated:.0f} mA it is rated for" in rating.message
    # The fix: one rated for what is drawn over 80 %.
    assert f"take one rated for {1e3 * drawn / 0.8:.0f} mA or more" in rating.message
    # Between 80 % and all of it: a caution, with the rating that keeps the margin.
    near = aux.tree(WASHER, entered=_own("flyback", v_out=15, amps=drawn / 0.9, efficiency=0.8, v_in_min=85,
                                         v_in_max=400))  # fmt: skip
    assert [c.level for c in near.rails[0].checks if c.topic == "rating"] == [guard.Level.caution]


def test_an_own_supply_s_input_range_is_judged_against_where_the_bus_goes() -> None:
    narrow = aux.tree(WASHER, entered=_own("flyback", v_out=15, amps=1, efficiency=0.8, v_in_min=300, v_in_max=350))
    found = {c.topic: c for c in narrow.rails[0].checks}
    assert (
        found["input"].level == guard.Level.fail and "falls to 290 V, against its 300 V least" in found["input"].message
    )
    assert "take one whose input reaches down to 290 V" in found["input"].message
    assert found["voltage"].level == guard.Level.fail and "reaches 373 V, against the 350 V" in found["voltage"].message
    # A start voltage over the low line: it drops out there.
    late = aux.tree(WASHER, entered=_own("flyback", v_out=15, amps=1, efficiency=0.8, v_in_min=85, v_in_max=400,
                                         start=300))  # fmt: skip
    (start,) = [c for c in late.rails[0].checks if c.topic == "input"]
    assert start.level == guard.Level.fail and "the 300 V it starts from" in start.message


def test_an_own_gate_rail_is_judged_against_the_drivers_lockout_and_the_gate_drive_voltage() -> None:
    low = aux.tree(JOINT, entered=_own("gate_rail", v_out=5, amps=1, efficiency=0.9, v_in_min=9, v_in_max=60))
    (lock,) = [c for c in low.rails[0].checks if c.topic == "lockout"]
    # 12 V gates: the drivers lock out under 8.4 V; 5 V never lets them go.
    assert lock.level == guard.Level.fail and "8.4 V lockout" in lock.message and "take a 12 V supply" in lock.message
    off = aux.tree(JOINT, entered=_own("gate_rail", v_out=15, amps=1, efficiency=0.9, v_in_min=9, v_in_max=60))
    (lock,) = [c for c in off.rails[0].checks if c.topic == "lockout"]
    assert lock.level == guard.Level.caution and "set the gate drive voltage to 15 V" in lock.message
    # The 5 V buck under it is fed from what the supply gives.
    assert off.rails[1].v_in == (15.0, 15.0)


def test_a_rail_the_product_already_has_is_judged_on_its_load_and_draws_nothing_through_ours() -> None:
    usual = aux.tree(JOINT)
    mine = aux.tree(JOINT, entered=_own("rail_5", v_out=5, amps=2, efficiency=0.85))
    five = next(r for r in mine.rails if r.id == "rail_5")
    assert five.kind == "own" and "a rail the product already has" in five.said
    assert {c.topic: c.level for c in five.checks}["input"] == guard.Level.ok
    # The gate-drive rail no longer feeds 5 V: it gives the gates alone.
    assert "5 V rail" not in mine.rails[0].feeds and mine.rails[0].i_out < usual.rails[0].i_out
    assert mine.sequence[1] == usual.sequence[1]


def test_the_logic_rail_takes_a_voltage_of_your_own_and_is_judged_the_same() -> None:
    low = aux.tree(JOINT, entered=aux.entered({"rail_33": {"volts": 1.8}}))
    logic = next(r for r in low.rails if r.id == "rail_33")
    assert logic.v_out == 1.8 and logic.name == "Linear regulator to 1.8 V" and "1.8 V rail" in low.rails[1].feeds
    # It burns what it drops: (5 − 1.8) V × 150 mA + its own draw.
    assert logic.loss == pytest.approx(3.2 * 0.15 + aux.LDO_IQ * 5.0)
    assert low.sequence[1] == "5 V follows, then 1.8 V once 5 V passes 2.3 V"
    # 5 V logic from 5 V through a linear regulator: nothing across it, under its dropout.
    five = aux.tree(JOINT, entered=aux.entered({"rail_33": {"volts": 5}}))
    (drop,) = [c for c in next(r for r in five.rails if r.id == "rail_33").checks if c.topic == "dropout"]
    assert drop.level == guard.Level.fail


def test_own_figures_are_read_or_refused_in_words() -> None:
    assert _own("rail_5", v_out=5, amps=1, loss=0.2)["rail_5"].own == aux.Own(5.0, 1.0, None, 0.2)
    bad = (
        {"rail_5": {"own": {"v_out": 5}}},  # no rating
        {"rail_5": {"own": {"v_out": 5, "amps": 1}}},  # no efficiency or loss
        {"rail_5": {"own": {"v_out": 5, "amps": 1, "efficiency": 2}}},
        {"rail_5": {"own": {"v_out": 5, "amps": 1, "efficiency": 0.9, "v_in_min": 9}}},  # half a range
        {"rail_5": {"own": {"v_out": 5, "amps": 1, "efficiency": 0.9, "v_in_min": 40, "v_in_max": 9}}},
        {"rail_5": {"own": {"v_out": 5, "amps": 1, "efficiency": 0.9, "colour": "red"}}},
        {"rail_5": {"way": "buck", "own": {"v_out": 5, "amps": 1, "efficiency": 0.9}}},  # both
        {"gate_rail": {"volts": 15}},  # the gate drive voltage is the design's
        {"rail_5": {"volts": 3.3}},
        {"rail_33": {"volts": 12}},
    )
    for x in bad:
        with pytest.raises(Refusal):
            aux.entered(x)
    with pytest.raises(Refusal, match="gate drive voltage"):
        aux.entered({"gate_rail": {"volts": 15}})


def test_own_figures_for_a_rail_this_design_has_not_are_said_unused() -> None:
    t = aux.tree(JOINT, entered=_own("flyback", v_out=15, amps=1, efficiency=0.8, v_in_min=85, v_in_max=400))
    assert [r.kind for r in t.rails[:2]] == ["buck", "buck"]
    assert "your figures for flyback are not used: this design has no such rail" in t.assumed
