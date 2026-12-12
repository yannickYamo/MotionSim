/* fw_unit.c: the unit's supervising application layer (fw_unit.h). Plain C99, no allocation.
 *
 * Each sample: INIT -> READY once the bus and the pack are within their levels; READY -> RUN on
 * the bench's command; any trip -> FAULT, latched until the bench initialises it again.
 * The trips and what each holds off:
 *   the bus past FW_U_BUS_OVER          both stages off (the bus stage's clamp has not held it);
 *   the bus under FW_U_BUS_UNDER        both off: the output can no longer form its rated voltage;
 *   the pack under FW_U_PACK_UNDER      both off: the pack is at its cut;
 *   the output's current past its level the inverter off, the bus stage left to hold the bus. */
#include "fw_unit.h"

static int fw_unit_trips(const fw_unit *u, const fw_unit_adc *adc) {
    if (adc->v_bus > FW_U_BUS_OVER) return FW_U_CAUSE_BUS_OVER;
    if (u->state == FW_U_RUN && adc->v_bus < FW_U_BUS_UNDER) return FW_U_CAUSE_BUS_UNDER;
    if (adc->v_pack < FW_U_PACK_UNDER) return FW_U_CAUSE_PACK_UNDER;
    if (adc->i_out > FW_U_OUTPUT_OVER) return FW_U_CAUSE_OUTPUT_OVER;
    return FW_U_CAUSE_NONE;
}

void fw_unit_init(fw_unit *u) {
    u->state = FW_U_INIT;
    u->cause = FW_U_CAUSE_NONE;
    u->run_asked = 0;
    u->inverter_on = u->bus_stage_on = 0;
    u->ticks = 0;
}

void fw_unit_command(fw_unit *u, int run) {
    u->run_asked = run;
}

void fw_unit_isr(fw_unit *u, const fw_unit_adc *adc) {
    int cause;
    u->ticks++;
    if (u->state == FW_U_INIT && adc->v_bus >= FW_U_BUS_UNDER && adc->v_bus <= FW_U_BUS_OVER &&
        adc->v_pack >= FW_U_PACK_UNDER)
        u->state = FW_U_READY;
    if (u->state == FW_U_READY && u->run_asked) u->state = FW_U_RUN;
    if (u->state == FW_U_READY || u->state == FW_U_RUN) {
        cause = fw_unit_trips(u, adc);
        if (cause != FW_U_CAUSE_NONE) {
            u->state = FW_U_FAULT;
            u->cause = cause;
        }
    }
    u->inverter_on = u->state == FW_U_RUN;
    u->bus_stage_on = u->state == FW_U_RUN || (u->state == FW_U_FAULT && u->cause == FW_U_CAUSE_OUTPUT_OVER);
}
