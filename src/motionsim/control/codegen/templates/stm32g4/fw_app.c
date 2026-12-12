/* fw_app.c: the application layer (fw_app.h). Plain C99 over the law's real, no allocation, no
 * library but math.h; every level it trips at is in fw_config.h with its figure and its source.
 *
 * Each PWM period, at its centre:
 *   1. the trips are judged on what was measured, while the stage is READY or RUN;
 *   2. the state machine moves: INIT -> READY once the link and the temperature are within
 *      their levels, READY -> RUN on the bench's mode, any trip -> FAULT;
 *   3. in RUN the mode runs: the PWM test (every leg at half, the law not stepped), the
 *      current loop (the law with its speed command held at the measured speed), or the full
 *      scheme (the law as generated);
 *   4. in FAULT the gates are the safe state the cause asks (fw_safe). */
#include "fw_app.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#define FW_PI 3.14159265358979323846
#define FW_SQRT3 1.7320508075688772

/* A phase current past a level, either way; past the overcurrent level. */
#define FW_PAST(i, level) ((i) > (ms_real)(level) || (i) < -(ms_real)(level))
#define FW_OVER(i) ((i) > (ms_real)FW_I_TRIP || (i) < -(ms_real)FW_I_TRIP)

#if FW_HAS_ENCODER /* read by the encoder check alone */
static ms_real wrapped(ms_real x) {
    ms_real turn = (ms_real)(2.0 * FW_PI);
    x = (ms_real)fmod((double)x + FW_PI, 2.0 * FW_PI);
    if (x < 0) x += turn;
    return x - (ms_real)FW_PI;
}
#endif

static void clarke(ms_real a, ms_real b, ms_real c, ms_real *re, ms_real *im) {
    *re = (ms_real)((2.0 * a - b - c) / 3.0);
    *im = (ms_real)((b - c) / FW_SQRT3);
}

/* ---- The encoder's plausibility check (control/faults.py, EncoderWatch) ---- */

static void enc_applied(fw_encoder_watch *w, const ms_real d[3], ms_real v_dc) {
    ms_real held[3], mean;
    int k;
    for (k = 0; k < 3; k++) held[k] = d[k] < 0 ? 0 : (d[k] > 1 ? 1 : d[k]);
    mean = (held[0] + held[1] + held[2]) / 3;
    clarke((held[0] - mean) * v_dc, (held[1] - mean) * v_dc, (held[2] - mean) * v_dc, &w->applied_re,
           &w->applied_im);
}

#if FW_HAS_ENCODER /* the check is built where there is an encoder to judge */
static void enc_start(fw_encoder_watch *w, ms_real re, ms_real im, ms_real theta) {
    ms_real c = (ms_real)cos(theta), s = (ms_real)sin(theta);
    ms_real i_d = re * c + im * s, i_q = -re * s + im * c;
    ms_real fd = (ms_real)FW_PSI + (ms_real)FW_LD * i_d, fq = (ms_real)FW_LQ * i_q;
    w->flux_re = fd * c - fq * s;
    w->flux_im = fd * s + fq * c;
    w->started = 1;
}

/* 1 the instant the active flux has stood more than FW_ENC_AGREE from the encoder's angle
 * FW_ENC_RUNNING periods running, judged only while the back-EMF is clear of FW_ENC_FLOOR and
 * where `judged`: the stage doing what it is asked (fw_trips). */
static int enc_sampled(fw_encoder_watch *w, const fw_adc *adc, int applied, int judged) {
    ms_real re, im, last_re = w->last_re, last_im = w->last_im, dt = (ms_real)FW_TS;
    ms_real act_re, act_im, angle, size;
    int had_last = w->has_last;
    clarke(adc->i_a, adc->i_b, adc->i_c, &re, &im);
    w->last_re = re;
    w->last_im = im;
    w->has_last = 1;
    if (!w->started) {
        enc_start(w, re, im, adc->theta_e);
        return 0;
    }
    if (!applied || !had_last) return 0;
    w->flux_re += dt * (w->applied_re - (ms_real)FW_RS * (ms_real)0.5 * (re + last_re) -
                         (ms_real)FW_ENC_LEAK * w->flux_re);
    w->flux_im += dt * (w->applied_im - (ms_real)FW_RS * (ms_real)0.5 * (im + last_im) -
                         (ms_real)FW_ENC_LEAK * w->flux_im);
    act_re = w->flux_re - (ms_real)FW_LQ * re;
    act_im = w->flux_im - (ms_real)FW_LQ * im;
    angle = (ms_real)atan2(act_im, act_re);
    if (w->has_angle) {
        ms_real turned = wrapped(angle - w->angle) / dt;
        ms_real share = (ms_real)(1.0 / FW_SPEED_PERIODS);
        w->speed += (turned - w->speed) * (share < 1 ? share : 1);
    }
    w->angle = angle;
    w->has_angle = 1;
    size = (ms_real)sqrt(act_re * act_re + act_im * act_im);
    /* Judged only while the back-EMF is clear of the floor, and while the flux found is the magnet's
     * own within FW_ENC_FLUX_BAND: a voltage applied other than asked (a leg open, a gate held) moves
     * the integral off it, and is the legs' or the current's trip to see, not the encoder's. */
    if (!judged || size * (ms_real)fabs(w->speed) < (ms_real)FW_ENC_FLOOR || fabs(size - FW_PSI) > FW_ENC_FLUX_BAND) {
        w->past = 0;
        return 0;
    }
    /* The encoder is implausible where its angle stands off the flux's and its speed is not the
     * flux's either (a frozen or slipping count): a voltage applied other than asked moves the angle
     * found, but leaves the encoder turning with the rotor. */
    w->past = fabs(wrapped(angle - adc->theta_e)) > FW_ENC_AGREE &&
                      fabs(adc->omega_m * (ms_real)FW_PP) < (ms_real)FW_ENC_SPEED * fabs(w->speed)
                  ? w->past + 1
                  : 0;
    return w->past >= FW_ENC_RUNNING;
}
#endif

/* ---- The legs' check (control/faults.py, LegWatch), over the last electrical turn ---- */

/* 1 once a phase current's mean over the last turn has stood past FW_LEG_SHARE of the current's
 * amplitude for a whole turn more: a leg whose high switch is open loses its half-wave for good,
 * where a step of the current puts an offset in the window only until the window has passed it. */
static int legs_sampled(fw_leg_watch *w, const fw_adc *adc, ms_real omega_e) {
    ms_real v[4], most = 0, amp;
    double turn = omega_e == 0 ? 0.0 : floor(2.0 * FW_PI / fabs((double)omega_e) / FW_TS + 0.5);
    long n = (long)turn, oldest;
    int k;
    if (turn < 8 || turn > FW_LEG_RING) {
        w->n = 0;
        return 0;
    }
    if (w->n == 0 || labs(n - w->n) * FW_LEG_MOVED > w->n) { /* the speed moved: a new window */
        memset(w->sum, 0, sizeof w->sum);
        w->n = n;
        w->count = w->past = 0;
    }
    v[0] = adc->i_a;
    v[1] = adc->i_b;
    v[2] = adc->i_c;
    v[3] = (ms_real)sqrt((adc->i_a * adc->i_a + adc->i_b * adc->i_b + adc->i_c * adc->i_c) * 2 / 3);
    oldest = (w->at - w->n + FW_LEG_RING) % FW_LEG_RING;
    for (k = 0; k < 4; k++) {
        if (w->count >= w->n) w->sum[k] -= w->ring[oldest][k];
        w->sum[k] += v[k];
        w->ring[w->at][k] = v[k];
    }
    w->at = (w->at + 1) % FW_LEG_RING;
    if (w->count < w->n) w->count++;
    if (w->count < w->n) return 0;
    amp = w->sum[3] / (ms_real)w->n;
    if (amp < (ms_real)FW_LEG_LEAST) {
        w->past = 0;
        return 0;
    }
    for (k = 0; k < 3; k++) most = fabs(w->sum[k]) > most ? (ms_real)fabs(w->sum[k]) : most;
    w->past = most / (ms_real)w->n > (ms_real)FW_LEG_SHARE * amp ? w->past + 1 : 0;
    return w->past > w->n;
}

/* ---- The speed the safe state is chosen by, and the safe state ---- */

static ms_real speed_e(const fw_app *a, const fw_adc *adc) {
#if FW_HAS_ENCODER
    (void)a;
    return adc->omega_m * (ms_real)FW_PP;
#elif FW_SPEED_OUT
    (void)adc;
    return a->out.omega_m * (ms_real)FW_PP;
#else
    (void)a;
    (void)adc;
    return 0;
#endif
}

/* The gates a cause asks for. Overcurrent and undervoltage: every gate off, whatever the speed
 * (a short asked onto a leg whose high switch may be stuck on would be a shoot-through).
 * Overvoltage: the three low switches on, which returns nothing to the link. Every other
 * cause: shorted above the speed where the magnet's voltage passes the link (switched off,
 * the motor would charge it through the diodes), off below it, with the lab's band. */
static int fw_safe(const fw_app *a, ms_real w_e) {
    ms_real w = (ms_real)fabs(w_e);
    if (a->cause == FW_CAUSE_OVERCURRENT || a->cause == FW_CAUSE_UNDERVOLTAGE) return FW_GATES_OFF;
    if (a->cause == FW_CAUSE_OVERVOLTAGE) return FW_GATES_SHORT;
    if (a->gates == FW_GATES_SHORT) return w > (ms_real)(FW_BAND * FW_W_BRIDGE) ? FW_GATES_SHORT : FW_GATES_OFF;
    return w > (ms_real)FW_W_BRIDGE ? FW_GATES_SHORT : FW_GATES_OFF;
}

static int fw_trips(fw_app *a, const fw_adc *adc) {
    if (FW_OVER(adc->i_a) || FW_OVER(adc->i_b) || FW_OVER(adc->i_c)) return FW_CAUSE_OVERCURRENT;
    if (adc->v_dc > (ms_real)FW_V_OVER) return FW_CAUSE_OVERVOLTAGE;
    if (a->state == FW_RUN && adc->v_dc < (ms_real)FW_V_UNDER) return FW_CAUSE_UNDERVOLTAGE;
    if (adc->temp > (ms_real)FW_T_OVER) return FW_CAUSE_OVERTEMPERATURE;
    if (a->state != FW_RUN || a->mode == FW_MODE_PWM_TEST) return FW_CAUSE_NONE;
    if (legs_sampled(&a->legs, adc, speed_e(a, adc))) return FW_CAUSE_OPEN_PHASE;
#if FW_HAS_ENCODER
    /* The flux is integrated on the voltage asked: the encoder is judged against it only while the
     * stage does what it is asked, every current within the drive's limit and no leg suspected. */
    if (enc_sampled(&a->enc, adc, a->ticks > 1, a->legs.past == 0 && !FW_PAST(adc->i_a, FW_I_LIMIT) &&
                    !FW_PAST(adc->i_b, FW_I_LIMIT) && !FW_PAST(adc->i_c, FW_I_LIMIT)))
        return FW_CAUSE_ENCODER;
#endif
    return FW_CAUSE_NONE;
}

static void fw_fault(fw_app *a, int cause, const fw_adc *adc) {
    a->state = FW_FAULT;
    a->cause = cause;
    a->speed_at_trip = cause == FW_CAUSE_ENCODER ? a->enc.speed : speed_e(a, adc);
    a->gates = fw_safe(a, a->speed_at_trip);
}

/* ---- The calls ---- */

void fw_init(fw_app *a) {
    memset(a, 0, sizeof *a);
    a->state = FW_INIT;
    a->gates = FW_GATES_OFF;
    motionsim_ctrl_init(&a->law);
}

void fw_warm(fw_app *a, const motionsim_ctrl_settled *st) {
    motionsim_ctrl_warm(&a->law, st);
}

void fw_command(fw_app *a, int mode) {
    a->asked = mode;
}

void fw_clear(fw_app *a) {
    int asked = a->asked;
    fw_init(a);
    a->asked = asked;
}

static void fw_states(fw_app *a, const fw_adc *adc) {
    if (a->state == FW_INIT && adc->v_dc >= (ms_real)FW_V_UNDER && adc->v_dc <= (ms_real)FW_V_OVER &&
        adc->temp <= (ms_real)FW_T_OVER)
        a->state = FW_READY;
    if (a->state == FW_READY && a->asked != FW_MODE_OFF) {
        a->state = FW_RUN;
        a->mode = a->asked;
    } else if (a->state == FW_RUN && a->asked == FW_MODE_OFF) {
        a->state = FW_READY;
        a->mode = FW_MODE_OFF;
    }
}

static void fw_run(fw_app *a, const fw_adc *adc, const motionsim_ctrl_in *in, fw_pwm *pwm) {
    ms_real now[3], applied[3];
    int k;
    if (a->mode == FW_MODE_PWM_TEST) {
        now[0] = now[1] = now[2] = (ms_real)0.5;
    } else {
        motionsim_ctrl_in asked = *in;
        if (a->mode == FW_MODE_CURRENT) FW_CURRENT_MODE(&asked, adc);
        motionsim_ctrl_step(&a->law, &asked, &a->out);
        now[0] = a->out.d_a;
        now[1] = a->out.d_b;
        now[2] = a->out.d_c;
    }
    for (k = 0; k < 3; k++) {
        applied[k] = FW_DELAY && a->ticks > 1 ? a->pending[k] : now[k];
        a->pending[k] = now[k];
    }
    enc_applied(&a->enc, applied, adc->v_dc);
    pwm->d_a = now[0];
    pwm->d_b = now[1];
    pwm->d_c = now[2];
    pwm->gates = FW_GATES_SWITCHING;
}

void fw_isr(fw_app *a, const fw_adc *adc, const motionsim_ctrl_in *in, fw_pwm *pwm) {
    int cause;
    a->ticks++;
    fw_states(a, adc);
    if (a->state == FW_READY || a->state == FW_RUN) {
        cause = fw_trips(a, adc);
        if (cause != FW_CAUSE_NONE) fw_fault(a, cause, adc);
    }
    if (a->state == FW_RUN) {
        fw_run(a, adc, in, pwm);
        a->gates = FW_GATES_SWITCHING;
        return;
    }
    if (a->state == FW_FAULT) {
        a->gates = fw_safe(a, a->cause == FW_CAUSE_ENCODER ? a->speed_at_trip : speed_e(a, adc));
    } else {
        a->gates = FW_GATES_OFF;
    }
    pwm->d_a = pwm->d_b = pwm->d_c = (ms_real)0.5;
    pwm->gates = a->gates;
}
