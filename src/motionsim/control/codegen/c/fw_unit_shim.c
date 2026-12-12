/* fw_unit_shim.c: the unit's supervising application layer (fw_unit.c) on this machine, its chip
 * layer replaced by the twin of the unit's stages on their one bus (control/shared_bus.py), over
 * own.c's pipe (control/codegen/own_loop.py's Link):
 *   at the start, the 8 bytes "MSOWN01\n";
 *   'i'                  init: 'k' back;
 *   's' + 4 doubles      one sample: v_bus v_pack i_out, and the bench's run command; back the
 *                        state, the cause, and whether the inverter and the bus stage may switch;
 *   'q'                  the end.
 * On this machine it is fenced as own.c is, before any of the firmware's code runs; on the emulated
 * Cortex-M4 (MS_M4) the pipe is the core's debug channel (shim_io.h). */
#define _DEFAULT_SOURCE
#include "fw_unit.h"

#include <stddef.h>

#define CPU_SECONDS 150

#include "shim_io.h"

int main(void) {
    static fw_unit u;
    fw_unit_adc adc;
    double v[4], back[4];
    char op;
    if (proto < 0 || !sent("MSOWN01\n", 8)) return 3;
    while (got(&op, 1)) {
        if (op == 'i') {
            fw_unit_init(&u);
            if (!sent("k", 1)) return 2;
        } else if (op == 's') {
            if (!got(v, sizeof v)) return 2;
            adc.v_bus = v[0];
            adc.v_pack = v[1];
            adc.i_out = v[2];
            fw_unit_command(&u, v[3] != 0.0);
            fw_unit_isr(&u, &adc);
            back[0] = u.state;
            back[1] = u.cause;
            back[2] = u.inverter_on;
            back[3] = u.bus_stage_on;
            if (!sent(back, sizeof back)) return 2;
        } else {
            return op == 'q' ? 0 : 2;
        }
    }
    return 0;
}
