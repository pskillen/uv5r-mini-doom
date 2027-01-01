/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

/* The zone allocator stores addresses in 16-byte paragraphs. */
zone_start = ALIGN(_bss_end, 16);
zone_end = 0x29d00;
ASSERT(zone_start < zone_end, "no RAM left for the game zone")
