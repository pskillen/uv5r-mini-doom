# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Drop a DMA completion mid-frame. Use the base's unbatched PB pin observer."""
from board_game import APP, SYMS, check_pixels
from model import boot, spi_clock

h = boot(APP)
assert h.run_until(SYMS['start_level'], 40_000_000)[1] == 'break'
spi_clock.enable_spi1(h, ticks_hz=48_000_000, source_hz=48_000_000, stall_at=36)
assert h.run_until(SYMS['mini_light'], 9_000_000)[1] == 'break'
assert h.spi1.started == 36 and h.spi1.dma_bytes == 34*256
assert h.lcd.pixels == 2*16384+34*128 and h.edges == 32769*8
check_pixels(h)
print('PASS interrupted DMA, full GPIO replay through the base pin observer')
