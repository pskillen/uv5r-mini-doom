# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Run in isolated Python. Check the sound bank without exporting samples."""
import os
import runpy
import struct
import sys
import tempfile

sys.argv = ['game/convert.py','balanced']
with tempfile.TemporaryFile(dir='build') as output:
    saved = os.dup(1)
    try:
        os.dup2(output.fileno(),1)
        ns = runpy.run_path(sys.argv[0])
        sys.stdout.flush()
    finally:
        os.dup2(saved,1)
        os.close(saved)
    output.seek(0)
    with open('build/assets.bin','rb') as first:
        assert output.read() == first.read()

encode = ns['encode_dmx']
for fmt, rate, count, actual in [(2,11025,80,80), (3,8000,80,80), (3,11025,64,64),
                                  (3,11025,81,80), (3,11025,79,80), (3,11025,65536,65536),
                                  (3,11025,2**32-1,1), (3,11025,80,0)]:
    header = struct.pack('<HHI',fmt,rate,count)
    try:
        encode(memoryview(header + bytes(actual) if actual else header[:7]))
    except ValueError:
        continue
    raise AssertionError('accepted invalid DMX sound')

expected = set('''pistol shotgn punch firsht firxpl claw pstart pstop doropn dorcls stnmov
swtchn plpain popain slop itemup wpnup oof noway posit1 posit2 posit3 bgsit1 bgsit2 podth1
podth2 podth3 bgdth1 bgdth2 posact bgact barexp'''.split())
assert ns['effects'].keys() == expected
assert set(ns['spawns'][3]) & {9,3001,3004,2035} == {3001,3004,2035}
assert len(ns['entries'][0]) == 155401
print('PASS sound conversion, 32 E1M1 effects, DMX format/rate/length refusals and identical bank')
