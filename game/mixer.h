/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

#ifndef MINI_MIXER_H
#define MINI_MIXER_H
#include <stdint.h>

void mix_reset(void);
void mix_listener(int32_t x, int32_t y);
void mix_start(const void *origin, const int32_t *x, const int32_t *y,
               unsigned id, unsigned pickup);
void mix_stop(const void *origin);
#endif
