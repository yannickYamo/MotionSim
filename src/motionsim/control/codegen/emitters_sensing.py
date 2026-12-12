"""The emitters of what is read and what is applied: the blocks of control/sensing.py (the
current and the shunt samplers, the position sensor, the Clarke and Park transforms and the
modulator), each written out as C the way its Python block steps. How an emitter writes is
said in emitters.py."""

from __future__ import annotations

from motionsim.control.codegen.unit import Unit
from motionsim.control.sensing import MIN_LOSS
from motionsim.engine.modulation import Pwm


def current_sampling(u: Unit) -> None:
    """sensing.CurrentSampling (noise is refused before: it is the simulated sensor's)."""
    if u.block._plain:
        u.code(u.step, "out_i_a = in_i_a;\nout_i_b = in_i_b;\nout_i_c = in_i_c;")
        return
    gain, offset = u.param("gain_error"), u.param("offset")
    step = u.derived("step", u.block._step, "A", "the converter's step, 2·full_scale / 2^bits (0: none)")
    top = u.param("full_scale")
    read = "if ($step) { $v = ms_clip(MS_RINT($v / $step) * $step, -$top, $top); }"
    u.code(
        u.step,
        f"""
ms_real a = (MS_C(1.0) + $gain) * in_i_a + $offset, bb = in_i_b;
{read.replace("$v", "a")}
{read.replace("$v", "bb")}
out_i_a = a;
out_i_b = bb;
out_i_c = -a - bb;
""",
        gain=gain,
        offset=offset,
        step=step,
        top=top,
    )


# One shunt in the DC link: which leg each of the two readings of a period is the current of.
SHUNT_SINGLE = """
/* One shunt in the DC link: in each active vector the leg alone in its state; two high, the
 * third's current reversed. A vector shorter than the window reads nothing. */
ms_real dc[2] = {in_i_dc_1, in_i_dc_2}, span[2] = {in_span_1, in_span_2};
int vec[2] = {(int)MS_RINT(in_vector_1), (int)MS_RINT(in_vector_2)};
for (int r = 0; r < 2; r++) {
    int s = vec[r], high = 0, alone = -1, low = -1;
    if (s == 0 || s == 7 || span[r] <= MS_C(0.0) || span[r] < $window * (MS_C(1.0) - MS_C(1e-5))) continue;
    for (int x = 0; x < 3; x++) { if ((s >> x) & 1) { high++; alone = x; } else if (low < 0) { low = x; } }
    if (high == 1) { SH_TAKE(alone, SH_READ(dc[r], $step, $top)); } else { SH_TAKE(low, -SH_READ(dc[r], $step, $top)); }
}"""

# Three shunts under the low switches: the two legs read this period.
SHUNT_THREE_LEGS = """
/* Three under the low switches: the two with the longest windows (the first, of equal ones). */
ms_real w[3] = {in_window_a, in_window_b, in_window_c};
int first = 0, second;
for (int x = 1; x < 3; x++) { if (w[x] > w[first]) first = x; }
second = first == 0 ? 1 : 0;
for (int x = 0; x < 3; x++) { if (x != first && w[x] > w[second]) second = x; }
int legs[2] = {first, second};"""

# Two shunts under the low switches: the two legs read this period.
SHUNT_TWO_LEGS = """
/* Two under the low switches, of phases a and b. */
ms_real w[3] = {in_window_a, in_window_b, in_window_c};
int legs[2] = {0, 1};"""

# Shunts under the low switches: each of the two legs read where its window is long enough.
SHUNT_LEG_READS = """
for (int r = 0; r < 2; r++) {
    int x = legs[r];
    if (w[x] >= $window * (MS_C(1.0) - MS_C(1e-5))) SH_TAKE(x, SH_READ(cur[x], $step, $top));
}"""

# What every arrangement of shunts starts with: the readings' places and how one is taken.
SHUNT_READINGS = """
/* A phase read is quantised to the converter; two read make the third; one or none read keeps
 * the last reading of the others, moved to sum to nought (held = 1). */
ms_real cur[3] = {in_i_a, in_i_b, in_i_c}, got[3] = {0, 0, 0}, out[3];
int have[3] = {0, 0, 0}, order[3], n = 0;
#define SH_READ(v, st, tp) ((st) ? ms_clip(MS_RINT((v) / (st)) * (st), -(tp), (tp)) : (v))
#define SH_TAKE(x, v) do { if (!have[x]) { order[n++] = (x); } got[x] = (v); have[x] = 1; } while (0)
"""

# What every arrangement ends with: the three currents made of what was read and what was kept.
SHUNT_CURRENTS = """
if (b->have_last && in_skip > MS_C(0.5)) {
    /* No reading is due at this interrupt: the last is worked on, and no miss is counted. */
    out_i_a = b->last[0]; out_i_b = b->last[1]; out_i_c = b->last[2]; out_held = MS_C(0.0);
} else if (!b->have_last) {
    /* The first instant: no period before, nothing to keep. */
    ms_real ra = have[0] ? got[0] : SH_READ(cur[0], $step, $top);
    ms_real rb = have[1] ? got[1] : SH_READ(cur[1], $step, $top);
    b->last[0] = ra; b->last[1] = rb; b->last[2] = -ra - rb; b->have_last = 1;
    out_i_a = b->last[0]; out_i_b = b->last[1]; out_i_c = b->last[2]; out_held = MS_C(0.0);
} else if (n >= 2) {
    int k0 = order[0], k1 = order[1], third = 0;
    while (third == k0 || third == k1) third++;
    out[0] = out[1] = out[2] = MS_C(0.0);
    out[k0] = got[k0]; out[k1] = got[k1];
    out[third] = -out[k0] - out[k1];
    b->last[0] = out[0]; b->last[1] = out[1]; b->last[2] = out[2];
    out_i_a = out[0]; out_i_b = out[1]; out_i_c = out[2]; out_held = MS_C(0.0);
} else {
    int free_n = 0;
    ms_real excess;
    for (int x = 0; x < 3; x++) { out[x] = have[x] ? got[x] : b->last[x]; if (!have[x]) free_n++; }
    excess = (out[0] + out[1] + out[2]) / (ms_real)free_n;
    for (int x = 0; x < 3; x++) { if (!have[x]) out[x] -= excess; }
    b->last[0] = out[0]; b->last[1] = out[1]; b->last[2] = out[2];
    out_i_a = out[0]; out_i_b = out[1]; out_i_c = out[2]; out_held = MS_C(1.0);
}
#undef SH_READ
#undef SH_TAKE
"""


def _shunts_read(shunts: str) -> str:
    """The C that takes this period's readings, for one shunt in the link, or two or three
    under the low switches."""
    if shunts == "single":
        return SHUNT_SINGLE
    return (SHUNT_THREE_LEGS if shunts == "three" else SHUNT_TWO_LEGS) + SHUNT_LEG_READS


def shunt_sampling(u: Unit) -> None:
    """sensing.ShuntSampling (noise is refused before, as the current sensor's). The timer's shift
    (sensing.shifted) is the PWM timer's, where its compare values are written: not in this unit."""
    shunts = u.choice("shunts")
    window = u.param("window")
    step = u.derived("step", u.block._step, "A", "the converter's step, 2·full_scale / 2^bits (0: none)")
    top = u.param("full_scale")
    u.fields += ["ms_real last[3];", "int have_last;"]
    u.code(u.reset, "b->have_last = 0;")
    u.code(u.step, SHUNT_READINGS + _shunts_read(shunts) + SHUNT_CURRENTS, window=window, step=step, top=top)


COUNTING = """/* An encoder's count of a shaft angle in counts: whole, 0 to n - 1 (sensing.encoder_count). */
static unsigned long NAME_count(ms_real counted, ms_real n) {
    ms_real k = MS_FMOD(MS_FLOOR(counted), n);
    return (unsigned long)(k < MS_C(0.0) ? k + n : k);
}
"""


def position_sensing(u: Unit) -> None:
    """sensing.PositionSensing. The sensor itself is the caller's: the angle comes within half a
    turn of nought as a sensor gives it (sensing.sensed_angle), or an encoder's count
    (in->encoder_count, sensing.encoder_count), and the block takes it from there."""
    if u.p["sensor"] == "ideal":
        u.choice("sensor")
        u.code(u.step, "out_theta = in_theta;\nout_omega_m = in_omega_m;\nout_omega_e = CTX_PP * in_omega_m;")
        return
    u.choice("sensor")
    late, window = u.block._late + 1, u.block._window + 1
    count = u.derived("count", u.block._count, "rad", "a count of the encoder, 2π / counts")
    turn = u.derived("turn", u.block._turn, "rad", "the shaft's angle an electrical turn is, 2π / pole pairs")
    counts = u.param("counts")
    u.counts = u.spec.inputs.get("theta") == "plant.theta_e"
    # Counted from another wire than the plant's angle, the count is made here as the sensor would.
    read = "in->encoder_count" if u.counts else f"{u.name}_count(in_theta / CTX_PP / {count}, {counts})"
    if not u.counts:
        u.helpers.append(COUNTING.replace("NAME", u.name))
    u.fields += [
        f"unsigned long line[{late}];",
        "int line_n, line_head;",
        f"ms_real seen[{window}];",
        f"unsigned seen_turns[{window}];",
        "int seen_n, seen_head;",
        "ms_real last;",
        "unsigned turns;",
        "int has_last;",
    ]
    u.code(u.reset, "b->line_n = b->line_head = b->seen_n = b->seen_head = b->has_last = 0;\nb->turns = 0u;")
    u.code(
        u.step,
        """
/* The delay line of the count (the latency) and the window the speed is taken over. */
ms_real read, speed;
int span, at, newest;
if (b->line_n < $late) { b->line[(b->line_head + b->line_n) % $late] = $read; b->line_n++; }
else { b->line[b->line_head] = $read; b->line_head = (b->line_head + 1) % $late; }
read = (ms_real)b->line[b->line_head] * $count;
/* The count wraps at a turn of the shaft: whole electrical turns between two samples are taken back
   out. They are counted whole, apart from the angle (added to it they would grow without end,
   and single precision would lose the angle's digits); the count may wrap, its differences hold. */
if (b->has_last) b->turns -= (unsigned)(int)MS_FLOOR((read - b->last) / $turn + MS_C(0.5));
b->last = read; b->has_last = 1;
if (b->seen_n < $window) { at = (b->seen_head + b->seen_n) % $window; b->seen_n++; }
else { at = b->seen_head; b->seen_head = (b->seen_head + 1) % $window; }
b->seen[at] = read; b->seen_turns[at] = b->turns;
span = b->seen_n - 1;
newest = (b->seen_head + b->seen_n - 1) % $window;
speed = span ? ((b->seen[newest] - b->seen[b->seen_head])
                + (ms_real)(int)(b->seen_turns[newest] - b->seen_turns[b->seen_head]) * $turn) / ((ms_real)span * CTX_TS)
             : in_omega_m;
out_theta = CTX_PP * read;
out_omega_m = speed;
out_omega_e = CTX_PP * speed;
""",
        late=str(late),
        window=str(window),
        read=read,
        count=count,
        turn=turn,
    )


def clarke(u: Unit) -> None:
    """sensing.Clarke."""
    u.code(u.step, "out_alpha = (MS_C(2.0) * in_a - in_b - in_c) / MS_C(3.0);\nout_beta = (in_b - in_c) / MS_SQRT3;")


def park(u: Unit) -> None:
    """sensing.Park."""
    u.code(
        u.step,
        """
ms_real c = MS_COS(in_theta), sn = MS_SIN(in_theta);
out_d = in_alpha * c + in_beta * sn;
out_q = in_beta * c - in_alpha * sn;
""",
    )


def inverse_park(u: Unit) -> None:
    """sensing.InversePark."""
    u.code(
        u.step,
        """
ms_real angle = in_theta + $adv * in_omega_e * CTX_TS;
ms_real c = MS_COS(angle), sn = MS_SIN(angle);
out_alpha = in_d * c - in_q * sn;
out_beta = in_d * sn + in_q * c;
""",
        adv=u.param("advance"),
    )


ZERO_SEQUENCE = {
    Pwm.sine: "shift = MS_C(0.0);",
    Pwm.space_vector: "shift = -MS_C(0.5) * (hi + lo);",
    Pwm.third_harmonic: "shift = m / 6 * MS_SIN(3 * MS_ATAN2(in_alpha, -in_beta));",
    Pwm.discontinuous_high: "shift = 1 - hi;",
    Pwm.discontinuous_low: "shift = -1 - lo;",
    Pwm.discontinuous: "shift = MS_FABS(hi) > MS_FABS(lo) ? 1 - hi : -1 - lo;",
}


def _fixed_shift(pwm: Pwm) -> str:
    """The shift of a fixed modulation, and which leg it holds to which rail."""
    if pwm is Pwm.sine:
        return "shift = MS_C(0.0);"
    if pwm is Pwm.space_vector:
        return "shift = -MS_C(0.5) * (hi + lo);"
    return (
        ZERO_SEQUENCE[pwm]
        + "\nif (shift == MS_C(1.0) - hi) clamped = (ms_real)(ihi + 1);"
        + "\nelse if (shift == MS_C(-1.0) - lo) clamped = (ms_real)(-ilo - 1);"
    )


def modulator(u: Unit) -> None:
    """sensing.Modulator, with the least-loss clamp (discontinuous-min-loss)."""
    pwm = u.choice("pwm")
    min_loss = pwm == MIN_LOSS
    fixed = Pwm.space_vector if min_loss else Pwm(pwm)
    threshold, advance = u.param("threshold"), u.param("advance")
    test = "in_clamp > MS_C(0.0)" + (f" || m >= {threshold}" if min_loss else "")
    u.code(
        u.step,
        """
ms_real half = MS_C(0.5) * in_v_dc;
ms_real ua = in_alpha / half;
ms_real ub = (-MS_C(0.5) * in_alpha + MS_C(0.5) * MS_SQRT3 * in_beta) / half;
ms_real uc = (-MS_C(0.5) * in_alpha - MS_C(0.5) * MS_SQRT3 * in_beta) / half;
ms_real m = MS_HYPOT(in_alpha, in_beta) / half;
ms_real u3[3], asked[3], shift, clamped = MS_C(0.0), hi, lo;
int ihi = 0, ilo = 0, k, cut = 0;
u3[0] = ua; u3[1] = ub; u3[2] = uc;
/* The highest and the lowest reference, the first of equals as Python's max and min take it. */
for (k = 1; k < 3; k++) { if (u3[k] > u3[ihi]) ihi = k; if (u3[k] < u3[ilo]) ilo = k; }
hi = u3[ihi];
lo = u3[ilo];
if ($test) {
    ms_real ia = in_i_a, ib = in_i_b, ic = in_i_c, size_hi, size_lo, i3[3];
    ms_real turn = $advance * in_omega_e * CTX_TS;
    if (turn) {
        /* The currents as they will stand when these duty cycles are applied. */
        ms_real i_alpha = (MS_C(2.0) * ia - ib - ic) / MS_C(3.0), i_beta = (ib - ic) / MS_SQRT3;
        ms_real cs = MS_COS(turn), sn = MS_SIN(turn);
        ms_real ra = i_alpha * cs - i_beta * sn, rb = i_alpha * sn + i_beta * cs;
        ia = ra;
        ib = -MS_C(0.5) * ra + MS_C(0.5) * MS_SQRT3 * rb;
        ic = -MS_C(0.5) * ra - MS_C(0.5) * MS_SQRT3 * rb;
    }
    i3[0] = ia; i3[1] = ib; i3[2] = ic;
    size_hi = MS_FABS(i3[ihi]);
    size_lo = MS_FABS(i3[ilo]);
    if (size_hi == size_lo) { size_hi = MS_FABS(hi); size_lo = MS_FABS(lo); }
    if (size_hi >= size_lo) { shift = MS_C(1.0) - hi; clamped = (ms_real)(ihi + 1); }
    else { shift = MS_C(-1.0) - lo; clamped = (ms_real)(-ilo - 1); }
} else {
$fixed
}
for (k = 0; k < 3; k++) {
    asked[k] = MS_C(0.5) * (MS_C(1.0) + u3[k] + shift);
    if (asked[k] < -MS_ROUNDING || asked[k] > MS_C(1.0) + MS_ROUNDING) cut = 1;
}
/* The held leg is the rail itself, written and not worked out. */
if (clamped) asked[(int)MS_FABS(clamped) - 1] = clamped > 0 ? MS_C(1.0) : MS_C(0.0);
out_d_a = ms_on_rail(ms_clip(asked[0], MS_C(0.0), MS_C(1.0)));
out_d_b = ms_on_rail(ms_clip(asked[1], MS_C(0.0), MS_C(1.0)));
out_d_c = ms_on_rail(ms_clip(asked[2], MS_C(0.0), MS_C(1.0)));
out_m = m;
out_clamped = clamped;
out_limited = (ms_real)cut;
""",
        test=test,
        advance=advance,
        fixed="    " + _fixed_shift(fixed).replace("\n", "\n    "),
    )
