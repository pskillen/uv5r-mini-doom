/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

/* UV-5R Mini game loop. GPL-2.0-or-later. */
#include "mini.h"
#include "game.h"
#include "internal.h"
#include "sound.h"
#include "speaker.h"
#include <stddef.h>

#define SPI 0x1e1d00
// Register bit 15 selects the port R bank. R1 is D/C, R0 is the LED.
enum { R_OUT = 0x8099, LCD_DC = BIT(1) };
static uint16_t line[MINI_WIDTH] __attribute__((aligned(4)));
static unsigned current, pressed;

int memcmp(const void *a, const void *b, size_t n)
{
    const byte *x = a, *y = b;
    for (size_t i = 0; i < n; ++i)
        if (x[i] != y[i]) return x[i] - y[i];
    return 0;
}

static void sample(void)
{
    static unsigned settling, confirmed, released[KEY_COUNT];
    sound_poll();
    mini_poll();
    unsigned keys = mini_keys();
    // Observe release at the start, halfway through 5 ms, and at the end.
    // One late scan may confirm only one stage. Never restart on a gap.
    unsigned up = current & ~keys;
    if (up || settling) {
        unsigned now = mini_ticks();
        settling |= up;
        for (unsigned bits = settling & ~keys; bits; bits &= bits - 1) {
            unsigned key = __builtin_ctz(bits);
            if (up & BIT(key)) released[key] = now;
            else if (confirmed & BIT(key)) {
                if (now - released[key] >= MS(5)) settling &= ~BIT(key);
            } else if (now - released[key] >= (MS(5) + 1) / 2) {
                confirmed |= BIT(key);
            }
        }
    }
    // Suppress a premature return before cancelling its release timer.
    pressed |= keys & ~current & ~settling;
    settling &= ~keys;
    confirmed &= settling;
    current = keys;
}

// Use the address of the diagnostic string as the reason, readable in the ELF.
// Four bytes top to bottom, high bit left. White = 1, black = 0.
_Noreturn void I_Error(const char *reason, ...)
{
    speaker_shutdown();
    sound_suspend();
    unsigned code = (uintptr_t)reason;
    for (unsigned y = 0; y < 128; ++y) {
        for (unsigned x = 0; x < 128; ++x) {
            unsigned bit = 31 - (y/32*8 + x/16);
            line[x] = x%16 >= 3 && x%16 < 13 && y%32 >= 11 && y%32 < 21
                ? ((code >> bit & 1) ? 0xffff : 0) : 0xf800;
        }
        mini_draw(0, y, 128, 1, line);
        mini_poll();
    }
    mini_light(true);
    for (;;) mini_poll();
}

// Same PB1 data and PB0 rising edge as the base. Hold the other pins fixed
// and unroll the shifter so the fallback fits in a game frame.
static inline void shift(unsigned pins, unsigned b)
{
#pragma clang loop unroll(full)
    for (int i = 7; i >= 0; --i) {
        unsigned v = pins | ((b >> i & 1) << 1);
        OUT(PB) = v;
        OUT(PB) = v | 1;
        OUT(PB) = v;
    }
}

static bool sent(void)
{
    unsigned start = mini_ticks();
    for (unsigned i = 0; i < 1024; ++i) {
        if (REG(SPI) & BIT(15)) return true;
        if (mini_ticks() - start >= MINI_HZ/1000) break;
        for (volatile unsigned delay = 0; delay < 210; ++delay) {}
    }
    OUT(PB) |= BIT(5);
    lcd_select_gpio(true);
    return false;
}

static bool present(void)
{
    // mini_lcd left a full-screen window. Restart it on every frame and
    // after a stalled transfer. Keep the palette in wire byte order.
    bool gpio = lcd_gpio();
    if (!p33(0x40, R_OUT, 0xff ^ LCD_DC)) I_Error("command");
    OUT(PB) &= ~BIT(5);
    unsigned pins = OUT(PB) & ~3u;
    if (gpio) shift(pins, 0x2c);
    else {
        REG(SPI) = 0x40b9;
        REG(SPI+8) = 0x2c;
        if (!sent()) return false;
    }
    OUT(PB) |= BIT(5);
    if (!p33(0x20, R_OUT, LCD_DC)) I_Error("data");
    OUT(PB) &= ~BIT(5);
    for (unsigned y = 0; y < 128; ++y) {
        for (unsigned x = 0; x < 128; ++x)
            line[x] = palette565[screen[128*y+x]];
        if (gpio) {
            const byte *bytes = (const byte *)line;
            for (unsigned i = 0; i < sizeof line; ++i) shift(pins, bytes[i]);
        } else {
            REG(SPI) = 0x40b9;
            REG(SPI+12) = (uintptr_t)line;
            __asm__ volatile("csync" ::: "memory");
            REG(SPI+16) = sizeof line;
            if (!sent()) return false;
        }
        if ((y & 7) == 7) {
            sample();
            // A poll can switch PB8. Never replay an old amplifier state.
            if (gpio) pins = OUT(PB) & ~3u;
        }
    }
    OUT(PB) |= BIT(5);
    return true;
}

void program(void)
{
    if (!mini_lcd()) I_Error("LCD");
    speaker_init();
    start_level();
    unsigned last = mini_ticks(), credit = 2 * MINI_HZ;
    for (;;) {
        // Units of 1/35 timer tick. Carry the fractional tic across frames.
        do {
            sample();
            unsigned now = mini_ticks(), elapsed = now - last;
            last = now;
            if (elapsed > MINI_HZ) elapsed = MINI_HZ;
            credit += elapsed * 35;
            // Space idle scans without relying on CPU speed for pacing.
            if (credit < 2 * MINI_HZ)
                for (volatile unsigned delay = 0; delay < 4000; ++delay) {}
        } while (credit < 2 * MINI_HZ);
        unsigned tics = credit / MINI_HZ;
        credit %= MINI_HZ;
        if (tics > 6) tics = 6;
        for (unsigned i = 0; i < tics; ++i) {
            play(current | pressed, pressed);
            pressed = 0;
            sample();
        }
        render();
        sample();
        if (!present()) present();  // retry on GPIO from the first pixel
        mini_light(true);
    }
}
