# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Bit-exact independent IMA decoder, channel policy and rational sample clock."""
import struct
import sys
from itertools import cycle
from model import boot
from sound_data import clamp, decode, effects, image

rate = int(sys.argv[1])
app, syms = image(f'mix-{rate}')
h = boot(app)
h.add_breakpoint(syms['next_request'])
sounds = effects()


def command(*args):
    h.poke(syms['request'], struct.pack('<5i', *args, *([0]*(5-len(args)))))
    _, why = h.run(50_000_000)
    assert why == 'break' and h.pc == syms['next_request'], (why,h.error)


def reset(level):
    global channels, volume, position, previous, listener
    command(0, level)
    channels = [Channel() for _ in range(4)]
    volume, position, previous, listener = level, 0, -1, (0,0)


class Channel:
    def __init__(self):
        self.active = False
        self.last = 0
        self.tail = iter(())

    def release(self):
        self.active = False
        last = self.last
        self.tail = iter([last*i//32 for i in reversed(range(32))])

    def advance(self):
        self.last = next(self.tail, 0)
        if self.active:
            self.last += next(self.samples)*gain(self.xy)
            self.left -= 1
            self.active = bool(self.left)
        return self.last


def gain(xy):
    small, big = sorted(abs(a-b) for a,b in zip(xy,listener))
    return (255 if volume else 0) * max(0,min(1040,1200-big-(small+1)//2))//1040


def start(origin, name, x=0, y=0, pickup=False):
    id_, priority, count, _ = sounds[name]
    command(1,origin,id_ | (32768 if pickup else 0),x,y)
    if not gain((x,y)):
        return
    key = origin,pickup
    for allowed in (lambda c: c.active and c.key == key, lambda c: not c.active,
                    lambda c: c.priority >= priority):
        for c in channels:
            if allowed(c):
                c.release()
                c.key, c.xy, c.priority = key, (x,y), priority
                c.samples, c.left, c.active = decode(sounds[name]), count, True
                return


def fill(n):
    global previous, position, sample
    command(3,n)
    actual = struct.unpack(f'<{n}h',h.peek(syms['samples'],2*n))
    for offset,v in enumerate(actual):
        frame = position*11025//rate
        if frame != previous:
            sample = clamp(sum(c.advance() for c in channels)//256)
            previous = frame
        if sample != v:
            raise AssertionError(f'{rate} Hz mismatch at output {position}, block offset {offset}')
        position += 1
    return actual


command()  # boot to request loop
reset(5)
assert not any(fill(17))
for i in range(4):
    start(i,'pistol')
start(4,'posact')  # reject
clipped = set()
for n in [1,63,65,513,997,1024,1024,1024,1024]:
    clipped.update(set(fill(n)) & {-32768,32767})
assert len(clipped) == 2
assert [sounds[k][1] for k in ('pistol','barexp','posact')] == [64,60,120]
reset(5)
for i in range(4):
    start(i,'pistol')
fill(311)
start(4,'barexp')  # steal slot zero
fill(41)
start(3,'doropn')  # origin match beats priority
fill(3)
start(3,'itemup',pickup=True)
fill(250)
command(2,4)
for channel in channels:
    if channel.active and channel.key[0] == 4:
        channel.release()
fill(401)
reset(2)
start(0,'pistol',200,400)
start(0,'itemup',200,400,True)
start(1,'shotgn',1200)
fill(257)
listener = (120,180)
command(4,*listener)
fill(97)
command(2,0)
for channel in channels:
    if channel.active: channel.release()
assert not any(fill(300)[-32:])
reset(0)
start(0,'pistol')
assert not any(fill(200))
# Odd and even lengths, fragmented reads and a long idle tail.
for name in ('pistol','punch'):
    reset(3)
    start(0,name)
    sizes = cycle([1,7,63,64,65,771,1023])
    while position*11025 < sounds[name][2]*rate:
        fill(next(sizes))
    assert not any(fill(127))
if rate == 11025:
    # Check every packed clip, including both sides of the zero transition.
    for name, effect in sounds.items():
        reset(5)
        start(0,name)
        assert fill(1) == (0,)
        while position < effect[2]:
            last = fill(min(1024, effect[2]-position))
        assert abs(last[-1]) < 128 and not any(fill(64))
print('PASS mixer', rate, 'Hz, PI32 samples, clipping, priority, pickup, distance, tails and idle')
