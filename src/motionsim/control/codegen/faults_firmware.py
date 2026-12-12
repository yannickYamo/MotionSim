"""The firmware against the twin, faults injected: the application layer of the firmware project
(fw_project.py) with its chip layer replaced by a shim (c/fw_shim.c), built for the emulated
Cortex-M4 in single precision where it can be run here (m4.py), else for this machine in double,
stepped by the lab's kernel once per PWM period, and each fault of a fixed table judged by
whether the firmware reached its safe state within its limit. On the M4 the application layer and
the law run on the core; the chip layer is the shim's: the emulator has not the chip's timer and
ADCs.

The shim is stepped as own_loop steps a user's law, over the same pipe (own_loop.Link): at each
sampling instant the kernel sends the law's inputs and what the chip layer's ADC and encoder would
read (the phase currents, the link, the stage's temperature, the encoder's angle and speed) with
the bench's mode, and takes back the law's outputs and wires, the firmware's state and cause, its
gates and its three compare values. The stage is driven by the compare values while the gates
switch; once the firmware puts them off or shorts the low switches, the stage is the lab's safe
state (safestate.py), off or shorted as the firmware asks each period.

The faults are the lab's own where it has them (an open switch and a frozen encoder: faults.py),
with the lab's own checks blinded so that only the firmware's trip the stage. Three are added here:
a gate held on (leg a's duty held at one, as a driver stuck on would: an overcurrent), the pack
refusing charge while the motor brakes (the link a capacitor alone above the pack's voltage: an
overvoltage), and the load's step (no trip is the safe state).
"""

from __future__ import annotations

import math
import subprocess
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path

import numpy as np

from motionsim.control.codegen import m4, own_loop
from motionsim.control.codegen.fw_project import Made
from motionsim.control.codegen.replay import compiler
from motionsim.control.codegen.writer import Generated
from motionsim.control.kernel import Kernel, SoFar, Unstable
from motionsim.control.plant import ALPHA, BETA
from motionsim.control.safestate import SafeStage
from motionsim.errors import Refusal

STATES = ("INIT", "READY", "RUN", "FAULT")
CAUSES = ("none", "overcurrent", "overvoltage", "undervoltage", "overtemperature", "encoder", "open phase")
GATES = ("off", "switching", "short")
FULL = 3.0  # the bench's mode: the scheme as generated (fw_app.h)
N_STATUS = 6
OPEN = 0.0  # gates off
SWITCHING = 1.0
SHORT = 2.0


def shim_source(generated: Generated) -> str:
    """c/fw_shim.c with this scheme's tables: the inputs it takes, the outputs and wires it gives."""
    take = "\n".join(f"    in->{m} = (ms_real)v[{k}];" for k, (_, m, _) in enumerate(generated.inputs))
    out_at = ", ".join(f"offsetof(motionsim_ctrl_out, {m})" for m, _, _ in generated.outputs)
    wire_at = ",\n    ".join(f"offsetof(motionsim_ctrl_wires, {w.member})" for w in generated.wires)
    tables = f"""#define N_IN {len(generated.inputs)}
#define N_OUT {len(generated.outputs)}
#define N_WIRES {len(generated.wires)}
#define CPU_SECONDS {own_loop.CPU_SECONDS}

static const size_t OUT_AT[N_OUT] = {{{out_at}}};
static const size_t WIRE_AT[N_WIRES] = {{
    {wire_at}
}};

static void take(motionsim_ctrl_in *in, const double *v) {{
{take}
    (void)in;
    (void)v;
}}
"""
    text = (files("motionsim.control.codegen") / "c" / "fw_shim.c").read_text(encoding="utf-8")
    return text.replace("/* @TABLES@ */\n", tables)


@dataclass(frozen=True)
class Shim:
    """The firmware built with its shim: the program (or the image, and the emulator that runs it)
    and the core it runs on."""

    program: Path
    args: tuple[str, ...] = ()
    core: str = "host"


def shim_io() -> dict[str, str]:
    return {"shim_io.h": (files("motionsim.control.codegen") / "c" / "shim_io.h").read_text(encoding="utf-8")}


def built(made: Made, generated: Generated, law: str, root: Path, core: str = "host") -> Shim:
    """The application layer, the law and the shim built in `root`: on the emulated Cortex-M4 in
    single precision as the chip runs them (m4.py), or for this machine in double, as the engine
    steps."""
    sources = {
        "motionsim_ctrl.h": generated.header,
        "motionsim_ctrl.c": law,
        "fw_config.h": made.files["fw_config.h"],
        "fw_app.h": made.files["fw_app.h"],
        "fw_app.c": made.files["fw_app.c"],
        "fw_shim.c": shim_source(generated),
    } | shim_io()
    units = ["motionsim_ctrl.c", "fw_app.c", "fw_shim.c"]
    if core == m4.CORE:
        try:
            image = m4.cross_built(sources, units, root, ["-DMS_M4"])
        except Refusal as refused:
            raise Refusal(refused.reason.replace("the C", "the firmware"), "fix that line", "firmware") from None
        qemu, args = m4.command(image)
        return Shim(qemu, tuple(args), core)
    cc = compiler()
    if cc is None:
        raise Refusal("no C compiler on this machine (cc, gcc or clang, or $CC)", "install one", "firmware")
    for name, text in sources.items():
        (root / name).write_text(text, encoding="utf-8")
    flags = ["-std=c99", "-O2", "-ffp-contract=off", "-DMOTIONSIM_CTRL_DOUBLE", "-I", "."]
    done = subprocess.run(
        [*cc.split(), *flags, "-o", "fw_shim", *units, "-lm"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=own_loop.COMPILE_SECONDS,
        check=False,
    )
    if done.returncode != 0:
        first = next((x for x in done.stderr.splitlines() if "error" in x), done.stderr.strip()[:300])
        raise Refusal(f"the firmware did not compile on this machine: {first}", "fix that line", "firmware")
    return Shim(root / "fw_shim")


def link_for(shim: Shim, generated: Generated) -> own_loop.Link:
    n_in = len(generated.inputs) + 8
    n_back = len(generated.outputs) + len(generated.wires) + N_STATUS
    return own_loop.Link(shim.program, n_in, n_back, args=shim.args)


@dataclass(frozen=True)
class Injected:
    """What the twin does to the drive: the fault's kind and instant, and for a pack that refuses
    charge, the link's capacitance and the pack's voltage."""

    kind: str = "none"  # none, open_switch, encoder, stuck_gate, full_pack, load_step
    at: float = math.inf  # s
    c_link: float = 0.0  # F
    v_pack: float = 0.0  # V


class _Blind:
    """The lab's encoder check with its eyes shut: the encoder still freezes (kernel._watched),
    but only the firmware trips the stage."""

    def sampled(self, *args) -> bool:
        return False

    def applied_period(self, *args) -> None:
        return None

    dt = 0.0


@dataclass
class Status:
    """What the firmware said at each instant."""

    state: list[float] = field(default_factory=list)
    cause: list[float] = field(default_factory=list)
    gates: list[float] = field(default_factory=list)


class FirmwareKernel(Kernel):
    """The lab's kernel with the firmware in place of the blocks, and the faults of `Injected`."""

    link: own_loop.Link
    reads: list[int]
    puts: list[tuple[int, int]]
    n_back: int
    injected: Injected
    temp: float
    status: Status

    def armed(self, link: own_loop.Link, generated: Generated, injected: Injected, temp: float) -> None:
        """The firmware put in, the lab's own trips taken out: the stage trips when the firmware says."""
        at = {name: k for k, name in enumerate(self.compiled.wires)}
        self.link, self.injected, self.temp, self.status = link, injected, temp, Status()
        self.reads = [at[wire] for wire, _, _ in generated.inputs]
        n_out = len(generated.outputs)
        self.n_back = n_out + len(generated.wires)
        self.puts = [(at[w.name], n_out + k) for k, w in enumerate(generated.wires)]
        self.puts += [(at[wire], k) for k, (_, wire, _) in enumerate(generated.outputs) if wire not in own_loop.SOURCES]
        self.trip_at = math.inf
        self.legs = None
        if self.watch is not None:
            self.watch = _Blind()  # type: ignore[assignment]
        if self.safe is None:
            self.safe = SafeStage(self, "off", float(self.ctx.psi))

    def _blocks(self, t: float) -> None:
        bus = self.bus
        adc = [bus[1], bus[2], bus[3], bus[10], self.temp, bus[6], bus[7], FULL]
        back = self.link.step([bus[i] for i in self.reads] + adc, t)
        n = self.n_back
        state, cause, gates = float(back[n]), float(back[n + 1]), float(back[n + 2])
        self.status.state.append(state)
        self.status.cause.append(cause)
        self.status.gates.append(gates)
        if gates != SWITCHING:
            if not math.isfinite(self.trip_at):
                self.trip_at = t
            self.safe.mode = "short" if gates == SHORT else "off"  # type: ignore[union-attr]
            return
        for place, k in self.puts:
            bus[place] = float(back[k])
        a, b, c = self.compiled.actuation
        bus[a], bus[b], bus[c] = float(back[n + 3]), float(back[n + 4]), float(back[n + 5])
        if self.injected.kind == "stuck_gate" and t >= self.injected.at - 1e-12:
            bus[a] = 1.0

    def _stage(self, drive: tuple[float, float, float], ts: float, t: float) -> None:
        pack = self.injected
        if pack.kind != "full_pack" or t < pack.at - 1e-12:
            super()._stage(drive, ts, t)
            return
        if not self.gather:
            self.gather, self.bin_start = True, t
        before = self.link_sum
        super()._stage(drive, ts, t)
        tripped = t >= self.trip_at - 1e-12
        into = self.i_link if tripped else -(self.link_sum - before) / ts
        self._linked(max(pack.v_pack, self.v_dc + into * ts / pack.c_link))

    def _linked(self, v: float) -> None:
        """The link at v: the stage's voltages and the safe state's rails moved with it."""
        self.v_dc = v
        self.va = tuple(v * x for x in ALPHA)
        self.vb = tuple(v * x for x in BETA)
        if self.safe is not None:
            self.safe.high = v + self.inverter.v_drop

    def seen(self) -> SoFar:
        """The run as far as it got, with the firmware's state, cause and gates as wires."""
        so_far = self.so_far()
        k = so_far.time.size
        extra = np.column_stack(
            [np.asarray(x[:k], dtype=float) for x in (self.status.state, self.status.cause, self.status.gates)]
        )
        names = [*so_far.wires, "firmware.state", "firmware.cause", "firmware.gates"]
        return SoFar(so_far.time, names, np.hstack([so_far.values, extra.reshape(k, 3)]))


def kernel_for(link: own_loop.Link, generated: Generated, injected: Injected, temp: float, made: list):
    """What makes the run's kernel with the firmware in place of the blocks (each kept in `made`)."""

    def make(compiled, ctx, plant, inverter, test) -> Kernel:
        kernel = FirmwareKernel(compiled, ctx, plant, inverter, test)
        kernel.armed(link, generated, injected, temp)
        link.start(test.settled)
        made.append(kernel)
        return kernel

    return make


def stepped(kernel: Kernel) -> str | None:
    """The run taken to its end: None, or in words why the twin stopped it (a current run away)."""
    try:
        for _ in kernel.steps():
            pass
    except Unstable as ran_away:
        return ran_away.reason
    return None
