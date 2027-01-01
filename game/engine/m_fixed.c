/* SPDX-License-Identifier: GPL-2.0-or-later */
/* 29 December 2026, MM9PDY: Replace reciprocal tables with integer division and shifts. */
/* 1 January 2027, MM9PDY: Added licence metadata. */

/*-----------------------------------------------------------------------------
 *
 *
 *  Copyright (C) 2026 Frenkel Smeijers
 *
 *  This program is free software; you can redistribute it and/or
 *  modify it under the terms of the GNU General Public License
 *  as published by the Free Software Foundation; either version 2
 *  of the License, or (at your option) any later version.
 *
 *  This program is distributed in the hope that it will be useful,
 *  but WITHOUT ANY WARRANTY; without even the implied warranty of
 *  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 *  GNU General Public License for more details.
 *
 *  You should have received a copy of the GNU General Public License
 *  along with this program; if not, write to the Free Software
 *  Foundation, Inc., 59 Temple Place - Suite 330, Boston, MA
 *  02111-1307, USA.
 *
 * DESCRIPTION:
 *      Calculate 0xffffffffu / v
 *
 *-----------------------------------------------------------------------------*/

#include "m_fixed.h"


// Mini has integer division. Avoid a 256 KiB reciprocal lookup table.
fixed_t FixedReciprocalSmall(uint16_t v) { return v ? UINT32_MAX / v : 0; }

uint16_t FixedReciprocalBig(fixed_t v)
{
    // The original table discards low denominator bits before the lookup.
    uint32_t n = v;
    unsigned shift = n > UINT16_MAX ? 16 - __builtin_clz(n) : 0;
    return (uint32_t)FixedReciprocalSmall(n >> shift) >> shift;
}

fixed_t FixedReciprocal(fixed_t v)
{
    return (uint32_t)v <= UINT16_MAX ? FixedReciprocalSmall(v) : FixedReciprocalBig(v);
}
