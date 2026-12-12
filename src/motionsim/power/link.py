"""The DC link's own parts, between the source and the stage that switches: what charges the
link's capacitors when the source is connected, what connects it, what opens it on a fault, and
what measures it. Each is judged on the figures of the design it sits in.

- **Precharge:** a resistor in series with the link's capacitance while it charges, then shorted
  by the main contactor (a battery) or a relay (the mains). It charges the link to 95 % in three
  time constants (ln 20 of them, exactly), and loses in itself as much energy as the capacitors
  store. The contactor then closes on the last 5 %, through the source's own resistance.
  Without one, the source's whole voltage falls across the capacitors at once.
- **Contactor or relay:** carries the drawn current, and makes its precharged closing current.
- **Fuse:** carries the drawn current derated, rides through the peaks, and breaks the current
  the source gives into a short.
- **Sensing:** the DC current's range and what one step of a 12-bit converter resolves of it.

What is taken, and said with the result: parts by class with ratings the usual of that class
(a contactor makes six times its rating; a fuse carries twice its rating for ten seconds;
a DC fuse of the class breaks 20 kA), and a link wired with 1 mΩ.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from motionsim import guard
from motionsim.errors import Refusal

# What charging to 95 % costs in time constants: e^(-ln 20) = 1/20.
LN20 = math.log(20.0)
# How long a precharge takes where none is given, by what the source is: a pack's contactors
# wait a few tenths of a second; a mains product's inrush limiter is shorted within a second.
PRECHARGE_TIME = {"battery": 0.3, "mains": 0.5, "supply": 0.3}
R_WIRING = 1e-3  # Ω, the link's busbars and cables, where none is given
CLOSE_SHARE = 0.05  # of the source, the most a precharge leaves for the switch that ends it
CLOSE_MARGIN = 0.5  # of what that switch makes, the most its closing step drives
MAKE = 6.0  # a contactor's or relay's making current, in its continuous ratings
FUSE_DERATE = 0.75  # a fuse carries this share of its rating for good
FUSE_PEAK = 2.0  # and this many ratings for ten seconds
FUSE_BREAKS = 20e3  # A, what a DC fuse of the class breaks
ADC_STEPS = 4096  # a 12-bit converter
SENSE_ROOM = 1.5  # a current sensor reads this far over the drawn peak, so a fault is seen
# The ratings parts of each class are sold in, A.
RATINGS = (1, 2, 3, 5, 7.5, 10, 15, 20, 25, 32, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315,
           400, 500, 630, 800, 1000, 1250, 1600)  # fmt: skip


@dataclass(frozen=True)
class Source:
    kind: str  # "battery", "mains" (rectified) or "supply" (a bench or system supply)
    v_max: float  # V the link reaches: a pack full, the mains' peak at its high line
    r: float  # Ω, the source's own resistance seen from the link
    i_rms: float  # A drawn from it for good, on the source's side of the link
    i_peak: float  # A drawn at the most, for seconds
    # A, the most the source lets out (a pack's BMS limit): what its switches and contactor are
    # sized to where it is known.
    i_limit: float | None = None


@dataclass(frozen=True)
class Parts:
    """What the link is built with: which parts are there, and any figure given for them."""

    precharge: bool = True
    contactor: bool = True
    fuse: bool = True
    sensing: bool = True
    precharge_time: float | None = None  # s to 95 %
    precharge_ohm: float | None = None
    contactor_a: float | None = None  # A, its continuous rating
    fuse_a: float | None = None  # A, its rating
    r_wiring: float | None = None


@dataclass
class Block:
    """One of the link's parts as judged: its figures, its checks, a line said for it."""

    id: str
    name: str
    said: str
    figures: dict
    checks: list[guard.Check] = field(default_factory=list)
    assumed: list[str] = field(default_factory=list)

    @property
    def level(self) -> guard.Level:
        return max((c.level for c in self.checks), default=guard.Level.ok)


def rating(amps: float) -> float:
    """The smallest of the class's ratings at or over amps."""
    for r in RATINGS:
        if r >= amps:
            return float(r)
    raise Refusal(f"{amps:.0f} A is past the largest part of its class, {RATINGS[-1]} A", field="link")


def precharge(src: Source, c: float, parts: Parts, contactor_a: float, closer: str = "contactor") -> Block:
    """The link charged through a resistor, then the contactor closed on the last 5 %."""
    r_loop = src.r + (parts.r_wiring if parts.r_wiring is not None else R_WIRING)
    stored = 0.5 * c * src.v_max**2
    if not parts.precharge:
        inrush = src.v_max / r_loop
        level = guard.Level.fail if inrush > MAKE * contactor_a else guard.Level.ok
        said = (
            f"none: connecting puts {src.v_max:.0f} V across {1e6 * c:.0f} µF at once, "
            f"{inrush:,.0f} A through {1e3 * r_loop:.1f} mΩ"
        )
        checks = [
            guard.Check(
                level,
                "inrush",
                f"{inrush:,.0f} A on connecting, against the {MAKE * contactor_a:,.0f} A "
                f"the {closer} makes; a precharge resistor holds it to what the {closer} makes",
                "link.precharge",
            )
        ]
        return Block("precharge", "Precharge", said, {"inrush": inrush, "energy": stored}, checks)
    # The switch closes once the step left drives no more than half what it makes through the
    # loop, and never before the link is within 5 % of the source: a contactor that makes
    # hundreds of amperes closes at 95 %, a relay on a stiff supply waits for the last volt.
    step = min(CLOSE_SHARE * src.v_max, CLOSE_MARGIN * MAKE * contactor_a * r_loop)
    times = math.log(src.v_max / step)  # time constants to get there
    given_time = parts.precharge_time
    t_close = given_time if given_time is not None else PRECHARGE_TIME.get(src.kind, 0.3)
    ohm = parts.precharge_ohm if parts.precharge_ohm is not None else t_close / (times * c) - src.r
    if ohm <= 0:
        raise Refusal("the precharge resistor has to be more than none", field="link.precharge_ohm")
    tau = (ohm + src.r) * c
    t_close = times * tau
    peak = src.v_max / (ohm + src.r)
    closing = step / r_loop
    level = guard.Level.fail if closing > MAKE * contactor_a else guard.Level.ok
    said = (
        f"{ohm:.3g} Ω charges {1e6 * c:.0f} µF to {100 * (1 - step / src.v_max):.3g} % in {1e3 * t_close:.0f} ms, "
        f"{peak:.3g} A at first and {stored:.3g} J lost in the resistor; the {closer} closes on the last {step:.3g} V"
    )
    checks = [
        guard.Check(
            level,
            "closing",
            f"the {closer} closes on {closing:,.0f} A, against the {MAKE * contactor_a:,.0f} A it makes",
            "link.precharge_time",
        )
    ]
    assumed = [] if given_time is not None or parts.precharge_ohm is not None else ["the precharge's time"]
    figures = {"ohm": ohm, "t95": LN20 * tau, "t_close": t_close, "close_at": 1 - step / src.v_max, "peak": peak,
               "energy": stored, "closing": closing}  # fmt: skip
    return Block("precharge", "Precharge", said, figures, checks, assumed)


def carried(src: Source) -> float:
    """A a switch in the link is sized to: the source's own limit where known, else the drawn
    current for good, or half its peak, whichever is more."""
    return max(src.i_rms, src.i_peak / FUSE_PEAK, src.i_limit or 0.0)


def contactor(src: Source, parts: Parts) -> Block:
    a = parts.contactor_a if parts.contactor_a is not None else rating(carried(src))
    over = src.i_peak / a
    level = guard.Level.fail if src.i_rms > a else guard.Level.caution if over > FUSE_PEAK else guard.Level.ok
    name = "Relay" if src.kind == "mains" else "Contactor"
    said = f"{a:g} A: it carries {src.i_rms:.3g} A for good and {src.i_peak:.3g} A at the peak"
    checks = [
        guard.Check(level, "current", f"{src.i_rms:.3g} A for good against its {a:g} A rating", "link.contactor_a")
    ]
    assumed = [] if parts.contactor_a is not None else ["the contactor's rating, the class's next over what it carries"]
    return Block("contactor", name, said, {"rating": a, "i_rms": src.i_rms, "i_peak": src.i_peak}, checks, assumed)


def fuse(src: Source, parts: Parts) -> Block:
    a = parts.fuse_a if parts.fuse_a is not None else rating(max(src.i_rms / FUSE_DERATE, src.i_peak / FUSE_PEAK))
    r_loop = src.r + (parts.r_wiring if parts.r_wiring is not None else R_WIRING)
    fault = src.v_max / r_loop
    checks = [
        guard.Check(
            guard.Level.fail if src.i_rms > FUSE_DERATE * a else guard.Level.ok,
            "current", f"{src.i_rms:.3g} A for good against {FUSE_DERATE * a:.3g} A, {100 * FUSE_DERATE:.0f} % of "
            f"its {a:g} A", "link.fuse_a",
        ),
        guard.Check(
            guard.Level.fail if src.i_peak > FUSE_PEAK * a else guard.Level.ok,
            "peak", f"{src.i_peak:.3g} A at the peak against the {FUSE_PEAK * a:.3g} A it carries for ten seconds",
            "link.fuse_a",
        ),
        guard.Check(
            guard.Level.caution if fault > FUSE_BREAKS else guard.Level.ok,
            "fault", f"a short draws {fault:,.0f} A from the source, against the {FUSE_BREAKS:,.0f} A a DC fuse "
            "of the class breaks", "link.fuse_a",
        ),
    ]  # fmt: skip
    side = "on the mains" if src.kind == "mains" else f"at {src.v_max:.0f} V DC"
    said = f"{a:g} A {side}; a short draws {fault:,.0f} A"
    assumed = [] if parts.fuse_a is not None else ["the fuse's rating, the class's next over the drawn current"]
    return Block("fuse", "Fuse", said, {"rating": a, "fault": fault}, checks, assumed)


def sensing(src: Source) -> Block:
    full = SENSE_ROOM * src.i_peak
    step = 2 * full / ADC_STEPS  # a sensor reading both ways
    share = step / max(src.i_rms, 1e-9)
    level = guard.Level.caution if share > 0.01 else guard.Level.ok
    said = f"±{full:.3g} A full scale; one step of a 12-bit converter is {1e3 * step:.3g} mA"
    checks = [
        guard.Check(
            level,
            "resolution",
            f"one step is {100 * share:.2g} % of the current drawn for good, against 1 %",
            "link.sensing",
        )
    ]
    return Block("sensing", "Current sensing", said, {"full_scale": full, "step": step}, checks)


def judged(src: Source, c: float, parts: Parts | None = None) -> list[Block]:
    """Every part the link has, judged in the order it is met when the source is connected."""
    parts = parts or Parts()
    if c <= 0:
        raise Refusal("the link's capacitance has to be more than none", field="c_link")
    blocks: list[Block] = []
    switch = contactor(src, parts) if parts.contactor else None
    contactor_a = switch.figures["rating"] if switch else rating(carried(src))
    if parts.precharge or parts.contactor:
        closer = switch.name.lower() if switch else "pack's own switch"
        blocks.append(precharge(src, c, parts, contactor_a, closer))
    if switch:
        blocks.append(switch)
    if parts.fuse:
        blocks.append(fuse(src, parts))
    if parts.sensing:
        blocks.append(sensing(src))
    return blocks
