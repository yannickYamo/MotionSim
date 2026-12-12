/* ---- The current reference's solver ---------------------------------------------------
 * The d- and q-axis currents of least current for a torque at a speed, and field weakening
 * where the voltage runs out: motor/pmsm.py's operating_state for a motor without
 * saturation, with SciPy's bounded scalar minimiser (fminbound, xatol 1e-5) and Brent's root
 * finder (brentq, xtol 2e-12, rtol 4 eps, 100 iterations) written out as SciPy has them, so
 * that each finds the same point. All in double, where the law is (MOTIONSIM_CTRL_DOUBLE);
 * in single precision, as a chip's floating-point unit runs it, the float solver at the end. */

#ifdef MOTIONSIM_CTRL_DOUBLE
typedef struct ms_motor {
    double pole_pairs, psi, ld, lq, rs;
} ms_motor;

typedef struct ms_line {
    const ms_motor *m;
    double torque, w, v_max;
} ms_line;

typedef double (*ms_fn)(double x, const ms_line *line);

static double ms_iq_for(const ms_motor *m, double torque, double i_d) {
    return torque / (1.5 * m->pole_pairs * (m->psi + (m->ld - m->lq) * i_d));
}

static double ms_current_squared(double x, const ms_line *line) {
    double i_q = ms_iq_for(line->m, line->torque, x);
    return x * x + i_q * i_q;
}

static double ms_excess(double x, const ms_line *line) {
    const ms_motor *m = line->m;
    double i_q = ms_iq_for(m, line->torque, x);
    double v_d = m->rs * x - line->w * m->lq * i_q;
    double v_q = m->rs * i_q + line->w * (m->ld * x + m->psi);
    return hypot(v_d, v_q) - line->v_max;
}

static double ms_sign(double x) { return x > 0 ? 1.0 : (x < 0 ? -1.0 : 0.0); }

/* scipy.optimize._optimize._minimize_scalar_bounded */
static double ms_fminbound(ms_fn f, const ms_line *line, double a, double b) {
    const double xatol = 1e-5, sqrt_eps = sqrt(2.2e-16), golden_mean = 0.5 * (3.0 - sqrt(5.0));
    double fulc = a + golden_mean * (b - a), nfc = fulc, xf = fulc, rat = 0.0, e = 0.0, x = xf;
    double fx = f(x, line), ffulc = fx, fnfc = fx, xm = 0.5 * (a + b), fu, si;
    double tol1 = sqrt_eps * fabs(xf) + xatol / 3.0, tol2 = 2.0 * tol1;
    int num = 1;
    while (fabs(xf - xm) > (tol2 - 0.5 * (b - a))) {
        int golden = 1;
        if (fabs(e) > tol1) {
            double r = (xf - nfc) * (fx - ffulc), q = (xf - fulc) * (fx - fnfc), p;
            golden = 0;
            p = (xf - fulc) * q - (xf - nfc) * r;
            q = 2.0 * (q - r);
            if (q > 0.0) p = -p;
            q = fabs(q);
            r = e;
            e = rat;
            if ((fabs(p) < fabs(0.5 * q * r)) && (p > q * (a - xf)) && (p < q * (b - xf))) {
                rat = (p + 0.0) / q;
                x = xf + rat;
                if (((x - a) < tol2) || ((b - x) < tol2)) {
                    si = ms_sign(xm - xf) + ((xm - xf) == 0);
                    rat = tol1 * si;
                }
            } else {
                golden = 1;
            }
        }
        if (golden) {
            e = xf >= xm ? a - xf : b - xf;
            rat = golden_mean * e;
        }
        si = ms_sign(rat) + (rat == 0);
        x = xf + si * (fabs(rat) > tol1 ? fabs(rat) : tol1);
        fu = f(x, line);
        num += 1;
        if (fu <= fx) {
            if (x >= xf) a = xf;
            else b = xf;
            fulc = nfc;
            ffulc = fnfc;
            nfc = xf;
            fnfc = fx;
            xf = x;
            fx = fu;
        } else {
            if (x < xf) a = x;
            else b = x;
            if ((fu <= fnfc) || (nfc == xf)) {
                fulc = nfc;
                ffulc = fnfc;
                nfc = x;
                fnfc = fu;
            } else if ((fu <= ffulc) || (fulc == xf) || (fulc == nfc)) {
                fulc = x;
                ffulc = fu;
            }
        }
        xm = 0.5 * (a + b);
        tol1 = sqrt_eps * fabs(xf) + xatol / 3.0;
        tol2 = 2.0 * tol1;
        if (num >= 500) break;
    }
    return xf;
}

/* scipy/optimize/Zeros/brentq.c */
static double ms_brentq(ms_fn f, const ms_line *line, double xa, double xb) {
    const double xtol = 2e-12, rtol = 8.881784197001252e-16;
    double xpre = xa, xcur = xb, xblk = 0.0, fpre, fcur, fblk = 0.0, spre = 0.0, scur = 0.0, sbis, delta, stry;
    int i;
    fpre = f(xpre, line);
    fcur = f(xcur, line);
    if (fpre == 0) return xpre;
    if (fcur == 0) return xcur;
    for (i = 0; i < 100; i++) {
        if (fpre != 0 && fcur != 0 && (signbit(fpre) != signbit(fcur))) {
            xblk = xpre;
            fblk = fpre;
            spre = scur = xcur - xpre;
        }
        if (fabs(fblk) < fabs(fcur)) {
            xpre = xcur;
            xcur = xblk;
            xblk = xpre;
            fpre = fcur;
            fcur = fblk;
            fblk = fpre;
        }
        delta = (xtol + rtol * fabs(xcur)) / 2;
        sbis = (xblk - xcur) / 2;
        if (fcur == 0 || fabs(sbis) < delta) return xcur;
        if (fabs(spre) > delta && fabs(fcur) < fabs(fpre)) {
            if (xpre == xblk) {
                stry = -fcur * (xcur - xpre) / (fcur - fpre);
            } else {
                double dpre = (fpre - fcur) / (xpre - xcur), dblk = (fblk - fcur) / (xblk - xcur);
                stry = -fcur * (fblk * dblk - fpre * dpre) / (dblk * dpre * (fblk - fpre));
            }
            if (2 * fabs(stry) < (fabs(spre) < 3 * fabs(sbis) - delta ? fabs(spre) : 3 * fabs(sbis) - delta)) {
                spre = scur;
                scur = stry;
            } else {
                spre = sbis;
                scur = sbis;
            }
        } else {
            spre = sbis;
            scur = sbis;
        }
        xpre = xcur;
        fpre = fcur;
        if (fabs(scur) > delta) xcur += scur;
        else xcur += (sbis > 0 ? delta : -delta);
        fcur = f(xcur, line);
    }
    return xcur;
}

/* pmsm._state: 0 with the currents found, 1 where the voltage cannot give the torque. */
static int ms_operating_state(const ms_motor *m, double rpm, double torque, double v_max, double *i_d,
                              double *i_q) {
    ms_line line;
    double floor_d = -0.999 * m->psi / m->ld, x = 0.0, v_d, v_q;
    line.m = m;
    line.torque = torque;
    line.w = m->pole_pairs * 2 * 3.141592653589793 * rpm / 60;
    line.v_max = v_max;
    if (!(m->ld == m->lq || torque == 0)) {
        double span = 5 * fabs(torque) / (1.5 * m->pole_pairs * m->psi) + 1.0;
        if (m->ld < m->lq) x = ms_fminbound(ms_current_squared, &line, -span > floor_d ? -span : floor_d, 0.0);
        else x = ms_fminbound(ms_current_squared, &line, 0.0, span);
    }
    *i_q = ms_iq_for(m, torque, x);
    v_d = m->rs * x - line.w * m->lq * *i_q;
    v_q = m->rs * *i_q + line.w * (m->ld * x + m->psi);
    if (hypot(v_d, v_q) > v_max) {
        double lowest = m->ld >= m->lq ? floor_d : -4.0 * m->psi / m->ld;
        double least = ms_fminbound(ms_excess, &line, lowest, x);
        double deepest = ms_excess(least, &line) < ms_excess(lowest, &line) ? least : lowest;
        if (ms_excess(deepest, &line) > 0) return 1;
        x = ms_brentq(ms_excess, &line, deepest, x);
        *i_q = ms_iq_for(m, torque, x);
    }
    *i_d = x;
    return 0;
}

/* regulators.CurrentReference._solved: the engine's currents for a torque and a speed within
 * a voltage; where the voltage cannot give the torque, the most torque it can give. */
static void ms_solved(const ms_motor *m, double torque, double omega_m, double v_max, double *i_d, double *i_q) {
    double rpm = omega_m * 30.0 / 3.141592653589793, too_much = 0.0, d = 0.0, q = 0.0;
    int tries, halved = 0;
    for (tries = 0; tries < 12; tries++) {
        if (ms_operating_state(m, rpm, torque, v_max, &d, &q)) {
            too_much = torque;
            torque = torque * 0.5;
            halved = 1;
            continue;
        }
        if (halved) {
            double low = torque, high = too_much;
            int k;
            for (k = 0; k < 8; k++) {
                double middle = 0.5 * (low + high), dm, qm;
                if (ms_operating_state(m, rpm, middle, v_max, &dm, &qm)) {
                    high = middle;
                } else {
                    d = dm;
                    q = qm;
                    low = middle;
                }
            }
        }
        *i_d = d;
        *i_q = q;
        return;
    }
    *i_d = -0.999 * m->psi / m->ld;
    *i_q = 0.0;
}

static void ms_between(const ms_motor *m, double tg, double sg, double torque, double omega_m, double v_max,
                       double *i_d, double *i_q) {
    double x = torque / tg, y = omega_m / sg, k = floor(x), n = floor(y), fx = x - k, fy = y - n;
    double shares[4], dk[4] = {0, 1, 0, 1}, dn[4] = {0, 0, 1, 1}, out_d = 0.0, out_q = 0.0;
    int c;
    shares[0] = (1 - fx) * (1 - fy);
    shares[1] = fx * (1 - fy);
    shares[2] = (1 - fx) * fy;
    shares[3] = fx * fy;
    for (c = 0; c < 4; c++) {
        double d, q;
        if (!shares[c]) continue;
        ms_solved(m, (k + dk[c]) * tg, (n + dn[c]) * sg, v_max, &d, &q);
        out_d += shares[c] * d;
        out_q += shares[c] * q;
    }
    *i_d = out_d;
    *i_q = out_q;
}

/* regulators.CurrentReference._asked: the solver's own answer for a point that stands, read
 * between its answers on the grid for one that is moving. */
static MS_MAYBE_UNUSED void ms_asked(ms_asking *a, const ms_motor *m, double tg, double sg, double torque,
                                     double omega_m, double v_max, double *i_d, double *i_q) {
    if (a->has_last && a->last_t == torque && a->last_w == omega_m && a->last_v == v_max) {
        *i_d = a->last_d;
        *i_q = a->last_q;
        return;
    }
    if (!(tg && sg) || (a->has_seen && a->seen_t == torque && a->seen_w == omega_m && a->seen_v == v_max)) {
        ms_solved(m, torque, omega_m, v_max, i_d, i_q);
        a->has_last = 1;
        a->last_t = torque;
        a->last_w = omega_m;
        a->last_v = v_max;
        a->last_d = *i_d;
        a->last_q = *i_q;
        return;
    }
    a->has_seen = 1;
    a->seen_t = torque;
    a->seen_w = omega_m;
    a->seen_v = v_max;
    ms_between(m, tg, sg, torque, omega_m, v_max, i_d, i_q);
}
#else
/* ---- In single precision ----------------------------------------------------------------
 * The same points found in float, as a chip's floating-point unit runs them, each search bounded
 * in its steps: in double they run in software to hundreds of thousands of instructions. With
 * the magnets on the surface (Ld = Lq) in closed form: the voltage is then x·a + iq·b + c in the
 * d-axis current x, with a = (rs, ωL), b = (-ωL, rs), c = (0, ωψ), a and b square to each other
 * and as long, so its least is at x = -ω²Lψ/(rs² + ω²L²) whatever the torque, and the edge of
 * the voltage the larger root of a quadratic. With buried magnets the least current is where
 * its slope is nought (Brent's root finder), the least voltage the bounded minimiser's, and the
 * edge of the voltage the root finder's, each to a few float roundings. */

typedef struct ms_motor {
    ms_real pole_pairs, psi, ld, lq, rs;
} ms_motor;

typedef struct ms_line {
    const ms_motor *m;
    ms_real torque, w, v_max;
} ms_line;

typedef ms_real (*ms_fn)(ms_real x, const ms_line *line);

#define MS_FLOAT_EPS MS_C(1.1920929e-07) /* float's own rounding, 2^-23 */

static ms_real ms_iq_for(const ms_motor *m, ms_real torque, ms_real i_d) {
    return torque / (MS_C(1.5) * m->pole_pairs * (m->psi + (m->ld - m->lq) * i_d));
}

static ms_real ms_current_squared(ms_real x, const ms_line *line) {
    ms_real i_q = ms_iq_for(line->m, line->torque, x);
    return x * x + i_q * i_q;
}

/* Half the slope of the current squared: x + iq·diq/dx, nought at the least current. */
static ms_real ms_slope(ms_real x, const ms_line *line) {
    const ms_motor *m = line->m;
    ms_real dl = m->ld - m->lq, i_q = ms_iq_for(m, line->torque, x);
    return x - dl * i_q * i_q / (m->psi + dl * x);
}

static ms_real ms_excess(ms_real x, const ms_line *line) {
    const ms_motor *m = line->m;
    ms_real i_q = ms_iq_for(m, line->torque, x);
    ms_real v_d = m->rs * x - line->w * m->lq * i_q;
    ms_real v_q = m->rs * i_q + line->w * (m->ld * x + m->psi);
    return MS_SQRT(v_d * v_d + v_q * v_q) - line->v_max;
}

static ms_real ms_sign(ms_real x) { return x > 0 ? MS_C(1.0) : (x < 0 ? MS_C(-1.0) : MS_C(0.0)); }

/* The bounded minimiser (fminbound), its steps kept a few float roundings wide, at most 60. */
static ms_real ms_fminbound(ms_fn f, const ms_line *line, ms_real a, ms_real b) {
    const ms_real xatol = MS_C(1e-5), golden_mean = MS_C(0.3819660112501051);
    ms_real fulc = a + golden_mean * (b - a), nfc = fulc, xf = fulc, rat = 0, e = 0, x = xf;
    ms_real fx = f(x, line), ffulc = fx, fnfc = fx, xm = MS_C(0.5) * (a + b), fu, si;
    ms_real tol1 = MS_C(4.0) * MS_FLOAT_EPS * MS_FABS(xf) + xatol / 3, tol2 = 2 * tol1;
    int num = 1;
    while (MS_FABS(xf - xm) > (tol2 - MS_C(0.5) * (b - a)) && num < 60) {
        int golden = 1;
        if (MS_FABS(e) > tol1) {
            ms_real r = (xf - nfc) * (fx - ffulc), q = (xf - fulc) * (fx - fnfc), p;
            golden = 0;
            p = (xf - fulc) * q - (xf - nfc) * r;
            q = 2 * (q - r);
            if (q > 0) p = -p;
            q = MS_FABS(q);
            r = e;
            e = rat;
            if ((MS_FABS(p) < MS_FABS(MS_C(0.5) * q * r)) && (p > q * (a - xf)) && (p < q * (b - xf))) {
                rat = p / q;
                x = xf + rat;
                if (((x - a) < tol2) || ((b - x) < tol2)) rat = tol1 * (ms_sign(xm - xf) + ((xm - xf) == 0));
            } else {
                golden = 1;
            }
        }
        if (golden) {
            e = xf >= xm ? a - xf : b - xf;
            rat = golden_mean * e;
        }
        si = ms_sign(rat) + (rat == 0);
        x = xf + si * (MS_FABS(rat) > tol1 ? MS_FABS(rat) : tol1);
        fu = f(x, line);
        num += 1;
        if (fu <= fx) {
            if (x >= xf) a = xf;
            else b = xf;
            fulc = nfc;
            ffulc = fnfc;
            nfc = xf;
            fnfc = fx;
            xf = x;
            fx = fu;
        } else {
            if (x < xf) a = x;
            else b = x;
            if ((fu <= fnfc) || (nfc == xf)) {
                fulc = nfc;
                ffulc = fnfc;
                nfc = x;
                fnfc = fu;
            } else if ((fu <= ffulc) || (fulc == xf) || (fulc == nfc)) {
                fulc = x;
                ffulc = fu;
            }
        }
        xm = MS_C(0.5) * (a + b);
        tol1 = MS_C(4.0) * MS_FLOAT_EPS * MS_FABS(xf) + xatol / 3;
        tol2 = 2 * tol1;
    }
    return xf;
}

/* Brent's root finder (brentq) on a bracket, to a few float roundings, in at most 40 steps. */
static ms_real ms_brentq(ms_fn f, const ms_line *line, ms_real xa, ms_real xb) {
    const ms_real xtol = MS_C(1e-6), rtol = MS_C(4.0) * MS_FLOAT_EPS;
    ms_real xpre = xa, xcur = xb, xblk = 0, fpre, fcur, fblk = 0, spre = 0, scur = 0, sbis, delta, stry;
    int i;
    fpre = f(xpre, line);
    fcur = f(xcur, line);
    if (fpre == 0) return xpre;
    if (fcur == 0) return xcur;
    for (i = 0; i < 40; i++) {
        if (fpre != 0 && fcur != 0 && (signbit(fpre) != signbit(fcur))) {
            xblk = xpre;
            fblk = fpre;
            spre = scur = xcur - xpre;
        }
        if (MS_FABS(fblk) < MS_FABS(fcur)) {
            xpre = xcur;
            xcur = xblk;
            xblk = xpre;
            fpre = fcur;
            fcur = fblk;
            fblk = fpre;
        }
        delta = (xtol + rtol * MS_FABS(xcur)) / 2;
        sbis = (xblk - xcur) / 2;
        if (fcur == 0 || MS_FABS(sbis) < delta) return xcur;
        if (MS_FABS(spre) > delta && MS_FABS(fcur) < MS_FABS(fpre)) {
            if (xpre == xblk) {
                stry = -fcur * (xcur - xpre) / (fcur - fpre);
            } else {
                ms_real dpre = (fpre - fcur) / (xpre - xcur), dblk = (fblk - fcur) / (xblk - xcur);
                stry = -fcur * (fblk * dblk - fpre * dpre) / (dblk * dpre * (fblk - fpre));
            }
            if (2 * MS_FABS(stry) < ms_min(MS_FABS(spre), 3 * MS_FABS(sbis) - delta)) {
                spre = scur;
                scur = stry;
            } else {
                spre = sbis;
                scur = sbis;
            }
        } else {
            spre = sbis;
            scur = sbis;
        }
        xpre = xcur;
        fpre = fcur;
        if (MS_FABS(scur) > delta) xcur += scur;
        else xcur += (sbis > 0 ? delta : -delta);
        fcur = f(xcur, line);
    }
    return xcur;
}

/* The d-axis current of least current for buried magnets, between lo and hi: where the slope
 * of the current squared is nought, or the end it is least at where it is not nought between. */
static ms_real ms_least_current(const ms_line *line, ms_real lo, ms_real hi) {
    ms_real at_lo = ms_slope(lo, line), at_hi = ms_slope(hi, line);
    if (at_lo < 0 && at_hi > 0) return ms_brentq(ms_slope, line, lo, hi);
    return ms_current_squared(lo, line) < ms_current_squared(hi, line) ? lo : hi;
}

/* Magnets on the surface, past the voltage at x = 0: the d-axis current at the voltage's edge,
 * or 1 where the least voltage over [floor_d, 0] is past it. */
static int ms_surface_weakened(const ms_line *line, ms_real i_q, ms_real floor_d, ms_real *i_d) {
    const ms_motor *m = line->m;
    ms_real wl = line->w * m->ld, n2 = m->rs * m->rs + wl * wl, h = wl * line->w * m->psi, g, b0, b1;
    ms_real least = n2 > 0 ? -h / n2 : MS_C(0.0);
    if (least < floor_d) least = floor_d;
    if (ms_excess(least, line) > 0) return 1;
    /* n2·x² + 2h·x + g = 0 with g = |iq·b + c|² - v_max² > 0: its larger root, without cancelling. */
    b0 = -wl * i_q;
    b1 = m->rs * i_q + line->w * m->psi;
    g = b0 * b0 + b1 * b1 - line->v_max * line->v_max;
    *i_d = -g / (h + MS_SQRT(ms_max(h * h - n2 * g, MS_C(0.0))));
    return 0;
}

/* pmsm._state: 0 with the currents found, 1 where the voltage cannot give the torque. */
static int ms_operating_state(const ms_motor *m, ms_real rpm, ms_real torque, ms_real v_max, ms_real *i_d,
                              ms_real *i_q) {
    ms_line line;
    ms_real floor_d = MS_C(-0.999) * m->psi / m->ld, x = 0, v_d, v_q;
    line.m = m;
    line.torque = torque;
    line.w = m->pole_pairs * 2 * MS_PI * rpm / 60;
    line.v_max = v_max;
    if (!(m->ld == m->lq || torque == 0)) {
        ms_real span = 5 * MS_FABS(torque) / (MS_C(1.5) * m->pole_pairs * m->psi) + 1;
        if (m->ld < m->lq) x = ms_least_current(&line, -span > floor_d ? -span : floor_d, 0);
        else x = ms_least_current(&line, 0, span);
    }
    *i_q = ms_iq_for(m, torque, x);
    v_d = m->rs * x - line.w * m->lq * *i_q;
    v_q = m->rs * *i_q + line.w * (m->ld * x + m->psi);
    if (MS_SQRT(v_d * v_d + v_q * v_q) > v_max) {
        ms_real lowest, least, deepest;
        if (m->ld == m->lq) return ms_surface_weakened(&line, *i_q, floor_d, i_d);
        lowest = m->ld >= m->lq ? floor_d : -4 * m->psi / m->ld;
        least = ms_fminbound(ms_excess, &line, lowest, x);
        deepest = ms_excess(least, &line) < ms_excess(lowest, &line) ? least : lowest;
        if (ms_excess(deepest, &line) > 0) return 1;
        x = ms_brentq(ms_excess, &line, deepest, x);
        *i_q = ms_iq_for(m, torque, x);
    }
    *i_d = x;
    return 0;
}

/* regulators.CurrentReference._solved, in float. */
static void ms_solved(const ms_motor *m, ms_real torque, ms_real omega_m, ms_real v_max, ms_real *i_d,
                      ms_real *i_q) {
    ms_real rpm = omega_m * 30 / MS_PI, too_much = 0, d = 0, q = 0;
    int tries, halved = 0;
    for (tries = 0; tries < 12; tries++) {
        if (ms_operating_state(m, rpm, torque, v_max, &d, &q)) {
            too_much = torque;
            torque = torque * MS_C(0.5);
            halved = 1;
            continue;
        }
        if (halved) {
            ms_real low = torque, high = too_much;
            int k;
            for (k = 0; k < 8; k++) {
                ms_real middle = MS_C(0.5) * (low + high), dm, qm;
                if (ms_operating_state(m, rpm, middle, v_max, &dm, &qm)) {
                    high = middle;
                } else {
                    d = dm;
                    q = qm;
                    low = middle;
                }
            }
        }
        *i_d = d;
        *i_q = q;
        return;
    }
    *i_d = MS_C(-0.999) * m->psi / m->ld;
    *i_q = 0;
}

/* The solver's answer at a node of the grid: kept from before where it was met (_node). */
static void ms_node(ms_asking *a, const ms_motor *m, ms_real torque, ms_real omega_m, ms_real v_max, ms_real *pair) {
    int j;
    for (j = 0; j < a->nodes; j++) {
        const ms_real *at = a->node[j];
        if (at[0] == torque && at[1] == omega_m && at[2] == v_max) {
            pair[0] = at[3];
            pair[1] = at[4];
            return;
        }
    }
    ms_solved(m, torque, omega_m, v_max, &pair[0], &pair[1]);
    j = a->next_node;
    a->next_node = (j + 1) % 8;
    if (a->nodes < 8) a->nodes++;
    a->node[j][0] = torque;
    a->node[j][1] = omega_m;
    a->node[j][2] = v_max;
    a->node[j][3] = pair[0];
    a->node[j][4] = pair[1];
}

static void ms_between(ms_asking *a, const ms_motor *m, const ms_real *grid, const ms_real *point, ms_real *i_d,
                       ms_real *i_q) {
    ms_real torque = point[0], omega_m = point[1], v_max = point[2];
    ms_real x = torque / grid[0], y = omega_m / grid[1], k = MS_FLOOR(x), n = MS_FLOOR(y), fx = x - k, fy = y - n;
    ms_real shares[4], out_d = 0, out_q = 0;
    int c;
    shares[0] = (1 - fx) * (1 - fy);
    shares[1] = fx * (1 - fy);
    shares[2] = (1 - fx) * fy;
    shares[3] = fx * fy;
    for (c = 0; c < 4; c++) {
        ms_real pair[2];
        if (!shares[c]) continue;
        ms_node(a, m, (k + (ms_real)(c & 1)) * grid[0], (n + (ms_real)(c >> 1)) * grid[1], v_max, pair);
        out_d += shares[c] * pair[0];
        out_q += shares[c] * pair[1];
    }
    *i_d = out_d;
    *i_q = out_q;
}

/* regulators.CurrentReference._asked, in float. */
static MS_MAYBE_UNUSED void ms_asked(ms_asking *a, const ms_motor *m, ms_real tg, ms_real sg, ms_real torque,
                                     ms_real omega_m, ms_real v_max, ms_real *i_d, ms_real *i_q) {
    ms_real grid[2], point[3];
    if (a->has_last && a->last_t == torque && a->last_w == omega_m && a->last_v == v_max) {
        *i_d = a->last_d;
        *i_q = a->last_q;
        return;
    }
    if (!(tg && sg) || (a->has_seen && a->seen_t == torque && a->seen_w == omega_m && a->seen_v == v_max)) {
        ms_solved(m, torque, omega_m, v_max, i_d, i_q);
        a->has_last = 1;
        a->last_t = torque;
        a->last_w = omega_m;
        a->last_v = v_max;
        a->last_d = *i_d;
        a->last_q = *i_q;
        return;
    }
    a->has_seen = 1;
    a->seen_t = torque;
    a->seen_w = omega_m;
    a->seen_v = v_max;
    grid[0] = tg;
    grid[1] = sg;
    point[0] = torque;
    point[1] = omega_m;
    point[2] = v_max;
    ms_between(a, m, grid, point, i_d, i_q);
}
#endif
