#ifndef NETCHESSZX_SPECTRUM_SESSION_EVENT_H
#define NETCHESSZX_SPECTRUM_SESSION_EVENT_H

#include <stdint.h>

#ifndef NETCHESSZX_FASTCALL
#ifdef NETCHESSZX_SDCC_IY
#define NETCHESSZX_FASTCALL __z88dk_fastcall
#else
#define NETCHESSZX_FASTCALL
#endif
#endif

typedef enum netchesszx_session_event {
    NETCHESSZX_SESSION_EVENT_UNKNOWN = 0,
    NETCHESSZX_SESSION_EVENT_DIRECT_HELLO,
    NETCHESSZX_SESSION_EVENT_PING,
    NETCHESSZX_SESSION_EVENT_ACK_PING,
    NETCHESSZX_SESSION_EVENT_ACK_MOVE,
    NETCHESSZX_SESSION_EVENT_ACK_RESET,
    NETCHESSZX_SESSION_EVENT_ACK_DRAW,
    NETCHESSZX_SESSION_EVENT_ACK_GAME_START,
    NETCHESSZX_SESSION_EVENT_ACK_RESIGN,
    NETCHESSZX_SESSION_EVENT_NACK_MOVE,
    NETCHESSZX_SESSION_EVENT_NACK_RESET,
    NETCHESSZX_SESSION_EVENT_NACK_DRAW,
    NETCHESSZX_SESSION_EVENT_NACK_GAME_START,
    NETCHESSZX_SESSION_EVENT_BYE,
    NETCHESSZX_SESSION_EVENT_RESET,
    NETCHESSZX_SESSION_EVENT_DRAW,
    NETCHESSZX_SESSION_EVENT_CANCEL_RESET,
    NETCHESSZX_SESSION_EVENT_CANCEL_DRAW,
    NETCHESSZX_SESSION_EVENT_RESIGN,
    NETCHESSZX_SESSION_EVENT_GAME_START,
    NETCHESSZX_SESSION_EVENT_RESTORE_RQ,
    NETCHESSZX_SESSION_EVENT_RESTORE_RY,
    NETCHESSZX_SESSION_EVENT_RESTORE_RN,
    NETCHESSZX_SESSION_EVENT_RESTORE_RS,
    NETCHESSZX_SESSION_EVENT_RESTORE_RA,
    NETCHESSZX_SESSION_EVENT_MOVE,
    NETCHESSZX_SESSION_EVENT_TAKEBACK,
    NETCHESSZX_SESSION_EVENT_CHAT,
    NETCHESSZX_SESSION_EVENT_HOST_BUSY,
    NETCHESSZX_SESSION_EVENT_MQTT_EMPTY,
    NETCHESSZX_SESSION_EVENT_MQTT_PEER_OFFLINE,
    NETCHESSZX_SESSION_EVENT_MQTT_FOREIGN_HOST,
    NETCHESSZX_SESSION_EVENT_MQTT_HOST,
    NETCHESSZX_SESSION_EVENT_MQTT_PEER_READY,
    NETCHESSZX_SESSION_EVENT_MQTT_LOCAL_OFFLINE,
    NETCHESSZX_SESSION_EVENT_MQTT_SEAT_TAKEN,
    NETCHESSZX_SESSION_EVENT_MQTT_TEXT,
    NETCHESSZX_SESSION_EVENT_CANCEL_TAKEBACK,
    NETCHESSZX_SESSION_EVENT_MACH_ZX = 0x41,
    NETCHESSZX_SESSION_EVENT_MACH_NXT,
    NETCHESSZX_SESSION_EVENT_MACH_MAC,
    NETCHESSZX_SESSION_EVENT_MACH_LNX,
    NETCHESSZX_SESSION_EVENT_MACH_PC,
    NETCHESSZX_SESSION_EVENT_MACH_SPCX,
    /* Peer identity shares the MACH block: slot 7 is a valid MNAME. */
    NETCHESSZX_SESSION_EVENT_PEER_NAME
} netchesszx_session_event_t;

#define NETCHESSZX_SESSION_EVENT_MACH_BASE 0x40u
#define NETCHESSZX_SESSION_EVENT_MACH_MASK 0xf8u
#define NETCHESSZX_SESSION_EVENT_IS_MACH(event) \
    ((uint8_t)(((uint8_t)(event) & NETCHESSZX_SESSION_EVENT_MACH_MASK) == \
               NETCHESSZX_SESSION_EVENT_MACH_BASE))
#define NETCHESSZX_SESSION_EVENT_MACH_PLATFORM(event) \
    ((uint8_t)(event) & 0x07u)
#define NETCHESSZX_SESSION_EVENT_IDENTITY_NAME 0x07u

#define NETCHESSZX_SESSION_MQTT_HOST_COLOR_CHANGED 0x01u
#define NETCHESSZX_SESSION_MQTT_HOST_ACTIVATE_SIDE 0x02u
#define NETCHESSZX_SESSION_MQTT_HOST_RETAINED_WAIT 0x04u
#define NETCHESSZX_SESSION_MQTT_HOST_READY_WAIT 0x08u
#define NETCHESSZX_SESSION_MQTT_HOST_PUBLISH_SETUP 0x10u
#define NETCHESSZX_SESSION_MQTT_HOST_NEW_LIVE_SESSION 0x20u

/* Retained boundary: classifier suppresses retained MQTT peer-ready events
   because they would falsely prove liveness. The event retained guard below
   suppresses side-effecting retained events before app dispatch.

   This module owns peer liveness state. MQTT classification also reads the
   configured session id and remote side from session config. If host flag
   handling later aborts on network I/O, the app must reset peer state before
   re-entering the message loop. */
netchesszx_session_event_t netchesszx_session_classify_event(
    const char *payload,
    uint8_t is_mqtt,
    uint8_t retained,
    uint8_t is_host);
netchesszx_session_event_t netchesszx_session_classify_game_payload(
    const char *payload) NETCHESSZX_FASTCALL;

/* SpectraNext: format BUSY in scratch, invalidated by the next overlay call. */
#ifdef NETCHESSZX_SPECTRANEXT
uint8_t netchesszx_session_format_busy(const char *ply) NETCHESSZX_FASTCALL;
#endif

extern uint8_t netchesszx_session_peer_ready_state;
#define netchesszx_session_peer_view() ((uint8_t)netchesszx_session_peer_ready_state)
void netchesszx_session_peer_reset(void);
#define netchesszx_session_peer_clear netchesszx_session_peer_reset
void netchesszx_session_peer_mark_ready(void);
uint8_t netchesszx_session_peer_ready(void);
uint8_t netchesszx_session_mqtt_can_accept_game_start(void);
uint8_t netchesszx_session_event_ignores_retained(netchesszx_session_event_t event,
                                                  uint8_t retained);
/* Next firmware: MQTT_CONNECT runs both (resident elsewhere). */
netchesszx_session_event_t netchesszx_session_mqtt_classify(const char *payload,
                                                            uint8_t retained,
                                                            uint8_t is_host);
uint8_t netchesszx_session_mqtt_host_flags(const char *payload,
                                           uint8_t game_active,
                                           uint8_t retained,
                                           uint8_t *bad_color);

#endif
