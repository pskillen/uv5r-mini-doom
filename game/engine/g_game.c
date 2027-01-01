/* SPDX-License-Identifier: GPL-2.0-or-later */
/* 29 December 2026, MM9PDY: Keep level state and player setup for single-player E1M1. */
/* 1 January 2027, MM9PDY: Added licence metadata. */

/* Emacs style mode select   -*- C++ -*-
 *-----------------------------------------------------------------------------
 *
 *
 *  PrBoom: a Doom port merged with LxDoom and LSDLDoom
 *  based on BOOM, a modified and improved DOOM engine
 *  Copyright (C) 1999 by
 *  id Software, Chi Hoang, Lee Killough, Jim Flynn, Rand Phares, Ty Halderman
 *  Copyright (C) 1999-2004 by
 *  Jess Haas, Nicolas Kalkhof, Colin Phipps, Florian Schulze
 *  Copyright 2005, 2006 by
 *  Florian Schulze, Colin Phipps, Neil Stevens, Andrey Budko
 *  Copyright 2023-2026 by
 *  Frenkel Smeijers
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
 * DESCRIPTION:  none
 *  The original Doom description was none, basically because this file
 *  has everything. This ties up the game logic, linking the menu and
 *  input code to the underlying game by creating & respawning players,
 *  building game tics, calling the underlying thing logic.
 *
 *-----------------------------------------------------------------------------
 */

#include "globdata.h"
#include "p_inter.h"

gamestate_t _g_gamestate = GS_LEVEL;
skill_t _g_gameskill = sk_medium;
int16_t _g_gamemap = 1;
player_t _g_player;
int32_t _g_gametic, _g_basetic;
int32_t _g_totalkills, _g_totallive, _g_totalitems, _g_totalsecret;
wbstartstruct_t _g_wminfo;
boolean _g_respawnmonsters, _g_demoplayback, _g_menuactive;
uint16_t _g_gamma;

void G_PlayerReborn (void)
{
    player_t *p;
    int16_t i;
    int16_t killcount;
    int16_t itemcount;
    int16_t secretcount;

    killcount   = _g_player.killcount;
    itemcount   = _g_player.itemcount;
    secretcount = _g_player.secretcount;

    p = &_g_player;

    int16_t cheats = p->cheats;
    memset (p, 0, sizeof(*p));
    p->cheats = cheats;

    _g_player.killcount = killcount;
    _g_player.itemcount = itemcount;
    _g_player.secretcount = secretcount;

    p->usedown = p->attackdown = true;  // don't do anything immediately
    p->playerstate = PST_LIVE;
    p->health = initial_health;  // Ty 03/12/98 - use dehacked values
    p->readyweapon = p->pendingweapon = wp_pistol;
    p->weaponowned[wp_fist] = true;
    p->weaponowned[wp_pistol] = true;
    p->ammo[am_clip] = initial_bullets; // Ty 03/12/98 - use dehacked values

    for (i=0 ; i<NUMAMMO ; i++)
        p->maxammo[i] = maxammo[i];
}
