/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

/* Optional hardware services. The RAM consumer supplies only sound.h. */
#ifndef MINI_SPEAKER_H
#define MINI_SPEAKER_H
void speaker_init(void);
void speaker_poll(void);
void speaker_publish(unsigned produced);
void speaker_shutdown(void);
const char *speaker_error(unsigned *rate);
#endif
