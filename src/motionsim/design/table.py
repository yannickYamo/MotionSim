"""The comparison as a table, one row a device and one a motor, for a spreadsheet."""

from __future__ import annotations

import csv
import io

# One vocabulary for people, the page's own (web/src/verdictwords.ts): what a result comes to is
# said in the same words on the page, in the report, in the table and on the command line. The
# `outcome` and `level` an answer carries for a program keep their own fixed values.
WORD = {
    "ok": "Passes",
    "caution": "Passes, with design actions",
    "undecided": "Undecided on this data",
    "fail": "Ruled out",
}
# What a check is about where it is a note on what the result rests on, not a change asked of
# the design: it is counted apart, as on the page.
NOTES = frozenset({"data", "solver", "edges"})


def said(level: str, checks=(), more=()) -> str:
    """A verdict in the page's words: "Passes", "Passes · 2 design actions · 1 note", "Undecided
    on this data", "Ruled out". `more` are the checks of the motion, counted where they raise
    what the design point did not."""
    if level in ("fail", "undecided"):
        return WORD[level]
    raised = [c for c in checks if c.get("level") not in ("ok", None)]
    topics = {c.get("topic") for c in raised}
    # A motion's caution counts where it asks something of the design the point did not: its
    # notes are the motion's own, as on the page.
    raised += [
        c for c in more if c.get("level") == "caution" and c.get("topic") not in topics and c.get("topic") not in NOTES
    ]
    actions = sum(1 for c in raised if c.get("topic") not in NOTES)
    notes = len(raised) - actions
    parts = ["Passes"]
    if actions:
        parts.append(f"{actions} design action{'' if actions == 1 else 's'}")
    if notes:
        parts.append(f"{notes} note{'' if notes == 1 else 's'}")
    return " · ".join(parts)


def motor_said(motor: dict) -> str:
    """A compared motor's verdict: its checks counted where the answer carries them."""
    level = motor.get("level")
    if level not in WORD:
        return "cannot run"
    return said(level, motor["checks"]) if motor.get("checks") else WORD[level]


def check_said(check: dict) -> str:
    """What one check that is not passed is, in a word or two."""
    level = check.get("level")
    if level == "caution":
        return "Note" if check.get("topic") in NOTES else "Design action"
    return {"fail": "Ruled out", "undecided": "Undecided"}.get(str(level), str(level).capitalize())


def outcome_said(result: dict) -> str:
    """A whole design's outcome for a person to read, from the answer's own `outcome`."""
    outcome = result.get("outcome", "not run")
    if outcome == "does not pass":
        return WORD["fail"]
    if outcome == "undecided":
        return WORD["undecided"]
    if outcome not in ("passes", "passes with cautions"):
        return outcome.capitalize()
    # The part the outcome is of: the one followed where it passes, or the first that does.
    passing = [x for x in result.get("verdict", {}).get("candidates", []) if x.get("level") in ("ok", "caution")]
    part: dict = next((x for x in passing if x.get("id") == result.get("followed")), passing[0] if passing else {})
    motion = (result.get("motion") or {}).get("checks") or []
    front = ((result.get("front_end") or {}).get("result") or {}).get("checks") or []
    own = list(part.get("checks") or []) + [c for c in front if c.get("level") == "caution"]
    return said("ok", own, motion)


def outcome_headline(result: dict) -> str:
    """The outcome as the page's headline says it: on a drive still assumed (the starting motor,
    load or both), "on an assumed drive" after it, and "Example: " before it where the part
    is a made-up one and the design is not ruled out (web/src/views/verdictline.ts)."""
    outcome = outcome_said(result)
    assumed = result.get("assumed")
    if not assumed or result.get("outcome") in ("refused", "not run", None):
        return outcome
    part = result.get("followed") or next(iter(result.get("devices") or {}), None)
    example = (result.get("devices") or {}).get(part, {}).get("example") and result["outcome"] != "does not pass"
    return f"{'Example: ' if example else ''}{outcome} · on an assumed {assumed}"


def rows(result: dict) -> list[dict]:
    """The comparison as a table: one row a device, and one a motor where several are
    compared, with every figure the report gives for it. For a spreadsheet."""
    out: list[dict] = []
    verdict = result.get("verdict", {})
    for x in verdict.get("candidates", []):
        r = x["result"] or {}
        gate = x.get("gate") or {}
        motion = (
            (result.get("motions") or {}).get(x["id"])
            or (result.get("motion") if x["id"] == result.get("followed") else None)
            or {}
        )
        q = motion.get("summary") or {}
        out.append(
            {
                "kind": "device",
                "name": x["name"],
                "verdict": said(x["level"], x.get("checks") or []) if x["result"] else "cannot run",
                "loss_w": r.get("loss"),
                "conduction_w": r.get("conduction"),
                "switching_w": r.get("switching"),
                "tj_peak_c": r.get("tj_peak"),
                "margin_k": x.get("margin"),
                "stall_tj_c": x.get("stall_tj"),
                "stall_margin_k": x.get("stall_margin"),
                "shaft_over_dc": x.get("efficiency"),
                "data": r.get("validity"),
                "switching_data": (x.get("switching") or {}).get("text"),
                "v_drive_v": gate.get("v_drive"),
                "rg_on_ohm": gate.get("rg_on"),
                "rg_off_ohm": gate.get("rg_off"),
                "t_dead_s": gate.get("t_dead"),
                "motion_mean_loss_w": q.get("mean_loss"),
                "motion_tj_peak_c": q.get("peak"),
                "motion_energy_lost_j": q.get("loss_energy"),
                "not_ok": "; ".join(f"{k['topic']}: {k['message']}" for k in x["checks"] if k["level"] != "ok"),
            }
        )
    for m in result.get("motors", []):
        out.append(
            {
                "kind": "motor",
                "name": m["name"],
                "verdict": motor_said(m),
                "loss_w": m.get("loss"),
                "tj_peak_c": m.get("tj_peak"),
                "margin_k": m.get("margin"),
                "stall_tj_c": m.get("stall_tj"),
                "shaft_over_dc": m.get("efficiency"),
                "i_peak_a": m.get("i_peak"),
                "capacitor_rms_a": m.get("capacitor_rms"),
                "not_ok": m.get("refused") or "; ".join(f"{k['topic']}: {k['message']}" for k in m.get("checks", [])),
            }
        )
    return out


COLUMNS = [
    "kind", "name", "verdict", "loss_w", "conduction_w", "switching_w", "tj_peak_c", "margin_k", "stall_tj_c", "stall_margin_k",
    "shaft_over_dc", "data", "switching_data", "v_drive_v", "rg_on_ohm", "rg_off_ohm", "t_dead_s", "motion_mean_loss_w",
    "motion_tj_peak_c", "motion_energy_lost_j", "i_peak_a", "capacitor_rms_a", "not_ok",
]  # fmt: skip


def csv_text(result: dict) -> str:
    table = rows(result)
    columns = COLUMNS
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(table)
    return out.getvalue()
