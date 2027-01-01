/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

/* Emulator-only consumer. Time passes during both rendering and mixing. */
#include <mini.h>
#include "sound.h"
#include "mixer.h"
#include "sounds.h"

int16_t audio_ring[SOUND_RING];
volatile unsigned audio_active, audio_stops, audio_underruns, audio_load;
static unsigned previous, fraction, consumed, renewal;

unsigned sound_output_free(unsigned produced)
{
    if (!audio_active) return SOUND_RING;
    unsigned now = mini_ticks();
    unsigned elapsed = fraction + (now - previous) * (SOUND_RATE / 75);
    previous = now;
    consumed += elapsed / (MINI_HZ / 75);
    fraction = elapsed % (MINI_HZ / 75);
    if (produced - consumed > SOUND_RING) {
        ++audio_underruns;
        return 0;
    }
    // Four distinct, high-priority, co-located sources throughout a route.
    if (audio_load && consumed >= renewal) {
        for (unsigned i = 0; i < 4; ++i)
            mix_start(audio_ring+i, 0, 0, sfx_barexp, 0);
        renewal += SOUND_RATE;
    }
    return SOUND_RING - (produced - consumed);
}

int16_t *sound_output_position(unsigned index) { return audio_ring + index; }

void sound_output_start(void)
{
    consumed = fraction = renewal = 0;
    previous = mini_ticks();
    audio_active = 1;
}

void sound_output_stop(void)
{
    audio_active = 0;
    ++audio_stops;
    for (unsigned i = 0; i < SOUND_RING; ++i) audio_ring[i] = 0;
}
