# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Independent checks of the game's palette and score, without saving captures."""
from pathlib import Path
import struct


def lump(number):
    with Path('build/assets.bin').open('rb') as f:
        f.seek(4 * number)
        start, end = struct.unpack('<II', f.read(8))
        assert 0 < end - start <= 65536
        f.seek(start)
        data = f.read(end - start)
        assert len(data) == end - start
        return data


def check_palette(actual, brightness=5, contrast=5):
    # The converter writes wire-order words. Decode RGB channels directly,
    # truncating each signed correction toward zero as in the game.
    source = lump(10)
    assert len(actual) == len(source) == 512

    def adjust(value, limit):
        value += int((brightness - 5) * value * (limit - value) / (4 * limit))
        value += int((contrast - 5) * (2 * value - limit) / 24)
        return min(limit, max(0, value))

    for i, (word,) in enumerate(struct.iter_unpack('>H', source)):
        red, rest = divmod(word, 2048)
        green, blue = divmod(rest, 32)
        expected = adjust(red, 31)*2048 + adjust(green, 63)*32 + adjust(blue, 31)
        if int.from_bytes(actual[2*i:2*i+2], 'big') != expected:
            raise AssertionError(f'lump 10 palette mismatch at entry {i}, settings {brightness}/{contrast}')


def check_score(screen, font, obs):
    # Decode the labels with the linked 5x7 font. The counters use the separate
    # status-bar digits from lump 16, with index 255 transparent on black.
    digits = lump(16)[2048:2048+560]
    expected = bytearray(128*128)

    def label(text, x, y):
        for col, char in enumerate(text):
            if char == ' ':
                continue
            offset = (ord(char) - ord('A')) * 5
            glyph = font[offset:offset+5]
            assert len(glyph) == 5 and any(glyph)
            for i, bits in enumerate(glyph):
                for j in range(7):
                    if bits & (1 << j):
                        expected[128*(y+j) + x + col*7 + i] = 4

    def number(value, right, y):
        for i, digit in enumerate(reversed(str(min(999, value))), 1):
            start = int(digit)*56
            for j, pixel in enumerate(digits[start:start+56]):
                if pixel != 255:
                    expected[128*(y+j//7) + right-7*i + j%7] = pixel

    label('LEVEL COMPLETE', 15, 9)
    for name, y, value in zip(('KILLS', 'ITEMS', 'SECRETS'), (30, 46, 62), obs[10:13]):
        label(name, 12, y)
        number(value, 116, y)
    label('TIME', 12, 78)
    minutes, seconds = divmod(obs[0] // 35, 60)
    number(minutes, 81, 78)
    label('M', 82, 78)
    number(seconds, 108, 78)
    label('S', 109, 78)
    label('USE TO RESTART', 15, 108)
    assert screen == expected, 'score labels, counts, time or restart prompt differ'
