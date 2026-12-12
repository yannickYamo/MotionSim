"""The core materials an inductor or a transformer is proposed on, each by the figures of its
usual class, said as assumed: what it loses for a flux swing at a frequency (Steinmetz's law,
watts a cubic metre for hertz and the peak in tesla), how that moves with its temperature and
with the steady flux under the swing, where it saturates, and how its permeability gives way
under a steady field (a powder, whose gap is spread through it).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

MU0 = 4e-7 * math.pi


@dataclass(frozen=True)
class Material:
    id: str
    name: str
    k: float  # W/m³ = k f^alpha B^beta at t_least
    alpha: float
    beta: float
    b_max: float  # T, the working peak it is kept under when hot
    b_sat: float  # T, where it saturates when hot
    mu_r: float  # its own permeability with no field on it
    t_least: float = 100.0  # °C where it loses least
    warms: float = 0.0  # per K², what its loss gains each side of t_least: 1 + warms (T − t_least)²
    bias: float = 0.0  # what a steady flux adds to its loss: 1 + bias (B steady / b_sat)²
    h_half: float | None = None  # A/m, the steady field that halves a powder's permeability
    soft: float = 1.5  # how sharply it gives way: µ = µ_r / (1 + (H / h_half)^soft)

    def warmth(self, t_core: float) -> float:
        """What its loss is multiplied by at a core temperature, °C."""
        return 1.0 + self.warms * (t_core - self.t_least) ** 2

    def biased(self, b_steady: float) -> float:
        """What its loss is multiplied by with a steady flux under the swing, T."""
        return 1.0 + self.bias * (min(abs(b_steady), self.b_sat) / self.b_sat) ** 2

    def mu(self, h: float) -> float:
        """Its permeability under a steady field, A/m."""
        if self.h_half is None:
            return self.mu_r
        return self.mu_r / (1.0 + (abs(h) / self.h_half) ** self.soft)

    def flux(self, h: float) -> float:
        """The flux density a field makes in it, T: its permeability under each field up to h,
        added up. (That permeability is the slope of B over H, not their ratio.)"""
        if self.h_half is None:
            return MU0 * self.mu_r * abs(h)
        steps = (np.arange(256) + 0.5) / 256 * abs(h)
        return float(MU0 * self.mu_r * abs(h) * np.mean(1.0 / (1.0 + (steps / self.h_half) ** self.soft)))


# A manganese-zinc power ferrite for 25 to 200 kHz: about 360 kW/m³ at 100 kHz and 200 mT, hot.
FERRITE = Material(
    "ferrite", "power ferrite, 100 kHz grade", 2.0, 1.4, 2.5, 0.30, 0.39, 2000.0, warms=1e-4, bias=4.0
)  # fmt: skip
# One for 300 kHz to 1 MHz: about 90 kW/m³ at 500 kHz and 50 mT, hot.
FERRITE_HF = Material(
    "ferrite_hf", "power ferrite, 500 kHz grade", 0.09, 1.6, 2.4, 0.30, 0.40, 1500.0, warms=1e-4, bias=4.0
)  # fmt: skip
# An iron-silicon-aluminium powder of permeability 60: about 540 kW/m³ at 100 kHz and 100 mT,
# half its permeability at 7.6 kA/m. Its gap is spread through it, so it gives way softly.
POWDER = Material(
    "powder", "alloy powder, permeability 60", 5.21, 1.36, 1.781, 0.80, 1.0, 60.0, h_half=7560.0
)  # fmt: skip
# An iron-based amorphous strip wound and cut: about 11 W/kg at 20 kHz and 100 mT.
AMORPHOUS = Material("amorphous", "iron-based amorphous, cut core", 1.377, 1.51, 1.74, 1.2, 1.56, 2000.0)

MATERIALS = {m.id: m for m in (FERRITE, FERRITE_HF, POWDER, AMORPHOUS)}
