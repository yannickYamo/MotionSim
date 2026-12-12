"""The class of part a power stage is built with: the voltage rating such a stage uses on its bus,
and whether its switches come as a module or as discrete parts. A part outside its stage's class
may still pass; it is said beside it, never failed for it."""

from __future__ import annotations

from dataclasses import dataclass

from motionsim.device.schema import Device

# The ratings switches are sold in, each band the ratings one class covers (an IGBT of 600 V
# and a MOSFET of 650 V serve the same buses).
BANDS: tuple[tuple[float, ...], ...] = ((40,), (60,), (80,), (100,), (150,), (200,), (600, 650), (1200,), (1700,))
# A bus a rating holds, as the voltage check takes it.
DERATE = 0.8
# A position carrying more than this, at 600 V and over, is built with a module; under it, and
# at low voltage whatever the current, with discrete parts (in parallel where they must be).
MODULE_AMPS = 100.0
MODULE_VOLTS = 600.0


@dataclass(frozen=True)
class StageClass:
    band: tuple[float, ...]
    module: bool
    v_bus: float = 0.0  # V, the bus the stage switches

    @property
    def volts(self) -> float:
        return self.band[-1]

    def said(self) -> str:
        return f"{self.volts:g} V {'modules' if self.module else 'discrete parts'}"

    def holds(self, device: Device) -> bool:
        return float(device.ratings.v_max) in self.band and is_module(device) == self.module

    def note(self, device: Device) -> str | None:
        """Where a part sits outside the class, in a few words; None where it is of it."""
        v = float(device.ratings.v_max)
        said = []
        if v > self.volts:
            said.append(f"a {v:g} V part, above the {self.volts:g} V such a stage is built with")
        elif v not in self.band:
            said.append(f"a {v:g} V part, under the {self.volts:g} V such a stage is built with")
        if is_module(device) and not self.module:
            said.append("a module, where such a stage uses discrete parts")
        elif self.module and not is_module(device):
            said.append("a discrete part, where such a stage uses a module")
        return "; ".join(said) or None


def is_module(device: Device) -> bool:
    return device.package.topology != "discrete"


def of(v_bus: float, i_peak: float) -> StageClass:
    """The class of a stage on a bus of v_bus (V) whose position carries i_peak (A) at its most."""
    band = next((b for b in BANDS if b[-1] * DERATE >= v_bus), BANDS[-1])
    return StageClass(band, band[-1] >= MODULE_VOLTS and i_peak > MODULE_AMPS, float(v_bus))


__all__ = ["BANDS", "DERATE", "MODULE_AMPS", "StageClass", "is_module", "of"]
