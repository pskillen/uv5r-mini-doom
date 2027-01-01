/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

/* Mini platform for Doom64KB. GPL-2.0-or-later. */
#include "globdata.h"
#include "d_items.h"
#include "i_system.h"
#include "i_video.h"
#include "m_random.h"
#include "p_setup.h"
#include "p_pspr.h"
#include "game.h"
#include "mini.h"
#include "sound.h"
#include "speaker.h"

extern const uint32_t assets[];
extern uint8_t zone_start[], zone_end[];
extern uint32_t zone_low;
uint8_t screen[128*128] __attribute__((aligned(4)));
const uint16_t *palette565;
// Keep the emulator's inspection offsets tied to the actual PI32v2 ABI.
#if defined(__PI32V2__)
_Static_assert(offsetof(player_t, weaponowned) == 80 && offsetof(player_t, ammo) == 98,
               "inventory fixture layout");
_Static_assert(sizeof(sector_t) == 56 && offsetof(sector_t, ceilingheight) == 4 &&
               offsetof(sector_t, ceilingdata) == 28, "sector observation layout");
#endif
volatile int32_t observation[16];
static unsigned finished;

// Row 0 brightness, row 1 contrast, row 2 restart. Settings last until power-off.
// Masks of the base's keys, as the game uses them.
enum {
    FORWARD_KEYS = 1<<UP | 1<<TWO, BACK_KEYS = 1<<DOWN | 1<<EIGHT,
    TURN_LEFT = 1<<FOUR, TURN_RIGHT = 1<<SIX, STRAFE_LEFT = 1<<ONE, STRAFE_RIGHT = 1<<THREE,
    USE_KEY = 1<<FIVE, FIRE_KEY = 1<<PTT_A, MENU_KEY = 1<<MENU, CLOSE_KEY = 1<<EXIT_KEY,
    FIST_KEYS = 1<<SEVEN | 1<<STAR, PISTOL_KEY = 1<<ZERO, SHOTGUN_KEYS = 1<<NINE | 1<<HASH,
    OPEN_TICS = 21, SHOT_TICS = 10
};
static byte menu, row, held;
static int8_t tone[2];
static uint16_t shades[256];

void *memchr(const void *p, int c, size_t n)
{
    const byte *s = p;
    while (n--) {
        if (*s == (byte)c) return (void *)s;
        ++s;
    }
    return NULL;
}

uint8_t *I_ZoneBase(uint32_t *size)
{
    *size = (uintptr_t)zone_end - (uintptr_t)zone_start;
    return zone_start;
}

void G_ExitLevel(void) { finished = 1; }
void G_SecretExitLevel(void) { G_ExitLevel(); }

// Geometry is laid out in the engine's native little-endian map structures.
// Only fixed-record arrays with four-byte-aligned lengths use the size query.
const void *W_GetLumpByNum(int16_t n) { return (const byte *)assets + assets[n]; }
const void *W_GetMapLumpByNum(int16_t n) { return W_GetLumpByNum(n); }
uint16_t W_MapLumpLength(int16_t n) { return assets[n+1] - assets[n]; }
const texture_t *R_GetTexture(int16_t n) { return (const texture_t *)W_GetLumpByNum(12) + n; }
int16_t R_CheckTextureNumForName(const char *name)
{
    // Only sky and the exit switch pair are looked up at startup.
    if (name[0] == '-') return 0;
    if (name[0] == 'S' && name[1] == 'K') return 1;
    if (name[0] == 'S' && name[1] == 'W' && (name[2] == '1' || name[2] == '2'))
        return name[2] - '0' + 1;
    I_Error("texture");
}
void R_InitSprites(void) {}
const spriteframe_t *MiniFrame(unsigned sprite, unsigned frame)
{
    const byte *ids = W_GetLumpByNum(14);
    if (sprite >= NUMSPRITES || frame >= MAX_SPRITE_FRAMES ||
        !ids[sprite * MAX_SPRITE_FRAMES + frame])
        I_Error("sprite", sprite, frame);
    return (const spriteframe_t *)W_GetLumpByNum(15) + ids[sprite * MAX_SPRITE_FRAMES + frame];
}

void MiniWall(draw_column_vars_t *dc, const patch_t *p, unsigned x)
{
    // Header, 16 palette bytes, then one 16-bit offset per two columns.
    dc->palette = (const byte *)p + 8;
    dc->samples = p->height / 2;
    dc->source = (const byte *)p + p->columnofs[8 + (x >> 1)];
}

static unsigned nibble(const draw_column_vars_t *dc, unsigned y)
{
    return (dc->source[y >> 1] >> ((y & 1)*4)) & 15;
}

// Expand a transparent wall strip into the same half-density runs as a sprite.
// At most 64 samples and 32 runs of two header bytes each, plus terminator.
void MiniPosts(const draw_column_vars_t *dc, byte *out)
{
    unsigned y = 0;
    while (y < dc->samples) {
        if (!nibble(dc,y)) { ++y; continue; }
        unsigned first = y;
        *out++ = 2*y;
        byte *length = out++;
        do {
            *out++ = dc->palette[nibble(dc,y)];
        } while (++y < dc->samples && nibble(dc,y));
        *length = 2*(y-first);
    }
    *out = 255;
}

static void column(const draw_column_vars_t *dc, int flat, int wall)
{
    if (dc->yh < dc->yl) return;
    if (dc->yl < 0 || dc->yh >= VIEWWINDOWHEIGHT || (unsigned)dc->x >= VIEWWINDOWWIDTH)
        I_Error("column");
    uint16_t step = flat >= 0 ? 0 : dc->fracstep;
    uint16_t frac = flat >= 0 ? 0 : (dc->texturemid >> 7) + (dc->yl - VIEWWINDOWHEIGHT/2)*step;
    byte *d = screen + 128*dc->yl + dc->x;
    for (int y = dc->yl; y <= dc->yh; y++, d += 128, frac += step) {
        unsigned i = frac >> 10;
        if (flat >= 0) *d = flat;
        else if (wall) *d = dc->colormap[dc->palette[nibble(dc, i % dc->samples)]];
        else *d = dc->colormap[dc->source[i < dc->samples ? i : 0]];
    }
}

void R_DrawColumnSprite(const draw_column_vars_t *dc) { column(dc,-1,0); }
void R_DrawColumnWall(const draw_column_vars_t *dc) { column(dc,-1,1); }
void R_DrawColumnFlat(byte c, const draw_column_vars_t *dc) { column(dc,c,0); }
void R_DrawFuzzColumn(const draw_column_vars_t *dc) { column(dc,0,0); }

// Both settings at zero leave the converted colour unchanged.
static int shade(int v, int max)
{
    v += tone[0] * v * (max - v) / (max * 4);
    v += tone[1] * (2*v - max) / 24;
    return v < 0 ? 0 : v > max ? max : v;
}

static void set_palette(void)
{
    const uint16_t *source = W_GetLumpByNum(10);
    for (unsigned i = 0; i < 256; ++i) {
        unsigned c = (uint16_t)(source[i] << 8 | source[i] >> 8);
        c = shade(c >> 11, 31) << 11 | shade(c >> 5 & 63, 63) << 5 | shade(c & 31, 31);
        shades[i] = c << 8 | c >> 8;
    }
    palette565 = shades;
}

// The level is paused. Act once per press.
static void choose(unsigned down)
{
    int volume = (int)sound_volume + !!(down & STRAFE_RIGHT) - !!(down & STRAFE_LEFT);
    if (volume >= 0 && volume <= 5) sound_volume = volume;
    if (down & (MENU_KEY | CLOSE_KEY)) {
        menu = 0;
        if (_g_player.playerstate == PST_LIVE) sound_resume();
    }
    if (down & FORWARD_KEYS) row = row ? row - 1 : 2;
    if (down & BACK_KEYS) row = row < 2 ? row + 1 : 0;
    int step = !!(down & TURN_RIGHT) - !!(down & TURN_LEFT);
    if (row < 2) {
        if (step && tone[row] + step >= -4 && tone[row] + step <= 4) {
            tone[row] += step;
            set_palette();
        }
    } else if (down & USE_KEY) {
        menu = 0;
        _g_player.playerstate = PST_REBORN;
    }
}

void start_level(void)
{
    Z_Init();
    set_palette();
    textureheight = W_GetLumpByNum(13);
    R_InitSky();
    R_InitColormaps();
    P_Init();
    M_ClearRandom();
    _g_player.playerstate = PST_REBORN;
    P_SetupLevel(1);
    sound_resume();
}

// One native tic per call. Map matrix bits directly to the engine's command.
void play(unsigned keys, unsigned down)
{
    // Leave the score visible until Use is released and pressed again.
    if (finished) {
        if (!(keys & USE_KEY)) finished = 2;
        if (finished != 2 || !(down & USE_KEY)) return;
        finished = 0;
        _g_player.playerstate = PST_REBORN;
    }
    if (menu) {
        choose(down);
        // The press that closes the menu neither fires nor opens it again.
        held = OPEN_TICS;
        return;
    }
    // A tap of Menu fires once. Holding it opens the menu.
    if (down & MENU_KEY) held = 0;
    if ((keys & MENU_KEY) && held < OPEN_TICS && ++held == OPEN_TICS) {
        sound_suspend();
        menu = 1;
        row = 0;
        return;
    }
    if (_g_player.playerstate == PST_REBORN) {
        M_ClearRandom();
        P_SetupLevel(1);
        sound_resume();
    }
    ticcmd_t cmd = {0};
    if (keys & FORWARD_KEYS) cmd.forwardmove += 50;
    if (keys & BACK_KEYS) cmd.forwardmove -= 50;
    if (keys & TURN_LEFT) cmd.angleturn += 1024;
    if (keys & TURN_RIGHT) cmd.angleturn -= 1024;
    if (keys & STRAFE_LEFT) cmd.sidemove -= 40;
    if (keys & STRAFE_RIGHT) cmd.sidemove += 40;
    if (down & USE_KEY) cmd.buttons |= BT_USE;
    if ((keys & FIRE_KEY) || ((keys & MENU_KEY) && held <= SHOT_TICS)) cmd.buttons |= BT_ATTACK;
    weapontype_t weapon = wp_nochange;
    if (keys & FIST_KEYS) weapon = wp_fist;
    else if (keys & PISTOL_KEY) weapon = wp_pistol;
    else if (keys & SHOTGUN_KEYS) weapon = wp_shotgun;
    else if (_g_player.attackdown && !P_CheckAmmo(&_g_player))
        weapon = P_SwitchWeapon(&_g_player);
    if (weapon != wp_nochange)
        cmd.buttons |= BT_CHANGE | (weapon << BT_WEAPONSHIFT);
    _g_player.cmd = cmd;
    ++_g_gametic;
    P_Ticker();
    if (finished || _g_player.playerstate != PST_LIVE) sound_suspend();
    else S_UpdateSounds();
}

static void overlay(const byte *src, int x, int y, int w, int h)
{
    for (int j = 0; j < h; ++j)
        for (int i = 0; i < w; ++i, ++src)
            if (*src != 255) screen[(y+j)*128+x+i] = *src;
}

static void counter(const byte *digits, int end, unsigned value, int y)
{
    value = MIN(value, 999);
    do {
        end -= 7;
        overlay(digits + (value%10)*56, end, y, 7, 8);
    } while ((value /= 10));
}

static void status(void)
{
    const byte *bar = W_GetLumpByNum(16);
    const byte *digits = bar + 128*16;
    memcpy(screen + 128*112, bar, 128*16);
    unsigned health = MAX(0, _g_player.health);
    unsigned face = health ? (100-MIN(100,health))/20 : 5;
    overlay(digits + 11*56 + face*225, 56, 112, 15, 15);
    ammotype_t ammo = weaponinfo[_g_player.readyweapon].ammo;
    if (ammo < NUMAMMO) counter(digits, 23, _g_player.ammo[ammo], 114);
    counter(digits, 47, health, 114);
    overlay(digits + 10*56, 47, 114, 7, 8);
    counter(digits, 107, _g_player.armorpoints, 114);
    overlay(digits + 10*56, 107, 114, 7, 8);
}

// A to V drawn for this project. Six-pixel caps sit on the bottom of the
// 5x7 grid. Short slab serifs, peaked A, stepped D and offset cuts on O and Q.
// One byte per column, top pixel in bit 0.
static const byte letters[][5] = {
    {0x78,0x14,0x12,0x14,0x78},  // A
    {0x7e,0x4a,0x4a,0x4a,0x36},  // B
    {0x3c,0x42,0x42,0x42,0x46},  // C
    {0x7e,0x42,0x42,0x44,0x38},  // D
    {0x7e,0x4a,0x4a,0x42,0x62},  // E
    {0x7e,0x4a,0x0a,0x02,0x06},  // F
    {0x3c,0x42,0x52,0x52,0x72},  // G
    {0x7e,0x10,0x10,0x10,0x7e},  // H
    {0x42,0x42,0x7e,0x42,0x42},  // I
    {0x30,0x40,0x42,0x3e,0x02},  // J
    {0x7e,0x08,0x14,0x62,0x42},  // K
    {0x7e,0x42,0x40,0x40,0x60},  // L
    {0x7e,0x44,0x18,0x44,0x7e},  // M
    {0x7e,0x0c,0x18,0x30,0x7e},  // N
    {0x7c,0x42,0x42,0x42,0x3e},  // O
    {0x7e,0x52,0x12,0x12,0x0c},  // P
    {0x7c,0x42,0x52,0x22,0x5e},  // Q
    {0x7e,0x0a,0x1a,0x6a,0x44},  // R
    {0x64,0x4a,0x4a,0x4a,0x32},  // S
    {0x06,0x42,0x7e,0x42,0x06},  // T
    {0x3e,0x42,0x40,0x40,0x3e},  // U
    {0x0e,0x30,0x40,0x30,0x0e},  // V
};

static void label(const char *s, int x, int y)
{
    for (; *s; ++s, x += 7) {
        if (*s == ' ') continue;
        for (unsigned i = 0; i < 35; ++i)
            if (letters[*s-'A'][i % 5] >> i / 5 & 1) screen[(y + i/5)*128 + x + i%5] = 4;
    }
}

static void score(void)
{
    const byte *digits = (const byte *)W_GetLumpByNum(16) + 128*16;
    memset(screen, 0, sizeof screen);
    label("LEVEL COMPLETE", 15, 9);
    label("KILLS", 12, 30);
    counter(digits, 116, _g_player.killcount, 30);
    label("ITEMS", 12, 46);
    counter(digits, 116, _g_player.itemcount, 46);
    label("SECRETS", 12, 62);
    counter(digits, 116, _g_player.secretcount, 62);
    label("TIME", 12, 78);
    unsigned seconds = _g_leveltime / 35;
    counter(digits, 81, seconds / 60, 78);
    label("M", 82, 78);
    counter(digits, 108, seconds % 60, 78);
    label("S", 109, 78);
    label("USE TO RESTART", 15, 108);
}

static void options(void)
{
    const byte *digits = (const byte *)W_GetLumpByNum(16) + 128*16;
    memset(screen + 128*4, 0, 128*84);
    label("BRIGHTNESS", 18, 10);
    counter(digits, 112, tone[0] + 5, 10);
    label("CONTRAST", 18, 26);
    counter(digits, 112, tone[1] + 5, 26);
    label("RESTART LEVEL", 18, 42);
    label("SOUND", 18, 58);
    unsigned rate;
    const char *error = speaker_error(&rate);
    if (error) {
        label(error, 56, 58);
        int end = 123;
        do {
            end -= 7;
            overlay(digits + (rate%10)*56, end, 58, 7, 8);
        } while ((rate /= 10) && end > 89);
    } else {
        counter(digits, 64, 1, 58);
        counter(digits, 84, 3, 58);
        memset(screen + 61*128 + 66, 4, 5);  // 1 minus
        memset(screen + 61*128 + 86, 4, 5);  // 3 plus
        for (int y = 59; y <= 63; ++y) screen[y*128+88] = 4;
        counter(digits, 112, sound_volume, 58);
    }
    label("MENU TO CLOSE", 18, 74);
    for (int y = 0; y < 7; ++y)
        memset(screen + 128*(10 + 16*row + y) + 7, 176, 1 + MIN(y, 6 - y));
}

static void view(void)
{
    R_RenderPlayerView(&_g_player);
    // Stretch the 120-column projection to the actual LCD, walking backwards.
    for (int y = 0; y < VIEWWINDOWHEIGHT; ++y)
        for (int x = 127; x > 0; --x)
            screen[128*y+x] = screen[128*y+x*120/128];
    status();
}

void render(void)
{
    if (finished) score();
    else {
        view();
        if (menu) options();
    }
    observation[0] = _g_leveltime;
    observation[1] = _g_player.mo->x;
    observation[2] = _g_player.mo->y;
    observation[3] = _g_player.mo->angle;
    observation[4] = _g_player.ammo[am_clip];
    observation[5] = _g_player.health;
    observation[6] = zone_low;
    observation[7] = _g_player.extralight;
    observation[8] = _g_player.psprites[0].sy;
    observation[9] = (uintptr_t)_g_sectors;
    observation[10] = _g_player.killcount;
    observation[11] = _g_player.itemcount;
    observation[12] = _g_player.secretcount;
    observation[13] = finished | menu << 2;
    observation[14] = _g_player.readyweapon;
    observation[15] = _g_player.ammo[am_shell];
}
