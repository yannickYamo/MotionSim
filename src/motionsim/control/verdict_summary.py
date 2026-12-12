"""The summary: one or two sentences made from the first good finding and the first to
improve, each said in its clause (`head`), with what an edit did where it made things worse."""

from __future__ import annotations

from motionsim.control.verdict_finding import GOOD, IMPROVE

# Which good finding a summary opens with, by test: the one the test was run to see.
LEADS = {
    "torque_step": ("step",),
    "speed_step": ("step",),
    "start": ("step",),
    "load_step": ("step",),
    "stall": ("thermal",),
    "motion": ("motion",),
    "trip": ("trip",),
}


def _sentence(text: str) -> str:
    text = text.strip().rstrip(".")
    return text[:1].upper() + text[1:] + "."


# A run's check and a finding of the verdict on the same figure: the summary names one of them.
ALIKE = {"temperature": "thermal"}


def _same_topic(a: dict, b: dict) -> bool:
    return ALIKE.get(a["topic"], a["topic"]) == ALIKE.get(b["topic"], b["topic"])


def _head(f: dict) -> str:
    return f.get("head") or f["said"]


def _lead_good(ranked: list[dict], test: str | None) -> dict | None:
    """The good finding a summary opens with: the one the test was run to see, else the first,
    a limit held or an edit only where there is nothing else."""
    goods = [f for f in ranked if f["tag"] == GOOD and f["id"] != "edit"]
    for topic in LEADS.get(str(test), ()):
        found = next((f for f in goods if f["topic"] == topic), None)
        if found:
            return found
    return next((f for f in goods if not f["id"].startswith("limited_")), goods[0] if goods else None)


def _edit_words(edit: dict) -> str:
    head = edit["said"].split(":")[0]
    return f"the edit ({head.split('(', 1)[1].removesuffix(')')})" if "(" in head else "the change"


def _than(change: dict) -> str:
    return "as tuned" if change["against"] == "tuned" else "the run before"


def summary(ranked: list[dict], moved: list[dict] | None = None, test: str | None = None) -> str:
    """One or two sentences from the first good and the first to improve, each in a clause of
    its own (`head`), not the rows' words again; where an edit made the scheme worse than as
    tuned, the second says so with the figure it hurt most. A finding that needs a change (an
    unstable loop, a test that did not get there, a failed check) opens it, and nothing is then
    called good."""
    improve = next((f for f in ranked if f["tag"] == IMPROVE and f["id"] != "edit"), None)
    edit = next((f for f in ranked if f["id"] == "edit"), None)
    if improve is not None and improve["severity"] >= 3:
        how = f"; {improve['expect']}" if improve.get("expect") else ""
        first = _sentence(f"Needs a change: {_head(improve)}{how}")
        worst = next((c for c in moved or [] if c["better"] is False), None)
        then = next(
            (
                f
                for f in ranked
                if f["tag"] == IMPROVE and f is not improve and f["id"] != "edit" and not _same_topic(f, improve)
            ),
            None,
        )
        if edit is not None and edit["tag"] == IMPROVE:
            # Two short sentences, never one that runs on: what undoes it, then what it moved.
            second = _sentence(f"It came with {_edit_words(edit)}: {edit['expect']}")
            if worst:
                second += " " + _sentence(f"Against {_than(worst)}, {worst['label']} {worst['said']}")
        else:
            second = _sentence(f"Then: {_head(then)}") if then is not None else ""
        return f"{first} {second}".strip()
    good = _lead_good(ranked, test)
    first = _sentence(f"Good: {_head(good)}") if good else ""
    worst = next((c for c in moved or [] if c["better"] is False), None)
    if edit is not None and edit["tag"] == IMPROVE and worst is not None:
        how = improve["expect"] if improve and improve.get("expect") else edit["expect"]
        second = _sentence(
            f"To improve: {_edit_words(edit)} is worse than {_than(worst)}, {worst['label']} {worst['said']}; {how}"
        )
    elif improve is not None:
        how = f"; {improve['expect']}" if improve.get("expect") else ""
        second = _sentence(f"To improve: {_head(improve)}{how}")
    elif edit is not None:
        second = _sentence(f"Your edit, {edit['said']}")
    else:
        second = "Nothing here asks for a change."
    return f"{first} {second}".strip()
