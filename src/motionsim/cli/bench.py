"""`motionsim bench`: the bench in the twin, from the terminal. `plan` says the equipment, the
tests in order and what the twin fails on that bench; `script` writes the run over SCPI."""

from __future__ import annotations

import argparse

from motionsim.cli import asking, show
from motionsim.errors import Refusal
from motionsim.files import write_text
from motionsim.service.routes import run as ask
from motionsim.text import written


def _equipment(pairs: list[str] | None) -> dict:
    """--set item.figure=value, in SI, as the route takes it."""
    out: dict = {}
    for pair in pairs or []:
        name, _, value = pair.partition("=")
        if "." not in name or not value:
            raise Refusal(f"{pair} is not item.figure=value", "e.g. --set supply.i_limit=60", "set")
        out[name.strip()] = value.strip()
    return out


def _request(args: argparse.Namespace, ws) -> dict:
    asked: dict = {"equipment": _equipment(args.set)}
    if args.unit:
        from motionsim.cli.unit import _load

        asked["unit"] = _load(args.setup) if args.setup else {}
        return asked
    if not args.setup:
        raise Refusal("a design file is needed", "give the design file, or --unit for a unit", "setup")
    from motionsim import design

    setup = design.normalise_setup(design.load_setup(args.setup, ws))
    device = args.device or setup["devices"][0]
    if device not in setup["devices"]:
        raise Refusal(
            f"{device} is not among the design's devices", f"name one of {', '.join(setup['devices'])}", "device"
        )
    keys = ("motor", "conditions", "supply", "load")
    return asked | {k: setup[k] for k in keys if setup.get(k) is not None} | {"device": device}


def _figures(item: dict) -> str:
    return ", ".join(f"{f['label']} {written(f['value'] / f['factor'], 3)} {f['shown']}" for f in item["figures"])


def _print(found: dict) -> None:
    """The plan on a terminal: its lead, the equipment, each test in order marked ok, FAILS or
    not twinned (with the reason), then each failure with its fix and the --set that clears it."""
    print(found["lead"])
    print("\nEquipment:")
    for item in found["equipment"]:
        print(f"  {item['id']} ({item['name']}): {_figures(item)}")
    print("\nTests, in order:")
    failing = {f["test"] for f in found["fails"]}
    for n, t in enumerate(found["tests"], 1):
        # A test the twin could not simulate is neither: nothing was worked out to pass or fail.
        mark = "not twinned" if t.get("untwinned") else "FAILS" if t["id"] in failing else "ok"
        print(f"  {n}. [{mark}] {t['title']} (firmware: {t['mode']['id'] or 'none'})")
        if t.get("untwinned"):
            print(f"       not twinned: {t['untwinned']}")
        for s in t["stops"]:
            print(f"       stop: {s['said']}")
    for f in found["fails"]:
        lever = "" if not f["set"] else f"  (--set {next(iter(f['set']))}={next(iter(f['set'].values())):g})"
        print(f"\n  {f['test']}: {f['said']}.\n    Fix: {f['fix']}.{lever}")


def bench(args: argparse.Namespace) -> int:
    with asking.workspace() as ws:
        request = _request(args, ws)
        if args.action == "script":
            got = ask("/api/bench/script", request, ws)
            path = args.output or got["name"]
            write_text(path, got["text"], "bench script")
            print(f"Wrote {path}: run it with --dry-run first to see every command.")
            return 0
        found = ask("/api/bench/plan", request, ws)
    if args.json:
        show.as_json(found)
    else:
        _print(found)
    return 3 if found["fails"] else 0
