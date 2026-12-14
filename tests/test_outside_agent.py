"""An outside agent with no model (tools/outside_agent.py, a plain scripted MCP client) goes from
an application's name to a verified Design Pack through the MCP server alone: a drive and a
unit, each in its own app, the script importing nothing of MotionSim."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("fastapi", reason="the ASGI app needs the app extra")
pytest.importorskip("uvicorn", reason="the ASGI app needs the app extra")
pytest.importorskip("mcp", reason="the agent's server needs the app extra")

from test_app_http import served as running

from motionsim.app import access

SCRIPT = Path(__file__).parent.parent / "tools" / "outside_agent.py"


def _script():
    spec = importlib.util.spec_from_file_location("outside_agent", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_outside_agent_imports_nothing_of_motionsim() -> None:
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert names and not [n for n in names if n.split(".")[0] == "motionsim"]


@pytest.mark.parametrize(
    ("application", "walked"),
    [
        ("joint", ["list_applications", "choose_part", "get_results", "board_requirements", "plan_bench",
                   "get_bench_script", "build_pack", "verify_pack"]),
        ("power_station", ["list_applications", "get_unit_answer", "board_requirements", "plan_bench",
                           "get_bench_script", "build_pack", "verify_pack"]),
    ],
)  # fmt: skip
def test_an_application_becomes_a_verified_pack_through_mcp_alone(tmp_path, monkeypatch, application, walked) -> None:
    monkeypatch.setenv("MOTIONSIM_HOME", str(tmp_path / "home"))
    with running(tmp_path) as app:
        ended, transcript = _script().walk(f"http://127.0.0.1:{app.port}/mcp", access.code(), application)
    calls = [t["tool"] for t in transcript if "tool" in t]
    assert calls == walked and not any(t.get("error") for t in transcript)
    assert ended["built"]["application"] == application and ended["built"]["outcome"].startswith("passes")
    assert {"DATASHEET.md", "provenance.json", "bench/BENCH.md", "bench/bench_run.py"} <= set(ended["built"]["files"])
    checks = {c["check"]: c["level"] for c in ended["verified"]["checks"]}
    assert ended["verified"]["level"] == ("incomplete" if "not run" in checks.values() else "pass")
    assert checks["manifest"] == "pass" and checks["solved again"] == "pass"
    assert checks["bench plan again"] == "pass"
    assert set(checks.values()) <= {"pass", "not run"} and ended["schema_holds"]
