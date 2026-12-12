"""Every application of the catalogue packed and verified, each in a process of its own as a
reviewer would run it (`motionsim pack build`, then `motionsim pack verify`), with the figures
and the time each took.

    PYTHONPATH=src python tools/pack_catalogue.py              every application
    PYTHONPATH=src python tools/pack_catalogue.py joint unit   these only

The suite builds and verifies a representative set (tests/test_designpack.py); this runs the rest.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def _run(*argv: str) -> tuple[int, dict, float]:
    began = time.perf_counter()
    done = subprocess.run([sys.executable, "-m", "motionsim", *argv, "--json"], capture_output=True, text=True)
    return done.returncode, json.loads(done.stdout or "{}"), time.perf_counter() - began


def main(names: list[str]) -> int:
    from motionsim.designpack import catalogue

    apps = [a for a in catalogue() if not names or a["id"] in names]
    failed = 0
    with tempfile.TemporaryDirectory() as where:
        for app in apps:
            out = str(Path(where) / f"{app['id']}.zip")
            status, built, t_build = _run("pack", "build", app["id"], "-o", out)
            if "path" not in built:
                print(f"{app['id']:<16} not built ({status}): {built.get('refused') or built.get('error')}")
                failed += 1
                continue
            status, found, t_verify = _run("pack", "verify", out)
            checks = " ".join(f"{c['check']}={c['level']}({c['seconds']:g}s)" for c in found.get("checks", []))
            failed += status != 0
            print(f"{app['id']:<16} {app['of']:<5} {built['outcome']:<22} {built['bytes'] / 1e3:7.0f} kB "
                  f"{len(built['manifest']['files']) + 1:3d} files  build {t_build:5.1f}s  verify {t_verify:5.1f}s  "
                  f"{found.get('level')}: {checks}")  # fmt: skip
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
