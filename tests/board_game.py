# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Observe the linked image through the board model and actual LCD transfers."""
import ctypes as c
from pathlib import Path
import struct
from screen import check_palette
from model import boot, spi_clock
from pi32v2_emu.emu import MMIO_FN
from uv5rmini_emu.mini import KEYS

APP = Path('build/app.bin').read_bytes()
SYMS = {f[4]:int(f[0],16) for line in Path('build/app.map').read_text().splitlines()
        if len(f:=line.split()) == 5 and f[0] != 'VMA'}
RECEIVE = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_uint)


class Bridge(c.Structure):
    _fields_ = [('original', MMIO_FN), ('receive', RECEIVE), ('port', c.c_uint),
                ('bits', c.c_uint), ('data', c.c_ubyte*32768)]


def batch_gpio(h):
    def receive(data, n):
        if not h.lcd.selected:
            return 1
        h.edges += 8*n
        h.lcd.xfer_many(c.string_at(data,n))
        return 0
    h.bridge = Bridge(h.core._mmio, RECEIVE(receive), 32)
    h.callback = MMIO_FN(('access_pb', c.CDLL('build/shift.so')))
    h.core.L.emu_set_mmio(h.core.c, h.callback, c.byref(h.bridge))


def check_pixels(h):
    palette = struct.unpack('>256H', h.peek(h.read32(SYMS['palette565']), 512))
    expected = [palette[i] for i in h.peek(SYMS['screen'], 16384)]
    assert expected == h.lcd.frame, "LCD differs from palette expansion"


class Game:
    def __init__(self, gpio, *, configure=None):
        self.gpio = gpio
        self.times = []
        self.frames = 0
        self.starts = []
        self.h = h = boot(APP, stall=1 if gpio else None)
        if configure:
            configure(h)
        if gpio:
            batch_gpio(h)
        h.poke(0x29d00, b'\xad'*8192)
        h.add_breakpoint(SYMS['I_Error'])
        self.until('start_level', 50_000_000)
        assert h.timer2.prd == 65536
        # The base's strict P33 bank and busy model must drive LCD D/C.
        assert h.p33.polls and 0x199 in h.p33.watchers and not h.p33.native
        if not gpio:
            spi_clock.enable_spi1(h,ticks_hz=48_000_000,source_hz=48_000_000)
        assert h.lcd.pixels == 16384
        self.edges = h.edges
        h.add_breakpoint(SYMS['mini_light'])
        h.add_breakpoint(SYMS['play'])

    def until(self, name, steps=6_000_000):
        h = self.h
        _, why = h.run_until(SYMS[name], steps)
        assert why == 'break' and h.pc == SYMS[name], (name,why,hex(h.pc),h.error)

    def keys(self, mask):
        h = self.h
        for k,(i,j) in KEYS.items():
            down = bool(mask & (1<<(4*i+j)))
            if down != (k in h.keypad.pressed):
                h.keypad.set(k, down)
        h.gpio.inputs[4] = int(not (mask & (1<<20)))

    def frame(self, mask=0):
        h = self.h
        self.keys(mask)
        tics = []
        while True:
            _, why = h.run(5_000_000)
            assert why == 'break', (why,h.error,h.core.mmio_error)
            if h.pc == SYMS['mini_light']: break
            assert h.pc == SYMS['play'], (self.frames, hex(h.pc),hex(h.core.get_reg('r0')))
            if not tics:
                start = h.now
                self.starts.append(start)
            tics.append(h.core.get_reg('r0'))
        assert 2 <= len(tics) <= 6
        self.times.append((h.now-start)/48000)
        self.frames += 1
        assert h.lcd.pixels == 16384*(self.frames+1)
        if self.gpio:
            assert h.edges-self.edges == self.frames*8*32769
        else:
            assert not h.edges and not h.spi1.error and h.spi1.dma_bytes==self.frames*32768
        if self.frames == 1:
            check_palette(h.peek(h.read32(SYMS['palette565']), 512))
        check_pixels(h)
        feed = h.read32(SYMS['mini_watchdog.last'])
        assert feed != getattr(self, 'last_feed', None)
        self.last_feed = feed
        self.obs = struct.unpack('<16i',h.peek(SYMS['observation'],64))
        self.tics = tics
        return self.obs

    def report(self):
        h = self.h
        stack = 8192-len(h.peek(0x29d00,8192).lstrip(b'\xad'))
        print('GPIO' if self.gpio else 'SPI',len(self.times),'frames ms min/avg/max',
              *(round(t,2) for t in (min(self.times),sum(self.times)/len(self.times),max(self.times))),
              'stack free',stack,'zone free',self.obs[6],flush=True)
        assert stack >= 1024 and 0 < self.obs[6] <= h.read32(SYMS['zone_bytes'])
        assert not h.rf.tx_writes and not h.ext_flash.writes and not h.int_flash.writes
