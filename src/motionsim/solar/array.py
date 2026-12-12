"""An array of one kind of module: so many in series in a string, so many strings in parallel.

Every module is taken as alike, equally lit and at one temperature, so a string's voltage is a
module's times the number in series and the array's current a module's times the number of
strings. Partial shading, mismatch between modules, bypass and blocking diodes and the cables'
resistance are out of scope.

Two figures an inverter's input is judged on: the open-circuit voltage with the cells at their
coldest, which its voltage rating must stand, and the short-circuit current with the cells at
their hottest. Both are taken from the fitted model in full light, 1000 W/m², unless another
is given.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike

from motionsim.solar.module import G_STC, T_STC, Floats, Module


@dataclass(frozen=True)
class Array:
    module: Module
    series: int  # modules in a string
    strings: int = 1  # strings in parallel

    def current(self, v: ArrayLike, irradiance: ArrayLike = G_STC, t_cell: ArrayLike = T_STC) -> Floats:
        """A from the array at `v` across it."""
        return self.strings * self.module.current(np.asarray(v, dtype=float) / self.series, irradiance, t_cell)

    def curve(self, irradiance: float = G_STC, t_cell: float = T_STC, points: int = 200) -> tuple[Floats, Floats]:
        """(V, A) from short circuit to open circuit."""
        v, i = self.module.curve(irradiance, t_cell, points)
        return self.series * v, self.strings * i

    def mpp(self, irradiance: float = G_STC, t_cell: float = T_STC) -> tuple[float, float, float]:
        """(V, A, W) at the maximum power point."""
        v, i, p = self.module.mpp(irradiance, t_cell)
        return self.series * v, self.strings * i, self.series * self.strings * p

    def power_available(self, irradiance: ArrayLike, t_cell: ArrayLike) -> Floats:
        """W at the maximum power point, for a series of lights and cell temperatures."""
        return self.series * self.strings * self.module.power_available(irradiance, t_cell)

    def v_oc(self, irradiance: float = G_STC, t_cell: float = T_STC) -> float:
        return self.series * self.module.v_oc(irradiance, t_cell)

    def i_sc(self, irradiance: float = G_STC, t_cell: float = T_STC) -> float:
        return self.strings * self.module.i_sc(irradiance, t_cell)

    def v_oc_coldest(self, t_cell_least: float, irradiance: float = G_STC) -> float:
        """V at open circuit with the cells at their coldest: the most the array ever shows."""
        return self.v_oc(irradiance, t_cell_least)

    def i_sc_hottest(self, t_cell_most: float, irradiance: float = G_STC) -> float:
        """A at short circuit with the cells at their hottest."""
        return self.i_sc(irradiance, t_cell_most)
