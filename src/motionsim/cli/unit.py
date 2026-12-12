"""`motionsim unit`: a battery power unit from one file, from the terminal."""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from motionsim.cli import asking, show
from motionsim.errors import Refusal

HEAD = """\
# A battery power unit, as `motionsim unit run` takes it. Every figure may be changed or left
# out: what is left out is what such units are usually built with. A section set to null is
# left out of the unit (boost: null runs the inverter straight from the pack).
#
# pack: the cells (chemistry lfp or li-ion, series, capacity in Ah), what the BMS lets the
#   pack give and take (A), and absorber: resistor where a resistor on the bus takes power
#   coming back that the cells cannot.
# output: the AC made (line-to-line V, Hz) and the inverter's rating (kVA).
# load: what is run (kW at a power factor), a motor started across the line (kW), power
#   coming back from the loads (kW).
# air: the air the unit is rated in and the hottest it is judged in, °C; cells_cold: °C.
# inverter, boost, aux (the 12 V supply), chargers: each stage's part and how it is cooled.
"""


def _load(path: str) -> dict:
    text = Path(path).read_text(encoding="utf-8")
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        raise Refusal("a unit file is a mapping of sections: pack, output, load, ...", field="unit")
    return data


def _printed(a: dict) -> None:
    print(f"{a['outcome'].capitalize()}: {a['said']}")
    first = a.get("first")
    if first:
        if "past" in first:
            # Found where the limit is just met: the stage and the kind of limit say it.
            print(f"First limit past {first['past'] / 1e3:.3g} kW: the {first['stage']}'s {first['topic']}")
        else:
            print(f"First limit: the {first['stage']}, {first['words']}")
    if a.get("assumed"):
        print("Assumed: " + "; ".join(a["assumed"]) + ".")
    print()
    for x in a["interactions"]:
        print(f"  [{x['level']}] {x['title']}: {x['said']}")
    print()
    for s in a["stages"]:
        eff = f", {s['efficiency']:.2%}" if s.get("efficiency") else ""
        hot = f", junction {s['tj_peak']:.0f} °C" if s.get("tj_peak") else ""
        print(f"  {s['name']}: {s['part']}; {s['loss']:.0f} W lost{eff}{hot}. {s['said']}")
        for c in s["checks"]:
            if c["level"] != "ok":
                print(f"      [{c['level']}] {c['message']}")


def _own_c(args: argparse.Namespace, data: dict, ws) -> int:
    """`motionsim unit own-c`: the user's C for one stage run closed loop beside ours; 1 where
    the two part or the C's run was refused."""
    from motionsim.cli.control import _c_files
    from motionsim.service.routes import run as ask

    request = data | {"stage": args.stage, "run": args.run, "files": _c_files(args)}
    answer = ask("/api/unit/own", request, ws)
    if args.json:
        show.as_json(answer)
    else:
        print(f"{answer['stage']} ({answer['c']}), its {answer['run']} run")
        for side in ("ours", "theirs"):
            part = answer[side]
            said = (
                part["refused"]["refused"]
                if "refused" in part
                else ", ".join(
                    f"{k} {v:.4g}" if isinstance(v, float) else f"{k} {v}" for k, v in part["figures"].items()
                )
            )
            print(f"  {'ours' if side == 'ours' else 'your C'}: {said}")
        print(f"  {answer['said']}")
    return 0 if answer["first_difference"] is None and "refused" not in answer["theirs"] else 1


def unit(args: argparse.Namespace) -> int:
    """The exit status: 0 passes, 3 does not pass, 2 refused."""
    from motionsim.service import unit as units

    if args.action == "init":
        text = HEAD + yaml.safe_dump(units.starting_unit(), sort_keys=False, allow_unicode=True)
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
            print(f"written to {args.output}: edit it, then `motionsim unit run {args.output}`")
        else:
            print(text, end="")
        return 0
    data = _load(args.setup) if args.setup else {}
    with asking.workspace(None) as ws:
        if args.action == "own-c":
            return _own_c(args, data, ws)
        if args.action == "export-c":
            made = units.bundle(data, ws)
            out = args.output or made["name"]
            Path(out).write_bytes(made["zip"])
            replay = made["replay"]
            print(f"written to {out}: {len(made['files'])} files; {replay.get('said', '')}")
            return 0 if replay.get("passed", True) else 3
        if args.action == "control":
            ran = units.control(data, ws)
            if args.json:
                show.as_json(ran)
            else:
                for name, part in ran.items():
                    said = ", ".join(
                        f"{k} {v:.4g}" if isinstance(v, float) else f"{k} {v}" for k, v in part["figures"].items()
                    )
                    print(f"{name}: {said}")
            return 0
        a = units.answer(data, ws)
    if args.json:
        show.as_json(a)
    else:
        _printed(a)
    return {"does not pass": 3, "undecided": 4}.get(a["outcome"], 0)
