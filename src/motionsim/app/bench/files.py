"""The files the tools write for the user: the report, the scheme drawn, and the scheme as C
code, with its port to a microcontroller."""

from __future__ import annotations

import json
from pathlib import Path

from motionsim.app import pagestate
from motionsim.app.bench.lab import LabTools
from motionsim.errors import Refusal
from motionsim.service import routes


class FileTools(LabTools):
    """What the export tools do."""

    def _exported(self, path: Path, what: str, url_base: str) -> dict:
        entry = self.session.note(what, details={"undo": {"unlink": path.name}, "file": path.name}, undoable=True)
        return {
            "change_id": entry["id"],
            "path": str(path),
            "url": f"{url_base}/api/exports/{path.name}",
            "bytes": path.stat().st_size,
        }

    def export_report(self, fmt: str, url_base: str) -> dict:
        from motionsim import design as designs
        from motionsim.app import exports

        if fmt not in ("pdf", "md"):
            raise Refusal("the report is pdf or md", "give format as one of them", "format")
        _, state, _ = self.design()
        text = designs.markdown(designs.run(pagestate.design_of(state), self.workspace, strict=False))
        body = exports.text_pdf(text, "MotionSim report") if fmt == "pdf" else text.encode()
        path = exports.written("motionsim-report", f".{fmt}", body)
        return self._exported(path, f"Exported the report as {path.name}", url_base)

    def export_scheme(self, fmt: str, url_base: str) -> dict:
        from motionsim.app import exports

        if fmt not in ("svg", "pdf"):
            raise Refusal("the scheme is drawn as svg or pdf", "give format as one of them", "format")
        _, _, lab, presets, tuned = self.lab()
        scheme = self.scheme_now(lab, tuned)
        draw = exports.scheme_svg if fmt == "svg" else exports.scheme_pdf
        path = exports.written(f"scheme-{scheme['id']}", f".{fmt}", draw(scheme, presets["blocks"]))
        return self._exported(path, f"Exported the scheme as {path.name}", url_base)

    def export_c(self, url_base: str) -> dict:
        """The scheme as C code, by the C export's own address (built beside this one)."""
        import base64

        from motionsim.app import exports

        route = c_export_route()
        if route is None:
            raise Refusal("this build has no C export", "update MotionSim", "")
        _, state, _ = self.design()
        _, _, lab, _, tuned = self.lab()
        scheme = self.scheme_now(lab, tuned)
        made = self.call(route, {**pagestate.lab_body(state), "scheme": scheme})
        packed = next((made[k] for k in ("zip", "bundle", "zip_base64") if isinstance(made.get(k), str)), None)
        if packed is None and isinstance(made.get("bundle"), dict):
            packed = made["bundle"].get("base64")
        if packed is not None:
            body, suffix = base64.b64decode(packed), ".zip"
        else:
            body, suffix = json.dumps(made, indent=1).encode(), ".json"
        path = exports.written(f"scheme-{scheme['id']}-c", suffix, body)
        return self._exported(path, f"Exported the scheme as C code ({path.name})", url_base)

    def export_port(self, chip: str, url_base: str) -> dict:
        """The scheme as C with its port to a microcontroller, written by the model the reader
        is set up with (the user's key), compiled where a cross-compiler is at hand."""
        import base64

        from motionsim.app import exports
        from motionsim.service.control.export_port import route

        _, state, _ = self.design()
        _, _, lab, _, tuned = self.lab()
        scheme = self.scheme_now(lab, tuned)
        made = route({**pagestate.lab_body(state), "scheme": scheme, "chip": chip}, self.workspace)
        body = base64.b64decode(made.pop("bundle")["base64"])
        path = exports.written(f"scheme-{scheme['id']}-port", ".zip", body)
        out = self._exported(path, f"Exported the scheme ported to the {made['chip']['name']} ({path.name})", url_base)
        return out | {
            "status": made["status"],
            "chip": {k: made["chip"][k] for k in ("name", "core", "fpu", "curated")},
            "checks": made["checks"],
            "not_checked": made["not_checked"],
        }

    def _board_request(self, unit: dict | None) -> dict:
        """The design as /api/board/requirements takes it: the session's drive, or a unit given."""
        if unit is not None:
            return {"unit": unit}
        from motionsim import design as designs

        _, state, _ = self.design()
        if not state.get("devices"):
            raise Refusal("no part is in the design", "choose_part first, or give a unit", "part")
        setup = designs.normalise_setup(pagestate.design_of(state))
        return designs._base(setup) | {"device": setup["devices"][0]}

    def board_requirements(self, unit: dict | None = None) -> dict:
        """What each stage asks of its board (POST /api/board/requirements). Nothing changes."""
        return self.call("/api/board/requirements", self._board_request(unit))

    def export_board(self, unit: dict | None, url_base: str) -> dict:
        """The board's files zipped (POST /api/board/deliverables), written under exports/."""
        import base64

        from motionsim.app import exports

        made = self.call("/api/board/deliverables", self._board_request(unit))
        path = exports.written(f"board-{made['of']}", ".zip", base64.b64decode(made["bundle"]["base64"]))
        return self._exported(path, f"Exported the {made['of']}'s board files ({path.name})", url_base) | {
            "files": made["files"]
        }

    def check_board(self, name: str, board: dict, stage: str | None = None, unit: dict | None = None) -> dict:
        """A layout judged against one stage's requirements (POST /api/board with them). Nothing changes."""
        needs = self.board_requirements(unit)
        stages = [s for s in needs["stages"] if stage in (None, s["id"]) and (stage or s["kind"] != "front_end")]
        if not stages:
            ids = ", ".join(s["id"] for s in needs["stages"])
            raise Refusal(f"there is no stage {stage}", f"name one of {ids}", "stage")
        answer = self.call("/api/board", {"name": name, **board, "requirements": stages[0]})
        return {"taken": answer["taken"], "figures": answer["figures"], "judged": answer["judged"]}


def c_export_route() -> str | None:
    """The C export's address, where the build has one (it is added beside this module)."""
    found = [r for r in routes.ROUTES if r.startswith("/api/control/") and ("codegen" in r or "export" in r)]
    return found[0] if found else None
