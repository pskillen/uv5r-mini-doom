# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Bounded local conversion for the Mini. Audited selection from the E1M1 inventory."""

import resource
import sys

if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
        and sys.argv[1:] in (["balanced"], ["minimum"]) and sys.flags.optimize == 0):
    raise SystemExit("Require /usr/bin/python3 -ISB game/convert.py balanced|minimum")
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
resource.setrlimit(resource.RLIMIT_AS, (96 * 1024 ** 2,) * 2)

import errno, hashlib, os, stat, struct
from collections import Counter, defaultdict

def check(ok):
    if not ok:
        raise ValueError('Unexpected file or table structure')

def open_wad(path):
    # Walk from the root or current directory. Never follow a symlink,
    # including in a directory component of a user-supplied path.
    opts = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    d = os.open('/' if os.path.isabs(path) else '.', opts | os.O_DIRECTORY)
    try:
        *dirs, filename = path.split('/')
        for name in dirs:
            if not name or name == '.':
                continue
            nxt = os.open(name, opts | os.O_DIRECTORY, dir_fd=d)
            os.close(d)
            d = nxt
        return os.open(filename, opts, dir_fd=d)
    finally:
        os.close(d)

DEFAULT_WAD = os.path.expanduser('~/Downloads/DOSBOX_DOOM/DOOM1.WAD')

def audited():
    path = os.environ.get('WAD', DEFAULT_WAD)
    fd = None
    try:
        fd = open_wad(path)
        s = os.fstat(fd)
        if not stat.S_ISREG(s.st_mode):
            raise OSError(errno.EINVAL, 'not a regular file')
    except OSError as error:
        if fd is not None:
            os.close(fd)
        raise SystemExit(f'Cannot open WAD {path!r} ({error.strerror}). Set WAD=/path/to/DOOM1.WAD.')
    with os.fdopen(fd, 'rb') as f:
        check(s.st_nlink == 1 and s.st_size == 4196020)
        b = f.read(s.st_size+1)
        check(len(b) == s.st_size and hashlib.sha256(b).hexdigest() ==
              '1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771')
    return memoryview(b)

try:
    data = audited()
except ValueError:
    raise SystemExit('Expected the original shareware DOOM1.WAD with the size and SHA-256 listed in README.md.')

def read(b, pos, fmt):
    check(0 <= pos <= len(b) - struct.calcsize('<'+fmt))
    return struct.unpack_from('<'+fmt,b,pos)

def name(v):
    a = v.rstrip(b'\0')
    check(a and b'\0' not in a)
    return a.upper()

magic, n, end = read(data,0,'4sii')
check(magic == b'IWAD' and n == 1264 and end == len(data) - n*16)
byname, offsets, sizes = defaultdict(list), [], []
for i in range(n):
    p, s, k = read(data,end+i*16,'ii8s')
    check(0 <= s <= end and (12 if s else 0) <= p <= end-s)
    offsets.append(p)
    sizes.append(s)
    byname[name(k)].append(i)

def one(k):
    i, = byname[k]
    return i

def view(i):
    check(0 <= i < n)
    return data[offsets[i]:offsets[i]+sizes[i]]

m = one(b'E1M1')
check(sizes[m] == 0 and m+11 == one(b'E1M2'))
records = {}
for j, (k,w) in enumerate(zip(
        b'THINGS LINEDEFS SIDEDEFS VERTEXES SEGS SSECTORS NODES SECTORS REJECT BLOCKMAP'.split(),
        (10,14,30,4,12,4,28,26,1,2), strict=True),1):
    i = m+j
    check(i in byname[k] and sizes[i] and sizes[i]%w == 0)
    records[k] = view(i)

numsec = len(records[b'SECTORS'])//26
check((numsec**2+7)//8 == len(records[b'REJECT']))
bm = records[b'BLOCKMAP']
x,y = read(bm,4,'HH')
check(0 < x*y <= (len(bm)-8)//2)
for (idx,) in struct.iter_unpack('<H',bm[8:8+2*x*y]):
    check(4+x*y <= idx < len(bm)//2)

walls = {name(v) for rec in struct.iter_unpack('<4x8s8s8s2x',records[b'SIDEDEFS']) for v in rec}
walls.discard(b'-')
flats = {name(v) for rec in struct.iter_unpack('<4x8s8s6x',records[b'SECTORS']) for v in rec}

fstart, fend = one(b'F_START'),one(b'F_END')
flatids = {one(k) for k in flats}
check(all(fstart<i<fend and sizes[i]==4096 for i in flatids))
check(not byname[b'TEXTURE2'])
pn = view(one(b'PNAMES'))
np, = read(pn,0,'i')
check(np == 350 and np*8 == len(pn)-4)
tex = view(one(b'TEXTURE1'))
nt, = read(tex,0,'i')
check(nt == 125 and nt <= (len(tex)-4)//4)
head = 4+4*nt
defs = {}
ranges = []
for (pos,) in struct.iter_unpack('<i',tex[4:head]):
    check(head <= pos <= len(tex)-22)
    key, w, h, count = read(tex,pos,'8s4xhh4xh')
    key = name(key)
    check(key not in defs and min(w,h,count)>0 and count <= (len(tex)-pos-22)//10)
    limit = pos+22+count*10
    ranges.append((pos,limit))
    defs[key] = pos,limit
ranges.sort()
check(all(b <= c for (_,b),(c,_) in zip(ranges,ranges[1:])))
patchnums, placements = set(),0
for k in walls:
    a,b = defs[k]
    for (idx,) in struct.iter_unpack('<4xh4x',tex[a+22:b]):
        check(0 <= idx < np)
        patchnums.add(idx)
        placements += 1
patchnames = {name(read(pn,4+8*i,'8s')[0]) for i in patchnums}

patchids = {one(k) for k in patchnames}

pstart, pend = one(b'P_START'),one(b'P_END')
check(all(pstart<i<pend and sizes[i]>0 for i in patchids))
level = list(range(m+1,m+11))
palette, light = one(b'PLAYPAL'),one(b'COLORMAP')
check(sizes[palette] == 14*768 and sizes[light] == 34*256)
tables = [one(b'PNAMES'),one(b'TEXTURE1')]
groups = [level,sorted(patchids),sorted(flatids),[palette],[light],tables]
ids = sum(groups,[])
check(len(set(ids)) == len(ids))
intervals = sorted((offsets[i],offsets[i]+sizes[i]) for i in ids)
check(all(b <= c for (_,b),(c,_) in zip(intervals,intervals[1:])))
def footprint(items):
    total = sum(sizes[i] for i in items)
    # Recount via raw directory size fields and independent byte conversion.
    check(total == sum(int.from_bytes(data[end+16*i+4:end+16*i+8],'little') for i in items))
    return total

check(footprint(level) + sum((-sizes[i])%4 for i in level[:-1]) ==
      offsets[level[-1]]+sizes[level[-1]]-offsets[level[0]])
# Second pass over the references, using field positions and direct index arithmetic.
def names_at(b, stride, fields):
    return {name(bytes(b[p+offset:p+offset+8]))
            for p in range(0,len(b),stride) for offset in fields}
check(walls == names_at(records[b'SIDEDEFS'],30,[4,12,20]) - {b'-'})
check(flats == names_at(records[b'SECTORS'],26,[4,12]))
refs = set()
for key in walls:
    a,b = defs[key]
    refs.update(int.from_bytes(tex[j:j+2],'little') for j in range(a+26,b,10))
check(refs == patchnums)

# Pin the original map and the reference counts.
check([len(g) for g in groups] == [10, 66, 22, 1, 1, 2])
check([footprint(g) for g in groups] == [55714, 333112, 90112, 10752, 8704, 12038])
check((len(ids), footprint(ids), placements, len(walls)) == (102, 510432, 153, 32))
check(all(0 < sizes[i] <= 65536 for i in ids))
ceiling = 311296 - 16 - (43932 - 2232 - 15705)
check(ceiling == 285285)

names = [name(read(data,end+16*i+8,'8s')[0]) for i in range(n)]
check(all(all(33 <= c <= 126 for c in k) for k in names))
things = list(struct.iter_unpack('<6xHH',records[b'THINGS']))

# All selections use numeric directory IDs. Never resolve repeated map names globally.
check(len(things) == 138 and all(t and 0 < (f & 7) and f < 32 for t, f in things))
others = []
for ep in range(2, 10):
    start = one(f'E1M{ep}'.encode())
    check(start + 10 < n and sizes[start] == 0)
    for i, k in enumerate(records, start + 1):
        check(names[i] == k and 0 < sizes[i] <= 65536)
        others.append(i)

specials = Counter(t for (t,) in struct.iter_unpack('<6xH6x', records[b'LINEDEFS']))
check(set(specials) == {0, 1, 11, 36, 48, 88})  # no teleporter

def cycle(keys, first, last):
    check(first in keys and last in keys)
    lo, hi = keys.index(first), keys.index(last)
    check(0 <= lo < hi < len(keys) and hi - lo <= 16)
    return set(keys[lo:hi+1])

# The shareware cycles follow table order. Scrolling a wall needs no other frames.
anim_wall = cycle(list(defs), b'SLADRIP1', b'SLADRIP3')
anim_flat = cycle(names[fstart+1:fend], b'NUKAGE1', b'NUKAGE3')
switches = {k[:2] + (b'2' if k[2] == 49 else b'1') + k[3:]
            for k in walls if k.startswith((b'SW1', b'SW2'))}
check(switches == {b'SW2STRTN'} and b'F_SKY1' in flats)
wanted = walls | switches | {b'SKY1'}
if anim_wall & wanted:
    wanted |= anim_wall
check(len(wanted) == 34 and wanted <= defs.keys())
surfaces = flats - {b'F_SKY1'}
if anim_flat & surfaces:
    surfaces |= anim_flat
surface_ids = {one(k) for k in surfaces}
check(len(surface_ids) == 23 and all(fstart < i < fend and sizes[i] == 4096
                                   for i in surface_ids))
check(ranges[0][0] == head and ranges[-1][1] == len(tex)
      and all(b == c for (_, b), (c, _) in zip(ranges, ranges[1:])))
used = set()
placed = 0
for k in sorted(wanted):
    a, b = defs[k]
    for (j,) in struct.iter_unpack('<4xh4x', tex[a+22:b]):
        check(0 <= j < np)
        used.add(j)
        placed += 1
patch_order = sorted(used)
patch_ids = [one(name(read(pn, 4+8*j, '8s')[0])) for j in patch_order]
check(len(set(patch_ids)) == len(used) and all(pstart < i < pend for i in patch_ids))
sky = one(b'SKY1')
check(set(patch_ids) - patchids == {one(b'SW1S1'), sky})

# Inferred vanilla state families, including the live player even in first person.
# Values give sprite family, final inclusive letter from A, last directional letter.
# Static corpses below use only the indicated terminal pose in that family.
corpses = {10: 'W', 12: 'W', 15: 'N'}
actors = {
    1: ('PLAY', 'W', 'G'), 9: ('SPOS', 'U', 'G'),
    10: ('PLAY', 'W', 'G'), 12: ('PLAY', 'W', 'G'), 15: ('PLAY', 'W', 'G'),
    24: ('POL5', 'A', ''), 35: ('CBRA', 'A', ''), 48: ('ELEC', 'A', ''),
    2001: ('SHOT', 'A', ''), 2007: ('CLIP', 'A', ''), 2008: ('SHEL', 'A', ''),
    2011: ('STIM', 'A', ''), 2012: ('MEDI', 'A', ''), 2014: ('BON1', 'D', ''),
    2015: ('BON2', 'D', ''), 2018: ('ARM1', 'B', ''), 2019: ('ARM2', 'B', ''),
    2028: ('COLU', 'A', ''), 2035: ('BAR1', 'B', ''), 2048: ('AMMO', 'A', ''),
    2049: ('SBOX', 'A', ''), 3001: ('TROO', 'U', 'H'), 3004: ('POSS', 'U', 'G')
}
spawns = {}
for skill, mask in enumerate((1, 1, 2, 4, 4), 1):
    selected = Counter(t for t, f in things if f & mask and not (f & 16)
                       and t not in {2, 3, 4, 11})
    check(selected.keys() <= actors.keys() and selected[1] == 1)
    spawns[skill] = selected

check(set().union(*spawns.values()) == actors.keys())

multi = Counter(t for t, f in things if f & 16)
starts = Counter(t for t, f in things if t in {2, 3, 4, 11})
check(multi.total() == 14 and starts.total() == 8 and spawns[5].total() == 116)

# An 8-character name can supply a second (flipped) frame/angle.
slots = defaultdict(dict)
s0, s1 = one(b'S_START'), one(b'S_END')
check(0 <= s0 < s1 < n)
for i in range(s0+1, s1):
    k = names[i].decode('ascii')
    check(len(k) in (6, 8) and 0 < sizes[i] <= 65536)
    for pos in range(4, len(k), 2):
        frame, rot = k[pos:pos+2]
        check('A' <= frame <= 'Z' and '0' <= rot <= '8')
        entry = slots[k[:4], frame]
        check(int(rot) not in entry)
        entry[int(rot)] = i

def sprite(spec, angles, pose=None):
    prefix, last, turn = spec
    result = set()
    for f in ([ord(pose)] if pose else range(ord('A'), ord(last)+1)):
        frames = slots[prefix, chr(f)]
        directional = chr(f) <= turn
        check(set(frames) == (set(range(1, 9)) if directional else {0}))
        result.update(frames[j] for j in (angles if directional else (0,)))
    return result

def inventory(skills, angles):
    types = set().union(*(spawns[s] for s in skills))
    check({1, 2001, 2035, 3001, 3004} <= types)
    # Drops by 3004 and 9 are shared with placed pickups.
    types.add(2007)
    if 9 in types:
        types.add(2001)
    world, items = set(), set()
    for t in types:
        target = world if t in (1, 9, 10, 12, 15, 3001, 3004) else items
        target.update(sprite(actors[t], angles, corpses.get(t)))
    fx = {'BAL1': 'E', 'PUFF': 'D', 'BLUD': 'C', 'BEXP': 'E'}
    if 5 in skills:
        fx['TFOG'] = 'J'
    weapons = {'PUNG': 'D', 'PISG': 'C', 'PISF': 'A', 'SHTG': 'D', 'SHTF': 'B'}
    def nonturning(specs):
        return set().union(*(sprite((k, v, ''), angles) for k, v in specs.items()))
    result = dict(map=set(level), walls=set(patch_ids)-{sky}, sky={sky}, flats=surface_ids,
                  actors=world, objects=items, effects=nonturning(fx), overlays=nonturning(weapons),
                  textures={tables[1]}, patches={tables[0]}, palette={palette}, light={light})

    selected = set().union(*result.values())
    check(len(selected) == sum(map(len, result.values())) and len(selected) <= 640)
    check(all(0 < sizes[i] <= 65536 for i in selected))
    spans = sorted((offsets[i], offsets[i]+sizes[i]) for i in selected)
    check(all(b <= c for (_, b), (c, _) in zip(spans, spans[1:])))
    return result

# The table order follows the engine's sprite enum. No directory strings are
# ever used as filenames, assembler, source text or shell input.
families = """TROO SHTG PUNG PISG PISF SHTF CHGG CHGF MISG MISF SAWG BLUD PUFF
BAL1 MISL TFOG PLAY POSS SPOS SARG BAL7 BOSS ARM1 ARM2 BAR1 BEXP BON1 BON2 BKEY
RKEY YKEY STIM MEDI SOUL PINS SUIT PMAP PVIS CLIP AMMO ROCK BROK SHEL SBOX BPAK
MGUN CSAW LAUN SHOT COLU POL5 CAND CBRA ELEC TRED""".split()
balanced = sys.argv[1] == 'balanced'
chosen = inventory((3,), range(1, 9) if balanced else (1,))
pictures = sorted(set.union(*(chosen[k] for k in ('actors','objects','effects','overlays'))))
pack = lambda fmt, *xs: struct.pack('<'+fmt, *xs)
texture_names = [b'-', b'SKY1', b'SW1STRTN', b'SW2STRTN'] + sorted(walls - {b'SW1STRTN'})
check(len(texture_names) == 35 and set(texture_names[1:]) == wanted)
texid = {k:j for j,k in enumerate(texture_names)}
check(texid[b"-"] == 0 and all(0 < texid[k] <= 34 for k in wanted))

def rows(key, fmt):
    return list(struct.iter_unpack('<'+fmt, records[key]))

verts = rows(b'VERTEXES', 'hh')
lines = rows(b'LINEDEFS', '7H')
sides = rows(b'SIDEDEFS', 'hh8s8s8sH')
masked = set()
geometry = [b'']
geometry.append(b''.join(pack('hhhBB',x,y,t,a//45,f)
    for x,y,a,t,f in rows(b'THINGS','hhHHH') if t not in (2,3,4,11) and not f&16))
linebuf = bytearray()
for j,(u,v,flags,special,tag,a,b) in enumerate(lines):
    x,y = verts[u]
    xx,yy = verts[v]
    dx,dy = xx-x, yy-y
    slope = 1 if dx == 0 else 0 if dy == 0 else 2 if dx*dy > 0 else 3
    check(a < len(sides) and (b == 65535 or b < len(sides)))
    if b != 65535:
        masked.update(name(sides[q][4]) for q in (a,b))
    linebuf.extend(pack('4hHhhHH5hBBh',x,y,xx,yy,j,dx,dy,a,b,max(y,yy),min(y,yy),
                        min(x,xx),max(x,xx),tag,flags,slope,special))
geometry.append(linebuf)
geometry.append(b''.join(pack('h6B',x,y&255,texid[name(t)],texid[name(b)],texid[name(mid)],sec,0)
                          for x,y,t,b,mid,sec in sides))
segs = bytearray()
for u,v,ang,line,side,off in rows(b'SEGS','6H'):
    check(side < 2 and line < len(lines) and max(u,v) < len(verts))
    a,b = lines[line][5:]
    if side:
        a,b = b,a
    check(a < len(sides))
    front = sides[a][-1]
    back = sides[b][-1] if b != 65535 else 255
    check(front < numsec and (back < numsec or back == 255))
    # The engine expects the wall normal, one quarter-turn from the seg.
    segs.extend(pack('4h4HBB',*verts[u],*verts[v],off,(ang+16384)&65535,a,line,front,back))
for count,first in rows(b'SSECTORS','HH'):
    check(count > 0 and first+count <= len(segs)//18)
depths = []
for j, (a,b) in enumerate(rows(b'NODES','24xHH')):
    for child in (a,b):
        check(child-32768 < len(records[b'SSECTORS'])//4 if child >= 32768 else child < j)
    depths.append(1 + max(0 if child >= 32768 else depths[child] for child in (a,b)))
check(depths[-1] == max(depths) == 18)  # corresponds to the deepest-view regression
geometry.extend([segs, records[b'SSECTORS'], records[b'NODES']])
def flat(k):
    k = name(k)
    if k == b'F_SKY1':
        return -2
    if k in anim_flat:
        return -3
    return Counter(view(one(k))).most_common(1)[0][0]
geometry.append(b''.join(pack('4hBBh',lo,hi,flat(f),flat(c),ll,s,t)
                          for lo,hi,f,c,ll,s,t in rows(b'SECTORS','hh8s8sHHH')))
geometry.extend([records[b'REJECT'], bm])
check(len(geometry) == 10 and all(side[-1] < numsec for side in sides))
masked.discard(b'-')
check(len(masked) == 4 and masked <= walls)

def decode(i):
    v = view(i)
    w,h = read(v,0,'HH')
    check(1 <= w <= 320 and 1 <= h <= 254 and 8+4*w <= len(v))
    for x in range(w):
        p, = read(v,8+4*x,'I')
        check(8+4*w <= p < len(v))
        bottom = 0
        for _ in range(h+1):
            top, = read(v,p,'B')
            if top == 255:
                break
            length, = read(v,p+1,'B')
            check(bottom <= top < h and 0 < length <= h-top and p+4+length <= len(v))
            bottom = top+length
            for y in range(top,bottom):
                yield x,y,v[p+3+y-top]
            p += length+4
        else:
            check(False)

def patch(header, columns):
    # Two original columns per offset. Share repeated columns within a picture.
    buf = bytearray(header) + bytearray(2*len(columns))
    used = {}
    for x,col in enumerate(columns):
        if col not in used:
            used[col] = len(buf)
            buf.extend(col)
        struct.pack_into('<H',buf,len(header)+2*x,used[col])
    check(len(buf) <= 65535)
    w,h = read(buf,0,'HH')
    check(len(columns) == (w+1)//2)
    # Re-read using the guest's reduced stride, including odd-sized patches.
    for x in range(w):
        off, = read(buf,len(header)+2*(x//2),'H')
        col = columns[x//2]
        check(off >= len(header) + 2*len(columns) and buf[off:off+len(col)] == col)
        if len(header) == 24:
            check(len(col) == h//4)
        else:
            pos = 0
            while col[pos] != 255:
                top,count = read(col,pos,'BB')
                check(0 < count <= h-top)
                pos += 2+(count+1)//2
            check(pos == len(col)-1)
    return buf

def sprite_patch(i):
    w,h = read(view(i),0,'HH')
    grid = [[None]*((h+1)//2) for _ in range((w+1)//2)]
    for x,y,value in decode(i):
        col = grid[x//2]
        if col[y//2] is None:
            col[y//2] = value
    columns = []
    for col in grid:
        out = bytearray()
        y = 0
        while y < len(col):
            if col[y] is None:
                y += 1
                continue
            first = y
            while y < len(col) and col[y] is not None:
                y += 1
            out.extend([first*2, min(y*2,h)-first*2])
            out.extend(col[first:y])
        out.append(255)
        columns.append(bytes(out))
    return patch(view(i)[:8],columns)

def status():
    # Crop the unused inventory, keys and secondary ammo columns. Keep
    # the original labels, three counters and a face at the centre.
    def raster(k):
        i = one(k)
        check(0 < sizes[i] <= 65536)
        w,h = read(view(i),0,'HH')
        check(0 < w <= 320 and 0 < h <= 32)
        buf = [bytearray([255])*w for _ in range(h)]
        for x,y,c in decode(i):
            check(c != 255)
            buf[y][x] = c
        return buf
    bar = raster(b'STBAR')
    check(len(bar) == 32 and len(bar[0]) == 320)
    out = bytearray()
    for row in bar[::2]:
        for x0,width,count in [(0,49,25),(49,55,30),(142,36,18),(178,44,55)]:
            out.extend(row[x0+x*width//count] for x in range(count))
    def add(k,w,h):
        buf = raster(k)
        out.extend(buf[y*len(buf)//h][x*len(buf[0])//w] for y in range(h) for x in range(w))
    for k in range(10):
        add(f'STTNUM{k}'.encode(),7,8)
    add(b'STTPRCNT',7,8)
    for k in range(5):
        add(f'STFST{k}0'.encode(),15,15)
    add(b'STFDEAD0',15,15)
    return out

def wall(k):
    a,b = defs[k]
    w,h = read(tex,a+12,'hh')
    check(0 < w <= 256 and not w&(w-1) and 0 < h <= 128)
    canvas = [[None]*h for _ in range(w)]
    for ox,oy,j in struct.iter_unpack('<hhh4x',tex[a+22:b]):
        i = patch_ids[remap[j]]
        for x,y,value in decode(i):
            if 0 <= x+ox < w and 0 <= y+oy < h:
                canvas[x+ox][y+oy] = value
    # One 16-colour subpalette per wall. Index zero is reserved for holes.
    cols = [col[::2] for col in canvas[::2]]
    freq = Counter(c for col in cols for c in col if c is not None)
    colours = [c for c,_ in freq.most_common(15)]
    check(colours and h%4 == 0)
    def distance(a,b):
        return sum((rgb[a*3+j]-rgb[b*3+j])**2 for j in range(3))
    index = {v: 1+min(range(len(colours)),key=lambda j:distance(v,colours[j])) for v in freq}
    index[None] = 0
    compact = [bytes(index[a] | index[b]<<4 for a,b in zip(col[::2],col[1::2],strict=True))
               for col in cols]
    # Keep colour lookup in the header, before the column offsets.
    return w,h,patch(pack('HHhh',w,h,0,0)+bytes([0]+colours).ljust(16,b'\0'),compact)

remap = {old:new for new,old in enumerate(patch_order)}
# Directory of 32-bit XIP offsets, terminated by the total size.
# 1..9 geometry, 10 palette, 11 lights, 12..15 textures and frame lookup.
rgb = view(palette)
# The Mini's panel is dark: lift the midtones, then add a little contrast. Black stays black.
bright = [0] + [round(255*min(1,max(0,((v/255)**.6-.5)*1.12+.5))) for v in range(1,256)]
pal = b''.join(struct.pack('>H',(bright[r]>>3)<<11 | (bright[g]>>2)<<5 | bright[b]>>3)
               for r,g,b in struct.iter_unpack('BBB',rgb[:768]))
entries = geometry + [pal,view(light)[:8192],bytearray(16),bytearray(2),
                      bytearray(len(families)*23),bytearray(18),status()]
for k in texture_names[1:]:
    w,h,picture = wall(k)
    entries[12].extend(pack('HhhBBhhhh',w-1,w,h,0,1,0,0,len(entries),w))
    entries[13].extend(pack('h',h))
    entries.append(picture)
wall_end = len(entries)
indices = {i:len(entries)+j for j,i in enumerate(pictures)}
for i in pictures:
    entries.append(sprite_patch(i))
for j,family in enumerate(families):
    for f in range(23):
        letter = chr(65+f)
        rots = slots[family,letter]
        first = rots.get(0,rots.get(1))
        if first not in indices:
            continue
        turn = balanced and 1 in rots
        nums,flips = [],0
        for rot in range(8):
            i = rots[rot+1] if turn else first
            nums.append(indices[i])
            if names[i][6:] == (letter+str(rot+1)).encode():
                flips |= 1<<rot
        entries[14][j*23+f] = len(entries[15])//18
        entries[15].extend(pack('8HBB',*nums,flips,turn))


# E1M1 single-player, sk_medium. Only live call sites and actor states.
# Smaller numbers win. Keep the engine's enum as the sole source of IDs.
effects = {
    'pistol':64, 'shotgn':64, 'punch':64, 'firsht':70, 'firxpl':70, 'claw':70,
    'pstart':100, 'pstop':100, 'doropn':100, 'dorcls':100, 'stnmov':119, 'swtchn':78,
    'plpain':96, 'popain':96, 'slop':78, 'itemup':78, 'wpnup':78, 'oof':96, 'noway':78,
    'posit1':98, 'posit2':98, 'posit3':98, 'bgsit1':98, 'bgsit2':98,
    'podth1':70, 'podth2':70, 'podth3':70, 'bgdth1':70, 'bgdth2':70,
    'posact':120, 'bgact':120, 'barexp':60,
}

# IMA ADPCM, predictor and step index initially zero, low nibble first.
# Precompute both transitions in one word for the inner loop on the Mini.
steps = (7,8,9,10,11,12,13,14,16,17,19,21,23,25,28,31,34,37,41,45,50,55,
         60,66,73,80,88,97,107,118,130,143,157,173,190,209,230,253,279,
         307,337,371,408,449,494,544,598,658,724,796,876,963,1060,1166,
         1282,1411,1552,1707,1878,2066,2272,2499,2749,3024,3327,3660,
         4026,4428,4871,5358,5894,6484,7132,7845,8630,9493,10442,11487,
         12635,13899,15289,16818,18500,20350,22385,24623,27086,29794,32767)

def transition(index, code):
    step = steps[index]
    delta = (step >> 3) + sum(step >> j for j in range(3) if code & (4 >> j))
    change = (-1,-1,-1,-1,2,4,6,8)[code & 7]
    return (-delta if code & 8 else delta), min(88, max(0, index + change))

def encode_dmx(b):
    fmt, rate, count = read(b,0,'HHI')
    check(fmt == 3 and rate == 11025 and 64 < count <= 65535 and count == len(b)-8)
    # Discard DMX guard samples and taper the first and last ~3 ms.
    pcm = b[24:-16]
    codes = bytearray((len(pcm)+1)//2)
    predictor = index = 0
    for i, value in enumerate(pcm):
        diff = (value-128) * 8 * min(32,i,len(pcm)-1-i) - predictor
        code = 8 if diff < 0 else 0
        error = abs(diff)
        for bit in (4,2,1):
            threshold = steps[index] * bit >> 2
            if error >= threshold:
                code |= bit
                error -= threshold
        delta, index = transitions[index*16 + code]
        predictor = max(-32768, min(32767, predictor + delta))
        codes[i//2] |= code << (4*(i%2))
    return len(pcm), codes

def sound_bank():
    with open(os.path.join(os.path.dirname(__file__),'engine','sounds.h'), encoding='ascii') as f:
        ids = [line.strip()[4:-1] for line in f if line.startswith('  sfx_') and line.rstrip().endswith(',')]
    check(ids[0] == 'None' and len(ids) == len(set(ids)) and effects.keys() <= set(ids))
    bank = bytearray().join(pack('i', (delta << 11) | index*16) for delta,index in transitions)
    directory = len(bank)
    bank.extend(bytes(8*len(ids)))
    for key, priority in effects.items():
        size, codes = encode_dmx(view(one(b'DS'+key.upper().encode('ascii'))))
        struct.pack_into('<IHBB',bank,directory+8*ids.index(key),len(bank),size,priority,0)
        bank.extend(codes)
    check(len(bank) <= 164*1024)
    return bank

transitions = [transition(i,c) for i in range(89) for c in range(16)]
# Entry zero was the unused map marker. Geometry indices stay unchanged.
entries[0] = sound_bank()

blob = bytearray((len(entries)+1)*4)
for j,entry in enumerate(entries):
    check(0 < len(entry) <= 65535 or j == 0)
    if j in (1, 2, 3, 5, 6, 7):
        check(len(entry)%4 == 0)
    struct.pack_into('<I',blob,4*j,len(blob))
    blob.extend(entry)
    blob.extend(bytes(-len(blob)%4))
struct.pack_into('<I',blob,4*len(entries),len(blob))
check(len(blob) <= 512*1024)
for j,entry in enumerate(entries):
    off,stop = read(blob,j*4,'II')
    check(blob[off:stop][:len(entry)] == entry and 0 <= stop-off-len(entry) <= 3)
print('geometry, walls, sprites, sounds, total',sum(map(len,geometry)),sum(map(len,entries[17:wall_end])),
      sum(map(len,entries[wall_end:])),len(entries[0]),len(blob),file=sys.stderr)
check(stat.S_ISREG(os.fstat(1).st_mode))
sys.stdout.buffer.write(blob)
