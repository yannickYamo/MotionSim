/* startup.c: the reset and the vector table, in C (no assembler file): the stack's top and the
 * reset handler first, the core's faults, then the chip's interrupts by number. Only the two the
 * firmware uses are named; every other goes to a handler that holds the gates off and waits. */
#include <stdint.h>

#include "fw_regs.h"

extern uint32_t _estack, _sidata, _sdata, _edata, _sbss, _ebss;
int main(void);
void ADC1_2_IRQHandler(void);
void TIM1_BRK_TIM15_IRQHandler(void);

#define FW_IRQS 102

void Reset_Handler(void) {
    uint32_t *from = &_sidata, *to = &_sdata;
    while (to < &_edata) *to++ = *from++;
    for (to = &_sbss; to < &_ebss;) *to++ = 0;
    (void)main();
    for (;;) {
    }
}

/* Anything unexpected: every gate off (the timer's MOE cleared), then nothing more. */
void Default_Handler(void) {
    FW_TIM1->BDTR &= ~FW_TIM_BDTR_MOE;
    for (;;) {
    }
}

typedef void (*fw_vector)(void);

/* A Mac's own compiler, checking the syntax, wants the section named with its segment. */
#ifdef __APPLE__
#define FW_VECTORS "__DATA,isr_vector"
#else
#define FW_VECTORS ".isr_vector"
#endif

__attribute__((section(FW_VECTORS), used)) static const fw_vector vectors[16 + FW_IRQS] = {
    [0] = (fw_vector)(uintptr_t)&_estack,
    [1] = Reset_Handler,
    [2] = Default_Handler, /* NMI */
    [3] = Default_Handler, /* hard fault */
    [4] = Default_Handler, /* memory management */
    [5] = Default_Handler, /* bus fault */
    [6] = Default_Handler, /* usage fault */
    [16 + FW_IRQ_ADC1_2] = ADC1_2_IRQHandler,
    [16 + FW_IRQ_TIM1_BRK] = TIM1_BRK_TIM15_IRQHandler,
};
