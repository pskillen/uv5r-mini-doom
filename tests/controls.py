# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Exercise controls, clock and fault handling through both screen paths."""
from importlib.util import find_spec
from itertools import cycle
import sys
from board_game import APP, Game, SYMS
from screen import check_palette
from play import DOWN, UP, MENU, EXIT, RIGHT, LEFT, USE, FIRE
from model import boot, cable_tool, elapse, ready, until


def during_transfer(g, initial, changes):
    # Apply raw contact changes at the scans following specific LCD rows.
    events = {}

    def contact(h):
        rows = h.bridge.bits//2048 if g.gpio else h.lcd.pixels % 16384 // 128
        if rows in changes:
            events[rows] = h.now
            g.keys(changes[rows])
        return True

    g.h.add_breakpoint(SYMS['sample'], contact)
    g.frame(initial)
    g.h.del_breakpoint(SYMS['sample'])
    assert list(events) == list(changes) and g.tics == [initial, initial]
    return events


def pulse(g):
    events = during_transfer(g, 0, {32: LEFT, 40: 0})
    assert events[40] - events[32] < 5*48000
    before = g.obs[3]
    after = g.frame()[3]
    assert g.tics == [LEFT,0] and (after-before) % 2**32 == 1024<<16
    g.frame(LEFT)
    assert g.tics == [LEFT,LEFT]
    angle = g.obs[3]
    assert g.frame()[3] == angle and g.tics == [0,0]


def clock(g):
    h = g.h
    for jump, expected in [(19000, 3), (90000, 6), (0, 2)]:
        elapse(h, jump)
        g.frame()
        assert len(g.tics) == expected, (jump, g.tics)

    # Exercise 32-bit pacing rollover without writing counters or clock state.
    # Only this healthy-companion stress test injects multi-second pauses.
    target = 2**32 - 4096

    def advance(h):
        if target - h.read32(SYMS['ticks']) > 3600000:
            elapse(h, 3500000)  # leave headroom below the 10 s limit
        return True

    h.add_breakpoint(SYMS['sample'], advance)
    for _ in range(64):
        g.frame()
        if target - h.read32(SYMS['ticks']) <= 3600000:
            break
    h.del_breakpoint(SYMS['sample'])
    remaining = target - h.read32(SYMS['ticks'])
    assert 0 < remaining <= 3600000
    elapse(h, remaining)
    g.frame()
    assert len(g.tics) == 6 and h.read32(SYMS['ticks']) < 65536
    g.frame()
    assert len(g.tics) == 2 and h.peek(SYMS['companion_trusted'], 1) == b'\1'


def weapons(g):
    def switch(key, expected):
        g.frame(key)
        for _ in range(26):
            if g.frame()[14] == expected:
                return
        raise AssertionError(('weapon',key,expected,g.obs[14]))
    for _ in range(12):
        g.frame()
    ammo = g.obs[4]
    g.frame(MENU)
    for _ in range(10):
        g.frame()
    assert g.obs[4] == ammo-1 and g.obs[13] == 0
    switch(1<<11,0)  # 7
    switch(1<<12,1)  # 0
    switch(1<<16,0)  # *
    g.frame(1<<9)
    for _ in range(24):
        assert g.frame()[14] == 0  # unavailable
    # Isolated inventory fixture for the two shotgun bindings.
    player = SYMS['_g_player']
    g.h.poke(player+80+2*2, b'\1\0')
    g.h.poke(player+98+2, b'\x08\0')
    switch(1<<9,2)
    switch(1<<12,1)
    switch(1<<8,2)
    for _ in range(20):
        g.frame(FIRE)
    assert g.obs[15] < 8
    switch(1<<12,1)


def bounce(g):
    h = g.h

    def row():
        return h.peek(SYMS['row'], 1)[0]

    # Once tic one has moved to row 1, these are the next events in order.
    # Vary the contact across the long blind interval on either side of render.
    openings = [
        ('between tics', 'before render'),
        ('before render', 'render'),
        ('before render', 'after render'),
        ('before render', 'first rows'),
        ('after render', 'first rows'),
        ('after render', 'second rows'),
        ('between tics', 'render'),
        ('between tics', 'after render'),
        ('between tics', 'first rows'),
    ]
    for start, stop in openings:
        scans = iter(('between tics', 'before render', 'after render', 'first rows', 'second rows'))
        times = {}

        def contact(event):
            times[event] = h.now
            if event == start:
                g.keys(0)
            elif event == stop:
                g.keys(DOWN)
            return True

        def scan(h):
            if row() == 1 and 'second rows' not in times:
                contact(next(scans))
            return True

        h.add_breakpoint(SYMS['sample'], scan)
        h.add_breakpoint(SYMS['render'], lambda h: contact('render'))
        g.frame(DOWN)
        h.del_breakpoint(SYMS['render'])
        h.del_breakpoint(SYMS['sample'])
        assert list(times) == ['between tics', 'before render', 'render',
                               'after render', 'first rows', 'second rows']
        gap = (times['after render'] - times['before render']) / 48000
        duration = (times[stop] - times[start]) / 48
        assert gap > 5
        if stop in ('before render', 'render'):
            assert duration < 100
        elif start == 'after render':
            assert duration < 5000
        else:
            assert duration >= 5000
        assert g.tics == [DOWN, 0 if start == 'between tics' else DOWN] and row() == 1
        g.frame(DOWN)
        assert g.tics == [DOWN, DOWN]
        assert row() == 1, (f'duplicate menu step to row {row()}, {start} to {stop}, '
                            f'open {duration:.2f} us, gap {gap:.3f} ms')
        g.frame(UP)
        assert row() == 0

    # Keep the contact bouncing at every scan, including across frame boundaries.
    for pattern in ((0, DOWN), (DOWN, 0), (0, 0, DOWN)):
        levels = cycle(pattern)

        def chatter(h):
            g.keys(next(levels))
            return True

        g.frame(DOWN)
        assert row() == 1
        h.add_breakpoint(SYMS['sample'], chatter)
        for _ in range(3):
            g.frame(DOWN)
            assert row() == 1, pattern
        h.del_breakpoint(SYMS['sample'])
        g.frame(DOWN)  # consume any latched edge from the end of the last transfer
        assert row() == 1, pattern
        g.frame(UP)
        assert row() == 0

    # Two short releases separated by a down scan must not add up to 5 ms.
    g.frame(DOWN)
    t = during_transfer(g, DOWN, {16: 0, 32: DOWN, 40: 0, 56: DOWN})
    assert max(t[32]-t[16], t[56]-t[40]) < 5*48000 < t[56]-t[16]
    g.frame(DOWN)
    assert row() == 1
    # After 5 ms of observed release, accept a single-scan tap immediately.
    t = during_transfer(g, DOWN, {8: 0, 32: 0, 40: DOWN, 48: 0})
    assert t[48]-t[40] < 5*48000 <= t[32]-t[8]
    g.frame()
    assert g.tics == [DOWN, 0] and row() == 2
    g.frame(DOWN)
    assert row() == 0
    print(f'PASS one step across render gap of {gap:.3f} ms, interrupted release and short tap')


def menu(g):
    def open_menu():
        for _ in range(10):
            assert g.frame(MENU)[13] == 0
        assert g.frame(MENU)[13] == 4
        return g.frame()[0]

    def palette(brightness, contrast):
        check_palette(g.h.peek(g.h.read32(SYMS['palette565']), 512), brightness, contrast)

    def sweep(axis):
        settings = [5, 5]
        for target in (1, 9, 5):
            step = 1 if target > settings[axis] else -1
            while settings[axis] != target:
                g.frame()
                g.frame(RIGHT if step == 1 else LEFT)
                settings[axis] += step
                palette(*settings)

    paused = open_menu()
    bounce(g)
    palette(5, 5)
    g.frame(RIGHT)
    palette(6, 5)
    g.frame(RIGHT)
    palette(6, 5)
    g.frame(DOWN)
    g.frame(LEFT)
    palette(6, 4)
    g.frame(RIGHT)
    palette(6, 5)
    g.frame(UP)
    g.frame(LEFT)
    palette(5, 5)
    sweep(0)  # brightness
    g.frame(DOWN)
    sweep(1)  # contrast
    assert g.obs[0] == paused
    assert not g.frame(EXIT)[13]
    assert g.frame()[0] > paused

    paused = open_menu()
    ammo = g.obs[4]
    assert g.obs[14] == 1 and ammo > 0
    for _ in range(15):  # longer than the 21-tic opening threshold
        assert g.frame(MENU)[13] == 0 and g.obs[4] == ammo
    assert g.frame()[0] > paused and g.obs[4] == ammo
    open_menu()
    g.frame(UP)
    g.frame(USE)
    fresh = g.frame()
    assert not fresh[13] and fresh[0] <= 4 and fresh[5] == 100


def check_dc(g):
    # Seed unrelated bits, including R0, and observe both D/C transitions.
    p = g.h.p33
    p._set(0x199, 0xa7)
    changes = []
    p.watch(0x199, changes.append)
    wrong_bank = []
    p.watch(0x99, wrong_bank.append)
    g.frame()
    assert changes == [0xa5, 0xa7] and not wrong_bank
    assert p.bank is None and not p.busy


def shutdown(h):
    for name in ('play','mini_light','I_Error'):
        h.del_breakpoint(SYMS[name])
    assert h.gpio.level(0x1a)
    h.gpio.inputs[0x1b] = 1
    until(h, lambda: not h.gpio.level(0x1a), 12_000_000)
    assert not h.gpio.level(0x17)


def fatal(g):
    g.frame()
    h = g.h
    reason = 0xA596C318
    h.core.set_reg('r0',reason)
    h.pc = SYMS['I_Error']
    g.until('mini_light', 16_000_000)
    for y in range(128):
        for x in range(128):
            bit = 31-(y//32*8+x//16)
            value = 0xffff if (reason>>bit)&1 else 0
            cell = 3 <= x%16 < 13 and 11 <= y%32 < 21
            assert h.lcd.pixel(x,y) == (value if cell else 0xf800)
    h.run(100_000)
    assert h.gpio.level(0x17)
    shutdown(h)
    assert not h.int_flash.writes and not h.ext_flash.writes
    # Re-enter from reset with stale game RAM and the update chord held.
    restart = boot(APP, chord=True)
    restart.poke(0x100, h.peek(0x100, 0x2bd00-0x100))
    ready(restart)
    if not find_spec('kplug_update'):
        print('SKIPPED fatal cable ping: it needs the private kplug_update from OWNER_TOOLS')
        return
    cable = cable_tool()
    uart = restart.uarts[1]
    uart.receive(cable.frame(6, b""), 9600)
    until(restart, lambda: bool(uart.tx))
    assert uart.tx == cable.frame(1, b"")


if __name__ == '__main__':
    scenario, bus = sys.argv[1:]
    g = Game(bus == 'gpio')
    if scenario == 'fatal':
        fatal(g)
    else:
        check_dc(g)
        pulse(g)
        clock(g)
        weapons(g)
        menu(g)
        print('Controls frame times include injected pauses for a full 32-bit clock rollover.')
        g.report()
        shutdown(g.h)
    print('PASS', scenario, bus)
