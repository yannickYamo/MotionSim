"""Every request the service answers, by its address, and the one way they are all answered.

The page's own copy of the engine, the local server and the command line come through
`dispatch`: the same checks on what a request must hold, the same function for each
address, and the same decision on what is a refusal and what is a fault.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Generator

from motionsim.service import control, turns
from motionsim.service.answers import answer, finite
from motionsim.service.motion import largest
from motionsim.service.motion.heavier import search
from motionsim.service.motion.proposed import load_proposal
from motionsim.service.motion.proposed import search as propose_load
from motionsim.service.presets import loads, setup, suggest
from motionsim.service.remembered import (
    capability,
    cycle,
    motor_fit,
    proposal,
    recommendations,
    remembered,
    remembered_steps,
)
from motionsim.service.requirements import requirements
from motionsim.service.validate import asked
from motionsim.service.verdict import (
    compare,
    lab_plan,
    largest_current,
    motor_point,
    simulate,
    speed_torque,
    stage,
    trajectory,
)
from motionsim.service.verdict.sizing import cooling_offer
from motionsim.service.workspace import Workspace, add_device, add_measurement, add_typed, curves


def _report(data: dict, workspace: Workspace) -> dict:
    """The whole design as a report in Markdown, for saving from the page: the same
    document `motionsim design run` writes."""
    from motionsim import design

    return {"markdown": design.markdown(design.run(data, workspace, strict=False))}


def _event(data: dict, workspace: Workspace) -> dict:
    """The switching event, its code fetched only when one is first asked for."""
    from motionsim.service.verdict.event import event

    return event(data, workspace)


def _bench(name: str, data: dict, workspace: Workspace) -> dict:
    """The bench in the twin, its code fetched only when first asked."""
    from motionsim.service import bench

    return getattr(bench, name)(data, workspace)


def _board(data: dict, workspace: Workspace) -> dict:
    """A board file read for its switching loop, its code fetched only when one is first given."""
    from motionsim.service.board import board

    return board(data, workspace)


def _board_needs(name: str, data: dict, workspace: Workspace) -> dict:
    """What a drive's or a unit's board is asked to hold, and the files for it, loaded when first asked."""
    from motionsim.service import board_needs

    return getattr(board_needs, name)(data, workspace)


def _pack(name: str, data: dict, workspace: Workspace) -> dict:
    """The Design Pack built, or one verified, loaded when first asked."""
    from motionsim import designpack

    return getattr(designpack, name)(data, workspace)


Route = Callable[[dict, Workspace], dict]

# The unit's answer and a stage's parts, asked again with the same figures and devices, are
# given as worked out the first time. A section given as null is a unit without it.
_unit_answer = remembered("/api/unit", lambda data, ws: _unit("answer", data, ws), null_is_a_choice=True)
_unit_steps = remembered_steps(
    "/api/unit", lambda data, ws: _unit_stepped(data, ws), null_is_a_choice=True
)  # the same answer as `_unit_answer`, kept in the same place, given a step at a time
_unit_parts = remembered("/api/unit/parts", lambda data, ws: _unit("parts", data, ws), null_is_a_choice=True)

ROUTES: dict[str, Route] = {
    "/api/stage": lambda data, ws: stage(data),
    "/api/proposal": proposal,
    "/api/capability": capability,
    "/api/largest": largest,
    "/api/load-proposal": load_proposal,
    "/api/suggest": suggest,
    "/api/fit": motor_fit,
    "/api/report": _report,
    "/api/loads": lambda data, ws: loads(data),
    "/api/requirements": requirements,
    "/api/cycle": cycle,
    "/api/map": speed_torque,
    "/api/recommend": recommendations,
    "/api/simulate": simulate,
    "/api/compare": compare,
    "/api/max-current": largest_current,
    "/api/point": motor_point,
    "/api/lab-plan": lab_plan,
    "/api/bench/plan": lambda data, ws: _bench("plan", data, ws),
    "/api/bench/script": lambda data, ws: _bench("script", data, ws),
    "/api/trajectory": trajectory,
    "/api/cooling": cooling_offer,
    "/api/event": lambda data, ws: _event(data, ws),
    "/api/front-end": lambda data, ws: _front_end(data, ws),
    "/api/path": lambda data, ws: _path(data, ws),
    "/api/front-end/parts": lambda data, ws: _front_end_parts(data, ws),
    "/api/control/presets": control.presets,
    "/api/control/loops": control.loops,
    "/api/control/run": control.run,
    "/api/control/explorations": control.explorations,
    "/api/control/sweep": control.sweep,
    "/api/control/verdict": control.verdict,
    "/api/control/export_c": lambda data, ws: _export_c(data, ws),
    "/api/control/own": lambda data, ws: _own_c(data, ws),
    "/api/control/pil": lambda data, ws: _link("pil", "route", data, ws),
    "/api/control/firmware/faults": lambda data, ws: _link("firmware", "route", data, ws),
    "/api/control/live/start": lambda data, ws: _link("live", "start", data, ws),
    "/api/control/live/set": lambda data, ws: _link("live", "set_figure", data, ws),
    "/api/control/live/read": lambda data, ws: _link("live", "read", data, ws),
    "/api/control/live/stop": lambda data, ws: _link("live", "stop", data, ws),
    "/api/unit": _unit_answer,
    "/api/unit/usual": lambda data, ws: _unit("usual", data, ws),
    "/api/unit/parts": _unit_parts,
    "/api/unit/control": lambda data, ws: _unit("control", data, ws),
    "/api/unit/beside": lambda data, ws: _unit("beside", data, ws),
    "/api/unit/judged": lambda data, ws: _unit("judged", data, ws),
    "/api/unit/bank": lambda data, ws: _unit("bank", data, ws),
    "/api/unit/sources": lambda data, ws: _unit("sources", data, ws),
    "/api/unit/export_c": lambda data, ws: _unit("route_export_c", data, ws),
    "/api/unit/own": lambda data, ws: _unit("own_c", data, ws),
    "/api/unit/firmware/faults": lambda data, ws: _unit_firmware(data, ws),
    "/api/board/requirements": lambda data, ws: _board_needs("requirements_of", data, ws),
    "/api/board/deliverables": lambda data, ws: _board_needs("deliverables_of", data, ws),
    "/api/pack": lambda data, ws: _pack("route", data, ws),
    "/api/controller": lambda data, ws: _controller("route", data, ws),
    "/api/controller/read": lambda data, ws: _controller("route_read", data, ws),
    "/api/pack/verify": lambda data, ws: _pack("route_verify", data, ws),
}

# Requests that bring a device in: their figures are text and names, checked by what reads them.
ADDING: dict[str, Route] = {
    "/api/device": lambda data, ws: add_device(data.get("name", ""), data.get("text", ""), ws),
    "/api/typed": lambda data, ws: add_typed(data.get("figures"), ws, data.get("replaces")),
    "/api/measure": lambda data, ws: add_measurement(
        data.get("device", ""), data.get("name", ""), data.get("text", ""), ws
    ),
    "/api/board": lambda data, ws: _board(data, ws),
}


def _controller(name: str, data: dict, ws: Workspace) -> dict:
    """The design's controller: the made-up one proposed, the library, a datasheet read; loaded when first asked."""
    from motionsim.service import controller

    return getattr(controller, name)(data, ws)


def _unit(name: str, data: dict, ws: Workspace) -> dict:
    """A battery power unit's routes, loaded when first asked."""
    from motionsim.service import unit

    return getattr(unit, name)(data, ws)


def _unit_firmware(data: dict, ws: Workspace) -> dict:
    """The unit's supervising firmware against the twin, its faults injected, loaded when first asked."""
    from motionsim.service.unit.firmware import route

    return route(data, ws)


def _judged_steps(data: dict, ws: Workspace) -> Generator[dict, None, dict]:
    """Each charted way judged as the whole unit, a batch at a time, loaded when first asked."""
    from motionsim.service.unit.judged import judged_steps

    return judged_steps(data, ws)


def _unit_stepped(data: dict, ws: Workspace) -> Generator[dict, None, dict]:
    """The unit's answer a step at a time, loaded when first asked."""
    from motionsim.service import unit

    return unit.answer_steps(data, ws)


def _front_end(data: dict, ws: Workspace) -> dict:
    from motionsim.service.front_end import front_end

    return front_end(data, ws)


def _front_end_parts(data: dict, ws: Workspace) -> dict:
    from motionsim.service.front_end import parts

    return parts(data, ws)


def _path(data: dict, ws: Workspace) -> dict:
    from motionsim.service.path import path

    return path(data, ws, builds=True)


def _export_c(data: dict, ws: Workspace) -> dict:
    from motionsim.service.control.export_c import route

    return route(data, ws)


def _own_c(data: dict, ws: Workspace) -> dict:
    from motionsim.service.control.own import route

    return route(data, ws)


def _link(module: str, name: str, data: dict, ws: Workspace) -> dict:
    """The link to a target's routes (processor in the loop, the live link), loaded when first asked."""
    from importlib import import_module

    return getattr(import_module(f"motionsim.service.control.{module}"), name)(data, ws)


def _live_read(data: dict, ws: Workspace) -> Generator[dict, None, dict]:
    from motionsim.service.control.live import read_steps

    return read_steps(data, ws)


def known(route: str) -> bool:
    """Whether a request can be posted to this address."""
    return route in ROUTES or route in ADDING


class NoSuchAddress(LookupError):
    """A request to an address nothing answers at."""


def run(route: str, data: dict, workspace: Workspace) -> dict:
    """The answer to one request, or the exception it ended in: a refusal, or a fault. For
    a caller that reports those its own way, as the command line does."""
    if route == "/api/setup":
        return setup(workspace)
    if route.startswith("/api/device/"):
        return curves(route.rsplit("/", 1)[1], workspace)
    handler = ROUTES.get(route) or ADDING.get(route)
    if handler is None:
        raise NoSuchAddress(route)
    asked(route, data)  # a request that lacks what its address needs is refused in words
    return handler(data, workspace)


# What the page asks beside an answer and shows on another station or further down: begun
# once no answer is being worked out (turns.beside), so the answer has the processor.
# The parts ranked for a stage are not among them: on their station they are what is waited for.
BESIDE = frozenset(
    {
        "/api/control/presets",
        "/api/capability",
        "/api/lab-plan",
        "/api/recommend",
        "/api/map",
        # Each charted way judged as the whole unit: an answer a way, after the answer.
        "/api/unit/judged",
        # The bus capacitors that hold the stages on one bus, where they do not: after the answer.
        "/api/unit/bank",
        # The bench day rehearsed, further down the answer: its simulations go to the worker
        # processes, and the search for the load margin goes on beside it.
        "/api/bench/plan",
    }
)


def dispatch(route: str, data: dict, workspace: Workspace, gone: Callable[[], bool] | None = None) -> tuple[int, dict]:
    """One request answered: a status read as HTTP's is, and the body that goes with it.
    200 with the answer, 422 with a refusal, 404 for no such address, 500 with a fault.
    Where `gone` comes to say nobody waits for it, a motion being followed for it is left
    there, with turns.Stopped."""
    try:
        with (turns.beside if route in BESIDE else turns.answering)(gone):
            return answer(lambda: run(route, data, workspace), route, passing=NoSuchAddress)
    except NoSuchAddress:
        return 404, {"error": "no such address"}


def call(route: str, payload: str, workspace: Workspace) -> str:
    """One request as text in, text out: the form the browser's own copy of the engine uses."""
    try:
        data = json.loads(payload or "{}")
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        return json.dumps({"status": 400, "body": {"error": "the request has to be a JSON object"}})
    status, body = dispatch(route, data, workspace)
    return json.dumps({"status": status, "body": body})


# Requests whose answer is a search that says each step as it finishes: the same answer as
# the address gives, with the steps before it.
Search = Callable[[dict, Workspace], Generator[dict, None, dict]]
STREAMS: dict[str, Search] = {
    "/api/largest": search,
    "/api/load-proposal": propose_load,
    "/api/control/run": control.run_steps,
    "/api/unit": _unit_steps,
    "/api/unit/judged": lambda data, ws: _judged_steps(data, ws),
    "/api/control/sweep": control.sweep_steps,
    "/api/control/live/read": lambda data, ws: _live_read(data, ws),
}


def _raise(exc: BaseException) -> dict:
    raise exc


# The searches asked beside an answer, which give way to one (see turns): the rest of the
# streams are answers themselves, said a step at a time.
WAITS = frozenset({"/api/load-proposal"})


def stream(
    route: str, data: dict, workspace: Workspace, gone: Callable[[], bool] | None = None
) -> Generator[dict, None, None]:
    """One request to a search, answered step by step: a {"probe": ...} for each step as it
    finishes, then {"status": ..., "body": ...} as `dispatch` would have answered the whole.
    Whoever stops reading stops the search: nothing is worked out past the step it is at,
    and where `gone` says so from within a step, the step is left there with nothing more
    said."""
    if route not in STREAMS:
        yield {"status": 404, "body": {"error": "no such address"}}
        return
    # What is asked beside an answer gives way to one between its steps, as it does when asked whole.
    turn = turns.beside if route in BESIDE else turns.waiting if route in WAITS else turns.answering
    steps: Generator[dict, None, dict] | None = None
    try:
        asked(route, data)
        steps = STREAMS[route](data, workspace)
        while True:
            try:
                with turn(gone):
                    probe = next(steps)
            except StopIteration as done:
                final: tuple[int, dict] = (200, finite(done.value))
                break
            yield {"probe": finite(probe)}
    except turns.Stopped:
        return
    except Exception as exc:
        failed = exc
        final = answer(lambda: _raise(failed), route)
    finally:
        if steps is not None:
            steps.close()  # stopped between two steps: the search goes no further
    yield {"status": final[0], "body": final[1]}


def stream_call(route: str, payload: str, workspace: Workspace) -> Generator[str, None, None]:
    """The same, as lines of text: the form the browser's own copy of the engine reads, one
    line at a time, with a pause between two in which it can be told to stop."""
    try:
        data = json.loads(payload or "{}")
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        yield json.dumps({"status": 400, "body": {"error": "the request has to be a JSON object"}})
        return
    for line in stream(route, data, workspace):
        yield json.dumps(line)
