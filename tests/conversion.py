# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Run with -ISB. Exercise the unmodified converter without exposing its output."""
import hashlib
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from unittest.mock import patch

converter = 'game/convert.py'
sys.argv = [converter, 'balanced']
size = 4196020
reads = []
original = os.fdopen


def observe(fd, mode):
    assert mode == 'rb'
    f = original(fd, mode)
    read = f.read

    def bounded(n):
        assert 0 < n <= size+1
        reads.append(n)
        return read(n)
    f.read = bounded
    return f


def refused(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError('accepted invalid input')


with tempfile.TemporaryDirectory(dir='build') as folder:
    with tempfile.TemporaryFile(dir=folder) as output, patch('os.fdopen', observe):
        saved = os.dup(1)
        try:
            os.dup2(output.fileno(), 1)
            ns = runpy.run_path(converter)
            sys.stdout.flush()
        finally:
            os.dup2(saved, 1)
            os.close(saved)
        assert reads == [size+1]
        output.seek(0)
        with open('build/assets.bin', 'rb') as first:
            assert hashlib.file_digest(first, 'sha256').digest() == hashlib.file_digest(
                output, 'sha256').digest()
    # Reach the same input through a different relative path without
    # making another copy of the WAD. Check the directory walk as well.
    alternate = Path(folder)/'other directory'
    alternate.mkdir()
    source = os.environ.get('WAD', ns['DEFAULT_WAD'])
    path = alternate/os.path.relpath(source, alternate)
    with patch.dict(os.environ, WAD=str(path)), patch('os.open', wraps=os.open) as opened:
        assert ns['audited']() == ns['data']
        assert any(c.args[0] == alternate.name for c in opened.call_args_list)
        for call in opened.call_args_list:
            flags = call.args[1]
            assert flags & os.O_ACCMODE == os.O_RDONLY and flags & os.O_NOFOLLOW

    fake = alternate/'wrong file.wad'
    def cannot_open(path):
        with patch.dict(os.environ, WAD=str(path)):
            try:
                ns['audited']()
            except SystemExit as error:
                message = str(error)
                assert 'Cannot open WAD' in message and 'Set WAD=' in message and '\n' not in message
            else:
                raise AssertionError(f'unexpectedly opened {path}')

    cannot_open(fake)
    for directory in (alternate, '.', '..'):
        cannot_open(directory)

    # No writer. A blocking open must fail the test within a bounded time.
    fifo = alternate/'pipe'
    os.mkfifo(fifo)
    result = subprocess.run([sys.executable, '-ISB', converter, 'balanced'],
                            env=dict(os.environ, WAD=str(fifo)), timeout=3,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    assert result.returncode == 1
    assert len(result.stderr.splitlines()) == 1 and 'Cannot open WAD' in result.stderr
    # Size or digest rejection alone would also reject a zero-length FIFO.
    assert 'not a regular file' in result.stderr and 'Set WAD=' in result.stderr
    print('PASS directory and non-blocking FIFO refusal before size checks')

    # Reject wrong sizes before reading and the exact-size impostor by digest.
    for n in [size-1, size+1, size]:
        with fake.open('wb') as f:
            f.truncate(n)
        reads.clear()
        with patch.dict(os.environ, WAD=str(fake)), patch('os.fdopen', observe):
            refused(ns['audited'])
        assert reads == ([size+1] if n == size else [])
    link = Path(folder)/'link'
    link.symlink_to(fake.absolute())
    cannot_open(link)
    link.unlink()
    link.symlink_to(alternate.absolute())
    cannot_open(link/fake.name)
    link.unlink()
    link.hardlink_to(fake)
    reads.clear()
    with patch.dict(os.environ, WAD=str(fake)), patch('os.fdopen', observe):
        refused(ns['audited'])
    assert not reads
    print('PASS alternate WAD path, missing file diagnostic, symlink and hard link refusal')

for pos in [-1, 1, 2**31]:
    refused(ns['read'], bytes(4), pos, 'I')
for i in [-1, ns['n']]:
    refused(ns['view'], i)
print('PASS bounded reads, size and digest refusal, identical balanced conversions')
