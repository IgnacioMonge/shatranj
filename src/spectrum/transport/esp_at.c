#include "spectrum/transport/esp_at.h"

#include "spectrum/platform/net_runtime.h"
#include "spectrum/platform/platform.h"
#include "spectrum/transport/net.h"
#include "spectrum/lowram_map.h"
#ifndef NETCHESSZX_HOST_TEST
#include "spectrum/overlay/overlay.h"
#endif

#include <string.h>
#include "common/text.h"


#ifndef NETCHESSZX_TZ
#define NETCHESSZX_TZ 0
#endif

#define LINE_MAX SPECTRUM_NET_LINE_MAX
#define WAIT_SHORT 150
#define WAIT_MED 500
#define WAIT_INIT_CMD 30
#define UART_DRAIN_BUDGET 255u
#define LAST_IP_SIZE NETCHESSZX_LOWRAM_LAST_IP_SIZE
#define LAST_IP_TEXT_SIZE (LAST_IP_SIZE - 2u)
#define LAST_IP_RECOVERY_STATE (LAST_IP_SIZE - 1u)
#define RECOVERY_AVAILABLE 1u
#ifdef NETCHESSZX_NEXT
#define ESCAPE_GUARD_FRAMES 66u
#else
#define ESCAPE_GUARD_FRAMES 55u
#endif

/* Resident ABI for DIRECT/MQTT overlays. Keep out of esp_at.h; app/session use
   accessors only. */
#ifdef NETCHESSZX_CLASSIC_BOOT
/* Above the IM2 table (overlay_loader.asm DEFS 48); the capsule zeroes it. */
extern char line_buf[LINE_MAX];
typedef char line_buf_high_check[LINE_MAX == 48 ? 1 : -1];
#else
char line_buf[LINE_MAX];
#endif
#ifdef NETCHESSZX_FIXED_LOW_RAM
__at(NETCHESSZX_LOWRAM_LAST_IP_ADDR) char last_ip[LAST_IP_SIZE];
#else
char last_ip[LAST_IP_SIZE];
#endif
uint8_t line_pos;
#ifndef ESP_AT_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_SPECTRANEXT)
#define ESP_AT_ASM 1
#else
#define ESP_AT_ASM 0
#endif
#endif

#if ESP_AT_ASM
typedef char esp_at_asm_contract[
    LINE_MAX == 48u &&
    WAIT_INIT_CMD == 30 &&
    LAST_IP_SIZE == 18u &&
    LAST_IP_TEXT_SIZE == 16u &&
    LAST_IP_RECOVERY_STATE == 17u &&
#ifdef NETCHESSZX_NEXT
    ESCAPE_GUARD_FRAMES == 66u &&
#else
    ESCAPE_GUARD_FRAMES == 55u &&
#endif
    '"' == 0x22 &&
    sizeof(const char *) == 2u &&
    sizeof(uint16_t) == 2u &&
    sizeof(uint8_t) == 1u ? 1 : -1];
#else
static const char at_ate0[] = "ATE0";
static const char spectrum_net_at_cipclose[] = "AT+CIPCLOSE";
static const char spectrum_net_at_cipmode_0[] = "AT+CIPMODE=0";
static const char spectrum_net_at_cipmux_0[] = "AT+CIPMUX=0";
static const char spectrum_net_at_cipserver_0[] = "AT+CIPSERVER=0";
#endif

void net_wait_frame(void)
{
    spectrum_net_runtime_wait_frame();
}

#if ESP_AT_ASM
void reset_line_buf(void) __naked
{
#asm
    xor a
    ld (_line_pos),a
    ld hl,_line_buf
    ld b,6
erlb_zero:
    ld (hl),a
    inc hl
    djnz erlb_zero
    ret
#endasm
}
#else
void reset_line_buf(void)
{
    line_pos = 0u;
    memset(line_buf, 0, 6u);
}
#endif

#ifndef NETCHESSZX_SDCC_IY
const char *spectrum_net_last_ip(void)
{
    return last_ip;
}
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
typedef char read_line_native_contract[
    LINE_MAX == 48u && UART_DRAIN_BUDGET == 255u ? 1 : -1];
/* C body below: HL = frames, returns L. The frame count stays on the stack;
   every call into C may clobber AF/BC/DE/HL. */
uint8_t read_line(uint16_t frames) NETCHESSZX_FASTCALL __naked
{
    (void)frames;
#asm
    push hl
    ld b,255
read_line_byte:
    push bc
    call _spectrum_uart_ready
    pop bc
    ld a,l
    or a
    jr z,read_line_idle
    push bc
    call _spectrum_uart_read
    pop bc
    ld a,l
    cp 13
    jr z,read_line_next
    ld c,a
    ld a,(_line_pos)
    ld e,a
    ld d,0
    ld hl,_line_buf
    add hl,de
    ld a,c
    cp 10
    jr z,read_line_newline
    ld a,e
    cp 47
    jr nc,read_line_overflow
    ld (hl),c
    inc a
    jr read_line_set_pos
read_line_overflow:
    ld a,48
read_line_set_pos:
    ld (_line_pos),a
read_line_next:
    djnz read_line_byte
read_line_idle:
#endasm
#ifdef NETCHESSZX_NEXT
#asm
    call _spectrum_uart_error
    ld a,l
    or a
    jr nz,read_line_error
#endasm
#endif
#asm
    pop hl
    ld a,h
    or l
    ret z
    dec hl
    push hl
    call _net_wait_frame
    pop hl
    ld a,h
    or l
    jr nz,_read_line
    ret
read_line_newline:
    ld a,e
    cp 48
    jr z,read_line_reset
    or a
    jr z,read_line_next
    ld (hl),d
    ld a,d
    ld (_line_pos),a
    pop hl
#endasm
#ifdef NETCHESSZX_NEXT
#asm
    call _spectrum_uart_error
    ld a,l
    or a
    ld l,1
    ret z
    dec l
    ret
read_line_error:
    pop hl
    call _reset_line_buf
    ld l,0
    ret
#endasm
#else
#asm
    ld l,1
    ret
#endasm
#endif
#asm
read_line_reset:
    push bc
    call _reset_line_buf
    pop bc
    jr read_line_next
#endasm
}
#else
uint8_t read_line(uint16_t frames) NETCHESSZX_FASTCALL
{
    for (;;) {
        uint8_t budget = UART_DRAIN_BUDGET;

        while (budget-- != 0u && spectrum_uart_ready()) {
            uint8_t c = spectrum_uart_read();

            if (c == '\r') {
                continue;
            }
            if (c == '\n') {
                if (line_pos == LINE_MAX) {
                    reset_line_buf();
                    continue;
                }
                if (line_pos != 0u) {
                    line_buf[line_pos] = '\0';
                    line_pos = 0u;
#ifdef NETCHESSZX_NEXT
                    return (uint8_t)(spectrum_uart_error() == 0u);
#else
                    return 1u;
#endif
                }
                continue;
            }
            if (line_pos < (LINE_MAX - 1u)) {
                line_buf[line_pos++] = (char)c;
            } else {
                line_pos = LINE_MAX;
            }
        }
#ifdef NETCHESSZX_NEXT
        if (spectrum_uart_error()) {
            reset_line_buf();
            return 0u;
        }
#endif
        if (frames == 0u) {
            return 0u;
        }
        --frames;
        net_wait_frame();
        if (frames == 0u) {
            return 0u;
        }
    }
}
#endif

#ifdef NETCHESSZX_SDCC_IY
uint8_t netchesszx_asm_line_has(const char *needle) NETCHESSZX_FASTCALL;
#define line_has netchesszx_asm_line_has
#else
static uint8_t line_has(const char *needle) NETCHESSZX_FASTCALL
{
    return netchess_after_prefix(line_buf, needle) != 0;
}
#endif

#if ESP_AT_ASM
static void capture_ip_from_line(void) __naked
{
#asm
    EXTERN _netchess_after_prefix
    ld hl,ecip_prefix
    push hl
    ld hl,_line_buf
    push hl
    call _netchess_after_prefix
    ld a,h
    or l
    ret z
    ld de,_last_ip
    ld b,15
ecip_copy:
    ld a,(hl)
    or a
    jr z,ecip_term
    cp 0x22
    jr z,ecip_term
    ld (de),a
    inc hl
    inc de
    djnz ecip_copy
ecip_term:
    xor a
    ld (de),a
    ld hl,ecip_zero_ip
    push hl
    ld hl,_last_ip
    push hl
    call _netchess_after_prefix
    ld a,h
    or l
    ret z
    xor a
    ld (_last_ip),a
    ret
ecip_prefix:
    defm "+CIFSR:STAIP,"
    defb 0x22,0
ecip_zero_ip:
    defm "0.0.0.0",0
#endasm
}
#else
static void capture_ip_from_line(void)
{
    const char *q = netchess_after_prefix(line_buf, "+CIFSR:STAIP,\"");
    uint8_t n;

    if (q == 0) {
        return;
    }

    n = 0u;
    while (*q != '\0' && *q != '"' && n + 1u < LAST_IP_TEXT_SIZE) {
        last_ip[n++] = *q++;
    }
    last_ip[n] = '\0';
    if (netchess_after_prefix(last_ip, "0.0.0.0") != 0) {
        last_ip[0] = '\0';
    }
}
#endif

#ifdef NETCHESSZX_HOST_TEST
#include "spectrum/transport/msdos_time.h"
#endif

#ifdef NETCHESSZX_HOST_TEST
static void test_set_line(const char *line)
{
    uint8_t n = 0u;

    reset_line_buf();
    while (line[n] != '\0' && n + 1u < LINE_MAX) {
        line_buf[n] = line[n];
        ++n;
    }
    line_buf[n] = '\0';
}

void netchesszx_esp_at_test_capture_ip(const char *line)
{
    test_set_line(line);
    capture_ip_from_line();
}

void netchesszx_esp_at_test_recovery_begin(void)
{
    last_ip[LAST_IP_RECOVERY_STATE] = RECOVERY_AVAILABLE;
}

uint8_t netchesszx_esp_at_test_capture_msdos_time(uint16_t date,
                                                  uint16_t time)
{
    return msdos_time_valid(date, time, 1u);
}

uint8_t netchesszx_esp_at_test_validate_msdos_time(uint16_t date,
                                                   uint16_t time,
                                                   uint8_t apply)
{
    return msdos_time_valid(date, time, apply);
}
#endif

#if ESP_AT_ASM
static uint8_t wait_for_ok(uint16_t frames) NETCHESSZX_FASTCALL __naked
{
    (void)frames;
#asm
    EXTERN _netchesszx_asm_line_has
ewfo_loop:
    ld a,h
    or l
    ret z
    dec hl
    push hl
    ld hl,1
    call _read_line
    ld a,l
    or a
    jr z,ewfo_next
    call _capture_ip_from_line
    ld hl,ewfo_ok
    call ewfo_check
    jr nz,ewfo_ret1
    ld hl,ewfo_ready
    call ewfo_check
    jr nz,ewfo_ret1
    ld hl,ewfo_error
    call ewfo_check
    jr nz,ewfo_ret0
    ld hl,ewfo_fail
    call ewfo_check
    jr nz,ewfo_ret0
    ld hl,ewfo_closed
    call ewfo_check
    jr nz,ewfo_ret0
ewfo_next:
    pop hl
    jr ewfo_loop
ewfo_ret1:
    pop hl
    ld l,1
    ret
ewfo_ret0:
    pop hl
    ld l,0
    ret
ewfo_check:
    call _netchesszx_asm_line_has
    ld a,l
    or a
    ret
ewfo_ok:
    defm "OK",0
ewfo_ready:
    defm "ready",0
ewfo_error:
    defm "ERROR",0
ewfo_fail:
    defm "FAIL",0
ewfo_closed:
    defm "CLOSED",0
#endasm
}
#else
static uint8_t wait_for_ok(uint16_t frames) NETCHESSZX_FASTCALL
{
    while (frames-- != 0u) {
        if (!read_line(1u)) {
            continue;
        }

        capture_ip_from_line();
        if (line_has("OK") || line_has("ready")) {
            return 1u;
        }
        if (line_has("ERROR") || line_has("FAIL") ||
            line_has("CLOSED")) {
            return 0u;
        }
    }
    return 0u;
}
#endif

#if defined(NETCHESSZX_SPECTRANEXT) || defined(NETCHESSZX_HOST_TEST)
#include "spectrum/transport/esp_prompt.inc"
#endif

#if ESP_AT_ASM
uint8_t spectrum_net_at_cmd(const char *cmd, uint16_t frames)
    NETCHESSZX_CALLEE __naked
{
    (void)cmd;
    (void)frames;
#asm
    pop bc
    pop hl
    pop de
    push bc
    push de
    push hl
    call _reset_line_buf
    pop hl
    call _spectrum_uart_send_string
    ld a,l
    or a
    jr z,eatc_fail
    call _spectrum_uart_send_crlf
    ld a,l
    or a
    jr z,eatc_fail
    pop hl
    jp _wait_for_ok
eatc_fail:
    pop hl
    ld l,0
    ret
#endasm
}

void spectrum_net_guard_wait(uint16_t frames) NETCHESSZX_FASTCALL __naked
{
    (void)frames;
#asm
egw_loop:
    ld a,h
    or l
    ret z
    dec hl
    push hl
    call _net_wait_frame
    pop hl
    jr egw_loop
#endasm
}

static void drop_rx_available(uint16_t cap) NETCHESSZX_FASTCALL __naked
{
    (void)cap;
#asm
edra_loop:
    ld a,h
    or l
    jr z,edra_done
    dec hl
    push hl
    call _spectrum_uart_ready
    ld a,l
    or a
    jr z,edra_pop_done
    call _spectrum_uart_read
    pop hl
    jr edra_loop
edra_pop_done:
    pop hl
edra_done:
    jp _reset_line_buf
#endasm
}

static void flush_all_rx_buffers(void) __naked
{
#asm
    ld hl,510
    jp _drop_rx_available
#endasm
}

static void wait_drain(uint8_t frames) NETCHESSZX_FASTCALL __naked
{
    (void)frames;
#asm
ewd_loop:
    ld a,l
    or a
    ret z
    dec l
    push hl
    call _net_wait_frame
    ld hl,255
    call _drop_rx_available
    pop hl
    jr ewd_loop
#endasm
}

static void escape_transparent_mode(void) __naked
{
#ifdef NETCHESSZX_NEXT
#asm
    ld l,66
#endasm
#else
#asm
    ld l,55
#endasm
#endif
#asm
    call _wait_drain
    ld hl,eesc_plus
    call _spectrum_uart_send_string
#endasm
#ifdef NETCHESSZX_NEXT
#asm
    ld l,66
#endasm
#else
#asm
    ld l,55
#endasm
#endif
#asm
    call _wait_drain
    jp _flush_all_rx_buffers
eesc_plus:
    defm "+++",0
#endasm
}

static void hard_at_cmd(const char *cmd) NETCHESSZX_FASTCALL __naked
{
    (void)cmd;
#asm
    ld de,30
    push de
    push hl
    call _spectrum_net_at_cmd
    jp _reset_line_buf
#endasm
}

uint8_t spectrum_net_ensure_command_mode(void) __naked
{
#asm
    ld hl,10
    call _spectrum_net_guard_wait
    call _spectrum_uart_init
#endasm
#ifdef NETCHESSZX_NEXT
#asm
    ld hl,1
    call _spectrum_uart_flush
#endasm
#endif
#asm
    call _flush_all_rx_buffers
    ld hl,8
    push hl
    ld hl,eecm_at
    push hl
    call _spectrum_net_at_cmd
    ld a,l
    or a
    jr nz,eecm_ret1
    call _escape_transparent_mode
    ld hl,eecm_cipmode_0
    call _hard_at_cmd
    ld hl,eecm_cipclose
    call _hard_at_cmd
    ld hl,eecm_ate0
    call _hard_at_cmd
    ld hl,eecm_cipserver_0
    call _hard_at_cmd
    ld hl,eecm_cipmux_0
    call _hard_at_cmd
#endasm
#ifdef NETCHESSZX_NEXT
#asm
    call eecm_at_180
    ld a,l
    or a
    jr nz,eecm_ret1
    ld hl,_last_ip + 17
    ld a,(hl)
    or a
    jr nz,eecm_hard_reset
    ld l,0
    ret
eecm_hard_reset:
    ld (hl),0
    call _spectrum_uart_hard_reset
    call _spectrum_uart_init
    ld hl,25
    call _spectrum_uart_flush
    call _flush_all_rx_buffers
#endasm
#endif
#asm
eecm_at_180:
    ld hl,180
    push hl
    ld hl,eecm_at
    push hl
    call _spectrum_net_at_cmd
    ret
eecm_ret1:
    ld l,1
    ret
eecm_at:
    defm "AT",0
eecm_cipmode_0:
    defm "AT+CIPMODE=0",0
eecm_cipclose:
    defm "AT+CIPCLOSE",0
eecm_ate0:
    defm "ATE0",0
eecm_cipserver_0:
    defm "AT+CIPSERVER=0",0
eecm_cipmux_0:
    defm "AT+CIPMUX=0",0
    PUBLIC _spectrum_net_at_cipmode_0
    PUBLIC _spectrum_net_at_cipclose
    PUBLIC _spectrum_net_at_cipserver_0
    PUBLIC _spectrum_net_at_cipmux_0
    defc _spectrum_net_at_cipmode_0 = eecm_cipmode_0
    defc _spectrum_net_at_cipclose = eecm_cipclose
    defc _spectrum_net_at_cipserver_0 = eecm_cipserver_0
    defc _spectrum_net_at_cipmux_0 = eecm_cipmux_0
#endasm
}
#else
uint8_t spectrum_net_at_cmd(const char *cmd, uint16_t frames)
    NETCHESSZX_CALLEE
{
    reset_line_buf();
    /* TX timeout means a truncated command on the wire: fail now instead of
       waiting frames for an OK that cannot come. */
    if (!spectrum_uart_send_string(cmd) || !spectrum_uart_send_crlf()) {
        return 0u;
    }
    return wait_for_ok(frames);
}

void spectrum_net_guard_wait(uint16_t frames) NETCHESSZX_FASTCALL
{
    while (frames-- != 0u) {
        net_wait_frame();
    }
}

static void drop_rx_available(uint16_t cap) NETCHESSZX_FASTCALL
{
    while (cap-- != 0u && spectrum_uart_ready()) {
        (void)spectrum_uart_read();
    }
    reset_line_buf();
}

static void flush_all_rx_buffers(void)
{
    drop_rx_available(510u);
}

static void wait_drain(uint8_t frames) NETCHESSZX_FASTCALL
{
    while (frames-- != 0u) {
        net_wait_frame();
        drop_rx_available(255u);
    }
}

static void escape_transparent_mode(void)
{
    wait_drain(ESCAPE_GUARD_FRAMES);
    spectrum_uart_send_string("+++");
    wait_drain(ESCAPE_GUARD_FRAMES);
    flush_all_rx_buffers();
}

static void hard_at_cmd(const char *cmd) NETCHESSZX_FASTCALL
{
    (void)spectrum_net_at_cmd(cmd, WAIT_INIT_CMD);
    reset_line_buf();
}

uint8_t spectrum_net_ensure_command_mode(void)
{
    spectrum_net_guard_wait(10u);
    /* New command-mode recovery owns clearing UartZX's TX failure latch. */
    spectrum_uart_init();
#ifdef NETCHESSZX_NEXT
    spectrum_uart_flush(1u); /* the RX latch blocks every AT until an explicit discard */
#endif
    flush_all_rx_buffers();
    if (spectrum_net_at_cmd("AT", 8u)) {
        return 1u;
    }
    escape_transparent_mode();
    hard_at_cmd(spectrum_net_at_cipmode_0);
    hard_at_cmd(spectrum_net_at_cipclose);
    hard_at_cmd(at_ate0);
    hard_at_cmd(spectrum_net_at_cipserver_0);
    hard_at_cmd(spectrum_net_at_cipmux_0);

#ifdef NETCHESSZX_NEXT
    if (spectrum_net_at_cmd("AT", 180u)) {
        return 1u;
    }
    /* A connection attempt may need this soft escape path more than once.
       Bound only the expensive physical reset, not command-mode recovery. */
    if (last_ip[LAST_IP_RECOVERY_STATE] == 0u) {
        return 0u;
    }
    /* Consume the attempt's sole hard-reset budget before pulsing hardware. */
    last_ip[LAST_IP_RECOVERY_STATE] = 0u;
    spectrum_uart_hard_reset();
    spectrum_uart_init();
    spectrum_uart_flush(25u);
    flush_all_rx_buffers();
    return spectrum_net_at_cmd("AT", 180u);
#else
    return spectrum_net_at_cmd("AT", 180u);
#endif
}
#endif

#if !defined(NETCHESSZX_NEXT) && !defined(NETCHESSZX_SPECTRANEXT)
uint8_t spectrum_net_apply_rtc_clock(void)
{
#ifdef NETCHESSZX_HOST_TEST
    return 0u;
#else
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_MQTT_TX,
                                        SPECTRUM_OVL_MQTT_TX_RTC_CLOCK);
#endif
}
#endif

uint8_t spectrum_net_sync_time(void)
{
#ifdef NETCHESSZX_HOST_TEST
    return 0u;
#else
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_MQTT_TX,
                                        SPECTRUM_OVL_MQTT_TX_SYNC_TIME);
#endif
}
