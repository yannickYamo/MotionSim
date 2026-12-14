"""The pack's bench section, from the bench twin (D350): the equipment the design is brought up
on, the procedure in order with each test's stops, band and firmware mode, every test the twin
fails on that bench with its figure and its fix, and the run as a script over SCPI
(`bench_run.py`). The request the plan was made for is kept beside it, so `pack verify` can make
the plan again and hold each test's pass or fail to the pack's."""

from __future__ import annotations

import json

from motionsim.designpack.solve import Solved
from motionsim.designpack.text import as_json, table
from motionsim.service.workspace import Workspace
from motionsim.text import written

ROOT = "bench"
REQUEST = f"{ROOT}/request.json"
PLAN = f"{ROOT}/plan.json"


def request_of(s: Solved) -> dict:
    """The bench plan's request: the unit as it was asked, or the drive at its part and duty."""
    if s.design.of == "unit":
        return {"unit": s.design.inputs}
    from motionsim.designpack.control_part import lab_request

    return lab_request(s)


def planned(request: dict, ws: Workspace) -> dict:
    """The bench twin's plan for the request (POST /api/bench/plan)."""
    from motionsim.service.bench import plan

    return plan(request, ws)


def verdicts(plan: dict) -> dict[str, str]:
    """Each test's word: fails, passes, or not twinned."""
    failing = {f["test"] for f in plan["fails"]}
    return {
        t["id"]: "not twinned" if t.get("untwinned") else "fails" if t["id"] in failing else "passes"
        for t in plan["tests"]
    }


def _figures(item: dict) -> str:
    return ", ".join(f"{f['label']} {written(f['value'] / f['factor'], 3)} {f['shown']}" for f in item["figures"])


def _test(n: int, t: dict, word: str) -> list[str]:
    firmware = t["mode"].get("id") or "none"
    lines = [f"### {n}. {t['title']}: {word}", "", f"Firmware: {firmware} ({t['mode'].get('said', '')}).", ""]
    setup = t.get("setup") or {}
    lines += [f"- {said}" for said in [*setup.get("settings", []), *setup.get("connections", [])]]
    trace = t.get("trace") or {}
    if trace.get("quantity") and trace.get("scope_peak") is not None and trace.get("scope_least") is not None:
        unit = trace.get("unit", "")
        seen = f"between {written(trace['scope_least'], 3)} and {written(trace['scope_peak'], 3)} {unit}"
        band = trace.get("band_from", "the stated tolerances")
        lines.append(f"- Trace: {trace['quantity']}, on the scope {seen}; its band from {band} (plan.json)")
    if t.get("stops"):
        lines.append("- Stops: " + "; ".join(s["said"] for s in t["stops"]))
    if t.get("untwinned"):
        lines.append(f"- Not twinned: {t['untwinned']}")
    for f in t["fails"]:
        lines.append(f"- **Fails on this bench:** {f['said']}. Fix: {f['fix']}.")
    return [*lines, ""]


def nothing_fails(words: dict[str, str]) -> str:
    """The line under "What the twin fails" where no test fails. "Every test passes" is said only
    where every test was twinned: a test not twinned was not simulated, so it is counted apart
    and the reader is sent to its row for the reason."""
    passing = sum(w == "passes" for w in words.values())
    left = sum(w == "not twinned" for w in words.values())
    if not left:
        return "- Nothing: every test passes."
    passed = "1 test passes" if passing == 1 else f"{passing} tests pass"
    rows = "see its row" if left == 1 else "see their rows"
    return f"- Nothing fails: {passed}, {left} could not be twinned ({rows})."


def markdown(plan: dict) -> str:
    """The plan as a reader takes it to the bench: the lead, the equipment, each test in order
    under its word (passes, fails or not twinned), then what fails with its fix."""
    words = verdicts(plan)
    rows = [[it["name"], it["id"], _figures(it)] for it in plan["equipment"]]
    lines = ["# The bench", "", plan["lead"], "", "## Equipment", "", *table(["Item", "Id", "Figures"], rows), "",
             "## The procedure, in order", ""]  # fmt: skip
    for n, t in enumerate(plan["tests"], 1):
        lines += _test(n, t, words[t["id"]])
    lines += ["## What the twin fails, and its fix", ""]
    lines += [f"- {f['test']}: {f['said']}. Fix: {f['fix']}." for f in plan["fails"]] or [nothing_fails(words)]
    lines += [
        "",
        plan["note"],
        "",
        "Run it with `python bench/bench_run.py --dry-run` first: every command, nothing sent.",
    ]
    return "\n".join(lines) + "\n"


def bench_section(s: Solved, ws: Workspace) -> tuple[dict[str, str], dict]:
    """The bench's files, and a summary of them for the manifest. A plan the twin cannot make
    for this design is said in its place; it never stops a pack."""
    from motionsim.bench.scpi import script
    from motionsim.service.answers import refusal_of

    request = request_of(s)
    try:
        plan = planned(request, ws)
    except Exception as exc:
        refused = refusal_of(exc)
        if refused is None:
            raise
        said = f"no bench plan is made for this design: {refused['refused']}"
        return {f"{ROOT}/BENCH.md": f"# The bench\n\n{said[0].upper()}{said[1:]}.\n"}, {"tests": 0, "said": said}
    files = {
        f"{ROOT}/BENCH.md": markdown(plan),
        PLAN: as_json(plan),
        REQUEST: as_json(request),
        f"{ROOT}/bench_run.py": script(plan),
    }
    words = verdicts(plan)
    summary = {
        "tests": len(plan["tests"]),
        "failing": sum(w == "fails" for w in words.values()),  # tests that fail, as the page counts them
        "fails": len(plan["fails"]),  # the failures, a test may have more than one
        "said": plan["lead"],
    }
    return files, summary


def again(files: dict[str, str], ws: Workspace) -> tuple[str, str]:
    """The plan made again from the pack's request, held to the plan the pack stores: the check
    passes where every test comes out with the word it has in the pack (passes, fails or not
    twinned), and fails naming each that differs.

    What it shows is that the rehearsal reproduces, not that the bench day passes: a pack whose
    tests fail the same way again passes this check. So the sentence gives the three counts, and
    says so in words where a test fails or was not twinned."""
    if REQUEST not in files:
        return "not run", "the pack holds no bench plan"
    kept = verdicts(json.loads(files[PLAN]))
    now = verdicts(planned(json.loads(files[REQUEST]), ws))
    apart = [f"{k}: {v} in the pack, {now.get(k, 'gone')} again" for k, v in kept.items() if now.get(k) != v]
    apart += [f"{k}: not in the pack, {v} again" for k, v in now.items() if k not in kept]
    if apart:
        return "fail", "; ".join(apart)
    counts = {w: sum(v == w for v in kept.values()) for w in ("passes", "fails", "not twinned")}
    said = (
        f"the rehearsal reproduces: made again, each of its {len(kept)} tests has the verdict stored in the pack "
        f"({counts['passes']} pass, {counts['fails']} fail, {counts['not twinned']} not twinned)"
    )
    if counts["fails"] or counts["not twinned"]:
        said += "; this holds the pack to itself and does not say the bench day passes: see bench/BENCH.md"
    return "pass", said
