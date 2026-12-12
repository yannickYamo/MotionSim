"""Inductors and transformers, designed and judged: the materials and cores they are proposed
on, what the core loses for the flux it really carries, what the copper loses at each
frequency, and the design itself."""

from motionsim.power.magnetics.cores import C_CORES, E_CORES, FAMILIES, PLANAR_CORES, TOROIDS, Core, Family
from motionsim.power.magnetics.inductors import (
    TURNS_TRIED,
    Design,
    Duty,
    at,
    designs,
    inductor,
    proposed,
    wound,
)
from motionsim.power.magnetics.materials import AMORPHOUS, FERRITE, FERRITE_HF, MATERIALS, POWDER, Material
from motionsim.power.magnetics.thermal import RISE_MOST, T_AIR, Air

CORES = E_CORES
B_MAX = FERRITE.b_max

__all__ = [
    "AMORPHOUS",
    "B_MAX",
    "CORES",
    "C_CORES",
    "E_CORES",
    "FAMILIES",
    "FERRITE",
    "FERRITE_HF",
    "MATERIALS",
    "PLANAR_CORES",
    "POWDER",
    "RISE_MOST",
    "TOROIDS",
    "TURNS_TRIED",
    "T_AIR",
    "Air",
    "Core",
    "Design",
    "Duty",
    "Family",
    "Material",
    "at",
    "designs",
    "inductor",
    "proposed",
    "wound",
]  # fmt: skip
