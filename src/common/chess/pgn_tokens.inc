/* Shared cold-local token handling: TEXT and TAG never nest. */
/* The per-byte helpers run in ASM in the PGN overlays; the Qt client and
   host builds keep the C. A test may predefine 0 for the C reference. */
#ifndef PGN_ASM_KERNELS
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define PGN_ASM_KERNELS 1
#else
#define PGN_ASM_KERNELS 0
#endif
#endif
#if PGN_ASM_KERNELS
#include <stddef.h>
typedef char pgn_tokens_asm_contract[
    offsetof(netchesszx_pgn_parser_t, offset) == 0 &&
    offsetof(netchesszx_pgn_parser_t, text) == 4 &&
    offsetof(netchesszx_pgn_parser_t, len) == 148 &&
    offsetof(netchesszx_pgn_parser_t, state) == 150 &&
    offsetof(netchesszx_pgn_parser_t, result) == 153 &&
    offsetof(netchesszx_pgn_parser_t, header_result) == 154 &&
    offsetof(netchesszx_pgn_parser_t, has_move) == 157 &&
    offsetof(netchesszx_pgn_parser_t, movetext) == 158 &&
    offsetof(netchesszx_pgn_parser_t, number_pending) == 159 &&
    offsetof(netchesszx_pgn_parser_t, error) == 162 &&
    PGN_SCAN == 0 && NETCHESSZX_PGN_NONE == 0 &&
    NETCHESSZX_PGN_MOVE == 1 && NETCHESSZX_PGN_RESULT == 2 &&
    NETCHESSZX_PGN_ERR_SYNTAX == -2 && NETCHESSZX_PGN_ERR_RESULT == -5 &&
    NETCHESSZX_PGN_WHITE_WINS == 1 && NETCHESSZX_PGN_BLACK_WINS == 2 &&
    NETCHESSZX_PGN_DRAW == 3 && NETCHESSZX_PGN_UNFINISHED == 4 ? 1 : -1];

/* HL = token. Two passes: s[0] must be ! or ?, then s[1] may end the token;
   otherwise s[1] must be a mark and s[2] must end it. */
static uint8_t annotation(const char *s) __z88dk_fastcall __naked
{
    (void)s;
#asm
    ld b,2
ann_mark:
    ld a,(hl)
    cp 0x21
    jr z,ann_next
    cp 0x3f
    jr nz,ann_no
ann_next:
    inc hl
    ld a,(hl)
    or a
    jr z,ann_yes
    djnz ann_mark
ann_no:
    ld l,0
    ret
ann_yes:
    ld l,1
    ret
#endasm
}
#else
static uint8_t annotation(const char *s)
{
    return (*s == '!' || *s == '?') &&
        (s[1] == '\0' || ((s[1] == '!' || s[1] == '?') && s[2] == '\0'));
}
#endif


#if PGN_ASM_KERNELS
#if !(defined(NETCHESSZX_PGN_LEX_ONLY) && !defined(NETCHESSZX_SPECTRANEXT) && \
      (!defined(PGN_LEX_ASM) || PGN_LEX_ASM))
static int8_t fail(netchesszx_pgn_parser_t *p, int error) __z88dk_callee __naked
{
    (void)p;
    (void)error;
#asm
    pop hl
    pop de
    pop bc
    push hl
    ld hl, 162
    add hl, de
    ld (hl), c
    ld l, c
    ret
#endasm
}
#endif
#else
static int8_t fail(netchesszx_pgn_parser_t *p, int error)
{
    p->error = (int8_t)error;
    return error;
}
#endif

#if PGN_ASM_KERNELS
/* HL = parser; offset is its first field, a little-endian uint32_t. */
static void advance(netchesszx_pgn_parser_t *p) __z88dk_fastcall __naked
{
    (void)p;
#asm
    inc (hl)
    ret nz
    inc hl
    inc (hl)
    ret nz
    inc hl
    inc (hl)
    ret nz
    inc hl
    inc (hl)
    ret
#endasm
}
#else
static void advance(netchesszx_pgn_parser_t *p)
{
#ifdef NETCHESSZX_FIXED_LOW_RAM
    /* The Z80's little-endian counter avoids pulling 32-bit helpers cold. */
    uint8_t *bytes = (uint8_t *)&p->offset;
    if (++bytes[0] == 0u) {
        if (++bytes[1] == 0u) {
            if (++bytes[2] == 0u) {
                ++bytes[3];
            }
        }
    }
#else
    ++p->offset;
#endif
}
#endif

#if PGN_ASM_KERNELS
/* Stack: p, then byte and max as one word (callee pops). text[len++] = byte
   with its NUL; len == max sets and returns ERR_LIMIT (-3) instead. */
static int8_t append(netchesszx_pgn_parser_t *p, uint8_t byte, uint8_t max)
    __z88dk_callee __naked
{
    (void)p;
    (void)byte;
    (void)max;
#asm
    pop hl
    pop de
    pop bc
    push hl
    ld hl,148
    add hl,de
    ld a,(hl)
    cp b
    jr z,ap_limit
    inc (hl)
    ld l,a
    ld h,0
    add hl,de
    inc hl
    inc hl
    inc hl
    inc hl
    ld (hl),c
    inc hl
    ld (hl),0
    ld l,0
    ret
ap_limit:
    ld de,14
    add hl,de
    ld (hl),0xfd
    ld l,0xfd
    ret
#endasm
}
#else
static int8_t append(netchesszx_pgn_parser_t *p, uint8_t byte, uint8_t max)
{
    if (p->len == max) {
        return fail(p, NETCHESSZX_PGN_ERR_LIMIT);
    }
    p->text[p->len++] = (char)byte;
    p->text[p->len] = '\0';
    return NETCHESSZX_PGN_NONE;
}
#endif

#ifdef NETCHESSZX_SDCC_IY
/* PGN overlays: the resident compare instead of a linked strcmp. */
unsigned char spectrum_streq(const char *a, const char *b) __z88dk_callee;
#define pgn_same(a, b) spectrum_streq((a), (b))
#else
#define pgn_same(a, b) (strcmp((a), (b)) == 0)
#endif

#if PGN_ASM_KERNELS
/* Space is unused when both ASM pumps are active, though SpectraNext and
   C fallback builds (-DPGN_LEX_ASM=0 / -DPGN_TAG_FEED_ASM=0) still call it. */
#if defined(NETCHESSZX_SPECTRANEXT) || \
    (defined(PGN_LEX_ASM) && !PGN_LEX_ASM) || \
    (defined(PGN_TAG_FEED_ASM) && !PGN_TAG_FEED_ASM)
/* L = byte: 1 for space, tab, CR or LF. */
static uint8_t space(uint8_t c) __z88dk_fastcall __naked
{
    (void)c;
#asm
    ld a,l
    ld l,1
    cp 32
    ret z
    cp 13
    ret z
    sub 9
    cp 2
    ret c
    dec l
    ret
#endasm
}
#endif
#else
static uint8_t space(uint8_t c)
{
    return c == ' ' || c == '\t' || c == '\r' || c == '\n';
}
#endif

#if PGN_ASM_KERNELS
/* HL = token. Returns the 1-based index of the matching result word in
   rt_words (the C order), or 0. spectrum_streq leaves B alone. */
static uint8_t result_token(const char *text) __z88dk_fastcall __naked
{
    (void)text;
#asm
    ld de,rt_words
    ld b,1
rt_try:
    push hl
    push de
    push de
    push hl
    call _spectrum_streq
    ld a,l
    pop de
    pop hl
    or a
    jr nz,rt_hit
rt_skip:
    ld a,(de)
    inc de
    or a
    jr nz,rt_skip
    inc b
    ld a,b
    cp 5
    jr c,rt_try
    ld l,0
    ret
rt_hit:
    ld l,b
    ret
rt_words:
    DEFM "1-0"
    DEFB 0
    DEFM "0-1"
    DEFB 0
    DEFM "1/2-1/2"
    DEFB 0
    DEFM "*"
    DEFB 0
#endasm
}
#else
static uint8_t result_token(const char *text)
{
    if (pgn_same(text, "1-0")) {
        return NETCHESSZX_PGN_WHITE_WINS;
    }
    if (pgn_same(text, "0-1")) {
        return NETCHESSZX_PGN_BLACK_WINS;
    }
    if (pgn_same(text, "1/2-1/2")) {
        return NETCHESSZX_PGN_DRAW;
    }
    return pgn_same(text, "*") ? NETCHESSZX_PGN_UNFINISHED : 0u;
}
#endif

#if PGN_ASM_KERNELS
static int8_t token_end(netchesszx_pgn_parser_t *p) __z88dk_fastcall __naked
{
    (void)p;
#asm
    push hl
    ld de, 4
    add hl, de
    call _result_token
    ld a, l
    pop de
    ld hl, 148
    add hl, de
    ld (hl), 0
    inc hl
    inc hl
    ld (hl), 0
    or a
    jr z, te_not_result
    ld c, a
    ld hl, 159
    add hl, de
    ld a, (hl)
    or a
    jr nz, te_err_result
    ld hl, 154
    add hl, de
    ld a, (hl)
    or a
    jr z, te_set_result
    cp c
    jr nz, te_err_result
te_set_result:
    dec hl
    ld (hl), c
    ld l, 2
    ret
te_err_result:
    ld a, 0xfb
    jr te_fail
te_not_result:
    ld hl, 4
    add hl, de
    ld a, (hl)
    sub 0x30
    cp 10
    jr nc, te_not_digits
    ld c, 0
te_digit_loop:
    or a
    jr z, te_digit_zero
    ld c, 1
te_digit_zero:
    inc hl
    ld a, (hl)
    sub 0x30
    cp 10
    jr c, te_digit_loop
    ld a, c
    or a
    jr z, te_err_syntax
    ld a, (hl)
    or a
    jr nz, te_err_syntax
    ld hl, 158
    add hl, de
    ld (hl), 1
    inc hl
    ld (hl), 1
    ld l, 0
    ret
te_not_digits:
    ld hl, 158
    add hl, de
    ld (hl), 1
    ld hl, 4
    add hl, de
    ld a, (hl)
    or a
    jr z, te_ret_none
    call _annotation
    ld a, l
    or a
    jr z, te_move
    ld hl, 157
    add hl, de
    ld a, (hl)
    or a
    jr z, te_err_syntax
    inc hl
    inc hl
    ld a, (hl)
    or a
    jr nz, te_err_syntax
te_ret_none:
    ld l, 0
    ret
te_move:
    ld hl, 157
    add hl, de
    ld (hl), 1
    inc hl
    inc hl
    ld (hl), 0
    ld l, 1
    ret
te_err_syntax:
    ld a, 0xfe
te_fail:
    ld hl, 162
    add hl, de
    ld (hl), a
    ld l, a
    ret
#endasm
}
#else
static int8_t token_end(netchesszx_pgn_parser_t *p)
{
    char *token = p->text;
    uint8_t result = result_token(token);
    p->state = PGN_SCAN;
    p->len = 0u;
    if (result != 0u) {
        if (p->number_pending ||
            (p->header_result != 0u && result != p->header_result)) {
            return fail(p, NETCHESSZX_PGN_ERR_RESULT);
        }
        p->result = result;
        return NETCHESSZX_PGN_RESULT;
    }
    if (*token >= '0' && *token <= '9') {
        uint8_t nonzero = 0u;
        while (*token >= '0' && *token <= '9') {
            nonzero |= (uint8_t)(*token++ != '0');
        }
        if (!nonzero || *token != '\0') {
            return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
        }
        p->number_pending = 1u;
    }
    p->movetext = 1u;
    if (*token == '\0') {
        return NETCHESSZX_PGN_NONE;
    }
    if (annotation(token)) {
        return p->has_move && !p->number_pending ? NETCHESSZX_PGN_NONE
            : fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
    }
    p->number_pending = 0u;
    p->has_move = 1u;
    return NETCHESSZX_PGN_MOVE;
}
#endif
