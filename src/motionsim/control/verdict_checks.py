"""The run's own checks that are not ok, taken into the verdict: each a finding to improve with
the field it points at as its lever, or a note where it is a caveat on the figures."""

from __future__ import annotations

import re

from motionsim.control.verdict_finding import IMPROVE, NOTE, Advice, Grade, _finding

# A check of these topics is a caveat on the figures themselves, not on the design: a note.
CAVEATS = ("data",)


def _checks(q: dict) -> list[dict]:
    out = []
    stepped = bool(q.get("step"))
    for check in q.get("checks") or []:
        level, topic = check.get("level"), check.get("topic")
        if level == "ok" or topic == "stability":
            continue
        field = str(check.get("field") or "")
        if topic == "tracking" and stepped and field == "scenario.duration":
            continue  # the step's own finding says the test did not get there
        lever = None
        parts = field.split(".")
        if field.startswith("scheme.blocks.") and len(parts) == 4:
            lever = {"kind": "block", "block": parts[2], "param": parts[3], "direction": "set", "to": None}
        elif field.startswith("scenario.") and len(parts) == 2:
            lever = {"kind": "test", "param": parts[1]}
        message = str(check.get("message") or "").split(": the losses")[0]
        if topic in CAVEATS and level != "fail":
            out.append(_finding(f"check_{topic}", str(topic), Grade(NOTE, 0), message))
            continue
        severity = 3 if level == "fail" else 2
        out.append(
            _finding(
                f"check_{topic}",
                str(topic),
                Grade(IMPROVE, severity),
                message,
                Advice(lever),
                head=_check_head(message),
            )
        )
    return out[:3]


SENTENCE = re.compile(r"(?<=[^\d\s])\.\s+(?=[A-Z(])")


def _check_head(message: str) -> str:
    """A check's words as a summary says them: its first sentence, and of a check said in one
    sentence its first part, the rest left to its row."""
    first = SENTENCE.split(message, maxsplit=1)
    if len(first) > 1:
        return first[0]
    return message.rsplit(", ", 1)[0] if ", " in message else message
