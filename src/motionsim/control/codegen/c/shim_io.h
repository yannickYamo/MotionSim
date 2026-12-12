/* shim_io.h: the firmware shims' way to the twin, own.c's pipe (control/codegen/own_loop.py's
 * Link). Built for this machine, it is the process's standard input and what its standard output
 * was, the process fenced as own.c is before any of the firmware's code runs; built for the
 * emulated Cortex-M4 (MS_M4), it is the core's debug channel (m4.c).
 * Included once, after CPU_SECONDS is defined, by fw_shim.c and fw_unit_shim.c. */
#ifndef SHIM_IO_H
#define SHIM_IO_H

#include <stddef.h>
#include <stdint.h>

#ifdef MS_M4
#include "m4.h"

static const int proto = 0;

static int got(void *to, size_t n) {
    uint8_t *p = (uint8_t *)to;
    while (n > 0) {
        size_t r = m4_read(p, n);
        if (r == 0) return 0;
        p += r;
        n -= r;
    }
    return 1;
}

static int sent(const void *from, size_t n) {
    m4_write((const uint8_t *)from, n);
    return 1;
}
#else
#include <sys/resource.h>
#include <unistd.h>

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
#endif

#endif /* SHIM_IO_H */
