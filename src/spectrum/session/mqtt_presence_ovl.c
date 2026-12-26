/* MQTT presence: the classifier's MQTT tail and the host-payload flags.
   mqtt_connect_ovl.c includes this file on Next and SpectraNext firmware,
   mqtt.c on the host; Classic runs the Z80 of event.c. */
#include "common/protocol/mqtt_session_protocol.h"
#include "spectrum/config/session.h"
#include "spectrum/session/event.h"
#include "spectrum/session/mqtt.h"

static uint8_t mqtt_presence_side_relation(const char *payload, char verb)
{
    char side;
    uint16_t session_id;
    uint8_t has_session_id;
    uint8_t relation;

    if (!netchess_mqtt_session_parse_side(payload, verb, &side, &session_id,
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

static netchesszx_session_event_t mqtt_presence_classify(const char *payload,
                                                         uint8_t retained,
                                                         uint8_t is_host)
{
    if (payload[0] == '\0') {
        return NETCHESSZX_SESSION_EVENT_MQTT_EMPTY;
    }
    switch (payload[0]) {
    case 'F': {
        uint8_t relation =
            mqtt_presence_side_relation(payload, 'F');

        /* F without the current session id is a stray client's will and
           cannot kill a live game. */
        if (relation == (NETCHESSZX_SESSION_MQTT_SIDE_REMOTE |
                         NETCHESSZX_SESSION_MQTT_SIDE_CURRENT)) {
            return NETCHESSZX_SESSION_EVENT_MQTT_PEER_OFFLINE;
        }
        if ((relation & NETCHESSZX_SESSION_MQTT_SIDE_LOCAL) != 0u) {
            return NETCHESSZX_SESSION_EVENT_MQTT_LOCAL_OFFLINE;
        }
        break;
    }
    case 'H':
        if (is_host) {
            uint8_t host_color;
            uint16_t session_id;

            if (netchesszx_session_mqtt_parse_host_payload(payload,
                                                           &host_color,
                                                           &session_id) &&
                session_id != netchesszx_mqtt_session_id) {
                return NETCHESSZX_SESSION_EVENT_MQTT_FOREIGN_HOST;
            }
        } else if (payload[1] == ' ') {
            return NETCHESSZX_SESSION_EVENT_MQTT_HOST;
        }
        break;
    case 'J':
        if (!retained && is_host) {
            uint16_t session_id;

            if (netchess_mqtt_session_parse_join(payload, &session_id) &&
                session_id == netchesszx_mqtt_session_id) {
                return NETCHESSZX_SESSION_EVENT_MQTT_PEER_READY;
            }
        }
        break;
    case 'M':
        break;
    case 'O':
        /* Only a retained O for our own side AND the probed session proves
           occupancy. Stale sessions and live echoes fall through. */
        if (retained && !is_host &&
            mqtt_presence_side_relation(payload, 'O') ==
                (NETCHESSZX_SESSION_MQTT_SIDE_LOCAL |
                 NETCHESSZX_SESSION_MQTT_SIDE_CURRENT)) {
            return NETCHESSZX_SESSION_EVENT_MQTT_SEAT_TAKEN;
        }
        break;
    default:
        return NETCHESSZX_SESSION_EVENT_MQTT_TEXT;
    }
    return NETCHESSZX_SESSION_EVENT_UNKNOWN;
}

static uint8_t mqtt_presence_host_flags(const char *payload,
                                        uint8_t game_active,
                                        uint8_t retained,
                                        uint8_t *bad_color)
{
    uint8_t host_color;
    uint8_t old_local;
    uint8_t color_changed;
    uint8_t new_live_session;
    uint8_t ready_mode;
    uint16_t session_id;
    uint8_t flags = 0u;

    *bad_color = 0u;
    if (game_active) {
        return 0u;
    }
    if (!netchesszx_session_mqtt_parse_host_payload(payload,
                                                    &host_color,
                                                    &session_id)) {
        *bad_color = 1u;
        return 0u;
    }
    if (retained) {
        return NETCHESSZX_SESSION_MQTT_HOST_RETAINED_WAIT;
    }
    new_live_session = (uint8_t)(netchesszx_mqtt_session_id != 0u &&
                                 session_id != netchesszx_mqtt_session_id);
    netchesszx_mqtt_session_id = session_id;
    old_local = netchesszx_local_color;
    /* 1 = already ready, 2 = this host payload made the side ready. */
    ready_mode = (uint8_t)(!new_live_session && netchesszx_host_color_ready
                               ? 1u : 2u);
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_JOIN,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 host_color);
    color_changed = (uint8_t)(old_local != netchesszx_local_color);
    if (new_live_session ||
        (color_changed && netchesszx_session_peer_ready_state)) {
        netchesszx_session_peer_ready_state = 0u;
        flags |= NETCHESSZX_SESSION_MQTT_HOST_NEW_LIVE_SESSION;
    }
    if (color_changed) {
        ready_mode = 2u;
        flags |= NETCHESSZX_SESSION_MQTT_HOST_COLOR_CHANGED;
    }
    if (ready_mode == 2u) {
        flags |= NETCHESSZX_SESSION_MQTT_HOST_ACTIVATE_SIDE;
    }
    if (!netchesszx_session_peer_ready_state) {
        if (ready_mode == 1u) {
            flags |= NETCHESSZX_SESSION_MQTT_HOST_PUBLISH_SETUP;
        }
        netchesszx_session_peer_ready_state = 1u;
        flags |= NETCHESSZX_SESSION_MQTT_HOST_READY_WAIT;
    }
    return flags;
}
