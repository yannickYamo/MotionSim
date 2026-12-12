"""How often a proposed scheme samples, by what its step takes on the made-up controller.

A scheme sampled twice a period (its timing's update "double") is sampled once instead where its
step, as measured on the made-up controller (verdict_chip.STEPS), would take more than
mcu.PROPOSED_SHARE of the double period, and the carrier ratio does not ask for twice: its
current regulator is designed at the sampling rate, or the ratio asks nothing (presets.carrier_meets).
That is how such drives are built: a long step is given the whole period. Only the scheme a
design is proposed (presets.chosen) is paced; every scheme the user picks in the lab, and every
design whose step leaves its margin, is built as before.
"""

from __future__ import annotations

import math
from dataclasses import replace

from motionsim.control import mcu
from motionsim.control.presets import Design, carrier_meets, carrier_need
from motionsim.control.scheme import Scheme
from motionsim.control.verdict_chip import STEPS, fingerprint


def step_worst(scheme: Scheme, design: Design) -> int | None:
    """The measured instructions of the scheme's step, where its blocks are those measured."""
    row = STEPS.get(scheme.id)
    blocks = [{"kind": b.kind, "params": dict(b.params)} for b in scheme.blocks]
    if row is None or fingerprint(blocks) != row["blocks"]:
        return None
    return int(row["salient" if design.ld != design.lq else "surface"][1])


def paced(scheme: Scheme, design: Design) -> Scheme:
    """The scheme as proposed for the design: sampled once a period where twice leaves no margin."""
    if scheme.timing.get("update") != "double" or design.f_sw <= 0:
        return scheme
    ratio = design.f_sw / design.f_out if design.f_out > 0 else math.inf
    if not carrier_meets(carrier_need(ratio), "single", [b.kind for b in scheme.blocks]):
        return scheme
    worst = step_worst(scheme, design)
    if worst is None or worst / (mcu.MEASURED_MHZ * 1e6) <= mcu.PROPOSED_SHARE * 0.5 / design.f_sw:
        return scheme
    return replace(scheme, timing={**scheme.timing, "update": "single"})


def scheme_of(key: str, design: Design) -> Scheme:
    """A scheme by its key, tuned for the design: paced where it is the one the design is proposed."""
    from motionsim.control.presets import BUILDERS, chosen

    built = BUILDERS[key](design)
    return paced(built, design) if key == chosen(design)[0] else built
