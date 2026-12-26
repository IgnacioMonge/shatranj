#include "spectrum/app/time.h"

#include <stddef.h>

#ifdef NETCHESSZX_SDCC_IY
typedef char shift_clock_asm_contract[
    offsetof(spectrum_time_view_t, clock_hour) == 0 &&
    offsetof(spectrum_time_view_t, clock_valid) == 3 ? 1 : -1];

/* Setup's timezone difference is -24..24; one day correction suffices. */
uint8_t spectrum_time_shift_clock(int8_t hour_delta) NETCHESSZX_FASTCALL __naked
{
    (void)hour_delta;
#asm
    ld a,l
    or a
    ret z
    ld a,(_spectrum_time_state + 3)
    or a
    jr z,shift_clock_unchanged
    ld a,(_spectrum_time_state)
    add a,l
    ld hl,(_spectrum_time_day_delta)
    jp p,shift_clock_nonnegative
    add a,24
    dec hl
    jr shift_clock_store_day
shift_clock_nonnegative:
    cp 24
    jr c,shift_clock_store_hour
    sub 24
    inc hl
shift_clock_store_day:
    ld (_spectrum_time_day_delta),hl
shift_clock_store_hour:
    ld (_spectrum_time_state),a
    ld l,1
    ret
shift_clock_unchanged:
    ld l,0
    ret
#endasm
}
#endif

#if SPECTRUM_TIME_TICK_ASM
#ifdef NETCHESSZX_NEXT
#define APP_TICK_ASM_NEXT 1
#else
#define APP_TICK_ASM_NEXT 0
#endif
#if NETCHESSZX_SESSION_FRAME_HZ == 60
#define APP_TICK_ASM_FPS 60
#else
#define APP_TICK_ASM_FPS 50
#endif

typedef char app_tick_frame_layout_check[
    offsetof(spectrum_time_view_t, clock_hour) == 0 &&
    offsetof(spectrum_time_view_t, clock_minute) == 1 &&
    offsetof(spectrum_time_view_t, clock_second) == 2 &&
    offsetof(spectrum_time_view_t, clock_valid) == 3 &&
    offsetof(spectrum_time_view_t, game_timer_active) == 4 &&
    offsetof(spectrum_time_view_t, game_timers) == 5 &&
    SPECTRUM_TIME_DIRTY_CLOCK == 1 && SPECTRUM_TIME_DIRTY_GAME == 2 &&
#ifdef NETCHESSZX_NEXT
    NETCHESSZX_SESSION_DIRECT_3S_POLLS_AT(60u) == 90 ? 1 : -1];
#else
    SPECTRUM_TIME_FRAMES_PER_SECOND == APP_TICK_ASM_FPS ? 1 : -1];
#endif

/* SPECTRUM_TIME_TICK in Z80: the civil clock first, so the frame rate in B
   outlives every compare that needs it. Returns the dirty bits in L. */
uint8_t spectrum_time_tick_frame(void) __naked
{
#asm
    EXTERN netchesszx_timer_tick_regs
IF APP_TICK_ASM_NEXT
    ld a,(_net_uart_direct_idle_ticks)
    cp 90
    ld b,60
    jr z,app_tick_rate
    ld b,50
app_tick_rate:
ELSE
    ld b,APP_TICK_ASM_FPS
ENDIF
    ld c,0
    ld a,(_spectrum_time_state + 3)
    or a
    jr z,app_tick_game
    ld hl,_spectrum_time_clock_frames
    inc (hl)
    ld a,(hl)
    cp b
    jr c,app_tick_game
    ld (hl),c
    ld hl,_spectrum_time_state + 2
    inc (hl)
    ld a,(hl)
    cp 60
    jr c,app_tick_game
    ld (hl),c
    inc c                       ; the minute changed: the clock is dirty
    dec hl
    inc (hl)
    ld a,(hl)
    cp 60
    jr c,app_tick_game
    ld (hl),0
    dec hl
    inc (hl)
    ld a,(hl)
    cp 24
    jr c,app_tick_game
    ld (hl),0
    ld hl,(_spectrum_time_day_delta)
    inc hl
    ld (_spectrum_time_day_delta),hl
app_tick_game:
    ld a,(_spectrum_time_state + 4)
    or a
    jr z,app_tick_done
    ld hl,_spectrum_time_frames
    inc (hl)
    ld a,(hl)
    cp b
    jr c,app_tick_move
    ld (hl),0
    ld hl,_spectrum_time_state + 5
    call app_tick_timer
app_tick_move:
    ld a,(_spectrum_time_frames)
    ld hl,_spectrum_time_move_frame_phase
    cp (hl)
    jr nz,app_tick_done
    ld hl,_spectrum_time_state + 8
    call app_tick_timer
app_tick_done:
    ld l,c
    ret
; HL = hours of one h:m:s timer; adds a second and marks the timers dirty.
app_tick_timer:
    push bc
    ld d,h
    ld e,l
    inc hl
    ld b,h
    ld c,l
    inc hl
    call netchesszx_timer_tick_regs
    pop bc
    set 1,c
    ret
#endasm
}
#endif

spectrum_time_view_t spectrum_time_state;
uint8_t spectrum_time_frames;
#ifdef NETCHESSZX_FIXED_LOW_RAM
__at(NETCHESSZX_LOWRAM_TIME_MOVE_PHASE_ADDR)
#endif
uint8_t spectrum_time_move_frame_phase;
uint8_t spectrum_time_clock_frames;
int16_t spectrum_time_day_delta;
uint16_t spectrum_time_runtime_fat_date;

const spectrum_time_view_t *spectrum_time_snapshot(void)
{
    return &spectrum_time_state;
}

#ifndef NETCHESSZX_SDCC_IY
void spectrum_time_tick_one_second(uint8_t *hour,
                                   uint8_t *minute,
                                   uint8_t *second)
{
    if (*hour == 99u && *minute == 59u && *second == 59u) {
        return;
    }
    ++*second;
    if (*second < 60u) {
        return;
    }
    *second = 0u;
    ++*minute;
    if (*minute < 60u) {
        return;
    }
    *minute = 0u;
    ++*hour;
}
#endif
