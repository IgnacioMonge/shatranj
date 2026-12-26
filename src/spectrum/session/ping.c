#include "spectrum/session/ping.h"

#ifdef NETCHESSZX_HOST_SESSION_TEST
void netchesszx_host_session_observe_ping_reset(
    netchesszx_session_ping_t *ping);
#define HOST_SESSION_OBSERVE_PING_RESET(ping) \
    netchesszx_host_session_observe_ping_reset(ping)
#else
#define HOST_SESSION_OBSERVE_PING_RESET(ping) ((void)0)
#endif

#define MQTT_PING_MISSES_MAX 4u
#define DIRECT_IDLE_PING_POLLS NETCHESSZX_SESSION_DIRECT_3S_POLLS
#define MQTT_IDLE_PING_POLLS NETCHESSZX_SESSION_MQTT_4_8S_POLLS
#define DIRECT_PING_WAIT_WINDOWS 3u
#define DIRECT_PING_MISSES_MAX 2u
#define DIRECT_PING_HOST_MISSES_MAX 3u

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST) && \
    (NETCHESSZX_SESSION_FRAME_HZ == 50 || NETCHESSZX_SESSION_FRAME_HZ == 60)

#ifdef NETCHESSZX_NEXT
#define PING_ASM_DYNAMIC_RATE 1
#else
#define PING_ASM_DYNAMIC_RATE 0
#endif
#define PING_ASM_DIRECT_60HZ 90
#ifdef NETCHESSZX_SPECTRANEXT
#define PING_ASM_DIRECT_POLLS 150
#define PING_ASM_MQTT_POLLS 120
#elif NETCHESSZX_SESSION_FRAME_HZ == 60
#define PING_ASM_DIRECT_POLLS 90
#define PING_ASM_MQTT_POLLS 144
#else
#define PING_ASM_DIRECT_POLLS 75
#define PING_ASM_MQTT_POLLS 120
#endif

typedef char ping_kernel_contract[
    sizeof(netchesszx_session_ping_t) == 3 &&
#if !PING_ASM_DYNAMIC_RATE
    DIRECT_IDLE_PING_POLLS == PING_ASM_DIRECT_POLLS &&
    MQTT_IDLE_PING_POLLS == PING_ASM_MQTT_POLLS &&
#endif
    MQTT_PING_MISSES_MAX == 4 && DIRECT_PING_WAIT_WINDOWS == 3 &&
    DIRECT_PING_MISSES_MAX == 2 && DIRECT_PING_HOST_MISSES_MAX == 3 &&
    NETCHESSZX_SESSION_PING_NONE == 0 &&
    NETCHESSZX_SESSION_PING_SEND == 1 && NETCHESSZX_SESSION_PING_LOST == 2
        ? 1 : -1];

/* Packed SDCC stack arguments; IX/IY and caller-owned arguments stay intact. */
void netchesszx_session_ping_reset(netchesszx_session_ping_t *ping)
    NETCHESSZX_FASTCALL __naked
{
    (void)ping;
#asm
    xor a
    ld (hl),a
    inc hl
    ld (hl),a
    inc hl
    ld (hl),a
    ret
#endasm
}

uint8_t netchesszx_session_ping_timeout(netchesszx_session_ping_t *ping,
                                        uint8_t is_mqtt,
                                        uint8_t can_send_direct_ping) __naked
{
    (void)ping;
    (void)is_mqtt;
    (void)can_send_direct_ping;
#asm
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld b,(hl)
    inc hl
    ld c,(hl)
    ex de,hl
IF PING_ASM_DYNAMIC_RATE
    ld a,(_net_uart_direct_idle_ticks)
    ld e,a
    ld a,b
    or a
    ld a,e
    jr z,ping_timeout_threshold
    cp PING_ASM_DIRECT_60HZ
    ld a,120
    jr nz,ping_timeout_threshold
    ld a,144
ELSE
    ld a,b
    or a
    ld a,PING_ASM_DIRECT_POLLS
    jr z,ping_timeout_threshold
    ld a,PING_ASM_MQTT_POLLS
ENDIF
ping_timeout_threshold:
    ld d,a
    inc (hl)
    ld a,(hl)
    cp d
    ld a,0
    jr c,ping_timeout_return
    ld (hl),a
    inc hl
    ld a,b
    or a
    jr z,ping_timeout_direct
    ld a,(hl)
    cp 4
    ld a,1
    jr c,ping_timeout_return
    inc a
    jr ping_timeout_return
ping_timeout_direct:
    inc hl
    ld a,c
    or a
    jr nz,ping_timeout_can_send
    inc (hl)
    ld a,(hl)
    cp 3
    ld a,0
    jr c,ping_timeout_return
    ld (hl),a
    dec hl
    inc (hl)
    ld a,(hl)
    cp 3
    ld a,0
    jr c,ping_timeout_return
    jr ping_timeout_lost
ping_timeout_can_send:
    ld a,(hl)
    or a
    jr z,ping_timeout_send
    cp 3
    jr nc,ping_timeout_expired
    inc (hl)
    xor a
    jr ping_timeout_return
ping_timeout_expired:
    xor a
    ld (hl),a
    dec hl
    ld a,(hl)
    cp 2
    jr nc,ping_timeout_lost
ping_timeout_send:
    ld a,1
    jr ping_timeout_return
ping_timeout_lost:
    ld a,2
ping_timeout_return:
    ld l,a
    ret
#endasm
}

void netchesszx_session_ping_sent(netchesszx_session_ping_t *ping,
                                  uint8_t is_mqtt) __naked
{
    (void)ping;
    (void)is_mqtt;
#asm
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld a,(hl)
    ex de,hl
    inc hl
    inc (hl)
    or a
    ret nz
    inc hl
    ld (hl),1
    ret
#endasm
}

uint8_t netchesszx_session_ping_ack(netchesszx_session_ping_t *ping,
                                    uint8_t is_mqtt) __naked
{
    (void)ping;
    (void)is_mqtt;
#asm
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld a,(hl)
    or a
    jr nz,ping_ack_yes
    ex de,hl
    inc hl
    inc hl
    ld a,(hl)
    or a
    jr z,ping_ack_no
    xor a
    ld (hl),a
    dec hl
    ld (hl),a
ping_ack_yes:
    ld l,1
    ret
ping_ack_no:
    ld l,a
    ret
#endasm
}

#else

void netchesszx_session_ping_reset(netchesszx_session_ping_t *ping)
    NETCHESSZX_FASTCALL
{
    ping->idle_ticks = 0u;
    ping->misses = 0u;
    ping->direct_pending = 0u;
    HOST_SESSION_OBSERVE_PING_RESET(ping);
}

uint8_t netchesszx_session_ping_timeout(netchesszx_session_ping_t *ping,
                                        uint8_t is_mqtt,
                                        uint8_t can_send_direct_ping)
{
    ++ping->idle_ticks;
    if (ping->idle_ticks < (is_mqtt ? MQTT_IDLE_PING_POLLS :
                                      DIRECT_IDLE_PING_POLLS)) {
        return NETCHESSZX_SESSION_PING_NONE;
    }

    ping->idle_ticks = 0u;
    if (is_mqtt) {
        return ping->misses >= MQTT_PING_MISSES_MAX
            ? NETCHESSZX_SESSION_PING_LOST
            : NETCHESSZX_SESSION_PING_SEND;
    }
    if (!can_send_direct_ping) {
        ++ping->direct_pending;
        if (ping->direct_pending < DIRECT_PING_WAIT_WINDOWS) {
            return NETCHESSZX_SESSION_PING_NONE;
        }
        ping->direct_pending = 0u;
        ++ping->misses;
        return ping->misses >= DIRECT_PING_HOST_MISSES_MAX
            ? NETCHESSZX_SESSION_PING_LOST
            : NETCHESSZX_SESSION_PING_NONE;
    }
    if (ping->direct_pending == 0u) {
        return NETCHESSZX_SESSION_PING_SEND;
    }
    if (ping->direct_pending < DIRECT_PING_WAIT_WINDOWS) {
        ++ping->direct_pending;
        return NETCHESSZX_SESSION_PING_NONE;
    }
    ping->direct_pending = 0u;
    if (ping->misses >= DIRECT_PING_MISSES_MAX) {
        return NETCHESSZX_SESSION_PING_LOST;
    }
    return NETCHESSZX_SESSION_PING_SEND;
}

void netchesszx_session_ping_sent(netchesszx_session_ping_t *ping,
                                  uint8_t is_mqtt)
{
    if (is_mqtt) {
        ++ping->misses;
        return;
    }
    ping->direct_pending = 1u;
    ++ping->misses;
}

uint8_t netchesszx_session_ping_ack(netchesszx_session_ping_t *ping,
                                    uint8_t is_mqtt)
{
    if (is_mqtt) {
        return 1u;
    }
    if (ping->direct_pending) {
        ping->misses = 0u;
        ping->direct_pending = 0u;
        return 1u;
    }
    return 0u;
}

#endif
