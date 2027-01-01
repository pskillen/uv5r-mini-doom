# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

ifeq ($(wildcard base/Makefile),)
$(error Missing base submodule. Run git submodule update --init)
endif
# A complete source export can build without Git or repository metadata.
ifneq ($(wildcard .git),)
ifneq ($(shell git --no-optional-locks status --porcelain --ignore-submodules=none --untracked-files=normal -- base 2>/dev/null),)
$(warning WARNING - base/ has local changes or differs from the recorded revision. Continuing with this checkout)
endif
endif

PI32V2_LLVM ?= $(HOME)/toolchains/pi32v2-llvm-23.1.6-2/pi32v2-llvm-23.1.6-2-linux-x64/bin
export CPU_EMU ?= $(HOME)/git/pi32v2-emu
export MINI_EMU ?= $(HOME)/git/uv5rmini-emu
export PI32V2_EMU_BUILD := $(CURDIR)/build/emu
export PYTHONDONTWRITEBYTECODE := 1
export PYTHONPATH := $(CURDIR)/base/tests:$(CURDIR)/base/tools:$(CURDIR)/base/art
export THEME ?= plain
export WAD ?= $(HOME)/Downloads/DOSBOX_DOOM/DOOM1.WAD
ifneq ($(THEME),plain)
ifneq ($(THEME),mm9pdy)
$(error THEME must be plain or mm9pdy)
endif
endif

# Only test-update needs OWNER_TOOLS, a directory of private support scripts.
ifeq ($(OWNER_TOOLS),)
ifneq ($(filter test-update,$(MAKECMDGOALS)),)
$(error test-update needs OWNER_TOOLS, the absolute path of the private support scripts)
endif
else ifneq ($(filter test test-update,$(MAKECMDGOALS)),)
ifeq ($(wildcard $(addsuffix /.,$(OWNER_TOOLS))),)
$(error Missing OWNER_TOOLS directory '$(OWNER_TOOLS)')
endif
endif
CLANG := $(PI32V2_LLVM)/clang
FLAGS := --target=pi32v2 -mcpu=r3 -Os -std=gnu17 -Wno-deprecated-non-prototype -ffreestanding -fno-pic -fno-jump-tables -fwrapv -fno-strict-aliasing \
         -Ibase/include -Ibase/src -Igame/engine -DC_ONLY -DFLAT_SPAN -DINSTRUMENTED \
         -DVIEWWINDOWWIDTH=120 -DVIEWWINDOWHEIGHT=112
LINK := $(PI32V2_LLVM)/ld.lld -O0 --threads=1 -T base/src/mini.ld -T game/zone.ld
BASE := $(addprefix base/build/,entry.o board.o lcd.o update.o flash.o hash.o art-$(THEME).o)
GAME := $(patsubst game/%.c,build/%.program.o,$(sort $(wildcard game/*.c game/engine/*.c))) build/data.program.o
.DELETE_ON_ERROR:
.PHONY: all reference sizes FORCE
all: build/app.bin
SOUND_RATE ?= 11025
build/rate: FORCE
	@mkdir -p build
	@if ! grep -qx '$(SOUND_RATE)' $@ 2>/dev/null; then echo '$(SOUND_RATE)' >$@; fi
SOUND_OBJECTS := $(addprefix build/,$(addsuffix .program.o,mixer sound output consumer platform game))
$(SOUND_OBJECTS): build/rate
$(SOUND_OBJECTS): private FLAGS += -DSOUND_RATE=$(SOUND_RATE)
# Keep this phony so switching back to an older art object relinks both images.
reference:
	umask 077 && $(MAKE) -C base THEME=$(THEME) build/app.bin build/synthetic.o
	chmod 600 base/build/app.elf base/build/app.bin
build/%.program.o: game/%.c Makefile
	@mkdir -p $(@D)
	$(CLANG) $(FLAGS) -MMD -MP -c $< -o $@
-include $(GAME:.o=.d)
build/assets.bin: game/convert.py game/engine/sounds.h FORCE
	@mkdir -p build
	@umask 077; trap 'rm -f $@.tmp' EXIT; /usr/bin/python3 -ISB $< balanced >$@.tmp && mv $@.tmp $@
build/data.program.o: game/data.S build/assets.bin
	umask 077 && $(CLANG) $(FLAGS) -DPRIVATE_DATA='"build/assets.bin"' -c $< -o $@
	chmod 600 $@
build/app.elf: reference $(GAME)
	umask 077 && $(LINK) -Map=build/app.map $(BASE) $(GAME) -o $@
	chmod 600 $@
build/synthetic.elf: reference $(GAME)
	umask 077 && $(LINK) -Map=build/synthetic.map $(subst hash.o,synthetic.o,$(BASE)) $(GAME) -o $@
	chmod 600 $@
build/%.bin: build/%.elf
	umask 077 && $(PI32V2_LLVM)/llvm-objcopy -O binary $< $@
	chmod 600 $@
	@if test "$*" = app; then python3 tests/memory.py && test "$$(wc -c <$@)" -le $$((0x77ac8-16384)); fi
sizes: build/app.bin
	$(PI32V2_LLVM)/llvm-size -A build/app.elf
	wc -c build/app.bin

build/shift.so: tests/shift.c $(CPU_EMU)/pi32v2_emu/emu.h
	@mkdir -p build
	cc -O2 -Wall -Wextra -Werror -shared -fPIC -I$(CPU_EMU)/pi32v2_emu $< -o $@
PLAY := $(foreach bus,spi gpio,$(foreach scenario,clear death soak,test-$(scenario)-$(bus)))
.PHONY: $(PLAY) test test-public test-long test-update
$(PLAY): build/app.bin build/shift.so
	python3 tests/play.py $(word 2,$(subst -, ,$@)) $(word 3,$(subst -, ,$@))
# test-public needs public tools and your WAD. test adds the install test when it can.
test: test-public $(if $(OWNER_TOOLS),test-update)
	@$(if $(OWNER_TOOLS),:,echo 'SKIPPED test-update (install test): OWNER_TOOLS is not set and it needs private scripts')
test-public: test-clear-spi test-clear-gpio test-death-spi test-death-gpio
test-long: test-soak-spi test-soak-gpio
test-update: build/app.bin build/synthetic.bin
	python3 tests/update.py

.PHONY: test-clock-spi test-clock-gpio
test-public: test-clock-spi test-clock-gpio
test-clock-spi test-clock-gpio: build/app.bin build/shift.so
	python3 tests/game_clock.py $(word 3,$(subst -, ,$@))

.PHONY: test-rearm-spi test-rearm-gpio
test-public: test-rearm-spi test-rearm-gpio
test-rearm-spi test-rearm-gpio: build/app.bin build/shift.so
	python3 tests/rearm.py $(word 3,$(subst -, ,$@))

CONTROLS := test-controls-spi test-controls-gpio test-fatal-spi test-fatal-gpio
.PHONY: $(CONTROLS) test-stall test-conversion
test-public: $(CONTROLS) test-stall test-conversion
$(CONTROLS): build/app.bin build/shift.so
	python3 tests/controls.py $(word 2,$(subst -, ,$@)) $(word 3,$(subst -, ,$@))
test-stall: build/app.bin
	python3 tests/stall.py
test-conversion: build/assets.bin
	/usr/bin/python3 -ISB tests/conversion.py

# Same program, substituting the part-one timed consumer for the DAC.
build/consumer.program.o: tests/output.c game/sound.h game/mixer.h Makefile
	@mkdir -p build
	$(CLANG) $(FLAGS) -Igame -c $< -o $@
build/audio.elf: reference $(GAME) build/consumer.program.o
	umask 077 && $(LINK) -Map=build/audio.map $(BASE) $(subst build/output.program.o,build/consumer.program.o,$(GAME)) -o $@
	chmod 600 $@

RATES := 11025 22050 44100 48000
MIX_TESTS := $(addprefix test-mix-,$(RATES))
.PHONY: $(MIX_TESTS) test-sound-conversion
test-public: $(MIX_TESTS) test-sound-conversion
test-sound-conversion: build/assets.bin
	/usr/bin/python3 -ISB tests/sound_conversion.py
$(MIX_TESTS): test-mix-%: build/mix-%.bin
	python3 tests/mixer.py $*
build/mix-driver.program.o: tests/mix_driver.c game/mixer.h game/sound.h Makefile
	@mkdir -p build
	$(CLANG) $(FLAGS) -Igame -c $< -o $@
build/mixer-%.program.o: game/mixer.c game/mixer.h game/sound.h game/engine/sounds.h Makefile
	@mkdir -p build
	$(CLANG) $(FLAGS) -DSOUND_RATE=$* -c $< -o $@
build/mix-%.elf: reference build/mixer-%.program.o build/mix-driver.program.o build/data.program.o
	umask 077 && $(LINK) -Map=build/mix-$*.map $(BASE) $(filter %.o,$^) -o $@
	chmod 600 $@

AUDIO_TESTS := $(foreach bus,spi gpio,$(foreach scenario,route combat death controls fault gap load,test-audio-$(scenario)-$(bus)))
.PHONY: $(AUDIO_TESTS)
test-public: $(AUDIO_TESTS)
$(AUDIO_TESTS): build/app.bin build/audio.bin build/shift.so
	python3 tests/audio.py $(word 3,$(subst -, ,$@)) $(word 4,$(subst -, ,$@))

# The real output is qualified only at the native source rate. Other rates
# remain available to the independent mixer and RAM-consumer tests.
SPEAKER_TESTS := $(foreach bus,spi gpio,$(foreach scenario,play clock levels gap exits,test-speaker-$(scenario)-$(bus)))
.PHONY: $(SPEAKER_TESTS)
ifeq ($(SOUND_RATE),11025)
test-public: $(SPEAKER_TESTS)
endif
$(SPEAKER_TESTS): build/app.bin build/shift.so
	python3 tests/speaker.py $(word 3,$(subst -, ,$@)) $(word 4,$(subst -, ,$@))

# The build check on GitHub: no WAD and no private files. In a fresh clone a blank file the size of
# today's converted data stands in for it, so growth of that data is not noticed here, and
# build/app.bin has no game in it until the next ordinary make. Data already in build/ is kept.
BLANK_ASSET_BYTES := 359948
# First 12 KiB of the mm9pdy image as accepted on one radio, copied from base/tools/check.py.
# Change it only after acceptance on a radio, never to match a build.
PROVEN_PREFIX := 6f7892073d57bc3ef51df1b4e2ee1ae77bd43ffebe3261b4acf94d831e1bbe9b
.PHONY: check-build check-theme
check-build:
	$(MAKE) check-theme THEME=plain
	$(MAKE) check-theme THEME=mm9pdy
check-theme:
	@mkdir -p build
	@test -e build/assets.bin || head -c $(BLANK_ASSET_BYTES) /dev/zero >build/assets.bin
	$(MAKE) -o build/assets.bin build/app.bin
	@if [ $(THEME) = mm9pdy ]; then \
	  found=$$(head -c 12288 build/app.bin | sha256sum | cut -d' ' -f1); \
	  if [ "$$found" != "$(PROVEN_PREFIX)" ]; then echo "FAIL mm9pdy recovery prefix is $$found, not the radio-proven one"; exit 1; fi; \
	  echo 'PASS radio-proven mm9pdy recovery prefix'; \
	fi
