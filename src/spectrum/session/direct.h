#ifndef NETCHESSZX_SPECTRUM_SESSION_DIRECT_H
#define NETCHESSZX_SPECTRUM_SESSION_DIRECT_H

#include <stdint.h>

#ifndef NETCHESSZX_FASTCALL
#ifdef NETCHESSZX_SDCC_IY
#define NETCHESSZX_FASTCALL __z88dk_fastcall
#else
#define NETCHESSZX_FASTCALL
#endif
#endif

uint8_t netchesszx_session_direct_apply_start_side(const char *payload)
    NETCHESSZX_FASTCALL;
uint8_t netchesszx_session_direct_apply_hello(const char *payload)
    NETCHESSZX_FASTCALL;
uint8_t netchesszx_session_direct_send_hello(void);

#endif
