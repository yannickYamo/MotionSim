"""The emitters of the speed loop and of the torque it asks: the blocks of
control/regulators.py from the speed reference to the torque handed to the current reference
(the shaped references, the PI and ADRC speed regulators, the input shaper, the notch and the
periodic compensation), each written out as C the way its Python block steps. How an emitter
writes is said in emitters.py."""

from __future__ import annotations

from dataclasses import replace

from motionsim.control.codegen.unit import Unit

SHAPED = """
ms_real gap = $target - b->value;
if ($step_shape || gap == MS_C(0.0)) {
    b->value = $target;
    b->slope = MS_C(0.0);
} else {
    ms_real move;
    if ($slew_shape) {
        b->slope = MS_COPYSIGN($rate, gap);
    } else {
        /* The fastest rate from which it can still be brought to rest at the target. */
        ms_real want = MS_COPYSIGN(ms_min($rate, MS_SQRT(MS_C(2.0) * $jerk * MS_FABS(gap))), gap);
        ms_real change = $jerk * CTX_TS;
        b->slope += ms_clip(want - b->slope, -change, change);
    }
    move = b->slope * CTX_TS;
    if (MS_FABS(move) >= MS_FABS(gap) && move * gap > 0) {
        b->value = $target;
        b->slope = MS_C(0.0);
    } else {
        b->value += move;
    }
}
"""


def _shaped(u: Unit, target: str, rate: str, jerk: str) -> None:
    """regulators.Shaped.toward: at once, at a limited rate, or along an S-curve."""
    shape = u.choice("shape")
    u.fields.append("ms_real value, slope;")
    u.code(u.reset, "b->value = b->slope = MS_C(0.0);")
    u.code(
        u.step,
        SHAPED,
        target=target,
        rate=rate,
        jerk=jerk,
        step_shape=str(int(shape == "step")),
        slew_shape=str(int(shape == "slew")),
    )


def speed_reference(u: Unit) -> None:
    """regulators.SpeedReference."""
    _shaped(u, "in_target", u.param("slew"), u.param("jerk"))
    u.code(u.step, "out_ref = b->value;\nout_accel = b->slope;")
    u.code(u.warm, "b->value = (ms_real)st->omega_m;\nb->slope = MS_C(0.0);")


def torque_shaper(u: Unit) -> None:
    """regulators.TorqueShaper."""
    limit = u.param("limit")
    u.code(u.step, "ms_real held = ms_clip(in_torque, -$limit, $limit);", limit=limit)
    _shaped(u, "held", u.param("rate"), u.param("jerk"))
    u.code(u.step, "out_torque = b->value;\nout_limited = (ms_real)(MS_FABS(in_torque) > $limit);", limit=limit)
    u.code(u.warm, "b->value = (ms_real)st->torque;\nb->slope = MS_C(0.0);")


def speed_pi(u: Unit) -> None:
    """regulators.SpeedPi."""
    names = {k: u.param(k) for k in ("kp", "ki", "limit", "anti_windup")}
    u.fields.append("ms_real sum;")
    u.code(u.reset, "b->sum = MS_C(0.0);")
    u.code(u.warm, "b->sum = (ms_real)st->torque;")
    u.code(
        u.step,
        """
ms_real error = in_ref - in_speed;
ms_real gained = in_open > MS_C(0.0) ? MS_C(0.0) : $ki * CTX_TS * error;
ms_real asked = $kp * error + b->sum + gained;
ms_real held = ms_clip(asked, -$limit, $limit);
/* While the limit holds, the integral only moves if that brings the output back. */
if (!($anti_windup && held != asked && gained * asked > 0)) b->sum += gained;
out_torque = held;
out_error = error;
out_prop = $kp * error;
out_int = b->sum;
out_limited = (ms_real)(held != asked);
""",
        **names,
    )


def input_shaper(u: Unit) -> None:
    """regulators.InputShaper."""
    u.choice("shape")
    for k in ("frequency", "damping"):
        u.param(k)
    taps, size = u.block._taps, u.block._size
    why = "the shaper's impulses for the mode set, each delay rounded to a whole sampling period"
    amps = [u.derived(f"a{i}", a, "", why) for i, (a, _) in enumerate(taps)]
    u.fields.append(f"ms_real past[{size}]; /* the move asked, its last {size} samples */")
    u.fields.append("int at;")
    u.code(u.reset, f"for (int i = 0; i < {size}; ++i) b->past[i] = MS_C(0.0);\nb->at = 0;")
    u.code(u.warm, f"for (int i = 0; i < {size}; ++i) b->past[i] = (ms_real)st->omega_m;\nb->at = 0;")
    terms = " + ".join(f"{a} * b->past[(b->at + {size - k}) % {size}]" for a, (_, k) in zip(amps, taps, strict=True))
    u.code(u.step, f"b->at = (b->at + 1) % {size};\nb->past[b->at] = in_ref;\nout_ref = {terms};")


def torque_notch(u: Unit) -> None:
    """regulators.TorqueNotch."""
    from motionsim.control.regulators import notch_coefficients

    for k in ("frequency", "width", "depth"):
        u.param(k)
    for i, c in enumerate(u.constants):
        u.constants[i] = replace(
            c, source=f"{c.source}. The coefficients below are worked from it when the code is generated"
        )
    b, a = notch_coefficients(u.p["frequency"], u.p["width"], u.p["depth"], u.ctx.ts)
    why = "the notch's difference equation, by the bilinear transform with its centre prewarped"
    names = {f"b{i}": u.derived(f"b{i}", b[i], "", why) for i in range(3)}
    names |= {f"a{i}": u.derived(f"a{i}", a[i], "", why) for i in (1, 2)}
    u.fields.append("ms_real x1, x2, y1, y2;")
    u.code(u.reset, "b->x1 = b->x2 = b->y1 = b->y2 = MS_C(0.0);")
    u.code(u.warm, "b->x1 = b->x2 = b->y1 = b->y2 = (ms_real)st->torque;")
    u.code(
        u.step,
        """
ms_real y = $b0 * in_torque + $b1 * b->x1 + $b2 * b->x2 - $a1 * b->y1 - $a2 * b->y2;
b->x2 = b->x1;
b->x1 = in_torque;
b->y2 = b->y1;
b->y1 = y;
out_torque = y;
""",
        **names,
    )


def periodic_compensation(u: Unit) -> None:
    """regulators.PeriodicCompensation."""
    n = int(u.p["harmonics"])
    u.param("harmonics")
    names = {k: u.param(k) for k in ("gain", "inertia", "reach", "floor")}
    u.fields += [
        f"ms_real a[{n}], c[{n}];",
        "ms_real mean, last_out, last_speed;",
        "unsigned long turn;",
        "int has_last;",
    ]
    u.code(
        u.reset,
        f"for (int k = 0; k < {n}; k++) {{ b->a[k] = MS_C(0.0); b->c[k] = MS_C(0.0); }}\n"
        "b->mean = b->last_out = b->last_speed = MS_C(0.0);\nb->turn = 0UL;\nb->has_last = 0;",
    )
    u.code(
        u.step,
        f"""
/* The torque of each turn, learned in the shaft's angle: see regulators.PeriodicCompensation. */
/* The angle kept as a fraction of a turn in 32 bits: it wraps by itself and never drifts. */
const ms_real two_pi = MS_C(6.283185307179586);
long long signed_turn = (long long)b->turn - (b->turn >= 2147483648UL ? 4294967296LL : 0LL);
ms_real angle = (ms_real)signed_turn * MS_C(1.4629180792671596e-09), learned = MS_C(0.0), hc[{n}], hs[{n}];
ms_real turn = MS_FABS(in_speed) / two_pi;
int within = {n};
if (turn > MS_C(0.0)) {{ ms_real most = MS_FLOOR($reach / turn); if (most < (ms_real){n}) within = (int)most; }}
if (b->has_last && MS_FABS(in_speed) >= $floor) {{
    ms_real x = angle - MS_C(0.5) * in_speed * CTX_TS;
    ms_real middle = x - two_pi * MS_RINT(x / two_pi);
    ms_real at = MS_C(0.0);
    ms_harmonics(middle, within, hc, hs);
    for (int k = 0; k < within; k++)
        at += b->a[k] * hc[k] + b->c[k] * hs[k];
    ms_real seen = b->last_out - $inertia * (in_speed - b->last_speed) / CTX_TS - at - b->mean;
    ms_real rate = $gain * MS_FABS(in_speed) * CTX_TS / MS_C(3.141592653589793);
    b->mean += MS_C(0.5) * rate * seen;
    for (int k = 0; k < within; k++) {{
        b->a[k] += rate * seen * hc[k];
        b->c[k] += rate * seen * hs[k];
    }}
}}
ms_harmonics(angle, within, hc, hs);
for (int k = 0; k < within; k++)
    learned += b->a[k] * hc[k] + b->c[k] * hs[k];
out_torque_out = in_torque + learned;
out_learned = learned;
out_angle = angle;
b->last_out = out_torque_out;
b->last_speed = in_speed;
b->has_last = 1;
long long counts = (long long)MS_RINT(in_speed * CTX_TS * MS_C(683565275.5764316));
b->turn = (b->turn + (unsigned long)((unsigned long long)counts & 0xFFFFFFFFULL)) & 0xFFFFFFFFUL;
""",
        **names,
    )


def speed_adrc(u: Unit) -> None:
    """regulators.SpeedAdrc."""
    from motionsim.control.regulators import eso_gains

    for k in ("bandwidth", "observer", "inertia"):
        u.param(k)
    # The observer's gains need an exponential, worked out here so that the replay is exact: the
    # two figures they come from are kept for the reader, and say that editing them does nothing.
    for i, c in enumerate(u.constants):
        if c.name in (u.upper("bandwidth"), u.upper("observer")):
            u.constants[i] = replace(
                c,
                source=f"{c.source}. The gains below are worked from it when the code is generated: generate again to change it",
            )
    wc, l1, l2, _ = eso_gains(u.p["bandwidth"], u.p["observer"], u.p["inertia"], u.ctx.ts)
    names = {
        "l1": u.derived("l1", l1, "", "the observer's first gain, 2 − 2β, β = exp(−observer·ωc·Ts)"),
        "l2": u.derived("l2", l2, "1/s", "the observer's second gain, (1 − β)²/Ts"),
        "j": u.upper("inertia"),
        "jwc": u.derived("jwc", u.p["inertia"] * wc, "N·m·s/rad", "J·ωc: the control law's gain"),
        "jl2": u.derived("jl2", u.p["inertia"] * l2, "N·m·s/rad", "J·l2: the disturbance's gain, as a torque"),
        "limit": u.param("limit"),
    }
    u.fields.append("ms_real lead, d, last;")
    u.fields.append("int started;")
    u.code(u.reset, "b->lead = MS_C(0.0);\nb->d = MS_C(0.0);\nb->last = MS_C(0.0);\nb->started = 0;")
    u.code(
        u.warm,
        "b->last = (ms_real)st->omega_m;\nb->lead = MS_C(0.0);\nb->d = (ms_real)st->torque;\nb->started = 1;",
    )
    u.code(
        u.step,
        """
/* The observer's speed kept as its offset from the last speed read: see regulators.SpeedAdrc. */
if (!b->started) { b->last = in_speed; b->lead = MS_C(0.0); b->started = 1; }
ms_real seen = (in_speed - b->last) - b->lead;
ms_real d = b->d;
ms_real asked = $jwc * ((in_ref - in_speed) + seen) + d;
ms_real held = ms_clip(asked, -$limit, $limit);
if (in_open > MS_C(0.0)) {
    /* Nothing follows this torque: the observer is held to the speed and the disturbance kept. */
    b->lead = MS_C(0.0);
} else {
    b->lead = CTX_TS * (held - d) / $j - (MS_C(1.0) - $l1) * seen;
    b->d = d - $jl2 * seen;
}
b->last = in_speed;
out_torque = held;
out_error = in_ref - in_speed;
out_disturbance = d;
out_estimate = in_speed - seen;
out_limited = (ms_real)(held != asked);
""",
        **names,
    )
