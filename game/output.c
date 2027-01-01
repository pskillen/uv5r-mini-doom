/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Copyright (C) 2026-2027 MM9PDY */

/* UV-5R Mini polling DAC. GPL-2.0-or-later.
 * V0.27 speaker facts, recipe numbers below. No saved calibration or IRQ.
 * One test radio played cleanly. The current levels and retry are emulator-tested only. */
#include "internal.h"
#include "mini_lib.h"
#include "sound.h"
#include "speaker.h"

#define AUD(n) REG(0x1e2f00 + (n))
#define HALF(n) (*(volatile uint16_t *)(0x1e2f00 + (n)))
#define ANA(n) REG(0x1e19c0 + (n))
#define FIELD(reg, mask, value) ((reg) = ((reg) & ~(mask)) | (value))
enum { AMP = BIT(8), LEN = SOUND_RING+1, RATE = 11025 };
// The base linker fixes the BSS origin. Align within the allocation.
static int16_t storage[LEN+15], *ring;
// Producer wraps at capacity. DMA wraps one sample later. Keep those
// cursors independent, including across the producer's 32-bit rollover.
static int16_t stage[SOUND_RING];
static unsigned sent, cursor, freed;
static bool active, retried;
static enum { OFF, BIAS, TRIM, PULL, OUTPUT, SUPPLY, SETTLE, SWITCH,
              PRIME, CHECK, READY, ZERO_GAIN, DROP_PIN, SHUTTING_DOWN } power;
static enum { LOW, RISING, GAIN, HIGH, MUTING, FALLING } amp;
static unsigned deadline, change, last_signal, check_time, check_pos, measured;
static const char *failure;

static void control(unsigned bits)
{
    AUD(0) = (AUD(0) & ~BIT(5)) | bits;
}

static void commit(unsigned count)
{
    if (!count) return;
    __asm__ volatile("csync" ::: "memory");
    AUD(0x18) = count;
    __asm__ volatile("csync" ::: "memory");
}

static unsigned space(void)
{
    unsigned free = AUD(0x18) & 0xffff;
    return free <= SOUND_RING ? free : 0;
}

// Called only with a zeroed DMA ring, including while the game is paused.
static void silence(void)
{
    unsigned n = space();
    if (power == CHECK) freed += n;
    commit(n);
}

void speaker_init(void)
{
    if (failure) return;  // A failed clock check stays latched until reboot.
    sound_volume = 3;
    retried = false;
    if (SOUND_RATE != RATE) {
        failure = "RATE";
        return;
    }
    ring = (int16_t *)(((uintptr_t)storage+31) & ~31u);
    // 1–6. Put a low value on the latch before enabling the output.
    OUT(PB) &= ~AMP;
    DIR(PB) &= ~AMP;
    CLOCK(0x44) |= BIT(30);
    ANA(0) |= 0x1000;
    ANA(0) &= ~0x2000u;
    ANA(0) &= ~0x4000u;
    ANA(0) &= ~0x8000u;
    ANA(0) &= ~0x10000u;
    FIELD(ANA(0), 3u<<17, 2u<<17);
    AUD(0) = 0;
    ANA(12) &= ~0x40u;
    AUD(0) = 0;
    HALF(0x30) = 0;
    ANA(4) &= ~0xfffffu;
    AUD(0x20) = 0;
    AUD(0x24) = 0;
    HALF(0x34) = 9000;
    FIELD(AUD(0), 15u | BIT(5), 13);
    // 7–10. LEN counts samples and includes the reserved slot.
    memset(ring, 0, LEN * sizeof *ring);
    AUD(0x14) = 0;
    AUD(0x10) = 0;
    AUD(4) = (uintptr_t)ring;
    AUD(8) = LEN;
    control(0x100);
    AUD(12) = 0x3c;
    control(0x0a000000);
    control(0x04000000);
    control(0x01000000);
    AUD(0x3c) = 0x7f;
    control(0x400000);
    control(0x20000);
    for (unsigned i = 0; i < 7; ++i) AUD(0x38) = 0x4000;
    control(0xe000);
    control(0x110);
    AUD(0x28) = 0;
    AUD(0x2c) = 0;
    HALF(0x30) = 0;
    // 11. All subsequent cold waits advance in the normal poll loop.
    REG(0x1e19ec) |= 0x73000000;
    ANA(8) &= ~0x200000u;
    power = BIAS;
    deadline = mini_ticks() + MS(1)+1;
}

static void mute(void)
{
    AUD(0x20) = 0;
    AUD(0x24) = 0;
    amp = MUTING;
    change = mini_ticks() + MS(4)+1;
}

// Terminal paths only. Don't enter mini_poll during shutdown: it can take
// the base's non-returning power-off branch. Bound even a dead timer.
static bool pause_off(void)
{
    unsigned start = mini_ticks();
    for (unsigned i = 0; i < 16384; ++i)
        if (mini_ticks()-start > MS(4)) return true;
    return false;
}

static void power_down(void)
{
    ANA(12) |= 0x400;
    ANA(8) |= 0x200000;
    ANA(0) &= 0xffdffffc;
    ANA(4) &= 0xf00fffff;
    ANA(0) &= 0xff5fffff;
    ANA(12) &= ~0x400u;
    AUD(0) &= 0xfffffeef & ~BIT(5);
    amp = LOW;
    power = OFF;
    active = false;
}

void speaker_shutdown(void)
{
    if (power == OFF) return;
    mute();
    if (!pause_off()) goto emergency;
    ANA(4) &= ~0xfffffu;
    if (!pause_off()) goto emergency;
    OUT(PB) &= ~AMP;
    if (!pause_off()) goto emergency;
    power_down();
    return;

emergency:
    // No trustworthy delay left. Kill the amplifier and stop DMA now.
    ANA(4) &= ~0xfffffu;
    OUT(PB) &= ~AMP;
    AUD(0) &= ~(BIT(8) | BIT(5) | BIT(4));
    power = OFF;
    active = false;
    amp = LOW;
}

const char *speaker_error(unsigned *rate)
{
    *rate = measured;
    return failure;
}

static void cold(unsigned now)
{
    if ((int32_t)(now-deadline) < 0) return;
    unsigned wait = 1;
    switch (power) {
    case BIAS: // 12
        ANA(12) |= 0x400;
        power = TRIM;
        break;
    case TRIM:
        ANA(12) |= 0x100000;
        ANA(0) &= 0xf7affe03;
        power = PULL;
        break;
    case PULL: // 13
        ANA(12) &= ~0x20000u;
        ANA(12) |= 0x10000;
        FIELD(ANA(8), 15u<<17, 8u<<17);
        power = OUTPUT;
        break;
    case OUTPUT: { // 14–16
        ANA(4) |= 0x2200000;
        ANA(4) |= 0x4400000;
        FIELD(ANA(4), 3u<<28, 2u<<28);
        FIELD(ANA(8), 7u<<28, 3u<<28);
        FIELD(ANA(8), 15u<<24, 3u<<24);
        ANA(0) |= 0x800000;
        unsigned rev = REG(0x1e0200) & 15;
        FIELD(ANA(0), 7u<<24, (rev < 3 || rev >= 12 ? 2u : 3u)<<24);
        ANA(0) |= 0x200000;
        power = SUPPLY;
        break;
    }
    case SUPPLY: // 17
        ANA(0) |= 0x800401;
        power = SETTLE;
        wait = 100;
        break;
    case SETTLE: // 18
        ANA(12) &= ~0x200u;
        ANA(0) |= 0x200002;
        ANA(12) &= ~0x100000u;
        power = SWITCH;
        break;
    case SWITCH:
        ANA(12) &= ~0x400u;
        AUD(12) = 0x40;
        control(BIT(6));
        silence();
        power = PRIME;
        break;
    case PRIME:
        // Start away from the fine timer boundary. A crossing during
        // measurement is reported separately from a bad DAC clock.
        if ((uint16_t)now > 50000) return;
        freed = 0;
        check_pos = AUD(0x10);
        check_time = mini_ticks();
        power = CHECK;
        wait = 24;
        break;
    case CHECK: {
        unsigned pos = AUD(0x10);
        unsigned end = mini_ticks(), elapsed = end-check_time;
        unsigned moved = (pos+LEN-check_pos) % LEN;
        measured = elapsed ? (moved*MINI_HZ + elapsed/2) / elapsed : 0;
        if ((end ^ check_time) >> 16) {
            // A slow poll can carry the check over the boundary by chance.
            if (!retried) {
                retried = true;
                power = PRIME;
                return;
            }
            failure = "TIME";
        }
        else if (!moved) failure = "DEAD";
        else if (pos >= LEN || check_pos >= LEN || freed > moved+3 || moved > freed+3) failure = "RING";
        else if (measured*20 < RATE*19 || measured*20 > RATE*21) failure = "RATE";
        if (!failure) {
            power = READY;
            return;
        }
        mute();
        power = ZERO_GAIN;
        wait = 4;
        break;
    }
    case ZERO_GAIN:
        ANA(4) &= ~0xfffffu;
        power = DROP_PIN;
        wait = 4;
        break;
    case DROP_PIN:
        OUT(PB) &= ~AMP;
        power = SHUTTING_DOWN;
        wait = 4;
        break;
    case SHUTTING_DOWN:
        power_down();
        return;
    default: return;
    }
    deadline = mini_ticks() + MS(wait)+1;
}

static void amplifier(unsigned now)
{
    // Level 5 uses the stock beep's settings, and
    // nothing here may exceed it.
    static const uint16_t level[] = {0, 2750, 4000, 5478, 8700, 0x4000};
    static const byte gain[] = {0, 8, 8, 8, 9, 10};
    if (amp != HIGH && (int32_t)(now-change) < 0) return;
    switch (amp) {
    case RISING:
        FIELD(ANA(4), 31u<<5, (unsigned)gain[sound_volume]<<5);
        AUD(0x20) = level[sound_volume];
        amp = GAIN;
        change = mini_ticks()+MS(4)+1;
        break;
    case GAIN:
        ANA(8) |= BIT(31);
        amp = HIGH;
        break;
    case HIGH:
        if (now-last_signal >= MS(750)) mute();
        break;
    case MUTING:
        ANA(4) &= ~(31u<<5);
        amp = FALLING;
        change = mini_ticks()+MS(4)+1;
        break;
    case FALLING:
        OUT(PB) &= ~AMP;
        amp = LOW;
        break;
    case LOW: break;
    }
}

void speaker_poll(void)
{
    if (power == OFF) return;
    unsigned now = mini_ticks();
    if (power >= PRIME && !active) silence();
    if (power != READY) cold(now);
    else amplifier(now);
}

// Publish completed spans before reporting the next producer allowance.
// On a restart the device may still contain silence. Keep the initial
// block pending until that silence has been consumed. Never overwrite DMA.
unsigned sound_output_free(unsigned produced)
{
    if (power != READY) return 0;
    if (!active) return SOUND_RING;
    unsigned free = space(), count = produced-sent;
    if (count > free) count = free;
    if (!count) return free;
    unsigned w = AUD(0x14);
    if (w >= LEN) return 0;
    int signal = 0;
    for (unsigned i = 0; i < count; ++i) {
        int16_t value = stage[cursor];
        signal |= value;
        ring[w] = value;
        if (++cursor == SOUND_RING) cursor = 0;
        if (++w == LEN) w = 0;
    }
    sent += count;
    commit(count);
    if (signal) {
        last_signal = mini_ticks();
        if (amp == LOW && sound_volume) {
            ANA(8) &= ~BIT(31);
            OUT(PB) |= AMP;
            amp = RISING;
            change = mini_ticks()+MS(6)+1;
        }
    }
    return free-count;
}

int16_t *sound_output_position(unsigned index) { return stage+index; }

void sound_output_start(void)
{
    sent = cursor = 0;
    active = true;
}

void speaker_publish(unsigned produced) { sound_output_free(produced); }

void sound_output_stop(void)
{
    active = false;
    if (power != READY) return;
    if (amp != LOW) mute();
    memset(ring, 0, LEN * sizeof *ring);
    __asm__ volatile("csync" ::: "memory");
    silence();
}
