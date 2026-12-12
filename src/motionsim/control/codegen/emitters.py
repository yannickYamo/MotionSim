"""Each kind of block the C export covers, written out as the Python block steps it: the same
operations in the same order, the same limits and the same memory. In the code below an
input port reads as `in_<port>`, an output is assigned to `out_<port>`, the block's state is
`b-><field>` and the design's figures the controller holds are the `CTX_*` constants.

What each mirrors is the `step` (and `reset`, `warm`) of the class in control/ named in its
docstring; a change there is a change here, and the replay test (tests/test_export_c.py)
says so when the two part.

The emitters are kept by what they mirror: emitters_sensing.py (what is read and applied),
emitters_speed.py (the speed loop and the torque it asks), emitters_current.py (the current
loop) and emitters_sensorless.py (the open-loop start and the observer). This module is the
table of them all, by the kind of block, and the place every one of them is imported from."""

from __future__ import annotations

from collections.abc import Callable

from motionsim.control.codegen.emitters_current import (
    current_discrete_dq,
    current_pi_dq,
    current_reference,
    voltage_feedback_fw,
)
from motionsim.control.codegen.emitters_sensing import (
    ZERO_SEQUENCE,
    clarke,
    current_sampling,
    inverse_park,
    modulator,
    park,
    position_sensing,
    shunt_sampling,
)
from motionsim.control.codegen.emitters_sensorless import (
    OBSERVER_STEP,
    OBSERVER_WARM,
    if_current,
    if_startup,
    observer_emf_pll,
)
from motionsim.control.codegen.emitters_speed import (
    SHAPED,
    input_shaper,
    periodic_compensation,
    speed_adrc,
    speed_pi,
    speed_reference,
    torque_notch,
    torque_shaper,
)
from motionsim.control.codegen.unit import Unit

__all__ = [
    "EMITTERS",
    "OBSERVER_STEP",
    "OBSERVER_WARM",
    "SHAPED",
    "ZERO_SEQUENCE",
    "clarke",
    "current_discrete_dq",
    "current_pi_dq",
    "current_reference",
    "current_sampling",
    "if_current",
    "if_startup",
    "input_shaper",
    "inverse_park",
    "modulator",
    "observer_emf_pll",
    "park",
    "periodic_compensation",
    "position_sensing",
    "shunt_sampling",
    "speed_adrc",
    "speed_pi",
    "speed_reference",
    "torque_notch",
    "torque_shaper",
    "voltage_feedback_fw",
]

EMITTERS: dict[str, Callable[[Unit], None]] = {
    "current_sampling": current_sampling,
    "shunt_sampling": shunt_sampling,
    "position_sensing": position_sensing,
    "clarke": clarke,
    "park": park,
    "inverse_park": inverse_park,
    "modulator": modulator,
    "speed_reference": speed_reference,
    "torque_shaper": torque_shaper,
    "speed_pi": speed_pi,
    "speed_adrc": speed_adrc,
    "periodic_compensation": periodic_compensation,
    "torque_notch": torque_notch,
    "input_shaper": input_shaper,
    "voltage_feedback_fw": voltage_feedback_fw,
    "current_reference": current_reference,
    "current_pi_dq": current_pi_dq,
    "current_discrete_dq": current_discrete_dq,
    "if_startup": if_startup,
    "if_current": if_current,
    "observer_emf_pll": observer_emf_pll,
}
