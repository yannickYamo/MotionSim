"""What every switching stage's bench day starts with, a drive's or a unit stage's: the double
pulse (the switching event, read through the probes and the scope) and the PWM test (the
firmware's pwm_test mode: edges and dead time with no current asked). And what every test is
made of: its set-up, its firmware mode, its stops, its envelope and its failures.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from motionsim.bench import equipment as eq
from motionsim.bench.judge import Envelope, down, shown
from motionsim.bench.scope import HIDDEN, Chain, hidden_share, seen
from motionsim.bench.traces import band, chain, figured, trace
from motionsim.text import written

LOOP_TOLERANCE = 0.3  # the loop inductance, ±
SKEW = 0.05  # of a switching energy: what the current probe's delay may move it by
EDGE_SAMPLES = 10  # samples the scope must take across the dead time
FIRST_PULSE = 20e-6  # s the double pulse's first pulse is sized to
SECOND_PULSE = 2e-6  # s


@dataclass(frozen=True)
class Switched:
    """A stage's switch position as its first two tests meet it."""

    stage: str  # "drive", "bus", "inverter", ...
    said: str  # the stage in words
    v: float  # V across it
    i_peak: float  # A it turns off at the most, its devices together
    v_max: float  # V, its rating
    f_sw: float
    t_dead: float
    event: dict | None  # the switching event's answer (event_out), None where it was not worked out
    # Why the event was not worked out, in the words of whatever refused it, and what would let
    # it be: the two tests that read the event say both in place of a prediction.
    unworked: tuple[str, str] = (
        "the switching event could not be worked out for this part at this voltage and current",
        "give the part switching energies or gate and output charges the event can be worked out from",
    )


def stop_voltage(s: Switched) -> float:
    """As the lab plan stops a switch: 90% of its rating, or half way to it from the link."""
    return max(0.9 * s.v_max, 0.5 * (s.v + s.v_max))


def new_test(stage: str, kind: str, title: str, mode: str | None, setup: dict) -> dict[str, Any]:
    """A test with nothing predicted yet. Its id is its kind on a drive, the stage and its kind
    on a unit."""
    from motionsim.control.codegen.fw_project import MODES

    said = {m: words for m, words, _ in MODES}
    return {
        "id": kind if stage == "drive" else f"{stage}.{kind}", "kind": kind, "stage": stage, "title": title,
        "mode": {"id": mode, "said": said[mode] if mode else "no firmware: the gate pulses from a pulse generator"},
        "setup": setup, "serves": [], "trace": None, "points": [], "stops": [], "envelope": [], "fails": [],
        "source": None, "load": None,
    }  # fmt: skip


def fed(instrument: str, volts: float, amps: float) -> dict:
    """What a test's source is set to: the instrument, its voltage and its current limit."""
    return {"instrument": instrument, "voltage": volts, "current": amps}


def closed(test: dict, env: Envelope) -> dict:
    """The test with what its equipment was held to: every envelope row, and those that fail."""
    test["envelope"], test["fails"] = env.rows, env.fails
    return test


def untwinned(test: dict, env: Envelope, s: Switched) -> dict:
    """A test whose prediction is read from a switching event that was not worked out: it stands
    not twinned, with the reason and what would let it be twinned ahead of its settings, and no
    trace. Its equipment is still held to what the set-up alone asks of it (the link's voltage,
    the probe's range), so those failures show; nothing says it passes, since nothing was simulated."""
    why, fix = s.unworked
    test["untwinned"] = why
    test["setup"]["settings"] = [f"not twinned: {why}", fix, *test["setup"]["settings"]]
    return closed(test, env)


def stop(instrument: str, measure: str, limit: float, unit: str, said: str) -> dict:
    """A stop limit: what reads it, what is read, the figure, and the sentence. The script
    reads the supply's, the battery emulator's and the load's over SCPI, and the scope's peak;
    the others are the operator's to watch."""
    return {"instrument": instrument, "measure": measure, "limit": limit, "unit": unit, "said": said}


def _bandwidth_for(t: list[float], y: list[float], view: Chain, settled: float) -> tuple[str, float] | None:
    """The slower of the probe and the scope, raised until the chain hides no more than its
    share of the overshoot: (which, bandwidth), or None where nothing short of 20 GHz does."""
    which = "probe_bw" if view.probe_bw <= view.scope_bw else "scope_bw"
    bw = getattr(view, which)
    while bw < 2e10:
        bw *= 1.25
        if hidden_share(y, seen(t, y, replace(view, **{which: bw}))[1], settled) <= HIDDEN:
            return which, bw
    return None


def overshoot_seen(
    env: Envelope, tr: dict, ideal: tuple[list[float], list[float]], view: Chain, settled: float
) -> None:
    """Where the probe and the scope hide the overshoot: the figure, and the bandwidth that shows it."""
    if not tr.get("hides"):
        return
    found = _bandwidth_for(*ideal, view, settled)
    item = "vprobe" if found is None or found[0] == "probe_bw" else "scope"
    it = env.by_id[item]
    over = tr["ideal_peak"] - settled
    said = (
        f"the probe and the scope show a peak of {written(tr['scope_peak'], 3)} V where the switch sees "
        f"{written(tr['ideal_peak'], 3)} V: they hide {round(100 * tr['hidden'])}% of the {written(over, 3)} V "
        f"overshoot, past the {round(100 * HIDDEN)}% a reading may lose"
    )
    if found is None:
        env.fail(item, "bw", it["bw"], said, ("measure at the pins with a faster chain", None))
        return
    target = eq.usual(found[1])
    env.fail(
        item,
        "bw",
        found[1],
        said,
        (f"set the {eq.KIND_SAID[it.kind]}'s bandwidth to {shown(it, 'bw', target)}", target),
    )


def _energy(t: np.ndarray, v: np.ndarray, i: np.ndarray, delay: float) -> float:
    p = v * np.interp(t - delay, t, i)
    return float(np.sum(0.5 * (p[1:] + p[:-1]) * np.diff(t)))


def skew(env: Envelope, off: dict, delay: float) -> None:
    """The current probe's delay left after deskew moves the turn-off energy read."""
    t, v, i = (np.asarray(off[k], dtype=float) for k in ("t", "v_ds", "i"))
    true = _energy(t, v, i, 0.0)
    if delay <= 0 or true <= 0:
        return
    share = abs(_energy(t, v, i, delay) - true) / true
    if share <= SKEW:
        return
    it = env.by_id["iprobe"]
    most = delay * SKEW / share
    while most > 1e-12 and abs(_energy(t, v, i, most) - true) / true > SKEW:
        most *= 0.9  # the energy read is not a line in the delay: closer, until it is within its share
    most = down(most)
    env.fail(
        "iprobe", "delay", most,
        f"the current probe's {shown(it, 'delay', delay)} delay to the voltage probe moves the turn-off energy "
        "read by "
        f"{round(100 * share)}%, past the {round(100 * SKEW)}% a reading may lose",
        (f"deskew the current probe to within {shown(it, 'delay', most)}", most),
    )  # fmt: skip


def _source(items: list[eq.Item]) -> str:
    return "supply" if any(it.id == "supply" for it in items) else "battery"


@figured
def double_pulse(s: Switched, items: list[eq.Item]) -> dict:
    """The double pulse at the stage's peak current: the turn-off voltage as the probe and the
    scope will show it, in the band the loop inductance's tolerance gives, with the failures of
    a chain that hides the overshoot or a current probe whose delay moves the energy read.
    Where the switching event was not worked out it is not twinned (see `untwinned`)."""
    by = {it.id: it for it in items}
    v_stop, src = stop_voltage(s), _source(items)
    inductor = s.v * FIRST_PULSE / max(s.i_peak, 1e-6)
    test = new_test(
        s.stage, "double_pulse", f"Double pulse at {s.said}'s peak current", None,
        {"equipment": [src, "vprobe", "iprobe", "scope"],
         "settings": [f"the link at {written(s.v, 3)} V",
                      f"a load inductor of {written(inductor * 1e6, 2)} µH across the high switch: a first pulse of "
                      f"{written(FIRST_PULSE * 1e6, 2)} µs reaches {written(s.i_peak, 3)} A, the second "
                      f"{written(SECOND_PULSE * 1e6, 2)} µs long"],
         "connections": ["the voltage probe across the low switch's own pins, its ground the shortest",
                         "the current probe on the low switch's source lead, deskewed to the voltage probe"]},
    )  # fmt: skip
    test["serves"] = ["switching", "overshoot", "gate"]
    test["source"] = fed(src, s.v, by[src]["i_limit" if src == "supply" else "i_max"])
    env = Envelope(test["id"], items)
    env.need(src, "v_max", s.v, "the link at the stage's voltage")
    env.need("iprobe", "range", s.i_peak, "the second pulse's current")
    test["stops"] = [
        stop("scope", "peak", v_stop, "V", f"stop if the switch's voltage reaches {written(v_stop, 3)} V"),
        stop(src, "voltage", s.v * 1.02, "V", f"never past {written(s.v * 1.02, 3)} V on the link"),
    ]
    if s.event is None:
        return untwinned(test, env, s)
    off = s.event["turn_off"]
    t, v = list(off["t"]), list(off["v_ds"])
    corners = [
        (t, [s.v + (x - s.v) * k for x in v]) for k in (math.sqrt(1 - LOOP_TOLERANCE), math.sqrt(1 + LOOP_TOLERANCE))
    ]
    view = chain(by, "vprobe")
    what = ("voltage across the switch at turn-off", "V", "the loop inductance ±30%")
    trace(test, what, (t, v), band(t, corners), view, settled=s.v)
    env.need("vprobe", "range", max(test["trace"]["high"]), "the overshoot's top at the band's edge")
    overshoot_seen(env, test["trace"], (t, v), view, s.v)
    skew(env, off, by["iprobe"]["delay"])
    return closed(test, env)


def _edge(t_dead: float, t_rise: float, v: float) -> tuple[list[float], list[float]]:
    """The switching node through one rising edge: the low switch off at 0, the high one on a
    dead time later, the node rising over the edge's time."""
    return [-0.5 * t_dead, t_dead, t_dead + t_rise, 3.0 * t_dead + t_rise], [0.0, 0.0, v, v]


@figured
def pwm_test(s: Switched, items: list[eq.Item], trickle: float) -> dict:
    """With every leg at half duty and no current asked: `trickle` is the supply current that
    says a leg conducts through. The edge drawn rises at the switching event's own rate; where
    the event was not worked out, or gave no rate for its turn-on edge, the test is not twinned
    (see `untwinned`): its equipment is still held to the link's voltage and the sample rate."""
    by, src = {it.id: it for it in items}, _source(items)
    test = new_test(
        s.stage, "pwm_test", f"PWM test of {s.said}: edges, dead time and gates", "pwm_test",
        {"equipment": [src, "vprobe", "scope"],
         "settings": [f"the link at {written(s.v, 3)} V, its source limited to {written(trickle, 2)} A",
                      f"{written(s.f_sw / 1e3, 3)} kHz, every leg at half duty, no current asked"],
         "connections": ["the voltage probe on one leg's switching node, against the link's negative"]},
    )  # fmt: skip
    test["serves"] = ["dead_time"]
    test["source"] = fed(src, s.v, trickle)
    env = Envelope(test["id"], items)
    env.need(src, "v_max", s.v, "the link at the stage's voltage")
    env.need("scope", "rate", EDGE_SAMPLES / s.t_dead, f"{EDGE_SAMPLES} samples across the dead time")
    test["stops"] = [
        stop(src, "current", trickle, "A", f"stop if the source gives more than {written(trickle, 2)} A: a leg "
             "conducts through, or a gate is wrong"),
    ]  # fmt: skip
    if s.event is None:
        return untwinned(test, env, s)  # the edge's rate is the event's: without it there is no edge to draw
    rate = abs((s.event.get("turn_on") or {}).get("dv_dt") or 0.0)
    if not rate:
        # An edge is drawn at the rate the event found, never at one made up for it.
        why = "the switching event gave no rate for the voltage's edge at turn-on, so there is no edge to draw"
        return untwinned(test, env, replace(s, unworked=(why, "read the edge and the dead time on the bench")))
    t, v = _edge(s.t_dead, s.v / rate, s.v)
    corners = [_edge(s.t_dead * k, s.v / rate, s.v) for k in (0.9, 1.1)]
    what = ("switching node through a rising edge", "V", "the dead time as the gate driver makes it, ±10%")
    trace(test, what, (t, v), band(t, corners), chain(by, "vprobe"))
    return closed(test, env)
