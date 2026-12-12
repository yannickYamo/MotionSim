"""`motionsim board`: what each stage asks of its board, the files to hand a board designer, and
a layout checked against them."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from motionsim.cli import asking, show
from motionsim.errors import Refusal
from motionsim.files import read_text
from motionsim.service.routes import run as ask


def _request(args: argparse.Namespace, ws) -> dict:
    """The design file as /api/board/requirements takes it: a drive's, or a unit's under "unit"."""
    if args.unit:
        from motionsim.cli.unit import _load

        return {"unit": _load(args.setup) if args.setup else {}}
    if not args.setup:
        raise Refusal("a drive's design file is needed", "give the design file, or --unit for a unit", "setup")
    from motionsim import design

    setup = design.normalise_setup(design.load_setup(args.setup, ws))
    return design._base(setup) | {"device": setup["devices"][0]}


def _figure(fig: dict | None) -> str:
    if not fig or fig.get("value") is None:
        return "not worked out"
    bound = "" if fig["bound"] == "is" else f"{fig['bound']} "
    return f"{bound}{fig['value']:g} {fig['unit']}".rstrip()


def _printed(needs: dict) -> None:
    for s in needs["stages"]:
        at = s["at"]
        print(f"{s['name']} ({s['part']}): {at['v_bus']:g} V, {at['v_top']:g} V at the most, {at['i_off']:g} A off")
        for group in ("power_loop", "gate_loop", "decoupling"):
            for key, fig in s[group].items():
                if isinstance(fig, dict) and "bound" in fig:
                    print(f"  {key}: {_figure(fig)}")
        for c in s["copper"]:
            print(
                f"  {c['net']}: {_figure(c['width_mm'])} on {c['copper_oz']} oz" + (" (busbar)" if c["busbar"] else "")
            )
        for i in s["insulation"]:
            print(f"  {i['between']}: {i['kind']}, clearance {_figure(i['clearance_mm'])}, "
                  f"creepage {_figure(i['creepage_mm'])}")  # fmt: skip


def _stage(args: argparse.Namespace) -> dict:
    """The stage's requirements from a requirements file, by its id (or the first with a leg)."""
    try:
        needs = json.loads(read_text(args.requirements, "requirements file", "requirements"))
    except json.JSONDecodeError:
        raise Refusal("the requirements file is not JSON", "give the file `board requirements --json` writes",
                      "requirements") from None  # fmt: skip
    stages = needs.get("stages") if isinstance(needs, dict) else None
    if not isinstance(stages, list) or not stages:
        raise Refusal("the requirements file holds no stage", "give the file `board requirements --json` writes",
                      "requirements")  # fmt: skip
    if args.stage:
        found = [s for s in stages if isinstance(s, dict) and s.get("id") == args.stage]
        if not found:
            ids = ", ".join(str(s.get("id")) for s in stages if isinstance(s, dict))
            raise Refusal(f"there is no stage {args.stage} in the file", f"name one of {ids}", "stage")
        return found[0]
    return next((s for s in stages if s.get("kind") != "front_end"), stages[0])


def _check(args: argparse.Namespace, ws) -> int:
    path = Path(args.board)
    request = {"name": path.name, "data_base64": _packed(path), "requirements": _stage(args)}
    answer = ask("/api/board", request, ws)
    if args.json:
        show.as_json(answer)
    else:
        j = answer["judged"]
        print(f"{path.name} against {j['stage']}: {j['level']}")
        for r in j["rows"]:
            print(f"  {r['level']:<9} {r['requirement']}: {r['measured']} against {r['limit']} {r['unit']}")
            if r["fix"]:
                print(f"            {r['fix']}")
    return 3 if answer["judged"]["level"] == "fail" else 0


def _packed(path: Path) -> str:
    import base64

    try:
        return base64.b64encode(path.read_bytes()).decode()
    except OSError as exc:
        raise Refusal(f"cannot read the board file {path.name}: {exc.strerror}", "", "board") from None


def board(args: argparse.Namespace) -> int:
    """The exit status: 0, or 3 where a layout checked fails a requirement."""
    with asking.workspace(None) as ws:
        if args.action == "check":
            return _check(args, ws)
        request = _request(args, ws)
        if args.action == "deliverables":
            import base64

            made = ask("/api/board/deliverables", request, ws)
            out = args.output or made["bundle"]["name"]
            Path(out).write_bytes(base64.b64decode(made["bundle"]["base64"]))
            print(f"written to {out}: {len(made['files'])} files")
            return 0
        needs = ask("/api/board/requirements", request, ws)
    if args.json:
        show.as_json(needs)
    else:
        _printed(needs)
    return 0
