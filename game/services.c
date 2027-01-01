/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

/* Defaults for outputs with no power sequencing or asynchronous DMA. */
#include "speaker.h"
__attribute__((weak)) void speaker_init(void) {}
__attribute__((weak)) void speaker_poll(void) {}
__attribute__((weak)) void speaker_publish(unsigned produced) {}
__attribute__((weak)) void speaker_shutdown(void) {}
__attribute__((weak)) const char *speaker_error(unsigned *rate) { return 0; }
