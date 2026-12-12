"""The emitters of the current loop: the current reference with its field weakening, and the
regulators that turn a current asked into a voltage (regulators.CurrentPi and
discrete.CurrentDiscrete), each written out as C the way its Python block steps. How an
emitter writes is said in emitters.py."""

from __future__ import annotations

import math

from motionsim.control.codegen.unit import Unit


def voltage_feedback_fw(u: Unit) -> None:
    """regulators.VoltageFeedbackFw."""
    ctx = u.ctx
    names = {
        "headroom": u.param("headroom"),
        "bw": u.param("bandwidth"),
        "limit": u.param("i_limit"),
        "reach": u.derived(
            "reach", ctx.pwm.max_modulation_index * 0.5, "", "the most phase voltage a volt of DC gives"
        ),
        "floor": u.derived("floor", -ctx.psi / ctx.ld, "A", "−ψ/Ld: the characteristic current"),
        "slowest": u.derived("slowest", 2.0 * math.pi, "rad/s", "the electrical speed the gain is held at below"),
    }
    u.fields.append("ms_real delta;")
    u.code(u.reset, "b->delta = MS_C(0.0);")
    u.code(
        u.step,
        """
ms_real v_max = $reach * in_v_dc;
ms_real excess = v_max > MS_C(0.0) ? MS_SQRT(in_v_d * in_v_d + in_v_q * in_v_q) / v_max - $headroom : MS_C(0.0);
/* The voltage one d-axis ampere moves at this speed; held off nought at standstill. */
ms_real per_amp = ms_max(MS_FABS(in_omega_e), $slowest) * CTX_LD;
ms_real gain = MS_C(6.283185307179586) * $bw * CTX_TS * v_max / per_amp; /* 2π·bandwidth·Ts·v_max/per_amp */
ms_real lowest = ms_min($floor - in_i_d, MS_C(0.0));
ms_real moved = b->delta - gain * excess;
b->delta = ms_min(ms_max(moved, lowest), MS_C(0.0));
ms_real d = ms_max(in_i_d + b->delta, -$limit);
ms_real room = MS_SQRT(ms_max($limit * $limit - d * d, MS_C(0.0)));
ms_real q = ms_clip(in_i_q, -room, room);
out_i_d_out = d;
out_i_q_out = q;
out_delta = b->delta;
out_limited = (ms_real)(moved < lowest || q != in_i_q);
""",
        **names,
    )


def current_reference(u: Unit) -> None:
    """regulators.CurrentReference: least current with field weakening (mtpa_fw), or d at nought."""
    strategy = u.choice("strategy")
    limit = u.param("i_limit")
    u.code(
        u.step,
        """
ms_real limit = $limit;
if (MS_C(0.0) < in_derate && in_derate < MS_C(1.0)) limit *= in_derate;
""",
        limit=limit,
    )
    if strategy == "id_zero":
        u.code(
            u.step,
            """
out_i_d = MS_C(0.0);
out_i_q = ms_clip(in_torque / CTX_KT, -limit, limit);
out_limited = (ms_real)(MS_FABS(in_torque / CTX_KT) > limit);
""",
        )
        return
    _least_current(u)


def _least_current(u: Unit) -> None:
    u.solver = True
    reach = u.derived(
        "reach", u.block._reach, "V/V", "volts of phase voltage, peak, per volt of DC: voltage_share · m_max / 2"
    )
    u.param("voltage_share")
    grids = u.param("torque_grid"), u.param("speed_grid")
    u.fields.append("ms_asking asking;")
    u.code(u.reset, "memset(&b->asking, 0, sizeof b->asking);")
    u.code(u.step, "ms_real v_max = $reach * in_v_dc, size, i_d, i_q;\nint fits = 0;", reach=reach)
    if u.ctx.ld == u.ctx.lq:
        u.code(
            u.step,
            """
{
    /* Magnets on the surface: the least current is all on q; the solver only where the
     * voltage would not fit. */
    ms_real iq = ms_clip(in_torque / CTX_KT, -limit, limit), w = CTX_PP * in_omega_m;
    if (MS_HYPOT(w * CTX_LQ * iq, CTX_RS * iq + w * CTX_PSI) <= v_max) {
        out_i_d = MS_C(0.0);
        out_i_q = iq;
        out_limited = (ms_real)(MS_FABS(in_torque / CTX_KT) > limit);
        fits = 1;
    }
}
""",
        )
    u.code(
        u.step,
        """
if (!fits) {
    ms_asked(&b->asking, &MS_MOTOR, $tg, $sg, in_torque, in_omega_m, v_max, &i_d, &i_q);
    size = MS_HYPOT(i_d, i_q);
    if (size > limit) {
        /* Shortened to the limit along its own direction. */
        out_i_d = i_d * limit / size;
        out_i_q = i_q * limit / size;
        out_limited = MS_C(1.0);
    } else {
        out_i_d = i_d;
        out_i_q = i_q;
        out_limited = MS_C(0.0);
    }
}
""",
        tg=grids[0],
        sg=grids[1],
    )


# One step of regulators.CurrentPi: the two axes' PI with their feed-forward, held to the
# voltage's circle, the integrals following the resistive drop while it holds.
CURRENT_PI_STEP = """
ms_real e_d = in_id_ref - in_i_d, e_q = in_iq_ref - in_i_q, w = in_omega_e;
ms_real ff_d = $decoupling ? -w * CTX_LQ * in_i_q : MS_C(0.0);
ms_real ff_q = ($decoupling ? w * CTX_LD * in_i_d : MS_C(0.0)) + ($bemf_feedforward ? w * CTX_PSI : MS_C(0.0));
ms_real gain_d = MS_C(0.0), gain_q = MS_C(0.0), v_d, v_q, most, size;
ms_real p_d, p_q, s_d, s_q;
int had_last = b->has_last;
ms_real last_d = b->last_d, last_q = b->last_q;
if (b->has_start) {
    /* A drive already running: the integrals hold what the settled voltages need. */
    b->sum_d = b->start_d - ff_d - $kp_d * e_d;
    b->sum_q = b->start_q - ff_q - $kp_q * e_q;
    b->has_start = 0;
} else {
    gain_d = $ki_d * CTX_TS * e_d;
    gain_q = $ki_q * CTX_TS * e_q;
    b->sum_d += gain_d;
    b->sum_q += gain_q;
}
v_d = $kp_d * e_d + b->sum_d + ff_d;
v_q = $kp_q * e_q + b->sum_q + ff_q;
most = $reach * in_v_dc;
size = MS_HYPOT(v_d, v_q);
p_d = $kp_d * e_d;
p_q = $kp_q * e_q;
s_d = b->sum_d;
s_q = b->sum_q;
b->has_last = 1;
b->last_d = in_i_d;
b->last_q = in_i_q;
out_err_d = e_d;
out_err_q = e_q;
out_prop_d = p_d;
out_prop_q = p_q;
out_int_d = s_d;
out_int_q = s_q;
out_ff_d = ff_d;
out_ff_q = ff_q;
if (size <= most) {
    out_v_d = v_d;
    out_v_q = v_q;
    out_limited = MS_C(0.0);
} else {
    out_v_d = v_d * most / size;
    out_v_q = v_q * most / size;
    out_limited = MS_C(1.0);
    if ($anti_windup) {
        /* The integrals stop integrating and follow the resistive drop of their current. */
        b->sum_d -= gain_d;
        b->sum_q -= gain_q;
        if (had_last) {
            b->sum_d += CTX_RS * (in_i_d - last_d);
            b->sum_q += CTX_RS * (in_i_q - last_q);
        }
    }
}
"""


def current_pi_dq(u: Unit) -> None:
    """regulators.CurrentPi."""
    names = {k: u.param(k) for k in ("kp_d", "ki_d", "kp_q", "ki_q", "decoupling", "bemf_feedforward", "anti_windup")}
    u.param("voltage_share")
    names["reach"] = u.derived("reach", u.block._reach, "V/V", "voltage_share · m_max / 2")
    u.fields += ["ms_real sum_d, sum_q, start_d, start_q, last_d, last_q;", "int has_start, has_last;"]
    u.code(u.reset, "b->sum_d = b->sum_q = MS_C(0.0);\nb->has_start = b->has_last = 0;")
    u.code(u.warm, "b->has_start = 1;\nb->start_d = (ms_real)st->v_d;\nb->start_q = (ms_real)st->v_q;")
    u.code(u.step, CURRENT_PI_STEP, **names)


# One step of discrete.CurrentDiscrete: the winding's matrices at this speed, the error the
# winding leaves taken off, the back-EMF held off, and the voltage held to its circle.
CURRENT_DISCRETE_STEP = """
ms_real k = $gain, w = in_omega_e, most, size, gone[2], error[2], forward[2] = {MS_C(0.0), MS_C(0.0)}, held[2], v[2];
if (!b->has_period || b->w_at != w) {
    /* The winding's matrices at this speed: worked out again only when the speed moves. */
    ms_real det;
    ms_winding(CTX_RS, CTX_LD, CTX_LQ, CTX_TS, w, b->pole, b->gain, b->emf);
    det = b->gain[0] * b->gain[3] - b->gain[1] * b->gain[2];
    b->inverse[0] = b->gain[3] / det;
    b->inverse[1] = -b->gain[1] / det;
    b->inverse[2] = -b->gain[2] / det;
    b->inverse[3] = b->gain[0] / det;
    b->w_at = w;
    b->has_period = 1;
}
error[0] = in_id_ref - in_i_d;
error[1] = in_iq_ref - in_i_q;
/* The error of the instant before, as the winding would have left it. */
gone[0] = (ms_real)(b->pole[0] * b->before[0] + b->pole[1] * b->before[1]);
gone[1] = (ms_real)(b->pole[2] * b->before[0] + b->pole[3] * b->before[1]);
if ($bemf && w != MS_C(0.0)) {
    /* The voltage that holds the back-EMF off, through the same model. */
    ms_real e0 = b->emf[1] * (w * CTX_PSI / CTX_LQ), e1 = b->emf[3] * (w * CTX_PSI / CTX_LQ);
    forward[0] = (ms_real)(b->inverse[0] * e0 + b->inverse[1] * e1);
    forward[1] = (ms_real)(b->inverse[2] * e0 + b->inverse[3] * e1);
}
held[0] = b->u[0];
held[1] = b->u[1];
if (b->has_start) {
    /* A drive already running: the integrator holds what the settled voltage needs. */
    const ms_real motor[4] = {CTX_RS, CTX_LD, CTX_LQ, CTX_TS};
    ms_cx start = ms_held(b->inverse, b->emf, motor, w, b->start_d, b->start_q);
    b->u[0] = start.re - forward[0];
    b->u[1] = start.im - forward[1];
    b->has_start = 0;
    held[0] = b->u[0];
    held[1] = b->u[1];
} else {
    ms_real x = error[0] - gone[0], y = error[1] - gone[1];
    b->u[0] += k * (ms_real)(b->inverse[0] * x + b->inverse[1] * y);
    b->u[1] += k * (ms_real)(b->inverse[2] * x + b->inverse[3] * y);
}
b->before[0] = error[0];
b->before[1] = error[1];
v[0] = b->u[0] + forward[0];
v[1] = b->u[1] + forward[1];
most = $reach * in_v_dc;
size = MS_HYPOT(v[0], v[1]);
out_limited = MS_C(0.0);
if (size > most) {
    /* Held to the circle, and the regulator's memory with it. */
    ms_real m0, m1;
    v[0] *= most / size;
    v[1] *= most / size;
    b->u[0] = v[0] - forward[0];
    b->u[1] = v[1] - forward[1];
    m0 = b->u[0] - held[0];
    m1 = b->u[1] - held[1];
    b->before[0] = (ms_real)(b->gain[0] * m0 + b->gain[1] * m1) / k + gone[0];
    b->before[1] = (ms_real)(b->gain[2] * m0 + b->gain[3] * m1) / k + gone[1];
    out_limited = MS_C(1.0);
}
out_v_d = v[0];
out_v_q = v[1];
out_err_d = error[0];
out_err_q = error[1];
out_int_d = b->u[0];
out_int_q = b->u[1];
out_ff_d = forward[0];
out_ff_q = forward[1];
"""


def current_discrete_dq(u: Unit) -> None:
    """discrete.CurrentDiscrete: the regulator designed at the sampling rate, on the winding's
    matrices through a held period (plant.winding_period, ms_winding_period)."""
    gain, bemf = u.param("gain"), u.param("bemf_feedforward")
    u.param("voltage_share")
    reach = u.derived("reach", u.block._reach, "V/V", "voltage_share · m_max / 2")
    u.fields += [
        "ms_real u[2], before[2];",
        "double start_d, start_q;",
        "ms_real w_at, pole[4], gain[4], emf[4], inverse[4];",
        "int has_start, has_period;",
    ]
    u.code(
        u.reset, "b->u[0] = b->u[1] = b->before[0] = b->before[1] = MS_C(0.0);\nb->has_start = 0;\nb->has_period = 0;"
    )
    u.code(u.warm, "b->has_start = 1;\nb->start_d = st->v_d;\nb->start_q = st->v_q;")
    u.code(u.step, CURRENT_DISCRETE_STEP, gain=gain, bemf=bemf, reach=reach)
