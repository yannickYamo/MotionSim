"""The coding agent's way in: an MCP server inside the app, at /mcp, over streamable HTTP.

Every tool works on the one shared session (`motionsim.app.session`): what the agent reads is
what the page shows, and what it writes the page shows at once, said in a notice with Undo.
A write goes through the checks the page's own requests go through (the engine refuses what
cannot be worked out, by the figure at fault); a refusal comes back as a tool error with the
reason, the fix and the field. Every write is logged with the source "agent", and undone with
`undo`.

The request must carry the install's access code as a bearer token (`AgentGate`), and come to
this machine by its own name (the app's Host and Origin checks hold for /mcp as for the rest).
No tool says the reader's API key or the access code.

What each tool does is in `motionsim.app.bench`, by tool group; this module is the server:
the tools as the protocol lists them, the guides and prompts, and the gate in front.
"""

from __future__ import annotations

import contextlib
import json
import logging
import sys
import time
from collections import deque
from importlib.util import find_spec
from pathlib import Path
from typing import Any

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from motionsim import __version__
from motionsim.app import access
from motionsim.app.bench import Bench
from motionsim.app.bench.files import c_export_route
from motionsim.app.store import NotKept
from motionsim.errors import Refusal

try:  # the app extra brings it; without it /mcp says so, and the rest of the app runs
    from mcp.server.mcpserver import Context
except ImportError:  # pragma: no cover - the app extra holds it
    Context = None  # type: ignore[assignment,misc]

log = logging.getLogger("motionsim")

PATH = "/mcp"
MOST_CALLS = 240  # requests to /mcp a minute

__all__ = ["PATH", "AgentGate", "Bench", "build", "mounted"]


# -- the MCP server --------------------------------------------------------------------------------

INSTRUCTIONS = (
    "MotionSim compares power transistors against a motor and its load: losses, junction temperatures, "
    "checks; and simulates the drive's control loop in its control lab. These tools work on the session the "
    "user's page shows: read it first (get_session), and every change you make appears on the page at once "
    "with Undo, and in its activity log. Figures are SI unless a name says otherwise (f_khz in kHz). "
    "A refusal comes back as an error with refused, fix and field: change that field as fix says."
)

PROMPTS = {
    "review_drive_design": (
        "Review my drive design",
        "Review the drive design open in MotionSim. Call get_session, then get_results. Say whether the part "
        "suits the motor and load, which checks and cautions matter and why, where the margin is thinnest "
        "(junction temperature against its limit, voltage against the rating), and two or three concrete changes "
        "(set_design fields) that would improve it, with the figures you expect to move. Do not change anything "
        "unless I ask.",
    ),
    "tune_for_phase_margin": (
        "Tune the current loop for more phase margin",
        "In MotionSim's control lab, raise the phase margin of the current loop of the scheme in use. Call get_lab "
        "to read the margins (loops.current_q) and the regulator's parameters, then change one parameter at a time "
        "with set_param (each answer gives the new margins), aiming for at least 60 degrees without giving up more "
        "than a third of the bandwidth. Then run_test and check the verdict's findings. Report each step with its "
        "margin; undo(change_id) any step that made things worse.",
    ),
    "lowest_loss_scheme": (
        "Find the lowest-loss scheme for this design",
        "Find the control scheme with the lowest losses for the design open in MotionSim. Call list_schemes, then "
        "for each scheme that takes the current test: set_scheme, run_test, and note losses_W and the verdict. "
        "Compare them in a table (scheme, total loss W, junction swing K, level), then set_scheme to the best that "
        "passes and say why it wins and what it costs.",
    ),
}


def _guide(name: str) -> str:
    root = Path(__file__).resolve().parents[1]
    if name == "agent":
        return (root / "AGENT_GUIDE.md").read_text(encoding="utf-8")
    # A clone has the guides beside the package; the container has them where its image put them.
    for where in (root.parents[1] / "docs" / f"{name}.md", Path(sys.prefix) / "share/motionsim/docs" / f"{name}.md"):
        if where.is_file():
            return where.read_text(encoding="utf-8")
    return f"The {name} guide is at https://github.com/yannickYamo/MotionSim/blob/main/docs/{name}.md"


def build(bench: Bench):
    """The MCP server over a bench: its tools, resources and prompts."""
    import anyio
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError

    server = MCPServer(
        name="motionsim", title="MotionSim", version=__version__, instructions=INSTRUCTIONS, log_level="WARNING"
    )

    async def done(work, *args):
        try:
            return await anyio.to_thread.run_sync(work, *args)
        except Refusal as refused:
            raise ToolError(
                json.dumps({"refused": refused.reason, "fix": refused.fix, "field": refused.field})
            ) from None
        except NotKept as gone:
            raise ToolError(
                json.dumps({"refused": f"nothing is kept as {gone}", "fix": "list_kept shows what is", "field": ""})
            ) from None

    def progress_of(ctx: Context):
        def told(p: float) -> None:
            with contextlib.suppress(Exception):
                anyio.from_thread.run(ctx.report_progress, p, None, "running")

        return told

    _reads(server, done, bench)
    _design_writes(server, done, bench)
    _lab_writes(server, done, progress_of, bench)
    _code_runs(server, done, bench)
    _other_writes(server, done, bench)
    _guides(server)
    return server


def _reads(server, done, bench: Bench) -> None:
    """The tools that read."""
    read_only = {"readOnlyHint": True, "openWorldHint": False}

    @server.tool(annotations=read_only)
    async def get_session() -> dict:
        """The design (parts, motor, supply and design point, cooling, load) and the control lab (scheme, test,
        last run) as the user's page holds them now, with the latest changes and their change ids."""
        return await done(bench.get_session)

    @server.tool(annotations=read_only)
    async def get_results() -> dict:
        """The current design worked out: per part its level (ok, caution, undecided, fail), losses in W,
        junction temperatures in °C, checks and cautions; and the motion followed through the duty."""
        return await done(bench.get_results)

    @server.tool(annotations=read_only)
    async def list_parts() -> dict:
        """The power transistors this install holds (made-up ones and the user's own), by id."""
        return await done(bench.list_parts)

    @server.tool(annotations=read_only)
    async def list_applications() -> dict:
        """The catalogue: every product a Design Pack is made for (catalogue: a drive with its made-up part, or a
        battery power unit), and the applications (loads with their duty) offered for the current motor, sized to
        its design point, once a part is chosen."""
        return await done(bench.list_applications)

    @server.tool(annotations=read_only)
    async def list_schemes() -> dict:
        """The control schemes the lab offers for this design, the recommended one and why, and the tests each takes."""
        return await done(bench.list_schemes)

    @server.tool(annotations=read_only)
    async def get_lab() -> dict:
        """The control lab: the scheme and its blocks' parameters, edits against the scheme as tuned, the test
        and its figures, the fidelity, the loops' margins, and the last run with its verdict's findings."""
        return await done(bench.get_lab)

    @server.tool(annotations=read_only)
    async def get_run_series(
        wires: list[str] | None = None, t0: float | None = None, t1: float | None = None, max_points: int = 200
    ) -> dict:
        """Traces of the last run, decimated to max_points (at most 2000) between t0 and t1 in seconds.
        With no wires, the list of wires the run has."""
        return await done(bench.get_run_series, wires, t0, t1, max_points)

    @server.tool(annotations=read_only)
    async def list_kept() -> dict:
        """The runs and schemes kept in this install's store."""
        return await done(bench.list_kept)

    @server.tool(annotations=read_only)
    async def list_explorations() -> dict:
        """The lab's explorations: sweeps of one setting across values, each by id."""
        return await done(bench.list_explorations)

    @server.tool(annotations=read_only)
    async def get_exploration(exploration: str) -> dict:
        """One exploration in full: what it varies, over which values, what it reads."""
        return await done(bench.get_exploration, exploration)


def _design_writes(server, done, bench: Bench) -> None:
    """The tools that write the design."""
    write = {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}

    @server.tool(annotations=write)
    async def choose_part(part: str, role: str = "design") -> dict:
        """Put a part (id from list_parts) in the design. role 'design' (the default) makes it the part the design
        starts from: the motor, supply and point the user has not typed follow it. 'compare' sets it beside."""
        return await done(bench.choose_part, part, role)

    @server.tool(annotations=write)
    async def set_design(fields: dict[str, Any]) -> dict:
        """Set figures of the design, e.g. {"v_dc": 60, "rpm": 3000, "torque": 1.2, "f_khz": 20}. Names: v_dc (V),
        rpm, torque (N·m), f_khz (kHz) or f_sw (Hz), pwm, t_sink and t_ambient (°C), parallel, cooling
        (held|heatsink|none|board), rth_sink, rth_ja (K/W), board_area (cm²), v_drive (V), rg_on, rg_off (Ω),
        t_dead_ns, l_loop_nh, edge_limit, supply (one-way|battery), kind (motor kind), motor.<figure>,
        load.<figure>, sink.<figure>, start.<figure>, segments (list of {duration, speed_start, speed_end}),
        application (id from list_applications). Refused, with the field, where the engine cannot work it out."""
        return await done(bench.set_design, fields)


def _lab_writes(server, done, progress_of, bench: Bench) -> None:
    """The tools that write the lab and run it."""
    write = {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}

    @server.tool(annotations=write)
    async def set_scheme(scheme: str) -> dict:
        """Use another control scheme in the lab (id from list_schemes), as tuned for this design."""
        return await done(bench.set_scheme, scheme)

    @server.tool(annotations=write)
    async def set_param(block: str, param: str, value: float | int | str | bool) -> dict:
        """Change one parameter of one block of the lab's scheme (names from get_lab). Returns the loops' new margins."""
        return await done(bench.set_param, block, param, value)

    @server.tool(annotations=write)
    async def revert_to_tuned() -> dict:
        """Put the lab's scheme back as it was tuned for this design: every edit dropped."""
        return await done(bench.revert_to_tuned)

    @server.tool(annotations=write)
    async def set_test(kind: str, figures: dict[str, Any] | None = None) -> dict:
        """Choose the lab's test (hold, torque_step, speed_step, start, load_step, stall: those the scheme takes)
        and set its figures by name (from get_lab); a figure given as null goes back to the engine's own."""
        return await done(bench.set_test, kind, figures)

    @server.tool(annotations=write)
    async def run_test(ctx: Context) -> dict:
        """Run the lab's test on the scheme as it stands. Returns the level, the verdict and its findings, losses
        in W and the junction swing; the page shows the run. Reports progress while it runs."""
        return await done(bench.run_test, progress_of(ctx))

    @server.tool(annotations=write)
    async def run_exploration(exploration: str, ctx: Context) -> dict:
        """Run one of the lab's explorations (a sweep) and summarise each variant."""
        return await done(bench.run_exploration, exploration, progress_of(ctx))


def _code_runs(server, done, bench: Bench) -> None:
    """The tools that run C against the twin: the user's own, on the target, as firmware."""

    @server.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
    async def run_own_c(files: dict[str, str]) -> dict:
        """Run your own control law in C closed loop on the lab's test, beside the lab's own control: files is
        {name: text} of .c and .h files keeping the interface export_c gives (motionsim_ctrl.h is added where
        left out). Both runs are judged alike; returns both levels and verdicts and the first difference
        {wire, t, ours, theirs, share of full scale}, or null where they agree. The session is not changed."""
        return await done(bench.run_own_c, files)

    @server.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
    async def run_unit_own_c(
        stage: str, files: dict[str, str], unit: dict[str, Any] | None = None, run: str = "stage"
    ) -> dict:
        """Run your own C for one stage of a battery power unit (stage: bus, inverter, aux or charger) closed loop
        beside ours: files is {name: text} keeping that stage's interface as the unit's export_c gives it (its header
        is added where left out); unit is the unit's request (left out: the usual unit); run is "stage" (the stage's
        own run) or "together" (every stage at once on the one bus). Returns both runs' figures and the first
        difference {figure, t, ours, theirs, share of full scale}, or null where they agree."""
        return await done(bench.run_unit_own_c, stage, files, unit, run)

    @server.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
    async def run_pil(files: dict[str, str] | None = None) -> dict:
        """Processor in the loop: the scheme's exported C (or yours, files {name: text}) on the emulated target,
        stepped across the link through the lab's test beside the lab's own control. Returns both levels and
        verdicts, the first difference {wire, t, ours, theirs, share of full scale} or null where they agree, and
        what a step took on the target (median and worst in µs, and as a share of the sampling period). The
        session is not changed."""
        return await done(bench.run_pil, files)

    @server.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
    async def run_firmware_faults() -> dict:
        """The scheme's firmware (a fixed template for a G4-class Cortex-M4F MCU, its application layer
        compiled here with a shim for the chip) run against the twin: with no fault beside the lab's own run
        (the first difference, or null), then each fault of its table injected (an open switch, an encoder
        loss, an overcurrent, braking into a full pack, a load step). Returns each fault's safe state, its
        limit and whether it was reached and when, and the trip levels with their sources. The session is
        not changed."""
        return await done(bench.run_firmware_faults)

    @server.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
    async def plan_bench(equipment: dict[str, Any] | None = None, unit: dict[str, Any] | None = None) -> dict:
        """The bench in the twin for the session's design (or the unit given, as /api/unit takes it): the
        equipment proposed from the design ({id, kind, figures in SI}), the tests in order (double pulse, PWM
        test, current loop, no load, locked rotor, load step, efficiency map, thermal run; a unit's per stage
        and together) each with its set-up, firmware mode, stops, envelope and its trace's ideal and scope
        peaks, and every failure the twin finds on that bench with its figure and its fix ("set": the figure
        that clears it). A test the twin could not simulate carries "untwinned", the reason: it neither passes
        nor fails. equipment is {item: {figure: value}} in SI, the user's own. The session is not changed."""
        return await done(bench.plan_bench, equipment, unit)

    @server.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
    async def get_bench_script(equipment: dict[str, Any] | None = None, unit: dict[str, Any] | None = None) -> dict:
        """The bench run as one Python script over SCPI (raw sockets, port 5025): the plan's tests in order,
        each source set with its current protection, the stops read between steps and the run ended with
        every output off where one is passed. Returns {name, text, fails}; run it with --dry-run first."""
        return await done(bench.get_bench_script, equipment, unit)


def _other_writes(server, done, bench: Bench) -> None:
    """What is kept and exported, and undo."""
    write = {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}

    @server.tool(annotations=write)
    async def keep_run(name: str) -> dict:
        """Keep the last run in the store under a name, beside the user's kept runs."""
        return await done(bench.keep_run, name)

    @server.tool(annotations=write)
    async def export_report(format: str = "pdf") -> dict:
        """Write the design's report as pdf (plain text pages) or md; returns its path and a URL the page serves."""
        return await done(bench.export_report, format, bench.url_base)

    @server.tool(annotations=write)
    async def export_scheme(format: str = "svg") -> dict:
        """Draw the lab's scheme as svg or pdf; returns its path and a URL the page serves."""
        return await done(bench.export_scheme, format, bench.url_base)

    if find_spec("motionsim.control.codegen") is not None and c_export_route() is not None:

        @server.tool(annotations=write)
        async def export_c() -> dict:
            """Export the lab's scheme as C code for a controller; returns its path and URL."""
            return await done(bench.export_c, bench.url_base)

        @server.tool(annotations={**write, "openWorldHint": True})
        async def export_port(chip: str) -> dict:
            """Export the lab's scheme as C with its port to a microcontroller (a chip from the curated list:
            STM32G4, STM32F4, C2000 F28004x, C2000 F2837x, MCX A, MCX N, i.MX RT1170, dsPIC33CK, SAM E70,
            RA6T2, ESP32-S3, RP2350; or any part number, profiled by the model and marked
            unverified). The port is written by the language model set up for the datasheet reader, with
            the user's key (a paid call); the law must pass its replay first. Returns the zip's path and URL,
            what was checked (compiled? size, warnings) and what was not (never run on hardware)."""
            return await done(bench.export_port, chip, bench.url_base)

    _board_tools(server, done, bench)
    _pack_tools(server, done, bench)

    @server.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True})
    async def undo(change_id: str) -> dict:
        """Take back one change (its change_id from a write's answer or get_session's recent_activity). Refused
        where a figure it set was changed again since."""
        return await done(bench.undo, change_id)


def _board_tools(server, done, bench: Bench) -> None:
    """What the design asks of its board, the files for it, and a layout checked against it."""
    read_only = {"readOnlyHint": True, "openWorldHint": False}

    @server.tool(annotations=read_only)
    async def board_requirements(unit: dict[str, Any] | None = None) -> dict:
        """What each stage asks of its board, each figure with its source: power loop (nH), gate loop and gate
        resistors, decoupling (µF, nH), copper widths and weight, thermal vias, creepage and clearance (IEC 60664-1),
        current sensing, the MCU pins of the firmware template. For the session's drive, or a unit's request (unit;
        {} for the usual unit)."""
        return await done(bench.board_requirements, unit)

    @server.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False})
    async def export_board(unit: dict[str, Any] | None = None) -> dict:
        """The board's files zipped: the requirements as JSON with its schema and as markdown, a KiCad sheet with
        net classes and rules per stage, an atopile module, a prompt for a board agent. Returns its path and URL."""
        return await done(bench.export_board, unit, bench.url_base)

    @server.tool(annotations=read_only)
    async def check_board(
        name: str,
        text: str | None = None,
        data_base64: str | None = None,
        stage: str | None = None,
        unit: dict[str, Any] | None = None,
    ) -> dict:
        """A layout (a .kicad_pcb or IPC-2581 file: its name, and its text or base64) judged against one stage's
        requirements (stage: its id from board_requirements; left out, the first with a leg). Each requirement has
        a level (ok, caution, fail, undecided), the board's figure against the limit, and the fix in words."""
        board = {"text": text} if text is not None else {"data_base64": data_base64}
        return await done(bench.check_board, name, board, stage, unit)


def _pack_tools(server, done, bench: Bench) -> None:
    """A unit's answer, and the Design Pack built and verified."""
    read_only = {"readOnlyHint": True, "openWorldHint": False}

    @server.tool(annotations=read_only)
    async def get_unit_answer(unit: dict[str, Any] | None = None) -> dict:
        """A battery power unit worked out (unit: its request; {} or left out, the usual unit; {"application": id}
        for a product of the catalogue): the outcome, the key figures, each stage's part, level, loss and hottest
        junction, and where the stages meet. Nothing changes."""
        return await done(bench.get_unit_answer, unit)

    @server.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False})
    async def build_pack(application: str | None = None, unit: dict[str, Any] | None = None) -> dict:
        """The Design Pack, one zip for the whole product: the datasheet at its duty with min/typ/max over its
        corners, the parts with their reasons, the magnetics, the C and firmware with their replay, the board's
        requirements and KiCad sheets, the bench plan, provenance and a manifest of SHA-256. For an application of
        list_applications' catalogue, a unit's request, or (both left out) the session's drive. Returns its name,
        path and URL, the outcome and the files."""
        return await done(bench.build_pack, application, unit, bench.url_base)

    @server.tool(annotations=read_only)
    async def verify_pack(name: str | None = None, data_base64: str | None = None) -> dict:
        """A Design Pack held to itself, as a reviewer would: its manifest's hashes, the design solved again from its
        inputs (levels equal, key figures within the stated tolerances), its C replayed, KiCad's ERC on its sheets.
        name: as build_pack answered it; or the zip in base64. Each check is pass, fail or not run, with why.
        The pack's level is pass, fail, or incomplete where nothing failed and a check did not run: said names them."""
        return await done(bench.verify_pack, name, data_base64)


def _schemas(server) -> None:
    """The JSON schemas a pack and the board's files are read by, each as a resource."""
    from motionsim.designpack.schemas import every

    def resource_of(key: str, schema: dict) -> None:
        def made() -> str:
            return json.dumps(schema, indent=1)

        made.__name__ = f"schema_{key.replace('-', '_')}"
        server.resource(
            f"motionsim://schema/{key}",
            name=made.__name__,
            title=schema.get("title", key),
            mime_type="application/json",
        )(made)

    for key, schema in every().items():
        resource_of(key, schema)


def _guides(server) -> None:
    """The guides and the schemas as resources, and the prompts."""
    _schemas(server)

    @server.resource(
        "motionsim://guide/user", name="user_guide", title="MotionSim user guide", mime_type="text/markdown"
    )
    def user_guide() -> str:
        return _guide("GUIDE")

    @server.resource(
        "motionsim://guide/agent", name="agent_guide", title="MotionSim agent guide", mime_type="text/markdown"
    )
    def agent_guide() -> str:
        return _guide("agent")

    def prompt_of(key: str):
        title, text = PROMPTS[key]

        def made() -> str:
            return text

        made.__name__ = key
        server.prompt(name=key, title=title, description=title)(made)

    for key in PROMPTS:
        prompt_of(key)


class AgentGate:
    """/mcp: answered only for a request that carries the access code; every other address is
    passed on. A request without the code is 401, with the code wrong is 401 too (nothing says
    which); too many in a minute is 429."""

    def __init__(self, app: ASGIApp, handler: ASGIApp | None, bench: Bench | None = None) -> None:
        self.app = app
        self.handler = handler
        self.bench = bench
        self.calls: deque[float] = deque()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] not in (PATH, PATH + "/"):
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        if not access.admitted(headers.get("authorization")):
            return await _plain(
                send,
                401,
                {
                    "error": "the access code is missing or wrong",
                    "fix": "send it as Authorization: Bearer <code>; the page's Settings shows it",
                },
                {"WWW-Authenticate": 'Bearer realm="motionsim"'},
            )
        now = time.monotonic()
        while self.calls and now - self.calls[0] > 60:
            self.calls.popleft()
        if len(self.calls) >= MOST_CALLS:
            return await _plain(
                send,
                429,
                {"error": f"more than {MOST_CALLS} requests in a minute", "fix": "wait a moment"},
                {"Retry-After": "10"},
            )
        self.calls.append(now)
        if self.bench is not None and headers.get("host"):
            self.bench.url_base = f"http://{headers['host']}"  # the Host was held to this machine's names
        if self.handler is None:
            return await _plain(
                send,
                503,
                {
                    "error": "the MCP server needs the mcp library",
                    "fix": 'install the app extra again: pip install ".[app]"',
                },
            )
        await self.handler(scope, receive, send)


async def _plain(send: Send, status: int, body: dict, extra: dict[str, str] | None = None) -> None:
    data = json.dumps(body).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(data)).encode())]
    headers += [(k.lower().encode(), v.encode()) for k, v in (extra or {}).items()]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": data})


def mounted(bench: Bench):
    """The MCP server's ASGI handler and the lifespan that runs it; (None, None) without the library."""
    try:
        from mcp.server.streamable_http_manager import StreamableHTTPASGIApp
        from mcp.server.transport_security import TransportSecuritySettings
    except ImportError:
        return None, None
    server = build(bench)
    hosts = ["127.0.0.1", "localhost", "[::1]"]
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[*hosts, *(f"{h}:*" for h in hosts)],
        allowed_origins=[f"http://{h}:*" for h in hosts] + [f"http://{h}" for h in hosts],
    )
    server.streamable_http_app(stateless_http=True, transport_security=security, streamable_http_path=PATH)
    manager = server.session_manager

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        async with manager.run():
            yield

    return StreamableHTTPASGIApp(manager), lifespan
