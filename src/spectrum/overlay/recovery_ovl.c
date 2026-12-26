#include <stddef.h>
#include <stdint.h>

#include "common/savegame/journal.h"
#include "common/savegame/savegame_format.h"
#include "common/stats/turn_stats.h"
#include "spectrum/app/time_view.h"
#include "spectrum/config/session.h"
#include "spectrum/board/board.h"
#include "spectrum/lowram_map.h"
#include "spectrum/overlay/overlay_api.h"
#include "spectrum/overlay/overlay_context.h"
#include "spectrum/saveload/saveload.h"
#include "spectrum/session/identity.h"
#include "spectrum/session/state.h"

/* The checkpoint record is assembled in the overlay scratch (see
   asm/overlay/recovery/rcv_layout.inc): encode its snapshot in place. */
#ifndef RECOVERY_RECORD_SNAPSHOT
#define RECOVERY_RECORD_SNAPSHOT \
    ((char *)(NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR + 6u))
#endif
/* CAPTURE reads the live position itself: spectrum_board_snapshot_save()
   dispatches BOARD, and a nested overlay call would do nothing. */
#ifndef RECOVERY_BOARD_CELLS
#define RECOVERY_BOARD_CELLS \
    ((const char *)NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR)
#endif
/* The position is staged at scratch +73, clear of the record at +6. On
   Classic and SpectraNext that is RCV_TMP, which WRITE only uses after the
   encode; Next's store keeps RCV_TMP in overlay BSS and never touches this
   scratch (asm/overlay/recovery/rcv_layout.inc). */
#ifndef RECOVERY_LIVE_SNAPSHOT
#define RECOVERY_LIVE_SNAPSHOT \
    ((spectrum_board_snapshot_t *)(NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR + 73u))
typedef char recovery_live_snapshot_fits[
    73u + sizeof(spectrum_board_snapshot_t) <=
        NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_SIZE ? 1 : -1];
#endif
extern uint8_t side_to_move;
extern uint8_t castle_rights;
extern int8_t ep_square;

uint8_t restore_build_b64_ovl(const spectrum_board_snapshot_t *snap,
                              const netchesszx_save_meta_t *meta,
                              char *b64);
uint8_t recovery_write_ovl_entry(void);

/* STJ2 INFO (asm/spectrum/journal.asm, docs/save-format-stj2.md 3.3): GAME
   START, a remote RESTORE and any apply without staged INFO leave it empty
   (LINK 0 and no date); the next checkpoint names the players by colour, the
   link and the start date. SAVE clears the LINK of a CPU game, whose date
   then still marks it as started. The end of the game adds the result and
   reason once. SAVE copies the block as it stands. */
extern uint8_t spectrum_stj_info[NETCHESSZX_STJ_INFO_SIZE];
/* After OVER the takeback timing backup holds the result notice pointer
   (spectrum/app/game_stats.h). */
#ifndef RECOVERY_RESULT_TEXT
#define RECOVERY_RESULT_TEXT \
    (*(const char *const *)(NETCHESSZX_LOWRAM_TURN_STATS_ADDR + TURN_STATS_UNDO))
#endif

/* CAPTURE with its INFO fill is hand-written Z80; the C below
   (RECOVERY_INFO_ASM=0) is the reference. */
#ifndef RECOVERY_INFO_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define RECOVERY_INFO_ASM 1
#else
#define RECOVERY_INFO_ASM 0
#endif
#endif

#if RECOVERY_INFO_ASM
#ifndef NETCHESSZX_FIXED_LOW_RAM
#error "the CAPTURE ASM reads the fixed low-RAM buffers"
#endif
/* Every constant, offset and size the ASM spells. */
typedef char recovery_capture_asm_contract[
    NETCHESSZX_STJ_INFO_WHITE == 0 && NETCHESSZX_STJ_INFO_NAME_SIZE == 10 &&
    NETCHESSZX_STJ_INFO_BLACK == 10 && NETCHESSZX_STJ_INFO_LINK == 20 &&
    NETCHESSZX_STJ_INFO_RESULT == 21 && NETCHESSZX_STJ_INFO_REASON == 22 &&
    NETCHESSZX_STJ_INFO_DATE == 24 && NETCHESSZX_STJ_INFO_TIME == 26 &&
    NETCHESSZX_STJ_LINK_DIRECT == 1 && NETCHESSZX_STJ_LINK_MQTT == 2 &&
    NETCHESSZX_STJ_RESULT_WHITE == 1 && NETCHESSZX_STJ_RESULT_BLACK == 2 &&
    NETCHESSZX_STJ_RESULT_DRAW == 3 &&
    NETCHESSZX_STJ_REASON_CHECKMATE == 1 &&
    NETCHESSZX_STJ_REASON_RESIGNATION == 2 &&
    NETCHESSZX_STJ_REASON_STALEMATE == 3 &&
    NETCHESSZX_STJ_REASON_DRAW_AGREED == 4 &&
    NETCHESSZX_COLOR_WHITE == 0 && NETCHESSZX_TRANSPORT_MQTT == 1 &&
    sizeof(((spectrum_board_snapshot_t *)0)->cells) == 64 &&
    offsetof(spectrum_board_snapshot_t, side) == 64 &&
    offsetof(spectrum_board_snapshot_t, castle) == 65 &&
    offsetof(spectrum_board_snapshot_t, ep) == 66 &&
    offsetof(spectrum_time_view_t, game_timers) + 5 == 10 &&
    sizeof(((spectrum_time_view_t *)0)->game_timers) == 6 &&
    offsetof(netchesszx_save_meta_t, ply) == 0 &&
    offsetof(netchesszx_save_meta_t, flags) == 2 &&
    offsetof(netchesszx_save_meta_t, host_color) == 3 &&
    offsetof(netchesszx_save_meta_t, view_flags) == 4 &&
    offsetof(netchesszx_save_meta_t, timers) == 5 &&
    sizeof(((netchesszx_save_meta_t *)0)->timers) == 6 &&
    sizeof(netchesszx_save_meta_t) == 11 &&
    NETCHESSZX_SAVE_WIRE_B64_SIZE == 60 &&
    NETCHESSZX_SAVE_VIEW_FLIPPED == 1 && NETCHESSZX_SAVE_FLAG_GAME_OVER == 2 &&
    SPECTRUM_RECOVERY_LINK_PLAYED == NETCHESSZX_SAVE_FLAG_GAME_OVER << 3 &&
    SPECTRUM_OVL_CTX_RECOVERY_OUT_LO == 0 &&
    SPECTRUM_OVL_CTX_RECOVERY_OUT_HI == 1 &&
    SPECTRUM_OVL_CTX_RECOVERY_BUF_LO == 2 &&
    SPECTRUM_OVL_CTX_RECOVERY_BUF_HI == 3 &&
    SPECTRUM_OVL_CTX_RECOVERY_RESULT == 4 &&
    SPECTRUM_OVL_CTX_RECOVERY_LINK == 6 ? 1 : -1];
#ifdef NETCHESSZX_SPECTRANEXT
#define RCL_ASM_MATCH 1
typedef char recovery_match_asm_contract[NETCHESSZX_STJ_LINK_MATCH == 3 ? 1 : -1];
static __at(NETCHESSZX_LOWRAM_SPXN_LINK_MATCH_ADDR) uint8_t recovery_link_match;
#else
#define RCL_ASM_MATCH 0
#endif

/* Link-time names for the fixed buffers of the C (no storage). */
static __at(NETCHESSZX_LOWRAM_PLAYER_NAME_LINE_ADDR +
            NETCHESS_PROTO_NAME_PREFIX_LEN) char recovery_player_name[1];
static __at(NETCHESSZX_LOWRAM_PEER_NAME_ADDR) char recovery_peer_name[1];
static __at(NETCHESSZX_LOWRAM_TURN_STATS_ADDR + TURN_STATS_UNDO)
    const char *recovery_result_text;
static __at(NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR + 6u)
    char recovery_record_snapshot[1];
static __at(NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR + 73u)
    char recovery_live_snapshot[1];

/* The session view in C, so the ASM reads no session storage. */
static uint16_t recovery_view_identity(void)
{
    return (uint16_t)((uint16_t)netchesszx_session_identity_transport() << 8 |
                      netchesszx_session_identity_local_color());
}

static uint8_t recovery_view_over(void)
{
    return netchesszx_session_view()->game_over;
}

static uint16_t recovery_view_ply(void)
{
    return netchesszx_session_view()->game_ply;
}

static uint8_t recovery_view_host(void)
{
    return netchesszx_session_identity_host_color();
}

/* The C below in Z80, with the INFO start, date and result folded in. The
   meta is built on the stack from the top: a spare byte, the timers, the
   view flags, the flags and host colour, the ply. */
static uint8_t recovery_capture_live_ovl(uint8_t flags, uint8_t *ctx) __naked
{
    (void)flags;
    (void)ctx;
#asm
    call _recovery_view_identity    ; L = local colour, H = transport
    push hl                         ; the local colour for the result
    ld a,(_spectrum_stj_info + 20)  ; LINK 0 and DATE 0: INFO not started
    ld b,a
    ld a,(_spectrum_stj_info + 24)  ; the low byte of a date holds its day
    or b
    jr nz,rcl_result
    ld c,h
    ld a,l
    ld hl,_recovery_player_name
    ld de,_recovery_peer_name
    or a
    jr z,rcl_names                  ; local white: the player is white
    ex de,hl
rcl_names:
    push de                         ; the black name
    ld de,_spectrum_stj_info        ; the white name
    call rcl_name
    pop hl
    call rcl_name                   ; DE = the link byte
    ld a,c
    dec a                           ; Z: MQTT
IF RCL_ASM_MATCH
    ld a,2                          ; MQTT
    jr z,rcl_link
    ld a,(_recovery_link_match)
    or a
    ld a,3                          ; MATCH
    jr nz,rcl_link
    ld a,1                          ; DIRECT
ELSE
    ld a,1                          ; DIRECT
    jr nz,rcl_link
    inc a                           ; MQTT
ENDIF
rcl_link:
    ld (de),a
; The start: the date of today, and the time of the clock when there is one.
    call rcl_today
    ld (_spectrum_stj_info + 24),hl
    ld a,h
    or l
    call nz,_spectrum_net_runtime_fat_time
    ld (_spectrum_stj_info + 26),hl
; Result and reason from the result notice, once.
rcl_result:
    call _recovery_view_over        ; L = game over
    pop bc                          ; C = local colour
    ld a,l
    or a
    jr z,rcl_capture
    ld hl,_spectrum_stj_info + 21   ; RESULT
    ld a,(hl)
    or a
    jr nz,rcl_capture
    ld de,(_recovery_result_text)
    ld a,d
    or e
    jr z,rcl_capture
    inc hl                          ; REASON
    ld a,(de)
    ld b,3                          ; DRAW
    ld (hl),3                       ; STALEMATE
    cp 0x53                         ; S
    jr z,rcl_result_set
    inc (hl)                        ; DRAW AGREED
    cp 0x44                         ; D
    jr z,rcl_result_set
    ld (hl),1                       ; CHECKMATE
    cp 0x43                         ; C
    jr z,rcl_result_end
    inc (hl)                        ; RESIGNATION
rcl_result_end:
    ld a,(de)
    inc de
    or a
    jr nz,rcl_result_end
    dec de
    dec de
    ld a,(de)                       ; the last character: N of YOU WON
    sub 0x4e
    ld b,1                          ; WHITE
    jr z,rcl_result_won
    inc b                           ; BLACK
rcl_result_won:                     ; B = the result for a white local side
    ld a,c
    or a
    jr z,rcl_result_set
    ld a,b
    xor 3
    ld b,a
rcl_result_set:
    dec hl
    ld (hl),b
; The live position, staged clear of the record.
rcl_capture:
    ld hl,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR
    ld de,_recovery_live_snapshot
    ld bc,64
    ldir
    ld a,(_side_to_move)
    ld (de),a
    inc de
    ld a,(_castle_rights)
    ld (de),a
    inc de
    ld a,(_ep_square)
    ld (de),a
    call _spectrum_time_snapshot
    ld de,10                        ; the last game timer
    add hl,de                       ; D = 0: the spare top byte
    ld b,3
rcl_timers:
    ld e,(hl)
    dec hl
    push de
    ld d,(hl)
    dec hl
    djnz rcl_timers                 ; D = the first timer
    ld a,(_spectrum_board_view_flipped)
    cp 1
    sbc a,a
    inc a                           ; FLIPPED or 0
    ld e,a
    push de
    call _recovery_view_host        ; L = host colour
    ld d,l
    ld hl,10                        ; the flags argument
    add hl,sp
    ld e,(hl)
    push de
    call _recovery_view_ply         ; HL = game ply
    push hl                         ; SP = meta
    ld hl,15                        ; the ctx argument
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                          ; HL = ctx
    push hl
    ld e,(hl)
    inc hl
    ld d,(hl)                       ; DE = OUT
    push de
    ld a,d
    or e
    jr nz,rcl_out
    ld de,_recovery_record_snapshot
rcl_out:
    push de
    ld hl,6
    add hl,sp
    push hl                         ; meta
    ld hl,_recovery_live_snapshot
    push hl
    call _restore_build_b64_ovl
    ld a,l
    pop hl
    pop hl
    pop hl
    pop de                          ; DE = OUT
    pop hl                          ; HL = ctx
    or a
    jr nz,rcl_built
    inc a                           ; no encode: RESULT 1, return 0
    jr rcl_status
rcl_built:
    ld a,d
    or e
    jr z,rcl_write
    push hl                         ; SAVE: the stamp, RESULT 0, return 1
    call rcl_stamp
    pop hl
    xor a
rcl_status:
    ld bc,4                         ; RESULT
    add hl,bc
    ld (hl),a
    xor 1
    ld l,a
    pop bc
    pop bc
rcl_free:
    pop bc
    pop bc
    pop bc
    pop bc
    ret
rcl_write:                          ; PLAYED: a played, unfinished game
    pop de                          ; DE = ply
    pop bc                          ; C = flags
    ld a,d
    or e
    jr z,rcl_played
    ld a,c
    cpl
    and 2                           ; not GAME OVER
    add a,a
    add a,a
    add a,a
rcl_played:
    ld de,_recovery_record_snapshot
    inc hl
    inc hl
    ld (hl),e                       ; BUF
    inc hl
    ld (hl),d
    inc hl
    inc hl
    inc hl
    ld (hl),a                       ; LINK
    call _recovery_write_ovl_entry
    jr rcl_free

; Copy one INFO name, NUL padded: HL = name, DE = out.
rcl_name:
    ld b,10
rcl_name_loop:
    ld a,(hl)
    ld (de),a
    inc de
    or a
    jr z,rcl_name_pad
    inc hl
rcl_name_pad:
    djnz rcl_name_loop
    ret

; A = the days of month B in year H.
rcl_month_days:
    ld a,b
    cp 2
    jr z,rcl_month_feb
    cp 8
    sbc a,0xff                      ; month + (month > 7)
    and 1
    add a,30
    ret
rcl_month_feb:
    ld a,h
    and 3
    ld a,28
    ret nz
    inc a
    ret

; HL = the FAT date of the clock moved by the midnights since, 0 for none.
rcl_today:
    call _spectrum_net_runtime_fat_date
    push hl
    call _spectrum_net_runtime_fat_day_delta
    ex de,hl                        ; DE = day delta
    pop hl                          ; HL = FAT date
    ld a,l
    and 0x1f
    ld c,a                          ; C = day
    jr z,rcl_date_zero
    xor l                           ; month bits 2..0 at the top
    srl h                           ; H = year, carry = month bit 3
    rr a                            ; A = month << 4
    jr z,rcl_date_zero
    rrca
    rrca
    rrca
    rrca
    ld b,a                          ; B = month
rcl_date_loop:
    bit 7,d
    jr nz,rcl_date_back
    ld a,d
    or e
    jr z,rcl_date_done
    inc c                           ; one day on
    call rcl_month_days
    cp c
    jr nc,rcl_date_on
    ld c,1
    inc b
    ld a,b
    cp 13
    jr c,rcl_date_on
    ld b,c
    inc h
rcl_date_on:
    dec de
    jr rcl_date_loop
rcl_date_back:                      ; one day back
    dec c
    jr nz,rcl_date_up
    dec b
    jr nz,rcl_date_last
    ld b,12
    dec h
rcl_date_last:
    call rcl_month_days
    ld c,a
rcl_date_up:
    inc de
    jr rcl_date_loop
rcl_date_zero:                      ; A = 0: year, month and day 0 pack 0
    ld b,a
    ld c,a
    ld h,a
rcl_date_done:                      ; the month never passes 15
    ld a,b
    rrca
    rrca
    rrca
    rrca
    ld l,a
    add hl,hl                       ; year << 9 | month << 5
    ld a,l
    or c
    ld l,a
    ret

; The name stamp YMDHmm of a SAVE after its payload: DE = OUT.
rcl_stamp:
    ld hl,60
    add hl,de
    push hl
    call rcl_today
    ld a,h
    sub 80                          ; (year - 2020) * 2 and month bit 3
    cp 64
    jr c,rcl_stamp_time
    ld hl,0x5000                    ; none, or a year past 2051: 000000
    push hl
    ld h,l
    jr rcl_stamp_put
rcl_stamp_time:
    push hl
    call _spectrum_net_runtime_fat_time
rcl_stamp_put:                      ; HL = time, then the date and OUT + 60
    ex (sp),hl                      ; HL = date
    pop bc
    pop de
    push bc
    ld a,h
    srl a
    sub 40
    call rcl_b32                    ; year
    add hl,hl
    add hl,hl
    add hl,hl
    ld a,h
    and 15
    call rcl_b32                    ; month
    ld a,l
    rrca
    rrca
    rrca
    call rcl_b32                    ; day
    pop hl
    ld a,h
    rrca
    rrca
    rrca
    and 31
    call rcl_b32                    ; hour
    add hl,hl
    add hl,hl
    add hl,hl
    ld a,h
    and 63
    ld b,0x2f
rcl_stamp_tens:
    inc b
    sub 10
    jr nc,rcl_stamp_tens
    add a,0x3a
    ex de,hl
    ld (hl),b                       ; minute
    inc hl
    ld (hl),a
    ret
; A = 0..31 to (DE)+ as 0-9A-V.
rcl_b32:
    cp 10
    jr c,rcl_b32_digit
    add a,7
rcl_b32_digit:
    add a,0x30
    ld (de),a
    inc de
    ret
#endasm
}
#else
static void recovery_info_name(uint8_t *out, const char *name)
{
    uint8_t i;
    char c;

    for (i = 0u; i < NETCHESSZX_STJ_INFO_NAME_SIZE; ++i) {
        c = *name;
        out[i] = (uint8_t)c;
        if (c != '\0') {
            ++name;
        }
    }
}

static uint8_t recovery_month_days(uint8_t year, uint8_t month)
{
    if (month == 2u) {
        return (uint8_t)(28u + ((year & 3u) == 0u));
    }
    return (uint8_t)(30u + ((month + (month > 7u)) & 1u));
}

/* The runtime FAT date is the day the clock was set; the day delta counts
   the midnights since (same rule as SAVE's file stamp). */
static uint16_t recovery_info_date(void)
{
    uint16_t date = spectrum_net_runtime_fat_date();
    int16_t days = spectrum_net_runtime_fat_day_delta();
    uint8_t year = (uint8_t)(date >> 9);
    uint8_t month = (uint8_t)((date >> 5) & 15u);
    uint8_t day = (uint8_t)(date & 31u);

    if (month == 0u || day == 0u) {
        return 0u;
    }
    while (days > 0) {
        if (++day > recovery_month_days(year, month)) {
            day = 1u;
            if (++month > 12u) {
                month = 1u;
                ++year;
            }
        }
        --days;
    }
    while (days < 0) {
        if (--day == 0u) {
            if (--month == 0u) {
                month = 12u;
                --year;
            }
            day = recovery_month_days(year, month);
        }
        ++days;
    }
    return (uint16_t)(((uint16_t)year << 9) | ((uint16_t)month << 5) | day);
}

static char recovery_b32(uint8_t value) NETCHESSZX_FASTCALL
{
    return (char)(value + (value < 10u ? '0' : 'A' - 10));
}

/* The name stamp YMDHmm a two-digit SAVE slot gets: year since 2020, month,
   day and hour in base 32 and a decimal minute; 000000 without a clock or
   past 2051. The clock sources check the month, hour and minute. */
static void recovery_save_stamp(char *out) NETCHESSZX_FASTCALL
{
    uint16_t date = recovery_info_date();
    uint16_t time = 0u;
    uint8_t minute;
    char tens = '0';

    if (date >= 40u << 9 && date < 72u << 9) {
        time = spectrum_net_runtime_fat_time();
    } else {
        date = 40u << 9;
    }
    minute = (uint8_t)((time >> 5) & 63u);
    while (minute >= 10u) {
        minute = (uint8_t)(minute - 10u);
        ++tens;
    }
    out[0] = recovery_b32((uint8_t)((uint8_t)(date >> 9) - 40u));
    out[1] = recovery_b32((uint8_t)((date >> 5) & 15u));
    out[2] = recovery_b32((uint8_t)(date & 31u));
    out[3] = recovery_b32((uint8_t)(time >> 11));
    out[4] = tens;
    out[5] = (char)('0' + minute);
}

/* Names by colour, link and start stamp, once per game (LINK 0 and DATE 0 =
   unset; the low byte of a date holds its day). */
static void recovery_info_start(void)
{
    uint16_t date;
    uint8_t white;

    if ((spectrum_stj_info[NETCHESSZX_STJ_INFO_LINK] |
         spectrum_stj_info[NETCHESSZX_STJ_INFO_DATE]) != 0u) {
        return;
    }
    white = (uint8_t)netchesszx_local_is_white();
    recovery_info_name(spectrum_stj_info + NETCHESSZX_STJ_INFO_WHITE,
                       white ? netchesszx_player_name : netchesszx_peer_name);
    recovery_info_name(spectrum_stj_info + NETCHESSZX_STJ_INFO_BLACK,
                       white ? netchesszx_peer_name : netchesszx_player_name);
    spectrum_stj_info[NETCHESSZX_STJ_INFO_LINK] = netchesszx_transport_is_mqtt()
        ? NETCHESSZX_STJ_LINK_MQTT
#ifdef NETCHESSZX_SPECTRANEXT
        : netchesszx_link_match ? NETCHESSZX_STJ_LINK_MATCH
#endif
        : NETCHESSZX_STJ_LINK_DIRECT;
    date = recovery_info_date();
    spectrum_stj_info[NETCHESSZX_STJ_INFO_DATE] = (uint8_t)date;
    spectrum_stj_info[NETCHESSZX_STJ_INFO_DATE + 1u] = (uint8_t)(date >> 8);
    if (date != 0u) {
        date = spectrum_net_runtime_fat_time();
    }
    spectrum_stj_info[NETCHESSZX_STJ_INFO_TIME] = (uint8_t)date;
    spectrum_stj_info[NETCHESSZX_STJ_INFO_TIME + 1u] = (uint8_t)(date >> 8);
}

/* Result and reason from the result notice, once. Only a game ended here
   leaves the notice: a loaded OVER game keeps the result its INFO brought
   (or none for STJ1). */
static void recovery_info_result(const char *text) NETCHESSZX_FASTCALL
{
    uint8_t result = NETCHESSZX_STJ_RESULT_DRAW;

    if (!netchesszx_session_view()->game_over ||
        spectrum_stj_info[NETCHESSZX_STJ_INFO_RESULT] != 0u || text == 0) {
        return;
    }
    if (text[0] == 'S') {                 /* "STALEMATE: DRAW" */
        spectrum_stj_info[NETCHESSZX_STJ_INFO_REASON] =
            NETCHESSZX_STJ_REASON_STALEMATE;
    } else if (text[0] == 'D') {          /* "DRAW AGREED" */
        spectrum_stj_info[NETCHESSZX_STJ_INFO_REASON] =
            NETCHESSZX_STJ_REASON_DRAW_AGREED;
    } else {
        /* "CHECKMATE: YOU WON/LOST", "RESIGNATION: YOU WON/LOST" */
        spectrum_stj_info[NETCHESSZX_STJ_INFO_REASON] = text[0] == 'C'
            ? NETCHESSZX_STJ_REASON_CHECKMATE
            : NETCHESSZX_STJ_REASON_RESIGNATION;
        while (*text != '\0') {
            ++text;
        }
        result = ((text[-1] == 'N') == netchesszx_local_is_white())
            ? NETCHESSZX_STJ_RESULT_WHITE
            : NETCHESSZX_STJ_RESULT_BLACK;
    }
    spectrum_stj_info[NETCHESSZX_STJ_INFO_RESULT] = result;
}

/* OUT == 0 writes a checkpoint of the live position; otherwise its payload
   goes to OUT (SAVE) with the name stamp after it, and nothing is written. */
static uint8_t recovery_capture_live_ovl(uint8_t flags, uint8_t *ctx)
{
    spectrum_board_snapshot_t *snapshot = RECOVERY_LIVE_SNAPSHOT;
    const spectrum_time_view_t *time;
    netchesszx_save_meta_t meta;
    uint16_t b64_ptr;
    char *b64 = RECOVERY_RECORD_SNAPSHOT;
    uint8_t i;

    recovery_info_start();
    recovery_info_result(RECOVERY_RESULT_TEXT);
    for (i = 0u; i < sizeof snapshot->cells; ++i) {
        snapshot->cells[i] = RECOVERY_BOARD_CELLS[i];
    }
    snapshot->side = side_to_move;
    snapshot->castle = castle_rights;
    snapshot->ep = ep_square;

    meta.ply = netchesszx_session_view()->game_ply;
    meta.flags = flags;
    meta.host_color = netchesszx_session_identity_host_color();
    meta.view_flags = spectrum_board_view_flipped
        ? NETCHESSZX_SAVE_VIEW_FLIPPED
        : 0u;
    time = spectrum_time_snapshot();
    for (i = 0u; i < sizeof meta.timers; ++i) {
        meta.timers[i] = time->game_timers[i];
    }
    b64_ptr = (uint16_t)ctx[SPECTRUM_OVL_CTX_RECOVERY_OUT_LO] |
        ((uint16_t)ctx[SPECTRUM_OVL_CTX_RECOVERY_OUT_HI] << 8);
    if (b64_ptr != 0u) {
        b64 = (char *)b64_ptr;
    }
    if (!restore_build_b64_ovl(snapshot, &meta, b64)) {
        ctx[SPECTRUM_OVL_CTX_RECOVERY_RESULT] = 1u;
        return 0u;
    }
    if (b64_ptr != 0u) {
        recovery_save_stamp(b64 + NETCHESSZX_SAVE_WIRE_B64_SIZE);
        ctx[SPECTRUM_OVL_CTX_RECOVERY_RESULT] = 0u;
        return 1u;
    }
    /* Only resumability is decided here (a played, unfinished game); WRITE
       adds role, colour and journal bits in ASM because z88dk SDCC dropped
       the stores of a conditional |= chain on this local. */
    ctx[SPECTRUM_OVL_CTX_RECOVERY_LINK] =
        (meta.ply != 0u && !(flags & NETCHESSZX_SAVE_FLAG_GAME_OVER))
            ? SPECTRUM_RECOVERY_LINK_PLAYED : 0u;
    b64_ptr = (uint16_t)b64;
    ctx[SPECTRUM_OVL_CTX_RECOVERY_BUF_LO] = (uint8_t)b64_ptr;
    ctx[SPECTRUM_OVL_CTX_RECOVERY_BUF_HI] = (uint8_t)(b64_ptr >> 8);
    return recovery_write_ovl_entry();
}
#endif

/* Entry 3: a chosen exit (menu disconnect or the peer's BYE) ends a live
   game for recovery. The newest checkpoint becomes the exact position marked
   OVER, which is never offered. Before a game the host also gets here by
   answering N to the resume offer, or by a chosen exit with the peer ready
   (its menu needs one), so the offered game is declined the same way; a
   guest outside a live game has nothing to retire. */
uint8_t recovery_retire_ovl(uint8_t *ctx) __z88dk_fastcall
{
    if (netchesszx_session_view()->game_over ||
        !(netchesszx_session_view()->game_status_active ||
          netchesszx_session_is_host())) {
        return 1u;
    }
    ctx[SPECTRUM_OVL_CTX_RECOVERY_OUT_LO] = 0u;
    ctx[SPECTRUM_OVL_CTX_RECOVERY_OUT_HI] = 0u;
    return recovery_capture_live_ovl(
        NETCHESSZX_SAVE_FLAG_ACTIVE | NETCHESSZX_SAVE_FLAG_GAME_OVER, ctx);
}

uint8_t recovery_capture_ovl(uint8_t *ctx) __z88dk_fastcall
{
    return recovery_capture_live_ovl(ctx[SPECTRUM_OVL_CTX_RECOVERY_FLAGS], ctx);
}
