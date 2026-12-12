/* fw_unit.h: the application layer of a unit's supervising firmware, the same on every chip: the
 * state machine and its safe states over the unit's stages on their one bus, and the trips at the
 * unit's levels (fw_unit_config.h). Stepped once per sample of the output's controller.
 *
 * The stages' own laws are their exported C (the unit's C export); this layer decides only
 * whether each stage may switch: the output (the inverter) and the bus stage (what holds the bus).
 * Safe state: both held off; the inverter alone off where only the output is at fault. */
#ifndef FW_UNIT_H
#define FW_UNIT_H

#include "fw_unit_config.h"

typedef double fw_real;

enum { FW_U_INIT = 0, FW_U_READY = 1, FW_U_RUN = 2, FW_U_FAULT = 3 };
enum {
    FW_U_CAUSE_NONE = 0,
    FW_U_CAUSE_BUS_OVER = 1,
    FW_U_CAUSE_BUS_UNDER = 2,
    FW_U_CAUSE_PACK_UNDER = 3,
    FW_U_CAUSE_OUTPUT_OVER = 4
};

/* What the chip layer measured at the sample, in SI units. */
typedef struct fw_unit_adc {
    fw_real v_bus;  /* V, the shared bus */
    fw_real v_pack; /* V, the pack's terminals */
    fw_real i_out;  /* A peak, the output's current */
} fw_unit_adc;

typedef struct fw_unit {
    int state, cause, run_asked;
    int inverter_on, bus_stage_on; /* 1: the stage may switch */
    unsigned long ticks;
} fw_unit;

void fw_unit_init(fw_unit *u);
void fw_unit_command(fw_unit *u, int run);
void fw_unit_isr(fw_unit *u, const fw_unit_adc *adc);

#endif /* FW_UNIT_H */
