#include "common/protocol/game_protocol.h"
#include "common/protocol/game_protocol_internal.h"

#ifdef NETCHESSZX_SDCC_IY
#define NETCHESSZX_FASTCALL __z88dk_fastcall
#else
#define NETCHESSZX_FASTCALL
#endif

#ifndef NETCHESSZX_SDCC_IY
/* The Spectrum aliases ACK, DRAW and TAKEBACK to the tails of NACK, CANCEL
   DRAW and CANCEL TAKEBACK (asm/spectrum/shrink_kernels.asm). */
const char NETCHESS_PROTO_ACK_PREFIX[] = "ACK ";
#endif
const char NETCHESS_PROTO_NACK_PREFIX[] = "NACK ";
const char NETCHESS_PROTO_MOVE_PREFIX[] = "MOVE ";
const char NETCHESS_PROTO_CHAT_PREFIX[] = "CHAT ";
#ifndef NETCHESSZX_SDCC_IY
const char NETCHESS_PROTO_DRAW[] = "DRAW";
#endif
const char NETCHESS_PROTO_CANCEL_DRAW[] = "CANCEL DRAW";
const char NETCHESS_PROTO_CANCEL_RESET[] = "CANCEL RESET";
const char NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX[] = "CANCEL TAKEBACK ";
const char NETCHESS_PROTO_TAKEBACK_ACK_SUFFIX[] = " TK";
const char NETCHESS_PROTO_ACK_RESIGN[] = "ACK RESIGN";
#ifndef NETCHESSZX_SDCC_IY
/* The Spectrum aliases it to the tail of "ACK GAME START" (app.c). */
const char NETCHESS_PROTO_GAME_START[] = "GAME START";
#endif
const char NETCHESS_PROTO_NACK_RESET[] = "NACK RESET";
const char NETCHESS_PROTO_BYE[] = "BYE";
#ifndef NETCHESSZX_SDCC_IY
const char NETCHESS_PROTO_TAKEBACK_PREFIX[] = "TAKEBACK ";
#endif
const char NETCHESS_PROTO_ACK_PING[] = "ACK PING";

#ifdef NETCHESSZX_SDCC_IY
uint8_t netchesszx_asm_proto_copy_token(const char **p,
                                        char *out,
                                        uint8_t cap);
uint8_t netchesszx_asm_move_syntax_ok(const char *move, uint8_t len);
#define proto_copy_token netchesszx_asm_proto_copy_token
#define move_syntax_ok netchesszx_asm_move_syntax_ok
#endif

#ifndef NETCHESSZX_SDCC_IY
const char *netchess_after_prefix(const char *text, const char *prefix)
{
    while (*prefix != '\0') {
        if (*text++ != *prefix++) {
            return 0;
        }
    }
    return text;
}

unsigned char netchess_text_is(const char *text, const char *token)
{
    const char *tail = netchess_after_prefix(text, token);

    return (unsigned char)(tail != 0 && *tail == '\0');
}
#endif

#ifndef NETCHESSZX_SDCC_IY
static uint8_t proto_copy_token(const char **p, char *out, uint8_t cap)
{
    uint8_t n = 0u;

    if (cap == 0u) {
        return 0u;
    }
    while (**p != '\0' && **p != ' ' && n + 1u < cap) {
        out[n++] = **p;
        ++*p;
    }
    out[n] = '\0';
    return n;
}

static uint8_t is_file_char(char c) NETCHESSZX_FASTCALL
{
    return (uint8_t)(c >= 'a' && c <= 'h');
}

static uint8_t is_rank_char(char c) NETCHESSZX_FASTCALL
{
    return (uint8_t)(c >= '1' && c <= '8');
}

static uint8_t is_promotion_char(char c) NETCHESSZX_FASTCALL
{
    return (uint8_t)(c == 'q' || c == 'r' || c == 'b' || c == 'n');
}

static uint8_t move_syntax_ok(const char *move, uint8_t len)
{
    if (len != 4u && len != 5u) {
        return 0u;
    }
    if (!is_file_char(move[0]) || !is_rank_char(move[1]) ||
        !is_file_char(move[2]) || !is_rank_char(move[3])) {
        return 0u;
    }
    return (uint8_t)(len == 4u || is_promotion_char(move[4]));
}
#endif

#ifndef NETCHESSZX_SDCC_IY
uint8_t netchess_proto_copy_digits(const char **p, char *out, uint8_t cap)
{
    uint8_t n = 0u;

    if (cap == 0u) {
        return 0u;
    }
    while (**p >= '0' && **p <= '9' && n + 1u < cap) {
        out[n++] = **p;
        ++*p;
    }
    out[n] = '\0';
    return n;
}
#endif

#ifndef NETCHESSZX_SDCC_IY
void netchess_proto_copy_rest(const char *p, char *out, uint8_t cap)
{
    uint8_t n = 0u;

    if (cap == 0u) {
        return;
    }
    while (*p != '\0' && n + 1u < cap) {
        out[n++] = *p++;
    }
    out[n] = '\0';
}
#endif

#ifndef PROTO_PARSE_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define PROTO_PARSE_ASM 1
#else
#define PROTO_PARSE_ASM 0
#endif
#endif

#if PROTO_PARSE_ASM
/* The Z80 below takes the after_prefix tail as rx + 5 and the SDCC stack
   frame: 2-byte pointers, 1-byte caps, arguments from SP + 2. Vector:
   tests/tools/test_c2asm_proto_parse_res.py. */
typedef char proto_parse_asm_check[
    sizeof(NETCHESS_PROTO_MOVE_PREFIX) == 6u &&
    sizeof(NETCHESS_PROTO_CHAT_PREFIX) == 6u &&
    sizeof(const char *) == 2u && sizeof(uint8_t) == 1u &&
    ' ' == 0x20 && '0' == 0x30 ? 1 : -1];

uint8_t netchess_proto_parse_move(const char *rx,
                                  char *ply,
                                  uint8_t ply_cap,
                                  char *move,
                                  uint8_t move_cap,
                                  char *notation,
                                  uint8_t notation_cap) __naked
{
    (void)rx;
    (void)ply;
    (void)ply_cap;
    (void)move;
    (void)move_cap;
    (void)notation;
    (void)notation_cap;
#asm
    ; SP+2 rx, +4 ply, +6 ply_cap, +7 move, +9 move_cap, +10 notation,
    ; +12 notation_cap. The local p sits on top of the stack across calls.
    pop bc
    pop de
    push de
    push bc
    ld hl,_NETCHESS_PROTO_MOVE_PREFIX
    push hl
    push de
    call _netchess_after_prefix
    ld a,h
    or l
    ret z
    push hl
    ld l,10
    call pm_digits
    pop de
    ld a,l
    or a
    ret z
    ld a,(de)
    cp 0x20
    jr nz,pm_ret0
    inc de
    push de
    ld l,13
    call pm_token
    pop de
    push de
    ld a,(de)
    or a
    jr z,pm_move_end
    cp 0x20
    jr nz,pm_ret0_pop
pm_move_end:
    ld a,l
    push af
    inc sp
    ld hl,10
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    push hl
    call _netchesszx_asm_move_syntax_ok
    pop af
    inc sp
    ld a,l
    or a
    jr z,pm_ret0_pop
    ld hl,14
    add hl,sp
    ld c,(hl)
    dec hl
    ld d,(hl)
    dec hl
    ld e,(hl)
    ld a,c
    or a
    jr z,pm_no_clear
    xor a
    ld (de),a
pm_no_clear:
    pop hl
    ld a,(hl)
    or a
    jr z,pm_ret1
    inc hl
    ld a,(hl)
    or a
    jr z,pm_ret0
    ld a,c
    or a
    jr z,pm_scan
    push de
    push hl
    ld l,18
    call pm_token
    pop hl
    pop de
    ld a,(de)
    sub 0x30
    cp 10
    jr nc,pm_scan
    xor a
    ld (de),a
pm_scan:
    ld a,(hl)
    or a
    jr z,pm_ret1
    cp 0x20
    jr z,pm_ret0
    inc hl
    jr pm_scan
pm_ret1:
    ld l,1
    ret
pm_ret0_pop:
    pop de
pm_ret0:
    ld l,0
    ret

    ; L = offset from SP, here, of the cap after an (out, cap) argument
    ; pair; p is the word above the return address. Calls the copy kernel
    ; with (&p, out, cap) and returns its L.
pm_digits:
    ld bc,_netchess_proto_copy_digits
    jr pm_copy
pm_token:
    ld bc,_netchesszx_asm_proto_copy_token
pm_copy:
    ld h,0
    add hl,sp
    ld a,(hl)
    dec hl
    ld d,(hl)
    dec hl
    ld e,(hl)
    ld hl,2
    add hl,sp
    push af
    inc sp
    push de
    push hl
    ld h,b
    ld l,c
    call pm_jp
    pop af
    pop af
    inc sp
    ret
pm_jp:
    jp (hl)
#endasm
}

uint8_t netchess_proto_parse_chat(const char *rx,
                                  char *text,
                                  uint8_t text_cap) __naked
{
    (void)rx;
    (void)text;
    (void)text_cap;
#asm
    ; SP+2 rx, +4 text, +6 text_cap.
    pop bc
    pop de
    push de
    push bc
    ld hl,6
    add hl,sp
    ld a,(hl)
    or a
    jr z,pc_rla
    push hl
    ld hl,_NETCHESS_PROTO_CHAT_PREFIX
    push hl
    push de
    call _netchess_after_prefix
    pop de
    ld a,h
    or l
    ret z
    ex de,hl
    ld a,(hl)
    dec hl
    ld b,(hl)
    dec hl
    ld c,(hl)
    push bc
    push af
    inc sp
    push bc
    push de
    call _netchess_proto_copy_rest
    pop af
    pop af
    inc sp
    pop hl
    xor a
    cp (hl)
pc_rla:
    rla
    ld l,a
    ret
#endasm
}
#else
uint8_t netchess_proto_parse_move(const char *rx,
                                  char *ply,
                                  uint8_t ply_cap,
                                  char *move,
                                  uint8_t move_cap,
                                  char *notation,
                                  uint8_t notation_cap)
{
    const char *p;
    uint8_t n;
    uint8_t move_len;

    if (netchess_after_prefix(rx, NETCHESS_PROTO_MOVE_PREFIX) == 0) {
        return 0u;
    }

    p = rx + 5u;
    n = netchess_proto_copy_digits(&p, ply, ply_cap);
    if (n == 0u || *p != ' ') {
        return 0u;
    }
    ++p;

    move_len = proto_copy_token(&p, move, move_cap);
    if ((*p != '\0' && *p != ' ') || !move_syntax_ok(move, move_len)) {
        return 0u;
    }

    if (notation_cap != 0u) {
        notation[0] = '\0';
    }
    if (*p == ' ') {
        ++p;
        if (*p == '\0') {
            return 0u;
        }
        if (notation_cap != 0u) {
            proto_copy_token(&p, notation, notation_cap);
            if (notation[0] >= '0' && notation[0] <= '9') {
                notation[0] = '\0';
            }
        }
        while (*p != '\0' && *p != ' ') {
            ++p;
        }
    }
    return (uint8_t)(*p == '\0');
}

uint8_t netchess_proto_parse_chat(const char *rx,
                                  char *text,
                                  uint8_t text_cap)
{
    if (text_cap == 0u || netchess_after_prefix(rx, NETCHESS_PROTO_CHAT_PREFIX) == 0) {
        return 0u;
    }
    netchess_proto_copy_rest(rx + 5u, text, text_cap);
    return (uint8_t)(text[0] != '\0');
}
#endif
