"""The control and the firmware, as they already are: a drive's C bundle with its firmware
template (D346) and the chip-step finding (D348), a unit's C for each stage; each with the
replay of its C against the run recorded beside it. `replay` replays a pack's C again, for
`pack verify`."""

from __future__ import annotations

from motionsim.designpack.solve import Solved
from motionsim.designpack.text import as_json
from motionsim.errors import Refusal
from motionsim.service.workspace import Workspace

ROOT = "control"


def lab_request(s: Solved) -> dict:
    """The drive's design as the control lab takes it, its part the one the answer followed."""
    setup, inputs = s.answer["setup"], s.design.inputs
    request = {k: setup[k] for k in ("motor", "conditions", "supply", "mains", "front_end") if setup.get(k) is not None}
    request["device"] = s.answer["followed"]
    if inputs.get("load"):
        request["load"] = inputs["load"]
    if inputs.get("load_kind"):
        request["application"] = inputs["load_kind"]
    if inputs.get("controller") is not None:
        request["controller"] = inputs["controller"]
    return request


def _chip_step(request: dict, ws: Workspace) -> list[dict]:
    """The law's step on the chip against its sampling period, as the lab's verdict judges it."""
    from motionsim.control.mcu import carried
    from motionsim.control.verdict_chip import _chip_step as judged
    from motionsim.service.control.judging import _blocks
    from motionsim.service.control.running import prepared

    ready = prepared(request, ws)
    controller = carried(request.get("controller"))  # the made-up one carries no key: today's finding
    return judged({
        "scheme": {"id": ready.scheme.id}, "f_control": 1.0 / ready.ctx.ts0, "f_sw": ready.design.f_sw,
        "blocks": _blocks(ready.scheme), "salient": ready.ctx.ld != ready.ctx.lq,
    } | ({} if controller is None else {"controller": controller}))  # fmt: skip


def _drive(s: Solved, ws: Workspace) -> tuple[dict[str, str], dict]:
    from motionsim.service.control.export_c import made_for

    request = lab_request(s)
    made = made_for(request, ws)
    a = made.answer
    front = a.get("front_end") or None
    found = _chip_step(request, ws)
    said = {
        "of": "drive", "scheme": a["scheme"], "label": a["label"], "test": a["test"], "replay": a["replay"],
        "front_end": front, "chip_step": found,
    }  # fmt: skip
    files = {f"{ROOT}/{name}": text for name, text in made.files_at.items()}
    return files | {f"{ROOT}/replay.json": as_json(said)}, said


def _unit(s: Solved, ws: Workspace) -> tuple[dict[str, str], dict]:
    from motionsim.service.unit.timeline import export_c, replay

    made = export_c(s.design.inputs, ws)
    said = {"of": "unit", "replay": replay(made), "chip_step": []}
    files = {f"{ROOT}/{name}": text for name, text in made.items()}
    return files | {f"{ROOT}/replay.json": as_json(said)}, said


def control_section(s: Solved, ws: Workspace) -> tuple[dict[str, str], dict]:
    """The control's files and what they say: the C, the firmware, the replay. A design whose
    control the export does not cover has a note of why in their place."""
    try:
        return (_unit if s.design.of == "unit" else _drive)(s, ws)
    except Refusal as exc:
        said = {"of": s.design.of, "not_made": exc.reason, "fix": exc.fix}
        return {f"{ROOT}/NOT_MADE.txt": f"The control's C is not made: {exc.reason}. {exc.fix}\n"}, said


def replay(files: dict[str, str]) -> dict:
    """A pack's C replayed again against the runs recorded beside it, from the pack's files alone."""
    import json

    from motionsim.control.codegen import front_end as front_end_c
    from motionsim.control.codegen import three_level_loops as tl_cg
    from motionsim.control.codegen.replay import replay_in

    said = json.loads(files[f"{ROOT}/replay.json"])
    mine = {k[len(ROOT) + 1 :]: v for k, v in files.items() if k.startswith(f"{ROOT}/") and k != f"{ROOT}/replay.json"}
    if said["of"] == "unit":
        from motionsim.service.unit.timeline import replay as unit_replay

        return unit_replay(mine)
    out = replay_in(mine)
    front = said.get("front_end")
    if front and out.get("ran"):
        made = {name: mine[name] for name in front["files"]}
        again = tl_cg.replay(made) if any(n.startswith("t_type/") for n in made) else front_end_c.replay(made)
        out = out | {"passed": bool(out.get("passed") and again.get("passed")), "front_end": again}
    return out
