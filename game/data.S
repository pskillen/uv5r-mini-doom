/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

.section .rodata.assets,"a"
.balign 4
.global assets
assets:
.incbin PRIVATE_DATA
.global assets_end
assets_end:

// Align the end of initialised data before the base places .bss.
.section .data,"aw"
.balign 4
