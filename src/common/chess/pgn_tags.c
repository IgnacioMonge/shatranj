#include "common/chess/pgn_internal.h"

#include <string.h>

#include "pgn_tokens.inc"

/* The tag feed (tag_end folded in) runs in ASM in the PGN_TAG overlay; the
   Qt client, host and SpectraNext builds keep the C. The ASM calls the
   pgn_tokens.inc kernels. A test may predefine 0 for the C reference. */
#ifndef PGN_TAG_FEED_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_SPECTRANEXT) && PGN_ASM_KERNELS
#define PGN_TAG_FEED_ASM 1
#else
#define PGN_TAG_FEED_ASM 0
#endif
#endif

#if PGN_TAG_FEED_ASM
#if !PGN_ASM_KERNELS
#error "PGN_TAG_FEED_ASM needs the PGN_ASM_KERNELS helpers"
#endif
/* Every constant the ASM spells; the dec chains need the adjacency. */
typedef char pgn_tag_feed_asm_contract[
    offsetof(netchesszx_pgn_parser_t, text) == 4 &&
    offsetof(netchesszx_pgn_parser_t, tag) == 132 &&
    offsetof(netchesszx_pgn_parser_t, len) == 148 &&
    offsetof(netchesszx_pgn_parser_t, tag_len) == 149 &&
    offsetof(netchesszx_pgn_parser_t, state) == 150 &&
    offsetof(netchesszx_pgn_parser_t, line_start) == 152 &&
    offsetof(netchesszx_pgn_parser_t, header_result) == 154 &&
    offsetof(netchesszx_pgn_parser_t, finished) == 160 &&
    offsetof(netchesszx_pgn_parser_t, tag_active) == 161 &&
    offsetof(netchesszx_pgn_parser_t, error) == 162 &&
    PGN_SCAN == 0 && PGN_TAG_NAME == 5 && PGN_TAG_SPACE == 6 &&
    PGN_TAG_VALUE == 7 && PGN_TAG_ESCAPE == 8 && PGN_TAG_END == 9 &&
    NETCHESSZX_PGN_NONE == 0 && NETCHESSZX_PGN_ERR_SYNTAX == -2 &&
    NETCHESSZX_PGN_ERR_LIMIT == -3 && NETCHESSZX_PGN_ERR_UNSUPPORTED == -4 &&
    NETCHESSZX_PGN_ERR_RESULT == -5 && NETCHESSZX_PGN_TAG_NAME_MAX == 15u &&
    NETCHESSZX_PGN_TAG_VALUE_MAX == 127u ? 1 : -1];

/* Stack: p, then byte as one pushed byte. DE = p and C = byte throughout
   (_advance moves only HL).
   Past the control-byte check every byte below 33 is TAB, LF, CR or space:
   space() is byte < 33 and the CR/LF/TAB value check is byte < 32.
   tag_len stays 0..15 (the parser invariant), so tag + tag_len is 8-bit.
   tf_same compares p + A with the string that follows its call, as the C
   tag_end does, with the same spectrum_streq calls in the same order. */
int8_t netchesszx_pgn_tag_feed(netchesszx_pgn_parser_t *p, uint8_t byte) __naked
{
    (void)p;
    (void)byte;
#asm
    pop bc
    pop de
    pop hl
    push hl
    push de
    push bc
    ld c,l
    ld hl,162
    add hl,de
    ld a,(hl)
    or a
    jr nz,tf_ret
    dec hl
    or (hl)
    jr z,tf_syntax
    dec hl
    ld a,(hl)
    or a
    jr nz,tf_syntax
    ld l,e
    ld h,d
    call _advance
    ld hl,152
    add hl,de
    ld (hl),0
    ld a,c
    cp 127
    jr z,tf_syntax
    cp 32
    jr nc,tf_byte_ok
    cp 9
    jr z,tf_byte_ok
    cp 10
    jr z,tf_eol
    cp 13
    jr nz,tf_syntax
tf_eol:
    inc (hl)
tf_byte_ok:
    dec hl
    dec hl
    ld a,(hl)
    cp 7
    jr z,tf_value
    cp 5
    jr z,tf_name
    cp 6
    jr z,tf_space
    cp 8
    jr z,tf_escape
    cp 9
    jr nz,tf_syntax
    ld a,c
    cp 0x5d
    jp z,tf_tag_end
tf_skip:
    cp 33
    jr c,tf_none
tf_syntax:
    ld a,0xfe
tf_fail:
    ld hl,162
    add hl,de
    ld (hl),a
tf_ret:
    ld l,a
    ret
tf_limit:
    ld a,0xfd
    jr tf_fail
tf_none:
    ld l,0
    ret
tf_space:
    ld a,c
    cp 0x22
    jr nz,tf_skip
tf_open:
    ld (hl),7
    dec hl
    dec hl
    ld (hl),0
    ld hl,4
    add hl,de
    ld (hl),0
    jr tf_none
tf_value:
    ld a,c
    cp 32
    jr c,tf_syntax
    cp 0x5c
    jr z,tf_value_mark
    cp 0x22
    jr nz,tf_append
    inc (hl)
tf_value_mark:
    inc (hl)
    jr tf_none
tf_escape:
    ld a,c
    cp 0x22
    jr z,tf_escaped
    cp 0x5c
    jr nz,tf_syntax
tf_escaped:
    dec (hl)
tf_append:
    ld h,127
    ld l,c
    push hl
    push de
    call _append
    ret
tf_name:
    ld a,c
    cp 0x5f
    jr z,tf_name_char
    sub 0x30
    cp 10
    jr c,tf_name_char
    ld a,c
    and 0xdf
    sub 0x41
    cp 26
    jr nc,tf_name_other
tf_name_char:
    dec hl
    ld a,(hl)
    cp 15
    jr z,tf_limit
    inc (hl)
    add a,132
    ld l,a
    ld h,0
    add hl,de
    ld (hl),c
    inc hl
    ld (hl),0
    jr tf_none
tf_name_other:
    dec hl
    ld a,(hl)
    inc hl
    or a
    ld a,c
    jr z,tf_skip
    cp 0x22
    jr z,tf_open
    cp 33
    jr nc,tf_syntax
    ld (hl),6
    jr tf_none
tf_tag_end:
    call tf_tag
    DEFM "FEN"
    DEFB 0
    jr nz,tf_unsupported
    call tf_tag
    DEFM "SetUp"
    DEFB 0
    jr z,tf_variant
    call tf_text
    DEFM "0"
    DEFB 0
    jr z,tf_unsupported
tf_variant:
    call tf_tag
    DEFM "Variant"
    DEFB 0
    jr z,tf_result
    call tf_text
    DEFM "Standard"
    DEFB 0
    jr nz,tf_result
    call tf_text
    DEFM "Chess"
    DEFB 0
    jr z,tf_unsupported
tf_result:
    call tf_tag
    DEFM "Result"
    DEFB 0
    jr z,tf_tag_done
    ld hl,4
    add hl,de
    push de
    call _result_token
    pop de
    ld a,l
    or a
    jr z,tf_bad_result
    ld c,a
    ld hl,154
    add hl,de
    ld a,(hl)
    or a
    jr z,tf_header
    cp c
    jr nz,tf_bad_result
tf_header:
    ld (hl),c
tf_tag_done:
    ld hl,148
    add hl,de
    xor a
    ld (hl),a
    inc hl
    inc hl
    ld (hl),a
    ld hl,161
    add hl,de
    ld (hl),a
    ld l,a
    ret
tf_bad_result:
    ld a,0xfb
    jp tf_fail
tf_unsupported:
    ld a,0xfc
    jp tf_fail
tf_text:
    ld a,4
    jr tf_same
tf_tag:
    ld a,132
tf_same:
    pop hl
    push de
    push hl
    push hl
    ld l,a
    ld h,0
    add hl,de
    push hl
    call _spectrum_streq
    ld a,l
    pop hl
    pop de
    ld b,a
tf_same_skip:
    ld a,(hl)
    inc hl
    or a
    jr nz,tf_same_skip
    or b
    jp (hl)
#endasm
}
#else
static int8_t tag_end(netchesszx_pgn_parser_t *p)
{
    if (pgn_same(p->tag, "FEN")) {
        return fail(p, NETCHESSZX_PGN_ERR_UNSUPPORTED);
    }
    if (pgn_same(p->tag, "SetUp") && !pgn_same(p->text, "0")) {
        return fail(p, NETCHESSZX_PGN_ERR_UNSUPPORTED);
    }
    if (pgn_same(p->tag, "Variant") &&
        !pgn_same(p->text, "Standard") && !pgn_same(p->text, "Chess")) {
        return fail(p, NETCHESSZX_PGN_ERR_UNSUPPORTED);
    }
    if (pgn_same(p->tag, "Result")) {
        uint8_t value = result_token(p->text);
        if (value == 0u || (p->header_result != 0u && p->header_result != value)) {
            return fail(p, NETCHESSZX_PGN_ERR_RESULT);
        }
        p->header_result = value;
    }
    p->len = 0u;
    p->state = PGN_SCAN;
    p->tag_active = 0u;
    return NETCHESSZX_PGN_NONE;
}

int8_t netchesszx_pgn_tag_feed(netchesszx_pgn_parser_t *p, uint8_t byte)
{
    if (p->error != 0) {
        return p->error;
    }
    if (!p->tag_active || p->finished) {
        return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
    }
    advance(p);
    p->line_start = (uint8_t)(byte == '\r' || byte == '\n');
    if (byte == 0u || (byte < 32u && !space(byte)) || byte == 127u) {
        return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
    }
    if (p->state == PGN_TAG_NAME) {
        if ((byte >= 'A' && byte <= 'Z') || (byte >= 'a' && byte <= 'z') ||
            (byte >= '0' && byte <= '9') || byte == '_') {
            if (p->tag_len == NETCHESSZX_PGN_TAG_NAME_MAX) {
                return fail(p, NETCHESSZX_PGN_ERR_LIMIT);
            }
            p->tag[p->tag_len++] = (char)byte;
            p->tag[p->tag_len] = '\0';
        } else if (byte == '"' && p->tag_len != 0u) {
            p->len = 0u;
            p->text[0] = '\0';
            p->state = PGN_TAG_VALUE;
        } else if (space(byte)) {
            if (p->tag_len != 0u) {
                p->state = PGN_TAG_SPACE;
            }
        } else {
            return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
        }
        return NETCHESSZX_PGN_NONE;
    }
    if (p->state == PGN_TAG_SPACE) {
        if (byte == '"') {
            p->len = 0u;
            p->text[0] = '\0';
            p->state = PGN_TAG_VALUE;
        } else if (!space(byte)) {
            return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
        }
        return NETCHESSZX_PGN_NONE;
    }
    if (p->state == PGN_TAG_ESCAPE) {
        if (byte != '"' && byte != '\\') {
            return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
        }
        p->state = PGN_TAG_VALUE;
        return append(p, byte, NETCHESSZX_PGN_TAG_VALUE_MAX);
    }
    if (p->state == PGN_TAG_VALUE) {
        if (byte == '\r' || byte == '\n' || byte == '\t') {
            return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
        }
        if (byte == '\\') {
            p->state = PGN_TAG_ESCAPE;
        } else if (byte == '"') {
            p->state = PGN_TAG_END;
        } else {
            return append(p, byte, NETCHESSZX_PGN_TAG_VALUE_MAX);
        }
        return NETCHESSZX_PGN_NONE;
    }
    if (p->state == PGN_TAG_END) {
        if (byte == ']') {
            return tag_end(p);
        }
        return space(byte) ? NETCHESSZX_PGN_NONE
            : fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
    }
    return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
}
#endif

void netchesszx_pgn_init(netchesszx_pgn_parser_t *p)
{
    if (p != 0) {
        memset(p, 0, sizeof(*p));
        p->line_start = 1u;
    }
}

int netchesszx_pgn_finish(netchesszx_pgn_parser_t *p)
{
    if (p == 0) {
        return NETCHESSZX_PGN_ERR_NULL;
    }
    if (p->error != 0) {
        return p->error;
    }
    if (p->finished) {
        return NETCHESSZX_PGN_DONE;
    }
    if (p->state == PGN_TOKEN && token_end(p) < 0) {
        return p->error;
    }
    if ((p->state != PGN_SCAN && p->state != PGN_LINE) || p->rav_depth != 0u) {
        return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
    }
    if (p->result == 0u) {
        return fail(p, NETCHESSZX_PGN_ERR_RESULT);
    }
    p->finished = 1u;
    return NETCHESSZX_PGN_DONE;
}
