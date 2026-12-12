/* m4.c: the emulated Cortex-M4 MotionSim runs the law on (QEMU's machine with a Cortex-M4F, a
 * 25 MHz system clock, its UART and timers): the reset, the vector table, the floating-point unit
 * switched on, and the core's side of what the host sees (m4.h).
 *
 * Bytes to and from the host go over the debug channel (semihosting, as a probe carries it): the
 * emulated UART takes one byte for each turn of the emulator's own loop, a few hundred times
 * slower than a step of the law. The live link reads its few bytes from the UART instead, which
 * does not block while the law runs free.
 *
 * The emulator does not time cycles: it counts instructions (QEMU's -icount, 2^shift ns of the
 * core's own time each). The system's timer counts that time at 25 MHz, so the instructions run
 * are its counts times M4_PER_TICK (40 ns over 2^shift ns), to within M4_PER_TICK.
 *
 * A fault (a hard fault, a bus or usage fault) says so on the host's error stream and stops the
 * emulator, as a crash stops a process. */
#include "m4.h"

#ifndef M4_PER_TICK
#define M4_PER_TICK 5
#endif
#define M4_CLOCK_HZ 25000000.0 /* the system clock, in the core's own time */

#define M4_REG(a) (*(volatile uint32_t *)(a))
#define UART 0x40004000u /* DATA, STATE (1: TX full, 2: RX full), CTRL, INTSTATUS, BAUDDIV */
#define TIMER 0x40000000u /* CTRL, VALUE, RELOAD: counts down at the system clock */
#define SYST_CSR 0xE000E010u
#define SYST_RVR 0xE000E014u
#define SYST_CVR 0xE000E018u
#define NVIC_ISER 0xE000E100u
#define SHCSR 0xE000ED24u
#define CFSR 0xE000ED28u
#define CPACR 0xE000ED88u
#define VTOR 0xE000ED08u
#define MPU_CTRL 0xE000ED94u
#define MPU_RNR 0xE000ED98u
#define MPU_RBAR 0xE000ED9Cu
#define MPU_RASR 0xE000EDA0u

extern uint32_t _estack, _sidata, _sdata, _edata, _sbss, _ebss;
int main(void);

volatile uint32_t m4_beats;
static int in_fd = -1, out_fd = -1, err_fd = -1;

static int semihosted(int op, void *arg) {
    register int r0 __asm("r0") = op;
    register void *r1 __asm("r1") = arg;
    __asm volatile("bkpt 0xAB" : "+r"(r0) : "r"(r1) : "memory");
    return r0;
}

static int opened(uint32_t mode) {
    uint32_t a[3];
    a[0] = (uint32_t)(uintptr_t)":tt";
    a[1] = mode; /* 0: the host's input, 4: its output, 8: its error stream */
    a[2] = 3;
    return semihosted(0x01, a);
}

static void said(int fd, const uint8_t *from, size_t n) {
    uint32_t a[3];
    a[0] = (uint32_t)fd;
    a[1] = (uint32_t)(uintptr_t)from;
    a[2] = (uint32_t)n;
    (void)semihosted(0x05, a);
}

void m4_write(const uint8_t *from, size_t n) { said(out_fd, from, n); }

size_t m4_read(uint8_t *to, size_t most) {
    uint32_t a[3];
    a[0] = (uint32_t)in_fd;
    a[1] = (uint32_t)(uintptr_t)to;
    a[2] = (uint32_t)most;
    return most - (size_t)semihosted(0x06, a); /* it gives back what it did not read */
}

void m4_exit(int code) {
    (void)semihosted(0x18, (void *)(uintptr_t)(code == 0 ? 0x20026u : 0x20023u));
    for (;;) {
    }
}

void m4_uart_open(void) {
    M4_REG(UART + 0x10) = 16;      /* the least divider the UART takes */
    M4_REG(UART + 0x08) = 1u | 2u | 8u; /* transmit, receive, and an interrupt on a byte */
    M4_REG(NVIC_ISER) = 1u;        /* its receive interrupt */
    (void)M4_REG(UART);            /* read once: the emulator then offers the bytes waiting */
}

size_t m4_uart_take(uint8_t *to, size_t most) {
    size_t n = 0;
    while (n < most && (M4_REG(UART + 0x04) & 2u)) to[n++] = (uint8_t)(M4_REG(UART) & 0xFFu);
    return n;
}

void UART0_RX_Handler(void) { M4_REG(UART + 0x0C) = 2u; }

uint32_t m4_instructions(void) { return (0xFFFFFFFFu - M4_REG(TIMER + 0x04)) * (uint32_t)M4_PER_TICK; }

void m4_pace(double seconds) {
    double counts = seconds * M4_CLOCK_HZ;
    M4_REG(SYST_CSR) = 0;
    if (seconds <= 0.0) return;
    M4_REG(SYST_RVR) = counts < 2.0 ? 1u : (counts > 16777215.0 ? 0xFFFFFFu : (uint32_t)counts - 1u);
    M4_REG(SYST_CVR) = 0;
    M4_REG(SYST_CSR) = 7u; /* the core's clock, an interrupt, on */
}

void SysTick_Handler(void) { m4_beats++; }

void m4_idle(void) { __asm volatile("wfi"); }

static void hex(uint8_t *at, uint32_t x) {
    int k;
    for (k = 0; k < 8; k++) at[k] = (uint8_t)"0123456789abcdef"[(x >> (28 - 4 * k)) & 0xFu];
}

/* Any fault: said on the host's error stream, and the emulator stopped. */
void Fault_Handler(void) {
    static uint8_t line[] = "the law faulted on the emulated Cortex-M4 (CFSR 0x00000000)\n";
    hex(line + sizeof line - 11, M4_REG(CFSR));
    if (err_fd < 0) err_fd = opened(8);
    said(err_fd, line, sizeof line - 1);
    m4_exit(1);
}

typedef void (*m4_vector)(void);
static const m4_vector vectors[16 + 1];

/* The first kilobyte guarded as a chip's MPU guards it: a law that reads or writes through a null
 * pointer faults, as it would crash a process. The vector table sits above it (VTOR), the two
 * words the core starts from below. */
static void guarded(void) {
    M4_REG(VTOR) = (uint32_t)(uintptr_t)vectors;
    M4_REG(MPU_RNR) = 0;
    M4_REG(MPU_RBAR) = 0;
    M4_REG(MPU_RASR) = (1u << 28) | (9u << 1) | 1u; /* no access, never run, 2^(9+1) bytes, on */
    M4_REG(MPU_CTRL) = 5u;                          /* on, the default map elsewhere */
    __asm volatile("dsb\n\tisb" ::: "memory");
}

void Reset_Handler(void) {
    uint32_t *from = &_sidata, *to = &_sdata;
    while (to < &_edata) *to++ = *from++;
    for (to = &_sbss; to < &_ebss;) *to++ = 0;
    M4_REG(CPACR) |= 0xFu << 20; /* the FPU: CP10 and CP11 in full */
    M4_REG(SHCSR) |= 7u << 16;   /* bus, usage and memory faults their own: each said */
    __asm volatile("dsb\n\tisb" ::: "memory");
    guarded();
    M4_REG(TIMER + 0x08) = 0xFFFFFFFFu;
    M4_REG(TIMER + 0x04) = 0xFFFFFFFFu;
    M4_REG(TIMER) = 1u;
    in_fd = opened(0);
    out_fd = opened(4);
    err_fd = opened(8);
    m4_exit(main());
}

__attribute__((section(".boot"), used)) static const m4_vector boot[2] = {
    (m4_vector)(uintptr_t)&_estack,
    Reset_Handler,
};

__attribute__((section(".isr_vector"), used)) static const m4_vector vectors[16 + 1] = {
    [0] = (m4_vector)(uintptr_t)&_estack,
    [1] = Reset_Handler,
    [2] = Fault_Handler, /* NMI */
    [3] = Fault_Handler, /* hard fault */
    [4] = Fault_Handler, /* memory management */
    [5] = Fault_Handler, /* bus fault */
    [6] = Fault_Handler, /* usage fault */
    [15] = SysTick_Handler,
    [16] = UART0_RX_Handler,
};
