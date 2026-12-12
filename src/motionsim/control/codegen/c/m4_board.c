/* m4_board.c: the link's port on the emulated Cortex-M4 (m4.c). The law, its link glue and the
 * link are the files board.c builds on this machine, built here for the core in single precision
 * as a G4-class chip runs them; this file gives the link its bytes, its counter and, to run free,
 * the board's motor (board_motor.h).
 *
 * In the loop the host's bytes come over the debug channel, a step at a time. Running free (the
 * live link) they come over the UART, which does not block: the law steps at each beat of the
 * core's own clock (the test's sampling period times the pace), the core asleep in between.
 *
 * The counter the link reads is instructions (m4.c): ms_link_tick_hz is the chip's clock, so a
 * step's ticks over it are the time the step takes at one instruction a cycle, the least it can. */
#include "motionsim_link.h"

#include "m4.h"

/* @TABLES@ */

#include "board_motor.h"

const uint32_t ms_link_tick_hz = M4_CHIP_HZ;
uint32_t ms_link_ticks(void) { return m4_instructions(); }
void ms_link_send(const uint8_t *bytes, size_t n) { m4_write(bytes, n); }

static void figured(void) {
    int k;
    for (k = 0; k < N_FIGURES; k++) fig[k] = FIGURES[k];
    n_pts = N_POINTS;
    for (k = 0; k < 3 * N_POINTS; k++) pts[k / 3][k % 3] = POINTS[k];
}

/* Running free: the next sample, where it is due by the beats since it began. One a pass, so a
 * byte from the host is taken between two samples even where the core runs behind its beats. */
static int ran_free(uint32_t *began, int *was) {
    if (!*was) {
        started();
        *began = m4_beats;
        *was = 1;
    }
    if (fig[16] > 0.0 && (uint32_t)m.k > m4_beats - *began) return 0;
    ms_link_sample();
    return 1;
}

int main(void) {
    static uint8_t buf[4096];
    uint32_t began = 0;
    int was = 0;
    size_t n;
    figured();
    if (!LIVE) {
        while ((n = m4_read(buf, sizeof buf)) > 0) ms_link_feed(buf, n);
        return 0;
    }
    m4_uart_open();
    m4_pace((double)ms_link_ts * fig[16]);
    for (;;) {
        int ran = 0;
        n = m4_uart_take(buf, sizeof buf);
        if (n > 0) ms_link_feed(buf, n);
        if (ms_link_running()) ran = ran_free(&began, &was);
        else was = 0;
        if (n == 0 && !ran) m4_idle();
    }
}
