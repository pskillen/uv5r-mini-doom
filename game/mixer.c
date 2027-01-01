/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

/* Four mono channels for the Mini. GPL-2.0-or-later. */
#include "sound.h"
#include "mixer.h"
#include "sounds.h"

extern const uint32_t assets[];
unsigned sound_volume = 2;

typedef struct {
    uint32_t offset;
    uint16_t length;
    uint8_t priority, reserved;
} effect_t;

typedef struct {
    const void *origin;
    const int32_t *x, *y;
    const uint8_t *codes;
    unsigned pickup, priority, length, cursor, row, gain;
    int predictor, last, tail;
    unsigned fade;
} voice_t;

#if defined(__PI32V2__)
_Static_assert(sizeof(voice_t) == 56 && __builtin_offsetof(voice_t, length) == 24,
               "four-voice emulator observation layout");
#endif
static voice_t voices[4];
static int listener_x, listener_y;
static unsigned phase;
static int16_t held;

static const int32_t *bank(void)
{
    return (const int32_t *)((const uint8_t *)assets + assets[0]);
}

void mix_reset(void)
{
    for (unsigned i = 0; i < 4; ++i) voices[i] = (voice_t){0};
    listener_x = listener_y = held = 0;
    phase = 11024;  // output i holds source floor(i * 11025 / SOUND_RATE)
}

// Doom's approximate distance in map units. Attenuate from 160 to 1200.
// The division is once per channel per tic, outside the decoder.
static unsigned gain(const int32_t *x, const int32_t *y)
{
    unsigned level = sound_volume ? 255 : 0;  // The output sets loudness.
    if (!x) return level;
    int dx = __builtin_abs((*x >> 16) - listener_x);
    int dy = __builtin_abs((*y >> 16) - listener_y);
    int d = dx + dy - ((dx < dy ? dx : dy) >> 1);
    if (d <= 160) return level;
    return d >= 1200 ? 0 : level * (1200 - d) / 1040;
}

// Detach before the engine can free the origin. Ramp its last contribution
// to zero over 32 source samples, including when the slot is reused.
static void release(voice_t *v)
{
    v->length = 0;
    v->tail = v->last;
    v->fade = v->tail ? 32 : 0;
}

void mix_stop(const void *origin)
{
    for (voice_t *v = voices; v < voices+4; ++v)
        if (v->length && v->origin == origin) release(v);
}

void mix_listener(int32_t x, int32_t y)
{
    listener_x = x >> 16;
    listener_y = y >> 16;
    for (voice_t *v = voices; v < voices+4; ++v)
        if (v->length && !(v->gain = gain(v->x, v->y))) release(v);
}

void mix_start(const void *origin, const int32_t *x, const int32_t *y,
               unsigned id, unsigned pickup)
{
    if (!sound_volume || id >= NUMSFX) return;
    const effect_t *effects = (const effect_t *)(bank() + 89*16);
    const effect_t *e = effects + id;
    unsigned level = gain(x,y);
    if (!e->length || !level) return;

    // Same origin first (pickups are a separate class), then a free
    // channel, then the first channel of equal or lower importance.
    voice_t *same = 0, *empty = 0, *steal = 0;
    for (voice_t *v = voices; v < voices+4; ++v) {
        if (!v->length) {
            if (!empty) empty = v;
        } else if (origin && v->origin == origin && v->pickup == pickup)
            same = v;
        else if (!steal && v->priority >= e->priority)
            steal = v;
    }
    voice_t *v = same ? same : empty ? empty : steal;
    if (!v) return;
    int last = v->last;
    *v = (voice_t){ .origin=origin, .x=x, .y=y, .pickup=pickup, .gain=level,
        .codes=(const uint8_t *)bank()+e->offset, .priority=e->priority,
        .length=e->length, .last=last, .tail=last, .fade=last ? 32 : 0 };
}

static inline int clamp(int sample)
{
    return sample < -32768 ? -32768 : sample > 32767 ? 32767 : sample;
}

// Accumulate a block at the source rate. Each IMA transition packs a
// signed predictor delta over an 11-bit next-row offset.
static void accumulate(voice_t *v, int *sum, unsigned count)
{
    unsigned cursor = v->cursor, row = v->row;
    int value = v->predictor;
    unsigned n = v->length ? v->length - cursor : 0;
    if (n > count) n = count;
    const int32_t *table = bank();
    for (unsigned i = 0; i < n; ++i, ++cursor) {
        unsigned code = (v->codes[cursor >> 1] >> ((cursor & 1)*4)) & 15;
        int entry = table[row + code];
        row = entry & 2047;
        value = clamp(value + (entry >> 11));
        sum[i] += value * (int)v->gain;
    }
    v->predictor = value;
    v->row = row;
    v->cursor = cursor;
    if (cursor == v->length) v->length = 0;
    v->last = v->length ? value * (int)v->gain : 0;
    for (unsigned i = 0; i < count && v->fade; ++i) {
        int tail = (v->tail * (int)--v->fade) >> 5;
        sum[i] += tail;
        if (i+1 == count) v->last += tail;
    }
}

void sound_fill(int16_t *out, unsigned n)
{
    // A zero-order hold with exact rational phase. Upsampling never
    // decodes a source sample twice, even across calls or a ring wrap.
    while (n) {
#if SOUND_RATE != 11025
        while (phase >= 11025 && n) {
            *out++ = held;
            phase -= 11025;
            --n;
        }
        if (!n) break;
        unsigned count = 0, end = phase;
        unsigned target = (n < 320 ? n : 320) * 11025;
        while (count < 64 && end < target) {
            end += SOUND_RATE;
            ++count;
        }
#else
        unsigned count = n < 64 ? n : 64;
#endif
        int sum[64] = {0};
        for (voice_t *v = voices; v < voices+4; ++v)
            if (v->length || v->fade) accumulate(v, sum, count);
        for (unsigned i = 0; i < count; ++i) {
            int sample = clamp(sum[i] >> 8);
#if SOUND_RATE != 11025
            held = sample;
            phase += SOUND_RATE;
            while (phase >= 11025 && n) {
                *out++ = held;
                phase -= 11025;
                --n;
            }
#else
            *out++ = sample;
            --n;
#endif
        }
    }
}
