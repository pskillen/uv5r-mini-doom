# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Stretch machine time between scans, so every timer and peripheral slows together."""
import sys

from board_game import Game, SYMS
from play import DOWN, MENU, UP
from model import elapse
from timing import Timing


def presses(bus, factor):
    timing = Timing()
    g = Game(bus == 'gpio', configure=timing.attach)
    g.frame()
    last = g.h.now
    carry = 0
    groups = []
    release = {}
    probe = False

    def stretch(h):
        nonlocal last, carry
        # Advance the whole machine, keeping both 16-bit counters in phase.
        # One timer count is 128 machine steps. Carry fractional counts.
        extra, carry = divmod((h.now - last) * int(2 * (factor - 1)) + carry, 2 * 128)
        if extra:
            elapse(h, extra)
        elapsed = h.now - last
        last = h.now
        rows = h.bridge.bits//2048 if g.gpio else h.lcd.pixels % 16384 // 128
        if 16 <= rows <= 120:
            groups.append(elapsed)
        if probe and rows in (8, 16, 24, 32):
            release[rows] = last
            g.keys(UP if rows == 32 else 0)
        return True

    g.h.add_breakpoint(SYMS['sample'], stretch)
    for _ in range(12):
        if g.frame(MENU)[13] == 4:
            break
    assert g.obs[13] == 4
    rows = []
    for _ in range(4):
        assert g.frame(DOWN)[13] == 4
        rows.append(g.h.peek(SYMS['row'], 1)[0])
        for _ in range(6):
            assert g.frame()[13] == 4
            assert g.h.peek(SYMS['row'], 1)[0] == rows[-1]
    # Exactly three up scans during one transfer. They span less than
    # 5 ms at normal speed, and must suffice on their own at slow speeds.
    probe = True
    g.frame(UP)
    probe = False
    assert g.h.peek(SYMS['row'], 1)[0] == 0
    assert list(release) == [8, 16, 24, 32]
    span = release[24] - release[8]
    assert (span >= 5 * 48000) == (factor > 1)
    g.frame(UP)
    second = g.h.peek(SYMS['row'], 1)[0]
    closed = g.frame(MENU)[13] == 0 if factor == 3 else None
    g.h.del_breakpoint(SYMS['sample'])
    print(f'{bus} {factor}x rows {rows}, shortest 8 rows {min(groups)/48000:.3f} ms'
          f', three up scans {span/48000:.3f} ms to row {second}'
          + (f', Menu closed {closed}' if factor == 3 else ''), flush=True)
    if factor >= 2.5:
        assert min(groups) >= 5 * 48000
    timing.check(f'{bus} {factor}x')
    g.report()
    return rows == [1, 2, 0, 1] and second == (0 if factor == 1 else 2) and closed is not False


if __name__ == '__main__':
    bus = sys.argv[1]
    failures = [n for n in (1, 2.5, 3, 6) if not presses(bus, n)]
    assert not failures, f'{bus} missed presses at {failures}x'
    print('PASS re-arm', bus)
