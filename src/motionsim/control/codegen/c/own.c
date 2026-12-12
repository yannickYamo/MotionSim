/* own.c: a control law that keeps the interface of an exported one (the drive's motionsim_ctrl.h,
 * or a unit stage's own header), stepped closed loop by a MotionSim run over a pipe: the run sends
 * what the plant did at each sampling instant, and reads back what the law put out. Built and run
 * by control/codegen/own_loop.py, in a process of its own: a law that crashes or loops takes only
 * this process down.
 *
 * The tables put in below give the law's header and three hooks: law_init(), law_warm(w) from
 * N_WARM figures of a running plant, and law_step(v, back) from N_IN inputs into N_BACK figures.
 *
 * The exchange is binary, in the machine's own doubles, on the descriptor the standard output
 * was (the law's own printing goes to the standard error):
 *   at the start, the 8 bytes "MSOWN01\n";
 *   'i'                     init: one byte 'k' back;
 *   'w' + N_WARM doubles    init, then warm from a running plant: 'k' back;
 *   's' + N_IN doubles      one step: N_BACK doubles back;
 *   'q'                     the end.
 *
 * Before any of the law's code can run, the process is fenced: no file or socket can be
 * opened (four descriptors at the most, all taken), nothing written to a file past a megabyte,
 * no process started, and the processor's time held. */
#define _DEFAULT_SOURCE
#include <stddef.h>
#include <string.h>
#include <sys/resource.h>
#include <unistd.h>

/* @TABLES@ */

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

static int got(void *to, size_t n) {
    char *p = (char *)to;
    while (n > 0) {
        ssize_t r = read(0, p, n);
        if (r <= 0) return 0;
        p += r;
        n -= (size_t)r;
    }
    return 1;
}

static int sent(const void *from, size_t n) {
    const char *p = (const char *)from;
    while (n > 0) {
        ssize_t r = write(proto, p, n);
        if (r <= 0) return 0;
        p += r;
        n -= (size_t)r;
    }
    return 1;
}

int main(void) {
    double v[N_IN + 1], warm[N_WARM + 1], back[N_BACK + 1];
    char op;
    if (proto < 0 || !sent("MSOWN01\n", 8)) return 3;
    while (got(&op, 1)) {
        if (op == 'i' || op == 'w') {
            if (op == 'w' && N_WARM > 0 && !got(warm, sizeof(double) * N_WARM)) return 2;
            law_init();
            if (op == 'w') law_warm(warm);
            if (!sent("k", 1)) return 2;
        } else if (op == 's') {
            if (N_IN > 0 && !got(v, sizeof(double) * N_IN)) return 2;
            law_step(v, back);
            if (!sent(back, sizeof(double) * N_BACK)) return 2;
        } else {
            return op == 'q' ? 0 : 2;
        }
    }
    return 0;
}
