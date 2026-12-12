"""The three-level output's and the T-type front end's controllers as C, and their replay.

The C is each controller of `control/three_level_loops.py` line for line, with the gains tuned
for the design written in as constants. The replay (`power_loops.replay`, with these
controllers) feeds it the samples the simulation's controller was given and holds the
references it gives back to the simulation's: in double precision to the last bit, in single
to a share of full scale.
"""

from __future__ import annotations

from motionsim.control.codegen import front_end as fe_cg
from motionsim.control.codegen.power_loops import _FORMING, _c, _defines
from motionsim.control.codegen.power_loops import replay as _replay
from motionsim.control.codegen.unit import said
from motionsim.control.power_loops import RAD_PER_STEP
from motionsim.control.three_level_loops import Forming3Controller, Forming3Gains, TGains

# Each controller's files: its header, its source, its harness and the run's samples.
FORMING3 = ("motionsim_forming3.h", "motionsim_forming3.c", "forming3_replay.c", "forming3_replay_data.txt")
T_TYPE = ("motionsim_t_type.h", "motionsim_t_type.c", "t_type_replay.c", "t_type_replay_data.txt")
# What `replay` compiles: each controller's folder, its files and the name of its real type.
CONTROLLERS = (("forming3", FORMING3, "TL_REAL"), ("t_type", T_TYPE, "TT_REAL"))


def _levels(prefix: str) -> str:
    """The three-level modulation and the neutral point's balance, as `three_level_loops.levels`."""
    return """
static pfx_real pfx_sgn(pfx_real x) {
  return x > (pfx_real)0.0 ? (pfx_real)1.0 : (x < (pfx_real)0.0 ? (pfx_real)-1.0 : (pfx_real)0.0);
}

/* A leg's voltage to the middle as a share of half the bus, held to [-1, 1]. */
static pfx_real pfx_level(pfx_real x, pfx_real half, int *within) {
  pfx_real r = x / half;
  pfx_real held = pfx_clamp(r, (pfx_real)-1.0, (pfx_real)1.0);
  if (held != r) *within = 0;
  return held;
}

/* Each leg's reference from the voltage asked of it (to the neutral of the three), the currents
   out of the legs, the two halves and what the balance reads (updated here): centred
   between the rails, a common offset from the halves' difference added (over the legs' current
   summed by the sign of each reference, scaled down where it is small, held to its limit), then
   each a share of half the bus. Returns 1 where no leg met a limit. */
static int pfx_levels(const pfx_real v[3], const pfx_real i_out[3], pfx_real up, pfx_real low,
                      pfx_real read[2], pfx_real ref[3]) {
  pfx_real mid = (pfx_real)-0.5 * (pfx_max3(v[0], v[1], v[2]) + pfx_min3(v[0], v[1], v[2]));
  pfx_real xa = v[0] + mid;
  pfx_real xb = v[1] + mid;
  pfx_real xc = v[2] + mid;
  pfx_real flow = pfx_sgn(xa) * i_out[0] + pfx_sgn(xb) * i_out[1] + pfx_sgn(xc) * i_out[2];
  pfx_real square, knee, k, off, half;
  read[0] = read[0] + PFX_A_NP * (up - low - read[0]);
  read[1] = read[1] + PFX_A_NP * (flow - read[1]);
  square = read[1] * read[1];
  knee = PFX_S_KNEE * PFX_S_KNEE;
  k = read[1] / (square > knee ? square : knee);
  off = pfx_clamp(PFX_KP_NP * read[0] * k, -PFX_NP_LIMIT, PFX_NP_LIMIT);
  int fa = 1, fb = 1, fc = 1;
  half = (pfx_real)0.5 * (up + low);
  ref[0] = pfx_level(xa + off, half, &fa);
  ref[1] = pfx_level(xb + off, half, &fb);
  ref[2] = pfx_level(xc + off, half, &fc);
  return fa && fb && fc;
}
""".replace("pfx_", f"{prefix}_").replace("PFX_", f"{prefix.upper()}_")


def _run_harness(header: str, prefix: str, columns: tuple[int, int], call: str, before: str = "") -> str:
    """A replay harness: rows of `columns` (inputs, outputs) after a first line of the count;
    each sample's outputs held to the recorded ones. `call` steps the controller from in[] into
    out[]; `before` reads what the first line holds past the count and settles the controller."""
    return (
        f'#include "{header}"\n#include <math.h>\n#include <stdio.h>\n#include <stdlib.h>\n\n'
        f"#define N_IN {columns[0]}\n#define N_OUT {columns[1]}\n\n"
        "int main(int argc, char **argv) {\n"
        f"  FILE *f; double tolerance, worst = 0.0; long n = 0, rows = 0; int bad = 0; {prefix}_state s;\n"
        "  if (argc < 3) return 2;\n"
        '  f = fopen(argv[1], "r"); if (!f) return 2;\n'
        "  tolerance = atof(argv[2]);\n"
        '  if (fscanf(f, "%ld", &rows) != 1) return 2;\n'
        f"{before}"
        "  for (;;) {\n"
        "    double in[N_IN], want[N_OUT], out[N_OUT], off; int j;\n"
        '    if (fscanf(f, "%lf", &in[0]) != 1) break;\n'
        '    for (j = 1; j < N_IN; j++) if (fscanf(f, "%lf", &in[j]) != 1) return 2;\n'
        '    for (j = 0; j < N_OUT; j++) if (fscanf(f, "%lf", &want[j]) != 1) return 2;\n'
        f"{call}"
        "    for (j = 0; j < N_OUT; j++) {\n"
        "      off = fabs(out[j] - want[j]);\n"
        "      if (!(off <= tolerance)) bad = 1;\n"
        "      if (off > worst) worst = off;\n"
        "    }\n"
        "    n++;\n"
        "  }\n"
        "  fclose(f);\n"
        "  if (n != rows || n == 0) bad = 1;\n"
        '  printf("{\\"passed\\": %s, \\"samples\\": %ld, \\"rows\\": %ld, "\n'
        '         "\\"worst\\": %.3g, \\"tolerance\\": %.0e}\\n",\n'
        '         bad ? "false" : "true", n, rows, worst, tolerance);\n'
        "  return bad ? 1 : 0;\n"
        "}\n"
    )


def _rows(head: str, recorded_in: list, recorded_out: list) -> str:
    rows = [head]
    rows += [" ".join(repr(float(x)) for x in (*a, *b)) for a, b in zip(recorded_in, recorded_out, strict=True)]
    return "\n".join(rows) + "\n"


# ---------------------------------------------------------------------------------------------
# The unit's output on three-level legs.


def forming3_header() -> str:
    return (
        "/* The three-level output's controller: generated by MotionSim for one design. */\n"
        "#ifndef MOTIONSIM_FORMING3_H\n#define MOTIONSIM_FORMING3_H\n\n"
        "#include <stdint.h>\n\n#ifndef TL_REAL\n#define TL_REAL double\n#endif\ntypedef TL_REAL tl_real;\n\n"
        "typedef struct {\n"
        "  uint32_t phase;   /* the angle of the voltage made, in 2^-32 turns */\n"
        "  tl_real xvd, xvq; /* the voltage loop's integrators, A */\n"
        "  tl_real xid, xiq; /* the current loop's integrators, V */\n"
        "  int limited;      /* the current asked for is at its limit: the voltage gives way */\n"
        "  int full;         /* the voltage asked for is more than the bus gives */\n"
        "  int free;         /* no leg's reference met its limit */\n"
        "  tl_real read[2];  /* the balance's filters: the upper half over the lower, V; the flow, A */\n"
        "} tl_state;\n\n"
        "void tl_settle(tl_state *s);\n"
        "/* Every sample: each leg's reference, from -1 (the bus's bottom) through 0 (its middle) to 1\n"
        "   (its top), from the capacitor voltages to neutral (V), the inductor currents and the load\n"
        "   currents (A), and the bus's upper and lower halves (V). Over 0 the leg goes between the top\n"
        "   and the middle for that share of the period, under it between the middle and the bottom. */\n"
        "void tl_step(tl_state *s, const tl_real v_c[3], const tl_real i_l[3], const tl_real i_o[3],\n"
        "             tl_real v_up, tl_real v_low, tl_real ref[3]);\n"
        "\n#endif\n"
    )


def _forming3_body() -> str:
    """The two-level forming controller's C up to the voltage asked, on this prefix, then the
    three-level modulation in place of its duty cycles."""
    common = _FORMING.replace("gf_", "tl_").replace("GF_", "TL_")
    head, _, rest = common.partition("void tl_step(")
    loops = rest[rest.index("  tl_dq(v_c") : rest.index("  /* Centred between the rails")]
    settle = head.replace(
        "  s->full = 0;\n}", "  s->full = 0;\n  s->free = 1;\n  s->read[0] = s->read[1] = (tl_real)0.0;\n}"
    )
    return (
        settle
        + _levels("tl")
        + "\nvoid tl_step(tl_state *s, const tl_real v_c[3], const tl_real i_l[3], const tl_real i_o[3],\n"
        "             tl_real v_up, tl_real v_low, tl_real ref[3]) {\n"
        "  double theta = (double)s->phase * TL_RAD_PER_STEP;\n"
        "  tl_real c = (tl_real)cos(theta), sn = (tl_real)sin(theta);\n"
        "  tl_real v_bus = v_up + v_low;\n"
        "  tl_real vd, vq, id, iq, od, oq, ed, eq, wc, rd, rq, size, wl, erd, erq, ud, uq, most, big;\n"
        "  tl_real va, vbe, v[3];\n" + loops + "  va = c * ud - sn * uq;\n"
        "  vbe = sn * ud + c * uq;\n"
        "  v[0] = va;\n"
        "  v[1] = (tl_real)-0.5 * va + (tl_real)0.5 * TL_SQRT3 * vbe;\n"
        "  v[2] = (tl_real)-0.5 * va - (tl_real)0.5 * TL_SQRT3 * vbe;\n"
        "  s->free = tl_levels(v, i_l, v_up, v_low, s->read, ref);\n"
        "  s->phase = s->phase + TL_TURN; /* wraps at a whole turn, as unsigned arithmetic does */\n"
        "}\n"
    )


def forming3_source(g: Forming3Gains, lines: list[str]) -> str:
    about = "\n".join(f" * {said(line)}" for line in lines)
    figures = {k: v for k, v in g.figures().items() if k != "ts"}
    return (
        f"/* The three-level output's controller, generated by MotionSim.\n{about}\n */\n"
        f'#include "{FORMING3[0]}"\n#include <math.h>\n\n/* The sample period, s. */\n#define TL_TS {_c(g.ts)}\n'
        f"/* The angle's step a sample, in 2^-32 turns, and a 2^-32 turn in rad. */\n"
        f"#define TL_TURN {Forming3Controller(g).turn}u\n#define TL_RAD_PER_STEP {_c(RAD_PER_STEP)}\n"
        f"{_defines('TL', 'tl_real', figures)}\n{_forming3_body()}"
    )


def forming3_harness() -> str:
    """The replay: every recorded sample given to the C, its references held to the recorded ones."""
    call = (
        "    { tl_real v[3], i[3], o[3], r[3];\n"
        "      for (j = 0; j < 3; j++) {\n"
        "        v[j] = (tl_real)in[j]; i[j] = (tl_real)in[3 + j]; o[j] = (tl_real)in[6 + j];\n"
        "      }\n"
        "      tl_step(&s, v, i, o, (tl_real)in[9], (tl_real)in[10], r);\n"
        "      for (j = 0; j < 3; j++) out[j] = (double)r[j]; }\n"
    )
    return _run_harness(FORMING3[0], "tl", (11, 3), call, "  tl_settle(&s);\n")


def forming3_files(g: Forming3Gains, recorded: dict, lines: list[str]) -> dict[str, str]:
    """The three-level output's part of a bundle: relative path -> text. recorded: a run's
    samples (`Forming3.ac.recorded`), from the controller at rest."""
    return {
        f"forming3/{FORMING3[0]}": forming3_header(),
        f"forming3/{FORMING3[1]}": forming3_source(g, lines),
        f"forming3/{FORMING3[2]}": forming3_harness(),
        f"forming3/{FORMING3[3]}": _rows(str(len(recorded["in"])), recorded["in"], recorded["out"]),
    }


# ---------------------------------------------------------------------------------------------
# A drive's active front end on T-type legs.


def t_type_header(g: TGains) -> str:
    return (
        "/* The T-type front end's controller: generated by MotionSim for one design. */\n"
        "#ifndef MOTIONSIM_T_TYPE_H\n#define MOTIONSIM_T_TYPE_H\n\n"
        "#ifndef TT_REAL\n#define TT_REAL double\n#endif\ntypedef TT_REAL tt_real;\n\n"
        f"/* The fast loop's period, s, and how many of them make one of the slow loop's. */\n"
        f"#define TT_TS {_c(g.ts)}\n#define TT_SLOW_EVERY {g.slow}\n\n"
        "typedef struct {\n"
        "  tt_real x1, x2; /* the notch's state (unused on three phases) */\n"
        "  tt_real xv;     /* the link loop's integrator, W */\n"
        "  tt_real p;      /* the power asked of the mains, W */\n"
        "  tt_real ms;     /* the mains voltage's mean square (unused on three phases) */\n"
        "  tt_real xi;     /* unused on three phases */\n"
        "  tt_real theta, w, xw, xd, xq, ed; /* the mains' angle and the two axes */\n"
        "  tt_real read[2]; /* the balance's filters: the upper half over the lower, V; the flow, A */\n"
        "} tt_state;\n\n"
        "/* Start as a stage that has been holding the link at v_dc with p drawn from it. */\n"
        "void tt_settle(tt_state *s, tt_real v_dc, tt_real p);\n"
        "/* Once every TT_SLOW_EVERY samples, before the fast loop: the link's loop, on the whole link\n"
        "   (both halves). p_ff is the power the motor's control is about to draw from the link, W.\n"
        "   Returns the power asked of the mains. */\n"
        "tt_real tt_slow(tt_state *s, tt_real v_dc, tt_real p_ff);\n"
        "/* Every sample: each leg's reference, from -1 (the link's bottom) through 0 (its middle) to 1\n"
        "   (its top), from the mains voltages to neutral (V), the line currents into the stage (A) and\n"
        "   the link's upper and lower halves (V). */\n"
        "void tt_fast3l(tt_state *s, const tt_real e[3], const tt_real i[3], tt_real v_up, tt_real v_low,\n"
        "               tt_real ref[3]);\n"
        "\n#endif\n"
    )


_T_TYPE = """
#define TT_SQRT3 ((tt_real)1.7320508075688772)
#define TT_TWO_PI ((tt_real)6.2831853071795862)

static tt_real tt_max3(tt_real a, tt_real b, tt_real c) { tt_real m = a > b ? a : b; return m > c ? m : c; }
static tt_real tt_min3(tt_real a, tt_real b, tt_real c) { tt_real m = a < b ? a : b; return m < c ? m : c; }
LEVELS
void tt_fast3l(tt_state *s, const tt_real e[3], const tt_real i[3], tt_real v_up, tt_real v_low,
               tt_real ref[3]) {
  tt_real e_al = ((tt_real)2.0 * e[0] - e[1] - e[2]) / (tt_real)3.0;
  tt_real e_be = (e[1] - e[2]) / TT_SQRT3;
  tt_real i_al = ((tt_real)2.0 * i[0] - i[1] - i[2]) / (tt_real)3.0;
  tt_real i_be = (i[1] - i[2]) / TT_SQRT3;
  tt_real c = (tt_real)cos((double)s->theta), sn = (tt_real)sin((double)s->theta);
  tt_real e_d = c * e_al + sn * e_be;
  tt_real e_q = -sn * e_al + c * e_be;
  tt_real i_d = c * i_al + sn * i_be;
  tt_real i_q = -sn * i_al + c * i_be;
  tt_real floor_ed, lock, id_ref, err_d, err_q, wl, v_d, v_q, v_al, v_be, v[3], out[3];
  /* The loop that follows the mains' angle: the voltage has no part across it once locked. */
  s->ed = s->ed + (tt_real)0.01 * (e_d - s->ed);
  floor_ed = s->ed > (tt_real)1.0 ? s->ed : (tt_real)1.0;
  lock = e_q / floor_ed;
  s->w = TT_W0 + TT_KP_PLL * lock + s->xw;
  s->xw = s->xw + TT_KI_PLL * lock;
  id_ref = s->p / ((tt_real)1.5 * floor_ed);
  id_ref = tt_clamp(id_ref, TT_RETURNS ? -TT_I_MAX : (tt_real)0.0, TT_I_MAX);
  err_d = id_ref - i_d;
  err_q = -i_q;
  wl = s->w * TT_INDUCTANCE;
  v_d = e_d - (TT_KP_I * err_d + s->xd) + wl * i_q;
  v_q = e_q - (TT_KP_I * err_q + s->xq) - wl * i_d;
  v_al = c * v_d - sn * v_q;
  v_be = sn * v_d + c * v_q;
  v[0] = v_al;
  v[1] = (tt_real)-0.5 * v_al + (tt_real)0.5 * TT_SQRT3 * v_be;
  v[2] = (tt_real)-0.5 * v_al - (tt_real)0.5 * TT_SQRT3 * v_be;
  /* The currents out of the legs: the line currents flow into the stage. */
  out[0] = -i[0];
  out[1] = -i[1];
  out[2] = -i[2];
  if (tt_levels(v, out, v_up, v_low, s->read, ref)) {
    s->xd = s->xd + TT_KI_I * err_d;
    s->xq = s->xq + TT_KI_I * err_q;
  }
  s->theta = s->theta + s->w * (tt_real)TT_TS;
  if (s->theta > TT_TWO_PI) s->theta = s->theta - TT_TWO_PI;
}
"""


def t_type_source(g: TGains, v_peak: float, lines: list[str]) -> str:
    about = "\n".join(f" * {said(line)}" for line in lines)
    defines = fe_cg._defines(g, v_peak).replace("FE_", "TT_").replace("fe_real", "tt_real")
    common = fe_cg._COMMON.replace("fe_", "tt_").replace("FE_", "TT_")
    common = common.replace(
        "  s->ed = TT_V_PEAK;\n}", "  s->ed = TT_V_PEAK;\n  s->read[0] = s->read[1] = (tt_real)0.0;\n}"
    )
    assert "s->read" in common
    return (
        f"/* The T-type front end's controller, generated by MotionSim.\n{about}\n */\n"
        f'#include "{T_TYPE[0]}"\n#include <math.h>\n\n{defines}\n{common}' + _T_TYPE.replace("LEVELS", _levels("tt"))
    )


def t_type_harness() -> str:
    """The replay: from the settled state the first line gives, every recorded sample given to
    the C: the slow loop where it ran (the power it asks held to the recorded one, as a share of
    the most it asks), then each leg's reference held to the recorded one."""
    before = (
        "  { double v0, p0;\n"
        '    if (fscanf(f, "%lf %lf %lf", &v0, &p0, &p_scale) != 3) return 2;\n'
        "    tt_settle(&s, (tt_real)v0, (tt_real)p0); }\n"
    )
    call = (
        "    if (in[0] != 0.0) {\n"
        "      off = fabs((double)tt_slow(&s, (tt_real)in[1] + (tt_real)in[2], (tt_real)in[3]) - in[4]) / p_scale;\n"
        "      if (!(off <= tolerance)) bad = 1;\n"
        "      if (off > worst) worst = off;\n"
        "    }\n"
        "    { tt_real e[3], i[3], r[3];\n"
        "      for (j = 0; j < 3; j++) { e[j] = (tt_real)in[5 + j]; i[j] = (tt_real)in[8 + j]; }\n"
        "      tt_fast3l(&s, e, i, (tt_real)in[1], (tt_real)in[2], r);\n"
        "      for (j = 0; j < 3; j++) out[j] = (double)r[j]; }\n"
    )
    text = _run_harness(T_TYPE[0], "tt", (11, 3), call, before)
    return text.replace("double tolerance, worst = 0.0;", "double tolerance, p_scale = 1.0, worst = 0.0;")


def t_type_files(g: TGains, v_peak: float, recorded: dict, start: tuple[float, float], lines: list[str]) -> dict:
    """The T-type front end's part of a bundle: relative path -> text. recorded: a run's samples
    (`TLinked.link.recorded`); start: the link and the power the run was settled at (V, W)."""
    k = recorded
    ins = [(k["slow"][j], k["up"][j], k["low"][j], k["p_ff"][j], k["p"][j], *k["in"][j]) for j in range(len(k["slow"]))]
    head = f"{len(ins)} {float(start[0])!r} {float(start[1])!r} {float(g.p_max)!r}"
    return {
        f"t_type/{T_TYPE[0]}": t_type_header(g),
        f"t_type/{T_TYPE[1]}": t_type_source(g, v_peak, lines),
        f"t_type/{T_TYPE[2]}": t_type_harness(),
        f"t_type/{T_TYPE[3]}": _rows(head, ins, k["out"]),
    }


def replay(files_at: dict[str, str]) -> dict:
    """Compile each of these controllers in the bundle with its harness in both precisions and
    run it on its run's samples, as `power_loops.replay` does."""
    return _replay(files_at, CONTROLLERS)
