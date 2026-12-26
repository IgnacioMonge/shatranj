#include "spectrum/session/direct.h"

#include "common/protocol/direct_session_protocol.h"
#include "spectrum/config/session.h"
#include "spectrum/session/route.h"
#include "spectrum/transport/link.h"

#if NETCHESS_DIRECT_WHITE_OWNER_HOST != NETCHESSZX_COLOR_WHITE || \
    NETCHESS_DIRECT_WHITE_OWNER_GUEST != NETCHESSZX_COLOR_BLACK
#error "direct white owner values must match Shatranj color values"
#endif

/* Firmware: overlay.c has DIRECT run direct_handshake_ovl.c. The host runs the
   same file here, with the C of the Z80 parser. */
#if !defined(NETCHESSZX_SDCC_IY) || defined(NETCHESSZX_HOST_TEST)
#define netchesszx_asm_direct_parse_role_owner netchess_direct_parse_role_owner
#include "spectrum/session/direct_handshake_ovl.c"

uint8_t netchesszx_session_direct_apply_start_side(const char *payload)
{
    return direct_handshake_apply_ovl(payload, 1u);
}

uint8_t netchesszx_session_direct_apply_hello(const char *payload)
{
    return direct_handshake_apply_ovl(payload, 0u);
}
#endif

uint8_t netchesszx_session_direct_send_hello(void)
{
    if (netchesszx_transport_is_mqtt()) {
        return 1u;
    }
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
    return spectrum_link_send_text(
        netchesszx_session_is_host()
            ? netchesszx_session_direct_role_line(
                  netchess_direct_host_hello_prefix,
                  netchesszx_local_is_white())
            : netchess_direct_hello_guest);
#else
    return spectrum_link_send_text(netchess_direct_hello(
        netchesszx_session_is_host(), netchesszx_local_is_white()));
#endif
}
