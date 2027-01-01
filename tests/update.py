# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 MM9PDY

"""Use the pinned base's offline cable peer and synthetic whole-sector installer."""
from functools import partial
from hashlib import sha256
import os
from pathlib import Path
import struct
from radio import APP as DEMO
from common import fixture, LOADER
from model import PA13, PD3, boot, ready, cable_tool, until
from images import fake_load
from private_check import app_stage, cycle
from pack import build
from check import PREFIX_SHA256, verify_image
from layout import NRF, guard
from gallery import reference

app = Path("build/app.bin").read_bytes()
synthetic = Path("build/synthetic.bin").read_bytes()
assert app[:0x3000] == DEMO[:0x3000]
assert app[0x3000:] == synthetic[0x3000:]
assert app[:0x3000] != synthetic[:0x3000]
# Both links must display the selected artwork, including after a theme switch.
theme = os.environ.get("THEME", "plain")
if theme == "mm9pdy":
    assert sha256(app[:0x3000]).hexdigest() == PREFIX_SHA256[theme], "radio-proven recovery prefix changed"
waiting = reference(theme, "waiting")
for image in (synthetic, app):
    h = boot(image, chord=True)
    ready(h)
    until(h, lambda: h.gpio.level(0x17), 50_000_000)
    assert struct.pack("<16384H", *h.lcd.frame) == waiting, f"wrong {theme} waiting screen"
print(f"PASS {theme} update screen on synthetic and finished images")

# Ping the finished image with its original loader pin.
cable = cable_tool()
uart = h.uarts[1]
uart.receive(cable.frame(6, b""), 9600)
until(h, lambda: bool(uart.tx))
assert uart.tx == cable.frame(1, b"")
assert not h.int_flash.writes and not h.ext_flash.writes

# Only the test build accepts the generated installer. Start with that game
# installed. Exercise both a reinstall and replacement with a different program.
raw, _, secret, spec = fixture()
current = verify_image(raw, synthetic, build(raw, synthetic, LOADER, secret, spec), secret, spec)
for target, pin in ((app, PA13), (DEMO, PD3)):
    image = build(raw, target, LOADER, secret, spec)
    expected = verify_image(raw, target, image, secret, spec)
    final = cycle(current, secret, image, expected, LOADER, False, partial(app_stage, wiring=(pin,)), fake_load)
    assert guard.layout(final, secret)["parsed"]["app"] == target.ljust(NRF.slot, b"\xff")
print("PASS chord ping, strict PA13 reinstall and PD3 replacement with demo")
