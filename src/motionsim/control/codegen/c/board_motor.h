/* board_motor.h: the emulated board's motor, shared by its two ports: board.c on this machine and
 * m4_board.c on the emulated Cortex-M4. Included once, after the board's tables (N_IN, SENSED,
 * DUTY_A/B/C, DELAY); it gives the link's ms_link_sense and ms_link_drive.
 *
 * The motor is the design's, in its own axes (d, q), fed the phase voltages the duty cycles set
 * on the DC link, averaged over each period and applied a sample late where the scheme says so,
 * its shaft turned against a load torque a + b w + c w^2 fitted to the twin's run. It is not the
 * twin: a board is never the twin, and the live link shows the two apart. It runs in double on
 * either port (in software on the M4: the motor is the board's, not the chip's).
 *
 * Its figures: rs ld lq psi pp inertia v_dc a b c i_d i_q omega_m theta v_d v_q pace, then the
 * points of the test's command (t speed torque each). */
#ifndef BOARD_MOTOR_H
#define BOARD_MOTOR_H

#include <math.h>
#include <string.h>

enum { T, IA, IB, IC, ID, IQ, THETA, OMEGA, TORQUE, LOAD, VDC, CMD_SPEED, CMD_TORQUE, OMEGA_LOAD };
#define SUBSTEPS 8
#define MOST_POINTS 512
#define N_FIGURES 17

static double fig[N_FIGURES];
static double pts[MOST_POINTS][3];
static int n_pts;
static struct {
    double id, iq, w, th, torque, load;
    double va, vb; /* the voltage applied through the period, in the fixed axes */
    double pa, pb; /* the one asked at the instant before, where it is applied a sample late */
    long k;
} m;

static double asked(int which, double t) {
    int k;
    if (n_pts == 0) return 0.0;
    if (t <= pts[0][0]) return pts[0][which];
    for (k = 1; k < n_pts; k++) {
        if (t < pts[k][0]) {
            double f = (t - pts[k - 1][0]) / (pts[k][0] - pts[k - 1][0]);
            return pts[k - 1][which] + f * (pts[k][which] - pts[k - 1][which]);
        }
    }
    return pts[n_pts - 1][which];
}

static double sensed(int what, double t) {
    double c = cos(m.th), s = sin(m.th);
    double ia = m.id * c - m.iq * s, ib = m.id * s + m.iq * c;
    switch (what) {
    case T: return t;
    case IA: return ia;
    case IB: return -0.5 * ia + 0.5 * sqrt(3.0) * ib;
    case IC: return -0.5 * ia - 0.5 * sqrt(3.0) * ib;
    case ID: return m.id;
    case IQ: return m.iq;
    case THETA: { /* as a sensor gives it: within half a turn of nought (sensing.sensed_angle) */
        double w = fmod(m.th + 3.141592653589793, 6.283185307179586);
        return (w < 0.0 ? w + 6.283185307179586 : w) - 3.141592653589793;
    }
    case OMEGA: case OMEGA_LOAD: return m.w;
    case TORQUE: return m.torque;
    case LOAD: return m.load;
    case VDC: return fig[6];
    case CMD_SPEED: return asked(1, t);
    default: return asked(2, t);
    }
}

void ms_link_sense(ms_real *in) {
    int k;
    double t = (double)m.k * (double)ms_link_ts;
    for (k = 0; k < N_IN; k++) in[k] = (ms_real)sensed(SENSED[k], t);
}

/* The motor through one period under the voltage held in the fixed axes. */
static void turned(double ts) {
    double rs = fig[0], ld = fig[1], lq = fig[2], psi = fig[3], pp = fig[4], j = fig[5];
    double h = ts / SUBSTEPS;
    int k;
    for (k = 0; k < SUBSTEPS; k++) {
        double c = cos(m.th), s = sin(m.th), we = pp * m.w;
        double vd = m.va * c + m.vb * s, vq = -m.va * s + m.vb * c;
        double did = (vd - rs * m.id + we * lq * m.iq) / ld;
        double diq = (vq - rs * m.iq - we * (ld * m.id + psi)) / lq;
        m.torque = 1.5 * pp * (psi * m.iq + (ld - lq) * m.id * m.iq);
        m.load = fig[7] + fig[8] * m.w + fig[9] * m.w * m.w;
        m.id += h * did;
        m.iq += h * diq;
        if (j > 0) m.w += h * (m.torque - m.load) / j;
        m.th += h * pp * m.w;
    }
}

void ms_link_drive(const ms_real *back) {
    double da = back[DUTY_A], db = back[DUTY_B], dc = back[DUTY_C], v = fig[6];
    double mean = (da + db + dc) / 3.0;
    double xa = (da - mean) * v, xb = (db - mean) * v, xc = (dc - mean) * v;
    double alpha = (2.0 * xa - xb - xc) / 3.0, beta = (xb - xc) / sqrt(3.0);
    if (DELAY) {
        m.va = m.pa;
        m.vb = m.pb;
        m.pa = alpha;
        m.pb = beta;
    } else {
        m.va = alpha;
        m.vb = beta;
    }
    turned((double)ms_link_ts);
    m.k++;
}

/* The motor where the test starts, before its first sample run free. */
static void started(void) {
    double c = cos(fig[13]), s = sin(fig[13]);
    memset(&m, 0, sizeof m);
    m.id = fig[10];
    m.iq = fig[11];
    m.w = fig[12];
    m.th = fig[13];
    m.pa = fig[14] * c - fig[15] * s; /* the settled voltage, through the first period */
    m.pb = fig[14] * s + fig[15] * c;
}

#endif /* BOARD_MOTOR_H */
