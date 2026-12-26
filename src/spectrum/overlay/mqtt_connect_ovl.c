#include "spectrum/overlay/overlay_api.h"
#include "common/ui_messages.h"
#include "spectrum/session/mqtt_wire.h"
#include "spectrum/transport/mqtt_min.h"
#include "spectrum/transport/next_baud_recovery.h"
#include "spectrum/lowram_map.h"
#include "spectrum/transport/net.h"
#include "spectrum/config/session.h"
#include "spectrum/platform/input.h"

#if !defined(NETCHESSZX_NEXT) && !defined(NETCHESSZX_HOST_TEST)
#define MQTT_PUBLISH_BUILDER
#endif

#define MQTT_KEY_CANCEL 0x8au

static const char mqtt_meta_suffix[] = "meta";
static uint8_t mqtt_wait_packet_ovl(uint8_t wanted) __z88dk_fastcall;
extern uint8_t mqtt_stream_active;

/* Hand-written Z80 for the transport and session steps of this overlay.
   tests/tools/test_c2asm_mqtt_connect_ovl.py compares it with the C kept
   under MQTT_CONNECT_ASM=0 on every target. */
#ifndef MQTT_CONNECT_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define MQTT_CONNECT_ASM 1
#else
#define MQTT_CONNECT_ASM 0
#endif
#endif

#if MQTT_CONNECT_ASM
/* Plain numbers: the preprocessor expands these inside #asm. */
#if NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR == 0x3c78u
#define MQTT_ASM_PKT 0x3c78
#elif NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR == 0x672bu
#define MQTT_ASM_PKT 0x672b
#else
#error "MQTT_CONNECT_ASM: unknown overlay scratch address"
#endif
#if SPECTRUM_MQTT_RUNTIME_ASSETS_END == 0x39f9u
#define MQTT_ASM_STREAM 0x39f9
#elif SPECTRUM_MQTT_RUNTIME_ASSETS_END == 0x64fau
#define MQTT_ASM_STREAM 0x64fa
#else
#error "MQTT_CONNECT_ASM: unknown MQTT stream address"
#endif
#define MQTT_ASM_WAIT_LONG 2000
#define MQTT_ASM_KEY_CANCEL 0x8a
#define MQTT_ASM_PACKET_MAX 160
#define MQTT_ASM_PAYLOAD_MAX 48
/* Overlay scratch while one call runs: the packet from 0, the session
   payload at 96, the PUBLISH id and flags being queued at 106/108 and the
   topic at 111. CONNECT, SUBSCRIBE and session PUBLISH packets end before
   96; a wanted reply overwrites the rest only once nothing there is live. */
#define MQTT_ASM_PAYLOAD_OFS 96
#define MQTT_ASM_PAYLOAD_SIZE 10
#define MQTT_ASM_QUEUE_ID_OFS 106
#define MQTT_ASM_QUEUE_FLAGS_OFS 108
#define MQTT_ASM_TOPIC_OFS 111
#ifdef NETCHESSZX_SPECTRANEXT
#define MQTT_ASM_CANCEL 0
#else
#define MQTT_ASM_CANCEL 1
#endif
typedef char mqtt_asm_scratch_check[
    (MQTT_ASM_PACKET_MAX == SPECTRUM_MQTT_PACKET_MAX &&
     SPECTRUM_MQTT_PACKET_MAX <= NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_SIZE &&
     6u + SPECTRUM_MQTT_TOPIC_MAX + MQTT_ASM_PAYLOAD_SIZE <= MQTT_ASM_PAYLOAD_OFS &&
     MQTT_ASM_PAYLOAD_OFS + MQTT_ASM_PAYLOAD_SIZE <= MQTT_ASM_QUEUE_ID_OFS &&
     MQTT_ASM_QUEUE_ID_OFS + 2u == MQTT_ASM_QUEUE_FLAGS_OFS &&
     MQTT_ASM_QUEUE_FLAGS_OFS + 1u <= MQTT_ASM_TOPIC_OFS &&
     MQTT_ASM_TOPIC_OFS + SPECTRUM_MQTT_TOPIC_MAX + 1u <=
         NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_SIZE) ? 1 : -1];
typedef char mqtt_asm_wire_check[
    (MQTT_ASM_KEY_CANCEL == MQTT_KEY_CANCEL &&
     MQTT_ASM_PAYLOAD_MAX == SPECTRUM_NET_PAYLOAD_MAX &&
     SPECTRUM_MQTT_CONNACK == 2u && SPECTRUM_MQTT_PUBLISH == 3u &&
     SPECTRUM_MQTT_PUBACK == 4u && SPECTRUM_MQTT_SUBACK == 9u &&
     SPECTRUM_MQTT_PINGRESP == 13u && MQTT_PAYLOAD_QUEUE_COUNT == 3u &&
     SPECTRUM_NET_MQTT_READ_TIMEOUT == -4) ? 1 : -1];
#endif

#if defined(NETCHESSZX_SPECTRANEXT) || !MQTT_CONNECT_ASM
/* The room's second letter names its broker (docs/wire-contract.md): C the
   configured host, D and E the public fallbacks. Mirrors mca_open_session. */
static const char mqtt_broker_d[] = "test.mosquitto.org";
static const char mqtt_broker_e[] = "broker.emqx.io";

static const char *mqtt_broker_host_ovl(void)
{
    uint8_t letter = (uint8_t)netchesszx_mqtt_code[1];

    if (letter < 'D') {
        return netchesszx_mqtt_host;
    }
    return letter == 'D' ? mqtt_broker_d : mqtt_broker_e;
}
#endif

#ifdef NETCHESSZX_SPECTRANEXT

#ifndef NETCHESSZX_HOST_TEST
#include "spxn.h"
/* The resident builds spxn.c with SPXN_OMIT_STATUS: this is the only caller. */
#include "spxn_status.c"
extern uint8_t mqtt_stream_len;
extern uint16_t mqtt_discard_remaining;
#include "spectrum/transport/mqtt_stream_mode.inc"
#endif

#define WAIT_LONG 2000u

extern uint16_t mqtt_next_id;
extern char last_ip[];
extern uint8_t mqtt_send_raw_packet(const uint8_t *packet, uint8_t len);
extern uint8_t mqtt_enter_stream_mode(void);
extern void mqtt_abort_stream_mode(void);
extern uint16_t mqtt_connect_packet_ovl(void);
extern const char mqtt_will_topic_prefix[];

#ifdef NETCHESSZX_HOST_TEST
static uint8_t mqtt_packet_ovl_storage[SPECTRUM_MQTT_PACKET_MAX];
#define mqtt_packet_ovl mqtt_packet_ovl_storage
#else
#define mqtt_packet_ovl ((uint8_t *)NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR)
#endif

#define MQTT_SUBSCRIBE_BUILDER
#include "spectrum/transport/mqtt_build.inc"

static uint16_t mqtt_alloc_id_ovl(void)
{
    uint16_t id = mqtt_next_id++;

    if (mqtt_next_id == 0u) {
        mqtt_next_id = 1u;
    }
    return id;
}

static void mqtt_topic_ovl(char *out, const char *suffix)
{
    char *p = spectrum_append_text(out, mqtt_will_topic_prefix);

    p = spectrum_append_text(p, netchesszx_mqtt_code);
    p = spectrum_append_text(p, "/");
    (void)spectrum_append_text(p, suffix);
}

static uint8_t mqtt_subscribe_or_unsub_suffix_ovl(const char *suffix,
                                                  uint8_t unsubscribe)
{
    char topic[SPECTRUM_MQTT_TOPIC_MAX + 1u];
    uint8_t len;
    uint16_t id;

    mqtt_topic_ovl(topic, suffix);
    id = mqtt_alloc_id_ovl();
    len = spectrum_mqtt_subscribe(mqtt_packet_ovl,
                                  SPECTRUM_MQTT_PACKET_MAX, id, topic);
    if (len == 0u) {
        return 0u;
    }
    if (unsubscribe) {
        mqtt_packet_ovl[0u] = 0xa2u;
        --mqtt_packet_ovl[1u];
        --len;
    }
    if (!mqtt_send_raw_packet(mqtt_packet_ovl, len) ||
        !mqtt_wait_packet_ovl(unsubscribe ? SPECTRUM_MQTT_UNSUBACK
                                          : SPECTRUM_MQTT_SUBACK)) {
        return 0u;
    }
    return (uint8_t)(mqtt_packet_ovl[1u] == (unsubscribe ? 2u : 3u) &&
                     mqtt_packet_ovl[2u] == (uint8_t)(id >> 8) &&
                     mqtt_packet_ovl[3u] == (uint8_t)id &&
                     (unsubscribe || mqtt_packet_ovl[4u] <= 2u));
}

static uint8_t mqtt_subscribe_suffix_ovl(const char *suffix) NETCHESSZX_FASTCALL
{
    return mqtt_subscribe_or_unsub_suffix_ovl(suffix, 0u);
}

/* Callee, as the session actions call it. */
static uint8_t mqtt_connect_transport_publish_ovl(const char *suffix,
                                            const char *payload,
                                            uint8_t retain) NETCHESSZX_CALLEE
{
    char topic[SPECTRUM_MQTT_TOPIC_MAX + 1u];
    uint8_t len;

    mqtt_topic_ovl(topic, suffix);
    len = spectrum_mqtt_publish(mqtt_packet_ovl,
                                SPECTRUM_MQTT_PACKET_MAX,
                                mqtt_alloc_id_ovl(), topic, payload, retain);
    return (uint8_t)(len != 0u && mqtt_send_raw_packet(mqtt_packet_ovl, len));
}

static uint8_t mqtt_subscribe_all_ovl(void)
{
    if ((mqtt_stream_active & 2u) != 0u &&
        (!mqtt_subscribe_or_unsub_suffix_ovl(
             spectrum_net_mqtt_side_suffix(0u), 1u) ||
         !mqtt_subscribe_or_unsub_suffix_ovl(
             spectrum_net_mqtt_out_ack_suffix(), 1u))) {
        return 0u;
    }
    if (!mqtt_subscribe_suffix_ovl(spectrum_net_mqtt_in_suffix()) ||
        !mqtt_subscribe_suffix_ovl(
            spectrum_net_mqtt_in_ack_suffix()) ||
        !mqtt_subscribe_suffix_ovl(
            spectrum_net_mqtt_peer_presence_suffix()) ||
        !mqtt_subscribe_suffix_ovl(
            spectrum_net_mqtt_presence_suffix())) {
        return 0u;
    }
    mqtt_stream_active |= 2u;
    return 1u;
}

uint8_t net_preflight_ovl(void)
{
    struct spxn_status status;
    char *p = last_ip;
    uint8_t i;
    uint8_t tries;

    last_ip[0] = '\0';
    spectrum_overlay_context[SPECTRUM_OVL_CTX_PREFLIGHT_OK] = 0u;
    spectrum_overlay_context[SPECTRUM_OVL_CTX_PREFLIGHT_RETRY] =
        SPECTRUM_OVL_PREFLIGHT_RETRY_DEFAULT;
    /* The cartridge answers at once, so a cold start gives its WiFi the
       ESP's wait for an address: 8 queries, 1 s apart. Without one the
       start stays offline. A warm return asks once, as before. */
    for (tries = spectrum_overlay_context[SPECTRUM_OVL_CTX_PREFLIGHT_QUIET]
             ? 1u : 8u; ; ) {
        if (spxn_status(&status) != SPXN_OK) {
            return 1u;
        }
        if (status.ip4host[0] | status.ip4host[1] |
            status.ip4host[2] | status.ip4host[3]) {
            break;
        }
        if (--tries == 0u) {
            spectrum_overlay_context[SPECTRUM_OVL_CTX_PREFLIGHT_RETRY] =
                SPECTRUM_OVL_PREFLIGHT_RETRY_AGAIN;
            return 1u;
        }
        for (i = 50u; i != 0u; --i) {
            spectrum_frame_wait();
        }
    }
    for (i = 0u; i < 4u; ++i) {
        p = spectrum_append_u16(p, status.ip4host[i]);
        if (i != 3u) {
            *p++ = '.';
        }
    }
    *p = '\0';
    spectrum_overlay_context[SPECTRUM_OVL_CTX_PREFLIGHT_OK] = 1u;
    return 1u;
}

static uint8_t mqtt_connect_transport_start_ovl(void)
{
    uint8_t ip4be[4];
    uint8_t len;

    mqtt_next_id = 1u;
    spxn_close();
    /* Stage ?D/?E overlay rodata out of Page B before ROM_GETHOSTBYNAME. */
    (void)spectrum_append_text((char *)mqtt_packet_ovl, mqtt_broker_host_ovl());
    if (spxn_resolve((const char *)mqtt_packet_ovl, ip4be) != SPXN_OK ||
        spxn_connect(ip4be, netchesszx_mqtt_port) != SPXN_OK ||
        !mqtt_enter_stream_mode()) {
        mqtt_abort_stream_mode();
        return 0u;
    }
    len = (uint8_t)mqtt_connect_packet_ovl();
    if (len == 0u || !mqtt_send_raw_packet(mqtt_packet_ovl, len) ||
        !mqtt_wait_packet_ovl(SPECTRUM_MQTT_CONNACK) ||
        mqtt_packet_ovl[1u] != 2u || mqtt_packet_ovl[3u] != 0u ||
        !mqtt_subscribe_suffix_ovl(mqtt_meta_suffix)) {
        mqtt_abort_stream_mode();
        return 0u;
    }
    return 1u;
}

static uint8_t mqtt_connect_transport_subscribe_side_ovl(void)
{
    return mqtt_subscribe_all_ovl();
}

static uint8_t mqtt_connect_transport_abort_ovl(void)
{
    mqtt_abort_stream_mode();
    return 0u;
}

uint8_t mqtt_probe_seat_ovl(void)
{
    if (mqtt_subscribe_suffix_ovl(
            spectrum_net_mqtt_presence_suffix())) {
        return 1u;
    }
    mqtt_abort_stream_mode();
    return 0u;
}

#else

#define WAIT_FAST 50
#define WAIT_SHORT 150
#define WAIT_MED 500
#define WAIT_LONG 2000
#define MQTT_RECOVERY_AVAILABLE 1u

/* Rows 6..10 under the header at rows 4/5, as the Setup screen. */
#define PREFLIGHT_ROW_UART "\006"
#define PREFLIGHT_ROW_ESP "\007"
#define PREFLIGHT_ROW_WIFI "\010"
#define PREFLIGHT_ROW_IP "\011"

extern char last_ip[];
extern uint16_t mqtt_next_id;
extern uint8_t mqtt_stream_len;
extern uint8_t mqtt_send_raw_packet(const uint8_t *packet, uint8_t len);
extern uint8_t mqtt_enter_stream_mode(void);
extern void mqtt_abort_stream_mode(void);
extern uint16_t mqtt_connect_packet_ovl(void);
extern const char mqtt_will_topic_prefix[];
#if MQTT_CONNECT_ASM
/* Unsuffixed in lowram_map.h, so usable as an operand. */
#define MQTT_ASM_CTX NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR
#define MQTT_ASM_RECOVERY_OFS 17
#define MQTT_ASM_RECOVERY_AVAILABLE 1
#ifdef NETCHESSZX_NEXT
#define MQTT_ASM_NEXT 1
#define MQTT_ASM_ENSURE _spectrum_next_ensure_command_mode
#define MQTT_ASM_PREFLIGHT_CMD _spectrum_next_preflight_command_mode
#else
#define MQTT_ASM_NEXT 0
#define MQTT_ASM_ENSURE _spectrum_net_ensure_command_mode
#define MQTT_ASM_PREFLIGHT_CMD _spectrum_net_ensure_command_mode
#endif
typedef char mqtt_asm_esp_check[
    (SPECTRUM_OVL_CTX_PREFLIGHT_OK == 0u &&
     SPECTRUM_OVL_CTX_PREFLIGHT_RETRY == 1u &&
     SPECTRUM_OVL_CTX_PREFLIGHT_QUIET == 2u &&
     SPECTRUM_OVL_PREFLIGHT_RETRY_DEFAULT == 0u &&
     SPECTRUM_OVL_PREFLIGHT_RETRY_AGAIN == 1u &&
     MQTT_ASM_RECOVERY_OFS == NETCHESSZX_LOWRAM_LAST_IP_SIZE - 1u &&
     MQTT_ASM_RECOVERY_AVAILABLE == MQTT_RECOVERY_AVAILABLE &&
     MQTT_ASM_WAIT_LONG == WAIT_LONG) ? 1 : -1];
#else
static void mqtt_recovery_begin_ovl(void)
{
    last_ip[NETCHESSZX_LOWRAM_LAST_IP_SIZE - 1u] = MQTT_RECOVERY_AVAILABLE;
}

static uint8_t mqtt_abort_ovl(void)
{
    mqtt_abort_stream_mode();
    return 0u;
}
#endif

#if !defined(NETCHESSZX_NEXT) && !defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_TEST)
extern uint8_t uart_ring_head;
extern uint8_t uart_ring_tail;
extern uint8_t net_uart_ready(void);
extern uint8_t net_uart_read(void);
extern void direct_reset_rx_state(void);
#include "spectrum/platform/uart_flush.inc"
void spectrum_net_start_uart(void)
{
    spectrum_uart_init();
    spectrum_uart_flush(25u);
    direct_reset_rx_state();
}
#endif

#ifndef NETCHESSZX_HOST_TEST
#define MQTT_SUBSCRIBE_BUILDER
#include "spectrum/transport/mqtt_build.inc"
#endif

#if !defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_TEST)
extern uint16_t mqtt_discard_remaining;
#include "spectrum/transport/esp_prompt.inc"
#include "spectrum/transport/mqtt_stream_mode.inc"
#endif

#ifdef NETCHESSZX_HOST_TEST
#define spectrum_net_at_cipserver_0 "AT+CIPSERVER=0"
#define spectrum_net_at_cipclose "AT+CIPCLOSE"
#define spectrum_net_at_cipmux_0 "AT+CIPMUX=0"
#define spectrum_net_at_cipmode_0 "AT+CIPMODE=0"
#else
extern const char spectrum_net_at_cipserver_0[];
extern const char spectrum_net_at_cipclose[];
extern const char spectrum_net_at_cipmux_0[];
extern const char spectrum_net_at_cipmode_0[];
#endif

#ifdef NETCHESSZX_HOST_TEST
uint8_t mqtt_packet_ovl[SPECTRUM_MQTT_PACKET_MAX];
#else
#define mqtt_packet_ovl \
    ((uint8_t *)NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR)
#endif

static const char at_cwmode[] = "AT+CWMODE=1";
static const char at_cwmode_def[] = "AT+CWMODE_DEF=1";
static const char at_cwautoconn[] = "AT+CWAUTOCONN=1";
#if MQTT_CONNECT_ASM
/* The radio and broker steps, SUBSCRIBE and PUBLISH. Labels named after the
   C functions they replace are reached from the other blocks. */
static void mqtt_connect_esp_asm_ovl(void) __naked
{
#asm
; AT helpers: HL = command, L = result. mca_at_de waits DE frames, keeping DE.
mca_at_fast:
    ld de,WAIT_FAST
    jr mca_at_de
mca_at_short:
    ld de,WAIT_SHORT
    jr mca_at_de
; The Wi-Fi preflight step: CWMODE and socket teardown, replies ignored.
; CIFSR after it is the definitive Wi-Fi gate.
mca_prepare_radio:
    ld hl,30
    call _spectrum_uart_flush
    ld hl,mca_str_ate0
    call mca_at_short
    ld de,WAIT_MED
    call mca_cwmode
    ld hl,_at_cwautoconn
    call mca_at_short
    ld hl,_spectrum_net_at_cipserver_0
    call mca_at_med
    ld hl,_spectrum_net_at_cipclose
    call mca_at_med
    ld hl,mca_str_cipclose5
    call mca_at_med
IF MQTT_ASM_NEXT
    ld hl,mca_str_ciprecvmode
    call mca_at_med
ENDIF
    ld hl,_spectrum_net_at_cipmux_0
    call mca_at_med
    ld hl,_spectrum_net_at_cipmode_0
mca_at_med:
    ld de,WAIT_MED
mca_at_de:
    push de
    push de
    push hl
    call _spectrum_net_at_cmd
    pop de
    ret

; AT+CWMODE=1, else AT+CWMODE_DEF=1, each waiting DE frames.
mca_cwmode:
    ld hl,_at_cwmode
    call mca_at_de
    inc l
    dec l
    ret nz
    ld hl,_at_cwmode_def
    jr mca_at_de

; L = attempts. L = 1 once AT+CIFSR fills last_ip, else 0.
mca_query_ip:
    ld b,l
    inc b
mca_query_next:
    dec b
    ld l,b
    ret z
    push bc
    xor a
    ld (_last_ip),a
    ld hl,mca_str_cifsr
    call mca_at_med
    pop bc
    ld a,(_last_ip)
    or a
    ld l,1
    ret nz
    push bc
    ld hl,50
    call _spectrum_net_guard_wait
    pop bc
    jr mca_query_next

; L = 1 when the ESP is ready to open the broker socket.
mca_warm_up:
    call MQTT_ASM_ENSURE
    inc l
    dec l
    ret z
    ld hl,mca_str_ciprecvmode
    call mca_at_fast
    inc l
    dec l
    ret z
    ld de,WAIT_SHORT
    call mca_cwmode
    ld hl,_at_cwautoconn
    call mca_at_fast
    ld a,(_last_ip)
    or a
    ld l,1
    ret nz
    ld l,3
    jr mca_query_ip

; TCP to the broker, stream mode, CONNECT and an accepted CONNACK: L = 1.
; A failure once the stream is up aborts it.
mca_open_session:
    ld de,MQTT_ASM_PKT
    ld hl,mca_str_cipstart
    call mca_copyz
    ; Room letter 2 names the broker: C the configured host, D and E
    ; the public fallbacks.
    ld hl,_netchesszx_mqtt_host
    ld a,(_netchesszx_mqtt_code+1)
    sub 0x44
    jr c,mca_broker
    ld hl,mca_str_broker_d
    jr z,mca_broker
    ld hl,mca_str_broker_e
mca_broker:
    call mca_copyz
    ld hl,(_netchesszx_mqtt_port)
    push hl
    ex de,hl
    ld (hl),0x22
    inc hl
    ld (hl),0x2c
    inc hl
    push hl
    call _spectrum_append_u16
    ld hl,MQTT_ASM_WAIT_LONG
    push hl
    ld hl,MQTT_ASM_PKT
    push hl
    call _spectrum_net_at_cmd
    inc l
    dec l
    ret z
    call _mqtt_enter_stream_mode
    inc l
    dec l
    ret z
    call _mqtt_connect_packet_ovl
    ld c,2
    call mca_send_wait
    inc l
    dec l
    jr z,mca_abort_far
    ld a,(MQTT_ASM_PKT+1)
    cp 2
    jr nz,mca_abort_far
    ld a,(MQTT_ASM_PKT+3)
    or a
    ld l,1
    ret z
mca_abort_far:
    jp _mqtt_connect_transport_abort_ovl

; HL = topic suffix. Writes the room topic at the scratch tail and returns
; the next packet id in HL.
mca_topic_id:
    ld de,MQTT_ASM_PKT+MQTT_ASM_TOPIC_OFS
    push hl
    ld hl,_mqtt_will_topic_prefix
    call mca_copyz
    ld hl,_netchesszx_mqtt_code
    call mca_copyz
    ld a,0x2f
    ld (de),a
    inc de
    pop hl
    call mca_copyz
    ld hl,(_mqtt_next_id)
    push hl
    inc hl
    ld a,h
    or l
    jr nz,mca_id_store
    inc hl
mca_id_store:
    ld (_mqtt_next_id),hl
    pop hl
    ret

; Copy the string at HL to DE with its NUL; DE ends on the NUL.
mca_copyz:
    ld a,(hl)
    ld (de),a
    or a
    ret z
    inc hl
    inc de
    jr mca_copyz

; HL = topic suffix. L = 1 on SUBACK (mca_subscribe) or UNSUBACK (mca_sub_go
; with BC = 0x010b) matching the new packet id.
mca_subscribe:
    ld bc,0x0009                        ; B = 0 (SUB), C = 9 (SUBACK)
mca_sub_go:
    push bc
    call mca_topic_id
    push hl
    ld de,MQTT_ASM_PKT+MQTT_ASM_TOPIC_OFS
    push de
    push hl
    ld a,MQTT_ASM_PACKET_MAX
    push af
    inc sp
    ld hl,MQTT_ASM_PKT
    push hl
    call _spectrum_mqtt_subscribe
    pop af
    pop af
    pop af
    inc sp
    pop de                              ; DE = packet id
    pop bc                              ; B = 0 (SUB) or 1 (UNSUB), C = 9/11
    ld a,l
    or a
    ret z
    inc b
    dec b
    jr z,mca_sub_send
    ld hl,MQTT_ASM_PKT
    ld (hl),0xa2                        ; 0x82 -> 0xA2 (UNSUBSCRIBE)
    inc hl
    dec (hl)                            ; drop trailing QoS byte
    dec a
    ld l,a
mca_sub_send:
    push bc
    push de
    call mca_send_wait
    pop de
    pop bc
    inc l
    dec l
    ret z
    ld hl,MQTT_ASM_PKT+1
    ld a,3
    sub b                               ; 3 (SUBACK) or 2 (UNSUBACK)
    cp (hl)
    jr nz,mca_zero
    inc hl
    ld a,(hl)
    cp d
    jr nz,mca_zero
    inc hl
    ld a,(hl)
    cp e
    jr nz,mca_zero
    dec b
    jr z,mca_sub_ok
    inc hl
    ld a,(hl)
    cp 3
    jr nc,mca_zero
mca_sub_ok:
    ld l,1
    ret
mca_zero:
    ld l,0
    ret

; L = packet length (0 fails), C = reply type: send, then wait for it.
mca_send_wait:
    push bc
    call mca_send_len
    pop bc
    inc l
    dec l
    ret z
    ld l,c
    jp _mqtt_wait_packet_ovl

; Callee (suffix, payload, retain byte): L != 0 once the PUBLISH is sent.
_mqtt_connect_transport_publish_ovl:
    pop bc
    pop hl
    pop de
    dec sp
    pop af
    push bc
    push af
    inc sp
    push de
    ld de,MQTT_ASM_PKT+MQTT_ASM_TOPIC_OFS
    push de
    call mca_topic_id
    push hl
    ld a,MQTT_ASM_PACKET_MAX
    push af
    inc sp
    ld hl,MQTT_ASM_PKT
    push hl
    call _spectrum_mqtt_publish
    pop af
    pop af
    pop af
    pop af
    pop af
; L = packet length: 0 fails, else send that many scratch bytes.
mca_send_len:
    inc l
    dec l
    ret z
    ld a,l
    push af
    inc sp
    ld hl,MQTT_ASM_PKT
    push hl
    call _mqtt_send_raw_packet
    pop af
    inc sp
    ret

; Own presence too: its retained snapshot reveals a seat already held by
; another client (MQTT_SEAT_TAKEN). On a side switch, unsubscribe the old IN
; topics (now OUT and OUT_ACK) so the broker does not echo local traffic back.
_mqtt_connect_transport_subscribe_side_ovl:
    ld a,(_mqtt_stream_active)
    bit 1,a
    jr z,mca_sub_side_new
    ld l,0
    call _spectrum_net_mqtt_side_suffix
    call mca_unsub_or_quit
    call _spectrum_net_mqtt_out_ack_suffix
    call mca_unsub_or_quit
mca_sub_side_new:
    call _spectrum_net_mqtt_in_suffix
    call mca_sub_or_quit
    call _spectrum_net_mqtt_in_ack_suffix
    call mca_sub_or_quit
    call _spectrum_net_mqtt_peer_presence_suffix
    call mca_sub_or_quit
    call _spectrum_net_mqtt_presence_suffix
    call mca_sub_or_quit
    ld hl,_mqtt_stream_active
    set 1,(hl)
    ld l,1
    ret

; Unsubscribe/subscribe HL; a failure returns 0 from the caller.
mca_unsub_or_quit:
    ld bc,0x010b                        ; B = 1 (UNSUB), C = 11 (UNSUBACK)
    jr mca_sub_or_quit_go
mca_sub_or_quit:
    ld bc,0x0009                        ; B = 0 (SUB), C = 9 (SUBACK)
mca_sub_or_quit_go:
    call mca_sub_go
    inc l
    dec l
    ret nz
    pop af
    ret

_mqtt_connect_transport_start_ovl:
    ld a,MQTT_ASM_RECOVERY_AVAILABLE
    ld (_last_ip+MQTT_ASM_RECOVERY_OFS),a
    xor a
    ld (_mqtt_stream_len),a
    ld hl,1
    ld (_mqtt_next_id),hl
    call mca_warm_up
    inc l
    dec l
    ret z
    call mca_open_session
    inc l
    dec l
    jr nz,mca_start_meta
    ld a,(_spectrum_input_pending_event)
    cp MQTT_ASM_KEY_CANCEL
    ret z
    ld hl,30
    call _spectrum_net_guard_wait
    call MQTT_ASM_ENSURE
    inc l
    dec l
    ret z
    ld hl,_spectrum_net_at_cipserver_0
    call mca_at_fast
    ld hl,_spectrum_net_at_cipclose
    call mca_at_fast
    ld hl,_spectrum_net_at_cipmux_0
    call mca_at_fast
    ld hl,_spectrum_net_at_cipmode_0
    call mca_at_fast
    call mca_open_session
    inc l
    dec l
    ret z
mca_start_meta:
    ld hl,_mqtt_meta_suffix
    call mca_subscribe
    inc l
    dec l
    jp z,_mqtt_connect_transport_abort_ovl
    ld a,MQTT_ASM_RECOVERY_AVAILABLE
    ld (_last_ip+MQTT_ASM_RECOVERY_OFS),a
    ld l,1
    ret

mca_str_cifsr:
    DEFM "AT+CIFSR"
    DEFB 0
mca_str_ate0:
    DEFM "ATE0"
    DEFB 0
mca_str_cipclose5:
    DEFM "AT+CIPCLOSE=5"
    DEFB 0
mca_str_ciprecvmode:
    DEFM "AT+CIPRECVMODE=0"
    DEFB 0
mca_str_cipstart:
    DEFM "AT+CIPSTART="
    DEFB 0x22
    DEFM "TCP"
    DEFB 0x22,0x2c,0x22,0
mca_str_broker_d:
    DEFM "test.mosquitto.org"
    DEFB 0
mca_str_broker_e:
    DEFM "broker.emqx.io"
    DEFB 0
#endasm
}
#else
static uint8_t mqtt_send_packet_ovl(uint8_t len) __z88dk_fastcall
{
    return mqtt_send_raw_packet(mqtt_packet_ovl, len);
}

static uint8_t at_cmd_short(const char *cmd) __z88dk_fastcall
{
    return spectrum_net_at_cmd(cmd, WAIT_SHORT);
}

static uint8_t at_cmd_med(const char *cmd) __z88dk_fastcall
{
    return spectrum_net_at_cmd(cmd, WAIT_MED);
}

static uint8_t esp_at_query_ip_with_retry(uint8_t attempts) __z88dk_fastcall
{
    while (attempts-- != 0u) {
        last_ip[0] = '\0';
        (void)at_cmd_med("AT+CIFSR");
        if (last_ip[0] != '\0') {
            return 1u;
        }
        spectrum_net_guard_wait(50u);
    }
    return 0u;
}

static uint8_t esp_at_prepare_radio(void)
{
    spectrum_uart_flush(30u);
    (void)at_cmd_short("ATE0");
    if (!at_cmd_med(at_cwmode)) {
        (void)at_cmd_med(at_cwmode_def);
    }
    (void)at_cmd_short(at_cwautoconn);
    (void)at_cmd_med(spectrum_net_at_cipserver_0);
    (void)at_cmd_med(spectrum_net_at_cipclose);
    (void)at_cmd_med("AT+CIPCLOSE=5");
#ifdef NETCHESSZX_NEXT
    (void)at_cmd_med("AT+CIPRECVMODE=0");
#endif
    (void)at_cmd_med(spectrum_net_at_cipmux_0);
    (void)at_cmd_med(spectrum_net_at_cipmode_0);
    /* CIFSR below is the definitive Wi-Fi gate.  Do not turn a transient
       missed setup response into a false connection failure here. */
    return 1u;
}

#define spectrum_net_query_ip_with_retry esp_at_query_ip_with_retry
#define spectrum_net_prepare_radio esp_at_prepare_radio

static uint16_t mqtt_alloc_id_ovl(void)
{
    uint16_t id = mqtt_next_id++;

    if (mqtt_next_id == 0u) {
        mqtt_next_id = 1u;
    }
    return id;
}

static void mqtt_topic_ovl(char *out, const char *suffix) NETCHESSZX_CALLEE
{
    char *p;

    p = spectrum_append_text(out, mqtt_will_topic_prefix);
    p = spectrum_append_text(p, netchesszx_mqtt_code);
    p = spectrum_append_text(p, "/");
    (void)spectrum_append_text(p, suffix);
}

static uint8_t mqtt_subscribe_or_unsub_suffix_ovl(const char *suffix,
                                                  uint8_t unsubscribe)
{
    char topic[SPECTRUM_MQTT_TOPIC_MAX + 1u];
    uint8_t len;
    uint16_t id;

    mqtt_topic_ovl(topic, suffix);
    id = mqtt_alloc_id_ovl();
    len = spectrum_mqtt_subscribe(mqtt_packet_ovl,
                                  SPECTRUM_MQTT_PACKET_MAX,
                                  id,
                                  topic);
    if (len == 0u) {
        return 0u;
    }
    if (unsubscribe) {
        mqtt_packet_ovl[0u] = 0xa2u;
        --mqtt_packet_ovl[1u];
        --len;
    }
    if (!mqtt_send_packet_ovl(len) ||
        !mqtt_wait_packet_ovl(unsubscribe ? SPECTRUM_MQTT_UNSUBACK
                                          : SPECTRUM_MQTT_SUBACK)) {
        return 0u;
    }
    return (uint8_t)(mqtt_packet_ovl[1u] == (unsubscribe ? 2u : 3u) &&
                     mqtt_packet_ovl[2u] == (uint8_t)(id >> 8) &&
                     mqtt_packet_ovl[3u] == (uint8_t)id &&
                     (unsubscribe || mqtt_packet_ovl[4u] <= 2u));
}

static uint8_t mqtt_subscribe_suffix_ovl(const char *suffix) __z88dk_fastcall
{
    return mqtt_subscribe_or_unsub_suffix_ovl(suffix, 0u);
}

static uint8_t mqtt_connect_transport_publish_ovl(const char *suffix,
                                            const char *payload,
                                            uint8_t retain) NETCHESSZX_CALLEE
{
    char topic[SPECTRUM_MQTT_TOPIC_MAX + 1u];
    uint8_t len;

    mqtt_topic_ovl(topic, suffix);
    len = spectrum_mqtt_publish(mqtt_packet_ovl,
                                SPECTRUM_MQTT_PACKET_MAX,
                                mqtt_alloc_id_ovl(), topic, payload, retain);
    if (len == 0u || !mqtt_send_packet_ovl(len)) {
        return 0u;
    }
    return 1u;
}

static uint8_t mqtt_subscribe_all_ovl(void)
{
    /* Own presence too: its retained snapshot reveals a seat already held
       by another client (MQTT_SEAT_TAKEN). On a side switch, unsubscribe the
       old IN topics (now OUT and OUT_ACK) so the broker cannot echo local
       traffic back. */
    if ((mqtt_stream_active & 2u) != 0u &&
        (!mqtt_subscribe_or_unsub_suffix_ovl(
             spectrum_net_mqtt_side_suffix(0u), 1u) ||
         !mqtt_subscribe_or_unsub_suffix_ovl(
             spectrum_net_mqtt_out_ack_suffix(), 1u))) {
        return 0u;
    }
    if (!mqtt_subscribe_suffix_ovl(spectrum_net_mqtt_in_suffix()) ||
        !mqtt_subscribe_suffix_ovl(
            spectrum_net_mqtt_in_ack_suffix()) ||
        !mqtt_subscribe_suffix_ovl(
            spectrum_net_mqtt_peer_presence_suffix()) ||
        !mqtt_subscribe_suffix_ovl(
            spectrum_net_mqtt_presence_suffix())) {
        return 0u;
    }
    mqtt_stream_active |= 2u;
    return 1u;
}

static uint8_t at_cmd_fast(const char *cmd) __z88dk_fastcall
{
    return spectrum_net_at_cmd(cmd, WAIT_FAST);
}
#endif

/* Each row stores only its prefix; preflight_patch builds "<prefix><state>"
   in mqtt_packet_ovl (unused while preflight runs) so rodata stays immutable
   and drops the 16 repeated "WAIT" bytes. */
#if MQTT_CONNECT_ASM
#define PREFLIGHT_ASM_STEPS 1
#else
#include <string.h>
#define PREFLIGHT_ASM_STEPS 0
#endif
static const char preflight_row_uart[] = PREFLIGHT_ROW_UART "UART ";
static const char preflight_row_esp[] = PREFLIGHT_ROW_ESP "ESP ";
static const char preflight_row_wifi[] = PREFLIGHT_ROW_WIFI "WIFI ";
static const char preflight_row_ip[] = PREFLIGHT_ROW_IP "IP ";
static const char preflight_ip_fail[] = PREFLIGHT_ROW_IP "NO IP  ";

#if MQTT_CONNECT_ASM
#if !PREFLIGHT_ASM_STEPS
#error "MQTT_CONNECT_ASM needs the preflight ASM steps"
#endif
/* Quiet (warm return to Setup): the info panel still shows the session
   layout, so writing cold-boot rows into it would corrupt the display. The
   immediate is the quiet flag, stored by net_preflight_ovl before any row. */
static void preflight_line_ovl(const char *line) __z88dk_fastcall __naked
{
    (void)line;
#asm
    ld a,0
    or a
    ret nz
    call _spectrum_info_line
    call _spectrum_frame_wait
    jp _spectrum_gui_tick
#endasm
}
#else
static uint8_t preflight_quiet_ovl;

static void preflight_line_ovl(const char *line) __z88dk_fastcall
{
    /* Quiet (warm return to Setup): the info panel still shows the session
       layout, so writing cold-boot rows into it would corrupt the display. */
    if (preflight_quiet_ovl) {
        return;
    }
    spectrum_info_line(line);
    spectrum_frame_wait();
    spectrum_gui_tick();
}
#endif

#if PREFLIGHT_ASM_STEPS
static void preflight_wait_ovl(const char *row) __z88dk_fastcall __naked
{
    (void)row;
#asm
    ld de,preflight_state_wait
    jr preflight_show
#endasm
}

static void preflight_ok_ovl(const char *row) __z88dk_fastcall __naked
{
    (void)row;
#asm
    ld de,preflight_state_ok
preflight_show:
    call preflight_patch
    jp _preflight_line_ovl
#endasm
}

/* Returns the formatted row in MQTT_ASM_PKT: preflight_fail_ovl prints it. */
static const char *preflight_row_fail_ovl(const char *row) __z88dk_fastcall __naked
{
    (void)row;
#asm
    ld de,preflight_state_fail
preflight_patch:
    push de
    ld de,MQTT_ASM_PKT
    call mca_copyz
    pop hl
    ld bc,4
    ldir
    xor a
    ld (de),a
    ld hl,MQTT_ASM_PKT
    ret
preflight_state_wait:
    DEFM "WAIT"
preflight_state_ok:
    DEFM "OK  "
preflight_state_fail:
    DEFM "FAIL"
#endasm
}
#else
static const char *preflight_patch_ovl(const char *row, const char *state)
{
    char *p = (char *)mqtt_packet_ovl;
    uint8_t i;

    while (*row != '\0') {
        *p++ = *row++;
    }
    for (i = 0u; i < 4u; ++i) {
        *p++ = state[i];
    }
    *p = '\0';
    return (const char *)mqtt_packet_ovl;
}

static void preflight_wait_ovl(const char *row)
{
    preflight_line_ovl(preflight_patch_ovl(row, "WAIT"));
}

static void preflight_ok_ovl(const char *row)
{
    preflight_line_ovl(preflight_patch_ovl(row, "OK  "));
}

static const char *preflight_row_fail_ovl(const char *row)
{
    return preflight_patch_ovl(row, "FAIL");
}
#endif

#if MQTT_CONNECT_ASM
/* A warm return runs this only to replenish the one-shot ESP hard-reset
   budget (Next only) and to force a fresh CIFSR into resident last_ip.
   Every step either passes or stores its retry hint, prints its row and
   returns 1. The Wi-Fi step cannot fail: CIFSR is the Wi-Fi gate. */
uint8_t net_preflight_ovl(void) __naked
{
#asm
    ld hl,MQTT_ASM_CTX+2
    ld a,(hl)
    ld (_preflight_line_ovl+1),a
    dec hl
    xor a
    ld (hl),a
    dec hl
    ld (hl),a
    ld (_last_ip),a
    inc a
    ld (_last_ip+MQTT_ASM_RECOVERY_OFS),a
    ld a,(_preflight_line_ovl+1)
    or a
    jr nz,mca_pf_esp
    call _spectrum_info_show_preflight
    ; The UART is only down on a cold start; a reconnect never lost it.
    ld hl,_preflight_row_uart
    push hl
    call _preflight_wait_ovl
    call _spectrum_net_start_uart
    pop hl
    call _preflight_ok_ovl
mca_pf_esp:
    ld hl,_preflight_row_esp
    call _preflight_wait_ovl
    call MQTT_ASM_PREFLIGHT_CMD
    inc l
    dec l
    ld hl,_preflight_row_esp
    jr nz,mca_pf_esp_ok
    call _preflight_row_fail_ovl
    xor a
mca_pf_fail:
    ld (MQTT_ASM_CTX+1),a
    call _preflight_line_ovl
    ld l,1
    ret
mca_pf_esp_ok:
    call _preflight_ok_ovl
    ld a,(_preflight_line_ovl+1)
    or a
    jr nz,mca_pf_ip
    ; This joins no network: it resets CWMODE and tears down socket state,
    ; which the DIRECT and MQTT connect paths repeat, so a reconnect skips it.
    ld hl,_preflight_row_wifi
    push hl
    call _preflight_wait_ovl
    call mca_prepare_radio
    pop hl
    call _preflight_ok_ovl
mca_pf_ip:
    ld hl,_preflight_row_ip
    call _preflight_wait_ovl
    ld l,8
    call mca_query_ip
    inc l
    dec l
    ld hl,_preflight_ip_fail
    ld a,1
    jr z,mca_pf_fail
    ld l,a
    call _spectrum_gui_set_connected
    ld hl,_preflight_row_ip
    call _preflight_ok_ovl
    ld a,1
    ld (MQTT_ASM_CTX),a
    ld l,a
    ret
#endasm
}

/* Subscribe to our own presence topic WITHOUT claiming the seat (no O
   publish). Its retained snapshot reveals an occupant already on our side
   (MQTT_SEAT_TAKEN) so a stray guest reports BUSY instead of hanging. */
uint8_t mqtt_probe_seat_ovl(void) __naked
{
#asm
    call _spectrum_net_mqtt_presence_suffix
    call mca_subscribe
    inc l
    dec l
    ret nz
_mqtt_connect_transport_abort_ovl:
    call _mqtt_abort_stream_mode
    ld l,0
    ret
#endasm
}
#else
static uint8_t preflight_fail_ovl(const char *line, uint8_t retry) NETCHESSZX_CALLEE
{
    spectrum_overlay_context[SPECTRUM_OVL_CTX_PREFLIGHT_RETRY] = retry;
    preflight_line_ovl(line);
    return 1u;
}

#ifdef NETCHESSZX_NEXT
#define preflight_command_mode_ovl spectrum_next_preflight_command_mode
#else
#define preflight_command_mode_ovl spectrum_net_ensure_command_mode
#endif

uint8_t net_preflight_ovl(void)
{
    preflight_quiet_ovl = spectrum_overlay_context[SPECTRUM_OVL_CTX_PREFLIGHT_QUIET];
    last_ip[0] = '\0';
    /* The sole reason a warm return runs this at all: replenish the one-shot
       ESP hard-reset budget (Next only) that a wedged link may already have
       spent, and force a fresh CIFSR into resident last_ip. */
    mqtt_recovery_begin_ovl();
    spectrum_overlay_context[SPECTRUM_OVL_CTX_PREFLIGHT_OK] = 0u;
    spectrum_overlay_context[SPECTRUM_OVL_CTX_PREFLIGHT_RETRY] = SPECTRUM_OVL_PREFLIGHT_RETRY_DEFAULT;

    if (!preflight_quiet_ovl) {
        spectrum_info_show_preflight();
        preflight_wait_ovl(preflight_row_uart);
        /* The UART is only down on a cold start; a reconnect never lost it. */
        spectrum_net_start_uart();
        preflight_ok_ovl(preflight_row_uart);
    }

    preflight_wait_ovl(preflight_row_esp);
    if (!preflight_command_mode_ovl()) {
        return preflight_fail_ovl(preflight_row_fail_ovl(preflight_row_esp),
                                  SPECTRUM_OVL_PREFLIGHT_RETRY_DEFAULT);
    }
    preflight_ok_ovl(preflight_row_esp);

    if (!preflight_quiet_ovl) {
        preflight_wait_ovl(preflight_row_wifi);
        /* Despite the label this joins no network: it resets CWMODE and tears
           down socket state. The DIRECT listen/connect and MQTT connect paths
           each repeat that teardown themselves, so a reconnect can skip it. */
        if (!spectrum_net_prepare_radio()) {
            return preflight_fail_ovl(preflight_row_fail_ovl(preflight_row_wifi),
                                      SPECTRUM_OVL_PREFLIGHT_RETRY_DEFAULT);
        }
        preflight_ok_ovl(preflight_row_wifi);
    }

    preflight_wait_ovl(preflight_row_ip);
    if (!spectrum_net_query_ip_with_retry(8u)) {
        return preflight_fail_ovl(
            preflight_ip_fail, SPECTRUM_OVL_PREFLIGHT_RETRY_AGAIN);
    }
    spectrum_gui_set_connected(1u);
    preflight_ok_ovl(preflight_row_ip);

    spectrum_overlay_context[SPECTRUM_OVL_CTX_PREFLIGHT_OK] = 1u;
    return 1u;
}

static void mqtt_prepare_single_link_ovl(void)
{
    (void)at_cmd_fast(spectrum_net_at_cipserver_0);
    (void)at_cmd_fast(spectrum_net_at_cipclose);
    (void)at_cmd_fast(spectrum_net_at_cipmux_0);
    (void)at_cmd_fast(spectrum_net_at_cipmode_0);
}

static uint8_t mqtt_tcp_connect_single_ovl(const char *host, uint16_t port)
{
    (void)spectrum_append_u16(
        spectrum_append_text(
            spectrum_append_text(spectrum_append_text((char *)mqtt_packet_ovl, "AT+CIPSTART=\"TCP\",\""), host),
            "\","),
        port);
    return spectrum_net_at_cmd((char *)mqtt_packet_ovl, WAIT_LONG);
}

static uint8_t radio_warm_up_ovl(void)
{
    if (!spectrum_next_ensure_command_mode()) {
        return 0u;
    }
    if (!at_cmd_fast("AT+CIPRECVMODE=0")) {
        return 0u;
    }
    if (!at_cmd_short(at_cwmode)) {
        (void)at_cmd_short(at_cwmode_def);
    }
    (void)at_cmd_fast(at_cwautoconn);
    if (last_ip[0] == '\0' && !spectrum_net_query_ip_with_retry(3u)) {
        return 0u;
    }
    return 1u;
}

static uint8_t mqtt_open_session_ovl(void)
{
    uint8_t len;

    if (!mqtt_tcp_connect_single_ovl(mqtt_broker_host_ovl(), netchesszx_mqtt_port) ||
        !mqtt_enter_stream_mode()) {
        return 0u;
    }
    len = mqtt_connect_packet_ovl();
    if (len == 0u || !mqtt_send_packet_ovl(len) ||
        !mqtt_wait_packet_ovl(SPECTRUM_MQTT_CONNACK) ||
        mqtt_packet_ovl[1u] != 2u ||
        mqtt_packet_ovl[3u] != 0u) {
        return mqtt_abort_ovl();
    }
    return 1u;
}

static uint8_t mqtt_connect_transport_start_ovl(void)
{
    mqtt_recovery_begin_ovl();
    mqtt_stream_len = 0u;
    mqtt_next_id = 1u;

    if (!radio_warm_up_ovl()) {
        return 0u;
    }

    if (!mqtt_open_session_ovl()) {
        if (spectrum_input_pending_event == MQTT_KEY_CANCEL) {
            return 0u;
        }
        spectrum_net_guard_wait(30u);
        if (!spectrum_next_ensure_command_mode()) {
            return 0u;
        }
        mqtt_prepare_single_link_ovl();
        if (!mqtt_open_session_ovl()) {
            return 0u;
        }
    }

    if (!mqtt_subscribe_suffix_ovl(mqtt_meta_suffix)) {
        return mqtt_abort_ovl();
    }
    mqtt_recovery_begin_ovl();
    return 1u;
}

static uint8_t mqtt_connect_transport_subscribe_side_ovl(void)
{
    return mqtt_subscribe_all_ovl();
}

#define mqtt_connect_transport_abort_ovl mqtt_abort_ovl

/* Subscribe to our own presence topic WITHOUT claiming the seat (no O
   publish). Its retained snapshot reveals an occupant already on our side
   (MQTT_SEAT_TAKEN) so a stray guest reports BUSY instead of hanging. */
uint8_t mqtt_probe_seat_ovl(void)
{
    if (mqtt_subscribe_suffix_ovl(
            spectrum_net_mqtt_presence_suffix())) {
        return 1u;
    }
    return mqtt_abort_ovl();
}
#endif

#endif

/* Only MQTT_CONNECT waits for a broker reply; the resident reader stays. */
extern uint8_t mqtt_payload_count;
extern uint8_t mqtt_payload_head;
int16_t mqtt_read_stream_packet(void);
void mqtt_consume_stream_packet(uint8_t total) __z88dk_fastcall;
uint8_t *mqtt_payload_slot(uint8_t slot) __z88dk_fastcall;
void mqtt_puback_id(uint16_t packet_id) __z88dk_fastcall;
void net_wait_frame(void);
#ifndef MQTT_STREAM
/* net.c's stream buffer; host tests may supply theirs or a test double. */
#define MQTT_STREAM ((uint8_t *)SPECTRUM_MQTT_RUNTIME_ASSETS_END)
#endif
#if MQTT_CONNECT_ASM
typedef char mqtt_asm_wait_check[(MQTT_ASM_WAIT_LONG == WAIT_LONG) ? 1 : -1];
/* Every caller waits WAIT_LONG for a CONNACK/SUBACK into the scratch packet.
   The stream reader only returns a timeout, a failure or one complete
   packet of 2..SPECTRUM_MQTT_PACKET_MAX bytes, so its type is the high
   nibble and a plain copy moves it. Other PUBLISH packets are queued as
   resident would, with their id and flags parsed into scratch. */
static uint8_t mqtt_wait_packet_ovl(uint8_t wanted) __z88dk_fastcall __naked
{
    (void)wanted;
#asm
    ld a,l
    ld (mqw_type+1),a
    ld hl,MQTT_ASM_WAIT_LONG
mqw_next:
    ld a,h
    or l
    ret z
    dec hl
    push hl
IF MQTT_ASM_CANCEL
    ; Peek only: the caller retry notice eats BREAK, then Setup.
    ld a,(_spectrum_input_pending_event)
    cp MQTT_ASM_KEY_CANCEL
    jr z,mqw_fail
ENDIF
    call _mqtt_read_stream_packet
    bit 7,h
    jr z,mqw_got
    ld a,l
    cp 0xfc
    jr nz,mqw_fail
    inc h
    jr nz,mqw_fail
    call _net_wait_frame
mqw_again:
    pop hl
    jr mqw_next
mqw_fail:
    pop af
    ld l,0
    ret
mqw_got:
    ld a,h
    or l
    jr z,mqw_fail
    ld b,l
    ld a,(MQTT_ASM_STREAM)
    rrca
    rrca
    rrca
    rrca
    and 0x0f
mqw_type:
    cp 0
    jr z,mqw_wanted
    cp 3
    jr z,mqw_publish
    cp 4
    jr z,mqw_active
    cp 13
    jr nz,mqw_fail
    ld a,b
    cp 3
    jr nc,mqw_fail
mqw_active:
    ; PUBACK failure can abort and clear the stream while stashing.
    ld a,(_mqtt_stream_active)
    or a
    jr z,mqw_fail
    ld l,b
    call _mqtt_consume_stream_packet
    jr mqw_again
mqw_wanted:
    pop af
    ld c,b
    ld b,0
    push bc
    ld hl,MQTT_ASM_STREAM
    ld de,MQTT_ASM_PKT
    ldir
    pop hl
    call _mqtt_consume_stream_packet
    ld l,1
    ret
mqw_publish:
    ld a,(_mqtt_payload_count)
    cp 3
    jr nc,mqw_fail
    ld hl,_mqtt_payload_head
    add a,(hl)
    cp 3
    jr c,mqw_tail
    sub 3
mqw_tail:
    push bc
    ld l,a
    call _mqtt_payload_slot
    pop bc
    push hl
    push bc
    ld de,MQTT_ASM_PKT+MQTT_ASM_QUEUE_FLAGS_OFS
    push de
    ld de,MQTT_ASM_PKT+MQTT_ASM_QUEUE_ID_OFS
    push de
    ld a,MQTT_ASM_PAYLOAD_MAX
    push af
    inc sp
    inc hl
    inc hl
    push hl
    push bc
    inc sp
    ld hl,MQTT_ASM_STREAM
    push hl
    call _spectrum_mqtt_parse_publish
    pop af
    pop af
    pop af
    pop af
    pop af
    push hl
    ld hl,(MQTT_ASM_PKT+MQTT_ASM_QUEUE_ID_OFS)
    call _mqtt_puback_id
    pop de
    pop bc
    pop hl
    ld a,(_mqtt_stream_active)
    or a
    jr z,mqw_active
    bit 7,d
    jr nz,mqw_active
    ld (hl),e
    inc hl
    ld a,(MQTT_ASM_PKT+MQTT_ASM_QUEUE_FLAGS_OFS)
    ld (hl),a
    ld hl,_mqtt_payload_count
    inc (hl)
    jr mqw_active
#endasm
}
#else
#ifdef NETCHESSZX_HOST_TEST
#include <string.h>
#define mqtt_copy_ovl memcpy
#else
void netchesszx_asm_net_copy(uint8_t *dst, const uint8_t *src, uint16_t len);
#define mqtt_copy_ovl netchesszx_asm_net_copy
#endif

static uint8_t mqtt_queue_publish_payload_ovl(uint8_t len) __z88dk_fastcall
{
    uint8_t *slot;
    uint8_t tail;
    uint16_t packet_id;
    uint8_t flags;
    int16_t payload_len;

    if (mqtt_payload_count >= MQTT_PAYLOAD_QUEUE_COUNT) {
        return 0u;
    }
    tail = (uint8_t)(mqtt_payload_head + mqtt_payload_count);
    if (tail >= MQTT_PAYLOAD_QUEUE_COUNT) {
        tail = (uint8_t)(tail - MQTT_PAYLOAD_QUEUE_COUNT);
    }
    slot = mqtt_payload_slot(tail);
    payload_len = spectrum_mqtt_parse_publish(MQTT_STREAM,
                                              len,
                                              (char *)(slot + 2u),
                                              SPECTRUM_NET_PAYLOAD_MAX,
                                              &packet_id,
                                              &flags);
    mqtt_puback_id(packet_id);
    if (!mqtt_stream_active) {
        return 0u;
    }
    if (payload_len < 0) {
        return 1u;
    }
    slot[0u] = (uint8_t)payload_len;
    slot[1u] = flags;
    ++mqtt_payload_count;
    return 1u;
}

/* Every caller waits WAIT_LONG for a CONNACK/SUBACK into mqtt_packet_ovl. */
static uint8_t mqtt_wait_packet_ovl(uint8_t wanted) __z88dk_fastcall
{
    uint16_t frames = WAIT_LONG;

    while (frames-- != 0u) {
        int16_t got;
        uint8_t type;

#ifndef NETCHESSZX_SPECTRANEXT
        /* Peek only: the caller's retry notice eats BREAK, then Setup. */
        if (spectrum_input_pending_event == MQTT_KEY_CANCEL) {
            break;
        }
#endif
        got = mqtt_read_stream_packet();

        if (got == SPECTRUM_NET_MQTT_READ_TIMEOUT) {
            net_wait_frame();
            continue;
        }
        if (got <= 0) {
            return 0u;
        }
        /* The stream reader only returns complete packets within the cap. */
        type = spectrum_mqtt_type(MQTT_STREAM, (uint8_t)got);
        if (type == wanted) {
            mqtt_copy_ovl(mqtt_packet_ovl, MQTT_STREAM, (uint8_t)got);
            mqtt_consume_stream_packet((uint8_t)got);
            return 1u;
        }
        if (type == SPECTRUM_MQTT_PUBLISH) {
            if (!mqtt_queue_publish_payload_ovl((uint8_t)got)) {
                return 0u;
            }
        } else if (type != SPECTRUM_MQTT_PUBACK &&
                   (type != SPECTRUM_MQTT_PINGRESP || (uint8_t)got > 2u)) {
            return 0u;
        }
        /* PUBACK failure can abort and clear the stream while stashing. */
        if (!mqtt_stream_active) {
            return 0u;
        }
        mqtt_consume_stream_packet((uint8_t)got);
    }
    return 0u;
}
#endif

#include "spectrum/session/mqtt_connect_actions_ovl.c"

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    (defined(NETCHESSZX_NEXT) || defined(NETCHESSZX_SPECTRANEXT))
#include "common/protocol/mqtt_session_protocol.h"
#include "common/protocol/mqtt_session_presence.inc"
#include "spectrum/session/mqtt_presence_ovl.c"

#define MQTT_PRESENCE_PAYLOAD(ctx) \
    ((const char *)((uint16_t)(ctx)[SPECTRUM_OVL_CTX_PTR_LO] | \
                    ((uint16_t)(ctx)[SPECTRUM_OVL_CTX_PTR_HI] << 8)))

/* ctx[0..1] = payload, ctx[2] = retained, ctx[3] = is_host. */
uint8_t mqtt_classify_presence_ovl(uint8_t *ctx) __z88dk_fastcall
{
    return (uint8_t)mqtt_presence_classify(MQTT_PRESENCE_PAYLOAD(ctx), ctx[2],
                                           ctx[3]);
}

/* ctx[0..1] = payload, ctx[2] = game_active, ctx[3] = retained;
   ctx[4] = bad colour out. */
uint8_t mqtt_host_flags_ovl(uint8_t *ctx) __z88dk_fastcall
{
    return mqtt_presence_host_flags(MQTT_PRESENCE_PAYLOAD(ctx), ctx[2], ctx[3],
                                    &ctx[4]);
}
#endif
