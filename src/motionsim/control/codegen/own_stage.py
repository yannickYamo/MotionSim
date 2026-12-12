"""A unit stage's controller of the user's own, in C, stepped closed loop in that stage's run.

The C keeps the stage's exported interface (the header `motionsim_unit` export writes for it:
`bb_settle` and `bb_step` for the bus boost, `gf_` for the inverter, `tl_` for the three-level
inverter, `<stage>_settle` and `<stage>_step` for a bridge). It is built with the harness the
drive's own C is built with (c/own.c, with this stage's tables) into a program fenced the same
way, and stepped over the same pipe (own_loop.Link). In the run, it stands in for the stage's
controller (control/stand_in.py): each sample the run calls the controller as it always does,
the call goes down the pipe, and what the C gives back (the duty cycles, the phase shift or the
frequency, and what its state says the run reads: the current asked for, whether it is at a
limit, the angle made) goes back into the run. The plant, the load and the figures are the
run's own.

Both runs are compared sample by sample on what the stage's controller was given (what the
plant did) and what it gave back, in that order: the first sample where one parts from the
other by more than own_loop.AGREE of its full scale (its largest in our run) is the first
difference.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from motionsim.control.codegen import bridge_loops as bridge_cg
from motionsim.control.codegen import power_loops as power_cg
from motionsim.control.codegen import three_level_loops as tl_cg
from motionsim.control.codegen.own_loop import AGREE, Link, hooked


@dataclass(frozen=True)
class Face:
    """A stage's C interface as the harness steps it."""

    folder: str  # the stage's folder in the unit's export, and what it is called
    header: str  # the header's file name
    text: str  # the header as exported
    prefix: str  # the state's type is <prefix>_state
    warm: tuple[str, ...]  # the controller's figures its settle takes, in order
    settle: str  # C: the state settled from w[]
    method: str  # the controller's method the run calls each sample
    inputs: tuple[str, ...]  # what the method is given, flattened, by name
    outputs: tuple[str, ...]  # what it gives back
    reads: tuple[str, ...]  # what the run reads of its state after a step
    step: str  # C: one step from v[] into back[]: the outputs, then the reads


ABC = ("a", "b", "c")
FORMING_IN = tuple(f"{w}_{x}" for w in ("v_c", "i_l", "i_o") for x in ABC)
LEGS = """{p}_real a[3], b[3], c[3], d[3];
    int j;
    for (j = 0; j < 3; j++) {{
        a[j] = ({p}_real)v[j];
        b[j] = ({p}_real)v[3 + j];
        c[j] = ({p}_real)v[6 + j];
    }}
    {call}
    for (j = 0; j < 3; j++) back[j] = (double)d[j];
    back[3] = (double)s.phase;
    back[4] = (double)s.limited;
    back[5] = (double)s.full;"""


def _real(prefix: str, n: int) -> str:
    return ", ".join(f"({prefix}_real)v[{k}]" for k in range(n))


def _boost() -> Face:
    step = f"back[0] = (double)bb_step(&s, {_real('bb', 4)});\n    back[1] = (double)s.i_ref;\n"
    return Face(
        "bus_boost", power_cg.BOOST[0], power_cg.boost_header(), "bb", ("xv",), "bb_settle(&s, (bb_real)w[0]);",
        "step", ("v_bus", "i_l", "v_pack", "p_ff"), ("duty",), ("i_ref", "limited"),
        step + "    back[2] = (double)s.limited;",
    )  # fmt: skip


def _forming() -> Face:
    call = "gf_step(&s, a, b, c, (gf_real)v[9], d);"
    return Face(
        "forming", power_cg.FORMING[0], power_cg.forming_header(), "gf", (), "gf_settle(&s);", "step",
        (*FORMING_IN, "v_bus"), ("d_a", "d_b", "d_c"), ("phase", "limited", "full"), LEGS.format(p="gf", call=call),
    )  # fmt: skip


def _forming3() -> Face:
    call = "tl_step(&s, a, b, c, (tl_real)v[9], (tl_real)v[10], d);"
    return Face(
        "forming3", tl_cg.FORMING3[0], tl_cg.forming3_header(), "tl", (), "tl_settle(&s);", "step3",
        (*FORMING_IN, "v_up", "v_low"), ("ref_a", "ref_b", "ref_c"), ("phase", "limited", "full", "free"),
        LEGS.format(p="tl", call=call) + "\n    back[6] = (double)s.free;",
    )  # fmt: skip


def _bridge(stage: str) -> Face:
    cllc = bridge_cg.STAGES[stage]
    inputs = ("v_out", "i_m", "v_m", "p_ff") if cllc else ("v_out", "i_m", "v_m", "v_other", "p_ff")
    u = "f" if cllc else "phi"
    step = f"back[0] = (double){stage}_step(&s, {_real(stage, len(inputs))});\n"
    step += "    back[1] = (double)s.i_ref;\n    back[2] = (double)s.limited;\n    back[3] = (double)s.u;"
    settle = f"{stage}_settle(&s, ({stage}_real)w[0], ({stage}_real)w[1]);"
    return Face(
        stage, bridge_cg.names(stage)[0], bridge_cg.header(stage), stage, ("xv", u), settle, "step", inputs, (u,),
        ("i_ref", "limited", u), step,
    )  # fmt: skip


def face(folder: str) -> Face:
    """The interface of the stage exported in `folder` (bus_boost, forming, forming3, or a bridge's)."""
    if folder == "bus_boost":
        return _boost()
    if folder == "forming":
        return _forming()
    if folder == "forming3":
        return _forming3()
    return _bridge(folder)


def hooks(f: Face) -> str:
    """c/own.c with this stage's tables: its header, its settle and its step."""
    tables = f"""#include "{f.header}"

#define N_IN {len(f.inputs)}
#define N_BACK {len(f.outputs) + len(f.reads)}
#define N_WARM {len(f.warm)}

static {f.prefix}_state s;

static void law_init(void) {{
    memset(&s, 0, sizeof s);
}}

static void law_warm(const double *w) {{
    (void)w;
    {f.settle}
}}

static void law_step(const double *v, double *back) {{
    {f.step}
}}
"""
    return hooked(tables)


def _flat(args: tuple) -> list[float]:
    out: list[float] = []
    for a in args:
        out.extend(float(x) for x in a) if isinstance(a, (tuple, list)) else out.append(float(a))
    return out


@dataclass
class Rows:
    """What a stage's controller was given and gave back, sample by sample: one row a call."""

    face: Face
    ts: float = 0.0
    rows: list[list[float]] = field(default_factory=list)

    def compared(self) -> list[str]:
        """The figures both runs are held to, in the order a difference is caused: what the
        controller was given, what it gave, and what the run read of it (a flag, or the angle
        that turns by whole numbers, left out: what they do shows on the outputs)."""
        kept = tuple(r for r in self.face.reads if r not in ("limited", "full", "free", "phase", *self.face.outputs))
        return [*self.face.inputs, *self.face.outputs, *kept]

    def kept(self, values: list[float], out: tuple, ctl: Any) -> None:
        n = len(values) + len(out)
        self.rows.append([*values, *(float(x) for x in out), *(float(getattr(ctl, r)) for r in self.compared()[n:])])

    def array(self) -> np.ndarray:
        return np.asarray(self.rows, dtype=float).reshape(-1, len(self.compared()))


def _gave(out: np.ndarray | tuple) -> float | tuple[float, ...]:
    return float(out[0]) if len(out) == 1 else tuple(float(x) for x in out)


def recording(kind: type, gains: Any, rows: Rows) -> Any:
    """The stage's own controller, keeping what it was given and gave in `rows`."""
    method = getattr(kind, rows.face.method)

    def stepped(self, *args):
        out = method(self, *args)
        rows.kept(_flat(args), out if isinstance(out, tuple) else (out,), self)
        return out

    made = type(f"Recorded{kind.__name__}", (kind,), {rows.face.method: stepped})(gains)
    rows.ts = float(gains.ts)
    return made


def standing(kind: type, gains: Any, link: Link, rows: Rows) -> Any:
    """The stage's controller with the user's C in place of its step: the C settled at the first
    step from what the run set the controller's figures to, then stepped over `link` each call,
    and what the run reads of the controller taken from what the C's state says."""
    f = rows.face
    n_out = len(f.outputs)

    def stepped(self, *args):
        if not self._begun:
            link.start({k: float(getattr(self, k)) for k in f.warm})
            self._begun = True
        values = _flat(args)
        back = link.step(values, len(rows.rows) * rows.ts)
        for k, name in enumerate(f.reads):
            setattr(self, name, type(getattr(self, name))(back[n_out + k]))
        out = _gave(back[:n_out])
        rows.kept(values, out if isinstance(out, tuple) else (out,), self)
        return out

    made = type(f"Own{kind.__name__}", (kind,), {f.method: stepped, "_begun": False})(gains)
    rows.ts = float(gains.ts)
    return made


def first_difference(ours: Rows, theirs: Rows) -> dict | None:
    """The first sample where a figure both runs have parts by more than AGREE of its full scale
    (its largest in our run, and at least 1 for what the controller gives: a duty cycle's), the
    figure nearest the cause where several
    part at once; one run ending before the other's end where they agree up to it. None where
    they agree throughout."""
    names, a, b = ours.compared(), ours.array(), theirs.array()
    n = min(a.shape[0], b.shape[0])
    outputs = np.array([name in ours.face.outputs for name in names])
    scale = np.maximum(np.max(np.abs(a), axis=0, initial=0.0), np.where(outputs, 1.0, 0.0))
    scale = np.where(scale > 0.0, scale, 1.0)
    share = np.abs(b[:n] - a[:n]) / scale
    past = np.argwhere(~(share <= AGREE))
    if past.size:
        k, j = (int(x) for x in past[0])
        return {"figure": names[j], "sample": k, "t": k * ours.ts, "ours": float(a[k, j]), "theirs": float(b[k, j]),
                "share": float(share[k, j]), "scale": float(scale[j])}  # fmt: skip
    if a.shape[0] != b.shape[0]:
        return {"figure": None, "sample": n, "t": n * ours.ts, "ours": None, "theirs": None, "share": None}
    return None
