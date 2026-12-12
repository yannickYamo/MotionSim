/* fw_chip.c: the chip layer for the G4-class Cortex-M4F of chips.py (entry stm32g4): the clock,
 * the advanced timer's centre-aligned PWM with its dead time and break input, the ADC's injected
 * conversions triggered at the PWM centre, the encoder on a timer, and the interrupt that hands
 * all of it to the application layer (fw_app.c) once per period.
 *
 * Everything the design decides is in fw_config.h: the period, the dead time as the timer's
 * DTG field, the ADC's scales, the pins. What a board decides (which pins, which ADC channels,
 * the sensors' gains) is there too, each marked as taken: check them against the board.
 *
 * The bench drives the firmware through fw_bench (set it from a debugger, or from your own
 * serial command): the mode, the commands, and a fault cleared. Nothing else is read. */
#include "fw_app.h"
#include "fw_regs.h"

#include <math.h>

/* What the bench sets: the mode asked (fw_app.h), the speed and torque commanded, and 1 to clear a
 * fault. Read by the interrupt; written by the debugger or a command handler of your own. */
volatile struct {
    int mode;
    float cmd_speed; /* rad/s at the shaft */
    float cmd_torque; /* N.m */
    int clear;
} fw_bench;

static fw_app app;
static fw_pwm pwm;
static int32_t offset[3]; /* the current channels' counts at no current, read at start-up */
static uint16_t encoder_last;
static float omega_filtered;

static void clock_up(void) {
    FW_RCC->APB1ENR1 |= FW_RCC_APB1ENR1_PWR;
    FW_PWR->CR5 &= ~1u; /* range 1 boost: the core at its full clock */
    FW_FLASH->ACR = (FW_FLASH->ACR & ~0xFu) | 4u; /* four wait states at 170 MHz */
    FW_RCC->CR |= FW_RCC_CR_HSION;
    while (!(FW_RCC->CR & FW_RCC_CR_HSIRDY)) {
    }
    /* 16 MHz / 4 x 85 / 2 = 170 MHz: source HSI (2), M - 1 = 3, N = 85, R enabled, R = 2. */
    FW_RCC->PLLCFGR = 2u | (3u << 4) | (85u << 8) | (1u << 24);
    FW_RCC->CR |= FW_RCC_CR_PLLON;
    while (!(FW_RCC->CR & FW_RCC_CR_PLLRDY)) {
    }
    FW_RCC->CFGR = (FW_RCC->CFGR & ~3u) | FW_RCC_CFGR_SW_PLL;
    FW_SCB_CPACR |= 0xFu << 20; /* the floating-point unit on */
}

static void pin_af(fw_gpio *port, unsigned pin, unsigned af) {
    port->MODER = (port->MODER & ~(3u << (2 * pin))) | (2u << (2 * pin));
    port->OSPEEDR |= 3u << (2 * pin);
    port->AFR[pin / 8] = (port->AFR[pin / 8] & ~(0xFu << (4 * (pin % 8)))) | (af << (4 * (pin % 8)));
}

static void pins(void) {
    FW_RCC->AHB2ENR |= FW_RCC_AHB2ENR_GPIOA | FW_RCC_AHB2ENR_GPIOB;
    pin_af(FW_GPIOA, 8, FW_AF_TIM1);       /* CH1, leg a high */
    pin_af(FW_GPIOA, 9, FW_AF_TIM1);       /* CH2, leg b high */
    pin_af(FW_GPIOA, 10, FW_AF_TIM1);      /* CH3, leg c high */
    pin_af(FW_GPIOB, 13, FW_AF_TIM1);      /* CH1N, leg a low */
    pin_af(FW_GPIOB, 14, FW_AF_TIM1);      /* CH2N, leg b low */
    pin_af(FW_GPIOB, 15, FW_AF_TIM1);      /* CH3N, leg c low */
    pin_af(FW_GPIOA, 6, FW_AF_TIM1_BKIN);  /* BKIN: the overcurrent comparator, active low */
    pin_af(FW_GPIOB, 4, FW_AF_TIM3);       /* encoder A */
    pin_af(FW_GPIOB, 5, FW_AF_TIM3);       /* encoder B */
}

/* Each leg's mode: PWM, or held inactive (its high switch off, its low switch on). */
static void legs_mode(unsigned ocm) {
    FW_TIM1->CCMR1 = (FW_TIM1->CCMR1 & ~((7u << 4) | (7u << 12))) | (ocm << 4) | (ocm << 12) | (1u << 3) | (1u << 11);
    FW_TIM1->CCMR2 = (FW_TIM1->CCMR2 & ~(7u << 4)) | (ocm << 4) | (1u << 3);
}

/* TIM1 counting up and down at FW_F_SW: ARR = the timer's clock over twice the switching frequency.
 * CH4 at ARR - 1 makes TRGO2 at the top of the count, the PWM centre, where every low switch is
 * on: the ADC's injected group is started there. The dead time is FW_DTG (fw_config.h). The break
 * input, and the firmware's own trip, clear MOE: every gate off within the timer's own clock. */
static void pwm_init(void) {
    FW_RCC->APB2ENR |= FW_RCC_APB2ENR_TIM1;
    FW_TIM1->CR1 = FW_TIM_CR1_CMS_CENTRE1 | FW_TIM_CR1_ARPE;
    FW_TIM1->PSC = 0;
    FW_TIM1->ARR = FW_ARR;
    /* Compare values loaded at the start of each step of the law (FW_RCR): once a period, or once
     * every few; where the law steps twice a period, at both ends, the converter then started by the
     * update event at each (RCR 0, TRGO2 on update). */
    FW_TIM1->RCR = FW_RCR;
    legs_mode(FW_TIM_OCM_PWM1);
    FW_TIM1->CCMR2 |= (FW_TIM_OCM_PWM1 << 12) | (1u << 11);
    FW_TIM1->CCR1 = FW_TIM1->CCR2 = FW_TIM1->CCR3 = FW_ARR / 2;
    FW_TIM1->CCR4 = FW_ARR - 1;
    FW_TIM1->CCER = (1u << 0) | (1u << 2) | (1u << 4) | (1u << 6) | (1u << 8) | (1u << 10);
    FW_TIM1->CR2 = FW_SAMPLES == 2 ? FW_TIM_CR2_MMS2_UPDATE : FW_TIM_CR2_MMS2_OC4REF;
    FW_TIM1->BDTR = FW_DTG | FW_TIM_BDTR_OSSI | FW_TIM_BDTR_OSSR | FW_TIM_BDTR_BKE | FW_TIM_BDTR_BKF_8;
    FW_TIM1->DIER = FW_TIM_DIER_BIE;
    FW_TIM1->EGR = FW_TIM_EGR_UG;
    FW_TIM1->CR1 |= FW_TIM_CR1_CEN; /* counting, every gate still off: MOE is clear */
}

static void encoder_init(void) {
    FW_RCC->APB1ENR1 |= FW_RCC_APB1ENR1_TIM3;
    FW_TIM3->SMCR = 3u; /* encoder mode 3: both edges of both channels */
    FW_TIM3->CCMR1 = 1u | (1u << 8);
    FW_TIM3->ARR = FW_ENCODER_COUNTS - 1;
    FW_TIM3->CR1 = FW_TIM_CR1_CEN;
}

static uint32_t adc_once(unsigned channel) {
    FW_ADC1->JSQR = channel << 9; /* one conversion, software trigger */
    FW_ADC1->CR |= FW_ADC_CR_JADSTART;
    while (!(FW_ADC1->ISR & FW_ADC_ISR_JEOS)) {
    }
    FW_ADC1->ISR = FW_ADC_ISR_JEOS;
    return FW_ADC1->JDR1;
}

/* The ADC woken, calibrated, the current channels' zero read with every gate off, then the
 * injected group set: i_a, i_b, i_c, v_dc, started by TRGO2. */
static void adc_init(void) {
    int k, n;
    unsigned channel[3] = {FW_ADC_CH_IA, FW_ADC_CH_IB, FW_ADC_CH_IC};
    FW_RCC->AHB2ENR |= FW_RCC_AHB2ENR_ADC12;
    FW_ADC12->CCR = 1u << 16; /* the bus clock over one */
    FW_ADC1->CR = FW_ADC_CR_ADVREGEN;
    for (n = 0; n < 40000; n++) {
    }
    FW_ADC1->CR |= FW_ADC_CR_ADCAL;
    while (FW_ADC1->CR & FW_ADC_CR_ADCAL) {
    }
    FW_ADC1->CR |= FW_ADC_CR_ADEN;
    while (!(FW_ADC1->ISR & FW_ADC_ISR_ADRDY)) {
    }
    for (k = 0; k < 3; k++) {
        uint32_t sum = 0;
        for (n = 0; n < 64; n++) sum += adc_once(channel[k]);
        offset[k] = (int32_t)(sum / 64);
    }
    FW_ADC1->JSQR = 3u | FW_ADC_JSQR_TRGO2_RISING | (FW_ADC_CH_IA << 9) | (FW_ADC_CH_IB << 15) |
                    (FW_ADC_CH_IC << 21) | (FW_ADC_CH_VDC << 27);
    FW_ADC1->IER = FW_ADC_IER_JEOSIE;
    FW_ADC1->CR |= FW_ADC_CR_JADSTART;
}

static void irq_on(int irq, int priority) {
    FW_NVIC_IPR[irq] = (uint8_t)(priority << 4);
    FW_NVIC_ISER[irq / 32] = 1u << (irq % 32);
}

/* The gates as the application layer asks: PWM with MOE set, the three low switches on (each leg
 * held inactive, MOE set), or every gate off (MOE clear: the outputs at their idle levels). */
static void gates(int how) {
    if (how == FW_GATES_OFF) {
        FW_TIM1->BDTR &= ~FW_TIM_BDTR_MOE;
        return;
    }
    legs_mode(how == FW_GATES_SHORT ? FW_TIM_OCM_INACTIVE : FW_TIM_OCM_PWM1);
    FW_TIM1->BDTR |= FW_TIM_BDTR_MOE;
}

static uint32_t compare(ms_real d) {
    float c = (float)d * (float)FW_ARR;
    return c <= 0.0f ? 0u : (c >= (float)FW_ARR ? FW_ARR : (uint32_t)(c + 0.5f));
}

static void encoder_read(fw_adc *adc) {
    uint16_t now = (uint16_t)FW_TIM3->CNT;
    int32_t moved = (int32_t)now - (int32_t)encoder_last;
    if (moved > FW_ENCODER_COUNTS / 2) moved -= FW_ENCODER_COUNTS;
    if (moved < -FW_ENCODER_COUNTS / 2) moved += FW_ENCODER_COUNTS;
    encoder_last = now;
    omega_filtered += ((float)moved * (float)(6.283185307179586 / FW_ENCODER_COUNTS / FW_TS) - omega_filtered) * 0.1f;
    adc->theta_e = (ms_real)fmodf((float)now * (float)(6.283185307179586 * FW_PP / FW_ENCODER_COUNTS), 6.2831853f);
    adc->omega_m = (ms_real)omega_filtered;
}

/* Once per PWM period, at its centre, as the injected group ends. */
void ADC1_2_IRQHandler(void) {
    fw_adc adc;
    motionsim_ctrl_in in;
    ms_real t;
    FW_ADC1->ISR = FW_ADC_ISR_JEOS;
    adc.i_a = (ms_real)(((int32_t)FW_ADC1->JDR1 - offset[0]) * FW_A_PER_COUNT);
    adc.i_b = (ms_real)(((int32_t)FW_ADC1->JDR2 - offset[1]) * FW_A_PER_COUNT);
    adc.i_c = (ms_real)(((int32_t)FW_ADC1->JDR3 - offset[2]) * FW_A_PER_COUNT);
    adc.v_dc = (ms_real)((float)FW_ADC1->JDR4 * FW_V_PER_COUNT);
    adc.temp = (ms_real)FW_T_TAKEN;
    encoder_read(&adc);
    t = (ms_real)((double)app.ticks * FW_TS);
    FW_FILL_IN(&in, &adc, fw_bench.cmd_speed, fw_bench.cmd_torque, t);
    if (fw_bench.clear && app.state == FW_FAULT) {
        fw_bench.clear = 0;
        fw_clear(&app);
    }
    fw_command(&app, fw_bench.mode);
    fw_isr(&app, &adc, &in, &pwm);
    FW_TIM1->CCR1 = compare(pwm.d_a);
    FW_TIM1->CCR2 = compare(pwm.d_b);
    FW_TIM1->CCR3 = compare(pwm.d_c);
    gates(pwm.gates);
}

/* The break input: the timer has already cleared MOE; the application layer is told. */
void TIM1_BRK_TIM15_IRQHandler(void) {
    FW_TIM1->SR = ~FW_TIM_SR_BIF;
    app.state = FW_FAULT;
    app.cause = FW_CAUSE_OVERCURRENT;
    app.gates = FW_GATES_OFF;
}

int main(void) {
    clock_up();
    pins();
    fw_init(&app);
    encoder_init();
    pwm_init();
    adc_init();
    irq_on(FW_IRQ_TIM1_BRK, 0);
    irq_on(FW_IRQ_ADC1_2, 1);
    fw_irq_on();
    for (;;) fw_wait();
}
