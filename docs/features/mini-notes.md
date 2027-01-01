<!-- SPDX-License-Identifier: GPL-2.0-or-later
     Copyright (C) 2026-2027 MM9PDY -->

# Mini design notes

Reasons, dead ends and open gaps behind [the port](mini.md).

## Where code goes

The first 12 KiB of the `mm9pdy` image is the recovery code proven on a radio, so the speaker
driver and other game features stay in the program, outside it. The base's simple display loop
was too slow for the frame budget. The game uses DMA and an unrolled shifter instead, and
relies on helpers in `base/src/internal.h`. Check those when you update the base.

## Key re-arm

Three simpler rules failed in the emulator:

- Time since the first up reading, without reading the key again: one 24 µs contact opening
  before rendering moved the menu twice.
- Restarting the timer when scans were 5 ms or more apart: with drawing about 2.5 times slower,
  each key worked once and never re-armed.
- Any three up readings spanning 5 ms: two readings microseconds apart, then one after
  rendering, let a bounce through. Hence the reading at least halfway.

Whether 5 ms covers the physical keypad's bounce is unmeasured. A release and press that both
fall between two scans cannot be seen.

## Speaker

The DAC is the only route found. PB8 only enables the amplifier, no timer output reaching the
speaker was found, and the RF chip's tone generator needs RF setup. The sequence comes from
stock V0.27 behaviour. `tests/dac.py` models the same reading, so passing it does not confirm
the hardware. Output at 22,050 Hz would only repeat samples and double the DMA traffic.

The first levels were cautious: the mixer attenuated as well as the DAC. On one radio level 1
was inaudible, 2 too quiet, and 4 to 5 usable with the volume knob. That is why the mixer no
longer attenuates and the default is 3. Several loud voices can therefore clip at any level.

Still unknown: what the DAC plays from an empty ring, and what the speaker does after a stall
or watchdog reset.

## Timing margin

A two-tic frame has 57.1 ms. The slowest frames with sound took about 55 ms in the emulator.
Before sound was added, slowing the whole machine six times stretched the longest gap between
clock reads to about 90 ms, against the 100 ms limit. Measure both before adding per-frame work
or longer gaps between `mini_poll()` calls.

The ordinary board model has no DAC. Clear, death, controls and long runs on the game image
are therefore silent. No target runs the long soak with speaker sound.

## Limits

- The whole game sits in the internal application slot and uses no external flash. The space
  left should be assumed too small for another level as converted today. Any use of external
  storage must first preserve recovery and the user's data.
- The game shows nothing when it falls back from SPI1 to GPIO. The base's own screens stayed on
  SPI1 on one test radio, which does not show that the game's DMA path works there.
- Keep a known source for every font, table and image. The menu letters were drawn afresh
  because the earlier set matched a common 5×7 font of unknown origin.
