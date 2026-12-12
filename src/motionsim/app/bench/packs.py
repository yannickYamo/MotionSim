"""The Design Pack's tools: the catalogue's applications, a unit's answer, a pack built under
exports/ and a pack verified. None changes the design on the page."""

from __future__ import annotations

import base64
import binascii
from pathlib import Path

from motionsim.app import pagestate
from motionsim.app.bench.core import _round
from motionsim.app.bench.files import FileTools
from motionsim.errors import Refusal


def _stage(s: dict) -> dict:
    return {
        "id": s["id"], "name": s["name"], "part": s["part"], "level": s["level"],
        "loss_W": _round(s.get("loss")), "efficiency": _round(s.get("efficiency")), "tj_peak_C": _round(s.get("tj_peak")),
    }  # fmt: skip


class PackTools(FileTools):
    """What the pack's tools do."""

    def catalogue(self) -> list[dict]:
        from motionsim.designpack import catalogue

        return catalogue()

    def get_unit_answer(self, unit: dict | None = None) -> dict:
        """A battery power unit's answer (POST /api/unit): {} or left out, the usual unit; with
        "application", that product's usual unit under the figures given."""
        a = self.call("/api/unit", unit or {})
        return {
            "outcome": a["outcome"], "level": a["level"], "said": a["said"], "first_limit": a.get("first"),
            "figures": {k: _round(v) for k, v in a["figures"].items() if not isinstance(v, list)},
            "stages": [_stage(s) for s in a["stages"]],
            "meets": [{"id": x["id"], "title": x["title"], "level": x["level"], "said": x["said"]}
                      for x in a["interactions"]],
            "assumed": a.get("assumed", []),
        }  # fmt: skip

    def _pack_request(self, application: str | None, unit: dict | None) -> dict:
        if application is not None and unit is not None:
            raise Refusal("give an application or a unit, not both", "leave one out", "unit")
        if application is not None:
            return {"application": application}
        if unit is not None:
            return {"unit": unit}
        from motionsim import design as designs

        _, state, _ = self.design()
        if not state.get("devices"):
            raise Refusal("no part is in the design", "choose_part first, or give an application or a unit", "part")
        design = designs.normalise_setup(pagestate.design_of(state))
        application = state.get("loadPicked") or state.get("loadKind")
        return design | ({"load_kind": application} if isinstance(application, str) and application else {})

    def build_pack(self, application: str | None, unit: dict | None, url_base: str) -> dict:
        """The Design Pack (POST /api/pack), written under exports/: its path, URL and manifest."""
        from motionsim.app import exports

        made = self.call("/api/pack", self._pack_request(application, unit))
        path = exports.written(Path(made["name"]).stem, ".zip", base64.b64decode(made["base64"]))
        out = self._exported(path, f"Exported the Design Pack ({path.name})", url_base)
        m = made["manifest"]
        return out | {
            "name": path.name, "outcome": made["outcome"], "of": m["of"], "application": m["application"],
            "sections": m["sections"], "files": [f["path"] for f in m["files"]],
        }  # fmt: skip

    def verify_pack(self, name: str | None = None, data_base64: str | None = None) -> dict:
        """A pack held to itself (POST /api/pack/verify): one written under exports/ by its name, or given."""
        if name is not None:
            from motionsim.app.shared import exports

            path = exports() / Path(name).name
            if not path.is_file():
                raise Refusal(f"there is no export called {Path(name).name}", "give the name build_pack answered",
                              "name")  # fmt: skip
            data_base64 = base64.b64encode(path.read_bytes()).decode()
        if not data_base64:
            raise Refusal("no pack is given", "give its name from build_pack, or its bytes in base64", "name")
        try:
            base64.b64decode(data_base64, validate=True)
        except (binascii.Error, ValueError):
            raise Refusal("the pack is not base64", "give the zip's bytes in base64", "data_base64") from None
        return self.call("/api/pack/verify", {"base64": data_base64})
