# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Measure the running game without injecting extra guest clock reads."""
from board_game import SYMS
from model import fail_timer


class Timing:
    def __init__(self, stuck=False):
        self.stuck = stuck
        self.previous_read = None
        self.read_gap = 0
        self.feeds = []

    def attach(self, h):
        if self.stuck:
            fail_timer(h, 'stuck')
        read = h.timer2.read
        emit = h.p33._set

        def fine(off, size):
            if off == 4:
                now = h.now
                if self.previous_read is not None:
                    self.read_gap = max(self.read_gap, now - self.previous_read)
                self.previous_read = now
            return read(off, size)

        def feed(reg, value):
            # The base stores its mini_ticks() result just before feeding P33.
            # Observe every write, including repeats of the same register value.
            if reg == 0x80 and value & 0x50 == 0x50:
                self.feeds.append((h.now, h.read32(SYMS['mini_watchdog.last'])))
            emit(reg, value)

        h.timer2.read = fine
        h.p33._set = feed

    def check(self, phase):
        assert len(self.feeds) > 1
        start, origin = self.feeds[0]
        feed_gap = max(b[0]-a[0] for a, b in zip(self.feeds, self.feeds[1:]))
        for now, value in self.feeds:
            elapsed = (now-start) // 128
            actual = (value-origin) & 0xffffffff
            assert abs(elapsed-actual) <= 1, (phase, 'machine ticks', elapsed, 'game ticks', actual)
        print(f'{phase} max read {self.read_gap/48000:.4f} ms, feed {feed_gap/48000:.4f} ms')
        assert 0 < self.read_gap < 4800000 and 0 < feed_gap < 4800000
        self.read_gap = 0
        self.feeds = self.feeds[-1:]
