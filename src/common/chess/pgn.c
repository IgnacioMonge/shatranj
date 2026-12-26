#include "common/chess/pgn_internal.h"

#include <string.h>

#include "pgn_tokens.inc"

/* The lexer runs in ASM in the PGN_TEXT overlay; the Qt client, host and
   SpectraNext builds keep the C. The ASM calls the pgn_tokens.inc kernels.
   A test may predefine 0 for the C reference. */
#ifndef PGN_LEX_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && PGN_ASM_KERNELS
#define PGN_LEX_ASM 1
#else
#define PGN_LEX_ASM 0
#endif
#endif

#if PGN_ASM_KERNELS && !PGN_LEX_ASM
static uint8_t pgn_token_delim(uint8_t byte) __z88dk_fastcall __naked
{
    (void)byte;
#asm
    ld a, l
    ld hl, ptd_chars
    ld bc, 14
    cpir
    ld l, 1
    ret z
    dec l
    ret
ptd_chars:
    DEFM " "
    DEFB 9, 13, 10
    DEFM "{};()[]$*."
#endasm
}
#endif

#if PGN_LEX_ASM
#if !PGN_ASM_KERNELS
#error "PGN_LEX_ASM needs the PGN_ASM_KERNELS helpers"
#endif
/* Every constant the ASM spells; the inc/dec walks need the adjacency. */
typedef char pgn_lex_asm_contract[
    offsetof(netchesszx_pgn_parser_t, offset) == 0 &&
    offsetof(netchesszx_pgn_parser_t, len) == 148 &&
    offsetof(netchesszx_pgn_parser_t, tag_len) == 149 &&
    offsetof(netchesszx_pgn_parser_t, state) == 150 &&
    offsetof(netchesszx_pgn_parser_t, rav_depth) == 151 &&
    offsetof(netchesszx_pgn_parser_t, line_start) == 152 &&
    offsetof(netchesszx_pgn_parser_t, result) == 153 &&
    offsetof(netchesszx_pgn_parser_t, header_result) == 154 &&
    offsetof(netchesszx_pgn_parser_t, nag_value) == 155 &&
    offsetof(netchesszx_pgn_parser_t, nag_digits) == 156 &&
    offsetof(netchesszx_pgn_parser_t, has_move) == 157 &&
    offsetof(netchesszx_pgn_parser_t, movetext) == 158 &&
    offsetof(netchesszx_pgn_parser_t, number_pending) == 159 &&
    offsetof(netchesszx_pgn_parser_t, finished) == 160 &&
    offsetof(netchesszx_pgn_parser_t, tag_active) == 161 &&
    offsetof(netchesszx_pgn_parser_t, error) == 162 &&
    PGN_SCAN == 0 && PGN_TOKEN == 1 && PGN_BRACE == 2 && PGN_LINE == 3 &&
    PGN_NAG == 4 && PGN_TAG_NAME == 5 &&
    PGN_BOM1 == 10 && PGN_BOM2 == 11 &&
    NETCHESSZX_PGN_NONE == 0 && NETCHESSZX_PGN_MOVE == 1 &&
    NETCHESSZX_PGN_RESULT == 2 && NETCHESSZX_PGN_NOTE == 4 &&
    NETCHESSZX_PGN_ERR_SYNTAX == -2 && NETCHESSZX_PGN_ERR_LIMIT == -3 &&
    NETCHESSZX_PGN_ERR_RESULT == -5 && NETCHESSZX_PGN_ERR_MULTIPLE == -6 &&
    NETCHESSZX_PGN_ERR_TRAILING == -7 && NETCHESSZX_PGN_ERR_FINISHED == -8 &&
    NETCHESSZX_PGN_UNFINISHED == 4 && NETCHESSZX_PGN_TOKEN_MAX == 15u &&
    NETCHESSZX_PGN_RAV_MAX == 16u ? 1 : -1];

/* Stack: p, then byte as one pushed byte. DE = p and C = byte throughout
   (_advance moves only HL; _token_end keeps DE but not BC). B holds the
   old line_start until the scan, then the event: a percent byte never ends
   a token, so it needs line_start only where no token ended.
   Past the control-byte check every byte below 33 is TAB, LF, CR or space,
   and the new line_start is 1 exactly for CR or LF.
   A token starts with len 0, so its first append cannot hit the limit. */
int8_t netchesszx_pgn_lex(netchesszx_pgn_parser_t *p, uint8_t byte) __naked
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
    jr nz,lx_ret
    dec hl
    dec hl
    or (hl)
    ld a,0xf8
    jr nz,lx_fail
    ld l,e
    ld h,d
    call _advance
    ld hl,152
    add hl,de
    ld b,(hl)
    ld (hl),0
    ld a,c
    cp 127
    jr z,lx_syntax
    cp 32
    jr nc,lx_byte_ok
    cp 9
    jr z,lx_byte_ok
    cp 10
    jr z,lx_eol
    cp 13
    jr z,lx_eol
lx_syntax:
    ld a,0xfe
    jr lx_fail
lx_limit:
    ld a,0xfd
lx_fail:
    ld hl,162
    add hl,de
    ld (hl),a
lx_ret:
    ld l,a
    ret
lx_eol:
    inc (hl)
lx_byte_ok:
    dec hl
    dec hl
    ld a,(hl)
    dec a
    jp z,lx_token
    dec a
    jp z,lx_brace
    dec a
    jp z,lx_line
    dec a
    jr z,lx_nag
lx_scan:
    jp lx_bom_dispatch
lx_scan_real:
    ld a,c
    cp 0x25
    ld a,b
    ld b,0
    jr nz,lx_scan_event
    or a
    jr nz,lx_open_line
lx_scan_event:
    ld a,c
    cp 33
    jr c,lx_ret_event
    cp 0x7b
    jr z,lx_open_brace
    cp 0x3b
    jr z,lx_open_line
    ld hl,151
    add hl,de
    cp 0x28
    jr z,lx_lparen
    cp 0x29
    jr nz,lx_not_rparen
    ld a,(hl)
    or a
    jr z,lx_syntax
    dec (hl)
    ld l,b
    ret
lx_not_rparen:
    cp 0x7d
    jr z,lx_syntax
    cp 0x5d
    jr z,lx_syntax
    ld a,(hl)
    or a
    jr nz,lx_ret_event
    inc hl
    inc hl
    or (hl)
    jp z,lx_no_result
    ld a,c
    cp 0x5b
    ld a,0xfa
    jr z,lx_fail
    dec a
    jr lx_fail
lx_lparen:
    inc hl
    inc hl
    ld a,(hl)
    or a
    jr nz,lx_syntax
    call lx_moved
    ld hl,151
    add hl,de
    ld a,(hl)
    cp 16
    jr z,lx_limit
    inc (hl)
    ld l,b
    ret
lx_open_brace:
    ld a,2
    jr lx_open
lx_open_line:
    ld a,3
lx_open:
    ld hl,150
    add hl,de
    ld (hl),a
    inc hl
    ld a,c
    cp 0x25
    jr z,lx_open_quiet
    ld a,(hl)
    or a
    jr z,lx_open_digits
lx_open_quiet:
    ld a,2
lx_open_digits:
    ld hl,156
    add hl,de
    ld (hl),a
lx_ret_event:
    ld l,b
    ret
lx_nag:
    ld hl,156
    add hl,de
    ld a,c
    sub 0x30
    cp 10
    jr nc,lx_nag_end
    ld b,a
    inc (hl)
    ld a,(hl)
    cp 4
    jp nc,lx_limit
    dec hl
    ld a,(hl)
    cp 26
    jp nc,lx_limit
    add a,a
    add a,a
    add a,(hl)
    add a,a
    add a,b
    jp c,lx_limit
    ld (hl),a
    ld l,0
    ret
lx_nag_end:
    ld a,(hl)
    or a
    jp z,lx_syntax
    ld hl,150
    add hl,de
    ld (hl),0
    jp lx_scan
lx_brace:
    ld a,c
    cp 0x7d
    jr lx_end_test
lx_line:
    inc hl
    inc hl
    ld a,(hl)
    dec hl
    dec hl
    dec a
lx_end_test:
    jr nz,lx_body
    ld (hl),0
    jr lx_none
lx_body:
    ld hl,156
    add hl,de
    ld a,(hl)
    dec a
    jr z,lx_cmd
    inc a
    jr nz,lx_none
    ld a,c
    cp 0x5b
    jr z,lx_cmd_open
    cp 33
    jr c,lx_none
    ld (hl),2
    ld l,4
    ret
lx_cmd_open:
    inc (hl)
    jr lx_none
lx_cmd:
    ld a,c
    cp 0x5d
    jr nz,lx_none
    dec (hl)
lx_none:
    ld l,0
    ret
lx_token:
    ld hl,lx_delims
    ld a,c
    ld bc,14
    cpir
    ld c,a
    jr z,lx_token_end
lx_append:
    ld h,15
    ld l,c
    push hl
    push de
    call _append
    ret
lx_token_end:
    push bc
    ld l,e
    ld h,d
    call _token_end
    pop bc
    ld b,l
    bit 7,l
    ret nz
    jp lx_scan_event
lx_no_result:
    ld a,c
    cp 0x2e
    jr z,lx_dot
    cp 0x2a
    jr z,lx_star
    cp 0x5b
    jr z,lx_tag
    cp 0x24
    jr z,lx_nag_open
    ld hl,148
    add hl,de
    ld (hl),0
    inc hl
    inc hl
    ld (hl),1
    jr lx_append
lx_dot:
    ld hl,159
    add hl,de
    ld a,(hl)
    or a
    jp z,lx_syntax
    ld l,b
    ret
lx_star:
    ld hl,159
    add hl,de
    ld a,(hl)
    or a
    jr nz,lx_bad_result
    ld hl,154
    add hl,de
    ld a,(hl)
    and 0xfb
    jr nz,lx_bad_result
    dec hl
    ld (hl),4
    ld l,2
    dec b
    ret nz
    dec l
    ret
lx_bad_result:
    ld a,0xfb
    jp lx_fail
lx_tag:
    ld hl,158
    add hl,de
    ld a,(hl)
    or a
    jp nz,lx_syntax
    ld hl,149
    add hl,de
    ld (hl),a
    inc hl
    ld (hl),5
    ld hl,161
    add hl,de
    ld (hl),1
    ld l,b
    ret
lx_nag_open:
    call lx_moved
    dec hl
    dec hl
    dec hl
    ld (hl),a
    dec hl
    ld (hl),a
    ld hl,150
    add hl,de
    ld (hl),4
    ld l,b
    ret
lx_moved:
    ld hl,157
    add hl,de
    ld a,(hl)
    or a
    jr z,lx_not_moved
    inc hl
    inc hl
    ld a,(hl)
    or a
    ret z
lx_not_moved:
    pop hl
    jp lx_syntax
lx_bom_dispatch:
    ld a,(hl)
    cp 10
    jr z,lx_bom1
    cp 11
    jr z,lx_bom2
    or a
    jp nz,lx_scan_real
    ld a,c
    cp 0xef
    jp nz,lx_scan_real
    ld a,(de)
    dec a
    ld h,d
    ld l,e
    inc hl
    or (hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    jp nz,lx_scan_real
    ld hl,150
    add hl,de
    ld (hl),10
    ld l,0
    ret
lx_bom1:
    ld a,c
    cp 0xbb
    jp nz,lx_syntax
    inc (hl)
    ld l,0
    ret
lx_bom2:
    ld a,c
    cp 0xbf
    jp nz,lx_syntax
    ld (hl),0
    inc hl
    inc hl
    ld (hl),1
    ld l,0
    ret
lx_delims:
    DEFM " "
    DEFB 9, 13, 10
    DEFM "{};()[]$*."
#endasm
}
#else
static uint8_t at_first_byte(const netchesszx_pgn_parser_t *p)
{
#ifdef NETCHESSZX_SDCC_IY
    const uint8_t *raw = (const uint8_t *)(const void *)&p->offset;
    return raw[0] == 1u && (uint8_t)(raw[1] | raw[2] | raw[3]) == 0u;
#else
    return p->offset == 1u;
#endif
}

int8_t netchesszx_pgn_lex(netchesszx_pgn_parser_t *p, uint8_t byte)
{
    int8_t event = NETCHESSZX_PGN_NONE;
    uint8_t line_start;

    if (p->error != 0) {
        return p->error;
    }
    if (p->finished) {
        return fail(p, NETCHESSZX_PGN_ERR_FINISHED);
    }
    advance(p);
    line_start = p->line_start;
    p->line_start = (uint8_t)(byte == '\r' || byte == '\n');
    if (byte == 0u || (byte < 32u && !space(byte)) || byte == 127u) {
        return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
    }
    if (p->state == PGN_BOM1) {
        if (byte != 0xbbu) {
            return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
        }
        p->state = PGN_BOM2;
        return NETCHESSZX_PGN_NONE;
    }
    if (p->state == PGN_BOM2) {
        if (byte != 0xbfu) {
            return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
        }
        p->state = PGN_SCAN;
        p->line_start = 1u;
        return NETCHESSZX_PGN_NONE;
    }
    if (p->state == PGN_BRACE || p->state == PGN_LINE) {
        if (p->state == PGN_BRACE ? byte == '}' : (byte == '\r' || byte == '\n')) {
            p->state = PGN_SCAN;
            return NETCHESSZX_PGN_NONE;
        }
        /* nag_digits while in a comment: 0 before its first visible byte,
           1 inside a [...] command such as [%clk ...], 2 once reported or
           when ignored. Commands alone (clocks, evals) report nothing. */
        if (p->nag_digits == 1u) {
            if (byte == ']') {
                p->nag_digits = 0u;
            }
        } else if (p->nag_digits == 0u) {
            if (byte == '[') {
                p->nag_digits = 1u;
            } else if (!space(byte)) {
                p->nag_digits = 2u;
                return NETCHESSZX_PGN_NOTE;
            }
        }
        return NETCHESSZX_PGN_NONE;
    }
    if (p->state == PGN_NAG) {
        if (byte >= '0' && byte <= '9') {
            uint16_t value = (uint16_t)(p->nag_value * 10u + byte - '0');
            if (++p->nag_digits > 3u || value > 255u) {
                return fail(p, NETCHESSZX_PGN_ERR_LIMIT);
            }
            p->nag_value = (uint8_t)value;
            return NETCHESSZX_PGN_NONE;
        }
        if (p->nag_digits == 0u) {
            return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
        }
        p->state = PGN_SCAN;
    }
    if (p->state == PGN_TOKEN) {
#if PGN_ASM_KERNELS
        if (!pgn_token_delim(byte)) {
            return append(p, byte, NETCHESSZX_PGN_TOKEN_MAX);
        }
#else
        switch (byte) {
        case ' ': case '\t': case '\r': case '\n':
        case '{': case '}': case ';': case '(': case ')':
        case '[': case ']': case '$': case '*': case '.':
            break;
        default:
            return append(p, byte, NETCHESSZX_PGN_TOKEN_MAX);
        }
#endif
        event = token_end(p);
        if (event < 0) {
            return event;
        }
    }
    if (p->state == PGN_SCAN && byte == 0xefu && at_first_byte(p)) {
        p->state = PGN_BOM1;
        return NETCHESSZX_PGN_NONE;
    }
    if (space(byte)) {
        return event;
    }
    if (byte == '{' || byte == ';' || (byte == '%' && line_start)) {
        p->state = byte == '{' ? PGN_BRACE : PGN_LINE;
        /* Notes come from main-line comments, never a % escape line. */
        p->nag_digits = (uint8_t)(byte == '%' || p->rav_depth ? 2u : 0u);
        return event;
    }
    if (byte == '(' && p->has_move && !p->number_pending && !p->result) {
        if (p->rav_depth == NETCHESSZX_PGN_RAV_MAX) {
            return fail(p, NETCHESSZX_PGN_ERR_LIMIT);
        }
        ++p->rav_depth;
        return event;
    }
    if (byte == ')' && p->rav_depth != 0u) {
        --p->rav_depth;
        return event;
    }
    if (byte == '}' || byte == ')' || byte == '(' || byte == ']') {
        return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
    }
    if (p->rav_depth != 0u) {
        return event;
    }
    if (p->result != 0u) {
        return fail(p, byte == '[' ? NETCHESSZX_PGN_ERR_MULTIPLE
                                   : NETCHESSZX_PGN_ERR_TRAILING);
    }
    if (byte == '.') {
        return p->number_pending ? event : fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
    }
    if (byte == '*') {
        if (p->number_pending ||
            (p->header_result != 0u && p->header_result != NETCHESSZX_PGN_UNFINISHED)) {
            return fail(p, NETCHESSZX_PGN_ERR_RESULT);
        }
        p->result = NETCHESSZX_PGN_UNFINISHED;
        return event == NETCHESSZX_PGN_MOVE ? event : NETCHESSZX_PGN_RESULT;
    }
    if (byte == '[') {
        if (p->movetext) {
            return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
        }
        p->tag_len = 0u;
        p->state = PGN_TAG_NAME;
        p->tag_active = 1u;
        return event;
    }
    if (byte == '$') {
        if (!p->has_move || p->number_pending) {
            return fail(p, NETCHESSZX_PGN_ERR_SYNTAX);
        }
        p->nag_digits = 0u;
        p->nag_value = 0u;
        p->state = PGN_NAG;
        return event;
    }
    p->len = 0u;
    p->state = PGN_TOKEN;
    return append(p, byte, NETCHESSZX_PGN_TOKEN_MAX) < 0 ? p->error : event;
}
#endif

#ifndef NETCHESSZX_PGN_LEX_ONLY
int netchesszx_pgn_feed(netchesszx_pgn_parser_t *p, uint8_t byte,
                       netchesszx_pgn_san_t *out)
{
    netchesszx_pgn_san_t move;
    int rc;
    if (p == 0 || out == 0) {
        return NETCHESSZX_PGN_ERR_NULL;
    }
    rc = p->tag_active ? netchesszx_pgn_tag_feed(p, byte) : netchesszx_pgn_lex(p, byte);
    if (rc == NETCHESSZX_PGN_MOVE) {
        rc = netchesszx_pgn_parse_san(p->text, &move);
        if (rc < 0) {
            return fail(p, rc);
        }
        rc = NETCHESSZX_PGN_MOVE;
    }
    if (rc == NETCHESSZX_PGN_MOVE) {
        *out = move;
    }
    return rc;
}

#endif
