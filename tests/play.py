# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Keypad scenarios. No saves, map data or screen captures in test fixtures."""
import random
import sys
from pathlib import Path
from board_game import Game, SYMS
from screen import check_score
from timing import Timing

UP, DOWN, MENU, EXIT = 64, 32, 128, 16
LEFT, RIGHT, USE, FIRE = 1<<15, 1<<13, 1<<14, 1<<20
BUTTONS = {'U':UP, 'D':DOWN, '1':1<<19, '3':1<<17, '4':LEFT, '6':RIGHT, '5':USE, '.':0}


def route():
    return [sum(BUTTONS[k] for k in chord)
            for line in Path('tests/clear.txt').read_text().splitlines()
            if not line.startswith('#') for chord in line.split()]


def clear(g):
    exits = []
    def exit_level(h):
        exits.append(g.frames)
        return True
    g.h.add_breakpoint(SYMS['G_ExitLevel'], exit_level)
    for chord in route():
        assert g.frame(chord | FIRE)[5] > 0
        assert g.tics == [chord | FIRE]*2
    assert g.obs[13] == 1 and exits == [g.frames-1]
    check_score(g.h.peek(SYMS['screen'], 16384), g.h.peek(SYMS['letters'], 22*5), g.obs)
    assert max(g.times) < 1000*2/35
    period = (g.starts[-1]-g.starts[0])/48000/(g.frames-1)
    assert abs(period-2000/35) < 0.02
    print(f'PASS exit switch, {g.obs[10]} kills, period {period:.3f} ms')
    g.report()
    assert g.frame(USE)[13] == 1  # held across the score
    assert g.frame()[13] == 2
    fresh = g.frame(USE)
    assert fresh[13] == 0 and fresh[0] == 2 and fresh[5] == 100 and fresh[10] == 0


def death(g):
    # Walk into enemy fire. Stop moving before the exit and wait for death.
    for chord in route()[:200]:
        g.frame(chord)
    for _ in range(145):
        if g.frame()[5] <= 0:
            break
    assert g.obs[5] <= 0 and not g.obs[13]
    for _ in range(8):
        g.frame()
    g.frame(USE)
    fresh = g.frame()
    assert fresh[5] == 100 and fresh[14] == 1 and 0 < fresh[0] <= 4


def soak(g):
    rng = random.Random(0x5a17)
    opening = route()[:80]
    for i in range(1000):
        if i % 4 == 0:
            mask = rng.choice([UP,UP,UP,0,DOWN]) | rng.choice([0,LEFT,RIGHT,0])
            mask |= rng.choice([0,0,1<<19,1<<17]) | rng.choice([0,USE,FIRE,FIRE])
            mask |= rng.choice([0,0,0,0,0,1<<11,1<<12,MENU])
        if i % 250 < 80:
            mask = opening[i % 250] | FIRE
        if i and g.obs[5] <= 0:
            mask = USE
        g.frame(mask)
    assert len(g.starts) == 1000


if __name__ == '__main__':
    scenario, bus = sys.argv[1:]
    assert bus in ('spi','gpio')
    timing = Timing()
    game = Game(bus == 'gpio', configure=timing.attach)
    {'clear':clear, 'death':death, 'soak':soak}[scenario](game)
    timing.check(f'{scenario} {bus}')
    game.report()
    print('PASS',scenario,bus)
