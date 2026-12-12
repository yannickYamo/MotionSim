"""A control law of the user's own, in C, stepped closed loop against the simulated plant.

The C keeps the interface of the C exported for the drive (`motionsim_ctrl.h`: init, warm, step,
and the structs they hand each other). It is compiled on this machine with a small harness
(`c/own.c`) into a program of its own, which the lab run steps over a pipe: at each sampling
instant the kernel puts what the plant did on the bus as it always does, sends the law's inputs
down the pipe, and puts what comes back on the bus in place of the engine's blocks. The plant,
the stage, the test and the verdict are the lab's own, unchanged.

Why a process and not a library loaded into the server: a law that dereferences nought, runs
off an array or loops for ever takes down only its own process, which the server sees end (or
stops, past its time) and says so in words; and a law stepped over a pipe is stepped as a board
on a link would be. Each step is a few tens of microseconds of round trip.

The program is fenced before any of the law's code runs (see c/own.c): it can open no file and
no socket, start no process, write no more than a megabyte, and use only its share of the
processor. What it includes is held to the C library's arithmetic and memory headers and the
files given, so it reaches nothing past them (firmware.outside).

Both runs are compared on the wires the two share by the interface: the plant's (what the loop
did) and the outputs the header names (what the law put out). The first instant where one
parts from the other by more than AGREE of its full scale is the first difference.
"""

from __future__ import annotations

import os
import re
import select
import signal
import struct
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from importlib.resources import files
from pathlib import Path
from typing import IO, Protocol

import numpy as np

from motionsim.control.codegen.firmware import outside, uncommented
from motionsim.control.codegen.replay import SETTLED, compiler, scale_of
from motionsim.control.codegen.writer import Generated, taken
from motionsim.control.kernel import Kernel, SoFar, Trace
from motionsim.control.observers import wrapped
from motionsim.control.presets import Design
from motionsim.control.scheme import SOURCES
from motionsim.errors import Refusal

COMPILE_SECONDS = 60.0  # the most compiling may take
STEP_SECONDS = 2.0  # the most one step of the law may take: a law that takes longer loops
RUN_SECONDS = 120.0  # the most a whole run of the law may take
CPU_SECONDS = 150  # the processor's time the program may use, past which it is stopped
# The share of full scale past which two runs differ: the replay's own bound in double precision.
# Closed loop, with the angle handed over as a sensor gives it and the lab's sensing reading the
# same (see OwnKernel), the C as exported steps as the engine bit for bit: over 143 runs (every
# covered scheme on every made-up part's default test, and its steps and start on two parts) 139
# are identical, and the largest difference of any shared wire is 1.2e-11 of full scale (the smooth
# compressor's learned torque).
# 1e-9 lies a hundred times above that, and far below the first trace of a change of the law:
# halving the current loop's proportional gain moves the q-axis voltage by 3e-6 of full scale in
# the first instant it acts.
AGREE = 1e-9
HEADER = "motionsim_ctrl.h"
MAGIC = b"MSOWN01\n"
MOST_FILES = 32
MOST_BYTES = 2_000_000
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}\.[ch]")
# What a control law may include from the C library: arithmetic and memory, nothing that reaches out.
LIBRARY = frozenset(
    {"assert.h", "float.h", "limits.h", "math.h", "stdbool.h", "stddef.h", "stdint.h", "stdlib.h", "string.h"}
)
INCLUDED = re.compile(r"^[ \t]*#[ \t]*include[ \t]*([<\"])([^>\"]+)[>\"]", re.MULTILINE)
SIGNALS = {
    "SIGSEGV": "it read or wrote memory it does not own (a null pointer, or past the end of an array)",
    "SIGBUS": "it read or wrote memory it does not own",
    "SIGFPE": "an arithmetic fault (an integer divided by nought)",
    "SIGABRT": "it aborted (an assert that failed?)",
    "SIGILL": "it ran an instruction the processor does not have",
    "SIGXCPU": "it used up its processor time",
    "SIGXFSZ": "it wrote more than a megabyte of output",
    "SIGKILL": "it was stopped",
}


class Broke(Refusal):
    """The user's law could not be stepped: it did not build, did not keep the interface, crashed
    or did not answer. Said in words, never a fault of the tool."""


def _broke(reason: str, fix: str) -> Broke:
    return Broke(reason, fix, "files")


def sources(given: object, generated: Generated) -> dict[str, str]:
    """The user's files for the drive's law, checked (`checked`), with its exported header."""
    return checked(given, HEADER, generated.header)


def checked(given: object, header: str, exported: str) -> dict[str, str]:
    """The user's files by name, checked: C sources and headers alone, by plain names, reaching
    nothing past each other and the C library's arithmetic; the exported header (`header`, whose
    text is `exported`) added where they leave it out."""
    if not isinstance(given, dict) or not given:
        source = header.removesuffix(".h") + ".c"
        raise Refusal("no C was given", f'give the law as {{"files": {{"{source}": "..."}}}}', "files")
    if len(given) > MOST_FILES:
        raise Refusal(f"{len(given)} files were given, and {MOST_FILES} is the most", "give fewer files", "files")
    out: dict[str, str] = {}
    for path, text in given.items():
        name = str(path).replace("\\", "/").rsplit("/", 1)[-1]
        if not NAME.fullmatch(name) or not isinstance(text, str):
            raise Refusal(f"{path!s} is not a C source or header given as text", "give .c and .h files", "files")
        if name in out or name == "own.c":
            raise Refusal(f"two files are called {name}", "give each file its own name", "files")
        out[name] = text
    if sum(len(t) for t in out.values()) > MOST_BYTES:
        raise Refusal("the C given is past two megabytes", "give the control law alone", "files")
    if not any(n.endswith(".c") for n in out):
        raise Refusal("no C source (.c) was given", "give the law's .c file", "files")
    out.setdefault(header, exported)
    for name, written in out.items():
        _contained(name, written, out)
    return out


def _contained(name: str, text: str, given: dict[str, str]) -> None:
    """Refuse a file that would reach past the files given and the C library's arithmetic."""
    reach = outside(text)
    for m in INCLUDED.finditer(uncommented(text)):
        if reach is not None:
            break
        if m[1] == "<" and m[2] not in LIBRARY:
            reach = f"#include <{m[2]}> is not taken: a control law needs only {', '.join(sorted(LIBRARY))}"
        elif m[1] == '"' and m[2] not in given:
            reach = f'#include "{m[2]}" names no file given'
    if reach is not None:
        raise Refusal(f"{name}: {reach}", "give the law with only its own files and those headers", "files")


WARM = "\n".join(f"    st.{k} = w[{j}];" for j, k in enumerate(SETTLED))
DRIVE_HOOKS = f"""static motionsim_ctrl_state s;

static void law_init(void) {{
    motionsim_ctrl_init(&s);
}}

static void law_warm(const double *w) {{
    motionsim_ctrl_settled st;
{WARM}
    motionsim_ctrl_warm(&s, &st);
}}

static void law_step(const double *v, double *back) {{
    motionsim_ctrl_in in;
    motionsim_ctrl_out out;
    int k;
    memset(&in, 0, sizeof in);
    memset(&out, 0, sizeof out);
    take(&in, v);
    motionsim_ctrl_step(&s, &in, &out);
    for (k = 0; k < N_OUT; k++) back[k] = (double)*(const ms_real *)((const char *)&out + OUT_AT[k]);
    for (k = 0; k < N_WIRES; k++) back[N_OUT + k] = (double)*(const ms_real *)((const char *)&s.wires + WIRE_AT[k]);
}}
"""


def harness(generated: Generated) -> str:
    """c/own.c with this scheme's tables: the inputs it takes, the outputs and wires it gives back."""
    take = "\n".join(f"    in->{m} = {taken(m, f'v[{k}]')};" for k, (_, m, _) in enumerate(generated.inputs))
    out_at = ", ".join(f"offsetof(motionsim_ctrl_out, {m})" for m, _, _ in generated.outputs)
    wire_at = ",\n    ".join(f"offsetof(motionsim_ctrl_wires, {w.member})" for w in generated.wires)
    tables = f"""#include "{HEADER}"

#define N_IN {len(generated.inputs)}
#define N_OUT {len(generated.outputs)}
#define N_WIRES {len(generated.wires)}
#define N_BACK (N_OUT + N_WIRES)
#define N_WARM {len(SETTLED)}

static const size_t OUT_AT[N_OUT] = {{{out_at}}};
static const size_t WIRE_AT[N_WIRES] = {{
    {wire_at}
}};

static void take(motionsim_ctrl_in *in, const double *v) {{
{take}
    (void)in;
    (void)v;
}}

{DRIVE_HOOKS}"""
    return hooked(tables)


def hooked(tables: str) -> str:
    """c/own.c with a law's tables: its header, N_IN, N_BACK, N_WARM and its three hooks."""
    text = (files("motionsim.control.codegen") / "c" / "own.c").read_text(encoding="utf-8")
    return text.replace("/* @TABLES@ */\n", f"#define CPU_SECONDS {CPU_SECONDS}\n{tables}")


def built(given: dict[str, str], generated: Generated, root: Path) -> Path:
    """The drive's law, as `program` builds it with this scheme's harness."""
    return program(given, harness(generated), root, HEADER)


def program(given: dict[str, str], hooks: str, root: Path, header: str) -> Path:
    """The user's law and the harness (`hooks`, c/own.c with the law's tables) compiled in
    `root`, in double precision as the engine steps: the program's path, or a refusal naming the
    compiler's first error in words, by the interface's header."""
    cc = compiler()
    if cc is None:
        raise Refusal("no C compiler on this machine (cc, gcc or clang, or $CC)", "install one", "files")
    for name, text in given.items():
        (root / name).write_text(text, encoding="utf-8")
    (root / "own.c").write_text(hooks, encoding="utf-8")
    flags = ["-std=c99", "-O2", "-ffp-contract=off", "-DMOTIONSIM_CTRL_DOUBLE", "-I", "."]
    units = sorted(n for n in given if n.endswith(".c")) + ["own.c"]
    command = [*cc.split(), *flags, "-o", "own", *units, "-lm"]
    try:
        done = subprocess.run(
            command, cwd=root, capture_output=True, text=True, timeout=COMPILE_SECONDS, check=False, env=_env()
        )
    except subprocess.TimeoutExpired:
        raise _broke(f"compiling took longer than {COMPILE_SECONDS:g} s", "simplify the C") from None
    if done.returncode != 0:
        raise _not_built(done.stderr or done.stdout or "", header)
    return root / "own"


def _env() -> dict[str, str]:
    """What the compiler is given of the environment: where to find itself, and no more."""
    return {k: v for k, v in os.environ.items() if k in ("PATH", "TMPDIR", "LANG", "SDKROOT")}


def _not_built(said: str, header: str = HEADER) -> Broke:
    """A compiler's complaint in words: a part of the interface (declared in `header`) missing,
    or its first error."""
    lines = [line.strip() for line in said.splitlines() if line.strip()]
    missing = re.search(r"undefined (?:reference to|symbol)[^A-Za-z_]*([A-Za-z_]\w*)", said)
    if missing is None:
        missing = re.search(r"\"_?([A-Za-z_]\w*)\", referenced from", said)
    if missing is not None:
        return _broke(
            f"the C has no {missing[1]}, which the interface needs", f"define {missing[1]} as {header} declares it"
        )
    if re.search(r"(multiple|duplicate) (definition|symbol)[^\n]*\bmain\b", said):
        return _broke("the C defines main, which the lab's harness does", "give the control law without main")
    first = next((line for line in lines if re.search(r"\berror\b", line)), lines[0] if lines else "")
    if re.search(r"conflicting types for ", first):
        return _broke(f"the C does not keep the interface's signature: {first}", f"declare it as {header} does")
    return _broke(f"the C did not compile: {first}", "fix that line")


class Stepped(Protocol):
    """A law stepped one instant at a time from the kernel: in a process of its own here, or on
    a target across the link (pil.py)."""

    def start(self, settled: dict | None) -> None: ...
    def step(self, values: list[float], t: float) -> np.ndarray: ...
    def close(self) -> None: ...


@dataclass
class Link:
    """The user's law running in its own process, stepped one instant at a time."""

    program: Path
    inputs: int
    back: int
    warm: tuple[str, ...] = SETTLED  # what the law is warmed from, by name, in order
    args: tuple[str, ...] = ()  # the program's arguments: the emulator's, where it runs an image (m4.py)
    process: subprocess.Popen | None = None
    errors: IO[bytes] | None = None
    t: float = 0.0
    ends: float = 0.0

    def start(self, settled: dict | None) -> None:
        """The program started, and the law initialised (and warmed from a running plant): a
        program this link started before is stopped first."""
        self.close()
        self.errors = tempfile.TemporaryFile()  # noqa: SIM115 - held for the run, closed by close()
        self.ends = time.monotonic() + RUN_SECONDS
        self.process = subprocess.Popen(
            [str(self.program), *self.args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.errors,
            cwd=self.program.parent,
            env={},
            close_fds=True,
            start_new_session=True,
        )
        if self._read(len(MAGIC)) != MAGIC:
            raise _broke("the C's program did not start as the harness does", "give the control law alone")
        if settled is None:
            self._write(b"i")
        else:
            self._write(b"w" + struct.pack(f"={len(self.warm)}d", *(float(settled.get(k, 0.0)) for k in self.warm)))
        if self._read(1) != b"k":
            raise _broke("the C did not answer its init", "check the law's functions that start it")

    def step(self, values: list[float], t: float) -> np.ndarray:
        """One step of the law: what it gives back, outputs then wires."""
        self.t = t
        self._write(b"s" + np.asarray(values, dtype=np.float64).tobytes())
        return np.frombuffer(self._read(8 * self.back), dtype=np.float64)

    def _write(self, data: bytes) -> None:
        assert self.process is not None and self.process.stdin is not None
        try:
            os.write(self.process.stdin.fileno(), data)
        except OSError:
            raise self._ended() from None

    def _read(self, n: int) -> bytes:
        assert self.process is not None and self.process.stdout is not None
        fd = self.process.stdout.fileno()
        deadline = min(time.monotonic() + STEP_SECONDS, self.ends)
        buf = b""
        while len(buf) < n:
            left = deadline - time.monotonic()
            if left <= 0:
                raise self._late()
            if not select.select([fd], [], [], left)[0]:
                continue
            chunk = os.read(fd, n - len(buf))
            if not chunk:
                raise self._ended()
            buf += chunk
        return buf

    def _late(self) -> Broke:
        self.close()
        if time.monotonic() >= self.ends:
            return _broke(
                f"the run of the C took longer than {RUN_SECONDS:g} s, and was stopped at t = {self.t:.6g} s",
                "make the law's step quicker, or shorten the test",
            )
        return _broke(
            f"the C did not answer within {STEP_SECONDS:g} s at t = {self.t:.6g} s: does a step loop for ever?",
            "make sure each call of motionsim_ctrl_step returns",
        )

    def _ended(self) -> Broke:
        """The program ended before it answered: how, in words, with the last thing it said."""
        assert self.process is not None
        try:
            code = self.process.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            code = None
        said = self._said()
        self.close()
        if code is not None and code < 0:
            name = signal.Signals(-code).name
            why = SIGNALS.get(name, f"it was ended by {name}")
            return _broke(f"the C crashed at t = {self.t:.6g} s: {why}{said}", "fix the C where it crashed")
        return _broke(f"the C's program ended at t = {self.t:.6g} s (exit {code}){said}", "make the law return")

    def _said(self) -> str:
        if self.errors is None:
            return ""
        self.errors.seek(0)
        lines = [x.strip() for x in self.errors.read(64_000).decode(errors="replace").splitlines() if x.strip()]
        return f"; it said: {lines[-1][:300]}" if lines else ""

    def close(self) -> None:
        """The program stopped, whatever it is doing, and its pipes closed."""
        process, self.process = self.process, None
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            for pipe in (process.stdin, process.stdout):
                if pipe is not None:
                    pipe.close()
        if self.errors is not None:
            self.errors.close()
            self.errors = None


class OwnKernel(Kernel):
    """The lab's kernel with its blocks replaced by the user's law: every sampling instant the
    law's inputs go down the link, and every wire it gives back goes on the bus.

    The electrical angle goes down as a sensor gives it, as firmware on a board has it: within
    half a turn of nought, or an encoder's count where the position is read through one
    (Generated.sensed). The lab's own sensing block reads the plant's angle through the same
    sensor (sensing.sensed_angle, sensing.encoder_count), so both laws see the same bits."""

    link: Stepped
    reads: list[int]
    puts: list[tuple[int, int]]
    sensed: list[tuple[int, Callable[[float], float]]]

    def _blocks(self, t: float) -> None:
        bus = self.bus
        values = [bus[i] for i in self.reads]
        for k, sensor in self.sensed:
            values[k] = sensor(values[k])
        back = self.link.step(values, t)
        for place, k in self.puts:
            bus[place] = float(back[k])


def kernel_for(link: Stepped, generated: Generated, made: list[Kernel]) -> Callable[..., Kernel]:
    """What makes the run's kernel with the user's law in place of the blocks (each kept in `made`)."""

    def make(compiled, ctx, plant, inverter, test) -> Kernel:
        if test.safe is not None or test.fault is not None:
            raise Refusal(
                "a trip or a fault is run against the lab's own control for now",
                "choose another test to step the C against",
                "scenario",
            )
        kernel = OwnKernel(compiled, ctx, plant, inverter, test)
        at = {name: k for k, name in enumerate(compiled.wires)}
        kernel.link = link
        kernel.reads = [at[wire] for wire, _, _ in generated.inputs]
        kernel.sensed = [
            (k, partial(generated.sensed, member))
            for k, (wire, member, _) in enumerate(generated.inputs)
            if wire == "plant.theta_e"
        ]
        n_out = len(generated.outputs)
        kernel.puts = [(at[w.name], n_out + k) for k, w in enumerate(generated.wires)]
        kernel.puts += [(at[wire], k) for k, (_, wire, _) in enumerate(generated.outputs) if wire not in SOURCES]
        link.start(test.settled)
        made.append(kernel)
        return kernel

    return make


def shared(generated: Generated) -> list[tuple[str, str]]:
    """The wires both runs have by the interface, with their units, in the order a difference is
    caused: the plant's (read at the instant), then what the law puts out, by the block that writes it.
    A flag that a limit holds (`.limited`) is left out: at the limit's very edge it turns on a last-bit
    difference, where what the limit does shows on the voltage it holds, which is compared."""
    plant = [(name, unit) for name, (unit, _) in SOURCES.items() if name.startswith("plant.")]
    units = {w.name: (w.unit, w.block) for w in generated.wires}
    put = {wire for _, wire, _ in generated.outputs if wire in units and not wire.endswith(".limited")}
    out = sorted(put, key=lambda w: units[w][1])
    return plant + [(wire, units[wire][0]) for wire in out]


def first_difference(
    ours: Trace | SoFar, theirs: Trace | SoFar, wires: list[tuple[str, str]], design: Design, agree: float = AGREE
) -> dict | None:
    """The first instant where a shared wire parts by more than `agree` of its full scale (its
    unit's, or its largest in our run where that is larger; an angle's modulo a turn), the wire
    nearest the cause where several part at once. None where they agree throughout."""
    n = min(ours.time.size, theirs.time.size)
    best: tuple[int, int] | None = None
    found: dict = {}
    for order, (name, unit) in enumerate(wires):
        a, b = ours.wire(name)[:n], theirs.wire(name)[:n]
        gap = np.abs(np.array([wrapped(x) for x in b - a]) if unit == "rad" else b - a)
        scale = max(scale_of(unit, design), float(np.max(np.abs(a), initial=0.0))) or 1.0
        share = np.where(np.isnan(gap), np.inf, gap) / scale
        past = np.nonzero(share > agree)[0]
        if past.size and (best is None or (int(past[0]), order) < best):
            k = int(past[0])
            best = (k, order)
            found = {"wire": name, "unit": unit, "t": float(ours.time[k]), "ours": float(a[k])}
            found |= {"theirs": float(b[k]), "share": float(share[k]), "scale": scale}
    if best is not None:
        return found
    if ours.time.size != theirs.time.size:
        t = float(ours.time[n - 1]) if n else 0.0
        return {"wire": None, "unit": "", "t": t, "ours": None, "theirs": None, "share": None, "scale": None}
    return None
