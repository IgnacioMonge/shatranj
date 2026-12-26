/* "J <sid>" and "<verb> W|B [sid]". mqtt_session_protocol.c holds them on the
   host; on Next and SpectraNext only MQTT_CONNECT does. */
uint8_t netchess_mqtt_session_parse_join(const char *payload,
                                         uint16_t *session_id)
{
    if (payload[0] != 'J' || payload[1] != ' ') {
        return 0u;
    }
    return netchess_mqtt_session_parse_sid_end(payload + 2u, session_id);
}

uint8_t netchess_mqtt_session_parse_side(const char *payload,
                                         char verb,
                                         char *side,
                                         uint16_t *session_id,
                                         uint8_t *has_session_id)
{
    if (payload[0] != verb || payload[1] != ' ') {
        return 0u;
    }
    if (payload[2u] != 'W' && payload[2u] != 'B') {
        return 0u;
    }
    *side = payload[2u];
    if (payload[3u] == '\0') {
        *session_id = 0u;
        *has_session_id = 0u;
        return 1u;
    }
    if (payload[3u] != ' ') {
        return 0u;
    }
    if (!netchess_mqtt_session_parse_sid_end(payload + 4u, session_id)) {
        return 0u;
    }
    *has_session_id = 1u;
    return 1u;
}
