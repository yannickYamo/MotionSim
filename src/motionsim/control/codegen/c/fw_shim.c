/* fw_shim.c: the firmware's application layer (fw_app.c) and the law, on this machine, with the
 * chip layer replaced by the twin. Where the chip's ADC interrupt reads its injected conversions
 * and the encoder, this reads them from the twin over a pipe; where it writes the compare values
 * and the gates to the timer, this sends them back, and the twin drives its stage with them.
 * Built and stepped by control/codegen/faults_firmware.py, in a process of its own.
 *
 * The exchange is own.c's (control/codegen/own_loop.py's Link), in the machine's own doubles:
 *   at the start, the 8 bytes "MSOWN01\n";
 *   'i'                         init: 'k' back;
 *   'w' + 7 doubles             init, then warm the law from a running drive: 'k' back;
 *   's' + N_IN + 8 doubles      one PWM period: the law's inputs, then the ADC as the chip layer
 *                               reads it (i_a i_b i_c v_dc temp theta_e omega_m) and the bench's
 *                               mode; back N_OUT outputs, N_WIRES wires, and the firmware's
 *                               state, cause, gates and three compare values (as duty shares);
 *   'q'                         the end.
 *
 * The compare values go back unrounded: on the chip each is a whole count of the timer (one in
 * FW_ARR), which the twin does not take, so that a run with no fault is the lab's own.
 * On this machine it is fenced as own.c is, before any of the firmware's code runs; on the emulated
 * Cortex-M4 (MS_M4) the pipe is the core's debug channel and the firmware runs in single precision,
 * the chip's (shim_io.h). */
#define _DEFAULT_SOURCE
#include "fw_app.h"

#include <stddef.h>
#include <string.h>

/* @TABLES@ */

#include "shim_io.h"

#define N_ADC 8
#define N_STATUS 6

static void period(fw_app *a, const double *v, double *back) {
    motionsim_ctrl_in in;
    fw_adc adc;
    fw_pwm pwm;
    const double *m = v + N_IN;
    int k;
    memset(&in, 0, sizeof in);
    take(&in, v);
    adc.i_a = (ms_real)m[0];
    adc.i_b = (ms_real)m[1];
    adc.i_c = (ms_real)m[2];
    adc.v_dc = (ms_real)m[3];
    adc.temp = (ms_real)m[4];
    adc.theta_e = (ms_real)m[5];
    adc.omega_m = (ms_real)m[6];
    fw_command(a, (int)m[7]);
    fw_isr(a, &adc, &in, &pwm);
    for (k = 0; k < N_OUT; k++) back[k] = (double)*(const ms_real *)((const char *)&a->out + OUT_AT[k]);
    for (k = 0; k < N_WIRES; k++)
        back[N_OUT + k] = (double)*(const ms_real *)((const char *)&a->law.wires + WIRE_AT[k]);
    back[N_OUT + N_WIRES] = a->state;
    back[N_OUT + N_WIRES + 1] = a->cause;
    back[N_OUT + N_WIRES + 2] = pwm.gates;
    back[N_OUT + N_WIRES + 3] = (double)pwm.d_a;
    back[N_OUT + N_WIRES + 4] = (double)pwm.d_b;
    back[N_OUT + N_WIRES + 5] = (double)pwm.d_c;
}

int main(void) {
    static fw_app a;
    motionsim_ctrl_settled st;
    double v[N_IN + N_ADC], warm[7], back[N_OUT + N_WIRES + N_STATUS];
    char op;
    if (proto < 0 || !sent("MSOWN01\n", 8)) return 3;
    while (got(&op, 1)) {
        if (op == 'i' || op == 'w') {
            if (op == 'w' && !got(warm, sizeof warm)) return 2;
            fw_init(&a);
            if (op == 'w') {
                st.omega_m = warm[0];
                st.torque = warm[1];
                st.i_d = warm[2];
                st.i_q = warm[3];
                st.v_d = warm[4];
                st.v_q = warm[5];
                st.theta = warm[6];
                fw_warm(&a, &st);
            }
            if (!sent("k", 1)) return 2;
        } else if (op == 's') {
            if (!got(v, sizeof v)) return 2;
            period(&a, v, back);
            if (!sent(back, sizeof back)) return 2;
        } else {
            return op == 'q' ? 0 : 2;
        }
    }
    return 0;
}
