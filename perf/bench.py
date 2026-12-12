"""The engine's timed actions, each one the page's own request (recorded from the browser in
perf/requests/) asked of a running server, as the budgets are set: its modules
imported and another application answered before, nothing of this one remembered.

Run one in a process of its own: `python perf/bench.py <name>` prints its seconds as JSON.
`python perf/bench.py <name> --cold` asks it of a process that has done nothing yet, imports and
all: said for information, held to no budget.
"""

from __future__ import annotations

import importlib
import json
import os
import pkgutil
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).parent
REQUESTS = HERE / "requests"

# The made-up parts' applications, by the part each opens on.
DRIVES = ("example", "example-mosfet", "example-mosfet-40v", "example-gan", "example-mosfet-80v",
          "example-sic", "example-sic-module")  # fmt: skip
MAINS = ("example", "example-sic")


def body(name: str) -> dict:
    return json.loads((REQUESTS / f"{name}.json").read_text(encoding="utf-8"))


def _ask(route: str, data: dict, ws) -> None:
    from motionsim.service.routes import dispatch

    status, answer = dispatch(route, data, ws)
    if status != 200:
        raise SystemExit(f"{route} answered {status}: {answer}")


def _timed(steps: list[tuple[str, dict]], ws, warm: list[tuple[str, dict]] = ()) -> float:  # type: ignore[assignment]
    for route, data in warm:
        _ask(route, data, ws)
    start = time.perf_counter()
    for route, data in steps:
        _ask(route, data, ws)
    return time.perf_counter() - start


def _answer_of(key: str) -> list[tuple[str, dict]]:
    """What a drive's answer waits on: its cycle and its power path, and the front end on the mains."""
    steps = [("/api/cycle", body(f"{key}--cycle")), ("/api/path", body(f"{key}--path"))]
    if key in MAINS:
        steps.append(("/api/front-end", body(f"{key}--front-end")))
    return steps


def _warmer(data: dict) -> dict:
    """The request with its heatsink 5 K warmer: a change that asks every instant again."""
    out = {**data, "conditions": {**data["conditions"], "t_sink": data["conditions"]["t_sink"] + 5}}
    if isinstance(data.get("heatsink"), dict) and data["heatsink"].get("t_ambient") is not None:
        out["heatsink"] = {**data["heatsink"], "t_ambient": data["heatsink"]["t_ambient"] + 5}
    return out


def first_answer(key: str) -> Callable[[object], float]:
    """An application's first answer on opening it."""
    return lambda ws: _timed(_answer_of(key), ws)


def changed_answer(key: str) -> Callable[[object], float]:
    """A drive's answer after a change to a design already open."""
    steps = _answer_of(key)
    return lambda ws: _timed([(route, _warmer(data)) for route, data in steps], ws, warm=steps)


def _running(name: str, ws) -> None:
    """A server that has been running: every module imported, and another application's answer
    given. Nothing of the application asked next is remembered by it."""
    import motionsim

    for module in pkgutil.walk_packages(motionsim.__path__, "motionsim."):
        if not module.name.endswith("__main__"):
            importlib.import_module(module.name)
    other = "example-mosfet-80v" if "example-mosfet-80v" not in name else "example-gan"
    for route, data in _answer_of(other):
        _ask(route, data, ws)


def _unit(ws) -> float:
    return _timed([("/api/unit", body("unit--unit"))], ws)


def _unit_reopen(ws) -> float:
    unit = body("unit--unit")
    return _timed([("/api/unit", unit)], ws, warm=[("/api/unit", unit)])


def _unit_swap(ws) -> float:
    unit = body("unit--unit")
    swapped = {**unit, "aux": {**unit["aux"], "device_low": "example-mosfet-80v"}}
    return _timed([("/api/unit", swapped)], ws, warm=[("/api/unit", unit)])


def _unit_sun(ws) -> float:
    return _timed([("/api/unit", {"application": "home_battery"})], ws)


def _unit_sun_changed(ws) -> float:
    home = {"application": "home_battery"}
    return _timed([("/api/unit", {**home, "load": {"kw": 1.1}})], ws, warm=[("/api/unit", home)])


def _unit_beside(ws) -> float:
    unit = body("unit--unit")
    return _timed([("/api/unit/beside", unit)], ws, warm=[("/api/unit", unit)])


def _unit_judged(ws) -> float:
    unit = body("unit--unit")
    return _timed([("/api/unit/judged", unit)], ws, warm=[("/api/unit", unit), ("/api/unit/beside", unit)])


def _unit_stage_parts(ws) -> float:
    return _timed([("/api/unit/parts", body("unit--unit_parts"))], ws)


def _load_margin(ws) -> float:
    return _timed([("/api/load-proposal", body("example--load-proposal_stream"))], ws)


def _front_end_parts(ws) -> float:
    return _timed([("/api/front-end/parts", body("example--front-end_parts"))], ws)


ACTIONS: dict[str, Callable[[object], float]] = {
    **{f"first answer, {key}": first_answer(key) for key in DRIVES},
    **{f"drive answer after a change, {key}": changed_answer(key) for key in DRIVES},
    "unit answer, cold": _unit,
    "unit answer, asked again": _unit_reopen,
    "unit, a part swapped": _unit_swap,
    "unit with the sun, cold": _unit_sun,
    "unit with the sun, after a change": _unit_sun_changed,
    "unit, the stages' ways judged": _unit_judged,
    "unit, the stages' other ways": _unit_beside,
    "unit, a stage's parts ranked": _unit_stage_parts,
    "washing machine, load margin": _load_margin,
    "washing machine, front end's parts ranked": _front_end_parts,
}


def main(name: str, cold: bool = False) -> None:
    from machine import hold_to_fast

    from motionsim import workers
    from motionsim.service.workspace import Workspace

    # A running server has its worker processes (MOTIONSIM_WORKERS=0 times it without them);
    # a process that has done nothing yet has none.
    with tempfile.TemporaryDirectory() as folder, workers.running(0 if cold else None):
        ws = Workspace(Path(folder))
        if not cold:
            _running(name, ws)
            workers.ready(60.0)  # a server that has been running has long had them warm
        # After the workers are up, so that they stay off the fast cores this process is held
        # to: all on the two fast cores, the pool is two, and the answer a tenth slower (D319).
        hold_to_fast()
        took = ACTIONS[name](ws)
        print(json.dumps({"seconds": took, "workers": _workers_seconds()}))


def _workers_seconds() -> float:
    """The processor time the worker processes have spent, s (Linux): the action's own work,
    done elsewhere, for whoever judges how busy the machine was with other things."""
    from multiprocessing import forkserver

    from motionsim import workers

    pool = workers._pool
    spent = 0
    # The processes themselves, and the one they are forked from, which imports the engine.
    for pid in (*(getattr(pool, "_processes", None) or ()), getattr(forkserver._forkserver, "_forkserver_pid", None)):
        if pid is None:
            continue
        try:
            fields = Path(f"/proc/{pid}/stat").read_text(encoding="ascii").rsplit(")", 1)[1].split()
        except OSError:
            continue
        spent += int(fields[11]) + int(fields[12])  # utime and stime, in clock ticks
    return spent / os.sysconf("SC_CLK_TCK")


if __name__ == "__main__":
    main(sys.argv[1], cold="--cold" in sys.argv[2:])
