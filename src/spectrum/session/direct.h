#ifndef NETCHESSZX_SPECTRUM_SESSION_DIRECT_H
#define NETCHESSZX_SPECTRUM_SESSION_DIRECT_H

#include <stdint.h>

uint8_t netchesszx_session_direct_apply_start_side(const char *payload);
uint8_t netchesszx_session_direct_apply_hello(const char *payload);
/* Classic and Next: kind 0 HELLO, 1 GAME START; overlay.c runs DIRECT. */
uint8_t netchesszx_session_direct_handshake(const char *payload, uint8_t kind);
uint8_t netchesszx_session_direct_send_hello(void);

#endif
