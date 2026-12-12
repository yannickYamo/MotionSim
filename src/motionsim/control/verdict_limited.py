"""A limit held: a block that sat at its limit through a share of the run, said by what the
test asked (a hold makes its design point or does not, a stall asks for the limit, a step
reaches its target or does not), and a switching frequency held at one end of its range."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from motionsim.control.verdict_finding import GOOD, IMPROVE, Advice, Grade, _finding, _hz, _lever, _num, _pc

# A limit held: over a steady hold any saturation is the design point not being made; more
# than 2% of the stretch is said.
LIMITED_SHARE = 0.02


# The parameter that sets a block's limit, by kind, and what holding it means.
LIMITS = {
    "speed_pi": ("limit", "its torque limit"),
    "speed_adrc": ("limit", "its torque limit"),
    "torque_shaper": ("limit", "its torque limit"),
    "current_reference": ("i_limit", "its current limit"),
    "current_pi_dq": ("voltage_share", "the voltage limit"),
    "current_discrete_dq": ("voltage_share", "the voltage limit"),
    "deadbeat_dq": ("voltage_share", "the voltage limit"),
    "modulator": ("pwm", "the rails"),
}


def _frequency_held(q: dict, item: dict, block: dict | None, said: str, share: float) -> dict:
    """A switching frequency held at one end of its range: at its lowest, the ripple would
    allow a slower one; at its highest, the ripple limit is not held there."""
    ident = f"limited_{item.get('block')}"
    params = (block or {}).get("params") or {}
    if item.get("at") == "f_max":
        f = _num(params.get("f_max"))
        at = "held at its highest, f_max" + (f" = {_hz(f)}" if f else "")
        return _finding(
            ident,
            "limits",
            Grade(IMPROVE, 2),
            f"{said}: {at}",
            Advice(
                _lever(block, "f_max", "raise"),
                "the ripple asks a faster switching than f_max allows, so its limit is not held there; a higher f_max "
                "holds it, at more switching loss",
            ),
            head=f"the switching frequency is held at f_max {_pc(share)} of the time",
        )
    f = _num(params.get("f_min"))
    at = "held at its lowest, f_min" + (f" = {_hz(f)}" if f else "")
    return _finding(
        ident,
        "limits",
        Grade(IMPROVE, 1),
        f"{said}: {at}",
        Advice(
            _lever(block, "f_min", "lower"),
            "the ripple would allow a slower switching there: a lower f_min switches more slowly, for less "
            "switching loss and more ripple",
        ),
        head=f"the switching frequency sits at f_min {_pc(share)} of the time",
    )


def _goal_met(q: dict) -> bool | None:
    """Whether the test did what it asked: a step or a start that reached its target, a load
    taken and recovered from. None where the test has no such goal (a hold, a stall)."""
    step = q.get("step") or {}
    if not step:
        return None
    if step.get("kind") == "disturbance":
        return step.get("recovery_time") is not None
    reached = step.get("reached")
    if isinstance(reached, bool):
        return reached
    return step.get("settling_time") is not None


@dataclass(frozen=True)
class Held:
    """A limit one block held: the run's record of it (block, kind, share, the end it was held
    at), the block as the scheme has it, its name as the page shows it, the parameter that sets
    the limit, what holding it means in words, and the share of the run it was held."""

    item: dict
    block: dict | None
    title: Any
    param: str
    what: str
    share: float

    @property
    def ident(self) -> str:
        return f"limited_{self.item.get('block')}"


def _held(q: dict, item: dict, share: float) -> Held:
    block = next((b for b in q.get("blocks") or [] if b.get("name") == item.get("block")), None)
    param, what = LIMITS.get(str(item.get("kind")), ("", "its limit"))
    return Held(item, block, (block or {}).get("title") or item.get("block"), param, what, share)


def _limit_held(q: dict, held: Held, goal: bool | None) -> dict:
    """One block's limit held, judged by the test: a frequency at an end of its range, a limit
    with anti-windup off, a hold that does not make its design point, or a test that moves the
    drive. `goal` is whether the test did what it asked (_goal_met)."""
    hold = q.get("test") == "hold"
    windup = q.get("anti_windup") or {}
    title, what, share = held.title, held.what, held.share
    stretch = "analysed stretch" if hold else "run"
    if str(held.item.get("kind")) == "variable_frequency":
        return _frequency_held(q, held.item, held.block, f"{title} {_pc(share)} of the {stretch}", share)
    if windup.get(held.item.get("block")) is False:
        return _finding(
            held.ident,
            "limits",
            Grade(IMPROVE, 2),
            f"{title} at {what} {_pc(share)} of the {stretch} with anti-windup off",
            Advice(
                _lever(held.block, "anti_windup", "set", True),
                "anti-windup holds the integral while the limit holds: no overshoot on coming out",
            ),
            head=f"the {title.lower()} sits at its limit with anti-windup off",
        )
    if hold:
        lever = _lever(held.block, held.param, "raise")
        return _finding(
            held.ident,
            "limits",
            Grade(IMPROVE, 2),
            f"{title} at {what} {_pc(share)} of the {stretch}",
            Advice(lever, "a held limit means the design point is not what the drive makes"),
            head=f"the {title.lower()} holds {what} through {_pc(share)} of the hold",
        )
    return _limit_in_run(q, held, goal)


def _limit_in_run(q: dict, held: Held, goal: bool | None) -> dict:
    """A limit held in a test that moves the drive: what a stall asks for, what kept a test
    from its target, or no harm."""
    title, what, share = held.title, held.what, held.share
    if q.get("test") == "stall":
        # The stall asks the torque limit of a shaft held still: the limit held is its ask.
        said = f"{title} at {what} {_pc(share)} of the run: the stall asks for it"
        return _finding(held.ident, "limits", Grade(GOOD, 0), said)
    if goal is False:
        lever = _lever(held.block, held.param, "raise") if held.param != "pwm" else None
        return _finding(
            held.ident,
            "limits",
            Grade(IMPROVE, 2),
            f"{title} at {what} {_pc(share)} of the run, and the test did not reach its target",
            Advice(
                lever or {"kind": "test", "param": "duration"},
                "at its limit the drive goes as fast as it can: a longer test or a smaller step gets it there, "
                "or a higher limit where the motor and the devices allow it",
            ),
            head=f"the {title.lower()} holds {what} {_pc(share)} of the run",
        )
    return _finding(
        held.ident,
        "limits",
        Grade(GOOD, 0),
        f"{title} at {what} {_pc(share)} of the run"
        + (" with anti-windup on" if held.item.get("block") in (q.get("anti_windup") or {}) else "")
        + (", and the test reached its target" if goal else ""),
    )


def _limited(q: dict) -> list[dict]:
    out: list[dict] = []
    goal = _goal_met(q)
    for item in sorted(q.get("limited") or [], key=lambda x: -float(_num(x.get("share")) or 0.0)):
        share = _num(item.get("share")) or 0.0
        if share <= LIMITED_SHARE:
            continue
        out.append(_limit_held(q, _held(q, item, share), goal))
        if len(out) >= 2:
            break
    return out
