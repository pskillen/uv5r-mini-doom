# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Inspect only the private build output. Never save or display samples."""
from pathlib import Path
import struct


def image(name):
    layout = Path(f'build/{name}.map').read_text().splitlines()
    symbols = {f[4]: int(f[0], 16) for line in layout
               if len(f := line.split()) == 5 and f[0] != 'VMA'}
    return Path(f'build/{name}.bin').read_bytes(), symbols


def effects():
    names = [line.strip()[4:-1] for line in Path('game/engine/sounds.h').read_text().splitlines()
             if line.startswith('  sfx_') and line.endswith(',')]
    data = memoryview(Path('build/assets.bin').read_bytes())
    a, b = struct.unpack_from('<II', data)
    bank = data[a:b]
    result = {}
    for i, name in enumerate(names):
        start, count, priority = struct.unpack_from('<IHB', bank, 89*64+i*8)
        if count:
            size = (count+1)//2
            assert start >= 89*64 + 8*len(names) and start+size <= len(bank)
            result[name] = (i, priority, count, bank[start:start+size])
    return result


steps = [7,8,9,10,11,12,13,14,16,17,19,21,23,25,28,31,34,37,41,45,50,55,
         60,66,73,80,88,97,107,118,130,143,157,173,190,209,230,253,279,
         307,337,371,408,449,494,544,598,658,724,796,876,963,1060,1166,
         1282,1411,1552,1707,1878,2066,2272,2499,2749,3024,3327,3660,
         4026,4428,4871,5358,5894,6484,7132,7845,8630,9493,10442,11487,
         12635,13899,15289,16818,18500,20350,22385,24623,27086,29794,32767]


def clamp(v):
    return max(-32768, min(v, 32767))


def decode(effect):
    _, _, count, data = effect
    index = value = 0
    for n in range(count):
        code = (data[n//2] >> (4 if n%2 else 0)) & 15
        step = steps[index]
        delta = step//8
        if code & 1: delta += step//4
        if code & 2: delta += step//2
        if code & 4: delta += step
        value = clamp(value + (-delta if code >= 8 else delta))
        index = min(88, max(0, index + [-1,-1,-1,-1,2,4,6,8][code%8]))
        yield value
