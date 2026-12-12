"""How hot a wound core runs: its rise over the air from what it loses and the surface it
sheds it from, and the core's loss settled with the temperature that loss makes."""

from __future__ import annotations

from dataclasses import dataclass

from motionsim import guard
from motionsim.power.magnetics.cores import Core
from motionsim.power.magnetics.materials import Material

RISE_MOST = 60.0  # K over the air a winding is built to rise at most
T_MOST = 130.0  # °C a winding may reach (its insulation's class, with room)
T_AIR = 40.0
MOVING_AIR = 40.0  # W/m²K a surface sheds in a cabinet's air stream


@dataclass(frozen=True)
class Air:
    t: float = T_AIR  # °C
    moving: bool = False


def rise(loss: float, core: Core, air: Air) -> float:
    """K over the air: in still air the usual fit on W/cm², in moving air the surface at MOVING_AIR."""
    if air.moving:
        return loss / (MOVING_AIR * core.surface)
    return 450.0 * (loss / (core.surface * 1e4)) ** 0.826


def rise_check(rise: float, air: Air) -> guard.Check:
    """A wound part's rise judged: within what it is built to, over that but under what its
    insulation stands, or over that."""
    over = air.t + rise > T_MOST
    level = guard.Level.fail if over else guard.Level.ok if rise <= RISE_MOST else guard.Level.caution
    against = f"the {T_MOST:g} °C its winding stands" if over else f"the {RISE_MOST:g} K it is built to"
    return guard.Check(
        level, "rise", f"{rise:.0f} K over the air ({air.t + rise:.0f} °C), against {against}", "magnetics"
    )


def settled(cold: float, p_copper: float, core: Core, material: Material, air: Air) -> tuple[float, float]:
    """The core's loss, W, and the rise, K, from the core's loss at the temperature it loses
    least (`cold`): its loss moves with its temperature, which its loss sets."""
    p_core = cold
    for _ in range(4):
        p_core = cold * material.warmth(air.t + rise(p_core + p_copper, core, air))
    return p_core, rise(p_core + p_copper, core, air)
