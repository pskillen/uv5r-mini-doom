<!-- SPDX-License-Identifier: GPL-2.0-or-later
     Copyright (C) 2026-2027 MM9PDY -->

# Doom for the UV-5R Mini

Play E1M1, the first level of shareware Doom, on the UV-5R Mini's 128 × 128
screen. The game has speaker sound effects and no music. The plain UV-5R
is a different, incompatible radio.

**Losing power during a cable update can leave the radio needing an external
programmer.** The base resets the RF chip at every start. The game never
sets up transmission. The transmit light stayed off on one test radio.
Silence on air is inferred from the code and that observation. No RF
measurement was made.

One test radio ran E1M1 at the right speed. The speaker played without pops
or hiss and the volume knob worked. Cable updates installed the game and
the base's updater was used. Only the emulator has run the current sound
levels, clock retry and new menu letters.

**Releases are source only.** No game data is included. Do not share
`build/app.bin` or other build products. They contain converted game data.

## Controls

| Key | Action |
| --- | --- |
| Up / 2, Down / 8 | Forward, back |
| 4, 6 | Turn left, right |
| 1, 3 | Strafe left, right |
| 5 | Use a door or switch, restart after death, or restart after releasing Use on the score screen |
| PTT-A | Fire continuously |
| Menu | Tap to fire, hold for 0.6 s to pause and open the menu |
| 7 or *, 0, 9 or # | Fists, pistol, shotgun if owned |
| Up / Down in menu | Select brightness, contrast or restart |
| 4 / 6 in menu | Adjust the selected setting until power-off |
| 1 / 3 in menu | Lower or raise Sound from any row, 0 to 5. Default 3, 0 mutes. The setting lasts until power-off |
| 5 on Restart Level | Start E1M1 again |
| Menu or Exit in menu | Resume |
| PTT-A and = at startup | Enter the base's cable updater before the game launches |

If the speaker clock check fails, play continues silently. Hold Menu to
read the reason and measured rate on the Sound line.

## Build from a clone

Use Linux with Git, GNU Make, Python 3.11 or later at `/usr/bin/python3`,
Pillow and [PI32v2 LLVM 23.1.6-2](https://github.com/tidelands/pi32v2-llvm/releases/tag/pi32v2-23.1.6-2).
Clone with submodules. GitHub's ZIP omits the contents of the required
`base/` submodule. For an existing Git clone, run `git submodule update --init`.

```sh
git clone --recurse-submodules https://github.com/pskillen/uv5r-mini-doom.git
cd uv5r-mini-doom
export PI32V2_LLVM=/path/to/toolchain/bin
make WAD=/path/to/DOOM1.WAD
```

Supply your own shareware `DOOM1.WAD`. The default path is
`~/Downloads/DOSBOX_DOOM/DOOM1.WAD`. The converter opens it read-only on
every build and rejects symbolic links, extra hard links and any file
other than the 4,196,020-byte original with SHA-256
`1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771`.

The output is a raw application image. The updater screen defaults to
`plain`. For the other screen add `THEME=mm9pdy`. Pass the same WAD path
and theme on each build or test command, or export them in your shell.

## What you can run

| Task | Public tools and your WAD enough? | Requirements |
| --- | --- | --- |
| `make`, `make sizes` | Yes | Toolchain and build prerequisites above |
| `make check-build` | Yes, no WAD needed | Toolchain and build prerequisites above |
| `make test-conversion test-sound-conversion` | Yes | Python and your WAD |
| `make -j4 test-public`, `make -j2 test-long` | Yes | Your WAD, a host C compiler and both emulators |
| `make test-update`, the install test | No | The above and private support scripts in `OWNER_TOOLS` |
| Pack or install a cable update | No | Private support scripts, the exact stock V0.27 image, the packed loader and the radio's key |

`make test` runs `test-public`, then `test-update` if `OWNER_TOOLS` is set. Without it,
`test` says the install test was skipped. The fatal error test also skips its last cable
ping and says so.

GitHub runs `make check-build` on pull requests and on `main`. It builds both themes, compares
the protected layout with the base demo, checks the size limit and checks that the `mm9pdy`
recovery prefix is the radio-proven one. In a fresh clone, `check-build` leaves a `build/app.bin` with no
game in it, so run `make` before using that file. A second job fetches the shareware game from Debian and
runs `make test-public` on `mm9pdy`. GitHub doesn't run the install test or the soak runs, and
nothing runs on a radio.

We do not supply or link to the private scripts, stock image, loader or key.
The emulator tests use separate GPL-3.0 checkouts by path. Neither is bundled.

| Path variable | Matching public revision |
| --- | --- |
| `CPU_EMU` | [pi32v2-emu at `2b37a8b597b3b59105198cf8f7b0113fed985dfc`](https://github.com/pskillen/pi32v2-emu/tree/2b37a8b597b3b59105198cf8f7b0113fed985dfc) |
| `MINI_EMU` | [uv5rmini-emu at `161aeb84c610e2bc383e315d44ce5cc5e14551c9`](https://github.com/pskillen/uv5rmini-emu/tree/161aeb84c610e2bc383e315d44ce5cc5e14551c9) |

See [the port and checks](docs/features/mini.md) for timing, sound and recovery.
When [updating the base](docs/features/mini.md#updating-the-base), keep the
first 12 KiB of the `mm9pdy` image identical to the recovery code proven on
one test radio. The default `plain` screen has only been tested in the emulator.

MM9PDY's own files are GPL-2.0-or-later. Some engine files allow version 2
only, so the program as a whole is licensed under [GPL version 2](LICENSE).
See [NOTICE](NOTICE) for the engine's terms, credits and the MIT-licensed base.
