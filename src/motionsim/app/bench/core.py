"""What every tool group works on: one workspace, one store and the shared session, read and
written as the page reads and writes them, and a change taken back."""

from __future__ import annotations

import contextlib
import copy
import math
import threading
import time
from pathlib import Path
from typing import Any

from motionsim.app import pagestate
from motionsim.app.session import Called, Session
from motionsim.app.store import NotKept, Store
from motionsim.errors import Refusal
from motionsim.service import routes
from motionsim.service.presets import setup as setup_of
from motionsim.service.workspace import Workspace


def _iso(at: float | None) -> str | None:
    return None if at is None else time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(at))


def _round(v: Any, digits: int = 4) -> Any:
    if isinstance(v, float) and math.isfinite(v):
        return float(f"{v:.{digits}g}")
    return v


def _slug(name: str) -> str:
    import re

    out = re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip()).strip("-.")[:64]
    return out if out and out[0].isalnum() else f"run-{out}"[:64]


def _as_number(value: Any) -> Any:
    """A number written as text (a model may send one so) read as the number; anything else as it is."""
    if isinstance(value, str):
        try:
            number = float(value.strip().replace("\u2212", "-"))
        except ValueError:
            return value
        return int(number) if number.is_integer() and "." not in value and "e" not in value.lower() else number
    return value


def _checks(items: list[dict] | None) -> list[dict]:
    return [{"level": x.get("level"), "topic": x.get("topic"), "message": x.get("message")} for x in items or []]


class Shared:
    """One workspace, one store and the shared session: what each tool group stands on."""

    def __init__(self, workspace: Workspace, store: Store, session: Session) -> None:
        self.workspace = workspace
        self.store = store
        self.session = session
        self.running = threading.Lock()  # one run or sweep at a time
        self.last_run: dict | None = None  # the agent's last run, whole, with its time
        self.url_base = "http://localhost:4310"  # as the agent last asked for this machine
        self.source = "agent"  # what its writes are logged as: "chat" for the page's own chat

    # -- the engine ---------------------------------------------------------------------------

    def call(self, route: str, data: dict) -> dict:
        status, body = routes.dispatch(route, data, self.workspace)
        if status == 422:
            raise Refusal(body.get("refused", "refused"), body.get("fix", ""), body.get("field", ""))
        if status != 200:
            raise RuntimeError(body.get("error") or f"the engine answered {status}")
        return body

    def setup(self) -> dict:
        return setup_of(self.workspace)

    # -- the session --------------------------------------------------------------------------

    def read(self) -> tuple[int, dict]:
        now = self.session.current()
        return now["version"], now["doc"]

    def design(self) -> tuple[int, dict, dict]:
        version, doc = self.read()
        state = doc.get("design")
        if not state:
            raise Refusal(
                "nothing is set up yet: the design has no part",
                "choose a part first: list_parts, then choose_part",
                "part",
            )
        state = copy.deepcopy(state)
        pagestate.parts_held(state)  # parts on the page and none ticked: the agent works on it mended
        return version, state, doc

    def write(self, part: str, value: Any, base: int, what: str, labels: dict | None = None) -> dict:
        if part == "design" and isinstance(value, dict):
            value = pagestate.content(value)
        out = self.session.write({part: value}, base, self.source, Called(what), labels=labels or {})
        entry = out["change"]
        return {
            "change_id": entry["id"] if entry else None,
            "what": entry["what"] if entry else "nothing changed: it was so already",
            "version": out["version"],
        }

    # -- undo ---------------------------------------------------------------------------------

    def undo(self, change_id: str) -> dict:
        from motionsim.app.shared import exports

        entry = self.session.entry(change_id)
        action = (entry.get("details") or {}).get("undo")
        if entry.get("kind") == "action":
            if entry.get("undone"):
                raise Refusal("that was undone already", "nothing more to do", "change_id")
            if not action:
                raise Refusal(
                    "that changed nothing that can be put back (a run or a sweep)", "nothing to undo", "change_id"
                )
            if "delete" in action:
                with contextlib.suppress(NotKept):
                    self.store.delete(*action["delete"])
            if "unlink" in action:
                with contextlib.suppress(OSError):
                    (exports() / Path(action["unlink"]).name).unlink()
            self.session.mark_undone(change_id)
            return {"undone": change_id, "what": f"Undid: {entry['what']}"}
        out = self.session.undo(change_id)
        return {
            "undone": change_id,
            "change_id": out["change"]["id"],
            "what": out["change"]["what"],
            "version": out["version"],
        }
