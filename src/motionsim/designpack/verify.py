"""`pack verify`: a pack read again and held to itself, as a reviewer would.

Five checks, each said as pass, fail or not run with the reason and the seconds it took:
- the manifest: every file's SHA-256 as listed, none missing, none added;
- solved again: the design solved from the pack's own inputs, in a workspace of its own (the
  made-up parts and the parts the pack carries), gives the same levels and the key figures
  within the stated tolerances;
- the C replayed: the pack's C compiled on this machine and run on the samples recorded beside
  it, within the replay's own tolerances (not run where there is no C compiler);
- the bench plan made again by the bench twin from the pack's own request gives each test the
  same verdict (passes, fails or not twinned): the rehearsal reproduces, whatever it came to;
- KiCad's electrical rules check on every sheet (not run where kicad-cli is not here).
The pack itself is then pass, fail, or incomplete: nothing failed, and a check did not run.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import shutil
import subprocess
import tempfile
import time
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from motionsim.designpack.build import DEVICES, INPUTS, MANIFEST
from motionsim.designpack.catalogue import Design
from motionsim.errors import Refusal
from motionsim.service.workspace import Workspace

MOST_DIFFERENCES = 8  # said in a check's line; the rest counted


def read(raw: bytes) -> dict[str, str]:
    """A pack's files by their paths, refused in words where it is not a pack."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            files = {info.filename: z.read(info).decode("utf-8") for info in z.infolist() if not info.is_dir()}
    except (zipfile.BadZipFile, UnicodeDecodeError, OSError):
        raise Refusal("this is not a Design Pack: it cannot be read as a zip", "give the zip `pack build` wrote",
                      "pack") from None  # fmt: skip
    if MANIFEST not in files:
        raise Refusal(
            "this zip has no manifest.json: it is not a Design Pack", "give the zip `pack build` wrote", "pack"
        )
    return files


def _manifest(files: dict[str, str]) -> tuple[str, str]:
    listed = json.loads(files[MANIFEST]).get("files", [])
    wrong = [f["path"] for f in listed
             if hashlib.sha256(files.get(f["path"], "").encode("utf-8")).hexdigest() != f["sha256"]]  # fmt: skip
    missing = [f["path"] for f in listed if f["path"] not in files]
    added = sorted(set(files) - {f["path"] for f in listed} - {MANIFEST})
    if wrong or added:
        said = [*(f"{p} is missing" for p in missing), *(f"{p} differs" for p in wrong if p not in missing),
                *(f"{p} is not listed" for p in added)]  # fmt: skip
        return "fail", "; ".join(said[:MOST_DIFFERENCES]) + _more(len(said))
    return "pass", f"all {len(listed)} files as listed"


def _more(count: int) -> str:
    return f"; and {count - MOST_DIFFERENCES} more" if count > MOST_DIFFERENCES else ""


def _apart(ours, theirs, tolerance: dict) -> bool:
    if ours is None or theirs is None:
        return ours is not theirs
    return not math.isclose(ours, theirs, rel_tol=tolerance["relative"], abs_tol=tolerance["absolute"])


def compared(kept: dict, again: dict) -> list[str]:
    """What the figures solved again part from the pack's on: each level, each figure."""
    out = [f"{k}: {v} in the pack, {again['levels'].get(k)} again"
           for k, v in kept["levels"].items() if again["levels"].get(k) != v]  # fmt: skip
    tolerance = kept["tolerance"]
    for key, value in kept["figures"].items():
        now = again["figures"].get(key)
        if _apart(value, now, tolerance):
            out.append(f"{key}: {value!r} in the pack, {now!r} again")
    return out


@contextmanager
def _workspace(files: dict[str, str]) -> Iterator[Workspace]:
    """A workspace of the check's own, with the parts the pack carries (the made-up ones are there)."""
    with tempfile.TemporaryDirectory(prefix="motionsim-verify-") as where:
        for path, text in files.items():
            if path.startswith(f"{DEVICES}/"):
                (Path(where) / Path(path).name).write_text(text, encoding="utf-8")
        yield Workspace(Path(where))


def _solved_again(files: dict[str, str]) -> tuple[str, str]:
    from motionsim.designpack.solve import key_figures, solve

    manifest = json.loads(files[MANIFEST])
    of = manifest["of"]
    inputs = json.loads(files[INPUTS[of]])
    kept = json.loads(files["figures.json"])
    with _workspace(files) as ws:
        again = key_figures(solve(Design(of, manifest.get("application"), inputs), ws))
    apart = compared(kept, again)
    if apart:
        return "fail", "; ".join(apart[:MOST_DIFFERENCES]) + _more(len(apart))
    t = kept["tolerance"]
    return "pass", (f"{len(kept['levels'])} levels the same, {len(kept['figures'])} figures within "
                    f"{t['relative']:g} of each or {t['absolute']:g}")  # fmt: skip


def _replayed(files: dict[str, str]) -> tuple[str, str]:
    from motionsim.designpack.control_part import ROOT, replay

    if f"{ROOT}/replay.json" not in files:
        note = files.get(f"{ROOT}/NOT_MADE.txt", "the pack holds no C").strip()
        return "not run", note
    found = replay(files)
    if not found.get("ran"):
        return "not run", str(found.get("said") or "the replay was not run")
    return ("pass" if found.get("passed") else "fail"), str(found.get("said") or "")


def _bench_again(files: dict[str, str]) -> tuple[str, str]:
    from motionsim.designpack.bench_part import again

    with _workspace(files) as ws:
        return again(files, ws)


def kicad() -> str | None:
    """kicad-cli, where it is here and has the electrical rules check."""
    found = shutil.which("kicad-cli")
    if not found:
        return None
    try:
        helped = subprocess.run([found, "sch", "--help"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return found if " erc" in helped.stdout + helped.stderr else None


def _erc(files: dict[str, str]) -> tuple[str, str]:
    sheets = sorted(p for p in files if p.endswith(".kicad_sch"))
    if not sheets:
        return "not run", "the pack holds no KiCad sheet"
    cli = kicad()
    if cli is None:
        return "not run", "kicad-cli (KiCad 8 or later) is not on this machine"
    found = []
    with tempfile.TemporaryDirectory(prefix="motionsim-erc-") as where:
        root = Path(where)
        for path, text in files.items():
            if path.startswith("board/"):
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_text(text, encoding="utf-8")
        for sheet in sheets:
            report = root / f"{Path(sheet).stem}-erc.json"
            ran = subprocess.run([cli, "sch", "erc", "--exit-code-violations", "--severity-all", "--format", "json",
                                  "-o", str(report), str(root / sheet)], capture_output=True, timeout=120)  # fmt: skip
            said = json.loads(report.read_text()) if report.is_file() else {"sheets": []}
            violations = [v["description"] for s in said.get("sheets", []) for v in s.get("violations", [])]
            if ran.returncode != 0 or violations:
                found.append(f"{sheet}: {'; '.join(violations) or f'exit {ran.returncode}'}")
    if found:
        return "fail", "; ".join(found[:MOST_DIFFERENCES]) + _more(len(found))
    return "pass", f"{len(sheets)} sheets, no violation at any severity"


CHECKS: tuple[tuple[str, Callable[[dict[str, str]], tuple[str, str]]], ...] = (
    ("manifest", _manifest),
    ("solved again", _solved_again),
    ("C replayed", _replayed),
    ("bench plan again", _bench_again),
    ("KiCad ERC", _erc),
)


def verify(raw: bytes, progress: Callable[[str], None] | None = None) -> dict:
    """Every check of a pack, each pass, fail or not run with its reason and its seconds, and the
    pack's own level: pass, fail, or incomplete where nothing failed and a check did not run."""
    files = read(raw)
    checks = []
    for name, check in CHECKS:
        if progress is not None:
            progress(name)
        began = time.perf_counter()
        try:
            level, said = check(files)
        except Refusal as exc:  # the design, solved again here, is refused
            level, said = "fail", f"refused: {exc.reason}"
        except (KeyError, ValueError, TypeError) as exc:  # a file it needs is gone or is not what it was
            level, said = "fail", f"the pack's files cannot be read for it: {type(exc).__name__} {exc}"
        checks.append({"check": name, "level": level, "said": said, "seconds": round(time.perf_counter() - began, 2)})
    level, said = overall(checks)
    return {"level": level, "said": said, "checks": checks}


def overall(checks: list[dict]) -> tuple[str, str]:
    """The pack's level and one sentence for it: fail where a check failed, incomplete where none
    failed and one or more did not run (each named with its reason), pass where every check passed."""
    failed = [c["check"] for c in checks if c["level"] == "fail"]
    if failed:
        return "fail", f"the pack does not hold: {', '.join(failed)} failed"
    missed = [f"{c['check']} ({c['said']})" for c in checks if c["level"] == "not run"]
    if missed:
        return "incomplete", (
            f"nothing failed, but the pack is not fully checked: {len(missed)} of {len(checks)} checks did not run: "
            + "; ".join(missed)
        )
    return "pass", "the pack holds: every check passed"
