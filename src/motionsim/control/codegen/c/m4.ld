/* m4.ld: the emulated Cortex-M4's memory (QEMU's machine: 4 MB of code memory at nought, 4 MB of
 * RAM above 0x20000000). The chip's own budget is the firmware project's link.ld. */
ENTRY(Reset_Handler)

MEMORY
{
    CODE (rx) : ORIGIN = 0x00000000, LENGTH = 4M
    RAM (rwx) : ORIGIN = 0x20000000, LENGTH = 4M
}

_estack = ORIGIN(RAM) + LENGTH(RAM);

SECTIONS
{
    .boot : { KEEP(*(.boot)) } > CODE
    .isr_vector 0x400 : { KEEP(*(.isr_vector)) } > CODE /* above the kilobyte m4.c guards */
    .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > CODE
    .ARM.exidx : { *(.ARM.exidx*) } > CODE
    _sidata = LOADADDR(.data);
    .data : { _sdata = .; *(.data*) . = ALIGN(4); _edata = .; } > RAM AT > CODE
    .bss : { _sbss = .; *(.bss*) *(COMMON) . = ALIGN(4); _ebss = .; } > RAM
}
