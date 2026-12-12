"""A stage's inductors and transformer: built once for what the stage holds for good, their loss
drawn at the stage's input like the switches', and judged at whatever load the stage runs."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from motionsim import front_end as fe
from motionsim import guard, page
from motionsim.power import ac_out, dcdc, system
from motionsim.power.passives import Built, Wound
from motionsim.power.system import steady
from motionsim.recommend import choose_gate_drive
from motionsim.service import unit
from motionsim.service.unit.model import unit_of
from motionsim.service.validate import conditions


@pytest.fixture(scope="module")
def ws():
    return page.Workspace(Path(tempfile.mkdtemp()))


@pytest.fixture(scope="module")
def parts(ws):
    sic, low = ws.device("example-sic-module"), ws.device("example-mosfet-40v")
    hot = {"cooling": "heatsink", "t_ambient": 40, "rth_sink": 0.05, "rth_case_sink": 0.02}
    op = choose_gate_drive(sic, conditions({"v_dc": 800, "f_sw": 50e3} | hot), 300).op
    op_low = choose_gate_drive(low, conditions({"v_dc": 14, "f_sw": 100e3} | hot | {"rth_case_sink": 0.3}), 80).op
    return sic, op, low, op_low


def _boost(parts, power: float, built: Built | None = None) -> dcdc.DcDc:
    sic, op, *_ = parts
    return dcdc.solve(
        dcdc.DcDcOp("buck_boost", 400, 800, power, dcdc.Side(sic, op), phases=2, inductance=200e-6, built=built)
    )


def test_a_buck_boost_draws_what_its_inductors_lose_and_they_pass_at_the_point_asked(parts) -> None:
    s = _boost(parts, 40e3)
    (coils,) = s.wound
    assert coils.id == "inductor" and coils.count == 2 and coils.level == guard.Level.ok
    assert coils.loss > 0 and coils.volume > 0
    assert s.p_wound == coils.loss
    assert s.p_in == pytest.approx(40e3 + s.p_switches + coils.loss)
    assert s.efficiency == pytest.approx(40e3 / s.p_in)
    # Each carries half the battery's current: its peak flux is under the material's, with the tenth it is built over.
    assert coils.figures["b_peak"] < coils.figures["b_max"]
    assert "a tenth over this point" in " ".join(s.notes)


def test_inductors_built_for_a_power_are_the_same_part_at_every_load(parts) -> None:
    built = Built(60e3, 380.0, room=2.0, moving_air=True)
    light, rated, over = (_boost(parts, p, built).wound[0] for p in (10e3, 60e3, 110e3))
    for w in (light, over):
        assert (w.figures["core"], w.figures["turns"], w.figures["gap"]) == (
            rated.figures["core"], rated.figures["turns"], rated.figures["gap"],
        )  # fmt: skip
    assert light.loss < rated.loss < over.loss
    assert light.figures["b_peak"] < rated.figures["b_peak"] < over.figures["b_peak"]
    # At the power it is built for it passes; with twice its peak current kept free, nearly twice that power
    # does not saturate it, and its rise is what is said there.
    assert rated.level == guard.Level.ok
    assert [c.level for c in over.checks if c.topic == "flux"] == [guard.Level.ok]
    assert {c.topic for c in over.checks if c.level != guard.Level.ok} <= {"rise"}
    # With no room kept, the same overload saturates it.
    tight = _boost(parts, 110e3, Built(60e3, 380.0, room=1.0, moving_air=True)).wound[0]
    assert [c.level for c in tight.checks if c.topic == "flux"] == [guard.Level.fail]
    # The air it runs in now moves what it reaches, not what it is.
    hot = _boost(parts, 60e3, Built(60e3, 380.0, room=2.0, moving_air=True, t_now=55.0)).wound[0]
    assert hot.figures["core"] == rated.figures["core"] and "°C" in hot.checks[-1].message
    assert hot.checks[-1].message != rated.checks[-1].message


def test_a_bridge_has_a_transformer_and_a_series_inductor_and_draws_what_they_lose(parts) -> None:
    sic, op, low, op_low = parts
    s = dcdc.solve(dcdc.DcDcOp("dab", 800, 14, 1500, dcdc.Side(sic, op), dcdc.Side(low, op_low, 4), turns=800 / 14))
    transformer, series = s.wound
    assert (transformer.id, series.id) == ("transformer", "series_inductor")
    assert transformer.level == series.level == guard.Level.ok
    assert s.p_in == pytest.approx(1500 + s.p_switches + transformer.loss + series.loss)
    # Whole turns near the ratio asked; a large current on side b's one turn is shared by a matrix.
    ratio = transformer.figures["turns_a"] / transformer.figures["turns_b"] * transformer.figures["matrix"]
    assert ratio == pytest.approx(800 / 14, rel=0.05)
    # The series inductor is the leakage the bridge was sized with.
    assert series.figures["henry"] == pytest.approx(s.magnetic.henry)
    assert "series inductor" in " ".join(s.notes)


def test_the_output_filter_s_inductors_are_built_for_the_rated_output(parts) -> None:
    sic, op, *_ = parts
    out = ac_out.Output(400, 50)
    built = Built(100e3, room=2.0, moving_air=True)

    def at(kw: float) -> ac_out.AcOut:
        return ac_out.solve(ac_out.AcOutOp(sic, out, kw * 1e3, op, v_bus=800, rated_va=100e3, built=built))

    light, full = at(20).wound[0], at(100).wound[0]
    assert (light.id, light.count) == ("filter_inductor", 3)
    assert light.figures["core"] == full.figures["core"] and light.figures["turns"] == full.figures["turns"]
    assert light.loss < full.loss and full.level == guard.Level.ok
    assert at(100).p_loss == pytest.approx(at(100).stage.p_inverter + full.loss)
    # Power coming back loses the same way: less reaches the bus than the loads give.
    back = ac_out.solve(ac_out.AcOutOp(sic, out, -50e3, op, v_bus=800, rated_va=100e3, built=built))
    assert -back.p_in == pytest.approx(50e3 - back.stage.p_inverter - back.p_wound)


def test_a_front_end_s_inductor_is_one_part_through_its_passes(parts, ws) -> None:
    sic = ws.device("example-sic")
    op = choose_gate_drive(sic, conditions({"v_dc": 390, "f_sw": 65e3, "cooling": "heatsink", "t_ambient": 40,
                                            "rth_sink": 1.0, "rth_case_sink": 0.3}), 12).op  # fmt: skip
    line = fe.Mains(230.0, 50.0, 1)
    r = fe.solve(sic, line, "boost", 1500.0, op)
    (coil,) = r.wound
    # Sized for the ripple at the power asked, before the stage's own loss is drawn.
    i_peak = 2**0.5 * 1500.0 / 230.0
    assert r.inductor.henry == pytest.approx(
        fe.stage._boost(line, r.v_dc, 1500.0, r.f_sw, sic, fe.stage._Cells(1, None)).inductor.henry
    )
    assert r.inductor.i_peak > i_peak  # the loss drawn and half the ripple on it
    assert coil.figures["henry"] == r.inductor.henry
    # Its ripple is kept at 24 instants of the mains' period, each with its own duty.
    assert r.inductor.profile is not None and len(r.inductor.profile) == 24
    assert max(p[0] for p in r.inductor.profile) <= r.inductor.ripple * (1 + 1e-9)
    # Built for a named power it is the same at two loads.
    built = Built(2000.0)
    a, b = (
        fe.solve(sic, line, "boost", p, op, fe.Chosen(inductance=1e-3, built=built)).wound[0] for p in (800.0, 1800.0)
    )
    assert (a.figures["core"], a.figures["turns"]) == (b.figures["core"], b.figures["turns"]) and a.loss < b.loss


def test_a_wound_part_s_checks_are_the_unit_s_limits() -> None:
    w = Wound("inductor", "inductors", 2, 10.0, 1e-3, "said", {}, (
        guard.Check(guard.Level.fail, "flux", "900 mT", "magnetics"),
        guard.Check(guard.Level.caution, "rise", "70 K", "magnetics"),
    ))  # fmt: skip
    out: list[system.Limit] = []
    steady.wound_checks("boost", [w], out)
    # A flux over the material's is met at once; a rise is a temperature, met over minutes.
    assert [(x.stage, x.topic, x.level) for x in out] == [
        ("boost", "flux", guard.Level.fail), ("boost", "temperature", guard.Level.caution),
    ]  # fmt: skip
    assert out[0].words == "the inductors: 900 mT"


def test_the_usual_unit_s_wound_parts_pass_and_are_shown(ws) -> None:
    a = unit.answer({}, ws)
    assert a["level"] == "ok"
    by = {s["id"]: s for s in a["stages"]}
    ids = {k: [w["id"] for w in v["passives"]] for k, v in by.items() if "passives" in v}
    assert ids == {
        "boost": ["inductor", "battery_capacitor"],
        "inverter": ["filter_inductor", "bus_capacitor", "filter_capacitor"],
        "aux": ["transformer", "series_inductor", "low_capacitor"],
        "charger": ["inductor", "transformer", "series_inductor", "link_capacitor"],
    }
    for stage in by.values():
        for w in stage.get("passives", []):
            assert w["level"] == "ok" and w["loss"] >= 0 and w["volume"] > 0 and w["said"]
            assert all(c["level"] == "ok" for c in w["checks"])
    # Two chargers: two transformers, twice one's loss.
    assert by["charger"]["passives"][1]["count"] == 2
    # A stage's loss is its switches' and its passives', and its efficiency what that makes.
    assert by["boost"]["loss"] > sum(w["loss"] for w in by["boost"]["passives"]) > 0
    inverter = by["inverter"]
    assert inverter["efficiency"] == pytest.approx(80e3 / (80e3 + inverter["loss"]))
    assert not any("ideal" in x for x in a["assumed"])


def test_the_unit_s_inductors_are_the_same_at_every_load_and_air(ws) -> None:
    u = unit_of({}, ws)[0]
    cool, hot, heavy = (
        steady.run(u, p, system.Case(0.8, 0.5, 25.0, t)) for p, t in ((40e3, 25.0), (40e3, 45.0), (95e3, 25.0))
    )
    for r in (hot, heavy):
        assert r.boost is not None and cool.boost is not None
        assert r.boost.wound[0].figures["core"] == cool.boost.wound[0].figures["core"]
        assert r.inverter is not None and cool.inverter is not None
        assert r.inverter.wound[0].figures["turns"] == cool.inverter.wound[0].figures["turns"]
    assert heavy.boost is not None and cool.boost is not None
    assert heavy.boost.wound[0].loss > cool.boost.wound[0].loss
    assert steady.boost_built(u, 25.0).power == u.rated_va and steady.boost_built(u, 25.0).room == 2.0


def _same(a, b) -> bool:
    keys = ("core", "turns", "gap", "turns_a", "turns_b", "matrix")
    return all(a.figures.get(k) == b.figures.get(k) for k in keys)


def test_a_unit_on_its_pack_s_own_bus_keeps_one_12_v_supply_from_full_to_nearly_empty(ws) -> None:
    u = unit_of({"boost": None, "output": {"v_ll": 230}}, ws)[0]
    runs = [steady.run(u, 30e3, system.Case(0.8, soc, 25.0, 40.0)) for soc in (1.0, 0.5, 0.05)]
    first = runs[0].aux
    assert first is not None and len({round(r.inverter.v_bus) for r in runs}) == 3  # the bus does move
    for r in runs[1:]:
        assert r.aux is not None
        for at, other in zip(first.wound, r.aux.wound, strict=True):
            assert _same(at, other)
        assert r.aux.magnetic.henry == first.magnetic.henry and r.aux.magnetic.turns == first.magnetic.turns
        assert r.capacitors[system.AUX][0].figures["core"] == runs[0].capacitors[system.AUX][0].figures["core"]
        assert r.inverter.wound[0].figures["core"] == runs[0].inverter.wound[0].figures["core"]
    # Wound for the pack's nominal voltage, built to stand its highest.
    assert first.magnetic.turns == pytest.approx(u.pack.v_nominal / system.TWELVE)


def test_a_charger_is_one_build_whatever_the_ac_point_gives(ws) -> None:
    usual = unit_of({}, ws)[0]
    small = unit_of({"chargers": {"inlet_kw": 8}}, ws)[0]
    a, b = system.charge_ac(usual, 25.0, 40.0), system.charge_ac(small, 25.0, 40.0)
    assert a.p_pack > 1.5 * b.p_pack
    for at, other in zip(a.pfc.wound + a.bridge.wound, b.pfc.wound + b.bridge.wound, strict=True):
        assert _same(at, other) and at.loss > other.loss
    assert a.pfc.inductor.henry == b.pfc.inductor.henry
    assert a.capacitors[0].figures["core"] == b.capacitors[0].figures["core"]
    # The front end's inductor is one of the charger's limits, judged in the cabinet's air.
    assert any(x.words.startswith("the inductor") for x in a.limits)
    hot = system.charge_ac(usual, 25.0, 55.0)
    assert _same(hot.pfc.wound[0], a.pfc.wound[0])
    assert hot.pfc.wound[0].checks[-1].message != a.pfc.wound[0].checks[-1].message


def test_a_bridge_turns_on_soft_once_its_current_turns_both_legs_over(parts) -> None:
    """½·L·i² ≥ 2·Qoss·V, by hand on the low side's part."""
    from motionsim.engine.mosfet import output_charge

    _, _, low, _ = parts
    charge = output_charge(low.switch.charge, 14.0)
    henry = 50e-9
    assert dcdc._swing(low, 14.0, henry, 1) == pytest.approx((4 * charge * 14.0 / henry) ** 0.5)
    # Eight in parallel hold eight times the charge.
    assert dcdc._swing(low, 14.0, henry, 8) == pytest.approx((8**0.5) * dcdc._swing(low, 14.0, henry, 1))
