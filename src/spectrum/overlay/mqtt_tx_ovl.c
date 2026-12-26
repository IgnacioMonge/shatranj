#include "spectrum/overlay/overlay_api.h"
#include "spectrum/session/mqtt_wire.h"
#include "spectrum/transport/mqtt_min.h"
#include "spectrum/transport/net.h"
#include "spectrum/config/session.h"
#include "spectrum/lowram_map.h"
#if !defined(NETCHESSZX_NEXT) && !defined(NETCHESSZX_HOST_TEST)
#define MQTT_PUBLISH_BUILDER
#include "spectrum/transport/mqtt_build.inc"
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_SPECTRANEXT)
#include "spectrum/app/time.h"

void spectrum_gui_time_changed(uint8_t dirty) __z88dk_fastcall;

void spectrum_net_runtime_set_clock(uint8_t hour, uint8_t minute, uint8_t second)
{
    if (hour >= 24u || minute >= 60u || second >= 60u) {
        return;
    }
    spectrum_time_set_clock(hour, minute, second);
    spectrum_gui_time_changed(SPECTRUM_TIME_DIRTY_CLOCK);
}

void spectrum_net_runtime_set_fat_stamp(uint16_t date, uint16_t time)
{
    (void)time;
    spectrum_time_set_fat_date(date);
}

#ifndef NETCHESSZX_NEXT
/* Classic RTC: rtc_probe.asm left seconds, minutes, hours and the FAT date
   in ctx[0..4]. */
uint8_t mqtt_tx_apply_clock_ovl(void)
{
    spectrum_net_runtime_set_clock(spectrum_overlay_context[2],
                                   spectrum_overlay_context[1],
                                   spectrum_overlay_context[0]);
    spectrum_net_runtime_set_fat_stamp(
        (uint16_t)spectrum_overlay_context[3] |
        ((uint16_t)spectrum_overlay_context[4] << 8), 0u);
    return 1u;
}
#endif
#endif

extern uint16_t mqtt_next_id;
#ifdef NETCHESSZX_NEXT
extern uint8_t setup_restart_requested;
#endif
extern char line_buf[];
extern uint8_t read_line(uint16_t frames) __z88dk_fastcall;
extern void reset_line_buf(void);
extern void net_wait_frame(void);
extern uint8_t mqtt_send_raw_packet(const uint8_t *packet, uint8_t len);

#ifdef NETCHESSZX_HOST_SESSION_TEST
extern const char *netchesszx_host_mqtt_context_text(void);
extern void netchesszx_host_mqtt_observe_route(uint8_t route);
#define MQTT_TX_CONTEXT_TEXT(ctx, lo, hi) \
    ((void)(ctx), netchesszx_host_mqtt_context_text())
#define MQTT_TX_PUBLISH(route, suffix, payload, retain) \
    (netchesszx_host_mqtt_observe_route(route), \
     mqtt_tx_publish_suffix((suffix), (payload), (retain)))
#else
#define MQTT_TX_CONTEXT_TEXT(ctx, lo, hi) \
    ((const char *)((uint16_t)(ctx)[(lo)] | ((uint16_t)(ctx)[(hi)] << 8)))
#define MQTT_TX_PUBLISH(route, suffix, payload, retain) \
    mqtt_tx_publish_suffix((suffix), (payload), (retain))
#endif

#define WAIT_SHORT 150

static const char mqtt_meta[] = "meta";

#ifdef NETCHESSZX_HOST_SESSION_TEST
#define MQTT_TX_PACKET SPECTRUM_MQTT_PACKET_SCRATCH
#else
#define MQTT_TX_PACKET ((uint8_t *)NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR)
#endif

static uint16_t mqtt_tx_alloc_id(void)
{
    uint16_t id = mqtt_next_id++;

    if (mqtt_next_id == 0u) {
        mqtt_next_id = 1u;
    }
    return id;
}

static void mqtt_tx_topic(char *out, const char *suffix)
{
    char *p;

    p = spectrum_append_text(out, "netchesszx/v1/");
    p = spectrum_append_text(p, netchesszx_mqtt_code);
    p = spectrum_append_text(p, "/");
    (void)spectrum_append_text(p, suffix);
}

static uint8_t mqtt_tx_publish_suffix(const char *suffix,
                                      const char *payload,
                                      uint8_t retain)
{
    char topic[SPECTRUM_MQTT_TOPIC_MAX + 1u];
    uint8_t len;

    mqtt_tx_topic(topic, suffix);
    len = spectrum_mqtt_publish(MQTT_TX_PACKET,
                                SPECTRUM_MQTT_PACKET_MAX,
                                mqtt_tx_alloc_id(),
                                topic,
                                payload,
                                retain);
    if (len == 0u) {
        return 0u;
    }
    return mqtt_send_raw_packet(MQTT_TX_PACKET, len);
}

#ifdef NETCHESSZX_SPECTRANEXT

uint8_t mqtt_tx_sync_time_ovl(void)
{
    return 0u;
}

uint8_t mqtt_tx_clock_retry_start_ovl(void) { return 0u; }
uint8_t mqtt_tx_clock_retry_poll_ovl(void) { return 0u; }

#else

static const char mqtt_sntp_cfg[] = "AT+CIPSNTPCFG=1,";
static const char mqtt_sntp_query[] = "AT+CIPSNTPTIME?";

/* The clock retry, the SNTP wait and the SNTP command run in hand-written
   Z80 on Classic and Next; tests/tools/test_c2asm_mqtt_clock_ovl.py runs them
   against the C below. A test may predefine 0 for the C. */
#ifndef MQTT_CLOCK_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define MQTT_CLOCK_ASM 1
#else
#define MQTT_CLOCK_ASM 0
#endif
#endif

#if MQTT_CLOCK_ASM
#if NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR == 0x3c78u
#define MTX_PKT 0x3c78
#elif NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR == 0x672bu
#define MTX_PKT 0x672b
#else
#error "MQTT_CLOCK_ASM: unknown overlay scratch address"
#endif
#define MTX_CTX NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR
/* "add a,11 / cp 25" is the timezone range, and RTC falls outside it. */
typedef char mqtt_clock_asm_contract[
    NETCHESSZX_TIMEZONE_MIN == -11 && NETCHESSZX_TIMEZONE_MAX == 13 &&
    NETCHESSZX_TIME_RTC > NETCHESSZX_TIMEZONE_MAX &&
    (uint16_t)MQTT_TX_PACKET == MTX_PKT ? 1 : -1];

/* L = timezone. Writes "AT+CIPSNTPCFG=1,<zone>" at the packet scratch, zone
   0 when out of range or RTC; HL = the end of the text. */
static char *mqtt_format_sntp_cfg_ovl(int8_t timezone) __z88dk_fastcall __naked
{
    (void)timezone;
#asm
    ld a,l
    add a,11
    cp 25
    jr c,mfs_zone
    ld l,0
mfs_zone:
    ld c,l
    push bc
    ld hl,_mqtt_sntp_cfg
    push hl
    ld hl,MTX_PKT
    push hl
    call _spectrum_append_text
    pop bc
    ld a,c
    or a
    jp p,mfs_digits
    ld (hl),0x2d
    inc hl
    neg
mfs_digits:
    ld c,a
    ld b,0
    push bc
    push hl
    call _spectrum_append_u16
    ret
#endasm
}
#else
static char *mqtt_format_sntp_cfg_ovl(int8_t timezone) __z88dk_fastcall
{
    char *p = (char *)MQTT_TX_PACKET;

    if (timezone == NETCHESSZX_TIME_RTC ||
        timezone < NETCHESSZX_TIMEZONE_MIN ||
        timezone > NETCHESSZX_TIMEZONE_MAX) {
        timezone = 0;
    }
    p = spectrum_append_text(p, mqtt_sntp_cfg);
    if (timezone < 0) {
        *p++ = '-';
        timezone = (int8_t)-timezone;
    }
    return spectrum_append_u16(p, (uint8_t)timezone);
}
#endif

#ifndef MQTT_TIME_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define MQTT_TIME_ASM 1
#else
#define MQTT_TIME_ASM 0
#endif
#endif

#if !MQTT_TIME_ASM
static uint8_t mqtt_parse_2digits_ovl(const char *p) __z88dk_fastcall
{
    uint8_t tens = (uint8_t)(p[0] - '0');

    return (uint8_t)((tens << 3) + (tens << 1) + (uint8_t)(p[1] - '0'));
}

static uint8_t mqtt_month_ovl(const char *p) __z88dk_fastcall
{
    switch (p[0]) {
    case 'A':
        return (uint8_t)(p[1] == 'p' ? 4u : 8u);
    case 'D':
        return 12u;
    case 'F':
        return 2u;
    case 'J':
        if (p[1] == 'a') {
            return 1u;
        }
        return (uint8_t)(p[2] == 'n' ? 6u : 7u);
    case 'M':
        return (uint8_t)(p[2] == 'r' ? 3u : 5u);
    case 'N':
        return 11u;
    case 'O':
        return 10u;
    case 'S':
        return 9u;
    default:
        return 0u;
    }
}
#endif

#if MQTT_TIME_ASM
static const char mqtt_epoch[] = " 1970";

/* Find "hh:mm:ss" in the SNTP answer, set the clock from it and, when the
   text around it is "Mon dd hh:mm:ss 20yy", the FAT date too. Returns 0 for
   no time, an hour past 23 or the 1970 of an unsynchronized module. */
static uint8_t mqtt_time_payload_ovl(const char *p) __z88dk_fastcall __naked
{
    (void)p;
#asm
    push hl                         ; base
mqtt_time_scan:
    ld a, (hl)
    or a
    jr z, mqtt_time_none
    push hl                         ; p
    ld e, 3
    call mqtt_time_field
    jr c, mqtt_time_next
    ld c, a                         ; hour
    call mqtt_time_colon
    jr c, mqtt_time_next
    ld b, a                         ; minute
    call mqtt_time_colon
    jr nc, mqtt_time_found
mqtt_time_next:
    pop hl
    inc hl
    jr mqtt_time_scan
mqtt_time_fail:
    pop hl
mqtt_time_none:
    pop hl
    ld l, 0
    ret
mqtt_time_found:                    ; A = second, HL = p + 8
    ld d, a
    push bc
    push de
    ld de, _mqtt_epoch
    push de
    push hl
    call _netchess_after_prefix
    ld a, h
    or l
    pop de
    pop bc
    jr nz, mqtt_time_fail
    ld a, c
    cp 24
    jr nc, mqtt_time_fail
    ld a, d
    push af
    inc sp
    push bc
    call _spectrum_net_runtime_set_clock
    pop af
    inc sp
    pop de                          ; p
    pop hl                          ; base
    call mqtt_time_date
    ld l, 1
    ret

; DE = the time found, HL = the start of the text: set the FAT date when the
; text reads "Mon dd hh:mm:ss 20yy".
mqtt_time_date:
    ex de, hl
    push hl
    or a
    sbc hl, de
    ld de, 11
    sbc hl, de
    pop hl
    ret c                           ; no room for the date before the time
    dec hl
    ld a, (hl)                      ; p[-1]
    cp 0x20
    ret nz
    dec hl
    ld a, (hl)                      ; p[-2]: the units of the day
    sub 0x30
    cp 10
    ret nc
    ld b, a
    dec hl
    ld a, (hl)                      ; p[-3]: its tens, or a space
    cp 0x20
    jr z, mqtt_time_day
    sub 0x30
    cp 10
    ret nc
    ld c, a
    add a, a
    add a, a
    add a, c
    add a, a
    add a, b
    ld b, a
mqtt_time_day:                      ; B = day
    dec hl
    ld a, (hl)                      ; p[-4]
    cp 0x20
    ret nz
    dec hl
    dec hl
    dec hl                          ; p - 7: the month
    push hl
    push bc
    call mqtt_time_month
    pop bc
    pop hl
    or a
    ret z
    ld c, a                         ; C = month
    ld de, 15
    add hl, de                      ; p + 8: " 20yy", read left to right
    ld a, (hl)
    cp 0x20
    ret nz
    inc hl
    ld a, (hl)
    cp 0x32
    ret nz
    inc hl
    ld a, (hl)
    cp 0x30
    ret nz
    inc hl
    call mqtt_time_field            ; E = 15: tens past 9 fail the range below
    ret c
    sub 20
    cp 32
    ret nc            ; FAT years 2020..2051
    add a, 40
    ld d, a                         ; D = year - 1980
    ld a, b
    dec a
    cp 31
    ret nc
    ld a, c
    cp 8
    ccf
    ld a, d
    adc a, a
    ld h, a                         ; year << 1 | month >> 3
    ld a, c
    rrca
    rrca
    rrca
    and 0xe0
    or b
    ld l, a                         ; month << 5 | day
    ld de, 0
    push de
    push hl
    call _spectrum_net_runtime_set_fat_stamp
    pop af
    pop af
    ret

; HL = ":dd" -> the field below with a tens limit of 6; CY without the colon.
mqtt_time_colon:
    ld a, (hl)
    inc hl
    cp 0x3a
    scf
    ret nz
    ld e, 6
; HL = two digits, E = limit of the tens -> A = their value, HL past them;
; CY when either is not a digit in range. Reads no further than a bad one.
mqtt_time_field:
    ld a, (hl)
    inc hl
    sub 0x30
    cp e
    ccf
    ret c
    ld d, a
    add a, a
    add a, a
    add a, d
    add a, a
    ld d, a
    ld a, (hl)
    inc hl
    sub 0x30
    cp 10
    ccf
    ret c
    add a, d
    ret

; HL = three letters -> A = the month, 0 for none, by the letters that tell
; the English names apart: a row matches on the first and then gives one
; month if another letter is its second byte and one if not (0: next row).
mqtt_time_month:
    ld d, (hl)
    inc hl
    ld c, (hl)
    inc hl
    ld b, (hl)
    ld hl, mqtt_time_months
mqtt_time_month_row:
    ld a, (hl)
    or a
    ret z
    inc hl
    cp d
    ld a, (hl)
    inc hl
    jr nz, mqtt_time_month_next
    ld e, c
    bit 7, a                        ; set: the third letter, not the second
    jr z, mqtt_time_month_letter
    ld e, b
mqtt_time_month_letter:
    and 0x7f
    cp e
    ld a, (hl)
    ret z
    inc hl
    ld a, (hl)
    or a
    ret nz
    jr mqtt_time_month_skip
mqtt_time_month_next:
    inc hl
mqtt_time_month_skip:
    inc hl
    jr mqtt_time_month_row
mqtt_time_months:
    defb 0x41, 0x70, 4, 8           ; Ap, A
    defb 0x44, 0, 12, 12            ; D
    defb 0x46, 0, 2, 2              ; F
    defb 0x4a, 0x61, 1, 0           ; Ja
    defb 0x4a, 0xee, 6, 7           ; J.n, J
    defb 0x4d, 0xf2, 3, 5           ; M.r, M
    defb 0x4e, 0, 11, 11            ; N
    defb 0x4f, 0, 10, 10            ; O
    defb 0x53, 0, 9, 9              ; S
    defb 0
#endasm
}
#else
static void mqtt_set_fat_stamp_ovl(const char *base, const char *p)
{
    uint8_t month;
    uint8_t day;
    uint8_t year;
    union {
        uint16_t word;
        uint8_t byte[2];
    } date;

    /* Not p[-4]: SDCC writes that index as 0xfffffffc and z80asm saturates
       it to 0xffff, which tested p[-1] twice. */
    if (p < base + 11u || p[-1] != ' ' || (p - 7u)[3] != ' ' ||
        p[8] != ' ' || p[9] != '2' || p[10] != '0' ||
        p[11] < '0' || p[11] > '9' ||
        p[12] < '0' || p[12] > '9') {
        return;
    }
    month = mqtt_month_ovl(p - 7u);
    if (month == 0u || p[-2] < '0' || p[-2] > '9') {
        return;
    }
    day = (uint8_t)(p[-2] - '0');
    if (p[-3] >= '0' && p[-3] <= '9') {
        day = (uint8_t)(((uint8_t)(p[-3] - '0') * 10u) + day);
    } else if (p[-3] != ' ') {
        return;
    }
    year = mqtt_parse_2digits_ovl(p + 11u);
    if (year < 20u || year > 51u || day == 0u || day > 31u) {
        return;
    }
    date.byte[0] = (uint8_t)((month << 5) | day);
    date.byte[1] = (uint8_t)(((year + 20u) << 1) | (month >> 3));
    spectrum_net_runtime_set_fat_stamp(date.word, 0u);
}

static uint8_t mqtt_time_payload_ovl(const char *p) __z88dk_fastcall
{
    const char *base = p;

    while (p[0] != '\0') {
        if (p[0] >= '0' && p[0] <= '2' &&
            p[1] >= '0' && p[1] <= '9' &&
            p[2] == ':' &&
            p[3] >= '0' && p[3] <= '5' &&
            p[4] >= '0' && p[4] <= '9' &&
            p[5] == ':' &&
            p[6] >= '0' && p[6] <= '5' &&
            p[7] >= '0' && p[7] <= '9') {
            uint8_t hour;
            uint8_t minute;
            uint8_t second;

            if (netchess_after_prefix(p + 8u, " 1970")) {
                return 0u;
            }
            hour = mqtt_parse_2digits_ovl(p);
            minute = mqtt_parse_2digits_ovl(p + 3);
            second = mqtt_parse_2digits_ovl(p + 6);
            if (hour < 24u) {
                spectrum_net_runtime_set_clock(hour, minute, second);
                mqtt_set_fat_stamp_ovl(base, p);
                return 1u;
            }
            return 0u;
        }
        ++p;
    }
    return 0u;
}
#endif

#define CLOCK_RETRY_IDLE 0u
#define CLOCK_RETRY_CONFIG 1u
#define CLOCK_RETRY_DELAY 2u
#define CLOCK_RETRY_QUERY 3u
#define CLOCK_RETRY_CONFIG_WAIT 150u
#define CLOCK_RETRY_QUERY_WAIT 150u
#define CLOCK_RETRY_SETTLE_WAIT 100u
#define CLOCK_RETRY_REPEAT_WAIT 50u
#define CLOCK_RETRY_QUERY_COUNT 3u

typedef struct mqtt_clock_retry_state {
    uint16_t ticks;
    uint8_t phase;
    uint8_t queries;
} mqtt_clock_retry_state_t;

#if MQTT_CLOCK_ASM
typedef char mqtt_clock_retry_asm_contract[
    offsetof(mqtt_clock_retry_state_t, ticks) == 0 &&
    offsetof(mqtt_clock_retry_state_t, phase) == 2 &&
    offsetof(mqtt_clock_retry_state_t, queries) == 3 &&
    CLOCK_RETRY_IDLE == 0 && CLOCK_RETRY_CONFIG == 1 &&
    CLOCK_RETRY_DELAY == 2 && CLOCK_RETRY_QUERY == 3 &&
    CLOCK_RETRY_CONFIG_WAIT == 150 && CLOCK_RETRY_QUERY_WAIT == 150 &&
    CLOCK_RETRY_SETTLE_WAIT == 100 && CLOCK_RETRY_REPEAT_WAIT == 50 &&
    CLOCK_RETRY_QUERY_COUNT == 3 ? 1 : -1];

/* HL = the AT command: clear line_buf, send it and CRLF. L = 1 when both
   went out, else 0. */
static uint8_t mqtt_send_at_ovl(const char *cmd) __z88dk_fastcall __naked
{
    (void)cmd;
#asm
    push hl
    call _reset_line_buf
    pop hl
    call _spectrum_uart_send_string
    ld a,l
    or a
    ret z
    call _spectrum_uart_send_crlf
    ld a,l
    or a
    ret z
    ld l,1
    ret
#endasm
}

/* HL = frames: read lines until one sets the clock (L = 1) or the frames
   run out, then L = spectrum_net_runtime_clock_ready(). mqtt_capture_time
   gives L = 1 when line_buf holds "+CIPSNTPTIME:" with a usable time. */
static uint8_t mqtt_wait_time_ovl(uint16_t frames) __z88dk_fastcall __naked
{
    (void)frames;
#asm
mwt_loop:
    ld a,h
    or l
    jp z,_spectrum_net_runtime_clock_ready
    dec hl
    push hl
    ld hl,1
    call _read_line
    ld a,l
    or a
    call nz,mqtt_capture_time
    ld a,l
    or a
    pop hl
    jr z,mwt_frame
    ld l,1
    ret
mwt_frame:
    push hl
    call _net_wait_frame
    pop hl
    jr mwt_loop
mqtt_capture_time:
    ld hl,mqtt_sntp_token
    push hl
    ld hl,_line_buf
    push hl
    call _netchess_after_prefix
    ld a,h
    or l
    jp nz,_mqtt_time_payload_ovl
    ld l,a
    ret
mqtt_sntp_token:
    DEFM "+CIPSNTPTIME:"
    DEFB 0
#endasm
}

/* The state sits at the address in ctx[0..1]. Phase 0 clears it, then
   the SNTP configuration goes out; on success CONFIG waits 150 frames. */
uint8_t mqtt_tx_clock_retry_start_ovl(void) __naked
{
#asm
    ld hl,(MTX_CTX)
    push hl
    inc hl
    inc hl
    ld (hl),0
    ld a,(_netchesszx_timezone)
    ld l,a
    call _mqtt_format_sntp_cfg_ovl
    ld hl,MTX_PKT
    call _mqtt_send_at_ovl
    pop de
    ld a,l
    or a
    ret z
    ex de,hl
    ld (hl),150
    inc hl
    ld (hl),0
    inc hl
    ld (hl),a
    inc hl
    ld (hl),0
    ld l,a
    ret
#endasm
}

/* One frame of the retry. L = 1 while it goes on, 0 once idle. */
uint8_t mqtt_tx_clock_retry_poll_ovl(void) __naked
{
#asm
    ld hl,(MTX_CTX)
    inc hl
    inc hl
    ld a,(hl)
    or a
    jr z,mcr_ret
    dec hl
    dec hl
    cp 2
    jr nz,mcr_read
; DELAY: count down, then query.
    call mcr_tick
    jr nz,mcr_one
    push hl
    ld hl,_mqtt_sntp_query
    call _mqtt_send_at_ovl
    ld a,l
    pop hl
    inc hl
    inc hl
    or a
    jr z,mcr_idle
    inc hl
    inc (hl)
    dec hl
    ld (hl),3
    ld de,150
    jr mcr_ticks
mcr_read:
    push hl
    ld hl,0
    call _read_line
    ld a,l
    or a
    jr z,mcr_count
    pop hl
    push hl
    inc hl
    inc hl
    ld a,(hl)
    dec a
    jr nz,mcr_capture
; CONFIG: an OK starts the settle delay.
    ld hl,mcr_ok
    push hl
    ld hl,_line_buf
    push hl
    call _netchess_after_prefix
    ld a,h
    or l
    jr z,mcr_count
    pop hl
    ld de,100
    jr mcr_delay
mcr_capture:
    call mqtt_capture_time
    ld a,l
    or a
    jr z,mcr_count
    pop hl
    inc hl
    inc hl
    jr mcr_idle
mcr_count:
    pop hl
    call mcr_tick
    jr nz,mcr_one
    inc hl
    inc hl
    ld a,(hl)
    dec a
    jr z,mcr_idle
    inc hl
    ld a,(hl)
    dec hl
    cp 3
    jr z,mcr_idle
    dec hl
    dec hl
    ld de,50
; HL = the state, DE = frames: wait in DELAY.
mcr_delay:
    inc hl
    inc hl
    ld (hl),2
; HL = the phase, DE = frames.
mcr_ticks:
    dec hl
    ld (hl),d
    dec hl
    ld (hl),e
mcr_one:
    ld l,1
    ret
; HL = the phase.
mcr_idle:
    xor a
    ld (hl),a
mcr_ret:
    ld l,a
    ret
; HL = the state: ticks - 1, Z when it reaches 0. HL survives.
mcr_tick:
    ld e,(hl)
    inc hl
    ld d,(hl)
    dec de
    ld (hl),d
    dec hl
    ld (hl),e
    ld a,d
    or e
    ret
mcr_ok:
    DEFM "OK"
    DEFB 0
#endasm
}
#else
static uint8_t mqtt_capture_time_ovl(void)
{
    /* ATE0 lines start with the response token; mqtt_time_payload_ovl still
       scans its payload, so only leading garbage before the token is lost. */
    const char *p = netchess_after_prefix(line_buf, "+CIPSNTPTIME:");

    if (p == 0) {
        return 0u;
    }
    return mqtt_time_payload_ovl(p);
}

static uint8_t mqtt_send_at_ovl(const char *cmd) __z88dk_fastcall
{
    reset_line_buf();
    return (uint8_t)(spectrum_uart_send_string(cmd) &&
                     spectrum_uart_send_crlf());
}

static mqtt_clock_retry_state_t *mqtt_clock_retry_state_ovl(void)
{
#ifdef NETCHESSZX_HOST_TEST
    extern char *spectrum_net_payload_scratch(void);
    return (mqtt_clock_retry_state_t *)spectrum_net_payload_scratch();
#else
    uint16_t addr = (uint16_t)spectrum_overlay_context[0] |
                    ((uint16_t)spectrum_overlay_context[1] << 8);

    return (mqtt_clock_retry_state_t *)addr;
#endif
}

static uint8_t mqtt_clock_retry_query_ovl(
    mqtt_clock_retry_state_t *state) __z88dk_fastcall
{
    if (!mqtt_send_at_ovl(mqtt_sntp_query)) {
        state->phase = CLOCK_RETRY_IDLE;
        return 0u;
    }
    ++state->queries;
    state->ticks = CLOCK_RETRY_QUERY_WAIT;
    state->phase = CLOCK_RETRY_QUERY;
    return 1u;
}

uint8_t mqtt_tx_clock_retry_start_ovl(void)
{
    mqtt_clock_retry_state_t *state = mqtt_clock_retry_state_ovl();

    state->phase = CLOCK_RETRY_IDLE;
    (void)mqtt_format_sntp_cfg_ovl(netchesszx_timezone);
    if (!mqtt_send_at_ovl((const char *)MQTT_TX_PACKET)) {
        return 0u;
    }
    state->ticks = CLOCK_RETRY_CONFIG_WAIT;
    state->queries = 0u;
    state->phase = CLOCK_RETRY_CONFIG;
    return 1u;
}

uint8_t mqtt_tx_clock_retry_poll_ovl(void)
{
    mqtt_clock_retry_state_t *state = mqtt_clock_retry_state_ovl();

    if (state->phase == CLOCK_RETRY_IDLE) {
        return 0u;
    }
    if (state->phase == CLOCK_RETRY_DELAY) {
        if (--state->ticks != 0u) {
            return 1u;
        }
        return mqtt_clock_retry_query_ovl(state);
    }
    if (read_line(0u)) {
        if (state->phase == CLOCK_RETRY_CONFIG) {
            if (netchess_after_prefix(line_buf, "OK") != 0) {
                state->ticks = CLOCK_RETRY_SETTLE_WAIT;
                state->phase = CLOCK_RETRY_DELAY;
                return 1u;
            }
        } else if (mqtt_capture_time_ovl()) {
            state->phase = CLOCK_RETRY_IDLE;
            return 0u;
        }
    }
    if (--state->ticks != 0u) {
        return 1u;
    }
    if (state->phase == CLOCK_RETRY_CONFIG ||
        state->queries == CLOCK_RETRY_QUERY_COUNT) {
        state->phase = CLOCK_RETRY_IDLE;
        return 0u;
    }
    state->ticks = CLOCK_RETRY_REPEAT_WAIT;
    state->phase = CLOCK_RETRY_DELAY;
    return 1u;
}

static uint8_t mqtt_wait_time_ovl(uint16_t frames) __z88dk_fastcall
{
    while (frames-- != 0u) {
        if (read_line(1u) && mqtt_capture_time_ovl()) {
            return 1u;
        }
        net_wait_frame();
    }
    return spectrum_net_runtime_clock_ready();
}
#endif

#ifdef NETCHESSZX_NEXT
#ifdef NETCHESSZX_HOST_TEST
/* Host MQTT parity replaces the firmware RTC call, not the Next routing path. */
uint8_t next_rtc_sync_time(void);
#else
#include "spectrum/transport/msdos_time.h"

typedef char next_rtc_time_const_check[NETCHESSZX_TIME_RTC == 127 ? 1 : -1];

/* NextZXOS RTC via RST 8: M_DRVAPI 0x92 first, M_GETDATE 0x8E as backup.
   reset_line_buf() zeroes line_buf[0..5]; a failed call leaves date 0, which
   msdos_time_valid rejects — no success flag needed. Kept __naked so inline
   defb opcodes do not trip SDCC's peephole instruction-size parser (info 218). */
static uint8_t next_rtc_sync_time(void) __naked
{
    (void)msdos_time_valid;
#asm
    call _reset_line_buf
    push ix
    push iy
    ld iy, 0x5C3A
    xor a
    ld b, a
    ld c, a
    ld d, a
    ld e, a
    ld h, a
    ld l, a
#ifdef NETCHESSZX_NEXT_BANKING
    defb 0xed, 0x91, 0x51, 0xff
#endif
    rst 8
    defb 0x92
#ifdef NETCHESSZX_NEXT_BANKING
    defb 0xed, 0x91, 0x51, 0x20
#endif
    jr nc, next_rtc_store
    ld iy, 0x5C3A
#ifdef NETCHESSZX_NEXT_BANKING
    defb 0xed, 0x91, 0x51, 0xff
#endif
    rst 8
    defb 0x8E
#ifdef NETCHESSZX_NEXT_BANKING
    defb 0xed, 0x91, 0x51, 0x20
#endif
    jr c, next_rtc_done
next_rtc_store:
    ld (_line_buf), bc
    ld (_line_buf + 2), de
next_rtc_done:
    pop iy
    pop ix
    ld a, (_netchesszx_timezone)
    cp 0x7f
    ld d, 1
    jr z, next_rtc_apply
    dec d
next_rtc_apply:
    ld bc, (_line_buf + 2)
    ld hl, (_line_buf)
    push de
    inc sp
    push bc
    push hl
    call _msdos_time_valid
    pop af
    pop af
    inc sp
    ret
#endasm
}
#endif
#endif

uint8_t mqtt_tx_sync_time_ovl(void)
{
    uint8_t i;
    int8_t timezone = netchesszx_timezone;
    char *p;
    char *numeric_end;

#ifdef NETCHESSZX_NEXT
    {
        uint8_t rtc_selected = (uint8_t)(timezone == NETCHESSZX_TIME_RTC);

        if (next_rtc_sync_time()) {
            netchesszx_rtc_available = 1u;
            if (rtc_selected) {
                return 1u;
            }
        } else {
            netchesszx_rtc_available = 0u;
        }
        if (rtc_selected) {
            timezone = netchesszx_timezone_last;
            netchesszx_timezone = timezone;
        }
        /* Offline cold-boot probe (SETUP_LINK_OFFLINE_BIT): never stall on SNTP AT. */
        if (setup_restart_requested & 0x02u) {
            return 0u;
        }
    }
#endif
    numeric_end = mqtt_format_sntp_cfg_ovl(timezone);
    p = numeric_end;
    p = spectrum_append_text(p, ",\"pool.ntp.org\",\"time.google.com\"");
    (void)p;
    if (!spectrum_net_at_cmd((const char *)MQTT_TX_PACKET, WAIT_SHORT)) {
        *numeric_end = '\0';
        (void)spectrum_net_at_cmd((const char *)MQTT_TX_PACKET, WAIT_SHORT);
    }

    spectrum_net_guard_wait(100u);
    for (i = 0u; i < 3u; ++i) {
        if (!mqtt_send_at_ovl(mqtt_sntp_query)) {
            return 0u;
        }
        if (mqtt_wait_time_ovl(WAIT_SHORT)) {
            return 1u;
        }
        spectrum_net_guard_wait(50u);
    }
    return 0u;
}
#endif

static uint8_t mqtt_tx_publish_flags_ovl(uint8_t flags, const char *payload)
    NETCHESSZX_CALLEE
{
    uint8_t route = (uint8_t)(flags & NETCHESSZX_MQTT_TX_ROUTE_MASK);
    const char *suffix;

    switch (route) {
    case NETCHESSZX_SESSION_ROUTE_CONTROL:
    case NETCHESSZX_SESSION_ROUTE_META:
        suffix = mqtt_meta;
        break;
    case NETCHESSZX_SESSION_ROUTE_PRESENCE:
        suffix = spectrum_net_mqtt_presence_suffix();
        break;
    case NETCHESSZX_SESSION_ROUTE_PRESENCE_PEER:
        suffix = spectrum_net_mqtt_peer_presence_suffix();
        break;
    case NETCHESSZX_SESSION_ROUTE_ACK:
        suffix = spectrum_net_mqtt_out_ack_suffix();
        break;
    case NETCHESSZX_SESSION_ROUTE_GAME:
        suffix = spectrum_net_mqtt_side_suffix(0u);
        break;
    default:
        return 0u;
    }
    return MQTT_TX_PUBLISH(
        route, suffix, payload,
        (uint8_t)((flags & NETCHESSZX_MQTT_TX_RETAIN) != 0u));
}

uint8_t mqtt_tx_send_text_ovl(uint8_t *ctx) __z88dk_fastcall
{
    const char *payload = MQTT_TX_CONTEXT_TEXT(
        ctx, NETCHESSZX_MQTT_TX_CTX_PAYLOAD_LO,
        NETCHESSZX_MQTT_TX_CTX_PAYLOAD_HI);
    uint8_t flags = ctx[NETCHESSZX_MQTT_TX_CTX_FLAGS];
    return mqtt_tx_publish_flags_ovl(flags, payload);
}

uint8_t mqtt_tx_publish_setup_ovl(uint8_t *ctx) __z88dk_fastcall
{
    char setup[32];
    uint8_t mode = ctx[NETCHESSZX_MQTT_TX_CTX_FLAGS];

    if (mode == NETCHESSZX_SESSION_MQTT_SETUP_CLEAR) {
        setup[0] = '\0';
    } else {
        spectrum_net_mqtt_setup_payload(setup);
    }
    return MQTT_TX_PUBLISH(
        NETCHESSZX_SESSION_ROUTE_META, mqtt_meta, setup,
        (uint8_t)(mode != NETCHESSZX_SESSION_MQTT_SETUP_LIVE));
}

#include "spectrum/session/mqtt_tx_actions_ovl.c"
