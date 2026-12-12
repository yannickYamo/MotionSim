# The firmware for the G4-class Cortex-M4F (chips.py, entry stm32g4), built with arm-none-eabi-gcc:
#   make            firmware.elf and firmware.bin, single precision on the chip's FPU
#   make check-syntax   the application and chip layers checked by the host's compiler alone
# The law is the bundle's own (../../core). Flash firmware.bin at 0x08000000 with your probe's tool.
CROSS ?= arm-none-eabi-
CC = $(CROSS)gcc
OBJCOPY = $(CROSS)objcopy
SIZE = $(CROSS)size
CORE = ../../core
CPU = -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
CFLAGS = $(CPU) -std=c99 -O2 -Wall -Wextra -ffunction-sections -fdata-sections -I. -I$(CORE)
LDFLAGS = $(CPU) -T link.ld -nostartfiles -Wl,--gc-sections --specs=nano.specs
SOURCES = fw_chip.c fw_app.c startup.c $(CORE)/motionsim_ctrl.c

firmware.bin: firmware.elf
	$(OBJCOPY) -O binary $< $@
	$(SIZE) $<

firmware.elf: $(SOURCES) fw_app.h fw_config.h fw_regs.h link.ld
	$(CC) $(CFLAGS) $(SOURCES) $(LDFLAGS) -lm -o $@

check-syntax:
	cc -std=c99 -Wall -Wextra -fsyntax-only -I. -I$(CORE) fw_chip.c fw_app.c startup.c

clean:
	rm -f firmware.elf firmware.bin

.PHONY: check-syntax clean
