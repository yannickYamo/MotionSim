"""A battery power unit's bench day: each stage on its own, then the stages together.

The bus stage and the inverter open with the double pulse and the PWM test (switching.py), the
switching event worked out for the stage's own part at its voltage and peak current. Each stage
is then stepped as the unit's time view steps it (service/unit/timeline): the bus stage through a
step to the full load from a nearly empty pack, the inverter through a step of its load and a
motor started across the line, the 12 V side through a step of its load, a charger starting
into a nearly empty pack; and the stages on one bus together. A band is the trace's excursion
from where it is held, at the bus capacitors' tolerance (±20%: the excursion as its inverse).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

from motionsim.bench import equipment as eq
from motionsim.bench.judge import Envelope
from motionsim.bench.switching import Switched, closed, double_pulse, fed, new_test, pwm_test, stop, stop_voltage
from motionsim.bench.traces import band, chain, figured, trace
from motionsim.text import written

CAP_TOLERANCE = 0.2  # the bus capacitors, ±
SLEW_SHARE = 0.25  # of the stage's settling: how long the load may take to step
LEAKAGE_DROP = 0.05  # of the mains: what the isolation transformer's leakage may drop it by at full power
TJ = 100.0  # °C the unit's switching events are worked out at, taken
LOOP = 20e-9  # H, a unit stage's loop inductance where none is given, taken
CAP_SAID = "the bus capacitors ±20%"


@dataclass
class Facts:
    """The unit as the bench meets it."""

    stages: dict[str, Switched]  # the switching stages, by name
    v_pack: float  # V, full
    v_pack_low: float  # V, nearly empty
    v_bus: float
    v_ll: float
    rated: float  # VA
    i_pack: float  # A, the most the pack gives
    ran: dict  # the unit's time view, by stage
    aux_w: float | None
    charger: dict | None  # {"w", "mains_v"}


def _event(part, v: float, current: float) -> dict | str:
    """The switching event of a unit stage's part at its voltage and peak current, one device of
    those in parallel, at TJ; where its model gives none, the reason in the model's own words."""
    import numpy as np

    from motionsim.engine.modulation import Role
    from motionsim.engine.position import switching_period
    from motionsim.event import Counted, Detail, event_out, switching_event

    op = part.op
    one, none = np.ones(1), np.zeros(1)
    role = Role("switch", 1, np.array([current]), one, none, one, none)
    try:
        period = switching_period(part.device, role, op, TJ, TJ)
        given = Detail(l_loop=op.l_loop or LOOP, rg_on=op.rg_on, rg_off=op.rg_off, v_on=op.v_drive)
        ev = switching_event(
            part.device, v_dc=v, current=period["current"], tj=TJ,
            counted=Counted(period["e_on"], period["e_off"]), given=given,
        )  # fmt: skip
    except (ValueError, ArithmeticError) as exc:
        return f"the switching event could not be worked out for this stage's part: {exc}"
    return event_out(ev)


def _switched(name: str, said: str, part, v: float, i_peak: float) -> Switched:
    """A unit stage's switch position as its double pulse and PWM test meet it, with its
    switching event, or why there is none."""
    event = _event(part, v, i_peak)
    switched = Switched(
        name, said, v, i_peak, part.device.ratings.v_max, part.f_sw or part.op.f_sw, part.op.t_dead or 300e-9,
        None if isinstance(event, str) else event,
    )  # fmt: skip
    return replace(switched, unworked=(event, switched.unworked[1])) if isinstance(event, str) else switched


def facts(made: Any, ran: dict) -> Facts:
    """The unit (service/unit/model.Unit) and its time view as the bench meets them."""
    from motionsim import pack

    stages = {}
    i_out = math.sqrt(2) * made.rated_va / (math.sqrt(3) * made.output.v_ll)
    v_bus = made.boost.v_bus if made.boost else made.pack.v_full
    stages["inverter"] = _switched("inverter", "the inverter", made.inverter, v_bus, i_out)
    i_pack = made.rated_va / made.pack.ocv(pack.LOW)
    if made.boost:
        per = i_pack / made.boost.phases * 1.2
        stages["bus"] = _switched("bus", "the bus stage", made.boost.part, v_bus, per)
    c = made.chargers
    return Facts(
        stages=stages, v_pack=made.pack.v_full, v_pack_low=made.pack.ocv(pack.LOW), v_bus=v_bus,
        v_ll=made.output.v_ll, rated=made.rated_va, i_pack=i_pack, ran=ran,
        aux_w=made.aux.watts if made.aux else None,
        charger={"w": c.each, "mains_v": c.mains.v_rms} if c else None,
    )  # fmt: skip


def proposed(f: Facts) -> list[eq.Item]:
    """The bench a unit is brought up on, sized to its rating."""
    worst = max((s for s in f.stages.values()), key=lambda s: stop_voltage(s))
    i_most = max(s.i_peak for s in f.stages.values())
    items = [
        eq.supply(f.v_bus, 0.05 * f.rated / f.v_bus, "feeds a stage's link for its first tests"),
        eq.Item(
            "battery",
            "battery",
            "stands in for the pack",
            {"v_max": eq.usual(1.1 * f.v_pack), "i_max": eq.usual(eq.HEADROOM * f.i_pack), "r_out": 10e-3, "bw": 1e3},
        ),
        eq.Item("grid", "grid", "takes the output as its load", {"va": eq.usual(f.rated), "v_ll": f.v_ll, "bw": 5e3}),
        eq.Item(
            "eload",
            "eload",
            "steps the bus stage's and the 12 V side's loads",
            {"i_max": eq.usual(eq.HEADROOM * _aux_current(f)), "w_max": eq.usual(f.rated), "slew": 1e6},
        ),
    ]
    if f.charger:
        items.append(
            eq.Item("mains", "mains", "feeds a charger",
                    {"va": eq.usual(f.charger["w"]), "v": f.charger["mains_v"], "leakage": 0.06})
        )  # fmt: skip
    return items + eq.measurement(stop_voltage(worst), i_most)


def _aux_current(f: Facts) -> float:
    aux = f.ran.get("aux") or {}
    return float((aux.get("figures") or {}).get("i_peak") or (f.aux_w or 0.0) / 12.0 or 1.0)


def _run(f: Facts, name: str) -> dict | None:
    run = f.ran.get(name)
    return run if isinstance(run, dict) and "traces" in run else None


def _held(run: dict, k: int, settled: float) -> dict:
    """Trace k of a run, its band the excursion from `settled` at the capacitors' tolerance."""
    t, y = run["traces"]["t"], run["traces"]["y"][k]
    corners = [
        (t, [settled + (v - settled) * s for v in y]) for s in (1 / (1 + CAP_TOLERANCE), 1 / (1 - CAP_TOLERANCE))
    ]
    return {"ideal": (t, y), "bounds": band(t, corners)}


def _slew(env: Envelope, step: float, settle: float | None, what: str) -> None:
    """The electronic load must step faster than the stage settles, or the step it gives is softer."""
    if not settle or settle <= 0:
        return
    env.need("eload", "slew", step / (SLEW_SHARE * settle), f"{what}: {written(step, 3)} A stepped within a quarter "
             f"of the stage's {written(settle * 1e3, 3)} ms settling")  # fmt: skip


@figured
def bus_step(f: Facts, items: list[eq.Item]) -> dict | None:
    run = _run(f, "boost")
    if run is None:
        return None
    by, fig = {it.id: it for it in items}, run["figures"]
    test = new_test(
        "bus", "load_step", "The bus stage through a step to the full load", "full",
        {"equipment": ["battery", "eload", "vprobe", "scope"],
         "settings": [f"the battery emulator at {written(f.v_pack_low, 3)} V, a nearly empty pack",
                      f"the electronic load on the bus stepping to {written(f.rated / 1e3, 3)} kW"],
         "connections": ["the voltage probe across the bus"]},
    )  # fmt: skip
    test["source"] = fed("battery", f.v_pack_low, by["battery"]["i_max"])
    test["load"] = {"instrument": "eload", "current": f.rated / f.v_bus}
    held = _held(run, 0, fig["v_ref"])
    trace(test, ("bus voltage through the step", "V", CAP_SAID), held["ideal"], held["bounds"], chain(by, "vprobe"))
    env = Envelope(test["id"], items)
    env.need("battery", "i_max", fig["i_peak"], "the pack current's peak through the step")
    env.need("eload", "w_max", f.rated, "the full load")
    _slew(env, f.rated / f.v_bus, fig.get("settle"), "the bus stage's step")
    most = 1.2 * fig["i_peak"]
    test["stops"] = [
        stop("battery", "current", most, "A", f"stop past {written(most, 3)} A from the pack"),
        stop("scope", "peak", 1.1 * f.v_bus, "V", f"stop if the bus passes {written(1.1 * f.v_bus, 3)} V"),
    ]
    return closed(test, env)


@figured
def inverter_step(f: Facts, items: list[eq.Item]) -> dict | None:
    run = _run(f, "inverter")
    if run is None:
        return None
    by, fig = {it.id: it for it in items}, run["figures"]
    test = new_test(
        "inverter", "load_step", "The inverter through a load step and a motor start", "full",
        {"equipment": ["battery", "grid", "vprobe", "scope"],
         "settings": [f"the inverter making {written(f.v_ll, 3)} V; the grid simulator, as its load, steps to "
                      f"{written(f.rated / 1e3, 3)} kVA"],
         "connections": ["the voltage probe across one line pair of the output"]},
    )  # fmt: skip
    test["source"] = fed("battery", f.v_pack_low, by["battery"]["i_max"])
    t, y = run["traces"]["t"], run["traces"]["y"][0]
    corners = [(t, [v * s for v in y]) for s in (1 - fig.get("dip", 0.0) * CAP_TOLERANCE, 1.0)]
    trace(test, ("output voltage, its peak", "V", CAP_SAID), (t, y), band(t, corners), chain(by, "vprobe"))
    env = Envelope(test["id"], items)
    env.need("grid", "va", f.rated, "the full load")
    env.need("grid", "v_ll", f.v_ll, "the output's line voltage")
    env.need("battery", "i_max", f.i_pack, "the pack's current at the full load, the pack nearly empty")
    test["stops"] = [
        stop("battery", "current", 1.2 * f.i_pack, "A", f"stop past {written(1.2 * f.i_pack, 3)} A from the pack"),
    ]
    return closed(test, env)


@figured
def aux_step(f: Facts, items: list[eq.Item]) -> dict | None:
    run = _run(f, "aux")
    if run is None:
        return None
    by, fig = {it.id: it for it in items}, run["figures"]
    test = new_test(
        "aux", "load_step", "The 12 V side through a step of its load", "full",
        {"equipment": ["supply", "eload", "vprobe", "scope"],
         "settings": [f"its bus side fed at {written(f.v_bus, 3)} V; the electronic load stepping the 12 V side to "
                      f"{written(fig['i_final'], 3)} A"],
         "connections": ["the voltage probe across the 12 V output, at the load's terminals"]},
    )  # fmt: skip
    test["source"] = fed("supply", f.v_bus, by["supply"]["i_limit"])
    test["load"] = {"instrument": "eload", "current": fig["i_final"]}
    held = _held(run, 0, fig["v_ref"])
    trace(test, ("12 V side through the step", "V", CAP_SAID), held["ideal"], held["bounds"], chain(by, "vprobe"))
    env = Envelope(test["id"], items)
    env.need("eload", "i_max", fig["i_peak"], "the 12 V side's peak")
    step = fig["i_final"] - run["traces"]["y"][1][0]
    _slew(env, step, fig.get("i_settle"), "the 12 V side's step")
    env.need("supply", "v_max", f.v_bus, "the bus side's voltage")
    test["stops"] = [stop("eload", "current", 1.2 * fig["i_peak"], "A", "stop past a fifth over the predicted peak")]
    return closed(test, env)


@figured
def charger_start(f: Facts, items: list[eq.Item]) -> dict | None:
    run = _run(f, "charger")
    if run is None or f.charger is None:
        return None
    by, fig = {it.id: it for it in items}, run["figures"]
    test = new_test(
        "charger", "start", "A charger starting into a nearly empty pack", "full",
        {"equipment": ["mains", "battery", "iprobe", "scope"],
         "settings": [f"the mains at {written(f.charger['mains_v'], 3)} V through the isolation transformer; the "
                      "battery emulator sinking, at a nearly empty pack"],
         "connections": ["the current probe on the charger's output"]},
    )  # fmt: skip
    test["source"] = fed("battery", f.v_pack_low, by["battery"]["i_max"])
    t, y = run["traces"]["t"], run["traces"]["y"][0]
    corners = [(t, [v * s for v in y]) for s in (1 - CAP_TOLERANCE / 2, 1 + CAP_TOLERANCE / 2)]
    trace(test, ("charging current", "A", "the stage's gain ±10%"), (t, y), band(t, corners), chain(by, "iprobe"))
    env = Envelope(test["id"], items)
    env.need("battery", "i_max", fig["i_peak"], "the charging current")
    env.need("mains", "va", f.charger["w"], "one charger at full power")
    drop = by["mains"]["leakage"] * f.charger["w"] / by["mains"]["va"]
    if drop > LEAKAGE_DROP:
        need = by["mains"]["leakage"] * f.charger["w"] / LEAKAGE_DROP
        env.need(
            "mains", "va", need, f"the transformer's leakage dropping the mains by under {round(100 * LEAKAGE_DROP)}%"
        )
    test["stops"] = [
        stop("battery", "current", 1.2 * fig["i_peak"], "A", "stop past a fifth over the predicted current")
    ]
    return closed(test, env)


@figured
def together(f: Facts, items: list[eq.Item]) -> dict | None:
    run = _run(f, "together")
    if run is None:
        return None
    by, fig = {it.id: it for it in items}, run["figures"]
    test = new_test(
        "unit", "together", "The stages together on one bus", "full",
        {"equipment": ["battery", "grid", "vprobe", "scope"],
         "settings": ["the battery emulator as the pack, the grid simulator as the load, every stage running"],
         "connections": ["the voltage probe across the bus"]},
    )  # fmt: skip
    test["source"] = fed("battery", f.v_pack_low, by["battery"]["i_max"])
    held = _held(run, 0, fig["v_ref"])
    trace(test, ("bus voltage, every stage running", "V", CAP_SAID), held["ideal"], held["bounds"], chain(by, "vprobe"))
    env = Envelope(test["id"], items)
    env.need("battery", "i_max", f.i_pack, "the whole unit at its rating, the pack nearly empty")
    env.need("battery", "v_max", f.v_pack, "the pack full")
    env.need("grid", "va", f.rated, "the unit's rating")
    test["stops"] = [stop("scope", "peak", 1.1 * f.v_bus, "V", f"stop if the bus passes {written(1.1 * f.v_bus, 3)} V")]
    return closed(test, env)


def procedure(f: Facts, items: list[eq.Item]) -> list[dict]:
    """Each stage's tests in the order the bench runs them, then the stages together."""
    trickle = max(0.5, 0.002 * f.rated / f.v_bus)
    tests: list[dict | None] = []
    for name in ("bus", "inverter"):
        if name in f.stages:
            tests += [double_pulse(f.stages[name], items), pwm_test(f.stages[name], items, trickle)]
    tests += [
        bus_step(f, items),
        inverter_step(f, items),
        aux_step(f, items),
        charger_start(f, items),
        together(f, items),
    ]
    return [t for t in tests if t is not None]
