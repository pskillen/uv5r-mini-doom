# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Independent polling DAC model from the V0.27 speaker facts.

Time is in 48 MHz board steps. Never emit samples to stdout or disk.
"""
from pathlib import Path
from model import board, boot

A = 0x1e2f00
N = 0x1e19c0
CLK, REV, PB = 0x1e0044, 0x1e0200, 0x1e5040
MS = 48000
RATES = {0:96000,1:88200,2:64000,4:48000,5:44100,6:32000,8:24000,
         9:22050,10:16000,12:12000,13:11025,14:8000}


def instrumented_boot(*args, **kwargs):
    # Route read-back blocks through the Python bus instead of flat memory.
    return boot(*args,native=board.native_features()-{'plain'},**kwargs)


class Dac:
    def __init__(self, rate=None, rev=1):
        self.override, self.rev = rate, rev
        self.reg = {N:0x80400080, N+4:0x800000, N+8:0x80000004, N+12:0x20240,
                    N+44:0x801205, CLK:0x1fa030ee, REV:rev}
        self.initial = self.reg.copy()
        self.pending = False
        self.emergency = False
        self.queued = self.read = self.write = self.fraction = 0
        self.started = self.live = self.amplified = False
        self.last = self.low = self.zero = self.up = 0
        self.events = []
        self.captured = bytearray()
        self.wraps = self.commits = self.underruns = 0
        self.low_water = 1<<30
        self.sampled_pb = None

    def attach(self,h):
        self.h = h
        line = next(line for line in Path('build/app.map').read_text().splitlines()
                    if line.endswith('build/output.program.o:(.text)'))
        self.first, _, length = (int(n,16) for n in line.split()[:3])
        self.end = self.first + length
        h.core.set_mmio(self.access)

    def sample_port(self,h):
        # The GPIO test bridge batches PB0/1 writes, so the Python GPIO
        # device can lag the actual port by one LCD burst. Observe exactly
        # the state a guest read would return when entering sound_poll.
        bridge = getattr(h,'bridge',None)
        self.sampled_pb = bridge.port if bridge and bridge.bits else None
        return True

    @property
    def gain(self):
        return self.reg[N+4] >> 5 & 31

    @property
    def level(self):
        return self.reg.get(A+32,0)

    @property
    def capacity(self):
        return self.reg[A+8]-1

    def advance(self):
        now = self.h.now
        if self.started and self.live:
            freq = RATES[self.reg[A]&15] if self.override is None else self.override
            n,self.fraction = divmod(self.fraction+(now-self.last)*freq, 48_000_000)
            if n > self.queued:
                self.underruns += 1
                n = self.queued
            self.queued -= n
            self.low_water = min(self.low_water,self.queued)
            while n:
                span = min(n,self.reg[A+8]-self.read)
                self.captured.extend(self.h.peek(self.reg[A+4]+2*self.read,2*span))
                self.read = (self.read+span) % self.reg[A+8]
                n -= span
            if self.queued <= self.reg[A+12]:
                self.pending = True
        self.last = now

    def pin(self,value):
        high = bool(value & 256)
        if high != self.amplified:
            assert self.gain == self.level == 0, ('pin with gain',self.gain,self.level)
            if high:
                assert self.live and self.queued >= 221 and not self.reg[N+8] >> 31
                self.up = self.h.now
            else:
                assert self.emergency or self.h.now-self.low >= 4*MS, (self.h.now-self.low,high)
            self.amplified = high
            self.events.append((self.h.now,PB,int(high)))

    def access(self,addr,size,write,value):
        h = self.h
        driver = self.first <= h.pc < self.end
        if addr == PB and not write and driver:
            # Unbatched reads supersede any preceding in-burst snapshot.
            self.sampled_pb = h._access(addr,size,write,value)
            return self.sampled_pb
        if addr in (PB,PB+8) and write:
            if driver:
                old = h.gpio.regs[1][(addr-PB)//4]
                if addr == PB and self.sampled_pb is not None:
                    old = self.sampled_pb
                    self.sampled_pb = None
                assert size == 4 and (old^value) & ~256 == 0, ('pin mask',hex(old),hex(value))
                if addr == PB+8:
                    assert not value&256
                    self.events.append((h.now,addr,0))
            if addr == PB:
                self.pin(value)
        elif driver and write:
            assert addr in (CLK,N,N+4,N+8,N+12,N+44) or A <= addr < A+64, hex(addr)
        if not driver or not (addr in (CLK,REV,N,N+4,N+8,N+12,N+44) or A <= addr < A+64):
            return h._access(addr,size,write,value)
        assert size == (2 if addr in (A+48,A+52) else 4), (hex(addr),size)
        self.advance()
        if not write:
            if addr == A+16: return self.read
            if addr == A+20: return self.write
            if addr == A+24: return (self.capacity-self.queued) | 0xa5000000
            if addr == A: return self.reg.get(A,0) | (128 if self.pending else 0)
            return self.reg[addr]

        if addr == A+24:
            assert self.live and 0 < value <= self.capacity-self.queued
            if not self.started:
                assert not any(h.peek(self.reg[A+4],2*self.reg[A+8]))
                self.started = True
            self.queued += value
            self.wraps += int(self.write+value >= self.reg[A+8])
            self.write = (self.write+value) % self.reg[A+8]
            self.commits += 1
            return
        if addr == A:
            assert not value & 32
            if value & 64: self.pending = False
            value &= ~128
            self.live = (value & 0x110) == 0x110
            if not self.live: assert not self.amplified
        elif addr == A+4:
            assert 0x6000 <= value < 0x29d00 and not value%32
        elif addr == A+8:
            assert value == 1380 and self.reg[A+4]+2*value <= 0x29d00
        elif addr in (A+16,A+20):
            assert not self.live and value == 0
            self.read = self.write = self.queued = self.fraction = 0
            self.started = False
        elif addr == A+32:
            assert value <= 0x4000
            if value:
                assert self.amplified and 0 < self.gain <= 10
            else:
                self.zero = h.now
        elif addr == N+4:
            gain = value >> 5 & 31
            assert gain <= 10 and not (value & 0xffc1f)
            if gain:
                assert self.amplified and h.now-self.up >= 6*MS and self.level == 0
            elif self.gain:
                assert self.level == 0 and h.now-self.zero >= 4*MS
                self.low = h.now
        elif addr in (A+36,A+40,A+44,A+48):
            assert value == 0
        else:
            assert addr in (CLK,N,N+8,N+12,N+44,A+12,A+52,A+56,A+60),hex(addr)
        self.events.append((h.now,addr,value))
        self.reg[addr] = value & ~64 if addr == A else value

    def startup(self):
        # An exact ordered transcript, starting with nonzero shared bits.
        r = self.initial.copy()
        expected = [(PB+8,0,0)]
        def put(addr,v,delay=0):
            r[addr] = v
            expected.append((addr,v,delay))
        def bits(addr,set_=0,clear=0,delay=0):
            put(addr,(r[addr]&~clear)|set_,delay)
        bits(CLK,1<<30)
        bits(N,1<<12)
        for i in range(13,17): bits(N,clear=1<<i)
        bits(N,2<<17,3<<17)
        put(A,0)
        bits(N+12,clear=64)
        put(A,0)
        put(A+48,0)
        bits(N+4,clear=0xfffff)
        for off,v in [(32,0),(36,0),(52,9000),(0,13),(20,0),(16,0),
                      (4,self.reg[A+4]),(8,1380),(0,0x10d),(12,60)]:
            put(A+off,v)
        for mask in (0xa000000,0x4000000,0x1000000): bits(A,mask)
        put(A+60,127)
        bits(A,0x400000)
        bits(A,0x20000)
        for _ in range(7): put(A+56,0x4000)
        bits(A,0xe000)
        bits(A,0x110)
        for off in (40,44,48): put(A+off,0)
        bits(N+44,0x73000000)
        bits(N+8,clear=1<<21)
        bits(N+12,1024,delay=1)
        bits(N+12,1<<20,delay=1)
        put(N,r[N]&0xf7affe03)
        bits(N+12,clear=1<<17,delay=1)
        bits(N+12,1<<16)
        bits(N+8,8<<17,15<<17)
        bits(N+4,0x2200000,delay=1)
        bits(N+4,0x4400000)
        bits(N+4,2<<28,3<<28)
        bits(N+8,3<<28,7<<28)
        bits(N+8,3<<24,15<<24)
        bits(N,1<<23)
        bits(N,(3 if 3 <= self.rev%16 <= 11 else 2)<<24,7<<24)
        bits(N,1<<21)
        bits(N,0x800401,delay=1)
        bits(N+12,clear=512,delay=100)
        bits(N,0x200002)
        bits(N+12,clear=1<<20)
        bits(N+12,clear=1024,delay=1)
        put(A+12,64)
        bits(A,64)
        last = 0
        assert len(self.events) >= len(expected)
        for i, ((time,addr,value),(a,v,delay)) in enumerate(zip(self.events,expected)):
            assert (addr,value) == (a,v), (i,hex(addr),hex(value),hex(a),hex(v))
            assert time-last >= MS*delay, (i,delay)
            last = time
        assert self.started and not self.underruns
        self.warm = len(expected)
        if self.amplified:
            self.check_rise()

    def check_rise(self):
        # Play steps 3 to 6, excluding ring traffic.
        i = next(i for i,(_,addr,value) in enumerate(self.events)
                 if addr == PB and value == 1)
        sequence = self.events[i-1:i+4]
        assert [a for _,a,_ in sequence] == [N+8,PB,N+4,A+32,N+8]
        assert sequence[2][0]-sequence[1][0] >= 6*MS
        assert sequence[4][0]-sequence[3][0] >= 4*MS
        assert sequence[4][2] == sequence[0][2] | (1<<31)

    def down(self):
        assert not self.live and not self.amplified and not self.gain and not self.level
        assert not self.reg[A] & 0x130
        # PB8 may already have been low on a clock failure.
        end = self.events[-11:]
        if end[3][1] != PB: end = self.events[-10:]
        assert [a for _,a,_ in end] == [A+32,A+36,N+4]+([PB] if len(end)==11 else []) + [
            N+12,N+8,N,N+4,N,N+12,A]
        assert end[2][0]-end[1][0] >= 4*MS
        assert end[-7][0]-end[2][0] >= 8*MS
        assert not self.reg[N]&0xa00003 and not self.reg[N+4]&0xff00000
        assert not self.reg[N+12]&1024 and self.reg[N+8]&0x200000
