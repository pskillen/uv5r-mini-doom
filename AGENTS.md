# Working on Doom for the UV-5R Mini

- Work offline: no radio, serial port or flasher.
- Never commit the WAD, anything in `build/` (it holds game data), keys or stock firmware bytes.
- A radio image is `THEME=mm9pdy`. The default `plain` recovery code has never run on a radio.
- The first 12 KiB of the `mm9pdy` image is the proven recovery code. It must not change.
- `base/` is a separate repository with its own rules. Change it there, not here.

## Build and test

- `make` builds, `make sizes` shows the room left. Add `WAD=...` and `THEME=...` as needed.
- Tools: `PI32V2_LLVM`, `CPU_EMU`, `MINI_EMU`. Public versions are listed in [README](README.md).
- `make -j4 test` runs the tests, `make test-long` the soak runs. Only `test-update`, the install
  test, needs `OWNER_TOOLS` (private scripts). Without it `test` says it was skipped.
- At most 4 jobs, and one `make` per tree at a time: two of them corrupt each other's output.

## Merging

**Merging never depends on anyone attesting that they ran tests by hand. GitHub's checks decide,
and what they can't cover is listed, not demanded.** No PR template, no checkboxes.

GitHub runs `make check-build` (both themes, layout, size limit, proven prefix) and
`make test-public` on `mm9pdy`, with the shareware game fetched from Debian. It does not cover
the install test, the soak runs or the radio.

## Where things are

`game/platform.c` main loop, keys, LCD. `game/game.c` engine glue, HUD, menu, controls.
`game/sound.c` engine sound calls. `game/mixer.c` mixing. `game/output.c` DAC driver.
`game/services.c` stubs for the test audio consumer. `game/engine/` is imported Doom code.
Menu text only has letters A to V so far: anything else draws rubbish.

## Budgets

- A frame has 57.1 ms and the slowest already takes about 55 ms.
- 30,324 bytes of the image slot are free.
- Poll the clock at least every 100 ms. See [design notes](docs/features/mini-notes.md).
