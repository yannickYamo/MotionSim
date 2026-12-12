"""A stage's wound parts, built once and judged wherever the stage runs.

An inductor or a transformer is built for what its stage holds for good (`Built`): the power
that heats it, the voltage that power is passed at, and the room kept over that power's peak
current for the seconds an overload lasts. Built, it is the same part at every load: what it
loses there, how far its flux stands from the material's limit and how hot it settles are worked
out at that load (`Wound`). Its loss is the stage's, drawn at the stage's input like the
switches'.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from motionsim import guard
from motionsim.power.magnetics import inductors, transformers
from motionsim.power.magnetics.thermal import T_AIR, Air


@dataclass(frozen=True)
class Built:
    """What a stage's wound parts are built for. Left out of a stage's asking, they are built
    for the very point asked, with no room over it, in still air."""

    power: float  # W the stage passes for good
    v_a: float | None = None  # V on side a while it does (left out: as asked)
    room: float = 1.0  # the peak current kept free, over that power's
    moving_air: bool = False
    t_air: float = T_AIR  # °C, the air they are built for
    t_now: float | None = None  # °C, the air at the point asked (left out: the air built for)

    @property
    def air(self) -> Air:
        """The air they are built for."""
        return Air(self.t_air, self.moving_air)

    @property
    def air_now(self) -> Air:
        return Air(self.t_air if self.t_now is None else self.t_now, self.moving_air)


@dataclass(frozen=True)
class Wound:
    """One kind of wound part in a stage, at a load: how many alike, what they lose together,
    the room they take, and each one's checks there."""

    id: str  # "inductor", "transformer" or "series_inductor"
    name: str
    count: int
    loss: float  # W, all of them
    volume: float  # m³, all of them
    said: str
    figures: dict[str, float | str] = field(default_factory=dict, hash=False, compare=False)
    checks: tuple[guard.Check, ...] = ()

    @property
    def level(self) -> guard.Level:
        return max((c.level for c in self.checks), default=guard.Level.ok)


def an_inductor(built: inductors.Duty, now: inductors.Duty, count: int, role: tuple[str, str]) -> Wound:
    """`count` inductors alike, proposed for the duty they are built for and judged on the duty
    they carry now. `role` is its id and its name in the stage."""
    design = inductors.at(inductors.proposed(built), now)
    figures: dict[str, float | str] = {
        "henry": now.henry, "core": design.core.name, "material": design.material.name, "turns": design.turns,
        "gap": design.gap, "b_peak": design.b_peak, "b_max": design.material.b_max, "p_core": count * design.p_core,
        "p_copper": count * design.p_copper, "rise": design.rise, "way": design.family.name,
    }  # fmt: skip
    return Wound(
        role[0], role[1], count, count * design.loss, count * design.volume, design.said, figures,
        tuple(design.checks),
    )  # fmt: skip


def a_transformer(built: transformers.Feed, now: transformers.Feed) -> Wound:
    """The transformer proposed for the feed it is built for, judged on the feed it carries now."""
    design = transformers.at(transformers.proposed(built), now)
    figures: dict[str, float | str] = {
        "core": design.core.name, "material": design.material.name, "turns_a": design.turns_a,
        "turns_b": design.turns_b, "matrix": design.count, "b_peak": design.b_peak, "b_max": design.material.b_max,
        "p_core": design.p_core, "p_copper": design.p_copper, "rise": design.rise,
        "magnetising": design.magnetising, "way": design.family.name,
    }  # fmt: skip
    return Wound(
        "transformer", "transformer", 1, design.loss, design.volume, design.said, figures, tuple(design.checks)
    )
