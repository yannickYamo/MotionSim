"""The instructions of each exported scheme's step on the emulated Cortex-M4F, as the verdict's
table (control/verdict_chip.py's STEPS) holds them.

    PYTHONPATH=src python tools/chip_steps.py            print the table, measured again
    PYTHONPATH=src python tools/chip_steps.py foc_servo  one scheme's row
    PYTHONPATH=src python tools/chip_steps.py --double   the DOUBLE column: the law built in double,
                                                         buried magnets, where FLOAT has the scheme

Each scheme is run in the loop on the emulated core (POST /api/control/pil) through its hold and its
step test (a speed step, or a torque step where it takes a torque), on the made-up MOSFET's drive
(magnets on the surface) and the made-up SiC module's (buried magnets). Needs arm-none-eabi-gcc and
qemu-system-arm; a salient compressor's speed step runs for some minutes.
"""

from __future__ import annotations

import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

DRIVES = {"surface": "example-mosfet", "salient": "example-sic-module"}


def request(key: str, scheme: str, kind: str = "hold"):
    """A made-up part's starting design asked to run the scheme through a test, and its workspace."""
    from motionsim.design import starting_setup
    from motionsim.service.workspace import Workspace

    ws = Workspace(Path(tempfile.mkdtemp()))
    d = starting_setup(key, ws)
    data = {"motor": d["motor"], "conditions": d["conditions"], "device": key, "load": d.get("load")}
    return data | {"scheme": scheme, "scenario": {"kind": kind}}, ws


def step_time(key: str, scheme: str, kind: str) -> dict:
    """What the law's step took on the emulated core through one test (the PIL route's step_time)."""
    from motionsim.service.routes import dispatch

    data, ws = request(key, scheme, kind)
    status, body = dispatch("/api/control/pil", data | {"core": "cortex-m4"}, ws)
    if status != 200:
        raise RuntimeError(f"{scheme} {kind} on {key}: {body}")
    return body["step_time"]


def step_test(scheme: str) -> str:
    """The step a scheme is given: a speed step where it closes a speed loop, else a torque step."""
    from motionsim.control.blocks import SPEED_REGULATORS

    blocks = blocks_of(scheme)
    return "speed_step" if any(b["kind"] in SPEED_REGULATORS for b in blocks) else "torque_step"


def blocks_of(scheme: str) -> list[dict]:
    """The scheme's blocks as tuned for the surface drive, as the verdict is given them."""
    from motionsim.service.control.judging import _blocks
    from motionsim.service.control.running import prepared

    data, ws = request(DRIVES["surface"], scheme)
    return _blocks(prepared(data, ws).scheme)


def measured(scheme: str, motor: str, tests: tuple[str, ...] = ("hold", "step")) -> tuple[int, int]:
    """(median through the hold, the most through the tests) of the law's own step, in instructions."""
    median, worst = 0, 0
    for test in tests:
        took = step_time(DRIVES[motor], scheme, step_test(scheme) if test == "step" else test)
        if test == "hold":
            median = int(took["instructions_median"])
        worst = max(worst, int(took["instructions_worst"]))
    return median, worst


def in_double() -> None:
    """Build the law in double from here on (MOTIONSIM_CTRL_DOUBLE): the table's DOUBLE column."""
    from motionsim.control.codegen import m4

    built = m4.cross_built

    def doubled(sources, units, root, defines=()):
        return built(sources, units, root, (*defines, "-DMOTIONSIM_CTRL_DOUBLE"))

    m4.cross_built = doubled


def row(scheme: str) -> str:
    from motionsim.control.verdict_chip import fingerprint

    blocks = fingerprint(blocks_of(scheme))
    surface, salient = measured(scheme, "surface"), measured(scheme, "salient")
    return f'    "{scheme}": {{"blocks": "{blocks}", "surface": {surface}, "salient": {salient}}},'


def double_row(scheme: str) -> str:
    in_double()
    return f'    ("{scheme}", "salient"): {measured(scheme, "salient")},'


if __name__ == "__main__":
    from motionsim.control.codegen.support import SCHEMES

    if sys.argv[1:] == ["--double"]:
        from motionsim.control.verdict_chip import FLOAT

        with ProcessPoolExecutor(4) as pool:
            for line in pool.map(double_row, [scheme for scheme, _ in FLOAT]):
                print(line, flush=True)
        sys.exit(0)
    asked = sys.argv[1:] or list(SCHEMES)
    with ProcessPoolExecutor(4) as pool:
        for line in pool.map(row, asked):
            print(line, flush=True)
