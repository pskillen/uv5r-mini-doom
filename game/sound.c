/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

/* Bind the retained Doom64KB sound calls to the mono producer. GPL-2.0-or-later. */
#include "globdata.h"
#include "mixer.h"
#include "sound.h"
#include "speaker.h"
#include <mini.h>

static boolean enabled, running;
static unsigned index_in_ring, produced;

static void discard(void)
{
    if (running) sound_output_stop();
    running = false;
    index_in_ring = produced = 0;
    mix_reset();
}

void sound_suspend(void)
{
    enabled = false;
    discard();
}

void sound_resume(void)
{
    enabled = sound_volume != 0;
    // Position the listener before the first post-menu or level tic.
    S_UpdateSounds();
}

void sound_poll(void)
{
    static boolean off;
    // The base debounces the switch for 50 ms before cutting power.
    // Mute on the first indication and re-prime if contact returns.
    if (mini_off()) {
        if (!off) {
            speaker_shutdown();
            discard();
            S_UpdateSounds();  // Tics can still run during debounce.
            off = true;
        }
        return;
    }
    if (off) {
        unsigned saved = sound_volume;
        speaker_init();
        sound_volume = saved;
        S_UpdateSounds();
        off = false;
    }
    speaker_poll();
    if (!enabled) return;
    unsigned free = sound_output_free(produced);
    if (!free) return;
    while (free) {
        unsigned span = SOUND_RING - index_in_ring;
        if (span > free) span = free;
        sound_fill(sound_output_position(index_in_ring), span);
        produced += span;
        index_in_ring += span;
        if (index_in_ring == SOUND_RING) index_in_ring = 0;
        free -= span;
    }
    if (!running) {
        sound_output_start();
        running = true;
    }
    speaker_publish(produced);
}

void S_Start(void) { sound_suspend(); }

void S_UpdateSounds(void)
{
    if (enabled) mix_listener(_g_player.mo->x, _g_player.mo->y);
}

void S_StartSound(mobj_t *p, sfxenum_t id)
{
    if (!enabled) return;
    mix_start(p, p ? &p->x : NULL, p ? &p->y : NULL, id & ~PICKUP_SOUND, id & PICKUP_SOUND);
}

void S_StartSound2(degenmobj_t *p, sfxenum_t id)
{
    if (enabled) mix_start(p, &p->x, &p->y, id, 0);
}

void S_StopSound(void *p)
{
    if (enabled) mix_stop(p);
}
