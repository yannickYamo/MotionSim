/* fw_app.h: the firmware's application layer, the same on every chip: the state machine and its
 * safe states, the trips at the design's levels, the bring-up modes, and the control law
 * generated for the scheme (motionsim_ctrl.c), stepped once per PWM period.
 *
 * The chip layer (fw_chip.c on the chip, the shim on this machine) owns the registers: it reads
 * the ADC and the encoder into an fw_adc, fills the law's inputs, calls fw_isr() at the PWM
 * centre, and writes back what fw_pwm says: the three compare values as duty shares, and the
 * gates (switching, all off, or the three low switches on).
 *
 * States: INIT -> READY -> RUN; FAULT from READY or RUN on any trip, until fw_clear().
 * C99; ms_real is the law's real (single precision on the chip). */
#ifndef FW_APP_H
#define FW_APP_H

#include "motionsim_ctrl.h"
#include "fw_config.h"

enum { FW_INIT = 0, FW_READY = 1, FW_RUN = 2, FW_FAULT = 3 };
/* The bring-up modes, in the order the bench plan reaches them (FW_MODES in fw_config.h). */
enum { FW_MODE_OFF = 0, FW_MODE_PWM_TEST = 1, FW_MODE_CURRENT = 2, FW_MODE_FULL = 3 };
enum {
    FW_CAUSE_NONE = 0,
    FW_CAUSE_OVERCURRENT = 1,
    FW_CAUSE_OVERVOLTAGE = 2,
    FW_CAUSE_UNDERVOLTAGE = 3,
    FW_CAUSE_OVERTEMPERATURE = 4,
    FW_CAUSE_ENCODER = 5,
    FW_CAUSE_OPEN_PHASE = 6
};
/* The gates: switching as the duties say, every gate off, or the three low switches on. */
enum { FW_GATES_OFF = 0, FW_GATES_SWITCHING = 1, FW_GATES_SHORT = 2 };

/* What the chip layer measured at the PWM centre, in SI units. */
typedef struct fw_adc {
    ms_real i_a, i_b, i_c; /* A, into the motor */
    ms_real v_dc;          /* V, the DC link */
    ms_real temp;          /* degC, the power stage's sensor */
    ms_real theta_e;       /* rad, electrical, as the encoder gives it */
    ms_real omega_m;       /* rad/s, the shaft, as the encoder gives it */
} fw_adc;

/* What the chip layer writes: the compare values as duty shares of the period, and the gates. */
typedef struct fw_pwm {
    ms_real d_a, d_b, d_c;
    int gates;
} fw_pwm;

/* The encoder's plausibility check: the stator flux integrated from the voltage applied and the
 * currents sampled, its active flux against the encoder's angle (control/faults.py). */
typedef struct fw_encoder_watch {
    int started, has_last, has_angle, past;
    ms_real flux_re, flux_im, last_re, last_im, applied_re, applied_im;
    ms_real angle, speed; /* the active flux's angle (rad) and speed (rad/s electrical) */
} fw_encoder_watch;

/* The legs' check: each phase current's mean over the last electrical turn against its amplitude.
 * The ring keeps each sample's three currents and amplitude; sum holds the window's. */
typedef struct fw_leg_watch {
    long n, count, at, past;
    ms_real sum[4];
    ms_real ring[FW_LEG_RING][4];
} fw_leg_watch;

typedef struct fw_app {
    int state, mode, asked, cause, gates;
    unsigned long ticks;
    ms_real speed_at_trip; /* rad/s electrical, the speed the safe state is chosen by */
    motionsim_ctrl_state law;
    motionsim_ctrl_out out;
    ms_real pending[3]; /* the duties asked at the last instant, applied from this one where delayed */
    fw_encoder_watch enc;
    fw_leg_watch legs;
} fw_app;

void fw_init(fw_app *a);
void fw_warm(fw_app *a, const motionsim_ctrl_settled *st);
/* The bench's mode: FW_MODE_OFF stops switching (back to READY), any other is run from READY. */
void fw_command(fw_app *a, int mode);
/* A fault cleared by the bench: back to INIT, the law initialised again. */
void fw_clear(fw_app *a);
/* Once per PWM period, at its centre. */
void fw_isr(fw_app *a, const fw_adc *adc, const motionsim_ctrl_in *in, fw_pwm *pwm);

#endif /* FW_APP_H */
