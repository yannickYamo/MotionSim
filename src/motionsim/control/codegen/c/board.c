/* board.c: an emulated board, built for this machine. It stands where a microcontroller will:
 * the link (motionsim_link.c) and the law are the same files a chip builds, and this file is
 * the port: bytes in from the standard input and out on what the standard output was, as a
 * UART carries them; a cycle counter read from the monotonic clock in ns; and, to run free, a
 * control interrupt on its own time base, sample by sample, against a motor of its own
 * (board_motor.h, the same motor the emulated Cortex-M4's port runs: m4_board.c).
 *
 * Its figures come as arguments: rs ld lq psi pp inertia v_dc a b c i_d i_q omega_m theta
 * v_d v_q pace, then the points of the test's command (count, then t speed torque each).
 * pace 1 runs in real time; 0 as fast as it can.
 *
 * Before any of the law's code runs the process is fenced as own.c is. */
#define _DEFAULT_SOURCE
#include "motionsim_link.h"

#include <poll.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

/* @TABLES@ */

#include "board_motor.h"

static int proto = -1;

static void most(int what, rlim_t value) {
    struct rlimit r;
    r.rlim_cur = r.rlim_max = value;
    (void)setrlimit(what, &r);
}

__attribute__((constructor(101))) static void fenced(void) {
    proto = dup(1);
    (void)dup2(2, 1);
    most(RLIMIT_NOFILE, 4);
    most(RLIMIT_FSIZE, 1 << 20);
    most(RLIMIT_CPU, CPU_SECONDS);
#ifdef RLIMIT_NPROC
    most(RLIMIT_NPROC, 0);
#endif
}

void ms_link_send(const uint8_t *bytes, size_t n) {
    while (n > 0) {
        ssize_t r = write(proto, bytes, n);
        if (r <= 0) _exit(2);
        bytes += r;
        n -= (size_t)r;
    }
}

static double now_ns(void) {
#ifdef __APPLE__ /* whose monotonic clock counts in µs: this one counts in ns */
    return (double)clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec * 1e9 + (double)ts.tv_nsec;
#endif
}

const uint32_t ms_link_tick_hz = 1000000000u;
uint32_t ms_link_ticks(void) { return (uint32_t)fmod(now_ns(), 4294967296.0); }

static int read_figures(int argc, char **argv) {
    int k;
    if (argc < 19) return 0;
    for (k = 0; k < N_FIGURES; k++) fig[k] = strtod(argv[1 + k], NULL);
    n_pts = atoi(argv[18]);
    if (n_pts < 0 || n_pts > MOST_POINTS || argc != 19 + 3 * n_pts) return 0;
    for (k = 0; k < 3 * n_pts; k++) pts[k / 3][k % 3] = strtod(argv[19 + k], NULL);
    return 1;
}

/* Run free on its own time: each sample at its instant, start + k ts (times the pace). */
static void free_run(double *origin, int *was) {
    double pace = fig[16], ts = (double)ms_link_ts * 1e9 * pace;
    if (!*was) {
        started();
        *origin = now_ns();
        *was = 1;
    }
    while (ms_link_running() && (pace <= 0.0 || now_ns() >= *origin + (double)m.k * ts)) {
        ms_link_sample();
        if (pace <= 0.0) break;
    }
}

int main(int argc, char **argv) {
    uint8_t buf[4096];
    double origin = 0.0;
    int was = 0;
    if (proto < 0 || !read_figures(argc, argv)) return 3;
    for (;;) {
        struct pollfd p = {0, POLLIN, 0};
        int wait = -1;
        if (ms_link_running()) {
            double next = origin + (double)m.k * (double)ms_link_ts * 1e9 * fig[16];
            wait = fig[16] <= 0.0 ? 0 : (int)fmax(0.0, (next - now_ns()) / 1e6);
        }
        if (poll(&p, 1, wait) > 0) {
            ssize_t r = read(0, buf, sizeof buf);
            if (r <= 0) return 0;
            ms_link_feed(buf, (size_t)r);
        }
        if (ms_link_running()) free_run(&origin, &was);
        else was = 0;
    }
}
