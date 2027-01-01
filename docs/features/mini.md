<!-- SPDX-License-Identifier: GPL-2.0-or-later
     Copyright (C) 2026-2027 MM9PDY -->

# Mini game and recovery

**Status** One test radio ran E1M1 at the right speed with speaker sound.
The current sound levels, clock retry and menu letters have only run in the emulator.

[Build and controls](../../README.md) · [Memory map](https://github.com/pskillen/uv5r-mini-base/blob/abea1527a42bbc168b107beb32e4af02ce1908e9/docs/startup.md) ·
[Recovery protocol](https://github.com/pskillen/uv5r-mini-base/blob/abea1527a42bbc168b107beb32e4af02ce1908e9/docs/update.md) · [Hardware evidence](https://github.com/pskillen/uv5r-mini-base/blob/abea1527a42bbc168b107beb32e4af02ce1908e9/docs/SOURCES.md) ·
[Design notes](mini-notes.md)

## Runtime

The root Makefile builds the base demo with the selected [update artwork](https://github.com/pskillen/uv5r-mini-base/blob/abea1527a42bbc168b107beb32e4af02ce1908e9/docs/art.md)
and links the same base objects with the game. The default is `THEME=plain`. Use `THEME=mm9pdy`
on each build or test invocation for the callsign screen. The demo and requested game images
relink even when the selected art object is older than the last build.

The base linker routes every `*program.o` to the application and keeps the first 12 KiB
independent. Each build checks the selected art object, then compares the protected bytes
and recovery and RAM layout with the matching demo. Both themes currently use 459,860
bytes of the image slot and leave 30,324 bytes free. Run `make sizes` to check the
selected build. The game places the indexed screen in BSS. The allocator uses 16-byte
paragraphs from the aligned end of BSS up to the 8 KiB stack reservation.

`game/platform.c` polls the watchdog, switch and matrix between tics, around rendering, every
eight LCD rows and while pacing. The first down scan latches a press for the next tic,
even for a tap that ends before that tic. Movement and continuous fire use the live
level and release immediately.

Menu actions, Use and restart require a fresh press. Each key re-arms on three
successive observations of release. The first up scan starts a 5 ms timer. An up
scan at least halfway through confirms the release, and a later up scan at or
after 5 ms re-arms the key. Both times are measured from the first up scan.
Extra early scans are harmless. Any down scan before re-arming cancels the release.

A slow display can leave more than 5 ms between scans. Such a gap never resets
the timer, and a single scan can confirm only one stage. Two scans a few
microseconds apart just before rendering therefore count as one observation.
Even when every scan takes longer than 5 ms, three consecutive up scans suffice.

The game leaves Timers 0, 1 and 2 to the [base clock](https://github.com/pskillen/uv5r-mini-base/blob/abea1527a42bbc168b107beb32e4af02ce1908e9/docs/startup.md#the-shared-clock).
`mini_ticks()` extends a 16-bit counter to an unsigned 32-bit count at 375 kHz. The
fine counter wraps every 174.8 ms. If Timer 0 fails its checks, whole wraps between
reads are lost. Sample at least every **100 ms**, including during loads and drawing.
`mini_poll()` samples the clock and services the watchdog and power switch. The
watchdog may need shorter intervals.

The pacing loop subtracts unsigned samples across rollover. Each count contributes
35 units and a tic costs 375,000 units. The loop waits for two tics, runs at most six
after a delay and keeps the fractional remainder. Menu holds use tics. The score
uses level time, which pauses in the menu. Key release and the SPI1 timeout use
elapsed clock counts.

The base initialises the panel and leaves a full-screen window. Each frame begins with RAMWR.
The game expands one row into a 256-byte buffer using the palette's high-byte-first layout.
SPI1 sends it by DMA. If the base already selected GPIO, the game shifts each byte through PB1
on PB0 rising edges, preserving other pins. A bounded SPI timeout replays the frame from row
zero on GPIO. The program uses the pinned internal LCD mode and P33 helpers for this path.
D/C uses the banked P33 output register (0x8099). Only R1 changes, preserving the R0 LED.
Recovery retains its own synchronous drawing and separate power handling.

An engine error draws a red background with four rows of eight cells. Read left to right,
top to bottom, white for one and black for zero. The value is the address of the diagnostic
format string in the matching ELF. The fault loop continues polling power. The boot chord
is checked before launch, even with old game RAM present.

## Sound effects

Hold Menu to pause. On any menu row, press 1 to lower Sound or 3 to raise it.
Sound starts at 3. The setting lasts until power-off, including across restarts.
At 0 the game skips mixing. Pause, death, level setup, the score screen, a fatal
error and power-off stop playback and discard queued samples. Closing the menu
resumes with an empty mix. The exit switch triggers on the last game tic and
its sound is cut off by the score screen. The player death animation is silent.

The original Doom64KB calls supply the origin and effect ID. The converter selects
32 effects for the weapons, enemies, pickups, barrels and moving sectors reachable
in single-player E1M1 at medium skill. See `effects` in [the converter](../../game/convert.py).
The unused map marker at index 0 holds the sound directory, IMA transition table
and 4-bit clips. DMX samples stay at 11,025 Hz. The converter trims the 16 guard
samples at each end and applies a 32-sample fade at both ends.

The four mono channels track moving sources once per game tic. Gain falls from
full at 160 map units to zero at 1,200. A new sound replaces the previous one on
the same origin, with pickups in their own class. If all channels are occupied,
the first of equal or lower priority gives way. A short fade smooths replacement
and origin removal. The mixer saturates the sum to signed 16-bit PCM. Higher
output rates use sample hold with an integer phase carried across calls.

### Speaker and menu diagnostics

The [driver](../../game/output.c) follows the V0.27 mono right-channel sequence.
The register order comes from the stock trace and static reading. The driver
uses no DAC interrupt and makes no changes to RF, P33, timers or saved
calibration. Trims are zero.

The driver advances the cold sequence at normal game polls, including a
100 ms settling period. With PB8 low it queues silence, then measures the
read position against `mini_ticks()` for at least 24 ms. The nominal rate is
11,025 Hz, code 13. The driver waits for room in the current 16-bit timer
period before measuring. If the check still crosses the boundary it runs once
more, and a second crossing fails. A failed check powers down audio for the rest of that boot.

| Sound line | Meaning |
| --- | --- |
| Normal controls and level | The measured rate passed within 5% of nominal |
| DEAD 0 | The read position did not move |
| RATE followed by Hz | The rate was out of tolerance. RATE 0 also indicates a build with another output rate |
| TIME followed by a number | The low 16 bits of the clock wrapped during both measurements, so the number may be wrong |
| RING followed by Hz | A position was invalid or the free count disagreed with read progress |

The mixer always runs at full scale and the DAC sets the loudness. The volume
knob applies on top. Level 5 uses the stock beep's analogue gain of 10 and digital
level of 0x4000 as the ceiling. The actual dB per gain step is unknown.

The amplifier stays off until there are nonzero samples. PB8 rises with both
levels at zero. Gain and digital level follow at least 6 ms later, then the
last analogue switch after at least another 4 ms. After 750 ms without new
signal the driver drops the digital level, waits 4 ms, drops gain and waits
another 4 ms before lowering PB8. Pause and mute start that sequence immediately
and erase queued audio. The DAC continues consuming zeros while quiet.

### Buffering and shutdown

`sound_poll()` runs during pacing, between tics, after rendering and every eight
LCD rows. The producer wraps after 1,379 signed mono samples. A separate
32-byte-aligned DMA ring wraps after 1,380 samples, leaving one slot unused.
The driver reads the hardware write position and free count, copies only
the available span and synchronises memory before and after each nonzero
commit. Normal buffering is about 125 ms. This leaves roughly 25 ms in
reserve after a 100 ms polling gap. Empty-ring behaviour is unknown.

The fatal screen and power switch stop the DAC before control leaves the
game. PTT-A is Fire, so no key combination enters the updater during play. The power check precedes the base's non-returning
off path. A frozen clock triggers a bounded emergency mute. The boot chord
enters recovery before the game runs. The game cannot intercept a hard reset,
a completely stalled CPU or a direct jump into the base's fault handler.
Recovery reuses the ring's RAM, which is why game exits stop DMA first.

The independent RAM consumer tests start at level 2. Speaker tests exercise the regular game image, which starts at level 3. Mixer
tests cover all four rates. Only the default `SOUND_RATE=11025` enables the
speaker on this build.

## Checks

Run these targets from the repository root. Replace `*` with `spi` or `gpio`
for each pair. See [requirements](../../README.md#what-you-can-run) for the
public checks and for what GitHub runs. Only `test-update` needs `OWNER_TOOLS` set to
the private support directory. Use at most four jobs.

| Target | Coverage |
| --- | --- |
| `test-conversion` | Alternate WAD paths, missing files, directories, FIFOs, links, size and digest refusals, bounded reads and identical conversions |
| `test-clear-spi`, `test-clear-gpio` | Recorded keypad chords, exit hook, score labels, counters and time, release and restart, frame budget and cadence |
| `test-death-spi`, `test-death-gpio` | Enemy fire, death and Use to respawn |
| `test-clock-spi`, `test-clock-gpio` | Compare clock ticks, watchdog feeds and game pacing with machine time through loading, play, menu and restart with Timer 0 healthy and stuck |
| `test-controls-spi`, `test-controls-gpio` | D/C isolation, short press and bounce, clock wrap and catch-up, weapons, palette adjustment, Menu and Exit to resume, shutdown |
| `test-rearm-spi`, `test-rearm-gpio` | Four Down presses and three-scan releases at 1×, 2.5×, 3× and 6× timer stretch, plus Menu at 3× |
| `test-fatal-spi`, `test-fatal-gpio` | Inject an error, inspect all cells, switch off and reboot into recovery. The closing cable ping needs the private cable tool |
| `test-stall` | Stall row DMA and observe GPIO replay with the base's original pin callbacks |
| `test-update` | Radio-proven `mm9pdy` prefix, waiting-screen pixels on both images, finished-image chord and ping, synthetic staging, PA13 reinstall and PD3 replacement by the demo. Needs `OWNER_TOOLS` |
| `test-sound-conversion` | DMX rejection cases, sound inventory and repeatable private output |
| `test-mix-11025`, `test-mix-22050`, `test-mix-44100`, `test-mix-48000` | Target samples against a separate Python decoder and channel model |
| `test-audio-route-*`, `test-audio-combat-*` | Recorded sound tics through the exit and a monster kill |
| `test-audio-death-*`, `test-audio-controls-*`, `test-audio-fault-*` | Stop and resume paths, volume bounds, power-off and fatal error |
| `test-audio-gap-*`, `test-audio-load-*` | Inject 100 ms without CPU service and time four simultaneous voices on the exit route |
| `test-speaker-play-*` | Strict DAC register sequence, sample capture against mixer output, frame budget and score mute |
| `test-speaker-clock-*` | Stopped, slow and fast DAC clocks and a timer crossing, including menu pixels |
| `test-speaker-levels-*`, `test-speaker-gap-*` | All six settings, idle drop and wake, and 100 ms without CPU service |
| `test-speaker-exits-*` | Fatal error, update chord at boot, fire with = in play, switch-off, delayed service and frozen-clock mute |
| `test-long` | Separate 1,000-frame seeded play run on each bus |

With `OWNER_TOOLS` set, run `make -j4 test`, `make -j4 test THEME=mm9pdy` and `make -j4 test` in the same tree
to exercise both switch directions. The update check compares all 16,384 RGB565 pixels
of each waiting screen with the selected theme from the pinned base.

The harness uses the pinned base's 16-bit timers and strict P33, flash-select and
protection models. Clock tests observe fine-counter reads and watchdog writes without
calling guest code. The level, death and long runs check that read and feed gaps stay
below 100 ms. The key tests stretch machine time between scans so both timers advance
together. The controls test deliberately injects longer pauses with Timer 0 healthy
to cross the 32-bit rollover. Its frame times include those pauses.

The harness checks all 256 palette entries against lump 10 of the conversion at startup, during
brightness and contrast changes from 1 through 9, and on returning to 5/5. It compares
every completed game frame with the indexed screen expanded through the live palette.
At the exit it reconstructs the score screen from the expected labels, counters, elapsed
time and glyphs. It also checks watchdog service, stack paint, zone low water and unintended
RF or flash writes. The long GPIO runs batch PB0 edges in `tests/shift.c` and send the reconstructed
bytes to the board LCD on deselect. The CPU executes every store. SPI1 DMA uses the emulator's
48 MHz clock model. The clear and death runs use only keypad and PTT input for gameplay.
The controls test supplies an owned shotgun and shells in RAM to exercise both bindings.
The update test uses the base's test-only loader digest for staging and its synthetic installer
for the sector writes. The shipping digest stays in the ordinary game image.

## Updating the base

Git records the base revision in the `base/` submodule. Use
`git clone --recurse-submodules` or run `git submodule update --init` in an
existing clone. GitHub's ZIP omits the submodule contents. Make stops if
the base is missing. With Git metadata it warns about local base changes
or a different revision, then builds the checkout as it stands. A complete
source tree also builds without Git metadata.

Only the `mm9pdy` recovery prefix has completed an update on one test radio.
Keep its first 12 KiB byte-for-byte identical. The update test checks the
finished image against the base's recorded digest, and `make check-build`, which GitHub
runs, checks it against a copy of that digest in the Makefile. Comparing with a freshly
built demo alone would miss a change shared by both images.

To move to a newer base, review the revision and its API changes, then run
`check-build` and both full suites from the game repository, with `OWNER_TOOLS` set so
that they include the install test. Move the `base/` documentation links at the top of
this page and under Runtime to the new commit. Expect a revision warning until
you commit the new pointer. Stop if the proven prefix changes or a test fails.

```sh
git -C base fetch origin
git -C base checkout --detach '<reviewed-commit>'
make -j4 check-build
make -j4 test test-long sizes THEME=plain
make -j4 test test-long sizes THEME=mm9pdy
git -C base status --short
git diff --submodule=log -- base
git add base
git commit -m "Update the UV-5R Mini base" -- base
```

## Radio checks

Cable updates installed the game on one test radio and the base's updater
was used. The speaker played at the right pitch without pops or hiss. The
knob worked and the speaker went quiet in the menu and at power-off.
The base resets the RF chip at every start. The game never sets up
transmission. The transmit light stayed off. Silence on air is inferred
from the code and that observation. No RF measurement was made.

Panel timing and colour, physical keypad bounce and rollover, watchdog
timeout and power latch behaviour remain unmeasured. We have not confirmed
SPI1 DMA on hardware. The GPIO fallback sends pixels faster than the base
loop. Check for missing rows or a displaced image if it is used.
