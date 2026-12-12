/* fw_regs.h: the registers the chip layer touches, written here by hand from the family's
 * public reference manual (chips.py, entry stm32g4: an Arm Cortex-M4F at 170 MHz). Only what
 * fw_chip.c uses is named; no vendor header or library is needed or included.
 *
 * Built for the chip (arm-none-eabi-gcc, __arm__ defined) the intrinsics are the core's own
 * instructions. Built anywhere else the same header serves as the stub the host compiler checks
 * the chip layer against (`make check-syntax`, or `cc -fsyntax-only`): the registers are the
 * same structs at the same addresses, the intrinsics do nothing. */
#ifndef FW_REGS_H
#define FW_REGS_H

#include <stdint.h>

#define FW_REG volatile uint32_t

typedef struct {
    FW_REG CR, ICSCR, CFGR, PLLCFGR, R0[2], CIER, CIFR, CICR, R1, AHB1RSTR, AHB2RSTR, AHB3RSTR, R2,
        APB1RSTR1, APB1RSTR2, APB2RSTR, R3, AHB1ENR, AHB2ENR, AHB3ENR, R4, APB1ENR1, APB1ENR2, APB2ENR;
} fw_rcc;

typedef struct {
    FW_REG ACR;
} fw_flash;

typedef struct {
    FW_REG CR1, CR2, CR3, CR4, SR1, SR2, SCR, R0, PUCRA, PDCRA, PUCRB, PDCRB, PUCRC, PDCRC, PUCRD, PDCRD,
        PUCRE, PDCRE, PUCRF, PDCRF, PUCRG, PDCRG, R1[10], CR5;
} fw_pwr;

typedef struct {
    FW_REG MODER, OTYPER, OSPEEDR, PUPDR, IDR, ODR, BSRR, LCKR, AFR[2], BRR;
} fw_gpio;

/* The advanced-control timer: centre-aligned PWM with complementary outputs and dead time. */
typedef struct {
    FW_REG CR1, CR2, SMCR, DIER, SR, EGR, CCMR1, CCMR2, CCER, CNT, PSC, ARR, RCR, CCR1, CCR2, CCR3, CCR4,
        BDTR, CCR5, CCR6, CCMR3, DTR2, ECR, TISEL, AF1, AF2;
} fw_tim;

typedef struct {
    FW_REG ISR, IER, CR, CFGR, CFGR2, SMPR1, SMPR2, R0, TR1, TR2, TR3, R1, SQR1, SQR2, SQR3, SQR4, DR, R2[2],
        JSQR, R3[4], OFR1, OFR2, OFR3, OFR4, R4[4], JDR1, JDR2, JDR3, JDR4;
} fw_adc_regs;

typedef struct {
    FW_REG CSR, R0, CCR, CDR;
} fw_adc_common;

#define FW_RCC ((fw_rcc *)0x40021000u)
#define FW_FLASH ((fw_flash *)0x40022000u)
#define FW_PWR ((fw_pwr *)0x40007000u)
#define FW_GPIOA ((fw_gpio *)0x48000000u)
#define FW_GPIOB ((fw_gpio *)0x48000400u)
#define FW_TIM1 ((fw_tim *)0x40012C00u)
#define FW_TIM3 ((fw_tim *)0x40000400u)
#define FW_ADC1 ((fw_adc_regs *)0x50000000u)
#define FW_ADC12 ((fw_adc_common *)0x50000300u)
#define FW_NVIC_ISER ((FW_REG *)0xE000E100u)
#define FW_NVIC_IPR ((volatile uint8_t *)0xE000E400u)
#define FW_SCB_CPACR (*(FW_REG *)0xE000ED88u)

/* Interrupt numbers of the vector table (startup.c). */
#define FW_IRQ_ADC1_2 18
#define FW_IRQ_TIM1_BRK 24

/* Bits used, by register. */
#define FW_RCC_CR_HSION (1u << 8)
#define FW_RCC_CR_HSIRDY (1u << 10)
#define FW_RCC_CR_PLLON (1u << 24)
#define FW_RCC_CR_PLLRDY (1u << 25)
#define FW_RCC_CFGR_SW_PLL 3u
#define FW_RCC_AHB2ENR_GPIOA (1u << 0)
#define FW_RCC_AHB2ENR_GPIOB (1u << 1)
#define FW_RCC_AHB2ENR_ADC12 (1u << 13)
#define FW_RCC_APB1ENR1_TIM3 (1u << 1)
#define FW_RCC_APB1ENR1_PWR (1u << 28)
#define FW_RCC_APB2ENR_TIM1 (1u << 11)

#define FW_TIM_CR1_CEN (1u << 0)
#define FW_TIM_CR1_ARPE (1u << 7)
#define FW_TIM_CR1_CMS_CENTRE1 (1u << 5)
#define FW_TIM_CR2_MMS2_OC4REF (7u << 20)
#define FW_TIM_CR2_MMS2_UPDATE (2u << 20)
#define FW_TIM_DIER_BIE (1u << 7)
#define FW_TIM_SR_BIF (1u << 7)
#define FW_TIM_EGR_UG (1u << 0)
#define FW_TIM_OCM_PWM1 6u
#define FW_TIM_OCM_INACTIVE 4u
#define FW_TIM_BDTR_OSSI (1u << 10)
#define FW_TIM_BDTR_OSSR (1u << 11)
#define FW_TIM_BDTR_BKE (1u << 12)
#define FW_TIM_BDTR_MOE (1u << 15)
#define FW_TIM_BDTR_BKF_8 (8u << 16)

#define FW_ADC_CR_ADEN (1u << 0)
#define FW_ADC_CR_JADSTART (1u << 3)
#define FW_ADC_CR_ADVREGEN (1u << 28)
#define FW_ADC_CR_DEEPPWD (1u << 29)
#define FW_ADC_CR_ADCAL (1u << 31)
#define FW_ADC_ISR_ADRDY (1u << 0)
#define FW_ADC_ISR_JEOS (1u << 6)
#define FW_ADC_IER_JEOSIE (1u << 6)
/* The injected group's trigger: the advanced timer's TRGO2, on its rising edge. */
#define FW_ADC_JSQR_TRGO2_RISING ((8u << 2) | (1u << 7))

#if defined(__arm__)
static inline void fw_irq_on(void) { __asm volatile("cpsie i" ::: "memory"); }
static inline void fw_irq_off(void) { __asm volatile("cpsid i" ::: "memory"); }
static inline void fw_wait(void) { __asm volatile("wfi"); }
#else
static inline void fw_irq_on(void) {}
static inline void fw_irq_off(void) {}
static inline void fw_wait(void) {}
#endif

#endif /* FW_REGS_H */
