"""The live link: the law running free on a target on its own time, its wires streamed back and
set beside the twin's run of the same test, its figures set while it runs, and the figures as
set handed back as a design edit the lab takes.

The target runs the law at each of its control interrupts against what it drives: on a board,
the motor; on the emulated board (c/board.c), a motor of its own with the design's figures,
started where the twin's test starts, given the same command through time and the load the
twin's run met (fitted as a + b w + c w^2). The board is not the twin, and is not meant to be:
the two traces side by side are the point. Every `every` samples the target sends the wires
chosen; the host keeps them by sample, and the twin's trace is read at the same samples.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import numpy as np

from motionsim.control.codegen.link import SENSED, Target
from motionsim.control.codegen.writer import Generated
from motionsim.control.kernel import Kernel, Trial
from motionsim.errors import Refusal

MOST_STREAMED = 16  # c/motionsim_link.h's MS_LINK_MOST_STREAMED
PROFILE_POINTS = 400  # the test's command through time, as the board is given it


def streamable(generated: Generated) -> list[str]:
    """Every wire a target can stream, by its place: its outputs, its wires, then its inputs."""
    out = [wire for _, wire, _ in generated.outputs] + [w.name for w in generated.wires]
    return out + [wire for wire, _, _ in generated.inputs]


def chosen(generated: Generated, asked: object) -> tuple[list[str], list[int]]:
    """The wires streamed and their places: those asked, or the law's outputs that are not its
    duty cycles or flags, then the plant's as the law reads them, up to MOST_STREAMED."""
    places = streamable(generated)
    if asked is None:
        outs = [w for m, w, _ in generated.outputs if not m.startswith("d_") and not w.endswith(".limited")]
        reads = [w for w, _, _ in generated.inputs if w != "time.t"]
        asked = list(dict.fromkeys(outs + reads))[:MOST_STREAMED]
    if not isinstance(asked, list) or not asked or not all(isinstance(w, str) for w in asked):
        raise Refusal("the wires to stream are a list of names", f"some of {', '.join(places[:8])}, ...", "wires")
    if len(asked) > MOST_STREAMED:
        raise Refusal(f"{len(asked)} wires were asked, and {MOST_STREAMED} is the most", "ask fewer", "wires")
    missing = [w for w in asked if w not in places]
    if missing:
        raise Refusal(f"the law has no wire {missing[0]}", f"one of {', '.join(places[:12])}, ...", "wires")
    return list(asked), [places.index(w) for w in asked]


def runs_free(generated: Generated, actuation: str) -> None:
    """Refuse a law the emulated board cannot run free against its motor, in words."""
    if actuation != "duties" or not {"d_a", "d_b", "d_c"} <= {m for m, _, _ in generated.outputs}:
        raise Refusal(
            "the emulated board drives its motor from three duty cycles, and this scheme switches the legs itself",
            "run it on the lab, or in the loop (PIL), for now",
            "scheme",
        )
    if generated.encoder is not None:
        raise Refusal(
            "the emulated board gives its motor's angle, not an encoder's count, which this law reads",
            "run it in the loop (PIL), where the lab's encoder gives it",
            "scheme",
        )
    unread = [w for w, _, _ in generated.inputs if w not in SENSED]
    if unread:
        raise Refusal(
            f"the emulated board does not sense {unread[0]}, which this law reads",
            "run it in the loop (PIL), where the lab's plant gives it",
            "scheme",
        )


def load_fit(kernel: Kernel) -> tuple[float, float, float]:
    """The load the twin's shaft met, as a + b w + c w^2 over its run."""
    so_far = kernel.so_far()
    w, load = so_far.wire("plant.omega_m"), so_far.wire("plant.load_torque")
    if w.size < 3 or float(np.ptp(w)) < 1e-6 * max(1.0, float(np.max(np.abs(w)))):
        return float(np.mean(load)) if load.size else 0.0, 0.0, 0.0
    c, b, a = np.polyfit(w, load, 2)
    return float(a), float(b), float(c)


def board_args(ctx, test: Trial, load: tuple[float, float, float], pace: float) -> list[str]:
    """c/board.c's arguments: the motor, the supply, the load, the start and the command."""
    start = {**(test.settled or {}), **test.initial}
    settled = test.settled or {}
    figures = [ctx.rs, ctx.ld, ctx.lq, ctx.psi, float(ctx.pole_pairs), ctx.inertia, ctx.v_dc, *load]
    figures += [start.get("i_d", 0.0), start.get("i_q", 0.0), start.get("omega_m", 0.0), start.get("theta", 0.0)]
    figures += [settled.get("v_d", 0.0), settled.get("v_q", 0.0), pace]
    times = np.linspace(0.0, test.duration, PROFILE_POINTS)
    points = [x for t in times for x in (t, test.speed(float(t)), test.torque(float(t)))]
    return [repr(float(x)) for x in figures] + [str(PROFILE_POINTS)] + [repr(float(x)) for x in points]


def twin_trace(kernel: Kernel, wires: list[str], every: int) -> dict:
    """The twin's run at the samples a target streams: every `every`th from the first."""
    so_far = kernel.so_far()
    pick = slice(0, None, every)
    return {
        "sample": list(range(0, so_far.time.size, every)),
        "t": so_far.time[pick].tolist(),
        "wires": {w: so_far.wire(w)[pick].tolist() for w in wires if w in so_far.wires},
    }


@dataclass
class Live:
    """One live link: the target running free, what it streamed, the figures set on it."""

    target: Target
    wires: list[str]
    every: int
    ts: float
    names: dict[str, tuple[str, str]]  # settable, by C name: the block and parameter
    sets: list[dict] = field(default_factory=list)
    begun: float = field(default_factory=time.monotonic)
    touched: float = field(default_factory=time.monotonic)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def read(self, since: int = 0) -> dict:
        """What the target streamed from the `since`th frame on, by sample and time."""
        self.touched = time.monotonic()
        with self.target.lock:
            got = self.target.data[since:]
        out = {
            "sample": [s for s, _ in got],
            "t": [s * self.ts for s, _ in got],
            "wires": {w: [v[k] for _, v in got] for k, w in enumerate(self.wires)},
            "next": since + len(got),
            "running": self.target.ended_at is None,
        }
        return out

    def figure(self, name: object, block: object, param: object) -> str:
        """The C name of a figure asked by that name, or by its block and parameter."""
        if isinstance(name, str) and name in self.names:
            return name
        for c_name, (b, p) in self.names.items():
            if b == block and p == param:
                return c_name
        some = ", ".join(f"{b}.{p}" for b, p in list(self.names.values())[:8])
        raise Refusal(f"the law on the target has no settable figure {name or f'{block}.{param}'}", some, "name")

    def set(self, name: str, value: float) -> dict:
        """A figure set on the running target: what it now holds and the sample it was set at."""
        self.touched = time.monotonic()
        was = self.target.get(name)
        held, sample = self.target.set(name, value)
        block, param = self.names[name]
        done = {"name": name, "block": block, "param": param, "value": held, "was": was, "sample": sample}
        self.sets.append(done)
        return done


def write_back(scheme: dict, sets: list[dict]) -> dict:
    """The figures as last set, as the lab's design edits: each a block's parameter and its new
    value (the page's setParam), and the scheme with them in, which a lab run takes as it is."""
    last: dict[tuple[str, str], dict] = {}
    for s in sets:
        first = last.get((s["block"], s["param"]))
        last[(s["block"], s["param"])] = s | {"was": first["was"] if first else s["was"]}
    edited = {**scheme, "blocks": [{**b, "params": dict(b.get("params") or {})} for b in scheme["blocks"]]}
    edits = []
    for (block, param), s in last.items():
        for b in edited["blocks"]:
            if b["name"] == block:
                b["params"][param] = s["value"]
        edits.append({"block": block, "param": param, "value": s["value"], "was": s["was"]})
    return {"edits": edits, "scheme": edited}
