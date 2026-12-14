"""A drive's bench day, twinned and in order: the double pulse, the PWM test, the current loop,
no load, the locked rotor, the load steps, the efficiency map and the thermal run.

Each test is predicted by the engine that answers it here: the switching event for the double
pulse, the control lab's runs for the current loop, the start, the locked rotor and the load
step, the loss engine for the map, and its case temperature for the thermal run. A band is the
run again at the corners of the stated tolerances (the motor's: winding resistance ±10%,
inductances ±10%, magnet flux ±5%; the losses ±15%). The bench's equipment is then held to what
each test needs (judge.py): a test fails in the twin before it can fail on the bench.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Protocol

import numpy as np

from motionsim.bench import equipment as eq
from motionsim.bench.judge import Envelope
from motionsim.bench.switching import Switched, closed, double_pulse, fed, new_test, pwm_test, stop, stop_voltage
from motionsim.bench.traces import LOGGER, band, chain, figured, trace
from motionsim.errors import Refusal
from motionsim.text import written

Runs = Callable[[], list[dict]]


class Ask(Protocol):
    """The service's own answer to a request: given now, or begun now and read later."""

    def __call__(self, route: str, data: dict) -> dict: ...

    def begin(self, route: str, data: dict) -> Callable[[], dict]: ...


# The motor's stated tolerances, as factors on the simulated motor (the controller keeps its
# own figures): the corner that responds fastest and the one that responds slowest.
CORNERS = ({"r": 0.9, "ld": 0.9, "lq": 0.9, "flux": 0.95}, {"r": 1.1, "ld": 1.1, "lq": 1.1, "flux": 1.05})
MOTOR_TOLERANCE = "the motor's tolerances (resistance and inductances ±10%, magnet flux ±5%)"
LOSS_TOLERANCE = 0.15  # the losses, ±
SPEED_HELD = 0.05  # of the test speed: what the dyno may let go while the drive steps its torque
TEST_SPEED = 0.1  # of the design speed: where the current loop and its dyno are tried
STALL_TIME = 0.05  # s of a locked rotor run predicted
SAG = 0.05  # of the link: what the supply's own resistance may drop it by
RISE_SHARE = 0.25  # of the drive's recovery: how long the dyno's torque may take to step
SPEEDS = (0.25, 0.5, 0.75, 1.0)  # of the design speed, the map's columns
TORQUES = (0.25, 0.5, 0.75, 1.0)  # of the design torque, its rows
TAU_HELD, TAU_SINK = 30.0, 600.0  # s, the case's time constant on a held plate and on a heatsink, taken


@dataclass
class Facts:
    """The design as the bench meets it, gathered by the service from its own answers."""

    base: dict  # the design's request
    switched: Switched
    rpm: float
    torque: float
    i_limit: float  # A, the drive's phase current limit
    i_link: float  # A, the link at the design point
    tj_max: float
    j_motor: float  # kg·m², the motor's own
    t_case: float | None
    t_start: float  # °C the case starts at
    tj_peak: float | None
    held_cooling: bool
    scheme: str | None = None  # the design's chosen scheme
    rs: float = 0.0  # Ω, the motor's winding, a phase
    efficiency: float = 1.0  # the drive's own at the design point

    @property
    def v_dc(self) -> float:
        return self.switched.v


def proposed(f: Facts) -> list[eq.Item]:
    """The bench a drive is brought up on, sized to the design's steady point."""
    return [
        eq.supply(f.v_dc, f.i_link, "feeds the link"),
        eq.dyno(f.j_motor, f.torque, f.rpm),
        *eq.measurement(stop_voltage(f.switched), f.switched.i_peak),
    ]


def _runs(ask: Ask, data: dict, fallback: str | None = None) -> Runs:
    """The control lab's run of `data`, and at the motor's two corners: the three begun
    together, and read when their test is made. Where the design refuses the scheme asked,
    the runs with `fallback`, the design's own scheme."""
    begun = [ask.begin("/api/control/run", {**data, "mismatch": m} if m else data) for m in (None, *CORNERS)]

    def read() -> list[dict]:
        try:
            return [run() for run in begun]
        except Refusal:
            if fallback is None:
                raise
            return _runs(ask, {**data, "scheme": fallback})()

    return read


def _asked(f: Facts, items: list[eq.Item]) -> dict[str, dict]:
    """What each test asks the control lab to run, by the test's kind."""
    from motionsim.control.codegen.fw_project import BENCH_TORQUE

    base = {**f.base, "shaft": _shaft(f, {it.id: it for it in items})}
    step = {"kind": "torque_step", "from": 0.0, "to": BENCH_TORQUE * f.torque, "rpm": TEST_SPEED * f.rpm}
    return {
        "current_loop": {**base, "scheme": "foc_torque", "scenario": step},
        "no_load": {**base, "scenario": {"kind": "start"}},
        "locked_rotor": {**base, "scheme": "foc_torque",
                         "scenario": {"kind": "stall", "torque": f.torque, "duration": STALL_TIME}},
        "load_step": {**base, "scenario": {"kind": "load_step"}},
    }  # fmt: skip


def _wire(run: dict, wire: str, k: float = 1.0) -> tuple[list[float], list[float]]:
    s = run["series"]
    return list(s["t"]), [k * (v or 0.0) for v in s["wires"][wire]]


def _banded(runs: list[dict], wire: str, k: float = 1.0):
    ideal = _wire(runs[0], wire, k)
    return ideal, band(ideal[0], [_wire(r, wire, k) for r in runs])


def _link(f: Facts, run: dict) -> tuple[list[float], list[float]]:
    """The link's current as the supply gives it: the shaft's power and the windings' heat,
    over the drive's own efficiency at the design point, over the link's voltage."""
    w = run["series"]["wires"]
    t = list(run["series"]["t"])
    shaft = np.array(w["plant.torque"], dtype=float) * np.array(w["plant.omega_m"], dtype=float)
    heat = 1.5 * f.rs * (np.array(w["plant.i_d"], dtype=float) ** 2 + np.array(w["plant.i_q"], dtype=float) ** 2)
    return t, ((shaft + heat) / (f.efficiency * f.v_dc)).tolist()


def _link_banded(f: Facts, runs: list[dict]):
    ideal = _link(f, runs[0])
    return ideal, band(ideal[0], [_link(f, r) for r in runs])


def _shaft(f: Facts, items: dict[str, eq.Item]) -> dict:
    """The motor coupled to the dyno and nothing else: their inertias, no load torque."""
    return {"inertia": f.j_motor + items["dyno"]["inertia"], "constant": 0.0, "viscous": 0.0, "quadratic": 0.0}


def _supply_holds(env: Envelope, f: Facts, peak: float, when: str) -> None:
    """The supply's limit against the link's peak, and its resistance's drop there."""
    if not env.need("supply", "i_limit", peak, f"the link's peak {when}"):
        env.fails[-1]["said"] = f"the supply current-limits {when}: " + env.fails[-1]["said"]
    most = SAG * f.v_dc / max(peak, 1e-6)
    env.need("supply", "r_out", most, f"the link held within {round(100 * SAG)}% at {written(peak, 3)} A", most=True)


@figured
def current_loop(f: Facts, items: list[eq.Item], runs: Runs) -> dict:
    from motionsim.control.codegen.fw_project import BENCH_TORQUE

    by = {it.id: it for it in items}
    step, rpm = BENCH_TORQUE * f.torque, TEST_SPEED * f.rpm
    test = new_test(
        "drive", "current_loop", "Current loop: a torque step at a held speed", "current",
        {"equipment": ["supply", "dyno", "iprobe", "scope"],
         "settings": [f"the dyno holding {written(rpm, 3)} rpm in its speed loop",
                      f"a step of {written(step, 3)} N·m ({round(100 * BENCH_TORQUE)}% of the design's torque)"],
         "connections": ["the current probe on phase a", "the motor coupled to the dyno"]},
    )  # fmt: skip
    test["serves"] = ["conduction"]
    ideal, bounds = _banded(runs(), "plant.i_a")
    trace(test, ("phase a current through the step", "A", MOTOR_TOLERANCE), ideal, bounds, chain(by, "iprobe"))
    env = Envelope(test["id"], items)
    env.need("iprobe", "range", max(abs(x) for x in bounds[0] + bounds[1]), "the phase current at the band's edge")
    inertia = f.j_motor + by["dyno"]["inertia"]
    bw = step / (inertia * 2 * math.pi * SPEED_HELD * rpm * math.pi / 30.0)
    env.need("dyno", "speed_bw", bw, f"holding the speed within {round(100 * SPEED_HELD)}% through the step")
    test["stops"] = [stop("scope", "peak", f.i_limit, "A", f"stop if a phase current passes {written(f.i_limit, 3)} A")]
    return closed(test, env)


@figured
def no_load(f: Facts, items: list[eq.Item], runs: Runs) -> dict:
    by = {it.id: it for it in items}
    test = new_test(
        "drive", "no_load", "No load: the start to the design speed", "full",
        {"equipment": ["supply", "dyno", "iprobe", "scope"],
         "settings": [f"the dyno coupled and free, the scheme starting to {written(f.rpm, 3)} rpm"],
         "connections": ["the current probe on the supply's positive lead"]},
    )  # fmt: skip
    ideal, bounds = _link_banded(f, runs())
    trace(test, ("supply current through the start", "A", MOTOR_TOLERANCE), ideal, bounds, chain(by, "iprobe"))
    env = Envelope(test["id"], items)
    _supply_holds(env, f, max(bounds[1]), "at the start")
    env.need("dyno", "rpm", f.rpm, "the design speed, the dyno turned with the motor")
    limit = by["supply"]["i_limit"]
    test["stops"] = [
        stop("supply", "current", limit, "A", f"stop if the supply reaches its {written(limit, 3)} A limit"),
        stop("dyno", "speed", 1.1 * f.rpm, "rpm", f"stop past {written(1.1 * f.rpm, 3)} rpm"),
    ]
    return closed(test, env)


@figured
def locked_rotor(f: Facts, items: list[eq.Item], runs: Runs) -> dict:
    by = {it.id: it for it in items}
    test = new_test(
        "drive", "locked_rotor", "Locked rotor at the design torque", "current",
        {"equipment": ["supply", "dyno", "iprobe", "scope"],
         "settings": [f"the dyno holding the shaft at standstill; {written(f.torque, 3)} N·m asked, a second at most"],
         "connections": ["the current probe on phase a"]},
    )  # fmt: skip
    test["serves"] = ["conduction", "thermal_path"]
    ideal, bounds = _banded(runs(), "plant.i_a")
    trace(test, ("phase a current, rotor held", "A", MOTOR_TOLERANCE), ideal, bounds, chain(by, "iprobe"))
    env = Envelope(test["id"], items)
    env.need("dyno", "torque", f.torque, "holding the shaft against the design's torque")
    env.need("iprobe", "range", max(abs(x) for x in bounds[0] + bounds[1]), "the held current at the band's edge")
    test["stops"] = [
        stop("scope", "peak", f.i_limit, "A", f"stop if a phase current passes {written(f.i_limit, 3)} A"),
        stop("operator", "time", 1.0, "s", "never held longer than a second: one switch carries the whole current"),
    ]
    return closed(test, env)


@figured
def load_step(f: Facts, items: list[eq.Item], begun: Runs) -> dict:
    by = {it.id: it for it in items}
    runs = begun()
    torque = runs[0]["scenario"]["torque"]
    test = new_test(
        "drive", "load_step", "Load step at the design speed", "full",
        {"equipment": ["supply", "dyno", "scope"],
         "settings": [f"the scheme holding {written(f.rpm, 3)} rpm; the dyno, in its torque mode, steps "
                      f"{written(torque, 3)} N·m"],
         "connections": ["the dyno's speed output on the scope"]},
    )  # fmt: skip
    test["serves"] = ["braking"]
    ideal, bounds = _banded(runs, "plant.omega_m", 30.0 / math.pi)
    trace(test, ("speed through the step", "rpm", MOTOR_TOLERANCE), ideal, bounds, chain(by, None))
    env = Envelope(test["id"], items)
    env.need("dyno", "torque", torque, "the step")
    recovery = (runs[0].get("step") or {}).get("recovery_time")
    if recovery:
        why = f"a step sharper than the drive's {written(recovery * 1e3, 3)} ms recovery"
        env.need("dyno", "torque_rise", RISE_SHARE * recovery, why, most=True)
    _supply_holds(env, f, max(_link(f, runs[0])[1]), "through the step")
    floor = 0.8 * f.rpm
    test["stops"] = [
        stop("dyno", "speed", floor, "rpm", f"stop if the speed falls under {written(floor, 3)} rpm (predicted "
             f"{written(min(bounds[0]), 4)} rpm at the band's edge)"),
    ]  # fmt: skip
    return closed(test, env)


def _point(f: Facts, ask: Ask, rpm: float, torque: float) -> dict | None:
    try:
        got = ask("/api/point", {**f.base, "conditions": {**f.base["conditions"], "rpm": rpm, "torque": torque}})
    except Refusal:
        return None  # a point past the drive's reach is left off the map
    stage, loss = got["stage"], got["result"]["loss"]
    p_in, p_out = stage["p_electrical"] + loss, stage["p_shaft"]
    lost = p_in - p_out
    return {
        "rpm": rpm, "torque": torque, "efficiency": p_out / p_in,
        "low": p_out / (p_out + lost * (1 + LOSS_TOLERANCE)), "high": p_out / (p_out + lost * (1 - LOSS_TOLERANCE)),
        "i_link": p_in / f.v_dc,
    }  # fmt: skip


def efficiency_map(f: Facts, items: list[eq.Item], ask: Ask) -> dict:
    speeds = ", ".join(written(s * f.rpm, 3) for s in SPEEDS)
    torques = ", ".join(written(s * f.torque, 3) for s in TORQUES)
    test = new_test(
        "drive", "efficiency_map", "Efficiency map", "full",
        {"equipment": ["supply", "dyno"],
         "settings": [f"the dyno holding each speed ({speeds} rpm), the drive asked each torque ({torques} N·m)"],
         "connections": ["power read at the supply's terminals and at the dyno's shaft"]},
    )  # fmt: skip
    test["serves"] = ["switching", "conduction"]
    points = [p for s in SPEEDS for q in TORQUES if (p := _point(f, ask, s * f.rpm, q * f.torque))]
    test["points"] = [{k: float(f"{v:.5g}") for k, v in p.items()} for p in points]
    env = Envelope(test["id"], items)
    env.need("dyno", "rpm", f.rpm, "the map's top speed")
    env.need("dyno", "torque", f.torque, "the map's top torque")
    if points:
        _supply_holds(env, f, max(p["i_link"] for p in points), "at the map's hardest point")
    test["stops"] = _case_stops(f)
    return closed(test, env)


def _case_stops(f: Facts) -> list[dict]:
    """As the lab plan stops a case: half the junction's margin, or 50 K under its limit."""
    if f.t_case is None or f.tj_peak is None:
        at = f.tj_max - 50.0
    else:
        at = f.t_case + 0.5 * max(f.tj_max - f.tj_peak, 0.0)
    return [stop("operator", "temperature", at, "°C", f"stop if the case passes {written(at, 3)} °C")]


@figured
def thermal(f: Facts, items: list[eq.Item]) -> dict:
    tau = TAU_HELD if f.held_cooling else TAU_SINK
    case = f.t_case if f.t_case is not None else f.t_start
    test = new_test(
        "drive", "thermal", "Thermal run at the design point", "full",
        {"equipment": ["supply", "dyno"],
         "settings": [f"the design point held until the case stops rising (about {written(5 * tau / 60, 2)} min)",
                      f"the case's time constant taken as {written(tau, 2)} s"
                      + (" on its held plate" if f.held_cooling else " on a heatsink: give yours")],
         "connections": ["a thermocouple on the case of the hottest switch, on a logger at a sample a second"]},
    )  # fmt: skip
    test["serves"] = ["temperature", "thermal_path"]
    t = np.linspace(0.0, 5 * tau, 400)
    grid = t.tolist()

    def at(k: float) -> list[float]:
        return (f.t_start + k * (case - f.t_start) * (1 - np.exp(-t / tau))).tolist()

    bounds = band(grid, [(grid, at(1 - LOSS_TOLERANCE)), (grid, at(1 + LOSS_TOLERANCE))])
    trace(test, ("case temperature", "°C", "the losses ±15%"), (grid, at(1.0)), bounds, LOGGER)
    env = Envelope(test["id"], items)
    env.need("supply", "i_limit", f.i_link, "the design point held")
    env.need("dyno", "torque", f.torque, "the design point held")
    test["stops"] = _case_stops(f)
    return closed(test, env)


def _tried(make, f: Facts, items: list[eq.Item], runs: Runs, named: tuple[str, str, str]) -> dict:
    """A test the control lab runs; where the design's scheme cannot be given it (a torque
    scheme reads no speed to hold through a load step), it stands in its place untwinned, with
    the reason and what would let it be twinned, and the rest of the day is twinned still."""
    try:
        return make(f, items, runs)
    except Refusal as r:
        kind, title, mode = named
        said = [f"not twinned: {r.reason}"] + ([r.fix] if r.fix else [])
        test = new_test("drive", kind, title, mode, {"equipment": [], "settings": said, "connections": []})
        test["untwinned"] = r.reason
        return test


def procedure(f: Facts, items: list[eq.Item], ask: Ask, event: Callable[[], dict | Refusal]) -> list[dict]:
    """The drive's tests in the order the bench runs them. The control lab's runs, which are
    most of the work and independent of one another, are all begun before the first is read;
    `event` gives the switching event's answer, begun before them, or the refusal it met: the
    double pulse and the PWM test then stand not twinned, with that refusal's reason and fix."""
    trickle = max(0.5, 0.02 * f.i_limit)
    limit = next(it for it in items if it.id == "supply")["i_limit"]
    runs = {kind: _runs(ask, data, f.scheme if "scheme" in data else None) for kind, data in _asked(f, items).items()}
    found = event()
    if isinstance(found, Refusal):
        unworked = (found.reason, found.fix or f.switched.unworked[1])
        switched = replace(f.switched, event=None, unworked=unworked)
    else:
        switched = replace(f.switched, event=found)

    def lab(make, kind: str, title: str, mode: str) -> dict:
        return _tried(make, f, items, runs[kind], (kind, title, mode))

    tests = [
        double_pulse(switched, items),
        pwm_test(switched, items, trickle),
        lab(current_loop, "current_loop", "Current loop: a torque step at a held speed", "current"),
        lab(no_load, "no_load", "No load: the start to the design speed", "full"),
        lab(locked_rotor, "locked_rotor", "Locked rotor at the design torque", "current"),
        lab(load_step, "load_step", "Load step at the design speed", "full"),
        efficiency_map(f, items, ask),
        thermal(f, items),
    ]
    for test in tests:
        test["source"] = test["source"] or fed("supply", f.v_dc, limit)
    return tests
