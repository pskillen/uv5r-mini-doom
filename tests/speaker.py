# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Exercise the ordinary linked game against the strict, time-driven DAC."""
import sys
import board_game
from board_game import Game, SYMS, APP
from controls import shutdown
from dac import A, N, PB, MS, Dac, instrumented_boot
from model import elapse, ready
from play import route, FIRE, MENU, EXIT, USE
from screen import lump
from timing import Timing

scenario, bus = sys.argv[1:]
board_game.boot = instrumented_boot
gpio = bus == 'gpio'


def launch(rate=None, rev=1):
    d = Dac(rate,rev)
    timing = Timing()
    def attach(h):
        d.attach(h)
        h.add_breakpoint(SYMS['sound_poll'],d.sample_port)
        timing.attach(h)
    g = Game(gpio,configure=attach)
    assert g.h.read32(SYMS['sound_volume']) == 3
    return g,d,timing


def menu(g):
    for _ in range(11):
        g.frame(MENU)
    assert g.obs[13] == 4


def check_line(g, reason, rate):
    # Rebuild the actual displayed 8-row strip from the two source fonts.
    expected = bytearray(128*8)
    letters = g.h.peek(SYMS['letters'],22*5)
    digits = lump(16)[2048:2608]
    for x,label in [(18,'SOUND'),(56,reason)]:
        for i,c in enumerate(label):
            for col in range(5):
                bits = letters[(ord(c)-65)*5+col]
                for y in range(7):
                    if bits >> y & 1: expected[128*y+x+7*i+col] = 4
    def digit(end,n):
        for i,c in enumerate(digits[n*56:n*56+56]):
            if c != 255: expected[128*(i//7)+end-7+i%7] = c
    if reason:
        for i,c in enumerate(str(rate)[::-1]):
            digit(123-i*7,int(c))
    else:
        for end,n in [(64,1),(84,3),(112,rate)]: digit(end,n)
        for x in [66,86]: expected[384+x:389+x] = bytes([4])*5
        for y in range(1,6): expected[128*y+88] = 4
    assert expected == g.h.peek(SYMS['screen']+128*58,1024), (reason,rate)


def failed(rate, reason, wraps=2):
    g,d,timing = launch(rate)
    h = g.h
    d.crossed = []
    if reason == 'TIME':
        def wrap(h):
            check = h.read32(SYMS['check_time'])
            if check and check not in d.crossed and len(d.crossed) < wraps:
                # Advance peripherals across the low 16-bit boundary while
                # the original DMA buffer still contains ample silence.
                d.crossed.append(check)
                elapse(h,65536-(check & 65535)+200)
            return True
        h.add_breakpoint(SYMS['speaker_poll'],wrap)
    for _ in range(14): g.frame(FIRE)
    if reason == 'TIME' and wraps == 2:
        # The retry starts just after a boundary, so only a stall longer than
        # the ring can reach the next one. The amplifier is still off.
        assert d.underruns
        d.underruns = type(d.underruns)()
    d.startup()
    assert len(d.crossed) == (wraps if reason == 'TIME' else 0)
    if wraps == 1:
        shooting(g,d)
        menu(g)
        check_line(g,'',3)
        print('one wrap retried, sound plays')
        return
    d.down()
    assert not any(a == PB and v for _,a,v in d.events)
    measured = h.read32(SYMS['measured'])
    if reason != 'TIME':
        assert abs(measured-rate) < 65
        timing.check('clock failure')
    assert g.obs[4] < 50
    menu(g)
    check_line(g,reason,measured)
    g.frame(EXIT)
    assert not g.frame()[13] and not d.live
    print('silent menu',reason,measured,'Hz')


def replay():
    g,d,timing = launch(rev=3 if gpio else 12)
    h = g.h
    # Snapshot the independent producer at its publication boundary,
    # before the output driver copies a single sample to the DMA ring.
    mixed = bytearray()
    def publish(h):
        end = h.core.get_reg('r0')
        pos = len(mixed)//2
        if not pos:
            d.offset = len(d.captured)+2*d.queued
        assert 0 < end-pos <= 1379
        while pos < end:
            i = pos % 1379
            n = min(end-pos,1379-i)
            mixed.extend(h.peek(SYMS['stage']+2*i,2*n))
            pos += n
        return True
    h.add_breakpoint(SYMS['speaker_publish'],publish)
    for mask in route()[:-1]:
        g.frame(mask|FIRE)
    d.advance()
    d.startup()
    assert d.wraps > 80 and d.commits > 1000 and d.low_water > 0
    pcm = memoryview(d.captured)[d.offset:]
    assert len(pcm) > 220000 and any(pcm)
    assert pcm == memoryview(mixed)[:len(pcm)], 'DMA differs from mixer'
    assert d.amplified and d.level == 5478 and d.gain == 8
    matched = len(pcm)//2
    pcm.release()
    h.del_breakpoint(SYMS['speaker_publish'])
    g.frame(route()[-1]|FIRE)
    assert g.obs[13] == 1 and not d.level
    assert max(g.times) < 2000/35
    g.frame()
    assert not d.amplified and not d.gain
    assert not d.underruns
    print('matched samples',matched,'wraps',d.wraps,'min queued',d.low_water,
          'measured Hz',h.read32(SYMS['measured']))
    timing.check('speaker play')
    g.report()


def shooting(g,d):
    for _ in range(15): g.frame(FIRE)
    assert d.amplified and d.level and d.gain and d.live
    assert any(d.captured[-1000:])
    d.startup()


def exits():
    for kind in ('fatal','power','stall','frozen'):
        g,d,timing = launch()
        h = g.h
        shooting(g,d)
        if kind == 'power':
            # PTT-A is Fire. A stray = must not leave the game for the updater.
            for _ in range(5): g.frame(FIRE|1)
            assert d.amplified and d.live
        if kind == 'frozen':
            # A crash with neither clock advancing must still cut DMA/PB8.
            d.emergency = True
            for timer in (h.timer0,h.timer2):
                timer.read = lambda off,size,old=timer.read,cnt=timer.read(4,4): (
                    cnt if off == 4 else old(off,size))
            h.pc = SYMS['I_Error']
            g.until('mini_draw',4_000_000)
            assert not d.live and not d.amplified and not d.reg[A]&0x130
            assert not d.gain and not d.level
            print('frozen timer emergency mute')
            continue
        if kind == 'fatal':
            h.pc = SYMS['I_Error']
            g.until('mini_light',16_000_000)
        else:
            if kind == 'stall':
                elapse(h,37500)
            shutdown(h)
        d.down()
        assert not d.underruns
        print(kind,'powered down')
    # The reset chord runs entirely in the base before speaker_init.
    booted = instrumented_boot(APP,chord=True)
    cold = Dac()
    cold.attach(booted)
    ready(booted)
    assert not cold.events and not cold.amplified


def levels():
    g,d,timing = launch()
    shooting(g,d)
    ring,size = d.reg[A+4],2*d.reg[A+8]
    assert any(g.h.peek(ring,size))
    menu(g)
    assert not any(g.h.peek(ring,size)), 'pause must erase queued sound'
    for level in (3,2,1,0):
        check_line(g,'',level)
        g.frame(1<<19)
        g.frame()
    check_line(g,'',0)
    g.frame(EXIT)
    for _ in range(15): g.frame(FIRE)
    assert not d.gain and not d.level and not d.amplified
    for level,(gain,digital) in enumerate([(8,2750),(8,4000),(8,5478),(9,8700),(10,16384)],1):
        menu(g)
        g.frame(1<<17)
        check_line(g,'',level)
        g.frame(EXIT)
        for _ in range(12): g.frame(FIRE)
        assert (d.gain,d.level) == (gain,digital)
    for _ in range(30): g.frame()
    assert not d.amplified and not d.level and not d.gain and d.live
    assert not any(g.h.peek(d.reg[A+4],2*d.reg[A+8]))
    for _ in range(12): g.frame(FIRE)
    assert d.amplified and d.gain == 10 and not d.underruns
    timing.check('speaker levels')
    g.report()


def gap():
    g,d,_ = launch()
    shooting(g,d)
    elapse(g.h,37500)
    g.frame(FIRE)
    assert not d.underruns and 0 < d.low_water < 300 and d.queued > 1300
    print('100 ms gap, minimum queued',d.low_water)


if scenario == 'clock':
    for rate,reason in [(0,'DEAD'),(8000,'RATE'),(12000,'RATE'),(None,'TIME')]:
        failed(rate,reason)
    failed(None,'TIME',wraps=1)
else:
    {'play':replay,'levels':levels,'exits':exits,'gap':gap}[scenario]()
print('PASS speaker',scenario,bus)
