/* motionsim_link.h: the target's side of the link between MotionSim and a board running the
 * exported control law. Portable C99, no allocation: it fits a small microcontroller.
 *
 * (Named motionsim_link and not link: a C library may have a <link.h> of its own.)
 *
 * A frame, all multi-byte fields little-endian:
 *
 *   0xA5 0x5A | len (2) | cmd (1) | seq (1) | payload (len - 2) | crc (2)
 *
 * `len` counts cmd, seq and the payload. The CRC is CRC-16/CCITT-FALSE (polynomial 0x1021,
 * start 0xFFFF, no reflection, no final xor) over len, cmd, seq and the payload. A real is the
 * law's ms_real (4 or 8 bytes, IEEE 754), as HELLO says.
 *
 * What the host asks, and what comes back with the same cmd and seq:
 *   'H' hello              -> version (1), real bytes (1), inputs (2), outputs + wires (2),
 *                             settable figures (2), tick rate in Hz (4), sampling period (real),
 *                             the CRC of the figures' names, each ended by a nought (2)
 *   'I' init               -> (nothing)
 *   'W' warm: 7 reals      -> (nothing). omega_m torque i_d i_q v_d v_q theta, after an init
 *   'S' step: inputs       -> ticks the step took (4), outputs then wires (reals)
 *   'P' set: name length (1), name, real  -> its place (2), the real now held, the sample (4)
 *   'G' get: name length (1), name        -> its place (2), the real held
 *   'T' time               -> ticks of the last step (4), the most (4), tick rate (4), steps (4)
 *   'R' run free: every (2), samples (4; 0: until stopped), count (1), places (2 each)
 *                          -> (nothing); then, unasked, 'D' frames (seq 0): the sample (4),
 *                             the chosen reals, every `every` samples; and 'E' (the sample, 4)
 *                             once the samples asked are run. A place below outputs + wires is
 *                             one of those; past them, an input, as sensed.
 *   'X' stop               -> the samples run free (4)
 * A frame that cannot be taken is answered '!' with the same seq: a code (1) and the cmd (1).
 * A frame whose CRC fails is answered '!' with code 1, and nothing of it is acted on.
 * A request with the seq and cmd of the last one answered is answered again as it was, and
 * not acted on twice: the host asks again when an answer was lost or damaged on the way.
 *
 * The law's side (ms_link_law_*, the tables) is generated for the scheme
 * (motionsim_ctrl_link.c); the port's side is its own: bytes out, a cycle counter, and, to
 * run free, the board's inputs read and its outputs driven at each control interrupt. The port
 * calls ms_link_feed with the bytes it receives, and ms_link_sample from that interrupt; the
 * two must not interrupt each other (feed with the interrupt masked, or from it). */
#ifndef MOTIONSIM_LINK_H
#define MOTIONSIM_LINK_H

#include <stddef.h>
#include <stdint.h>

#include "motionsim_ctrl.h"

#define MS_LINK_VERSION 1
#ifndef MS_LINK_MOST
#define MS_LINK_MOST 2048 /* the most bytes of a frame's payload: a step's answer must fit */
#endif
#ifndef MS_LINK_MOST_STREAMED
#define MS_LINK_MOST_STREAMED 16 /* the most reals streamed */
#endif

#define MS_LINK_BAD_CRC 1
#define MS_LINK_UNKNOWN 2
#define MS_LINK_NO_SUCH 3
#define MS_LINK_BAD_LENGTH 4
#define MS_LINK_RUNNING 5

typedef struct ms_link_param {
    const char *name;
    ms_real *value;
} ms_link_param;

/* The law's side, generated for the scheme. */
extern const ms_link_param ms_link_params[];
extern const uint16_t ms_link_n_params, ms_link_n_in, ms_link_n_back;
extern const ms_real ms_link_ts;
extern ms_real ms_link_in[];   /* the law's inputs, in the order the host sends them */
extern ms_real ms_link_back[]; /* its outputs then its wires */
void ms_link_law_init(void);
void ms_link_law_warm(const ms_real *settled);
uint32_t ms_link_law_step(void); /* ms_link_in to ms_link_back: the ticks the law's own step took */

/* The port's side. */
void ms_link_send(const uint8_t *bytes, size_t n);
uint32_t ms_link_ticks(void); /* a free-running counter: cycles, or ns */
extern const uint32_t ms_link_tick_hz;
void ms_link_sense(ms_real *in);        /* the board's inputs at this interrupt, into ms_link_in */
void ms_link_drive(const ms_real *back); /* the outputs the law put out, to the stage */

/* What the link offers the port. */
void ms_link_feed(const uint8_t *bytes, size_t n);
int ms_link_sample(void); /* one control interrupt: 1 where it ran the law free */
int ms_link_running(void);

#endif /* MOTIONSIM_LINK_H */
