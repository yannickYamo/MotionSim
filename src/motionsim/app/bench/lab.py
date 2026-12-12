"""The control lab's tools: its schemes and the one in use read, a scheme, a parameter or a
test set, and the loops' margins."""

from __future__ import annotations

import copy
import math
from typing import Any

from motionsim.app import pagestate
from motionsim.app.bench.core import Shared, _as_number, _iso, _round
from motionsim.app.session import figure_text
from motionsim.errors import Refusal


class LabTools(Shared):
    """What the lab's tools do, short of running it."""

    def presets(self, state: dict) -> dict:
        if not pagestate.lab_body(state)["device"]:
            raise Refusal("the lab needs a part in the design", "choose_part first", "part")
        return self.call("/api/control/presets", pagestate.lab_body(state))

    def lab(self) -> tuple[int, dict, dict, dict, dict]:
        """The version, the design, the lab's part, the presets, and the scheme as tuned."""
        version, state, doc = self.design()
        presets = self.presets(state)
        lab = copy.deepcopy(doc.get("lab") or {}) or {"v": 1}
        ids = {s["id"]: s for s in presets["schemes"]}
        if lab.get("scheme") not in ids:
            lab["scheme"] = presets["chosen"]
            lab["edits"] = None
        lab.setdefault("figures", {})
        lab.setdefault("fidelity", presets["fidelities"][0])
        tuned = ids[lab["scheme"]]
        tests = tuned.get("tests") or [x["kind"] for x in presets["scenarios"]]
        if lab.get("scenario") not in tests:
            lab["scenario"] = tests[0]
        lab["key"] = pagestate.lab_key(state)
        lab["v"] = 1
        return version, state, lab, presets, tuned

    def scheme_now(self, lab: dict, tuned: dict) -> dict:
        edits = lab.get("edits")
        return copy.deepcopy(edits if isinstance(edits, dict) and edits.get("id") == tuned["id"] else tuned)

    def list_schemes(self) -> dict:
        _, state, _ = self.design()
        presets = self.presets(state)
        return {
            "recommended": presets["chosen"],
            "why": presets["why"],
            "schemes": [
                {"id": s["id"], "label": s.get("label"), "about": s.get("about"), "tests": s.get("tests", [])}
                for s in presets["schemes"]
            ],
        }

    def get_lab(self) -> dict:
        _, _, lab, presets, tuned = self.lab()
        scheme = self.scheme_now(lab, tuned)
        scenario = next((x for x in presets["scenarios"] if x["kind"] == lab["scenario"]), None) or {}
        typed = lab["figures"].get(lab["scenario"], {})
        return {
            "scheme": {
                "id": scheme["id"],
                "label": scheme.get("label"),
                "recommended": scheme["id"] == presets["chosen"],
            },
            "blocks": [
                {"name": b["name"], "kind": b["kind"], "params": {k: _round(v) for k, v in b.get("params", {}).items()}}
                for b in scheme["blocks"]
            ],
            "edits_vs_tuned": _edits(tuned, scheme),
            "test": {
                "kind": lab["scenario"],
                "label": scenario.get("label"),
                "tests_this_scheme_takes": tuned.get("tests", []),
                "figures": [
                    {
                        "name": f["name"],
                        "unit": f.get("unit", ""),
                        "default": f.get("default"),
                        **({"typed": typed[f["name"]]} if f["name"] in typed else {}),
                        **({"low": f["low"], "high": f["high"]} if f.get("low") is not None else {}),
                        **({"choices": f["choices"]} if f.get("choices") else {}),
                    }
                    for f in scenario.get("fields", [])
                ],
            },
            "fidelity": lab["fidelity"],
            "fidelities": presets["fidelities"],
            "probed_wires": lab.get("plotted"),
            "last_run": _run_brief(lab.get("last_run"), findings=True),
            "loops": self._margins(pagestate_lab_body(self), scheme),
        }

    def _margins(self, body: dict, scheme: dict) -> dict:
        try:
            loops = self.call("/api/control/loops", {**body, "scheme": scheme})
        except Refusal as refused:
            return {"refused": refused.reason, "fix": refused.fix, "field": refused.field}
        out = {}
        for name in ("current_q", "current_d", "speed"):
            loop = loops.get(name)
            if not loop:
                continue
            m = loop.get("margins") or {}
            out[name] = {
                "phase_margin_deg": _round(m.get("phase_deg"), 3),
                "crossover_Hz": _round(m.get("crossover_hz"), 3),
                "gain_margin_dB": _round(m.get("gain_db"), 3),
                "bandwidth_Hz": _round(loop.get("bandwidth_hz"), 3),
                "stable": loop.get("stable"),
                "overshoot": _round((loop.get("step") or {}).get("overshoot"), 3),
            }
        if loops.get("missing"):
            out["missing"] = loops["missing"]
        return out

    def _write_lab(self, version: int, lab: dict, what: str) -> dict:
        labels = {
            "lab.scheme": {"label": "Control scheme", "unit": ""},
            "lab.edits": {"label": "Scheme edits", "unit": ""},
            "lab.scenario": {"label": "Lab test", "unit": ""},
            "lab.fidelity": {"label": "Fidelity", "unit": ""},
            "lab.plotted": {"label": "Probed wires", "unit": ""},
            "lab.last_run": {"label": "Last run", "unit": ""},
            "lab": {"label": "Control lab", "unit": ""},
        }
        return self.write("lab", lab, version, what, labels)

    def set_scheme(self, scheme: str) -> dict:
        version, _, lab, presets, _tuned = self.lab()
        ids = {s["id"]: s for s in presets["schemes"]}
        if scheme not in ids:
            raise Refusal(f"no scheme called {scheme} is offered for this design", f"one of {', '.join(ids)}", "scheme")
        was = lab["scheme"]
        lab.update({"scheme": scheme, "edits": None, "plotted": None})
        tests = ids[scheme].get("tests") or []
        if tests and lab["scenario"] not in tests:
            lab["scenario"] = tests[0]
        what = f"Control scheme {ids[was].get('label', was)} → {ids[scheme].get('label', scheme)}"
        return {**self._write_lab(version, lab, what), "tests": tests}

    def set_param(self, block: str, param: str, value: Any) -> dict:
        version, state, lab, presets, tuned = self.lab()
        scheme = self.scheme_now(lab, tuned)
        found = next((b for b in scheme["blocks"] if b["name"] == block), None)
        if found is None:
            raise Refusal(
                f"the scheme has no block called {block}",
                f"one of {', '.join(b['name'] for b in scheme['blocks'])}",
                "block",
            )
        spec = {p["name"]: p for p in presets["blocks"].get(found["kind"], {}).get("params", [])}
        if param not in spec:
            raise Refusal(
                f"a {found['kind']} block has no parameter called {param}",
                f"one of {', '.join(spec)}",
                f"scheme.blocks.{block}.{param}",
            )
        p = spec[param]
        field = f"scheme.blocks.{block}.{param}"
        value = _as_number(value) if not p.get("choices") else value
        if p.get("choices"):
            if value not in p["choices"]:
                raise Refusal(f"{param} is one of {', '.join(map(str, p['choices']))}", "give it as one of them", field)
        elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            if not (isinstance(p.get("default"), bool) and isinstance(value, bool)):
                raise Refusal(
                    f"{param} is a number{' in ' + p['unit'] if p.get('unit') else ''}", "give it as a number", field
                )
        elif (p.get("low") is not None and value < p["low"]) or (p.get("high") is not None and value > p["high"]):
            raise Refusal(
                f"{param} of {value:g} is outside {p['low']:g} to {p['high']:g} {p.get('unit', '')}".strip(),
                f"give {param} between {p['low']:g} and {p['high']:g}",
                field,
            )
        old = found.get("params", {}).get(param, p.get("default"))
        found["params"] = {**found.get("params", {}), param: value}
        body = pagestate.lab_body(state)
        self.call("/api/control/loops", {**body, "scheme": scheme})  # refused here as the page's run would be
        lab["edits"] = None if _edits(tuned, scheme) == [] else scheme
        unit = p.get("unit") or ""
        what = f"{block}.{param} {figure_text(old, unit)} → {figure_text(value, unit)}"
        out = self._write_lab(version, lab, what)
        return {**out, "loops": self._margins(body, scheme)}

    def revert_to_tuned(self) -> dict:
        version, _, lab, _, tuned = self.lab()
        if not lab.get("edits"):
            return {"change_id": None, "what": "the scheme is as tuned already", "version": version}
        lab["edits"] = None
        return self._write_lab(version, lab, f"{tuned.get('label', tuned['id'])} back to as tuned")

    def set_test(self, kind: str, figures: dict | None = None) -> dict:
        version, _, lab, presets, tuned = self.lab()
        offered = tuned.get("tests") or [x["kind"] for x in presets["scenarios"]]
        if kind not in offered:
            raise Refusal(f"this scheme takes no test called {kind}", f"one of {', '.join(offered)}", "scenario.kind")
        scenario = next(x for x in presets["scenarios"] if x["kind"] == kind)
        fields = {f["name"]: f for f in scenario.get("fields", [])}
        typed = dict(lab["figures"].get(kind, {}))
        for name, value in (figures or {}).items():
            f = fields.get(name)
            if f is None:
                raise Refusal(
                    f"the {kind} test has no figure called {name}", f"one of {', '.join(fields)}", f"scenario.{name}"
                )
            if value is None or value == "":
                typed.pop(name, None)
                continue
            if f.get("choices"):
                if value not in f["choices"]:
                    raise Refusal(
                        f"{name} is one of {', '.join(map(str, f['choices']))}",
                        "give it as one of them",
                        f"scenario.{name}",
                    )
                typed[name] = str(value)
                continue
            value = _as_number(value)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise Refusal(
                    f"{name} is a number{' in ' + f['unit'] if f.get('unit') else ''}",
                    "give it as a number",
                    f"scenario.{name}",
                )
            if (f.get("low") is not None and value < f["low"]) or (f.get("high") is not None and value > f["high"]):
                raise Refusal(
                    f"{name} of {value:g} is outside {f['low']:g} to {f['high']:g} {f.get('unit', '')}".strip(),
                    f"give {name} between {f['low']:g} and {f['high']:g}",
                    f"scenario.{name}",
                )
            typed[name] = pagestate._js_number(value)
        was = lab["scenario"]
        lab["scenario"] = kind
        lab["figures"] = {**lab["figures"], kind: typed}
        lab["plotted"] = None if was != kind else lab.get("plotted")
        shown_figures = ", ".join(f"{k} {v}" for k, v in typed.items())
        what = f"Lab test {was} → {kind}" + (f" ({shown_figures})" if shown_figures else "")
        return self._write_lab(version, lab, what)


def _lab_brief(lab: dict | None) -> dict:
    if not lab:
        return {"state": "not opened", "said": "list_schemes and get_lab read it; set_scheme sets one."}
    return {
        "scheme": lab.get("scheme"),
        "edited": bool(lab.get("edits")),
        "test": lab.get("scenario"),
        "fidelity": lab.get("fidelity"),
        "last_run": _run_brief(lab.get("last_run")),
    }


def pagestate_lab_body(bench: Shared) -> dict:
    _, state, _ = bench.design()
    return pagestate.lab_body(state)


def _edits(tuned: dict, scheme: dict) -> list[dict]:
    out = []
    was = {b["name"]: b for b in tuned.get("blocks", [])}
    for b in scheme.get("blocks", []):
        t = was.get(b["name"])
        if t is None:
            out.append({"block": b["name"], "added": b["kind"]})
            continue
        if t["kind"] != b["kind"]:
            out.append({"block": b["name"], "kind": [t["kind"], b["kind"]]})
        for k in sorted(set(b.get("params", {})) | set(t.get("params", {}))):
            now, then = b.get("params", {}).get(k), t.get("params", {}).get(k)
            if now != then and not (isinstance(now, float) and isinstance(then, float) and math.isclose(now, then)):
                out.append({"block": b["name"], "param": k, "tuned": _round(then), "now": _round(now)})
    return out


def _run_brief(last: dict | None, findings: bool = False) -> dict | None:
    if not last:
        return None
    out = {
        "by": last.get("source"),
        "at": _iso(last.get("at")),
        "scheme": last.get("scheme"),
        "test": last.get("scenario"),
        "level": last.get("level"),
        "summary": last.get("summary"),
    }
    if findings:
        out["findings"] = last.get("findings") or []
    return out
