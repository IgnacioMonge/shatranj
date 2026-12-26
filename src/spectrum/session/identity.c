#include "spectrum/session/identity.h"
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#include "common/protocol/direct_session_protocol.h"
#include "spectrum/platform/text.h"
#include "spectrum/transport/link.h"
#endif

uint8_t netchesszx_session_role = NETCHESSZX_SESSION_ROLE_HOST;
uint8_t netchesszx_transport = NETCHESSZX_TRANSPORT_MQTT;
uint8_t netchesszx_local_color = NETCHESSZX_COLOR_WHITE;
uint8_t netchesszx_host_color = NETCHESSZX_COLOR_WHITE;
uint8_t netchesszx_host_color_ready = 1u;
uint16_t netchesszx_mqtt_session_id = 0u;

#ifndef SESSION_IDENTITY_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define SESSION_IDENTITY_ASM 1
#else
#define SESSION_IDENTITY_ASM 0
#endif
#endif

#if SESSION_IDENTITY_ASM
typedef char session_identity_asm_check[
    NETCHESSZX_SESSION_ROLE_HOST == 0u && NETCHESSZX_SESSION_ROLE_JOIN == 1u &&
    NETCHESSZX_TRANSPORT_DIRECT == 0u && NETCHESSZX_TRANSPORT_MQTT == 1u &&
    NETCHESSZX_COLOR_WHITE == 0u && NETCHESSZX_COLOR_BLACK == 1u ? 1 : -1];

/* Normalizes the three argument bytes in place, as the C does (event.c pops
   the normalized host colour), then stores them; local = host ^ role. */
void netchesszx_session_configure(uint8_t role,
                                  uint8_t transport,
                                  uint8_t host_color) __naked
{
    (void)role;
    (void)transport;
    (void)host_color;
#asm
    ld hl,2
    add hl,sp
    ld a,(hl)
    dec a
    jr z,sc_role
    ld (hl),0
sc_role:
    ld a,(hl)
    ld (_netchesszx_session_role),a
    ld c,a
    inc hl
    ld a,(hl)
    or a
    jr z,sc_transport
    ld (hl),1
sc_transport:
    ld a,(hl)
    ld (_netchesszx_transport),a
    inc hl
    ld a,(hl)
    dec a
    jr z,sc_host
    ld (hl),0
sc_host:
    ld a,(hl)
    ld (_netchesszx_host_color),a
    xor c
    ld (_netchesszx_local_color),a
    ld a,1
    ld (_netchesszx_host_color_ready),a
    ret
#endasm
}
#else
void netchesszx_session_configure(uint8_t role,
                                  uint8_t transport,
                                  uint8_t host_color)
{
    if (role != NETCHESSZX_SESSION_ROLE_JOIN) {
        role = NETCHESSZX_SESSION_ROLE_HOST;
    }
    if (host_color != NETCHESSZX_COLOR_BLACK) {
        host_color = NETCHESSZX_COLOR_WHITE;
    }

    if (transport != NETCHESSZX_TRANSPORT_DIRECT) {
        transport = NETCHESSZX_TRANSPORT_MQTT;
    }

    netchesszx_session_role = role;
    netchesszx_transport = transport;
    netchesszx_host_color = host_color;
    netchesszx_local_color = (role == NETCHESSZX_SESSION_ROLE_HOST)
                                  ? host_color
                                  : (uint8_t)(host_color ^ 1u);
    netchesszx_host_color_ready = 1u;
}
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)

#if SESSION_IDENTITY_ASM
/* Both entries reach il_line with DE = prefix and Z set for "HOST"; the
   buffer and the owner text wait on the stack under the first append. */
const char *netchesszx_session_direct_role_line(const char *prefix,
                                                uint8_t host_is_white)
    __naked
{
    (void)prefix;
    (void)host_is_white;
#asm
    EXTERN netchesszx_load_stack_args2
    call netchesszx_load_stack_args2
    ld a,c
    sub 1
    sbc a,a
    jr il_line
_netchesszx_session_start_text:
    ld a,(_netchesszx_transport)
    dec a
    ld hl,_NETCHESS_PROTO_GAME_START
    ret z
    ld de,_netchess_direct_start_prefix
    ld a,(_netchesszx_local_color)
    or a
il_line:
    push af
    push de
    call _spectrum_net_payload_scratch
    pop de
    pop af
    push hl
    ld bc,il_host
    jr z,il_owner
    ld bc,_netchess_direct_hello_guest+13
il_owner:
    push bc
    push de
    push hl
    call _spectrum_append_text
    push hl
    call _spectrum_append_text
    pop hl
    ret
    SECTION rodata_compiler
il_host:
    defm "HOST"
    defb 0
    SECTION code_compiler
#endasm
}
#else
const char *netchesszx_session_direct_role_line(const char *prefix,
                                                uint8_t host_is_white)
{
    char *buf = spectrum_net_payload_scratch();
    char *end = spectrum_append_text(buf, prefix);

    spectrum_append_text(end, host_is_white ? "HOST"
                                            : netchess_direct_hello_guest + 13u);
    return buf;
}
#endif
#endif

#if !SESSION_IDENTITY_ASM
const char *netchesszx_session_start_text(void)
{
    if (netchesszx_transport_is_mqtt()) {
        return netchesszx_text_game_start;
    }
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
    return netchesszx_session_direct_role_line(netchess_direct_start_prefix,
                                               netchesszx_local_is_white());
#else
    return netchesszx_local_is_white()
               ? "GAME START WHITE=HOST"
               : "GAME START WHITE=GUEST";
#endif
}
#endif

#if SESSION_IDENTITY_ASM
uint16_t netchesszx_session_enter_cpu(void) __naked
{
#asm
    ld hl,_netchesszx_session_role
    ld e,(hl)
    ld (hl),0
    ld hl,_netchesszx_host_color
    ld d,(hl)
    ld a,(_netchesszx_local_color)
    ld (hl),a
    ex de,hl
    ret
#endasm
}

void netchesszx_session_leave_cpu(uint16_t saved) NETCHESSZX_FASTCALL __naked
{
    (void)saved;
#asm
    ld a,l
    ld (_netchesszx_session_role),a
    ld a,h
    ld (_netchesszx_host_color),a
    ret
#endasm
}

uint8_t netchesszx_session_set_cpu_color(uint8_t local_color)
    NETCHESSZX_FASTCALL __naked
{
    (void)local_color;
#asm
    ld a,(_netchesszx_local_color)
    ld e,a
    ld a,l
    ld (_netchesszx_local_color),a
    ld (_netchesszx_host_color),a
    ld l,e
    ret
#endasm
}
#else
uint16_t netchesszx_session_enter_cpu(void)
{
    uint16_t saved = (uint16_t)(((uint16_t)netchesszx_host_color << 8) |
                                netchesszx_session_role);

    netchesszx_session_role = NETCHESSZX_SESSION_ROLE_HOST;
    netchesszx_host_color = netchesszx_local_color;
    return saved;
}

void netchesszx_session_leave_cpu(uint16_t saved) NETCHESSZX_FASTCALL
{
    netchesszx_session_role = (uint8_t)saved;
    netchesszx_host_color = (uint8_t)(saved >> 8);
}

uint8_t netchesszx_session_set_cpu_color(uint8_t local_color)
    NETCHESSZX_FASTCALL
{
    uint8_t prev = netchesszx_local_color;

    netchesszx_local_color = local_color;
    netchesszx_host_color = local_color;
    return prev;
}
#endif
