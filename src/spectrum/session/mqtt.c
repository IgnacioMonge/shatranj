#include "spectrum/session/mqtt.h"

#include "spectrum/config/session.h"

/* Classic firmware: session/event.c runs side_relation in its MQTT
   presence Z80 (same guard). */
#ifndef MQTT_PRESENCE_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST) && !defined(NETCHESSZX_NEXT) && \
    !defined(NETCHESSZX_SPECTRANEXT)
#define MQTT_PRESENCE_ASM 1
#else
#define MQTT_PRESENCE_ASM 0
#endif
#endif

#if !(defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
      defined(NETCHESSZX_NEXT)) && !MQTT_PRESENCE_ASM
uint8_t netchesszx_session_mqtt_side_relation(const char *payload, char verb)
{
    char side;
    uint16_t session_id;
    uint8_t has_session_id;
    uint8_t relation;

    if (!netchess_mqtt_session_parse_side(payload,
                                          verb,
                                          &side,
                                          &session_id,
                                          &has_session_id)) {
        return 0u;
    }
    relation = side == netchesszx_local_side_char()
        ? NETCHESSZX_SESSION_MQTT_SIDE_LOCAL
        : NETCHESSZX_SESSION_MQTT_SIDE_REMOTE;
    if (has_session_id && session_id == netchesszx_mqtt_session_id) {
        relation |= NETCHESSZX_SESSION_MQTT_SIDE_CURRENT;
    }
    return relation;
}
#endif
