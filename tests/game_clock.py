# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Observe guest clock samples and watchdog feeds against 48 MHz machine time."""
import sys
from board_game import Game, SYMS
from timing import Timing
from play import FIRE, MENU, UP, USE, route


def exercise(bus, stuck):
    timing = Timing(stuck)
    g = Game(bus == 'gpio', configure=timing.attach)
    timing.check('startup')
    assert bool(g.h.peek(SYMS['companion_trusted'], 1)[0]) == (not stuck)
    g.frame()
    timing.check('load and first frame')
    for i, keys in enumerate(route()[:80], 1):
        assert g.frame(keys | FIRE)[0] == 2*(i+1)
        # The first frame has two tics on credit. All subsequent pairs
        # must track the machine independently of the firmware's clock.
        assert abs((g.starts[-1]-g.starts[0])*35 - i*2*48000000) < 35*48000
    timing.check('play')
    for _ in range(11):
        g.frame(MENU)
    assert g.frame()[13] == 4
    g.frame(UP)
    timing.check('menu')
    g.frame(USE)
    assert g.frame()[0] <= 4
    timing.check('restart')
    assert bool(g.h.peek(SYMS['companion_trusted'], 1)[0]) == (not stuck)
    g.report()
    print('PASS clock', bus, 'stuck' if stuck else 'healthy')


if __name__ == '__main__':
    for stuck in (False, True):
        exercise(sys.argv[1], stuck)
