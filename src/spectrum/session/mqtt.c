#include "spectrum/session/event.h"
#include "spectrum/session/mqtt.h"

/* Classic firmware: session/event.c runs these in its MQTT presence Z80
   (same guard). Next and SpectraNext: MQTT_CONNECT does. */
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
      (defined(NETCHESSZX_NEXT) || defined(NETCHESSZX_SPECTRANEXT))) && \
    !MQTT_PRESENCE_ASM
#include "spectrum/session/mqtt_presence_ovl.c"

uint8_t netchesszx_session_mqtt_side_relation(const char *payload, char verb)
{
    return mqtt_presence_side_relation(payload, verb);
}

netchesszx_session_event_t netchesszx_session_mqtt_classify(const char *payload,
                                                            uint8_t retained,
                                                            uint8_t is_host)
{
    return mqtt_presence_classify(payload, retained, is_host);
}

uint8_t netchesszx_session_mqtt_host_flags(const char *payload,
                                           uint8_t game_active,
                                           uint8_t retained,
                                           uint8_t *bad_color)
{
    return mqtt_presence_host_flags(payload, game_active, retained, bad_color);
}
#endif
