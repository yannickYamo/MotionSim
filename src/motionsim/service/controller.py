"""The Controller block of a design: the made-up controller proposed for it with its reason, the
library of families (control/mcu_library.py) each saying what it changes for this design, and
the user's own figures or datasheet read beside it.

POST /api/controller takes the control lab's design request (motor, conditions, device, load,
application), with `controller` where one is chosen, and answers:

    proposed   the made-up controller, as the design is proposed with it
    chosen     the controller in use (the made-up one where none is chosen), with its step
    library    every family of the library: what it is, and what it changes for this design
    scheme     the scheme the design starts on, its control rate and switching frequency

The control step's time is the lab verdict's own (control/verdict_chip.py): measured on the
made-up controller, an estimate with its band on any other, never a fit or misfit where the band
reaches across the share of the period a step may take. Where the design cannot be made yet (no
part chosen), the controllers are said without a step.

POST /api/controller/read takes {"name", "base64"}: a datasheet of a controller not in the
library, read by code alone (control/mcu_read.py), each field beside the page and line it came from.
"""

from __future__ import annotations

import base64
import binascii
import tempfile
from pathlib import Path

from motionsim.control import mcu, mcu_read
from motionsim.control.codegen.chips import BY_ID as PROFILES
from motionsim.control.mcu_library import BY_ID, FAMILIES, MADE, Family
from motionsim.control.verdict_chip import SHARE, STEPS, fingerprint
from motionsim.errors import Refusal
from motionsim.observe import provider
from motionsim.service.workspace import Workspace
from motionsim.text import said as figure

MOST_BYTES = 30 * 1024 * 1024  # a controller's datasheet, as the board reader's file


def _pc(x: float) -> str:
    return f"{figure(100 * x, 3)} %"


def _design_step(data: dict, ws: Workspace) -> dict | None:
    """The scheme the design starts on, its control rate and the instructions of its step as
    measured; None where the design cannot be made yet."""
    from motionsim.control.presets import context
    from motionsim.service.control.design import _designed, _scheme
    from motionsim.service.control.judging import _blocks

    try:
        design, _ = _designed(data, ws)
        scheme = _scheme({"scheme": data.get("scheme")}, design)
        ctx = context(design, scheme)
    except (Refusal, KeyError, TypeError, ValueError):
        return None
    row = STEPS.get(scheme.id)
    salient = ctx.ld != ctx.lq
    blocks = _blocks(scheme)
    measured = row is not None and fingerprint(blocks) == row["blocks"]
    return {
        "id": scheme.id, "label": scheme.label, "f_control": 1.0 / ctx.ts0, "f_sw": design.f_sw,
        "worst": row["salient" if salient else "surface"][1] if measured and row else None, "salient": salient,
    }  # fmt: skip


def step_on(chip: mcu.Chip, scheme: dict | None) -> dict | None:
    """The step's time on a chip against its period: measured or estimated, with its band and
    how it stands. None where the scheme's step was not measured."""
    if not scheme or not scheme.get("worst"):
        return None
    period = 1.0 / scheme["f_control"]
    e = mcu.step_time(scheme["worst"], chip)
    stands = mcu.judged_share(e, period, SHARE)
    load = e.least / period
    said = (
        f"measured, {_pc(load)} of its period"
        if e.measured
        else f"estimated {_pc(e.low / period)} to {_pc(e.high / period)} of its period"
    )
    said += {"does not fit": ": does not fit", "close": ": close to the limit, check on the chip"}.get(stands, "")
    return {
        "measured": e.measured, "load": load, "low": e.low / period, "high": e.high / period,
        "stands": stands, "limit": SHARE, "said": said,
    }  # fmt: skip


def target_of(chip: mcu.Chip) -> dict:
    """What the C export targets on a chip: the firmware template where the chip is the template's
    class, else the law in portable C for the family's toolchain, its peripheral layer the port's."""
    family = chip.family
    template = chip.measured
    profile = PROFILES.get(family.target) if family and family.target else None
    toolchain = family.toolchain if family else "your toolchain"
    if template:
        said = "the law in C with its firmware template for a Cortex-M4F at 170 MHz (timers, converters, trips)"
    else:
        said = (
            f"the law in C99 for {toolchain}"
            + (f", with the port's profile for {profile.name}" if profile else "")
            + (", its boundary in integer arithmetic (no FPU)" if chip.fpu == "none" else "")
            + "; the peripheral layer (timers, converters) is written for the chip"
        )
    return {
        "family": chip.id, "template": template, "toolchain": toolchain,
        "flags": list(profile.flags) if profile else [], "fixed_point": chip.fpu == "none", "said": said,
    }  # fmt: skip


def _changes(f: Family, chip: mcu.Chip, scheme: dict | None) -> list[str]:
    """What a family changes for this design, each in a few words."""
    out = []
    step = step_on(chip, scheme)
    if step:
        out.append(f"CPU load {step['said']}")
    if scheme:
        khz = scheme["f_control"] / 1000
        low, high = f.rate_khz
        if not low <= khz <= high:
            out.append(
                f"its drives usually run at {low:g} to {high:g} kHz; this design's control runs at {khz:.3g} kHz"
            )
        out.append(f"{mcu.pwm_bits(chip, scheme['f_sw']):.1f}-bit PWM at {scheme['f_sw'] / 1000:.3g} kHz")
    if f.fpu == "none":
        out.append("fixed point, or the law in software floating point")
    if not f.dead_time:
        out.append("the dead time from the gate driver")
    out.append(f"C export: {target_of(chip)['said']}")
    return out


def describe(f: Family, scheme: dict | None) -> dict:
    """A family as the door shows it: what it is, and what it changes for this design."""
    chip = mcu.resolved({"family": f.id})
    return {
        "id": f.id, "name": f.name, "core": f.core_said, "core_id": f.core, "fpu": f.fpu, "clock_mhz": f.clock_mhz,
        "pwm": f.pwm, "dead_time": f.dead_time, "adc": f.adc, "adc_sync": f.adc_sync, "runs": f.runs,
        "toolchain": f.toolchain, "rate_khz": list(f.rate_khz), "implication": f.implication,
        "step": step_on(chip, scheme), "changes": _changes(f, chip, scheme), "target": target_of(chip),
    }  # fmt: skip


def _own(chip: mcu.Chip, scheme: dict | None) -> dict:
    """The user's own controller, as its figures say it."""
    bits = mcu.pwm_bits(chip, scheme["f_sw"]) if scheme else None
    return {
        "id": mcu.OWN, "name": chip.name, "core": mcu.CORES[chip.core].said, "core_id": chip.core, "fpu": chip.fpu,
        "clock_mhz": chip.clock_mhz, "pwm_ns": chip.pwm_ns, "pwm_bits": bits, "adc_bits": chip.adc_bits,
        "adc_msps": chip.adc_msps, "step": step_on(chip, scheme), "target": target_of(chip),
    }  # fmt: skip


MEASURED_WHY = (
    "a vendor-free 32-bit controller of the class most drives are built on, with an FPU, timers that "
    "insert the dead time and converters started by the PWM; the control step is measured on it"
)


def _proposal(scheme: dict | None) -> dict:
    """The made-up controller proposed for the design, and why: its faster class where the measured
    class's step leaves no margin in the period."""
    period = 1.0 / scheme["f_control"] if scheme else None
    chip = mcu.proposed(scheme.get("worst") if scheme else None, period)
    out = describe(BY_ID[chip.id], scheme)
    out["why"] = MEASURED_WHY
    if not chip.measured and scheme and period:
        share = scheme["worst"] / (mcu.MEASURED_MHZ * 1e6) / period
        what = "its current reference is solved every step" if scheme.get("salient") else "its step is long"
        out["why"] = f"{what}: a {mcu.MEASURED_MHZ:g} MHz class would need {_pc(share)} of the period"
    if scheme:
        out["pwm_bits"] = mcu.pwm_bits(chip, scheme["f_sw"])
    return out


def route(data: dict, ws: Workspace) -> dict:
    """POST /api/controller."""
    chip = mcu.resolved(data.get("controller"))
    scheme = _design_step(data, ws)
    proposed = _proposal(scheme)
    if mcu.kept(data.get("controller")):
        chosen = proposed
    else:
        chosen = _own(chip, scheme) if chip.family is None else describe(chip.family, scheme)
    return {
        "proposed": proposed,
        "chosen": chosen,
        "library": [describe(f, scheme) for f in FAMILIES if f.id not in MADE],
        "scheme": None if scheme is None else {k: scheme[k] for k in ("id", "label", "f_control", "f_sw")},
    }


def route_read(data: dict, _ws: Workspace) -> dict:
    """POST /api/controller/read: a controller's datasheet in base64, read by code alone."""
    given = data.get("base64")
    if not isinstance(given, str) or not given:
        raise Refusal("no datasheet is given", "give the datasheet's PDF in base64 under base64", "base64")
    if len(given) > MOST_BYTES * 4 // 3 + 4:
        raise Refusal("the file is larger than a controller's datasheet", "give the datasheet's own PDF", "base64")
    try:
        raw = base64.b64decode(given, validate=True)
    except (binascii.Error, ValueError):
        raise Refusal("the datasheet is not base64", "give the PDF's bytes in base64", "base64") from None
    name = Path(str(data.get("name") or "datasheet.pdf")).name[:120]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "datasheet.pdf"
        path.write_bytes(raw)
        try:
            return mcu_read.read(path, name)
        except provider.ReaderFailed as failed:
            raise Refusal(str(failed), failed.fix or "give the datasheet's own PDF", "base64") from None
        except provider.NoReader as missing:
            raise Refusal(str(missing), "install the reader's libraries", "base64") from None


def target_line(chip: mcu.Chip) -> str:
    """The README's line on the controller the bundle is for, where one was chosen."""
    return (
        f"## The controller\n\nFor {chip.name}: {target_of(chip)['said']}. TARGET.md has what it means for the port.\n"
    )


def target_md(chip: mcu.Chip, f_sw: float, f_control: float) -> str:
    """TARGET.md: the controller chosen, what the export targets on it and what the port is to do."""
    t = target_of(chip)
    family = chip.family
    lines = [
        f"# The controller: {chip.name}",
        "",
        f"- Core: {mcu.CORES[chip.core].said}, {chip.clock_mhz:.4g} MHz, "
        + ("no FPU" if chip.fpu == "none" else f"{chip.fpu}-precision FPU"),
        f"- Toolchain: {t['toolchain']}" + (f" ({' '.join(t['flags'])})" if t["flags"] else ""),
        f"- PWM: {mcu.pwm_bits(chip, f_sw):.1f} bits at {f_sw / 1000:.4g} kHz, centre-aligned"
        + (f"; {family.pwm}" if family else ""),
        f"- Control rate: {f_control / 1000:.4g} kHz"
        + (f" (its drives usually run at {family.rate_khz[0]:g} to {family.rate_khz[1]:g} kHz)" if family else ""),
        "",
        f"The export: {t['said']}.",
    ]
    if chip.fpu == "none":
        lines += [
            "",
            "No FPU: the law runs as it was proved, in software floating point; its boundary (converter counts "
            "in, compare counts out) is to be written in integer arithmetic. The step's time on this chip is an "
            "estimate: measure it on the chip before the drive is powered.",
        ]
    elif not chip.measured:
        lines += [
            "",
            "The step's time on this chip is an estimate, scaled from the measured Cortex-M4F: check it on the chip.",
        ]
    if family and not family.dead_time:
        lines += ["", "Its PWM timer inserts no dead time: take a gate driver that sets its own."]
    return "\n".join(lines) + "\n"
