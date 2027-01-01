# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Compare the game with an independently linked, unmodified base demo."""
import os
from pathlib import Path


def reserved(path):
    lines = Path(path).read_text().splitlines()
    start = next(i for i, line in enumerate(lines) if line.endswith(' .base'))
    end = next(i for i, line in enumerate(lines) if line.endswith(' .program'))
    return [line.replace('base/build/', 'build/').split() for line in lines[start:end]]


theme = os.environ.get('THEME', 'plain')
layout = reserved('build/app.map')
assert any(row[-1] == f'build/art-{theme}.o:(.text)' for row in layout), 'wrong recovery theme'
assert reserved('base/build/app.map') == layout, 'recovery or RAM layout changed'
app = Path('build/app.bin').read_bytes()
assert len(app) > 0x3000 and app[:0x3000] == Path('base/build/app.bin').read_bytes()[:0x3000]
room = 0x77ac8-len(app)
assert room >= 0
print(f'PASS {theme} 12 KiB prefix, RAM driver and scratch layout, {len(app)} bytes, {room} free')
