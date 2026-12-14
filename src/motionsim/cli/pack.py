"""`motionsim pack`: the Design Pack of an application, a design file or a unit file, and a pack
verified, from the terminal."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from motionsim.cli import asking, show
from motionsim.errors import Refusal

# The exit status a pack is built with: the design's own outcome, as `design run` says it.
BUILT = {"passes": 0, "passes with cautions": 0, "passes with a caution": 0, "does not pass": 3, "undecided": 4}


def _build(args: argparse.Namespace) -> int:
    from motionsim import designpack

    with asking.workspace(None) as ws:
        given = args.target
        if Path(given).is_file():
            design = designpack.from_path(given, ws)
        elif any(a["id"] == given for a in designpack.catalogue()):
            design = designpack.design_of({"application": given}, ws)
        else:
            ids = ", ".join(a["id"] for a in designpack.catalogue())
            raise Refusal(f"{given} is neither an application nor a file", f"give one of {ids}, or a design file",
                          "target")  # fmt: skip
        pack = designpack.build(design, ws)
    out = Path(args.output or pack.name)
    out.write_bytes(pack.raw)
    if args.json:
        show.as_json({"path": str(out), "bytes": len(pack.raw), "outcome": pack.solved.outcome,
                      "manifest": pack.manifest})  # fmt: skip
    else:
        print(f"written to {out}: {len(pack.manifest['files']) + 1} files, {len(pack.raw)} bytes")
        print(f"the design {pack.solved.outcome}")
    return BUILT.get(pack.solved.outcome, 0)


def _verify(args: argparse.Namespace) -> int:
    from motionsim.designpack import verify

    try:
        raw = Path(args.pack).read_bytes()
    except OSError as exc:
        raise Refusal(f"cannot read {Path(args.pack).name}: {exc.strerror}", "give the zip `pack build` wrote",
                      "pack") from None  # fmt: skip

    def told(name: str) -> None:
        if not args.json:
            print(f"  {name} ...", file=sys.stderr, flush=True)

    found = verify(raw, told)
    if args.json:
        print(json.dumps(found, indent=1, ensure_ascii=False))
    else:
        for c in found["checks"]:
            print(f"{c['level']:<8} {c['check']} ({c['seconds']:g} s): {c['said']}")
        print(found["said"])
    return 3 if found["level"] == "fail" else 0


def pack(args: argparse.Namespace) -> int:
    """The exit status: build, the design's outcome (0 passes, 3 fails, 4 undecided); verify, 0
    where every check passes or is not run (a check not run makes the pack incomplete, and the
    answer says which and why), 3 where one fails."""
    if args.action == "verify":
        return _verify(args)
    return _build(args)
