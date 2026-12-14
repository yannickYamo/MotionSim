# Connecting a coding agent

MotionSim runs an [MCP](https://modelcontextprotocol.io) server inside the local app. A coding agent
(Claude Code, or any MCP client) can then read your design and change it, and so can you on the page.
Both work on one shared session:

- what the agent reads is what your page shows;
- what the agent changes shows up on your page straight away, in a quiet notice: *Changed by your agent:
  Supply voltage 48 V → 60 V*, with **Undo**;
- every change the agent makes is listed with its time under **Settings → Coding agent → Agent activity**,
  and each one can be undone there.

The server runs on your machine only, at `http://localhost:4310/mcp`. It never runs on the hosted page.

## 1. Start MotionSim

Either way below serves the page and the agent's server on port 4310:

```
docker compose up                 # from a clone
motionsim serve                   # after pip install ".[app]"
```

## 2. Copy the access code

Open `http://127.0.0.1:4310/`, then **Settings**. The *Coding agent* section shows:

- the **access code**: made the first time MotionSim starts, and kept in MotionSim's folder in a file
  only your account can read (`~/.motionsim/agent.code`, or the container's volume);
- the command that connects Claude Code, with the code already in it, and a **Copy** button.

**New code** makes a new code. The old one stops working at once, so any agent still using it is
refused until you connect it again.

## 3. Connect the agent

**Claude Code**:

```
claude mcp add --transport http motionsim http://localhost:4310/mcp --header "Authorization: Bearer <code>"
```

Then ask it something like *"Review my drive design in MotionSim"*. The server also offers three ready
prompts: **review my drive design**, **tune the current loop for more phase margin** and **find the
lowest-loss scheme for this design**.

**Any other MCP client**: use the streamable HTTP transport.

- URL: `http://localhost:4310/mcp`
- Header on every request: `Authorization: Bearer <code>`

A client configured from JSON usually takes:

```json
{
  "mcpServers": {
    "motionsim": {
      "type": "http",
      "url": "http://localhost:4310/mcp",
      "headers": { "Authorization": "Bearer <code>" }
    }
  }
}
```

If you publish the container on another port (`MOTIONSIM_PORT=8080 docker compose up`), use that port
in the URL.

## What the agent can do

Every tool answers in figures with their units. Long traces are thinned to a number of points the agent
chooses, at most 2000.

**Read**

| Tool | What it gives |
| --- | --- |
| `get_session` | The design (parts, motor, supply and point, cooling, load), the lab, and the latest changes with their ids |
| `get_results` | Per part: its level, its losses (W), its junction temperatures (°C), its checks and cautions; then the motion through the duty, and the power path from the source to the shaft with its DC link's parts judged |
| `list_parts`, `list_applications` | The parts this install holds; the catalogue (every drive and unit a Design Pack is made for, even before a part is chosen) and the loads offered for the current motor |
| `get_unit_answer` | A battery power unit worked out (`{}` for the usual unit, `{"application": id}` for one of the catalogue): its outcome, key figures, each stage's part, level, loss and hottest junction, and where the stages meet. Nothing changes |
| `list_schemes` | The control schemes for this design, which one is recommended and why, and the tests each one takes |
| `get_lab` | The scheme's blocks and parameters, its edits against the scheme as tuned, the test and its figures, the loop margins, and the last run's verdict with its findings |
| `get_run_series` | Traces of the last run, by wire, between two times, thinned to `max_points` |
| `list_kept`, `list_explorations`, `get_exploration` | Kept runs and schemes; the lab's sweeps |

**Write**: each one is checked the way the page checks it, logged as the agent's, and can be undone.

| Tool | What it does |
| --- | --- |
| `choose_part` | Puts a part into the design. Anything you have not typed yourself then follows the part, as it does on the page |
| `set_design` | Sets figures by name, e.g. `{"v_dc": 60, "rpm": 3000, "f_khz": 20}`, plus `motor.<figure>`, `load.<figure>`, `application`, `segments`, … |
| `set_scheme`, `set_param`, `revert_to_tuned`, `set_test` | Changes the control lab. `set_param` answers with the loops' new margins |
| `run_test`, `run_exploration` | Runs the lab's test, reporting progress as it goes, or one of its sweeps. Your page shows the run |
| `run_own_c` | Runs your own control law in C (`{name: text}`, keeping the interface `export_c` gives) closed loop on the lab's test beside the lab's own control. Both are judged alike; it returns both verdicts and the first place they part: the wire, the time, both values and the share of full scale. Nothing in the session changes |
| `run_unit_own_c` | Runs your own C for one stage of a battery power unit (`bus`, `inverter`, `aux` or `charger`; `{name: text}` keeping the interface the unit's export gives) closed loop beside ours, in the stage's own run or with every stage at once. Returns both runs' figures and the first difference: the figure, the time, both values and the share of full scale |
| `keep_run` | Keeps the last run beside the runs you kept |
| `run_pil` | Processor in the loop: the scheme's exported C (or yours, `{name: text}`) on the emulated target, stepped across the link through the lab's test beside the lab's own control. Returns both verdicts, the first place they part (or null), and what a step took on the target: median and worst in µs and as a share of the sampling period. Nothing in the session changes |
| `run_firmware_faults` | The scheme's firmware (a fixed template for a G4-class Cortex-M4F MCU, its application layer compiled here with a shim for the chip) against the twin: with no fault beside the lab's run, then each fault of its table injected. Returns each fault's safe state, its limit, whether it was reached and when, and the trip levels with their sources. Nothing in the session changes |
| `plan_bench` | The bench day twinned on a bench: the equipment proposed from the session's design (or a unit's, with `unit`), each figure editable by `item.figure` in SI through `equipment`; the tests in the order a bench runs them, each with its set-up, the firmware's mode, its stops and its predicted trace's peaks (as the scope shows it, the ideal, the band's edges); and every test the twin fails there, with the figure and the setting that clears it. Nothing in the session changes |
| `get_bench_script` | The same plan as one runnable Python script (standard SCPI over raw sockets to port 5025, a `--dry-run` that connects to nothing, the stops read between steps and every output turned off past one). Nothing in the session changes |
| `build_pack` | The Design Pack, one zip for the whole product: the datasheet with min/typ/max over its corners, the parts with their reasons, the magnetics, the C with its replay, the board's requirements and KiCad sheets, the bench plan with `bench_run.py`, provenance and a SHA-256 manifest. For an application of the catalogue, a unit, or (both left out) the session's drive. Written to `exports/`; returns its name, path, link and files |
| `verify_pack` | A pack held to itself, by its name from `build_pack` or its bytes in base64: the manifest's hashes, the design solved again (levels equal, key figures within the stated tolerances), the C replayed, the bench plan made again (each test's verdict the same: passes, fails or not twinned; it shows the rehearsal reproduces, not that the bench day passes), KiCad's ERC. Each check is pass, fail or not run, with why and its seconds. The pack's own level is pass, fail, or incomplete where nothing failed and a check did not run (no C compiler, no kicad-cli, no KiCad sheet); `said` names the checks not run and why |
| `export_report`, `export_scheme` | Writes the report (PDF or Markdown), or the scheme drawn (SVG or PDF), to `exports/` in MotionSim's folder, and returns its path and a link the page serves |
| `undo` | Takes back one change, by its id |

If a write is refused, the tool returns an error with `refused` (why), `fix` (what to change) and
`field` (which figure). Nothing is written. An undo is refused too if the figure has been changed again
since; it says which figure.

The agent can also read two guides: `motionsim://guide/user` (this repository's user guide) and
`motionsim://guide/agent` (how to drive MotionSim from a terminal), and the JSON schemas a pack is read
by: `motionsim://schema/pack-manifest`, `pack-figures`, `pack-provenance`, `pack-verified` and
`board-requirements`.

**C code.** Exporting a scheme as C code (`export_c`) appears among the tools only in a build that has
the C export. So does `export_port`, which takes a `chip` (from the list in docs/EXPORT_C.md, or any part
number, then profiled by the model and marked unverified). It writes the C with its port to that
microcontroller to `exports/` and returns the zip's path and URL, the status ("compiles / not run on
hardware" at best), what was checked and what was not. The port is written by the language model set up
for the datasheet reader, with the user's key, so each call is a paid one. The law must pass its replay
first.

## When you and the agent change the same thing

Every change is made on a numbered version of the session.

- **Different figures.** Suppose you type a figure while the agent changes another. Both changes are
  kept: the later write is laid over the latest version.
- **The same figure.** The later write wins, and the other side is told. If your edit replaced the
  agent's change, the page says so. The agent's entry in the activity log is then marked *Replaced by
  your edit*, and `get_session` tells the agent.

## Security

- **The access code is required.** A request to `/mcp` without the code, or with a wrong one, gets
  `401` and nothing else.
- **Only this machine is answered.** The app answers only requests whose `Host` names this machine
  (`localhost`, `127.0.0.1`, `[::1]`). A request that names another origin gets `403`, even with the
  code. This keeps a web page in your browser from reaching the server through a DNS-rebinding trick.
  `docker-compose.yml` publishes the port on `127.0.0.1` alone.
- **Secrets stay out.** No tool ever returns the datasheet reader's API key or the access code, and
  neither is written to a log.
- **Limits.** Traces are capped at 2000 points and 16 wires a call. Only one run or sweep goes at a
  time. More than 240 requests a minute are answered `429`.
- **Write access is on by default.** The agent changes the design you see. What it changed is in the
  activity log, and **Undo** takes it back.
