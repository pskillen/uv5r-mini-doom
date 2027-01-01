/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

// Batch software SPI edges between PB5 transitions. The CPU still executes
// every store. Forward chip select, power, backlight and all other MMIO.
#include <stdint.h>
#include "emu.h"

typedef int (*receive_fn)(const uint8_t *, unsigned);
struct bridge {
    emu_mmio_fn original;
    receive_fn receive;
    unsigned port, bits;
    uint8_t bytes[32768];
};

int access_pb(void *ctx, uint32_t addr, uint32_t size, int write, uint64_t *value)
{
    struct bridge *b = ctx;
    if (addr == 0x1e5040 && size == 4 && !write && b->bits) {
        *value = b->port;
        return 0;
    }
    if (addr == 0x1e5040 && size == 4 && write == 1) {
        unsigned old = b->port, v = b->port = *value;
        if (!(old & 32) && !(v & 32) && !((old ^ v) & ~3u)) {
            if ((v & 1) && !(old & 1)) {
                if (b->bits >= sizeof(b->bytes)*8) return 1;
                uint8_t *p = b->bytes + b->bits++/8;
                *p = (*p << 1) | ((v >> 1) & 1);
            }
            return 0;
        }
        if (b->bits) {
            if (b->bits % 8 || b->receive(b->bytes, b->bits/8)) return 1;
            b->bits = 0;
        }
    }
    return b->original(0, addr, size, write, value);
}
