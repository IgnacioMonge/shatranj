#include "common/chess/pgn.h"

#include <string.h>

/* netchesszx_pgn_parse_san is hand-written Z80 on Classic and Next, with the
   four character helpers folded in; the C below (PGN_PARSE_SAN_ASM=0) is the
   reference and the host, desktop and SpectraNext code. */
#ifndef PGN_PARSE_SAN_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_SPECTRANEXT)
#define PGN_PARSE_SAN_ASM 1
#else
#define PGN_PARSE_SAN_ASM 0
#endif
#endif

#if PGN_PARSE_SAN_ASM
#include <stddef.h>

/* Every constant, offset and size the ASM spells. */
typedef char pgn_parse_san_contract[
    NETCHESSZX_PGN_TOKEN_MAX == 15u && NETCHESSZX_PGN_ANY == 0xffu &&
    NETCHESSZX_PGN_NONE == 0 && NETCHESSZX_PGN_ERR_NULL == -1 &&
    NETCHESSZX_PGN_ERR_SYNTAX == -2 && NETCHESSZX_PGN_ERR_LIMIT == -3 &&
    sizeof(netchesszx_pgn_san_t) == 8u &&
    offsetof(netchesszx_pgn_san_t, piece) == 0u &&
    offsetof(netchesszx_pgn_san_t, from_file) == 1u &&
    offsetof(netchesszx_pgn_san_t, from_rank) == 2u &&
    offsetof(netchesszx_pgn_san_t, to) == 3u &&
    offsetof(netchesszx_pgn_san_t, promotion) == 4u &&
    offsetof(netchesszx_pgn_san_t, capture) == 5u &&
    offsetof(netchesszx_pgn_san_t, castle) == 6u &&
    offsetof(netchesszx_pgn_san_t, suffix) == 7u &&
    '!' == 0x21 && '?' == 0x3f && '+' == 0x2b && '#' == 0x23 &&
    'O' == 0x4f && ('O' ^ '-') == 0x62 && '=' == 0x3d && 'x' == 0x78 &&
    'a' == 0x61 && '1' == 0x31 && 'P' == 0x50 && 'K' == 0x4b &&
    'a' - 'A' == 0x20 ? 1 : -1];

/* Same grammar as the C below, all syntax errors after the length check
   being alike (-2):
   - one pass of at most 16 bytes finds the length (-3 past 15) and counts
     the ! and ? marks, and cuts that many characters from the end when
     there are at most two. Marks that are not all trailing, or more than
     two, leave one in the text, which no rule accepts, so the result is -2
     as in the C annotation test;
   - the move is built on the stack as four words in struct order, the
     castle and suffix word first, and copied to out with LDIR only on
     success, so failures leave out untouched;
   - the x before the target square is taken whenever end > 0: a piece
     letter at text[0] is never x, so begin does not matter there;
   - after the from file and rank, p points at the x or at the target
     file (a to h), so capture is p[0] == x;
   - pawn: no from rank, capture exactly with a from file, and a promotion
     exactly on rank 1 or 8 (to + 8 has no bit in 0x30); other pieces: no
     promotion; king: no from file or rank. */
int netchesszx_pgn_parse_san(const char *text, netchesszx_pgn_san_t *out) __naked
{
    (void)text;
    (void)out;
#asm
    pop bc
    pop de
    pop hl
    push hl
    push de
    push bc
    ld a,h
    or l
    jr z,psan_null
    ld a,d
    or e
    jr z,psan_null
    ld h,d
    ld l,e
    ld bc,0x1000
psan_len:
    ld a,(hl)
    or a
    jr z,psan_len_end
    inc hl
    cp 0x21
    jr z,psan_mark
    cp 0x3f
    jr nz,psan_plain
psan_mark:
    inc c
psan_plain:
    djnz psan_len
    ld hl,0xfffd
    ret
psan_null:
    ld hl,0xffff
    ret
psan_len_end:
    ld a,2
    cp c
    ld b,0
    jr c,psan_trimmed
    sbc hl,bc
psan_trimmed:
    ld c,b
    ld a,l
    sub e
    jr z,psan_suffix
    dec hl
    ld a,(hl)
    inc b
    cp 0x2b
    jr z,psan_suffix
    inc b
    cp 0x23
    jr z,psan_suffix
    ld b,c
    inc hl
psan_suffix:
    push bc
    ld a,l
    sub e
    cp 3
    jr z,psan_castle
    cp 5
    jr nz,psan_promo
psan_castle:
    push hl
    ld h,d
    ld l,e
    ld b,a
    rra                         ; carry clear after cp: castle = n / 2
    ld c,a
    ld a,0x4f
psan_castle_loop:
    cp (hl)
    jr nz,psan_castle_no
    inc hl
    xor 0x62
    djnz psan_castle_loop
    pop hl
    pop hl
    ld l,c
    push hl
    ld hl,0
    push hl
    dec hl
    push hl
    ld l,0x4b
    push hl
    jp psan_finish
psan_castle_no:
    pop hl
psan_promo:
    ld a,l
    sub e
    cp 2
    jr c,psan_syn1
    dec hl
    dec hl
    ld c,0
    ld a,(hl)
    cp 0x3d
    jr nz,psan_square
    inc hl
    ld a,(hl)
    push hl
    ld hl,psan_pieces
    ld bc,4
    cpir
    pop hl
    jr nz,psan_syn1
    add a,0x20
    ld c,a
    dec hl
    dec hl
    dec hl
    ld a,l
    sub e
    rla
    jr c,psan_syn1
psan_square:
    inc hl
    ld a,(hl)
    dec hl
    sub 0x31
    cp 8
    jr nc,psan_syn1
    xor 7
    add a,a
    add a,a
    add a,a
    ld b,a
    ld a,(hl)
    sub 0x61
    cp 8
    jr nc,psan_syn1
    or b
    ld b,a
    push bc
    jr psan_capture
psan_syn2:
    pop af
psan_syn1:
    pop af
    ld hl,0xfffe
    ret
psan_capture:
    ld a,l
    sub e
    jr z,psan_take
    dec hl
    ld a,(hl)
    cp 0x78
    jr z,psan_take
    inc hl
psan_take:
    ld a,l
    sub e
    ld h,a
    ld a,(de)
    push hl
    ld hl,psan_pieces
    ld bc,5
    cpir
    pop hl
    ld l,0x50
    jr nz,psan_from
    ld l,a
    inc de
    dec h
psan_from:
    ld bc,0xffff
    ld a,h
    or a
    jr z,psan_check
    ld a,(de)
    sub 0x61
    cp 8
    jr nc,psan_rank
    ld b,a
    inc de
    dec h
    jr z,psan_check
psan_rank:
    dec h
    jr nz,psan_syn2
    ld a,(de)
    sub 0x31
    cp 8
    jr nc,psan_syn2
    ld c,a
    inc de
psan_check:
    ld a,(de)
    cp 0x78
    sbc a,a
    inc a
    ld h,a
    pop de
    ld a,l
    cp 0x50
    jr nz,psan_piece
    ld a,c
    inc a
    jr nz,psan_syn1
    ld a,b
    add a,1
    sbc a,a
    inc a
    cp h
    jr nz,psan_syn1
    ld a,d
    add a,8
    and 0x30
    jr nz,psan_piece
    or e
    jr nz,psan_build
    jr psan_syn1
psan_piece:
    ld a,e
    or a
    jr nz,psan_syn1
    ld a,l
    cp 0x4b
    jr nz,psan_build
    ld a,b
    and c
    inc a
    jr nz,psan_syn1
psan_build:
    ld a,b
    ld b,d
    ld d,h
    ld h,a
    push de
    push bc
    push hl
psan_finish:
    ld hl,12
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld hl,0
    add hl,sp
    ld bc,8
    ldir
    ld sp,hl
    ld h,b
    ld l,c
    ret
psan_pieces:
    DEFM "NBRQK"
#endasm
}
#else
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
static uint8_t file_char(char c) __z88dk_fastcall __naked
{
    (void)c;
#asm
    ld a, l
    sub 0x61
    cp 8
    sbc a, a
    and 1
    ld l, a
    ret
#endasm
}

static uint8_t rank_char(char c) __z88dk_fastcall __naked
{
    (void)c;
#asm
    ld a, l
    sub 0x31
    cp 8
    sbc a, a
    and 1
    ld l, a
    ret
#endasm
}

static uint8_t piece_char(char c) __z88dk_fastcall __naked
{
    (void)c;
#asm
    ld a, l
    ld hl, pc_chars
    ld bc, 5
    cpir
    ld l, 1
    ret z
    dec l
    ret
pc_chars:
    DEFM "NBRQK"
#endasm
}

static uint8_t annotation(const char *s) __z88dk_fastcall __naked
{
    (void)s;
#asm
    ld b, 2
sa_mark:
    ld a, (hl)
    cp 0x21
    jr z, sa_next
    cp 0x3f
    jr nz, sa_no
sa_next:
    inc hl
    ld a, (hl)
    or a
    jr z, sa_yes
    djnz sa_mark
sa_no:
    ld l, 0
    ret
sa_yes:
    ld l, 1
    ret
#endasm
}
#else
static uint8_t file_char(char c)
{
    return c >= 'a' && c <= 'h';
}

static uint8_t rank_char(char c)
{
    return c >= '1' && c <= '8';
}

static uint8_t piece_char(char c)
{
    return c == 'N' || c == 'B' || c == 'R' || c == 'Q' || c == 'K';
}

static uint8_t annotation(const char *s)
{
    return (*s == '!' || *s == '?') &&
        (s[1] == '\0' || ((s[1] == '!' || s[1] == '?') && s[2] == '\0'));
}
#endif

int netchesszx_pgn_parse_san(const char *text, netchesszx_pgn_san_t *out)
{
    netchesszx_pgn_san_t move;
    uint8_t n = 0u;
    uint8_t begin = 0u;
    uint8_t end;
    uint8_t i;

    if (text == 0 || out == 0) {
        return NETCHESSZX_PGN_ERR_NULL;
    }
    while (text[n] != '\0') {
        if (n == NETCHESSZX_PGN_TOKEN_MAX) {
            return NETCHESSZX_PGN_ERR_LIMIT;
        }
        ++n;
    }
    for (i = 0u; i < n; ++i) {
        if (text[i] == '!' || text[i] == '?') {
            if (!annotation(text + i)) {
                return NETCHESSZX_PGN_ERR_SYNTAX;
            }
            n = i;
            break;
        }
    }
    memset(&move, 0, sizeof(move));
    move.piece = 'P';
    move.from_file = NETCHESSZX_PGN_ANY;
    move.from_rank = NETCHESSZX_PGN_ANY;
    if (n != 0u && (text[n - 1u] == '+' || text[n - 1u] == '#')) {
        move.suffix = text[--n] == '+' ? 1u : 2u;
    }
    if (n == 3u || n == 5u) {
        i = 0u;
        while (i < n && text[i] == "O-O-O"[i]) {
            ++i;
        }
        /* Keep this inside the length guard: the flat form fails Z80 vectors. */
        if (i == n) {
            move.piece = 'K';
            move.castle = n == 3u ? 1u : 2u;
            move.to = NETCHESSZX_PGN_ANY;
            *out = move;
            return NETCHESSZX_PGN_NONE;
        }
    }
    if (n >= 2u && text[n - 2u] == '=') {
        char promo = text[n - 1u];
        if (promo != 'Q' && promo != 'R' && promo != 'B' && promo != 'N') {
            return NETCHESSZX_PGN_ERR_SYNTAX;
        }
        move.promotion = (char)(promo + ('a' - 'A'));
        n -= 2u;
    }
    if (n < 2u || !file_char(text[n - 2u]) || !rank_char(text[n - 1u])) {
        return NETCHESSZX_PGN_ERR_SYNTAX;
    }
    move.to = (uint8_t)((('8' - text[n - 1u]) << 3) + text[n - 2u] - 'a');
    end = (uint8_t)(n - 2u);
    if (piece_char(text[0])) {
        move.piece = text[0];
        begin = 1u;
    }
    if (end > begin && text[end - 1u] == 'x') {
        move.capture = 1u;
        --end;
    }
    if (begin < end && file_char(text[begin])) {
        move.from_file = (uint8_t)(text[begin++] - 'a');
    }
    if (begin < end && rank_char(text[begin])) {
        move.from_rank = (uint8_t)(text[begin++] - '1');
    }
    if (begin != end ||
        (move.piece == 'P' &&
         (move.from_rank != NETCHESSZX_PGN_ANY ||
          move.capture != (move.from_file != NETCHESSZX_PGN_ANY) ||
          (move.promotion == 0 && (text[n - 1u] == '1' || text[n - 1u] == '8')))) ||
        (move.piece == 'K' &&
         (move.from_file != NETCHESSZX_PGN_ANY ||
          move.from_rank != NETCHESSZX_PGN_ANY)) ||
        (move.promotion != 0 &&
         (move.piece != 'P' || (text[n - 1u] != '1' && text[n - 1u] != '8')))) {
        return NETCHESSZX_PGN_ERR_SYNTAX;
    }
    *out = move;
    return NETCHESSZX_PGN_NONE;
}
#endif
