"""The lab's runs: a test run and its traces read, a run kept, and the explorations (sweeps)
listed and run."""

from __future__ import annotations

import contextlib
import copy
import math
import time
from typing import Any

from motionsim.app import pagestate
from motionsim.app.bench.core import _checks, _iso, _round, _slug
from motionsim.app.bench.lab import LabTools
from motionsim.app.store import NotKept
from motionsim.errors import Refusal
from motionsim.service import routes

MOST_POINTS = 2000  # points of one trace an agent is sent
MOST_WIRES = 16
LAST = ("session-run", "last")


class RunTools(LabTools):
    """What the tools that run the lab, and read and keep its runs, do."""

    def run_request(self, state: dict, lab: dict, scheme: dict) -> dict:
        typed = {k: v for k, v in lab["figures"].get(lab["scenario"], {}).items() if str(v).strip() != ""}
        figures = {k: (float(v) if _numeric(v) else v) for k, v in typed.items()}
        return {
            **pagestate.lab_body(state),
            "scheme": scheme,
            "scenario": {"kind": lab["scenario"], **figures},
            "fidelity": lab["fidelity"],
        }

    def run_test(self, progress=lambda p: None) -> dict:
        if not self.running.acquire(blocking=False):
            raise Refusal("a run or a sweep is under way already", "wait for it to finish, then ask again", "")
        try:
            version, state, lab, _presets, tuned = self.lab()
            scheme = self.scheme_now(lab, tuned)
            final: dict = {}
            for line in routes.stream("/api/control/run", self.run_request(state, lab, scheme), self.workspace):
                if "probe" in line:
                    with contextlib.suppress(Exception):
                        progress(float(line["probe"].get("progress") or 0))
                else:
                    final = line
            if final.get("status") == 422:
                b = final["body"]
                raise Refusal(b.get("refused", "refused"), b.get("fix", ""), b.get("field", ""))
            if final.get("status") != 200:
                raise RuntimeError((final.get("body") or {}).get("error") or "the run did not finish")
            run = final["body"]
        finally:
            self.running.release()
        at = time.time()
        self.last_run = {"at": at, "run": run}
        with contextlib.suppress(Refusal):
            self.store.put(*LAST, {"name": "last run", "run": _trimmed(run)})
        verdict = run.get("verdict") or {}
        lab["last_run"] = {
            "id": "last",
            "source": self.source,
            "at": at,
            "scheme": scheme["id"],
            "scenario": lab["scenario"],
            "fidelity": lab["fidelity"],
            "level": run.get("level"),
            "summary": verdict.get("summary", ""),
            "findings": [
                {k: f.get(k) for k in ("id", "topic", "level", "message", "said", "lever") if k in f}
                for f in (verdict.get("findings") or [])[:12]
            ],
        }
        out = self._write_lab(
            version, lab, f"Ran the {lab['scenario']} test on {scheme.get('label', scheme['id'])}: {run.get('level')}"
        )
        return {**out, "run": _run_summary(run)}

    def run_own_c(self, files: dict[str, str]) -> dict:
        """The user's C run closed loop beside the lab's own control on the lab's test, judged
        alike, with where the two first part. Nothing in the session changes."""
        if not self.running.acquire(blocking=False):
            raise Refusal("a run or a sweep is under way already", "wait for it to finish, then ask again", "")
        try:
            _, state, lab, _presets, tuned = self.lab()
            body = self.run_request(state, lab, self.scheme_now(lab, tuned)) | {"files": files}
            answer = routes.run("/api/control/own", body, self.workspace)
        finally:
            self.running.release()
        theirs = answer["theirs"]
        return {
            "scheme": answer["scheme"],
            "test": answer["test"],
            "said": answer["said"],
            "first_difference": answer["first_difference"],
            "agree": answer["agree"],
            "ours": _run_summary(answer["ours"]),
            "theirs": {"refused": theirs["refused"]} if "refused" in theirs else _run_summary(theirs),
        }

    def run_unit_own_c(self, stage: str, files: dict[str, str], unit: dict | None = None, run: str = "stage") -> dict:
        """The user's C for one of a unit's stages run closed loop beside ours (POST /api/unit/own),
        with where the two first part. Nothing in the session changes."""
        request = (unit or {}) | {"stage": stage, "files": files, "run": run}
        answer = routes.run("/api/unit/own", request, self.workspace)
        theirs = answer["theirs"]
        return {
            "stage": answer["stage"],
            "run": answer["run"],
            "c": answer["c"],
            "said": answer["said"],
            "first_difference": answer["first_difference"],
            "agree": answer["agree"],
            "differ": answer["differ"],
            "ours": answer["ours"]["figures"],
            "theirs": {"refused": theirs["refused"]} if "refused" in theirs else theirs["figures"],
        }

    def run_pil(self, files: dict[str, str] | None = None) -> dict:
        """The scheme's C (or the user's) on the emulated target, stepped across the link through
        the lab's test beside the lab's own run: where they first part, and what each step took
        on the target. Nothing in the session changes."""
        if not self.running.acquire(blocking=False):
            raise Refusal("a run or a sweep is under way already", "wait for it to finish, then ask again", "")
        try:
            _, state, lab, _presets, tuned = self.lab()
            body = self.run_request(state, lab, self.scheme_now(lab, tuned)) | ({"files": files} if files else {})
            answer = routes.run("/api/control/pil", body, self.workspace)
        finally:
            self.running.release()
        theirs = answer["theirs"]
        return {
            "scheme": answer["scheme"],
            "test": answer["test"],
            "target": answer["target"],
            "said": answer["said"],
            "first_difference": answer["first_difference"],
            "agree": answer["agree"],
            "step_time": answer["step_time"],
            "ours": _run_summary(answer["ours"]),
            "theirs": {"refused": theirs["refused"]} if "refused" in theirs else _run_summary(theirs),
        }

    def bench_request(self, equipment: dict | None, unit: dict | None) -> dict:
        """The bench plan's request: the unit given, else the session's design."""
        if unit is not None:
            return {"unit": unit, "equipment": equipment or {}}
        _, state, _ = self.design()
        body = pagestate.lab_body(state)
        if not body["device"]:
            raise Refusal("the bench plan needs a part in the design", "choose_part first", "part")
        return body | {"equipment": equipment or {}}

    def plan_bench(self, equipment: dict | None = None, unit: dict | None = None) -> dict:
        """The bench in the twin (POST /api/bench/plan): the equipment, the tests in order with
        their stops, firmware modes and envelopes, and every failure with its fix. The traces are
        left out; their peaks are kept. Nothing in the session changes."""
        answer = routes.run("/api/bench/plan", self.bench_request(equipment, unit), self.workspace)
        keep = ("quantity", "unit", "band_from", "ideal_peak", "scope_peak", "ideal_least", "scope_least", "hidden")
        tests = []
        for t in answer["tests"]:
            peaks = {k: t["trace"][k] for k in keep if k in t["trace"]} if t["trace"] else None
            tests.append(t | {"trace": peaks})
        return answer | {"tests": tests}

    def get_bench_script(self, equipment: dict | None = None, unit: dict | None = None) -> dict:
        """The bench run as one Python script over SCPI (POST /api/bench/script)."""
        return routes.run("/api/bench/script", self.bench_request(equipment, unit), self.workspace)

    def run_firmware_faults(self) -> dict:
        """The scheme's firmware against the twin: beside the lab's run with no fault, then each fault
        of its table injected and judged. Nothing in the session changes."""
        if not self.running.acquire(blocking=False):
            raise Refusal("a run or a sweep is under way already", "wait for it to finish, then ask again", "")
        try:
            _, state, lab, _presets, tuned = self.lab()
            body = self.run_request(state, lab, self.scheme_now(lab, tuned))
            answer = routes.run("/api/control/firmware/faults", body, self.workspace)
        finally:
            self.running.release()
        rows = [{k: v for k, v in row.items() if k != "series"} for row in answer["faults"]]
        return {
            "scheme": answer["scheme"],
            "chip": {k: answer["chip"][k] for k in ("id", "kind", "built", "said")},
            "said": answer["said"],
            "matched": answer["matched"],
            "levels": answer["levels"],
            "faults": rows,
        }

    def run_any(self) -> tuple[dict, str]:
        """The last run with its traces: the agent's own, else the one kept as the last."""
        _, doc = self.read()
        last = (doc.get("lab") or {}).get("last_run") or {}
        if self.last_run and (not last or last.get("at") == self.last_run["at"]):
            return self.last_run["run"], "the last run, whole"
        try:
            return self.store.get(*LAST)["doc"]["run"], "the last run, as thinned to keep it"
        except NotKept:
            raise Refusal("no test has been run yet", "run_test first", "") from None

    def get_run_series(self, wires: list[str] | None, t0: float | None, t1: float | None, max_points: int) -> dict:
        run, which = self.run_any()
        series = run.get("series") or {}
        t = series.get("t") or []
        have = series.get("wires") or {}
        if not wires:
            meta = {w.get("name"): w for w in run.get("wires", []) if isinstance(w, dict)}
            return {
                "wires": [
                    {"name": n, **({"unit": meta[n].get("unit")} if n in meta and meta[n].get("unit") else {})}
                    for n in sorted(have)
                ],
                "points": len(t),
                "t_s": [_round(t[0]) if t else None, _round(t[-1]) if t else None],
                "said": "name up to 16 of these as wires, with t0 and t1 in seconds, to read their traces",
            }
        if len(wires) > MOST_WIRES:
            raise Refusal(f"{len(wires)} wires were asked for, and {MOST_WIRES} is the most", "ask in parts", "wires")
        unknown = [w for w in wires if w not in have]
        if unknown:
            raise Refusal(
                f"the run has no wire called {unknown[0]}", "call get_run_series with no wires for the list", "wires"
            )
        if not 2 <= max_points <= MOST_POINTS:
            raise Refusal(
                f"max_points is 2 to {MOST_POINTS}", f"give max_points of at most {MOST_POINTS}", "max_points"
            )
        lo = 0 if t0 is None else next((k for k, v in enumerate(t) if v >= t0), len(t))
        hi = len(t) if t1 is None else next((k for k, v in enumerate(t) if v > t1), len(t))
        if hi <= lo:
            raise Refusal("no point of the run lies between t0 and t1", f"the run spans {t[0]:g} to {t[-1]:g} s", "t0")
        every = max(1, math.ceil((hi - lo) / max_points))
        picks = list(range(lo, hi, every))
        return {
            "of": which,
            "t_s": [_round(t[k], 6) for k in picks],
            "wires": {w: [_round(have[w][k], 5) for k in picks] for w in wires},
            "points": len(picks),
            "every": every,
            "said": f"every {every}th point of {hi - lo} between the times asked" if every > 1 else "every point",
        }

    def list_kept(self) -> dict:
        return {
            "runs": [
                {"id": r["id"], "name": r["name"], "kept": _iso(r["updated"])} for r in self.store.list("control-run")
            ],
            "schemes": [
                {"id": r["id"], "name": r["name"], "kept": _iso(r["updated"])}
                for r in self.store.list("control-scheme")
            ],
        }

    def keep_run(self, name: str) -> dict:
        if not isinstance(name, str) or not name.strip():
            raise Refusal("a kept run needs a name", "give name", "name")
        run, _ = self.run_any()
        doc_id = _slug(name)
        with contextlib.suppress(NotKept):
            self.store.get("control-run", doc_id)
            raise Refusal(f"a run is kept as {name} already", "give another name", "name")
        self.store.put("control-run", doc_id, {"name": name.strip()[:120], "run": _trimmed(run)})
        entry = self.session.note(
            f"Kept the last run as {name.strip()}",
            details={"undo": {"delete": ["control-run", doc_id]}},
            undoable=True,
        )
        return {"change_id": entry["id"], "what": entry["what"], "kept_as": doc_id}

    def list_explorations(self) -> dict:
        _, state, _ = self.design()
        found = self.call("/api/control/explorations", pagestate.lab_body(state))
        return {
            "groups": found.get("groups"),
            "explorations": [
                {
                    "id": e["id"],
                    "title": e.get("title"),
                    "question": e.get("question"),
                    "group": e.get("group"),
                    "applies": e.get("applies", True),
                    **({"why_not": e["why_not"]} if e.get("why_not") else {}),
                }
                for e in found.get("explorations", [])
            ],
        }

    def get_exploration(self, exploration: str) -> dict:
        _, state, _ = self.design()
        found = self.call("/api/control/explorations", pagestate.lab_body(state))
        for e in found.get("explorations", []):
            if e["id"] == exploration:
                return e
        ids = [e["id"] for e in found.get("explorations", [])]
        raise Refusal(f"there is no exploration called {exploration}", f"one of {', '.join(ids)}", "exploration")

    def run_exploration(self, exploration: str, progress=lambda p: None) -> dict:
        if not self.running.acquire(blocking=False):
            raise Refusal("a run or a sweep is under way already", "wait for it to finish, then ask again", "")
        try:
            _, state, _ = self.design()
            final: dict = {}
            count = 0
            for line in routes.stream(
                "/api/control/sweep", {**pagestate.lab_body(state), "exploration": exploration}, self.workspace
            ):
                if "probe" in line:
                    count += 1
                    with contextlib.suppress(Exception):
                        progress(count)
                else:
                    final = line
        finally:
            self.running.release()
        if final.get("status") == 422:
            b = final["body"]
            raise Refusal(b.get("refused", "refused"), b.get("fix", ""), b.get("field", ""))
        if final.get("status") != 200:
            raise RuntimeError((final.get("body") or {}).get("error") or "the sweep did not finish")
        sweep = final["body"]
        entry = self.session.note(f"Ran the exploration {exploration}")
        return {"change_id": entry["id"], "sweep": _sweep_summary(sweep)}


def _numeric(v: Any) -> bool:
    try:
        float(v)
    except (TypeError, ValueError):
        return False
    return True


def _trimmed(run: dict) -> dict:
    """A run thinned to keep, as the page's `trimmed` keeps one (libactions.ts)."""
    kept = copy.deepcopy(run)
    series = kept.get("series") or {}
    t = series.get("t") or []
    every = max(1, math.ceil(len(t) / 250))
    kept["series"] = {
        "t": t[::every],
        "wires": {k: v[::every] for k, v in (series.get("wires") or {}).items()},
    }
    thermal = kept.get("thermal") or {}
    if thermal.get("t"):
        e2 = max(1, math.ceil(len(thermal["t"]) / 250))
        thermal["t"] = thermal["t"][::e2]
        thermal["tj_from_start"] = (thermal.get("tj_from_start") or [])[::e2]
    kept["waveform"] = None
    kept.pop("switches", None)
    return kept


def _run_summary(run: dict) -> dict:
    verdict = run.get("verdict") or {}
    losses = run.get("losses") or {}
    thermal = run.get("thermal") or {}
    timing = run.get("timing") or {}
    return {
        "level": run.get("level"),
        "verdict": verdict.get("summary"),
        "findings": [
            {k: f.get(k) for k in ("id", "topic", "level", "message", "said", "lever") if k in f}
            for f in (verdict.get("findings") or [])[:8]
        ],
        "checks": [x for x in _checks(run.get("checks")) if x["level"] != "ok"],
        "losses_W": {
            k: _round(v, 3) for k, v in losses.items() if isinstance(v, (int, float)) and not isinstance(v, bool)
        },
        "tj_swing_K": _round(thermal.get("swing"), 3),
        "tj_settled_C": [_round(thermal.get("settled_low"), 3), _round(thermal.get("settled_high"), 3)],
        "duration_s": _round(timing.get("duration")),
        "ended": timing.get("ended"),
        "wires": len((run.get("series") or {}).get("wires") or {}),
        "said": "get_run_series reads the traces",
    }


def _sweep_summary(sweep: dict) -> dict:
    variants = []
    for v in sweep.get("variants", [])[:40]:
        variants.append(
            {
                "value": v.get("value", v.get("label")),
                "level": v.get("level"),
                **({"refused": v["refused"]} if v.get("refused") else {}),
                "reads": {
                    k: _round(x, 4) for k, x in (v.get("reads") or {}).items() if not isinstance(x, (dict, list))
                },
            }
        )
    return {
        "exploration": sweep.get("exploration"),
        "varies": (sweep.get("vary") or {}).get("label") or (sweep.get("vary") or {}).get("path"),
        "variants": variants,
        **({"best": sweep["best"]} if sweep.get("best") else {}),
    }
