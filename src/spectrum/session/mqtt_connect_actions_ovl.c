#include "common/protocol/mqtt_session_protocol.h"
#include "spectrum/config/session.h"
#include "spectrum/platform/text.h"
#include "spectrum/session/mqtt_wire.h"

static uint8_t mqtt_connect_transport_start_ovl(void);
static uint8_t mqtt_connect_transport_subscribe_side_ovl(void);
static uint8_t mqtt_connect_transport_publish_ovl(const char *suffix,
                                            const char *payload,
                                            uint8_t retain) NETCHESSZX_CALLEE;
static uint8_t mqtt_connect_transport_abort_ovl(void);

#ifdef NETCHESSZX_HOST_SESSION_TEST
extern void netchesszx_host_mqtt_observe_route(uint8_t route);
#define MQTT_CONNECT_PUBLISH_META(suffix, payload, retain) \
    (netchesszx_host_mqtt_observe_route(NETCHESSZX_SESSION_ROUTE_META), \
     mqtt_connect_transport_publish_ovl((suffix), (payload), (retain)))
#define MQTT_CONNECT_PUBLISH_PRESENCE(suffix, payload) \
    (netchesszx_host_mqtt_observe_route(NETCHESSZX_SESSION_ROUTE_PRESENCE), \
     mqtt_connect_transport_publish_ovl((suffix), (payload), 1u))
#else
#define MQTT_CONNECT_PUBLISH_META(suffix, payload, retain) \
    mqtt_connect_transport_publish_ovl((suffix), (payload), (retain))
#define MQTT_CONNECT_PUBLISH_PRESENCE(suffix, payload) \
    mqtt_connect_transport_publish_ovl((suffix), (payload), 1u)
#endif

#if defined(MQTT_CONNECT_ASM) && MQTT_CONNECT_ASM
/* The same steps in Z80: the session payload lives in the overlay scratch
   (mqtt_connect_ovl.c lays it out), the presence suffix in an immediate. */
#define MQTT_ACTIONS_ASM_PAYLOAD MQTT_ASM_PKT+MQTT_ASM_PAYLOAD_OFS
#define MQTT_ACTIONS_ASM_ROUTE_DEFAULT 0
#define MQTT_ACTIONS_ASM_VERB_OFFLINE 0x46
typedef char mqtt_actions_asm_check[
    (MQTT_ACTIONS_ASM_ROUTE_DEFAULT == NETCHESSZX_SESSION_ROUTE_DEFAULT &&
     MQTT_ACTIONS_ASM_VERB_OFFLINE == NETCHESS_MQTT_SESSION_VERB_OFFLINE &&
     NETCHESSZX_SESSION_ROLE_HOST == 0u &&
     MQTT_ASM_PAYLOAD_SIZE == 10u) ? 1 : -1];

uint8_t mqtt_connect_start_ovl(void) __naked
{
#asm
    call _mqtt_connect_transport_start_ovl
    inc l
    dec l
    ret z
    ld a,(_netchesszx_session_role)
    or a
    jr z,_mqtt_activate_side_ovl
    ld a,(_netchesszx_host_color_ready)
    or a
    ld l,1
    ret z
    ; Falls through into mqtt_activate_side_ovl below.
#endasm
}

uint8_t mqtt_activate_side_ovl(void) __naked
{
#asm
    call _spectrum_net_mqtt_presence_suffix
    ld (mqa_suffix+1),hl
    call _mqtt_connect_transport_subscribe_side_ovl
    inc l
    dec l
    jr z,mqa_abort
    ld l,MQTT_ACTIONS_ASM_ROUTE_DEFAULT
    call _spectrum_net_mqtt_presence_payload
    call mqa_presence
    inc l
    dec l
    jr z,mqa_abort
    ld hl,MQTT_ACTIONS_ASM_PAYLOAD
    call _spectrum_net_mqtt_setup_payload
    ; Retained when this side hosts.
    ld a,(_netchesszx_session_role)
    cp 1
    sbc a,a
    and 1
    push af
    inc sp
    ld hl,MQTT_ACTIONS_ASM_PAYLOAD
    push hl
    ld hl,_mqtt_meta_suffix
    push hl
    call _mqtt_connect_transport_publish_ovl
    inc l
    dec l
    ld l,1
    ret nz
    ld l,MQTT_ACTIONS_ASM_ROUTE_DEFAULT
    call _spectrum_net_mqtt_presence_payload
    ld de,MQTT_ACTIONS_ASM_PAYLOAD
    push hl
    push de
    call _spectrum_append_text
    ld hl,MQTT_ACTIONS_ASM_PAYLOAD
    ld (hl),MQTT_ACTIONS_ASM_VERB_OFFLINE
    call mqa_presence
mqa_abort:
    jp _mqtt_connect_transport_abort_ovl
; HL = payload: publish it, retained, to the presence suffix saved above.
mqa_presence:
    pop bc
    ld a,1
    push af
    inc sp
    push hl
mqa_suffix:
    ld hl,0
    push hl
    push bc
    jp _mqtt_connect_transport_publish_ovl
#endasm
}
#else
uint8_t mqtt_activate_side_ovl(void)
{
    char payload[10];
    const char *presence_suffix = spectrum_net_mqtt_presence_suffix();

    if (!mqtt_connect_transport_subscribe_side_ovl() ||
        !MQTT_CONNECT_PUBLISH_PRESENCE(
            presence_suffix, spectrum_net_mqtt_presence_payload(
                NETCHESSZX_SESSION_ROUTE_DEFAULT))) {
        return mqtt_connect_transport_abort_ovl();
    }
    spectrum_net_mqtt_setup_payload(payload);
    if (MQTT_CONNECT_PUBLISH_META(
            mqtt_meta_suffix, payload, netchesszx_session_is_host())) {
        return 1u;
    }
    (void)spectrum_append_text(payload, spectrum_net_mqtt_presence_payload(
        NETCHESSZX_SESSION_ROUTE_DEFAULT));
    payload[0] = NETCHESS_MQTT_SESSION_VERB_OFFLINE;
    (void)MQTT_CONNECT_PUBLISH_PRESENCE(presence_suffix, payload);
    return mqtt_connect_transport_abort_ovl();
}

uint8_t mqtt_connect_start_ovl(void)
{
    if (!mqtt_connect_transport_start_ovl()) {
        return 0u;
    }
    if (netchesszx_session_is_host() || netchesszx_session_identity_host_color_ready()) {
        return mqtt_activate_side_ovl();
    }
    return 1u;
}
#endif
