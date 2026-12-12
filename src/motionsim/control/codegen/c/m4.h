/* m4.h: what the emulated Cortex-M4 (m4.c) gives the programs MotionSim runs on it: bytes in and
 * out, the instructions it ran, a pace for running free, and the way out. */
#ifndef M4_H
#define M4_H

#include <stddef.h>
#include <stdint.h>

/* Bytes from the host, blocking until at least one comes: how many (0 where the host has gone). */
size_t m4_read(uint8_t *to, size_t most);
/* Bytes from the UART, as many as are waiting (the live link's way in: it does not block). */
size_t m4_uart_take(uint8_t *to, size_t most);
void m4_uart_open(void);
void m4_write(const uint8_t *from, size_t n);
/* The instructions the core has run, counted to M4_PER_TICK (a free-running count that wraps). */
uint32_t m4_instructions(void);
/* A beat every `seconds` of the core's own time, counted in m4_beats; 0 stops it. */
void m4_pace(double seconds);
extern volatile uint32_t m4_beats;
/* Sleep until an interrupt: a beat or a byte. */
void m4_idle(void);
void m4_exit(int code);

#endif /* M4_H */
