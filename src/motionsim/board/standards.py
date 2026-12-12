"""The standard figures a board's requirements are read from: the insulation coordination of
IEC 60664-1 (which IEC 61800-5-1 for drives and IEC 62368-1 for equipment take over), the
copper's current from IPC-2221's closed form, and a plated via's thermal resistance.

Only the rows a power stage reaches are written here, each with its table named; nothing is
copied whole. Between two rows a creepage is taken at the next row up (the standard allows a
straight line between them; the next row up is never under it).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# IEC 60664-1, Annex F, Table F.1: the rated impulse voltage, V, of equipment fed from the mains,
# by the line-to-neutral voltage the mains' nominal voltage gives (up to and including it), for
# overvoltage categories I, II, III and IV.
IMPULSE = (
    (50.0, (330.0, 500.0, 800.0, 1500.0)),
    (100.0, (500.0, 800.0, 1500.0, 2500.0)),
    (150.0, (800.0, 1500.0, 2500.0, 4000.0)),
    (300.0, (1500.0, 2500.0, 4000.0, 6000.0)),
    (600.0, (2500.0, 4000.0, 6000.0, 8000.0)),
    (1000.0, (4000.0, 6000.0, 8000.0, 12000.0)),
)
IMPULSE_TABLE = "IEC 60664-1, Table F.1 (rated impulse voltage)"
# The preferred series of impulse voltages, V: reinforced insulation takes the step above basic's
# (IEC 60664-1, 5.1.6).
SERIES = (330.0, 500.0, 800.0, 1500.0, 2500.0, 4000.0, 6000.0, 8000.0, 12000.0, 15000.0)

# IEC 60664-1, Table F.2: the clearance, mm, that withstands an impulse voltage, V, in an
# inhomogeneous field (case A) up to 2000 m. Pollution degree 2 asks at least 0.2 mm, and 3 at
# least 0.8 mm, whatever the voltage.
CLEARANCE = (
    (330.0, 0.01),
    (500.0, 0.04),
    (800.0, 0.1),
    (1500.0, 0.5),
    (2500.0, 1.5),
    (4000.0, 3.0),
    (6000.0, 5.5),
    (8000.0, 8.0),
    (12000.0, 14.0),
    (15000.0, 18.0),
)
CLEARANCE_TABLE = "IEC 60664-1, Table F.2 (clearances for transient overvoltages, inhomogeneous field)"
LEAST_CLEARANCE = {2: 0.2, 3: 0.8}

# IEC 60664-1, the creepage table against tracking (Table F.4 in the 2007 edition, F.5 in the
# 2020 edition): mm by the rms (or DC) working voltage, V, for basic insulation, in pollution
# degrees 2 and 3 and material groups I, II and III. A board's FR-4 is group IIIa (CTI 175 to
# 399) unless its maker states a higher CTI.
CREEPAGE = {
    2: (
        (50.0, (0.6, 0.85, 1.2)),
        (100.0, (0.71, 1.0, 1.4)),
        (125.0, (0.75, 1.05, 1.5)),
        (160.0, (0.8, 1.1, 1.6)),
        (200.0, (1.0, 1.4, 2.0)),
        (250.0, (1.25, 1.8, 2.5)),
        (320.0, (1.6, 2.2, 3.2)),
        (400.0, (2.0, 2.8, 4.0)),
        (500.0, (2.5, 3.6, 5.0)),
        (630.0, (3.2, 4.5, 6.3)),
        (800.0, (4.0, 5.6, 8.0)),
        (1000.0, (5.0, 7.1, 10.0)),
        (1250.0, (6.3, 9.0, 12.5)),
        (1600.0, (8.0, 11.0, 16.0)),
    ),
    3: (
        (50.0, (1.5, 1.7, 1.9)),
        (100.0, (1.8, 2.0, 2.2)),
        (125.0, (1.9, 2.1, 2.4)),
        (160.0, (2.0, 2.2, 2.5)),
        (200.0, (2.5, 2.8, 3.2)),
        (250.0, (3.2, 3.6, 4.0)),
        (320.0, (4.0, 4.5, 5.0)),
        (400.0, (5.0, 5.6, 6.3)),
        (500.0, (6.3, 7.1, 8.0)),
        (630.0, (8.0, 9.0, 10.0)),
        (800.0, (10.0, 11.0, 12.5)),
        (1000.0, (12.5, 14.0, 16.0)),
        (1250.0, (16.0, 18.0, 20.0)),
        (1600.0, (20.0, 22.0, 25.0)),
    ),
}
# The same table's column for printed wiring material in pollution degree 2 (any material group
# but IIIb), to 1000 V: what a board's own copper is held to.
PRINTED = (
    (50.0, 0.04), (63.0, 0.063), (80.0, 0.1), (100.0, 0.16), (125.0, 0.25), (160.0, 0.4), (200.0, 0.63),
    (250.0, 1.0), (320.0, 1.6), (400.0, 2.0), (500.0, 2.5), (630.0, 3.2), (800.0, 4.0), (1000.0, 5.0),
)  # fmt: skip
CREEPAGE_TABLE = "IEC 60664-1, the creepage table against tracking (F.4 in the 2007 edition, F.5 in 2020)"
GROUPS = {"I": 0, "II": 1, "IIIa": 2, "IIIb": 2}

KINDS = ("functional", "basic", "reinforced")


@dataclass(frozen=True)
class Spacing:
    """A clearance and a creepage, mm, with what each was read from."""

    clearance: float
    creepage: float
    impulse: float  # V the clearance withstands
    clearance_from: str
    creepage_from: str


def impulse(v_line: float, category: int) -> float:
    """The rated impulse voltage, V, for a line-to-neutral voltage and an overvoltage category
    (1 to 4). Past 1000 V the table's last row is taken, and said by the caller."""
    row = next((r for v, r in IMPULSE if v_line <= v), IMPULSE[-1][1])
    return row[min(max(category, 1), 4) - 1]


def step_up(v_impulse: float) -> float:
    """The impulse voltage one step above in the preferred series: reinforced insulation's."""
    return next((v for v in SERIES if v > v_impulse), SERIES[-1])


def clearance(v_impulse: float, pollution: int) -> float:
    """The clearance, mm, that withstands an impulse voltage, at the next row up."""
    mm = next((c for v, c in CLEARANCE if v_impulse <= v), CLEARANCE[-1][1])
    return max(mm, LEAST_CLEARANCE.get(pollution, 0.0))


def creepage(v_working: float, pollution: int, group: str) -> tuple[float, str]:
    """Basic insulation's creepage, mm, for a working voltage, at the next row up, and the
    column read: printed wiring material in pollution degree 2 to 1000 V, else the material's."""
    if pollution == 2 and group != "IIIb" and v_working <= PRINTED[-1][0]:
        mm = next(c for v, c in PRINTED if v_working <= v)
        return mm, "printed wiring material, pollution degree 2"
    return _material(v_working, pollution, group), f"pollution degree {pollution}, material group {group}"


def _material(v_working: float, pollution: int, group: str) -> float:
    rows = CREEPAGE[pollution if pollution in CREEPAGE else 2]
    column = GROUPS.get(group, 2)
    return next((r[column] for v, r in rows if v_working <= v), rows[-1][1][column])


def spacing(v_working: float, category: int, kind: str, pollution: int = 2, group: str = "IIIa") -> Spacing:
    """What insulation of a kind asks at a working voltage (rms or DC) in an overvoltage
    category: its clearance from the impulse voltage (a step up for reinforced), and its creepage
    (twice basic's for reinforced, IEC 60664-1, 5.2.2.5). Functional insulation takes basic's
    figures here: they are the least a board is laid out to."""
    v_imp = impulse(v_working, category)
    said_imp = f"{v_imp:g} V impulse for {v_working:.4g} V in overvoltage category {_roman(category)} ({IMPULSE_TABLE})"
    if kind == "reinforced":
        v_imp = step_up(v_imp)
        said_imp += f", reinforced a step up to {v_imp:g} V (IEC 60664-1, 5.1.6)"
    times = 2.0 if kind == "reinforced" else 1.0
    least, column = creepage(v_working, pollution, group)
    gap = clearance(v_imp, pollution)
    # A creepage is never less than its clearance (IEC 60664-1, 5.2.2.1).
    return Spacing(
        gap,
        max(times * least, gap),
        v_imp,
        f"{said_imp}; {CLEARANCE_TABLE}, pollution degree {pollution}",
        f"{least:g} mm for {v_working:.4g} V, {column} ({CREEPAGE_TABLE})"
        + (", twice for reinforced (IEC 60664-1, 5.2.2.5)" if times > 1 else ""),
    )


def _roman(n: int) -> str:
    return ("I", "II", "III", "IV")[min(max(n, 1), 4) - 1]


# IPC-2221's closed form for a track's current: I = k · ΔT^0.44 · A^0.725, A in square mils,
# k = 0.048 on an outer layer and 0.024 on an inner one. IPC-2152's charts replaced it and
# give an inner layer about what an outer one carries; on a board with planes they give more
# than this, so a width from it is on the safe side.
K_OUTER, K_INNER = 0.048, 0.024
MIL = 0.0254  # mm
OZ = 0.0347  # mm of copper in one ounce a square foot
WIDTH_FROM = "IPC-2221's closed form for an outer layer (IPC-2152's charts give a board with planes more)"


def track_width(i_rms: float, rise: float, copper_mm: float, outer: bool = True) -> float:
    """The width, mm, of a track carrying i_rms with a temperature rise of `rise` kelvin."""
    k = K_OUTER if outer else K_INNER
    area = (i_rms / (k * rise**0.44)) ** (1 / 0.725)  # square mils
    return area / (copper_mm / MIL) * MIL


def track_current(width_mm: float, rise: float, copper_mm: float, outer: bool = True) -> float:
    """What a track of a width carries, A rms, at a temperature rise: track_width turned round."""
    k = K_OUTER if outer else K_INNER
    area = (width_mm / MIL) * (copper_mm / MIL)
    return k * rise**0.44 * area**0.725


# A plated via's own thermal resistance through the board: the barrel's copper ring along its
# length, the copper's conductivity 385 W/(m·K). The fill (air, or epoxy) is left out.
K_COPPER = 385.0


def via_resistance(drill_mm: float = 0.3, plating_mm: float = 0.025, board_mm: float = 1.6) -> float:
    """K/W through one plated via."""
    outer = drill_mm / 2 + plating_mm
    ring = math.pi * (outer**2 - (drill_mm / 2) ** 2) * 1e-6  # m²
    return board_mm * 1e-3 / (K_COPPER * ring)
