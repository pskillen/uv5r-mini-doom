/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

#ifndef GAME_MINI_H
#define GAME_MINI_H
#include <stdint.h>
extern uint8_t screen[128*128];
extern const uint16_t *palette565;
extern volatile int32_t observation[16];
void start_level(void);
void play(unsigned keys, unsigned down);
void render(void);
#endif
