/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

/* Exercise the target compiler's actual decoder without a host ABI shim. */
#include "sound.h"
#include "mixer.h"

volatile unsigned request[5];
static int32_t x[8], y[8];
int16_t samples[1024];

__attribute__((noinline)) void next_request(void) { __asm__ volatile("" ::: "memory"); }

void program(void)
{
    for (;;) {
        next_request();
        unsigned origin = request[1];
        switch (request[0]) {
        case 0: mix_reset(); sound_volume = request[1]; break;
        case 1:
            x[origin] = request[3] << 16;
            y[origin] = request[4] << 16;
            mix_start(x+origin, x+origin, y+origin, request[2] & 32767, request[2] >> 15);
            break;
        case 2: mix_stop(x+origin); break;
        case 3: sound_fill(samples, request[1]); break;
        case 4: mix_listener(request[1] << 16, request[2] << 16); break;
        }
    }
}
