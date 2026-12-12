"""Each way a stage's chart offers, judged as the whole unit it makes: the answer the press
that takes it would give, worked out before the point is offered, so that no point reads as
passing and fails once taken. A way that passes its own stage can still fail the unit: power
coming back, a spell, a supply, a start."""

from __future__ import annotations

from collections.abc import Generator

from motionsim import workers
from motionsim.errors import Refusal
from motionsim.service.workspace import Workspace

STAGES = ("boost", "inverter", "charger")


def taken(data: dict, take: dict) -> dict:
    """The unit as the press makes it: each section the point sets merged over the section asked
    (web/src/unit/presses.ts, took)."""
    out = dict(data)
    for name, values in take.items():
        out[name] = {**(data.get(name) or {}), **values}
    return out


def _why(a: dict) -> str:
    """The first thing at the unit's level (what fails it, or what is not judged), said as its
    answer says it."""
    level = a["level"]
    for x in a.get("interactions", []):
        if x.get("level") == level:
            return f"{x['title']}: {x['said']}"
    for s in a.get("stages", []):
        for c in s.get("checks", []):
            if c.get("level") == level:
                return f"the {s['name']}: {c['message']}"
    first = a.get("first")  # the worst case's: nearly empty, cold cells, hot air
    if isinstance(first, dict) and first.get("words"):
        return f"the {first.get('stage', 'unit')}, nearly empty in hot air: {first['words']}"
    return str(a.get("said", ""))


def _answered(data: dict, ws: Workspace) -> dict:
    """The answer, levels only (answer_steps, judging)."""
    from motionsim.service.unit.answer import answer_steps

    steps = answer_steps(data, ws, judging=True)
    while True:
        try:
            next(steps)
        except StopIteration as done:
            return done.value


def _only_the_bus(a: dict) -> bool:
    """Nothing fails the unit but its stages fighting on their one bus."""
    failing = {x["id"] for x in a.get("interactions", []) if x["level"] == "fail"}
    return failing == {"together"} and all(s["level"] != "fail" for s in a.get("stages", []))


def _judge(shared: tuple[dict, Workspace], take: dict) -> dict:
    """The unit with a way taken: its level, and what fails it where it fails. A way failed
    only by its stages fighting on the bus is judged with the bank that holds them, and offered
    with it (D344): the press takes both."""
    from motionsim.service.unit.together import bank

    data, ws = shared
    try:
        a = _answered(taken(data, take), ws)
        if a["level"] == "fail" and _only_the_bus(a):
            fix = bank(taken(data, take), ws)["fix"]
            fixed = _answered(taken(data, _merged(take, fix["take"])), ws) if fix else None
            if fixed is not None and fixed["level"] in ("ok", "caution"):
                return {"level": fixed["level"], "why": "", "fix": fix}
    except Refusal as e:
        return {"level": "fail", "why": str(e)}
    return {"level": a["level"], "why": _why(a) if a["level"] in ("fail", "undecided") else ""}


def _merged(take: dict, more: dict) -> dict:
    """Two takes as one: each section's figures together."""
    return {k: {**(take.get(k) or {}), **(more.get(k) or {})} for k in {*take, *more}}


def judged(data: dict, ws: Workspace) -> dict:
    """For each stage, a verdict per point of its chart, in the chart's order: None where the
    point is the way taken or cannot be taken, else its level and what fails it."""
    steps = judged_steps(data, ws)
    while True:
        try:
            next(steps)
        except StopIteration as done:
            return done.value


def judged_steps(data: dict, ws: Workspace) -> Generator[dict, None, dict]:
    """The same verdicts, given as each batch of ways is judged (a batch is as many as there
    are worker processes): the verdicts so far, with how many are judged of how many."""
    from motionsim.service.unit.beside import beside

    charts = beside(data, ws)
    asks = [
        (stage, i, p["take"])
        for stage in STAGES
        for i, p in enumerate(charts[stage])
        if p.get("take") and not p.get("taken")
    ]
    out: dict[str, list] = {stage: [None] * len(charts[stage]) for stage in STAGES}
    shared = workers.Shared.of((data, ws))
    batch = max(workers.count(), 2 * workers.LEAST_EACH)
    for start in range(0, len(asks), batch):
        part = asks[start : start + batch]
        takes = [t for _, _, t in part]
        found = workers.each(_judge, shared, takes) or [_judge((data, ws), t) for t in takes]
        for (stage, i, _), verdict in zip(part, found, strict=True):
            out[stage][i] = verdict
        if start + batch < len(asks):
            yield {"judged": {k: list(v) for k, v in out.items()}, "done": start + batch, "of": len(asks)}
    return out
