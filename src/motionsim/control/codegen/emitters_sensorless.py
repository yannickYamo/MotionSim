"""The emitters of a drive with no position sensor: the open-loop start of control/startup.py
and the back-EMF observer of control/observers.py, each written out as C the way its Python
block steps. How an emitter writes is said in emitters.py."""

from __future__ import annotations

import math
from string import Template

from motionsim.control.codegen.unit import Unit


def if_startup(u: Unit) -> None:
    """startup.IfStartup."""
    names = {k: u.param(k) for k in ("current", "align", "ramp", "handover", "blend")}
    u.fields.append("ms_real angle, speed, time, share;")
    u.fields.append("int rising;")
    u.code(u.reset, "b->angle = b->speed = b->time = b->share = MS_C(0.0); b->rising = 0;")
    u.code(
        u.warm,
        "/* A drive already running above the hand-over speed is on its observer. */\n"
        "if (fabs(CTX_PP * st->omega_m) >= (double)$handover) b->share = MS_C(1.0);",
        handover=names["handover"],
    )
    u.code(
        u.step,
        """
if (b->share >= MS_C(1.0)) {
    out_theta = in_theta;
    out_omega_m = in_omega_e / CTX_PP;
    out_omega_e = in_omega_e;
    out_current = $current;
    out_mode = MS_C(1.0);
    out_open = MS_C(0.0);
} else {
    ms_real way = in_target < MS_C(0.0) ? MS_C(-1.0) : MS_C(1.0), s, speed, behind;
    b->time += CTX_TS;
    out_current = $align > 0 ? $current * ms_min(b->time / $align, MS_C(1.0)) : $current;
    if (b->time > $align) {
        /* Held at the hand-over speed, and taken on from there only while the angle is being
           turned over. */
        if (way * b->speed < $handover || b->rising) b->speed += way * $ramp * CTX_TS;
        b->angle = ms_wrapped(b->angle + b->speed * CTX_TS);
    }
    /* The share turned over rises while the observer agrees with the start: turning its way
       at a quarter of the imposed speed or more, its angle behind the imposed one by -60 to
       150 degrees. With no hand-over speed there is no open-loop run to agree with. */
    behind = way * ms_wrapped(b->angle - in_theta);
    b->rising = way * b->speed >= $handover
        && ($handover <= MS_C(0.0)
            || (way * in_omega_e >= MS_C(0.25) * MS_FABS(b->speed)
                && behind >= MS_C(-1.0471975511965976) && behind <= MS_C(2.617993877991494)));
    if (b->rising) b->share = ms_min(b->share + CTX_TS / $blend, MS_C(1.0));
    s = b->share;
    speed = b->speed + s * (in_omega_e - b->speed);
    out_theta = ms_wrapped(b->angle + s * ms_wrapped(in_theta - b->angle));
    out_omega_m = speed / CTX_PP;
    out_omega_e = speed;
    out_mode = s;
    out_open = (ms_real)(s < MS_C(1.0));
}
""",
        **names,
    )


def if_current(u: Unit) -> None:
    """startup.IfCurrent."""
    u.code(
        u.step,
        "out_i_d = (MS_C(1.0) - in_mode) * in_current + in_mode * in_id_ref;\nout_i_q = in_mode * in_iq_ref;",
    )


OBSERVER_STEP = """
ms_cx v_wire = ms_cx_of(in_v_alpha, in_v_beta), i = ms_cx_of(in_i_alpha, in_i_beta), used, applied, emf, along;
ms_real lag, length, error, size, theta;
/* The voltage this step works with, and the one applied through the period just ended:
 * with the one-sample delay the command on the wire is only now reaching the stage. */
if (b->instants < 3) b->instants++;
applied = CTX_DELAY ? b->v_before : v_wire;
if (b->instants == 2 && CTX_DELAY) applied = b->has_v_first ? b->v_first : v_wire;
b->v_before = v_wire;
used = $exact ? applied : v_wire;
if ($exact) {
    ms_real w = b->omega;
    ms_cx before = b->i_last;
    /* The turn through one period at the estimated speed, e^(jωTs), taken once: its conjugate
     * is the turn back, and e^((g + jω)Ts) is it stretched by e^(gTs). */
    ms_cx at_end = ms_cx_turn(w * CTX_TS);
    ms_cx grown = ms_cx_sub(ms_cx_mul(i, ms_cx_of(at_end.re, -at_end.im)), before);
    /* A first-order filter of bandwidth g through one period, for an input that turns at the
     * estimated speed (steady), and for one that also rises along a straight line (rising). */
    ms_cx rate = ms_cx_of($g, w);
    ms_cx steady = ms_cx_div(ms_cx_scale($g, ms_cx_of(at_end.re - $keep, at_end.im)), rate);
    ms_cx rate_ts = ms_cx_of($g * CTX_TS, w * CTX_TS);
    ms_cx swell = ms_cx_mul(ms_cx_scale(MS_EXP(rate_ts.re), at_end), ms_cx_of(rate_ts.re - MS_C(1.0), rate_ts.im));
    ms_cx rising = ms_cx_div(ms_cx_scale($g * $keep, ms_cx_of(swell.re + MS_C(1.0), swell.im)),
                             ms_cx_scale(CTX_TS, ms_cx_mul(rate, rate)));
    b->xi = ms_cx_add(ms_cx_scale($keep, b->xi), ms_cx_scale($rest, applied));
    b->xi = ms_cx_add(b->xi, ms_cx_add(ms_cx_mul(steady, $felt(b->omega, before)), ms_cx_mul(rising, $felt(b->omega, grown))));
} else {
    ms_cx drive = ms_cx_sub(ms_cx_sub(used, ms_cx_scale(CTX_RS, i)), $saliency(b->omega, i));
    drive = ms_cx_add(drive, ms_cx_scale($g_ld, i));
    b->xi = ms_cx_add(b->xi, ms_cx_scale(CTX_TS * $g, ms_cx_sub(drive, b->xi)));
}
b->i_last = i;
emf = ms_cx_sub(b->xi, ms_cx_scale($g_ld, i));
lag = $phase ? MS_ATAN2(b->omega, $g) : MS_C(0.0);
/* The back-EMF turned to lie along d; under the EMF of 5 Hz the loop is let go in proportion. */
along = b->omega >= MS_C(0.0) ? ms_cx_of(emf.im, -emf.re) : ms_cx_of(-emf.im, emf.re);
size = ms_cx_abs(emf);
if (!(size >= $floor)) along = ms_cx_scale(size / $floor, along);
/* One step of the phase-locked loop. */
length = ms_cx_abs(along);
error = length > MS_C(0.0) ? (along.im * MS_COS(b->theta) - along.re * MS_SIN(b->theta)) / length : MS_C(0.0);
theta = ms_wrapped(b->theta + lag);
b->omega += $ki * CTX_TS * error;
b->theta = ms_wrapped(b->theta + CTX_TS * (b->omega + $kp * error));
out_theta = theta;
out_omega_m = b->omega / CTX_PP;
out_omega_e = b->omega;
out_error = ms_wrapped(theta - in_theta_true);
out_size = size;
"""

OBSERVER_WARM = """
/* From a drive already running: the state the observer would have settled to, one period back. */
{
    double w = CTX_PP * st->omega_m, g = (double)$g;
    ms_cxd turn = ms_cxd_turn(st->theta), back = ms_cxd_turn(-(w * CTX_TS)), turned = ms_cxd_mul(turn, back);
    ms_cxd i_dq = ms_cxd_of(st->i_d, st->i_q), last = ms_cxd_mul(ms_cxd_mul(i_dq, turn), back);
    ms_cxd held = ms_cxd_mul(ms_held_voltage(CTX_RS, CTX_LD, CTX_LQ, CTX_TS, w, st->v_d, st->v_q), turn);
    ms_cxd first = ms_cxd_mul(held, ms_cxd_turn(w * CTX_TS));
    double reach = (double)CTX_PSI + ((double)CTX_LD - (double)CTX_LQ) * st->i_d;
    ms_cxd emf = ms_cxd_of(-turned.im * w * reach, turned.re * w * reach);
    ms_cxd xi = ms_cxd_div(ms_cxd_of(emf.re * g, emf.im * g), ms_cxd_of(g, w));
    ms_cxd tail = ms_cxd_mul(ms_cxd_of((double)$g_ld * i_dq.re, (double)$g_ld * i_dq.im), turned);
    b->omega = (ms_real)w;
    b->i_last = ms_cx_of((ms_real)last.re, (ms_real)last.im);
    b->v_before = ms_cx_of((ms_real)held.re, (ms_real)held.im);
    b->has_v_first = 1;
    b->v_first = ms_cx_of((ms_real)first.re, (ms_real)first.im);
    b->xi = ms_cx_of((ms_real)(xi.re + tail.re), (ms_real)(xi.im + tail.im));
    b->theta = (ms_real)ms_wrapped_d(st->theta - atan2(w, g));
}
"""


def observer_emf_pll(u: Unit) -> None:
    """observers.EmfObserver: the back-EMF filtered, and a phase-locked loop on its direction."""
    from motionsim.control.observers import EMF_FLOOR, TWO_PI

    blk, ctx = u.block, u.ctx
    u.param("bandwidth")
    u.param("pll_bandwidth")
    u.choice("discretisation")
    g = blk._g
    names = {
        "g": u.derived("g", g, "rad/s", "the EMF filter's bandwidth, 2π·bandwidth"),
        "kp": u.derived("kp", blk._kp, "rad/s", "the phase-locked loop's 2ρ, ρ = 2π·pll_bandwidth"),
        "ki": u.derived("ki", blk._ki, "rad²/s²", "the phase-locked loop's ρ²"),
        "keep": u.derived("keep", math.exp(-g * ctx.ts), "", "exp(−g·Ts): the filter's decay in a period"),
        "g_ld": u.derived("g_ld", g * ctx.ld, "V/A", "g·Ld"),
        "dl": u.derived("dl", ctx.ld - ctx.lq, "H", "Ld − Lq: the saliency"),
        "floor": u.derived(
            "floor", ctx.psi * TWO_PI * EMF_FLOOR, "V", f"the back-EMF of {EMF_FLOOR:g} Hz, ψ·2π·{EMF_FLOOR:g}"
        ),
        "phase": u.param("phase_compensation"),
        "exact": str(int(blk._exact)),
    }
    names["rest"] = u.derived("rest", 1.0 - math.exp(-g * ctx.ts), "", "1 − exp(−g·Ts)")
    names["felt"] = f"{u.name}_felt"
    names["saliency"] = f"{u.name}_saliency"
    u.fields += [
        "ms_real theta, omega;",
        "ms_cx v_before, v_first, i_last, xi;",
        "int instants, has_v_first;",
    ]
    u.code(
        u.reset,
        "b->theta = b->omega = MS_C(0.0);\n"
        "b->v_before = b->v_first = b->i_last = b->xi = ms_cx_of(MS_C(0.0), MS_C(0.0));\n"
        "b->instants = b->has_v_first = 0;",
    )
    u.code(u.warm, OBSERVER_WARM, **names)
    u.code(u.step, OBSERVER_STEP, **names)
    u.helpers.append(
        Template(
            """
/* What the difference of the two axes' inductances puts across the winding (extended EMF):
 * omega·(Ld − Lq)·(i_beta − j·i_alpha), at the observer's estimated speed. */
static ms_cx ${name}_saliency(ms_real omega, ms_cx i) { return ms_cx_scale(omega * $dl, ms_cx_of(i.im, -i.re)); }
/* What a current puts into the EMF filter beside the voltage: g·Ld·i − Rs·i − saliency. */
static ms_cx ${name}_felt(ms_real omega, ms_cx i) {
    return ms_cx_sub(ms_cx_sub(ms_cx_scale($g_ld, i), ms_cx_scale(CTX_RS, i)), ${name}_saliency(omega, i));
}
"""
        ).substitute(name=u.name, dl=names["dl"], g_ld=names["g_ld"])
    )
