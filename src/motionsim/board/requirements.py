"""What a stage asks of its board, worked out from the stage's own part and duty: the power
loop's and gate loop's inductance, the decoupling, the copper, the thermal path under the part,
the clearances and creepages, the sensing and the microcontroller's pins. Every figure carries
where it came from.

    from motionsim.board.requirements import Stage, requirements
    needs = requirements([Stage(...)])   # one dict a stage

A stage is described by the service from a drive's design or a unit's (service/board_needs.py);
nothing here reads a request. A figure is {"value", "unit", "bound", "source"}: bound is "at
most", "at least" or "is", and "value" is None where it could not be worked out, the source then
saying why. "assumed" is true where the figure rests on common practice, not on the design.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from motionsim.board import standards, values
from motionsim.device.schema import Device
from motionsim.engine.point import OperatingPoint

# The engine cautions a turn-off peak past this share of the switch's rating and fails one past
# the rating (engine/caveats.py): the loop is held to the first, and said against the second.
HIGH_VOLTAGE_USE = 0.8
SAG = 0.02  # of the bus: what the decoupling's voltage may fall through one edge
ESL_SHARE = 0.2  # of the loop's limit: the most the decoupling's own inductance may take
CS_SHARE = 0.25  # of the gate's pull below its plateau: the turn-off slowed by at most a third
GATE_USUAL = 50.0  # nH: a gate loop kept under it whatever its damping, common practice
RISE = 20.0  # K, a power track's temperature rise
WEIGHTS = (1, 2, 3, 4)  # oz of copper offered, lightest first
WIDEST = 25.0  # mm: past it at the heaviest copper, a busbar or an inlay
VIA_PITCH = 1.0  # mm between thermal vias of 0.3 mm drill
SHUNT_MOST = 150.0  # A: past this span a Hall sensor, not a shunt
SHUNT_WATTS = 1.0  # W a shunt may lose at the stage's rms current
SAFE_TOUCH = 60.0  # V DC: under it no insulation is asked between power and control

# The exposed pad of a surface-mount package, mm, the usual of its outline (the maker's drawing
# rules): what the thermal vias are placed in.
PADS = {"TO-263": (10.0, 8.0), "TO-252": (6.0, 5.5), "TOLL": (10.0, 7.5)}
LEADED = ("TO-247", "TO-220")

# The firmware template's pins (control/codegen/templates/stm32g4: fw_chip.c's pins() and
# fw_project.py's ADC channels), for the board to confirm: a board may choose others, and
# fw_config.h then says so.
PINS = (
    ("PA8", "TIM1_CH1", "PWM, leg a high"),
    ("PA9", "TIM1_CH2", "PWM, leg b high"),
    ("PA10", "TIM1_CH3", "PWM, leg c high"),
    ("PB13", "TIM1_CH1N", "PWM, leg a low"),
    ("PB14", "TIM1_CH2N", "PWM, leg b low"),
    ("PB15", "TIM1_CH3N", "PWM, leg c low"),
    ("PA6", "TIM1_BKIN", "break input: the overcurrent comparator, active low"),
    ("PB4", "TIM3_CH1", "encoder A"),
    ("PB5", "TIM3_CH2", "encoder B"),
    ("PA0", "ADC1_IN1", "phase a current"),
    ("PA1", "ADC1_IN2", "phase b current"),
    ("PA2", "ADC1_IN3", "phase c current"),
    ("PA3", "ADC1_IN4", "the link's divider"),
)
PINS_FROM = "the firmware template's (fw_chip.c and fw_config.h, chips.py entry stm32g4): the board's to confirm"


@dataclass(frozen=True)
class Net:
    """A power net and the rms current its copper carries."""

    name: str
    i_rms: float
    said: str


@dataclass(frozen=True)
class Insulation:
    """Where insulation is asked, of what kind, at what working voltage (rms or DC), in which
    overvoltage category (1 to 4), and why."""

    between: str
    kind: str
    v_working: float
    category: int
    why: str
    role: str = "power"  # between what: "power" (its own nets), "control", "barrier" or "earth"


@dataclass(frozen=True)
class Sensing:
    """How the stage's current is read: the span either way, A, and the sampling rate, Hz."""

    what: str
    i_span: float
    i_rms: float
    f_sample: float
    said: str


@dataclass(frozen=True)
class Stage:
    """A stage as its board sees it: its part and gate drive, the bus it switches, and the
    current it turns off at the most (all its paralleled switches together)."""

    id: str
    name: str
    kind: str
    part: str
    device: Device | None
    op: OperatingPoint | None
    v_bus: float
    v_top: float
    i_off: float
    i_off_from: str
    f_sw: float | None = None
    parallel: int = 1
    legs: int = 1
    nets: tuple[Net, ...] = ()
    bulk: tuple[float, str] | None = None
    insulation: tuple[Insulation, ...] = ()
    sensing: Sensing | None = None
    pins: bool = False


def figure(value: float | None, unit: str, bound: str, source: str, assumed: bool = False) -> dict:
    """One requirement's figure, with where it came from."""
    shown = None if value is None or not math.isfinite(value) else float(f"{value:.4g}")
    out = {"value": shown, "unit": unit, "bound": bound, "source": source}
    return out | ({"assumed": True} if assumed else {})


def _fall(stage: Stage) -> tuple[float, str] | None:
    """How long the current takes to fall at turn-off, s, and from what: the gate's charge
    through its resistor as the engine's overshoot check takes it, else the datasheet's fall
    time scaled to the gate resistor in use."""
    d, op = stage.device, stage.op
    if d is None:
        return None
    c = d.switch.charge
    if c is not None and op is not None and op.rg_off:
        pulled = c.v_plateau - (op.v_drive_off or 0.0)
        t = (c.q_gs - c.q_g_th) * op.rg_off / pulled
        if t > 0:
            return t, (
                f"the gate pulled from its {c.v_plateau:g} V plateau to threshold through {op.rg_off:g} Ω "
                "(the engine's turn-off fall, engine/caveats.py)"
            )
    timing = d.timing
    if timing is not None:
        rg_int = d.switch.rg_internal or 0.0
        scale = 1.0
        if op is not None and op.rg_off and timing.rg_test:
            scale = (op.rg_off + rg_int) / (timing.rg_test + rg_int)
        return timing.t_f * scale, f"the datasheet's {timing.t_f * 1e9:.3g} ns fall time" + (
            f", scaled to {op.rg_off:g} Ω" if scale != 1.0 and op is not None else ""
        )
    return None


def _package_nh(stage: Stage) -> tuple[float, str] | None:
    """What the two switches' packages add to the loop, nH, the usual of their outline; with
    switches in parallel, each pair has its own loop and the pairs are in parallel."""
    outline = stage.device.package.outline if stage.device is not None else None
    found = values.package(outline or "")
    if found is None:
        return None
    said, loop, _shared, _gate = found
    n = max(stage.parallel, 1)
    each = f"two of {said}, {loop:g} nH each (board/values.py)"
    return 2 * loop / n, each + (f", {n} pairs in parallel" if n > 1 else "")


def power_loop(stage: Stage) -> dict:
    """The commutation loop's limit: L ≤ (V_rating · share − V_top) / (di/dt) at turn-off."""
    fall = _fall(stage)
    d = stage.device
    if d is None or fall is None:
        why = "not worked out: the part gives neither its gate charge nor its fall time"
        return {"l_loop_nh": figure(None, "nH", "at most", why)}
    t, t_from = fall
    di_dt = stage.i_off / t
    v_max = d.ratings.v_max
    room = HIGH_VOLTAGE_USE * v_max - stage.v_top
    most = v_max - stage.v_top
    at = f"{stage.i_off:.4g} A ({stage.i_off_from}) falling in {t * 1e9:.3g} ns: {t_from}"
    out = {
        "di_dt": figure(di_dt * 1e-9, "A/ns", "is", at),
        "l_loop_nh": figure(
            max(room, 0.0) / di_dt * 1e9,
            "nH",
            "at most",
            f"({HIGH_VOLTAGE_USE:g} × {v_max:g} V − {stage.v_top:.4g} V) / {di_dt * 1e-9:.3g} A/ns: the peak at turn-off "
            f"kept under {HIGH_VOLTAGE_USE:.0%} of the rating, where the engine starts to caution",
        ),
        "l_loop_fail_nh": figure(
            max(most, 0.0) / di_dt * 1e9,
            "nH",
            "at most",
            f"({v_max:g} V − {stage.v_top:.4g} V) / {di_dt * 1e-9:.3g} A/ns: past it the peak passes the rating",
        ),
    }
    package = _package_nh(stage)
    if package is not None:
        out["board_nh"] = _board_share(out["l_loop_nh"]["value"], package)
    else:
        out["board_nh"] = figure(None, "nH", "at most", "not worked out: the package's own share is the maker's")
    return out


def _board_share(limit: float, package: tuple[float, str]) -> dict:
    """What is left of the loop's limit for the board's copper once the packages are in it."""
    board = limit - package[0]
    if board > 0:
        return figure(
            board, "nH", "at most", f"the loop's {limit:.4g} nH less the packages' {package[0]:.3g} nH: {package[1]}"
        )
    return figure(
        0.0,
        "nH",
        "at most",
        f"the packages alone ({package[0]:.3g} nH: {package[1]}) pass the loop's {limit:.4g} nH: a package of lower "
        "inductance, a slower turn-off (a larger turn-off resistor) or a lower bus",
    )


def gate_loop(stage: Stage, di_dt: float | None) -> dict:
    """The gate loop damped (L ≤ R²·C/4, its Q at most a half), the source path it shares with
    the power loop, and where the gate resistors go."""
    d, op = stage.device, stage.op
    c = d.switch.charge if d is not None else None
    rg_int = (d.switch.rg_internal or 0.0) if d is not None else 0.0
    rg = (op.rg_off or 0.0) if op is not None else 0.0
    out: dict = {
        "placement": "each gate resistor at its switch's gate pin, the driver as near as the creepage lets it; the "
        "driver's return taken from the switch's Kelvin source pin where it has one, else from the source pad "
        "itself, never from the power path",
    }
    if op is not None and op.rg_on is not None:
        out["rg_on"] = figure(op.rg_on, "Ω", "is", "the gate drive chosen for the part (recommend/gate.py)")
        out["rg_off"] = figure(op.rg_off, "Ω", "is", "the gate drive chosen for the part (recommend/gate.py)")
    if c is None:
        why = "not worked out: the part gives no gate charge; keep the gate loop under 20 nH, the usual for its kind"
        out["l_gate_nh"] = figure(20.0, "nH", "at most", why, assumed=True)
        return out
    c_iss = c.q_gs / c.v_plateau
    r = rg + rg_int
    damped = r * r * c_iss / 4 * 1e9
    said = (
        f"({r:.3g} Ω)² × {c_iss * 1e9:.3g} nF / 4: the gate loop no less than critically damped, "
        "with the input capacitance its gate-source charge over its plateau"
    )
    if damped > GATE_USUAL:
        said = f"{GATE_USUAL:g} nH, common practice: damping alone would allow {damped:.4g} nH ({said})"
    out["l_gate_nh"] = figure(min(damped, GATE_USUAL), "nH", "at most", said, assumed=damped > GATE_USUAL)
    if di_dt:
        pulled = c.v_plateau - ((op.v_drive_off or 0.0) if op is not None else 0.0)
        out["l_cs_nh"] = figure(
            CS_SHARE * pulled / di_dt * 1e9,
            "nH",
            "at most",
            f"{CS_SHARE:g} × {pulled:.3g} V / {di_dt * 1e-9:.3g} A/ns: the shared source path takes at most a "
            "quarter of the gate's pull below its plateau, the turn-off slowed by at most a third",
            assumed=True,
        )
    return out


def decoupling(stage: Stage, loop: dict) -> dict:
    """The capacitors at the switch (their charge through one edge, their own inductance) and
    the bulk capacitors."""
    fall = _fall(stage)
    out: dict = {
        "v_rating": figure(
            stage.v_top / HIGH_VOLTAGE_USE, "V", "at least", f"{stage.v_top:.4g} V at {HIGH_VOLTAGE_USE:.0%} of rating"
        ),
    }
    if fall is not None and stage.v_bus > 0:
        out["c_hf_uf"] = figure(
            stage.i_off * fall[0] / (SAG * stage.v_bus) * 1e6,
            "µF",
            "at least",
            f"{stage.i_off:.4g} A through {fall[0] * 1e9:.3g} ns, the bus falling at most {SAG:.0%} of "
            f"{stage.v_bus:.4g} V: placed across the leg, inside the loop",
        )
    limit = loop.get("l_loop_nh", {}).get("value")
    if limit is not None:
        out["esl_nh"] = figure(
            ESL_SHARE * limit,
            "nH",
            "at most",
            f"{ESL_SHARE:.0%} of the loop's {limit:.4g} nH, the capacitors in parallel",
        )
    if stage.bulk is not None:
        out["bulk_uf"] = figure(stage.bulk[0] * 1e6, "µF", "at least", stage.bulk[1])
    return out


def _weight(i_rms: float) -> tuple[int, float, bool]:
    """The lightest copper whose width stays under WIDEST, the width, and whether one does."""
    for oz in WEIGHTS:
        w = standards.track_width(i_rms, RISE, oz * standards.OZ)
        if w <= WIDEST:
            return oz, w, True
    oz = WEIGHTS[-1]
    return oz, standards.track_width(i_rms, RISE, oz * standards.OZ), False


def copper(stage: Stage) -> list[dict]:
    """Each power net's width and copper weight for its rms current at a 20 K rise."""
    out = []
    for net in stage.nets:
        oz, width, fits = _weight(net.i_rms)
        said = (
            f"{net.i_rms:.4g} A rms ({net.said}) at a {RISE:g} K rise on {oz} oz copper: {standards.WIDTH_FROM}"
            if fits
            else f"{net.i_rms:.4g} A rms ({net.said}) needs {width:.4g} mm even on {oz} oz copper: a busbar, a "
            "copper inlay or several layers in parallel"
        )
        out.append(
            {
                "net": net.name,
                "i_rms": float(f"{net.i_rms:.4g}"),
                "copper_oz": oz,
                "width_mm": figure(width, "mm", "at least", said),
                "busbar": not fits,
            }
        )
    return out


def thermal(stage: Stage) -> dict:
    """The path under the part: vias in a surface-mount pad to the case-to-sink figure the
    thermal solve took, or the heatsink a leaded part or a module is held to."""
    d, op = stage.device, stage.op
    if d is None:
        return {"said": "not worked out: no part"}
    target = op.rth_case_sink if op is not None else None
    outline = d.package.outline
    if d.package.construction == "substrate" or d.package.topology.value != "discrete":
        return {"said": f"a module on its heatsink through its baseplate: no copper path under it; its interface "
                f"{target if target is not None else 'as its package gives'} K/W"}  # fmt: skip
    if outline in LEADED:
        return {"said": f"a leaded {outline} on a heatsink by its tab, insulated where the tab is live; the "
                f"interface {target if target is not None else 'as its package gives'} K/W: no vias"}  # fmt: skip
    if outline not in PADS or target is None:
        why = "the package is not named" if outline not in PADS else "the thermal solve took no case-to-sink figure"
        return {"vias": figure(None, "", "at least", f"not worked out: {why}")}
    per = standards.via_resistance()
    need = math.ceil(per / target)
    w, h = PADS[outline]
    fit = int(w // VIA_PITCH) * int(h // VIA_PITCH)
    out = {
        "vias": figure(
            need,
            "",
            "at least",
            f"{per:.4g} K/W a via (0.3 mm drill, 25 µm plating, 1.6 mm board) "
            f"against the {target:g} K/W case to sink the thermal solve took, each part",
        ),
        "pad_mm": [w, h],
        "fit": fit,
    }
    if need > fit:
        out["said"] = (
            f"{need} vias do not fit under the {outline}'s pad ({fit} at a {VIA_PITCH:g} mm pitch give "
            f"{per / fit:.3g} K/W): an insulated metal substrate, a copper inlay or cooling from the top"
        )
    return out


def insulation(stage: Stage, pollution: int = 2, group: str = "IIIa") -> list[dict]:
    """Each insulation the stage asks for, its clearance and creepage from IEC 60664-1."""
    out = []
    for ins in stage.insulation:
        s = standards.spacing(ins.v_working, ins.category, ins.kind, pollution, group)
        out.append(
            {
                "between": ins.between,
                "kind": ins.kind,
                "v_working": float(f"{ins.v_working:.4g}"),
                "category": ins.category,
                "role": ins.role,
                "why": ins.why,
                "clearance_mm": figure(s.clearance, "mm", "at least", s.clearance_from),
                "creepage_mm": figure(s.creepage, "mm", "at least", s.creepage_from),
            }
        )
    return out


def sensing(stage: Stage) -> dict | None:
    """The current's sensor, its Kelvin connection and its filter's corner against the rate."""
    s = stage.sensing
    if s is None:
        return None
    shunt = s.i_span <= SHUNT_MOST
    out = {
        "what": s.what,
        "kind": "shunt" if shunt else "Hall",
        "span_a": figure(s.i_span, "A", "is", f"either way: {s.said}"),
        "corner_low_hz": figure(
            s.f_sample / 2,
            "Hz",
            "at least",
            f"half the {s.f_sample:.4g} Hz sampling: the filter's lag at the current "
            "loop's usual crossover (a twentieth of the rate) under 6°",
            assumed=True,
        ),
        "corner_high_hz": figure(
            10 * s.f_sample,
            "Hz",
            "at most",
            "ten times the sampling: faster passes the edges' ringing into the sample",
            assumed=True,
        ),
    }
    if shunt:
        out["shunt_mohm"] = figure(
            SHUNT_WATTS / max(s.i_rms, 1e-6) ** 2 * 1e3, "mΩ", "at most", f"{SHUNT_WATTS:g} W at {s.i_rms:.4g} A rms"
        )
        out["kelvin"] = "four-terminal: the sense lines from the shunt's own sense pads, routed as a pair to the " + (
            "amplifier, away from the switch node"
            if stage.v_top < SAFE_TOUCH
            else "isolated amplifier, away from the switch node; the shunt sits past the safe-to-touch voltage"
        )
    else:
        out["kelvin"] = "a Hall sensor round the conductor, its output a pair to the ADC; no Kelvin connection"
    return out


def pins(stage: Stage) -> dict | None:
    """The microcontroller's pins the firmware template takes."""
    if not stage.pins:
        return None
    return {
        "source": PINS_FROM,
        "pins": [{"pin": p, "function": f, "for": w} for p, f, w in PINS],
    }


def stage_requirements(stage: Stage) -> dict:
    """Everything one stage asks of its board."""
    loop = power_loop(stage)
    di_dt = loop["di_dt"]["value"] * 1e9 if "di_dt" in loop else None
    return {
        "id": stage.id,
        "name": stage.name,
        "kind": stage.kind,
        "part": stage.part,
        "at": {
            "v_bus": float(f"{stage.v_bus:.4g}"),
            "v_top": float(f"{stage.v_top:.4g}"),
            "i_off": float(f"{stage.i_off:.4g}"),
            "i_off_from": stage.i_off_from,
            "f_sw": stage.f_sw,
            "parallel": stage.parallel,
            "legs": stage.legs,
        },
        "power_loop": loop,
        "gate_loop": gate_loop(stage, di_dt),
        "decoupling": decoupling(stage, loop),
        "copper": copper(stage),
        "thermal": thermal(stage),
        "insulation": insulation(stage),
        "sensing": sensing(stage),
        "pins": pins(stage),
    }


def requirements(stages: list[Stage]) -> list[dict]:
    """What each stage asks of its board."""
    return [stage_requirements(s) for s in stages]
