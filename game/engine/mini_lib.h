/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

#ifndef MINI_LIB_H
#define MINI_LIB_H
#include <stddef.h>
void *memcpy(void *, const void *, size_t);
void *memset(void *, int, size_t);
void *memchr(const void *, int, size_t);
int memcmp(const void *, const void *, size_t);
#define abs(x) __builtin_abs(x)
#define labs(x) __builtin_labs(x)
#endif
