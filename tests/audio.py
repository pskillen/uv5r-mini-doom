# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Replay real game input with the timed, RAM-only test output on both buses."""
import sys
import struct
from collections import Counter
from pathlib import Path
import board_game
from board_game import Game, SYMS
from controls import shutdown
from model import elapse
from play import route, FIRE, MENU, UP, USE, EXIT
from sound_data import decode, image, effects
from timing import Timing

scenario, bus = sys.argv[1:]
board_game.APP, symbols = image('audio')
SYMS.clear()
SYMS.update(symbols)
rate = int(Path('build/rate').read_text())
ring = (rate+7)//8
names = {id_:name for name,(id_, *_) in effects().items()}
timing = Timing()
g = Game(bus == 'gpio', configure=timing.attach)
h = g.h
events = []
cost = Counter()


def read(name):
    return h.read32(SYMS[name])


def event(h):
    key = h.core.get_reg('r1') & 32767
    if not events:
        global first_write
        first_write = read('produced')
    events.append((read('_g_gametic'), names.get(key, 'unused')))
    return True


def entering(h):
    global start
    start = h.now
    return True


def leaving(h):
    cost[g.frames] += h.now-start
    return True


def audible():
    return any(h.peek(SYMS['audio_ring'], ring*2))


def stopped():
    assert not read('audio_active') and not audible()
    assert not read('produced')


def frame(mask=0):
    obs = g.frame(mask)
    assert not read('audio_underruns')
    return obs


def shooting():
    for _ in range(13):
        frame(FIRE)
    assert read('audio_active') and audible()


def menu():
    for _ in range(11):
        frame(MENU)
    assert g.obs[13] == 4
    stopped()


def press(key):
    frame(key)
    frame()


def check_pistol():
    # Compare every sample in the live ring against the first shot. Check
    # successive writes across wrap before the next pistol trigger.
    pcm = list(decode(effects()['pistol']))
    block = struct.unpack(f'<{ring}h',h.peek(SYMS['audio_ring'],ring*2))
    written = read('produced') - first_write
    assert 0 < written < len(pcm)
    for j in range(max(0,written-ring), written):
        if block[(first_write+j)%ring] != pcm[j]*255//256:
            raise AssertionError(f'bad ring sample at index {j}')


def route_test(load):
    if load:
        h.poke(SYMS['audio_load'],b'\x01')
        h.add_breakpoint(SYMS['sound_poll'], entering)
        h.add_breakpoint(SYMS['mini_keys'], leaving)
    for i,mask in enumerate(route()):
        frame(mask | FIRE)
        if i == 10:
            assert audible()
        if not load and rate == 11025 and 10 <= i <= 14:
            check_pistol()
        if load and not g.obs[13]:
            # length in each of the four live target voice records
            assert all(h.read32(SYMS['voices']+56*j+24) for j in range(4))
    assert g.obs[13] == 1 and max(g.times) < 2000/35
    stopped()
    assert events[0] == (20,'pistol') and events[-1] == (445,'swtchn')
    for hit in [(93,'doropn'),(99,'posit1'),(211,'itemup'),(228,'bgsit1'),
                (236,'pstart'),(281,'plpain'),(361,'stnmov'),(389,'popain')]:
        assert hit in events, hit
    if load:
        times = [cost[i]/48000 for i in range(1,g.frames-1)]
        print(f'{bus} four voices incl. driver and pacing, poll ms avg/max '
              f'{sum(times)/len(times):.3f}/{max(times):.3f}')
    else:
        frame()
        frame(USE)
        assert g.obs[0] == 2 and read('audio_active') and not audible()


def combat():
    for mask in route()[:56] + [0]*32:
        frame(mask | FIRE)
    assert (148,'popain') in events and (164,'podth2') in events and g.obs[10] == 1
    assert audible()


def death():
    for mask in route()[:200]:
        frame(mask)
    for _ in range(145):
        if frame()[5] <= 0:
            break
    assert g.obs[5] <= 0
    stopped()
    for _ in range(12):
        frame()
        stopped()
    frame(USE)
    frame()
    assert read('audio_active') and not audible() and g.obs[5] == 100


def controls():
    def before_tic(h):
        # Resume must restore the listener before any actor can emit a sound.
        if read('enabled'):
            x,y = struct.unpack('<ii', h.peek(read('_g_player')+12,8))
            assert read('listener_x') == (x >> 16) & 0xffffffff
            assert read('listener_y') == (y >> 16) & 0xffffffff
        return True

    def before_fill(h):
        assert read('sound_volume') > 0
        return True

    h.add_breakpoint(SYMS['P_Ticker'],before_tic)
    h.add_breakpoint(SYMS['sound_fill'],before_fill)
    assert read('sound_volume') == 2
    shooting()
    menu()
    for v in (1,0,0):
        press(1<<19)
        assert read('sound_volume') == v
        stopped()
    press(EXIT)
    for _ in range(16):
        frame(FIRE)
        stopped()
    menu()
    for v in (1,2,3,4,5,5):
        press(1<<17)
        assert read('sound_volume') == v
        stopped()
    press(EXIT)
    shooting()
    menu()
    press(UP)
    press(USE)
    assert read('sound_volume') == 5 and read('audio_active') and not audible()
    shooting()
    shutdown(h)
    stopped()


def fault():
    shooting()
    h.core.set_reg('r0', 1)
    h.pc = SYMS['I_Error']
    g.until('mini_light', 16_000_000)
    stopped()


def gap():
    shooting()
    before = read('produced')
    # The previous LCD poll filled the ring. Add a real 100 ms of board
    # time here, including the emulated consumer, without running the CPU.
    elapse(h,37500)
    frame(FIRE)
    assert read('produced')-before >= rate//10 and audible()


for name in ('S_StartSound','S_StartSound2'):
    h.add_breakpoint(SYMS[name],event)
if scenario in ('route','load'):
    route_test(scenario == 'load')
else:
    {'combat':combat,'death':death,'controls':controls,'fault':fault,'gap':gap}[scenario]()
if scenario not in ('gap','controls'):  # deliberate time jump or base shutdown delay
    timing.check(f'audio {scenario} {bus}')
g.report()
print('PASS audio',scenario,bus,rate,'Hz, no underrun')
