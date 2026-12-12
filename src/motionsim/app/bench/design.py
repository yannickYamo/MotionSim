"""The design's tools: the session and the parts read, a part chosen, figures set, and the
design worked out."""

from __future__ import annotations

import contextlib
import copy
from typing import Any

from motionsim.app import pagestate
from motionsim.app.bench.core import Shared, _checks, _iso, _round
from motionsim.app.bench.lab import _lab_brief
from motionsim.errors import Refusal
from motionsim.service.presets import load_presets, suggest

MOST_PARTS = 5  # parts compared at once, as the page holds (steps.ts MOST)


class DesignTools(Shared):
    """What the design's tools do."""

    def validated(self, state: dict) -> dict | None:
        """The design checked as the page's requests check it: refused in words where it cannot
        be worked out; the verdict at the design point where it can, for the answer to say."""
        c = state["conditions"]
        if c.get("cooling") == "heatsink" and str(c.get("rth_sink", "")).strip() == "":
            raise Refusal(
                "the heatsink's thermal resistance is needed", "give rth_sink (K/W) with cooling heatsink", "rth_sink"
            )
        if c.get("cooling") == "board" and str(c.get("board_area", "")).strip() == "":
            raise Refusal("the board's area is needed", "give board_area (cm²) with cooling board", "board_area")
        req = pagestate.request(state)
        self.call("/api/stage", req)
        if not state.get("devices"):
            return None
        return self.call("/api/proposal", {**req, "devices": state["devices"]})

    def get_session(self) -> dict:
        version, doc = self.read()
        setup = self.setup()
        state = doc.get("design")
        recent = [
            {
                "change_id": e["id"],
                "at": _iso(e["at"]),
                "source": e["source"],
                "what": e["what"],
                **({"undone": True} if e.get("undone") else {}),
                **({"replaced_by_user": e["overwritten"]["figures"]} if e.get("overwritten") else {}),
            }
            for e in self.session.activity(8)
        ]
        motor_fields = []
        if state:
            spec = setup["motors"][state["kind"]]
            motor_fields = [
                f"{f['key']} ({f.get('unit') or '-'})" for f in [*spec["fields"], *(spec.get("optional") or [])]
            ]
        return {
            "version": version,
            "design": pagestate.summary(state, setup),
            "motor_figures": motor_fields,
            "lab": _lab_brief(doc.get("lab")),
            "recent_activity": recent,
            "write_access": True,
            "note": "Every change you make shows on the user's page with Undo; undo(change_id) takes one back.",
        }

    def get_results(self) -> dict:
        from motionsim import design as designs

        _, state, _ = self.design()
        if not state.get("devices"):
            raise Refusal("no part is in the design", "choose_part first", "part")
        out = designs.run(pagestate.design_of(state), self.workspace, steps=("verdict", "motion", "path"), strict=False)
        return _results(out)

    def list_parts(self) -> dict:
        setup = self.setup()
        _, doc = self.read()
        state = doc.get("design") or {}
        lead = pagestate.lead_of(state) if state else ""
        return {
            "parts": [
                {
                    "id": d["id"],
                    "name": d["name"],
                    "technology": d.get("technology"),
                    "v_max_V": d.get("v_max"),
                    "i_nominal_A": d.get("i_nominal"),
                    "made_up": bool(d.get("example")),
                    "in_design": d["id"] in state.get("devices", []),
                    **({"leads": True} if d["id"] == lead else {}),
                }
                for d in setup["devices"]
            ],
            "note": "choose_part(part) makes one the design's part; role 'compare' sets it beside the design.",
        }

    def list_applications(self) -> dict:
        from motionsim.designpack import catalogue

        products = {
            "catalogue": catalogue(),
            "catalogue_note": "Each product a Design Pack is made for: a drive opens on its part (choose_part), a unit "
            'is given as {"application": id} (get_unit_answer, board_requirements, build_pack).',
        }
        if not self.read()[1].get("design"):
            return {"applications": [], **products, "note": "choose_part first for the loads sized to its motor."}
        return self._loads() | products

    def _loads(self) -> dict:
        _, state, _ = self.design()
        c = state["conditions"]
        motor = {k: v for k, v in state["motors"][state["kind"]].items() if k != "type" and v != ""}
        found = load_presets(state["kind"], c["rpm"], c["torque"], c["v_dc"], motor)
        picked = state.get("loadPicked") or state.get("loadKind")
        return {
            "applications": [
                {
                    "id": p["id"],
                    "label": p["label"],
                    "about": p["about"],
                    "duty_s": _round(p.get("duration")),
                    **({"this_motor_runs_it": p["runs"].get("ok")} if p.get("runs") else {}),
                    **({"in_design": True} if p["id"] == picked else {}),
                }
                for p in found
            ],
            "note": 'set_design({"application": id}) makes one the load of step 4.',
        }

    def choose_part(self, part: str, role: str = "design") -> dict:
        setup = self.setup()
        known = {d["id"]: d for d in setup["devices"]}
        if part not in known:
            raise Refusal(f"there is no part called {part}", f"one of {', '.join(known)}", "part")
        if role not in ("design", "compare"):
            raise Refusal("role is design or compare", "give role as one of them", "role")
        version, doc = self.read()
        state = copy.deepcopy(doc.get("design")) or pagestate.initial(setup)
        before = copy.deepcopy(state)
        if part not in state["added"]:
            state["added"].append(part)
        if part not in state["devices"]:
            if len(state["devices"]) >= MOST_PARTS:
                raise Refusal(
                    f"{MOST_PARTS} parts are compared already, which is as many as the page sets side by side",
                    "take one out on the page first",
                    "part",
                )
            state["devices"].append(part)
        leads = role == "design" or not pagestate.lead_of(state) or pagestate.lead_of(state) == part
        if leads and before.get("lead") != part:
            state["lead"], state["focus"], state["focusPicked"] = part, None, False
            pagestate.settle(state, setup, suggest({"device": part}, self.workspace))
            if not state.get("loadTouched"):
                self._usual_load(state, part)
        state["reached"] = max(state.get("reached", 0), pagestate.DEVICE)
        proposal = self.validated(state)
        what = f"{'Design part' if leads else 'Part compared'}: {known[part]['name']}"
        out = self.write("design", state, version, what, pagestate.labels_of(state, setup))
        return {**out, "now": _brief(proposal, part)}

    def _usual_load(self, state: dict, part: str) -> None:
        """The load of step 4 while the user has none of their own: the application the part is
        tried on, else the usual one for the motor, as the page puts it in."""
        c = state["conditions"]
        motor = {k: v for k, v in state["motors"][state["kind"]].items() if k != "type" and v != ""}
        with contextlib.suppress(Refusal, ValueError, KeyError):
            offered = load_presets(state["kind"], c["rpm"], c["torque"], c["v_dc"], motor)
            app = (suggest({"device": part}, self.workspace).get("application") or {}).get("id")
            chosen = next((p for p in offered if p["id"] == app), None) or offered[0]
            pagestate.apply_preset(state, chosen)
            state["loadPicked"] = ""

    def set_design(self, fields: dict) -> dict:
        version, state, _ = self.design()
        setup = self.setup()
        fields = dict(fields or {})
        application = fields.pop("application", None)
        if application is not None:
            c = state["conditions"]
            motor = {k: v for k, v in state["motors"][state["kind"]].items() if k != "type" and v != ""}
            offered = load_presets(state["kind"], c["rpm"], c["torque"], c["v_dc"], motor)
            chosen = next((p for p in offered if p["id"] == application), None)
            if chosen is None:
                raise Refusal(
                    f"no application called {application} is offered for this motor",
                    f"one of {', '.join(p['id'] for p in offered)} (list_applications)",
                    "application",
                )
            pagestate.apply_preset(state, chosen)
        if fields:
            pagestate.set_fields(state, fields, setup)
        elif application is None:
            raise Refusal("no figures were given", 'give fields as {"v_dc": 60, "rpm": 3000, ...}', "fields")
        if "kind" in fields and not state.get("kindPicked"):
            state["kindPicked"] = True
        if "kind" in fields:
            lead = pagestate.lead_of(state)
            pagestate.settle(state, setup, suggest({"device": lead}, self.workspace) if lead else None)
        proposal = self.validated(state)
        out = self.write("design", state, version, "", pagestate.labels_of(state, setup))
        return {**out, "now": _brief(proposal, pagestate.lead_of(state))}


def _brief(proposal: dict | None, lead: str) -> dict | None:
    """The design point's verdict for the part the design starts from, in a line."""
    if not proposal:
        return None
    c = next((x for x in proposal.get("candidates", []) if x["id"] == lead), None)
    if c is None:
        return None
    r = c.get("result") or {}
    return {
        "part": c["id"],
        "level": c["level"],
        **({"loss_W": _round(r.get("loss"), 3), "tj_peak_C": _round(r.get("tj_peak"), 3)} if r else {}),
        **({"problem": c["problem"], "fix": c.get("fix")} if c.get("problem") else {}),
    }


def _part_result(c: dict) -> dict:
    """One part of the verdict: its level, its losses and temperatures, its checks."""
    r = c.get("result") or {}
    checks = _checks(c.get("checks"))
    return {
        "id": c["id"],
        "name": c["name"],
        "technology": c.get("technology"),
        "level": c["level"],
        **({"problem": c["problem"], "fix": c.get("fix")} if c.get("problem") else {}),
        **(
            {
                "loss_W": _round(r.get("loss"), 3),
                "conduction_W": _round(r.get("conduction"), 3),
                "switching_W": _round(r.get("switching"), 3),
                "efficiency_pct": _round((r.get("efficiency") or 0) * 100, 4),
                "tj_peak_C": _round(r.get("tj_peak"), 3),
                "tj_max_C": _round(r.get("tj_max"), 3),
                "t_case_C": _round(r.get("t_case"), 3),
            }
            if r
            else {}
        ),
        "checks": checks,
        "cautions": [x["message"] for x in checks if x["level"] in ("caution", "undecided")],
        "assumptions": (r.get("assumptions") or [])[:4],
    }


def _motion_result(motion: dict) -> dict:
    """The motion followed through the duty, or why it was refused."""
    if "refused" in motion:
        return {"refused": motion["refused"], "fix": motion.get("fix"), "field": motion.get("field")}
    s = motion.get("summary") or {}
    life = motion.get("life") or {}
    return {
        "duration_s": _round(s.get("duration")),
        "tj_peak_C": _round(s.get("peak"), 3),
        "tj_peak_top_C": _round(s.get("peak_top"), 3),
        "mean_loss_W": _round(s.get("mean_loss"), 3),
        "rms_torque_Nm": _round(s.get("rms_torque"), 3),
        "life_hours": _round(life.get("hours"), 3),
        "checks": _checks(motion.get("checks")),
    }


def _path_result(path: dict) -> dict:
    """The power path: its level, its stages and what the DC link's parts say."""
    return {
        "level": path["level"],
        "stages": [s["id"] for s in path["stages"]],
        "link": [
            {"part": b["name"], "level": b["level"], "said": b["said"]}
            for s in path["stages"]
            if s["id"] == "link"
            for b in s["blocks"]
        ],
        "assumed": path.get("assumed", []),
    }


def _results(out: dict) -> dict:
    if out.get("outcome") == "refused":
        return {"outcome": "refused", "refused": out.get("refused"), "fix": out.get("fix"), "field": out.get("field")}
    candidates = [_part_result(c) for c in out["verdict"]["candidates"]]
    result: dict[str, Any] = {"outcome": out["outcome"], "followed": out.get("followed"), "parts": candidates}
    motion = out.get("motion")
    if isinstance(motion, dict):
        result["motion"] = _motion_result(motion)
    path = out.get("path")
    if isinstance(path, dict) and "stages" in path:
        result["power_path"] = _path_result(path)
    return result
