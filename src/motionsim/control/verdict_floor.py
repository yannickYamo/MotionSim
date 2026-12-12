"""An observer's floor: the lowest speed it holds the rotor at, against the design point and
against a motion that reverses or runs under it."""

from __future__ import annotations

from motionsim.control.verdict_finding import GOOD, IMPROVE, Advice, Grade, _block, _finding, _lever, _n, _num, _pc
from motionsim.text import written

# An observer's floor: a design point under it, on a real stage, is one the observer cannot
# hold; one under twice it holds with little to spare (the closed form's margin is already in
# the floor). A motion that reverses, or that runs under the floor, needs the open-loop start
# to take it through.
FLOOR_ROOM = 2.0
HANDBACK_SHARE = 0.8  # of the hand-over speed: startup.HYSTERESIS, the most the hysteresis allows


def _handed_back(start: dict, said: str) -> dict:
    """A motion that goes under the floor on a scheme with an open-loop start it is not handed
    back to: the hand-back that takes it through."""
    handover = _num((start.get("params") or {}).get("handover"))
    lever = _lever(start, "handback", "set", HANDBACK_SHARE * handover if handover else None)
    # What the C export does with a hand-back is the export's to say, where it is asked.
    expect = "with a hand-back the drive goes open loop under the floor and through standstill"
    head = "the motion goes under the observer's floor"
    return _finding("floor", "sensing", Grade(IMPROVE, 1), said, Advice(lever, expect), head=head)


def _floor(q: dict) -> list[dict]:
    f = q.get("floor") or {}
    here, hardware, design = _num(f.get("rpm")), _num(f.get("hardware_rpm")), _num(f.get("design_rpm"))
    if here is None or hardware is None or design is None:
        return []
    said = f"observer floor {_n(here)} rpm" + (
        f", {_n(hardware)} rpm on a stage with its dead time uncompensated"
        if written(hardware, 3) != written(here, 3)
        else ""
    )
    motion = f.get("motion") or {}
    under, reverses = _num(motion.get("under_share")), bool(motion.get("reverses"))
    back = _num(f.get("handback_rpm")) or 0.0
    start = _block(q, kind="if_startup")
    if design < hardware:
        said += f"; the design point, {_n(design)} rpm, is under it"
        return [
            _finding(
                "floor",
                "sensing",
                Grade(IMPROVE, 2),
                said,
                Advice({"kind": "scheme", "to": "foc_servo"}, "an encoder holds the rotor at any speed"),
                head=f"the design point is under the observer's floor of {_n(hardware)} rpm",
            )
        ]
    said += f"; design point {_n(design / hardware, 2)}× it"
    if (reverses or (under or 0.0) > 0.0) and back <= 0.0 and start is not None:
        said += ", and the motion " + (
            "reverses through standstill" if reverses else f"spends {_pc(under or 0.0)} of its time under it"
        )
        return [_handed_back(start, said)]
    if design < FLOOR_ROOM * hardware:
        head = f"the design point is only {_n(design / hardware, 2)} times the observer's floor"
        return [_finding("floor", "sensing", Grade(IMPROVE, 1), said, head=head)]
    head = f"the design point is {_n(design / hardware, 2)} times the observer's floor"
    return [_finding("floor", "sensing", Grade(GOOD, 0), said, head=head)]
