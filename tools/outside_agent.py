"""An outside agent with no model: a plain MCP client, scripted, that goes from an application's
name to a verified Design Pack through MotionSim's MCP server alone. It imports nothing of
MotionSim; what it knows of it is what the server lists and answers.

    python tools/outside_agent.py http://127.0.0.1:4310/mcp <access code> joint
    python tools/outside_agent.py http://127.0.0.1:4310/mcp <access code> power_station

The walk: list the applications; choose one; run the design and read its answer (a drive: its
part chosen and its results; a unit: its answer); its board requirements; its bench plan and
the bench script; build its pack; verify the pack. Each call is written to the transcript with what it answered, in a line.
"""

from __future__ import annotations

import asyncio
import json
import sys

from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client


class Refused(Exception):
    """A tool answered with an error."""


async def _call(client, transcript: list[dict], tool: str, args: dict | None = None) -> dict:
    result = await client.call_tool(tool, args or {})
    text = "".join(getattr(c, "text", "") for c in result.content)
    body = json.loads(text[text.index("{") :]) if "{" in text else {"text": text}
    said = json.dumps(body)[:200] if result.is_error or tool not in SAID else SAID[tool](body)
    transcript.append({"tool": tool, "args": args or {}, "error": bool(result.is_error), "said": said})
    if result.is_error:
        raise Refused(f"{tool}: {body}")
    return body


def _part(body: dict) -> str:
    part = body.get("parts", [{}])[0]
    return f"{part.get('id')} {part.get('level')}, {part.get('loss_W')} W"


# What each call answered, in a line.
SAID = {
    "list_applications": lambda b: ", ".join(a["id"] for a in b.get("catalogue", [])),
    "get_unit_answer": lambda b: f"{b['outcome']}: {b['said']}",
    "get_results": _part,
    "board_requirements": lambda b: ", ".join(s["id"] for s in b.get("stages", [])),
    "plan_bench": lambda b: b["lead"],
    "get_bench_script": lambda b: f"{b['name']}: {len(b['text'].splitlines())} lines",
    "build_pack": lambda b: f"{b['name']}: {len(b['files'])} files, the design {b['outcome']}",
    "verify_pack": lambda b: f"{b['level']}: " + "; ".join(f"{c['check']} {c['level']}" for c in b["checks"]),
}


async def _walk(client, application: str, transcript: list[dict]) -> dict:
    listed = await _call(client, transcript, "list_applications")
    chosen = next(a for a in listed["catalogue"] if a["id"] == application)
    if chosen["of"] == "drive":
        await _call(client, transcript, "choose_part", {"part": chosen["part"]})
        await _call(client, transcript, "get_results")
        await _call(client, transcript, "board_requirements")
        await _call(client, transcript, "plan_bench")
        await _call(client, transcript, "get_bench_script")
        built = await _call(client, transcript, "build_pack")
    else:
        unit = {"application": chosen["id"]}
        await _call(client, transcript, "get_unit_answer", {"unit": unit})
        await _call(client, transcript, "board_requirements", {"unit": unit})
        await _call(client, transcript, "plan_bench", {"unit": unit})
        await _call(client, transcript, "get_bench_script", {"unit": unit})
        built = await _call(client, transcript, "build_pack", {"application": chosen["id"]})
    verified = await _call(client, transcript, "verify_pack", {"name": built["name"]})
    schema = json.loads((await client.read_resource("motionsim://schema/pack-verified")).contents[0].text)
    missing = [k for k in schema["required"] if k not in verified]
    transcript.append({"resource": "motionsim://schema/pack-verified", "said": f"required keys missing: {missing}"})
    return {"built": built, "verified": verified, "schema_holds": not missing}


def walk(url: str, code: str, application: str) -> tuple[dict, list[dict]]:
    """The walk from an application to its verified pack: what it ended with, and the transcript."""
    transcript: list[dict] = []

    async def go() -> dict:
        http = create_mcp_http_client(headers={"Authorization": f"Bearer {code}"})
        async with Client(streamable_http_client(url, http_client=http), mode="legacy") as client:
            return await _walk(client, application, transcript)

    return asyncio.run(go()), transcript


if __name__ == "__main__":
    ended, said = walk(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "joint")
    for line in said:
        print(json.dumps(line, ensure_ascii=False))
    raise SystemExit(0 if ended["verified"]["level"] == "pass" else 3)
