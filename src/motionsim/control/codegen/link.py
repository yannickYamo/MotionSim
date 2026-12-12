"""The host's side of the link to a target running the exported control law (c/motionsim_link.h
has the frames, the commands and the CRC).

A target is whatever speaks those frames over a byte stream: for now the emulated board, a
program built on this machine from the law, the link and c/board.c, its bytes carried on a pair
of pipes as a UART would carry them. A QEMU image or a real board over USB serial is another
`Transport` (`Serial` takes a tty) with the same law and link files built for its chip: nothing
here depends on the target being a process.

Every request carries a sequence number. An answer that does not come within its time, or comes
damaged (its CRC fails), is asked again with the same number: the target answers a request it
has already acted on as it did, without acting twice. A target that does not answer after
`RETRIES` more tries is refused in words, within (RETRIES + 1) times the time of an answer.
"""

from __future__ import annotations

import os
import queue
import re
import select
import signal
import struct
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import IO, Protocol

import numpy as np

from motionsim.control.codegen import m4
from motionsim.control.codegen.own_loop import CPU_SECONDS, HEADER, SIGNALS, Broke, _env, _not_built
from motionsim.control.codegen.replay import SETTLED, compiler
from motionsim.control.codegen.unit import literal
from motionsim.control.codegen.writer import Generated
from motionsim.errors import Refusal

SYNC = b"\xa5\x5a"
VERSION = 1
ANSWER_SECONDS = 2.0  # the most an answer may take, per try
RETRIES = 3  # tries again after a lost or damaged answer
COMPILE_SECONDS = 60.0
MOST_DATA = 2_000_000  # frames kept of what a target streams
REFUSED = {
    1: "the frame arrived damaged (its CRC failed)",
    2: "the target does not know that command",
    3: "the target has no figure of that name",
    4: "the frame's length is not what the command takes",
    5: "the target is running free: stop it first",
}
WORDS = {"H": "hello", "I": "init", "W": "warm", "S": "a step", "P": "a set", "G": "a get", "T": "its time"}
WORDS |= {"R": "running free", "X": "stop"}
FAULTED = "the law faulted on the emulated"  # how c/m4.c says the core faulted
DECLARED = re.compile(r"static const ms_real MS_MAYBE_UNUSED (\w+) =")
# What the emulated board senses, by the wire the law reads; c/board.c's enum, in its order.
SENSED = [
    "time.t",
    "plant.i_a",
    "plant.i_b",
    "plant.i_c",
    "plant.i_d",
    "plant.i_q",
    "plant.theta_e",
    "plant.omega_m",
    "plant.torque",
    "plant.load_torque",
    "plant.v_dc",
    "cmd.speed",
    "cmd.torque",
    "plant.omega_load",
]


def crc16(data: bytes, crc: int = 0xFFFF) -> int:
    """CRC-16/CCITT-FALSE: polynomial 0x1021, from 0xFFFF, no reflection, no final xor."""
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def frame(cmd: str, seq: int, payload: bytes = b"") -> bytes:
    """One frame: sync, length, command, sequence, payload and CRC."""
    body = struct.pack("<HBB", len(payload) + 2, ord(cmd), seq) + payload
    return SYNC + body + struct.pack("<H", crc16(body))


@dataclass
class Frame:
    cmd: str
    seq: int
    payload: bytes
    good: bool = True  # False: it arrived, and its CRC failed


@dataclass
class Decoder:
    """Bytes in, whole frames out; a damaged frame comes out marked, and the hunt for the next
    sync starts at the byte after the damaged frame's sync."""

    most: int = 4096  # past the most a target sends (MS_LINK_MOST + 2): a damaged length is not waited on
    buf: bytearray = field(default_factory=bytearray)
    damaged: int = 0

    def feed(self, data: bytes) -> list[Frame]:
        self.buf += data
        out: list[Frame] = []
        while True:
            at = self.buf.find(SYNC)
            if at < 0:
                del self.buf[: max(0, len(self.buf) - 1)]
                return out
            del self.buf[:at]
            if len(self.buf) < 4:
                return out
            n = struct.unpack_from("<H", self.buf, 2)[0]
            if n < 2 or n > self.most:
                del self.buf[:1]
                continue
            if len(self.buf) < 6 + n:
                return out
            body = bytes(self.buf[2 : 4 + n])
            good = struct.unpack_from("<H", self.buf, 4 + n)[0] == crc16(body)
            if not good:
                self.damaged += 1
                del self.buf[:1]
                out.append(Frame("?", body[3] if len(body) > 3 else 0, b"", good=False))
                continue
            del self.buf[: 6 + n]
            out.append(Frame(chr(body[2]), body[3], body[4:]))


class Transport(Protocol):
    """A byte stream to a target: a pipe pair, a pty, a serial port."""

    def write(self, data: bytes) -> None: ...
    def read(self, timeout: float) -> bytes: ...  # b"" past the timeout; raises Broke where it ended
    def close(self) -> None: ...


class Process:
    """A target that is a program on this machine, its bytes on its standard input and output."""

    def __init__(self, program: Path, args: list[str]) -> None:
        self.errors: IO[bytes] = tempfile.TemporaryFile()  # noqa: SIM115 - closed by close()
        self.process = subprocess.Popen(
            [str(program), *args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.errors,
            cwd=program.parent,
            env={},
            close_fds=True,
            start_new_session=True,
        )

    def write(self, data: bytes) -> None:
        assert self.process.stdin is not None
        try:
            os.write(self.process.stdin.fileno(), data)
        except OSError:
            raise self.ended() from None

    def read(self, timeout: float) -> bytes:
        assert self.process.stdout is not None
        fd = self.process.stdout.fileno()
        if not select.select([fd], [], [], max(0.0, timeout))[0]:
            return b""
        chunk = os.read(fd, 65536)
        if not chunk:
            raise self.ended()
        return chunk

    def ended(self) -> Broke:
        """The target's program ended: how, in words, with the last thing it said."""
        try:
            code = self.process.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            code = None
        self.errors.seek(0)
        lines = [x.strip() for x in self.errors.read(64_000).decode(errors="replace").splitlines() if x.strip()]
        said = f"; it said: {lines[-1][:300]}" if lines else ""
        if lines and lines[-1].startswith(FAULTED):
            return Broke(f"the target crashed: {faulted(lines[-1])}", "fix the C where it crashed", "files")
        if code is not None and code < 0:
            name = signal.Signals(-code).name
            why = SIGNALS.get(name, f"it was ended by {name}")
            return Broke(f"the target crashed: {why}{said}", "fix the C where it crashed", "files")
        return Broke(f"the target's program ended (exit {code}){said}", "make the law return", "files")

    def close(self) -> None:
        process = self.process
        if process.poll() is None:
            process.kill()
        process.wait()
        for pipe in (process.stdin, process.stdout):
            if pipe is not None:
                pipe.close()
        self.errors.close()


def faulted(line: str) -> str:
    """What the emulated core's fault was, in words, from its fault status register (CFSR) as
    c/m4.c says it."""
    found = re.search(r"CFSR 0x([0-9a-f]{8})", line)
    cfsr = int(found[1], 16) if found else 0
    if cfsr & 0xFFFF:
        why = SIGNALS["SIGSEGV"]
    elif cfsr:
        why = "it ran an instruction the core does not have, or one it could not take (a usage fault)"
    else:
        why = "a hard fault"
    return f"{why}, on the emulated Cortex-M4 (fault status 0x{cfsr:08x})"


class Serial:
    """A target on a serial port (a board's USB serial, or one end of a pty): raw bytes at a
    baud rate, nothing else. Not run by the checks against a board yet: the first board will be."""

    def __init__(self, path: str, baud: int = 921600) -> None:
        # Fetched here: a system with no terminal of this kind still loads the rest.
        import termios
        import tty

        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
        tty.setraw(self.fd)
        speed = getattr(termios, f"B{baud}", None)
        if speed is not None:
            attrs = termios.tcgetattr(self.fd)
            attrs[4] = attrs[5] = speed
            termios.tcsetattr(self.fd, termios.TCSANOW, attrs)

    def write(self, data: bytes) -> None:
        os.write(self.fd, data)

    def read(self, timeout: float) -> bytes:
        if not select.select([self.fd], [], [], max(0.0, timeout))[0]:
            return b""
        chunk = os.read(self.fd, 65536)
        if not chunk:
            raise Broke("the board's serial port closed", "plug the board in again", "target")
        return chunk

    def close(self) -> None:
        os.close(self.fd)


@dataclass
class Hello:
    version: int
    real: int  # bytes of a real: 8 in double, 4 in single precision
    inputs: int
    back: int  # outputs then wires
    params: int
    tick_hz: int
    ts: float
    names: int  # the CRC of the settable figures' names, each ended by a nought


class Target:
    """The commands of the link, asked over a transport. With `threaded`, a reader keeps the
    stream drained (what a target running free streams is kept in `data`) and answers come
    through a queue; without, each request reads its own answer."""

    def __init__(self, transport: Transport, answer_seconds: float = ANSWER_SECONDS) -> None:
        self.transport = transport
        self.answer_seconds = answer_seconds
        self.decoder = Decoder()
        self.seq = 0
        self.real = "d"
        self.data: list[tuple[int, tuple[float, ...]]] = []
        self.ended_at: int | None = None
        self.answers: queue.Queue[Frame | BaseException] | None = None
        self.reader: threading.Thread | None = None
        self.retried = 0
        self.pending: list[Frame] = []
        self.lock = threading.Lock()

    def threaded(self) -> None:
        self.answers = queue.Queue()
        self.reader = threading.Thread(target=self._read_on, daemon=True)
        self.reader.start()

    def _read_on(self) -> None:
        assert self.answers is not None
        try:
            while self.reader is not None:
                for f in self.decoder.feed(self.transport.read(0.05)):
                    if not self._kept(f):
                        self.answers.put(f)
        except BaseException as exc:  # handed to whoever waits for an answer
            self.answers.put(exc)

    def _kept(self, f: Frame) -> bool:
        """A frame the target sends unasked, kept: what it streams, and where it stopped."""
        if f.good and f.cmd == "D" and len(f.payload) >= 4:
            sample = struct.unpack_from("<I", f.payload)[0]
            values = struct.unpack_from(f"<{(len(f.payload) - 4) // self.size}{self.real}", f.payload, 4)
            with self.lock:
                if len(self.data) < MOST_DATA:
                    self.data.append((sample, values))
            return True
        if f.good and f.cmd == "E":
            self.ended_at = struct.unpack_from("<I", f.payload)[0]
            return True
        return False

    @property
    def size(self) -> int:
        return 8 if self.real == "d" else 4

    def _next(self, deadline: float) -> Frame | None:
        """The next frame that is not streamed, or None past the deadline."""
        while True:
            left = deadline - time.monotonic()
            if self.answers is not None:
                try:
                    got = self.answers.get(timeout=max(left, 0.0)) if left > 0 else self.answers.get_nowait()
                except queue.Empty:
                    return None
                if isinstance(got, BaseException):
                    raise got
                return got
            if self.pending:
                return self.pending.pop(0)
            if left <= 0:
                return None
            self.pending += [f for f in self.decoder.feed(self.transport.read(left)) if not self._kept(f)]

    def ask(self, cmd: str, payload: bytes = b"") -> bytes:
        """One request, answered: its answer's payload, asked again where it was lost or
        damaged, and refused in words where the target refuses it or never answers."""
        self.seq = self.seq % 255 + 1
        for attempt in range(RETRIES + 1):
            if attempt:
                self.retried += 1
            self.transport.write(frame(cmd, self.seq, payload))
            got = self._answer(cmd)
            if got is not None:
                return got
        what = WORDS.get(cmd, cmd)
        raise Broke(
            f"the target did not answer {what} within {self.answer_seconds:g} s, asked {RETRIES + 1} times",
            "check that the target is running the link and is connected",
            "target",
        )

    def _answer(self, cmd: str) -> bytes | None:
        deadline = time.monotonic() + self.answer_seconds
        while (f := self._next(deadline)) is not None:
            if not f.good:
                return None  # damaged on the way: asked again at once
            if f.seq != self.seq:
                continue  # a late answer to a request asked again
            if f.cmd == "!":
                code = f.payload[0] if f.payload else 0
                if code == 1:
                    return None
                raise Refusal(f"the target refused {WORDS.get(cmd, cmd)}: {REFUSED.get(code, code)}", "", "target")
            if f.cmd == cmd:
                return f.payload
        return None

    def hello(self) -> Hello:
        got = self.ask("H")
        if len(got) < 14 or got[0] != VERSION or got[1] not in (4, 8):
            raise Broke("the target does not speak this link's version", "build it with this MotionSim's files", "")
        self.real = "d" if got[1] == 8 else "f"
        version, real, n_in, back, params, hz = struct.unpack_from("<BBHHHI", got)
        ts = struct.unpack_from(f"<{self.real}", got, 12)[0]
        names = struct.unpack_from("<H", got, 12 + self.size)[0]
        return Hello(version, real, n_in, back, params, hz, ts, names)

    def reals(self, values) -> bytes:
        return np.asarray(values, dtype="<f8" if self.real == "d" else "<f4").tobytes()

    def warm(self, settled: list[float] | None) -> None:
        self.ask("I") if settled is None else self.ask("W", self.reals(settled))

    def step(self, values) -> tuple[int, np.ndarray]:
        """One step of the law on the target: the ticks it took, and its outputs then wires."""
        got = self.ask("S", self.reals(values))
        back = np.frombuffer(got, dtype="<f8" if self.real == "d" else "<f4", offset=4).astype(np.float64)
        return struct.unpack_from("<I", got)[0], back

    def set(self, name: str, value: float) -> tuple[float, int]:
        """A figure set while it runs: the value the target now holds, and the sample it was set at."""
        raw = name.encode()
        got = self.ask("P", bytes([len(raw)]) + raw + self.reals([value]))
        return struct.unpack_from(f"<{self.real}", got, 2)[0], struct.unpack_from("<I", got, 2 + self.size)[0]

    def get(self, name: str) -> float:
        raw = name.encode()
        return struct.unpack_from(f"<{self.real}", self.ask("G", bytes([len(raw)]) + raw), 2)[0]

    def timing(self) -> dict:
        last, most, hz, steps = struct.unpack("<IIII", self.ask("T"))
        return {"last": last, "most": most, "tick_hz": hz, "steps": steps}

    def run_free(self, every: int, samples: int, places: list[int]) -> None:
        self.ended_at = None
        self.ask("R", struct.pack(f"<HIB{len(places)}H", every, samples, len(places), *places))

    def stop(self) -> int:
        return struct.unpack("<I", self.ask("X"))[0]

    def close(self) -> None:
        self.reader = None
        self.transport.close()


def tunable(generated: Generated) -> dict[str, tuple[str, str]]:
    """The figures a target lets be set while it runs: each block parameter that is a number,
    by its C name, with the block and parameter it is."""
    return {c.name: (c.block, c.param) for c in generated.constants if c.block and not c.switch}


def settable(given: dict[str, str], names: dict[str, tuple[str, str]]) -> tuple[dict[str, str], list[str]]:
    """The law's sources with its settable figures made so (no longer `static const`), and their names."""
    out, found = {}, []
    for name, text in given.items():
        if name.endswith(".c"):

            def opened(m: re.Match) -> str:
                if m[1] not in names or m[1] in found:
                    return m[0]
                found.append(m[1])
                return f"ms_real MS_MAYBE_UNUSED {m[1]} ="

            text = DECLARED.sub(opened, text)
        out[name] = text
    return out, found


def glue(generated: Generated, names: list[str], ts: float) -> str:
    """motionsim_ctrl_link.c: the law's side of the link, for this scheme."""
    n_in, n_back = len(generated.inputs), len(generated.outputs) + len(generated.wires)
    table = ",\n    ".join(f'{{"{n}", &{n}}}' for n in names) or "{0, 0}"
    take = "\n".join(f"    in.{m} = ms_link_in[{k}];" for k, (_, m, _) in enumerate(generated.inputs))
    give = "\n".join(f"    ms_link_back[{k}] = out.{m};" for k, (m, _, _) in enumerate(generated.outputs))
    n_out = len(generated.outputs)
    give += "\n" + "\n".join(
        f"    ms_link_back[{n_out + k}] = s.wires.{w.member};" for k, w in enumerate(generated.wires)
    )
    settled = "\n".join(f"    st.{k} = w[{j}];" for j, k in enumerate(SETTLED))
    externs = "".join(f"extern ms_real {n};\n" for n in names)
    text = (files("motionsim.control.codegen") / "c" / "motionsim_ctrl_link.c").read_text(encoding="utf-8")
    for key, value in {
        "EXTERNS": externs,
        "TABLE": table,
        "N_PARAMS": str(len(names)),
        "N_IN": str(n_in),
        "N_BACK": str(n_back),
        "TS": literal(ts),
        "TAKE": take,
        "GIVE": give,
        "SETTLED": settled,
    }.items():
        text = text.replace(f"@{key}@", value)
    return text


def board_tables(generated: Generated, delay: bool) -> str:
    """c/board.c's tables: what it senses for each of the law's inputs, where the duty cycles
    are among what the law puts out, and whether they are applied a sample late."""
    at = {m: k for k, (m, _, _) in enumerate(generated.outputs)}
    sensed = [SENSED.index(w) if w in SENSED else 0 for w, _, _ in generated.inputs]
    return (
        f"#define N_IN {len(generated.inputs)}\n#define CPU_SECONDS {CPU_SECONDS}\n"
        f"#define DUTY_A {at.get('d_a', 0)}\n#define DUTY_B {at.get('d_b', 0)}\n#define DUTY_C {at.get('d_c', 0)}\n"
        f"#define DELAY {int(delay)}\n"
        f"static const int SENSED[N_IN] = {{{', '.join(map(str, sensed)) or '0'}}};\n"
    )


LINK_MAKEFILE = """# The link to a board (motionsim_link.h has the frames). On a chip, build motionsim_ctrl.c (here: the
# law with its block parameters settable), motionsim_ctrl_link.c and motionsim_link.c with your port,
# which gives ms_link_send, ms_link_ticks, ms_link_sense and ms_link_drive and calls ms_link_feed and
# ms_link_sample. board.c is that port for this machine: the emulated board MotionSim runs.
CC ?= cc
CFLAGS ?= -std=c99 -O2 -ffp-contract=off -Wall -DMOTIONSIM_CTRL_DOUBLE

board: motionsim_ctrl.c motionsim_ctrl_link.c motionsim_link.c motionsim_link.h board.c board_motor.h
\t$(CC) $(CFLAGS) -I. -I../core -o $@ motionsim_ctrl.c motionsim_ctrl_link.c motionsim_link.c board.c -lm

clean:
\trm -f board

.PHONY: clean
"""


def bundled(generated: Generated, ts: float, delay: bool) -> dict[str, str]:
    """The link's files as the C export bundles them, under link/."""
    law, names = settable({"motionsim_ctrl.c": generated.source}, tunable(generated))
    here = files("motionsim.control.codegen") / "c"
    board = (here / "board.c").read_text(encoding="utf-8").replace("/* @TABLES@ */\n", board_tables(generated, delay))
    return {
        "link/motionsim_ctrl.c": law["motionsim_ctrl.c"],
        "link/motionsim_ctrl_link.c": glue(generated, names, ts),
        "link/motionsim_link.c": (here / "motionsim_link.c").read_text(encoding="utf-8"),
        "link/motionsim_link.h": (here / "motionsim_link.h").read_text(encoding="utf-8"),
        "link/board.c": board,
        "link/board_motor.h": (here / "board_motor.h").read_text(encoding="utf-8"),
        "link/Makefile": LINK_MAKEFILE,
    }


def _linked(given: dict[str, str], generated: Generated, ts: float, delay: bool) -> tuple[dict, list[str], str]:
    """The law given (its settable figures opened), its link glue, the link and the board's motor:
    the files a target builds, the names of the figures it lets be set, and the board's tables."""
    law, names = settable({HEADER: generated.header} | given, tunable(generated))
    here = files("motionsim.control.codegen") / "c"
    ours = {
        "motionsim_ctrl_link.c": glue(generated, names, ts),
        "motionsim_link.c": (here / "motionsim_link.c").read_text(encoding="utf-8"),
        "motionsim_link.h": (here / "motionsim_link.h").read_text(encoding="utf-8"),
        "board_motor.h": (here / "board_motor.h").read_text(encoding="utf-8"),
    }
    return law | ours, names, board_tables(generated, delay)


def _units(sources: dict[str, str]) -> list[str]:
    return sorted(n for n in sources if n.endswith(".c") and n not in ("motionsim_ctrl_link.c", "motionsim_link.c"))


def built_board(given: dict[str, str], generated: Generated, ts: float, delay: bool, root: Path) -> tuple[Path, list]:
    """The emulated board compiled in `root`, in double precision as the engine steps: the
    law given (its settable figures opened), its link glue, the link and the board. Its path,
    and the names of the figures it lets be set."""
    cc = compiler()
    if cc is None:
        raise Refusal("no C compiler on this machine (cc, gcc or clang, or $CC)", "install one", "files")
    sources, names, tables = _linked(given, generated, ts, delay)
    here = files("motionsim.control.codegen") / "c"
    sources["board.c"] = (here / "board.c").read_text(encoding="utf-8").replace("/* @TABLES@ */\n", tables)
    for name, text in sources.items():
        (root / name).write_text(text, encoding="utf-8")
    flags = ["-std=c99", "-O2", "-ffp-contract=off", "-DMOTIONSIM_CTRL_DOUBLE", "-I", "."]
    units = _units(sources) + ["motionsim_ctrl_link.c", "motionsim_link.c"]
    command = [*cc.split(), *flags, "-o", "board", *units, "-lm"]
    try:
        done = subprocess.run(
            command, cwd=root, capture_output=True, text=True, timeout=COMPILE_SECONDS, check=False, env=_env()
        )
    except subprocess.TimeoutExpired:
        raise Broke(f"compiling took longer than {COMPILE_SECONDS:g} s", "simplify the C", "files") from None
    if done.returncode != 0:
        raise _not_built(done.stderr or done.stdout or "")
    return root / "board", names


def built_m4(
    given: dict[str, str], generated: Generated, ts: float, delay: bool, root: Path, figures: list[str] | None = None
) -> tuple[Path, list]:
    """The same law, glue, link and motor built for the emulated Cortex-M4 (m4.py) in single
    precision, with c/m4_board.c for its port: in the loop where `figures` is None, running free
    against the motor (the live link) where they are given, as c/board.c takes them."""
    sources, names, tables = _linked(given, generated, ts, delay)
    numbers = [float(x) for x in figures] if figures is not None else [0.0] * 18
    n_points = int(numbers[17])
    tables += f"#define LIVE {int(figures is not None)}\n#define N_POINTS {n_points}\n"
    tables += m4.array("FIGURES", numbers[:17]) + m4.array("POINTS", numbers[18 : 18 + 3 * n_points])
    here = files("motionsim.control.codegen") / "c"
    sources["m4_board.c"] = (here / "m4_board.c").read_text(encoding="utf-8").replace("/* @TABLES@ */\n", tables)
    image = m4.cross_built(sources, _units(sources) + ["motionsim_ctrl_link.c", "motionsim_link.c"], root)
    return image, names


def names_crc(names: list[str]) -> int:
    return crc16(b"".join(n.encode() + b"\0" for n in names))
