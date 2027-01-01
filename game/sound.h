/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

/* Mono producer and device boundary. GPL-2.0-or-later. */
#ifndef MINI_SOUND_H
#define MINI_SOUND_H
#include <stdint.h>

#ifndef SOUND_RATE
#define SOUND_RATE 11025
#endif
#if SOUND_RATE != 11025 && SOUND_RATE != 22050 && SOUND_RATE != 44100 && SOUND_RATE != 48000
#error Unsupported output rate
#endif
enum { SOUND_RING = (SOUND_RATE + 7) / 8 };  // 125 ms, measured in mono samples

void sound_fill(int16_t *out, unsigned n);
void sound_poll(void);
void sound_suspend(void);
void sound_resume(void);
extern unsigned sound_volume;

// Device owns a contiguous SOUND_RING-sample buffer. The producer publishes
// completed writes via produced (modulo 2^32). Return total writable samples.
// A stopped device offers the entire ring, or zero when there is no device.
unsigned sound_output_free(unsigned produced);
int16_t *sound_output_position(unsigned index);
void sound_output_start(void);  // full ring, begin at index zero
void sound_output_stop(void);   // synchronous mute, discard and reset counters
#endif
