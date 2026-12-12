"""The unit's parts and what a case of it is: the stages, the limits and a running case."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from motionsim import front_end as fe
from motionsim import guard
from motionsim.device.schema import Device
from motionsim.engine.point import OperatingPoint
from motionsim.errors import Refusal
from motionsim.pack import Pack
from motionsim.power import ac_out, dcdc
from motionsim.power.auxrail import How, Tree
from motionsim.power.passives import Wound

# A junction is held this far under its rating, as a drive's is.
MARGIN = 25.0
# A lead-acid 12 V supply is held at this voltage by the unit's own DC-DC stage.
TWELVE = 14.0
# The unit's own 12 V supply, as its limits name it.
AUX = "12 V supply"
# The inverter's legs: two levels, or three (power/three_level.py).
LEGS = ("two", "t_type", "npc")


@dataclass(frozen=True)
class Case:
    """The conditions a unit is run in: its load's power factor, the pack's charge (0 to 1), and
    the cells' and the air's temperature, °C."""

    power_factor: float
    soc: float
    t_cells: float
    t_air: float


@dataclass(frozen=True)
class Part:
    """A stage's switch, its conditions (gate drive, dead time, cooling), and how many sit in
    parallel at a position."""

    device: Device
    op: OperatingPoint
    f_sw: float | None = None
    parallel: int = 1

    def at_air(self, t_air: float) -> OperatingPoint:
        """The conditions in an air temperature: a heatsink in air takes it as its own; one held
        at a temperature keeps that temperature, lifted by as much as the air is."""
        return replace(
            self.op, t_sink=t_air if self.op.rth_sink is not None else self.op.t_sink, parallel=self.parallel
        )


# The ways the stage that holds the bus may be made: a boost, a dual active bridge or a CLLC.
BUS_KINDS = ("boost", "dab", "cllc")
# The ways a charger's isolated stage may be made.
CHARGER_KINDS = ("dab", "cllc")


@dataclass(frozen=True)
class Boost:
    """The stage that holds the bus from the pack. A boost (`kind` "boost") of `phases`
    interleaved; or `bridges` dual active bridges ("dab") or CLLCs ("cllc") alike, each with its
    own transformer, sharing the load, on `part` at its f_sw (left out: the usual for the part
    and the way), wound for the middle of the pack's voltages. Left out, the number of bridges
    is the fewest whose transformer can be built (beside_dcdc)."""

    part: Part
    v_bus: float  # V, held
    phases: int = 2
    inductance: float | None = None
    kind: str = "boost"
    bridges: int | None = None

    @property
    def bridged(self) -> bool:
        """Made of bridges across transformers, not a boost."""
        return self.kind != "boost"


@dataclass(frozen=True)
class Aux:
    """The unit's own needs (fans, controller, contactors), drawn through its 12 V supply."""

    watts: float
    part: Part  # the bus side's bridge
    part_low: Part  # the 12 V side's
    inductance: float | None = None


@dataclass(frozen=True)
class Chargers:
    count: int
    each: float  # W, the most one gives the pack
    mains: fe.Mains
    pfc: Part
    bridge: Part  # its isolated stage, both sides
    inlet: float  # W, the most an AC point gives
    dc_fast: float | None = None  # W, a DC fast charger's, straight onto the pack
    kind: str = "dab"  # its isolated stage: a dual active bridge ("dab") or a CLLC ("cllc")
    f_sw: float | None = None  # Hz, that stage's (a CLLC's resonance); left out, its bridge part's

    @property
    def f_bridge(self) -> float | None:
        """Hz the isolated stage is asked to switch at (a CLLC: its tank's resonance); None: the
        usual for its part."""
        return self.f_sw or self.bridge.f_sw


@dataclass(frozen=True)
class Unit:
    """A battery power unit. Its inverter's legs are two-level (`legs` "two"), or three-level:
    "t_type" (the inverter's part outside, standing the whole bus, and `inner` inside, standing
    half of it; left out, the inverter's part there too) or "npc" (the inverter's part
    throughout, each standing half the bus; `inner` is not used)."""

    pack: Pack
    output: ac_out.Output
    rated_va: float
    inverter: Part
    boost: Boost | None = None
    aux: Aux | None = None
    chargers: Chargers | None = None
    supplies: tuple[tuple[str, How], ...] = ()  # what was entered for its control supplies' rails
    legs: str = "two"
    inner: Part | None = None
    bank: float = 1.0  # the bus's capacitors, times the bank sized to hold it (capacitors.bus_capacitance)

    def __post_init__(self) -> None:
        if self.legs not in LEGS:
            raise Refusal(f"an inverter's legs are one of {', '.join(LEGS)}, and {self.legs!r} was given", field="legs")


@dataclass(frozen=True)
class Limit:
    stage: str
    topic: str
    words: str
    level: guard.Level


@dataclass
class Running:
    """A unit running one load, at a charge, a cell temperature and an air temperature."""

    p_load: float
    power_factor: float
    soc: float
    t_cells: float
    t_air: float
    inverter: ac_out.AcOut | None = None
    boost: dcdc.DcDc | None = None
    aux: dcdc.DcDc | None = None
    p_pack: float = 0.0
    v_pack: float | None = None
    limits: list[Limit] = field(default_factory=list)
    # Its capacitor banks at this load, under the stage each belongs to.
    capacitors: dict[str, list[Wound]] = field(default_factory=dict)
    supplies: Tree | None = None  # the unit's own control supplies

    @property
    def i_pack(self) -> float | None:
        return None if not self.v_pack else self.p_pack / self.v_pack

    @property
    def efficiency(self) -> float | None:
        """From the cells to the outlets, with the unit's own needs counted as lost."""
        return self.p_load / self.p_pack if self.p_pack > 0 and self.p_load > 0 else None

    @property
    def first(self) -> Limit | None:
        fails = [x for x in self.limits if x.level is guard.Level.fail]
        return fails[0] if fails else None
