/* HELLO and GAME START side checks, moved from resident direct.c and
   direct_session_protocol.c. DIRECT runs them: direct_ovl.c includes
   this file. kind 0 = HELLO, 1 = GAME START. */
#include "common/protocol/direct_session_protocol.h"
#include "common/protocol/game_protocol.h"
#include "spectrum/session/identity.h"

uint8_t netchesszx_asm_direct_parse_role_owner(const char *owner,
                                               uint8_t *white_owner);

static uint8_t direct_apply_white_owner_ovl(uint8_t white_owner)
{
    if (white_owner > NETCHESS_DIRECT_WHITE_OWNER_GUEST) {
        return 0u;
    }
    netchesszx_host_color = white_owner;
    netchesszx_local_color = (uint8_t)(white_owner ^ 1u);
    netchesszx_host_color_ready = 1u;
    return 1u;
}

static uint8_t direct_handshake_apply_ovl(const char *payload, uint8_t kind)
{
    uint8_t white_owner;

    if (netchesszx_transport_is_mqtt()) {
        return 1u;
    }
    if (kind != 0u) {
        /* GAME START: the guest takes the side the host announced. */
        if (netchesszx_session_is_host()) {
            return 1u;
        }
        if (!netchesszx_asm_direct_parse_role_owner(
                netchess_after_prefix(payload, netchess_direct_start_prefix),
                &white_owner)) {
            return 0u;
        }
        return direct_apply_white_owner_ovl(white_owner);
    }
    if (netchesszx_session_is_host()) {
        return netchess_text_is(payload, netchess_direct_hello_guest);
    }
    if (!netchesszx_asm_direct_parse_role_owner(
            netchess_after_prefix(payload, netchess_direct_host_hello_prefix),
            &white_owner)) {
        return 0u;
    }
    if (netchesszx_host_color_ready &&
        netchesszx_host_color != white_owner) {
        return 0u;
    }
    return direct_apply_white_owner_ovl(white_owner);
}
