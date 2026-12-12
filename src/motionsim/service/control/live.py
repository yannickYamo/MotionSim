"""The live link's routes: tune on a running board and see it against the twin
(control/codegen/live.py).

    POST /api/control/live/start  the lab's request, with `target` ("emulated"), `wires` (the
                                  names to stream, up to 16), `every` (samples between two sent;
                                  default: a thousand a second) and `pace` (1: real time)
    POST /api/control/live/set    {"name": C name} or {"block", "param"}, with "value"
    POST /api/control/live/read   {"since": frame}: what was streamed since; streamed as it
                                  comes at /live/read/stream, for up to `seconds`
    POST /api/control/live/stop   the live trace, the twin's at the same samples, the figures
                                  as set, and those as the lab's design edits

One live link at a time on a server. It is closed when stopped, when nobody has asked of it for
IDLE_SECONDS, when it has been open LIVE_SECONDS, and when a streamed read is let go of.
Answered only where the engine runs on the user's machine.
"""

from __future__ import annotations

import contextlib
import tempfile
import threading
import time
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path

from motionsim.control.codegen import check, generate, live, pil
from motionsim.control.codegen.link import Target, tunable
from motionsim.control.codegen.own_loop import SETTLED
from motionsim.control.codegen.writer import Generated
from motionsim.errors import Refusal
from motionsim.service.control.export_c import _design_lines, _without_handback
from motionsim.service.control.own import _local, _ours
from motionsim.service.control.running import prepared
from motionsim.service.workspace import Workspace

IDLE_SECONDS = 60.0
LIVE_SECONDS = 900.0
MOST_STREAM_SECONDS = 60.0
LOOK = 0.1  # s between two lines of a streamed read


@dataclass
class Session:
    link: live.Live
    twin: dict
    scheme: dict
    test: str
    folder: tempfile.TemporaryDirectory
    core: str = "host"
    watch: threading.Thread | None = None


_lock = threading.Lock()
_open: Session | None = None


def _close(session: Session) -> None:
    global _open
    with _lock:
        if _open is session:
            _open = None
    with contextlib.suppress(Exception):
        session.link.target.close()
    session.folder.cleanup()


def _watched(session: Session) -> None:
    """Closes the session once nobody has asked of it for IDLE_SECONDS, or past LIVE_SECONDS."""
    while _open is session:
        now = time.monotonic()
        if now - session.link.touched > IDLE_SECONDS or now - session.link.begun > LIVE_SECONDS:
            _close(session)
            return
        time.sleep(0.5)


def _session() -> Session:
    if _open is None:
        raise Refusal("no live link is open", "start one: POST /api/control/live/start", "target")
    return _open


def _count(data: dict, name: str, default: float, low: float, high: float) -> float:
    value = data.get(name, default)
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not low <= value <= high:
        raise Refusal(f"{name} is a number from {low:g} to {high:g}", f"give {name} within that", name)
    return float(value)


def _started(data: dict, workspace: Workspace) -> Session:
    """The twin's run, the board built and started, the law warmed where the test starts, and
    the board running free with its wires streaming."""
    request = {k: v for k, v in data.items() if k not in ("target", "core", "wires", "every", "pace")}
    core = pil.core_of(data)
    ready = prepared(request, workspace)
    check(ready.compiled)
    _without_handback(ready.compiled)
    generated = generate(ready.compiled, ready.ctx, _design_lines(ready.design))
    live.runs_free(generated, ready.compiled.scheme.actuation["kind"])
    wires, places = live.chosen(generated, data.get("wires"))
    every = int(_count(data, "every", max(1, round(1e-3 / ready.ctx.ts0)), 1, 65535))
    pace = _count(data, "pace", 1.0, 0.0, 100.0)
    _, kernel = _ours(request, workspace, ready)
    test = ready.planned.test
    args = live.board_args(ready.ctx, test, live.load_fit(kernel), pace)
    folder = tempfile.TemporaryDirectory(prefix="motionsim-live-")
    try:
        given = {"motionsim_ctrl.c": generated.source, "motionsim_ctrl.h": generated.header}
        board = pil.built(core, given, generated, (ready.ctx.ts0, ready.ctx.delay), Path(folder.name), args)
        target = _running(board, args, generated, test.settled, (every, places))
    except BaseException:
        folder.cleanup()
        raise
    settable = {n: b for n, b in tunable(generated).items() if n in board.names}
    link = live.Live(target, wires, every, ready.ctx.ts0, settable)
    twin = live.twin_trace(kernel, wires, every)
    return Session(link, twin, ready.scheme.data(), ready.kind, folder, core)


def _running(board: pil.Board, args: list[str], generated: Generated, settled: dict | None, streamed: tuple) -> Target:
    """The board started, held to the law, warmed where the test starts and running free; stopped
    again where any of that fails."""
    every, places = streamed
    target = board.started(args)
    try:
        target.threaded()
        pil.checked_hello(target, generated, board.names)
        target.warm(None if settled is None else [float(settled.get(k, 0.0)) for k in SETTLED])
        target.run_free(every, 0, places)
    except BaseException:
        target.close()
        raise
    return target


def start(data: dict, workspace: Workspace) -> dict:
    """POST /api/control/live/start: the board running free, its wires streaming."""
    global _open
    _local()
    pil.target_of(data)
    with _lock:
        if _open is not None:
            raise Refusal("a live link is open already", "stop it first: POST /api/control/live/stop", "target")
    session = _started(data, workspace)
    with _lock:
        taken = _open is not None
        if not taken:
            _open = session
    if taken:
        _close(session)
        raise Refusal("a live link is open already", "stop it first: POST /api/control/live/stop", "target")
    session.watch = threading.Thread(target=_watched, args=(session,), daemon=True)
    session.watch.start()
    link = session.link
    return {
        "target": "emulated",
        "core": session.core,
        "scheme": session.scheme["id"],
        "test": session.test,
        "wires": link.wires,
        "every": link.every,
        "ts": link.ts,
        "settable": [{"name": n, "block": b, "param": p} for n, (b, p) in link.names.items()],
        "twin": session.twin,
    }


def set_figure(data: dict, workspace: Workspace) -> dict:
    """POST /api/control/live/set: a figure set on the running board."""
    link = _session().link
    name = link.figure(data.get("name"), data.get("block"), data.get("param"))
    value = data.get("value")
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value != value:
        raise Refusal("the value is a number", "give one", "value")
    return link.set(name, float(value))


def read(data: dict, workspace: Workspace) -> dict:
    """POST /api/control/live/read: what the board streamed since the frame `since`."""
    since = int(_count(data, "since", 0, 0, 1e12))
    return _session().link.read(since)


def read_steps(data: dict, workspace: Workspace) -> Generator[dict, None, dict]:
    """The same as it comes, a line each LOOK, for up to `seconds`; let go of, the link closes."""
    session = _session()
    since = int(_count(data, "since", 0, 0, 1e12))
    until = time.monotonic() + _count(data, "seconds", 10.0, 0.0, MOST_STREAM_SECONDS)
    try:
        while time.monotonic() < until and _open is session:
            got = session.link.read(since)
            since = got["next"]
            yield got
            if not got["running"]:
                break
            time.sleep(LOOK)
    except GeneratorExit:
        _close(session)
        raise
    return session.link.read(since)


def stop(data: dict, workspace: Workspace) -> dict:
    """POST /api/control/live/stop: the live trace beside the twin's, the figures as set, and
    them as the lab's design edits."""
    session = _session()
    link = session.link
    try:
        samples = link.target.stop()
        timing = link.target.timing()
    finally:
        _close(session)
    whole = link.read(0)
    back = live.write_back(session.scheme, link.sets)
    times = pil.step_times([timing["most"]], timing["tick_hz"], link.ts, session.core)
    set_said = "; ".join(f"{s['block']}.{s['param']} {s['was']:.4g} → {s['value']:.4g}" for s in back["edits"])
    kept = ("measured", "worst_us", "share_worst", "instructions_worst", "instructions_within")
    return {
        "samples": samples,
        "live": whole,
        "twin": session.twin,
        "sets": link.sets,
        "write_back": back,
        "step_time": {k: times[k] for k in kept if k in times} | {"steps": timing["steps"]},
        "said": (
            f"The board ran {samples} samples ({samples * link.ts:.3g} s) beside the twin's {session.test} test"
            + (f"; set on it: {set_said}." if set_said else "; nothing was set on it.")
        ),
    }
