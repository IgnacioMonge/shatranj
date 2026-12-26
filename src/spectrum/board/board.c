#include "spectrum/board/board.h"
#include "common/chess/move_coords.h"
#include "common/chess/rules_compact.h"
#include "spectrum/lowram_map.h"
#include <string.h>
#ifndef NETCHESSZX_HOST_TEST
#include "spectrum/overlay/overlay.h"
#endif

#define NO_EP NETCHESSZX_RULE_NO_SQUARE

#define SPECTRUM_BOARD_CELL_COUNT 64u

#ifndef NETCHESSZX_HOST_TEST
#if SPECTRUM_BOARD_CELL_COUNT != NETCHESSZX_LOWRAM_BOARD_CELL_COUNT
#error "board cell count must match low-RAM map"
#endif
#if NETCHESSZX_LOWRAM_CHESS_BOARD_END != NETCHESSZX_LOWRAM_RULES_BOARD_ADDR
#error "chess_board export must stay 64 contiguous bytes"
#endif
#define chess_board ((char *)NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR)
#define rules_board ((int8_t *)NETCHESSZX_LOWRAM_RULES_BOARD_ADDR)
#else
static char chess_board[SPECTRUM_BOARD_CELL_COUNT];
static int8_t rules_board[SPECTRUM_BOARD_CELL_COUNT];
typedef char chess_board_layout_guard[
    sizeof(chess_board) == SPECTRUM_BOARD_CELL_COUNT ? 1 : -1];
#endif
uint8_t side_to_move;
uint8_t castle_rights;
int8_t ep_square;

#ifdef NETCHESSZX_HOST_TEST
static uint8_t abs_delta(uint8_t a, uint8_t b)
{
    return a > b ? (uint8_t)(a - b) : (uint8_t)(b - a);
}

static uint8_t piece_side(char piece)
{
    return (uint8_t)(piece >= 'a' && piece <= 'z');
}
#endif

#ifdef NETCHESSZX_HOST_TEST
static int8_t rules_piece_from_char(char piece)
{
    static const char pieces[] = "PNBRQKpnbrqk";
    uint8_t i;

    for (i = 0u; i < sizeof(pieces) - 1u; ++i) {
        if (piece == pieces[i]) {
            return (i < 6u) ? (int8_t)(i + 1u) : (int8_t)(-(int8_t)(i - 5u));
        }
    }
    return NETCHESSZX_RULE_EMPTY;
}

static char promotion_piece(char pawn, char promo)
{
    if (promo == '\0') {
        promo = 'q';
    }

    if (pawn >= 'A' && pawn <= 'Z') {
        if (promo >= 'a' && promo <= 'z') {
            promo = (char)(promo - 'a' + 'A');
        }
    } else if (promo >= 'A' && promo <= 'Z') {
        promo = (char)(promo - 'A' + 'a');
    }

    return promo;
}

#include "spectrum/board/board_apply_impl.h"
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
typedef char board_reset_native_contract[
    NETCHESSZX_LOWRAM_RULES_BOARD_ADDR ==
        NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR + 64 &&
    NETCHESSZX_RULE_WHITE == 0 && NETCHESSZX_RULE_EMPTY == 0 &&
    NETCHESSZX_RULE_NO_SQUARE == -1 &&
    NETCHESSZX_RULE_BP == -1 && NETCHESSZX_RULE_BN == -2 &&
    NETCHESSZX_RULE_BB == -3 && NETCHESSZX_RULE_BR == -4 &&
    NETCHESSZX_RULE_BQ == -5 && NETCHESSZX_RULE_BK == -6 &&
    (NETCHESSZX_RULE_CASTLE_WK | NETCHESSZX_RULE_CASTLE_WQ |
     NETCHESSZX_RULE_CASTLE_BK | NETCHESSZX_RULE_CASTLE_BQ) == 15 ? 1 : -1];

void spectrum_board_reset(void) __naked
{
#asm
    call _spectrum_board_clear
    ld hl,board_reset_black
    ld de,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR
    ld bc,16
    ldir
    ld de,NETCHESSZX_LOWRAM_RULES_BOARD_ADDR
    ld c,16
    ldir
    ld hl,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR
    ld de,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR+56
    call board_reset_white_chars
    ld de,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR+48
    call board_reset_white_chars
    ld hl,NETCHESSZX_LOWRAM_RULES_BOARD_ADDR
    ld de,NETCHESSZX_LOWRAM_RULES_BOARD_ADDR+56
    call board_reset_white_rules
    ld de,NETCHESSZX_LOWRAM_RULES_BOARD_ADDR+48
    call board_reset_white_rules
    ld a,15
    ld (_castle_rights),a
    ret
board_reset_white_chars:
    ld b,8
board_reset_white_chars_loop:
    ld a,(hl)
    and 0xdf
    ld (de),a
    inc hl
    inc de
    djnz board_reset_white_chars_loop
    ret
board_reset_white_rules:
    ld b,8
board_reset_white_rules_loop:
    ld a,(hl)
    neg
    ld (de),a
    inc hl
    inc de
    djnz board_reset_white_rules_loop
    ret
board_reset_black:
    defm "rnbqkbnrpppppppp"
    defb -4,-2,-3,-5,-6,-3,-2,-4,-1,-1,-1,-1,-1,-1,-1,-1
#endasm
}

void spectrum_board_clear(void) __naked
{
#asm
    ld hl,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR
    ld de,NETCHESSZX_LOWRAM_RULES_BOARD_ADDR
    ld b,64
    xor a
board_clear_cells:
    ld (hl),'.'
    ld (de),a
    inc hl
    inc de
    djnz board_clear_cells
    ld (_side_to_move),a
    ld (_castle_rights),a
    dec a
    ld (_ep_square),a
    ret
#endasm
}
#else
void spectrum_board_reset(void)
{
    static const char backrank[] = "rnbqkbnr";
    static const int8_t backrank_rules[] = {
        NETCHESSZX_RULE_BR, NETCHESSZX_RULE_BN,
        NETCHESSZX_RULE_BB, NETCHESSZX_RULE_BQ,
        NETCHESSZX_RULE_BK, NETCHESSZX_RULE_BB,
        NETCHESSZX_RULE_BN, NETCHESSZX_RULE_BR
    };
    uint8_t i;

    for (i = 0u; i < 64u; ++i) {
        uint8_t row = i >> 3;
        int8_t rule;
        if (row == 0u) {
            chess_board[i] = backrank[i & 7u];
            rule = backrank_rules[i & 7u];
        } else if (row == 1u) {
            chess_board[i] = 'p';
            rule = NETCHESSZX_RULE_BP;
        } else if (row == 6u) {
            chess_board[i] = 'P';
            rule = NETCHESSZX_RULE_WP;
        } else if (row == 7u) {
            chess_board[i] = (char)(backrank[i & 7u] & ~0x20u);
            /* Piece encoding is signed by side: white == -black. */
            rule = (int8_t)-backrank_rules[i & 7u];
        } else {
            chess_board[i] = '.';
            rule = NETCHESSZX_RULE_EMPTY;
        }
        rules_board[i] = rule;
    }
    side_to_move = NETCHESSZX_RULE_WHITE;
    castle_rights = NETCHESSZX_RULE_CASTLE_WK |
                    NETCHESSZX_RULE_CASTLE_WQ |
                    NETCHESSZX_RULE_CASTLE_BK |
                    NETCHESSZX_RULE_CASTLE_BQ;
    ep_square = NO_EP;
}

void spectrum_board_clear(void)
{
    uint8_t i;

    for (i = 0u; i < 64u; ++i) {
        chess_board[i] = '.';
        rules_board[i] = NETCHESSZX_RULE_EMPTY;
    }
    side_to_move = NETCHESSZX_RULE_WHITE;
    castle_rights = 0u;
    ep_square = NO_EP;
}
#endif

#ifdef NETCHESSZX_HOST_TEST
void spectrum_board_test_set(const char cells[64],
                             uint8_t side,
                             uint8_t castle,
                             int8_t ep)
{
    uint8_t i;

    for (i = 0u; i < 64u; ++i) {
        chess_board[i] = cells[i];
        rules_board[i] = rules_piece_from_char(cells[i]);
    }
    side_to_move = side;
    castle_rights = castle;
    ep_square = ep;
}

int8_t spectrum_board_test_rule_cell(uint8_t index)
{
    return index < 64u ? rules_board[index] : NETCHESSZX_RULE_EMPTY;
}
#endif

#ifndef BOARD_RES_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define BOARD_RES_ASM 1
#else
#define BOARD_RES_ASM 0
#endif
#endif

#if BOARD_RES_ASM
#include <stddef.h>
/* Keep resident Z80 wrappers aligned with overlay.h, lowram_map.h and structs.
   Vector: tests/tools/test_c2asm_board_res.py. */
typedef char board_res_asm_contract[
    sizeof(spectrum_board_snapshot_t) == 67u &&
    offsetof(spectrum_board_snapshot_t, cells) == 0u &&
    offsetof(spectrum_board_snapshot_t, side) == 64u &&
    offsetof(spectrum_board_snapshot_t, castle) == 65u &&
    offsetof(spectrum_board_snapshot_t, ep) == 66u &&
    sizeof(const char *) == 2u &&
    sizeof(const uint8_t *) == 2u &&
    sizeof(spectrum_board_undo_t *) == 2u &&
    (NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR & 0xffu) <= 0xc0u &&
    NETCHESSZX_LOWRAM_RULES_BOARD_ADDR ==
        NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR + 64 &&
    SPECTRUM_OVL_RULES == 0u &&
    SPECTRUM_OVL_RULES_PLAY == 0u &&
    SPECTRUM_OVL_RULES_CHECK == 1u &&
    SPECTRUM_OVL_RULES_RESOLVE == 4u &&
    SPECTRUM_OVL_BOARD == 1u &&
    SPECTRUM_OVL_BOARD_APPLY == 0u &&
    SPECTRUM_OVL_BOARD_SNAPSHOT_SAVE == 1u &&
    SPECTRUM_OVL_BOARD_SNAPSHOT_RESTORE == 2u &&
    SPECTRUM_OVL_BOARD_UNDO_RESTORE == 3u &&
    SPECTRUM_OVL_CTX_PTR_LO == 0u &&
    SPECTRUM_OVL_CTX_PTR_HI == 1u &&
    NETCHESSZX_MOVE_COORDS_INVALID == 0xffffu &&
    '.' == 0x2e ? 1 : -1];

const char *spectrum_board_cells(void) __naked
{
#asm
    ld hl,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR
    ret
#endasm
}
#else
const char *spectrum_board_cells(void)
{
    return chess_board;
}
#endif

/* COMPUTER also needs a snapshot on RECOVERY builds. Copy it here so
   an unavailable BOARD overlay can never leave a stale engine input. */
#if !defined(NETCHESSZX_RECOVERY) || !defined(NETCHESSZX_SDCC_IY) || \
    defined(NETCHESSZX_CLASSIC_BOOT) || defined(NETCHESSZX_SPECTRANEXT) || \
    defined(NETCHESSZX_NEXT_BANKING)
#if BOARD_RES_ASM
void spectrum_board_snapshot_save(spectrum_board_snapshot_t *out)
    NETCHESSZX_FASTCALL __naked
{
    (void)out;
#if !defined(NETCHESSZX_RECOVERY)
#asm
    ld (NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR),hl
    ld hl,0x0101
    jp _spectrum_overlay_exec_cached
#endasm
#else
#asm
    ex de,hl
    ld hl,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR
    ld bc,64
    ldir
    ld a,(_side_to_move)
    ld (de),a
    inc de
    ld a,(_castle_rights)
    ld (de),a
    inc de
    ld a,(_ep_square)
    ld (de),a
    ret
#endasm
#endif
}
#else
void spectrum_board_snapshot_save(spectrum_board_snapshot_t *out) NETCHESSZX_FASTCALL
{
#if !defined(NETCHESSZX_HOST_TEST) && !defined(NETCHESSZX_RECOVERY)
    uint16_t addr = (uint16_t)out;

    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_PTR_LO,
                           SPECTRUM_OVL_CTX_PTR_HI, addr);
    (void)spectrum_overlay_exec_cached(SPECTRUM_OVL_BOARD,
                                       SPECTRUM_OVL_BOARD_SNAPSHOT_SAVE);
#else
    memcpy(out->cells, chess_board, 64u);
    out->side = side_to_move;
    out->castle = castle_rights;
    out->ep = ep_square;
#endif
}
#endif
#endif

#ifdef NETCHESSZX_HOST_TEST
/* Host tests set this to make both restores fail as an unloadable BOARD. */
uint8_t spectrum_board_host_fail;
#endif

#if BOARD_RES_ASM
uint8_t spectrum_board_snapshot_restore(
    const spectrum_board_snapshot_t *snapshot) NETCHESSZX_FASTCALL __naked
{
    (void)snapshot;
#asm
    ld (NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR),hl
    ld hl,0x0201
    jp _spectrum_overlay_exec_cached
#endasm
}

char spectrum_board_cell(uint8_t row, uint8_t col) __naked
{
    (void)row;
    (void)col;
#asm
    ld hl,2
    add hl,sp
    ld a,(hl)
    cp 8
    jr nc,bcell_dot
    inc hl
    ld c,(hl)
    ld b,a
    ld a,c
    cp 8
    jr nc,bcell_dot
    ld a,b
    rlca
    rlca
    rlca
    add a,c
    add a,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR & 0xff
    ld l,a
    ld h,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR / 256
    ld l,(hl)
    ret
bcell_dot:
    ld l,'.'
    ret
#endasm
}

uint8_t spectrum_board_is_legal_move_coords(uint8_t from_idx,
                                            uint8_t to_idx) __naked
{
    (void)from_idx;
    (void)to_idx;
#asm
    ld hl,2
    add hl,sp
    ld d,(hl)
    inc hl
    ld e,(hl)
    ld a,d
    or e
    and 0xc0
    jr nz,bilm_no
    ld b,0
    jp board_rules_exec
bilm_no:
    ld l,0
    ret
#endasm
}

uint8_t spectrum_board_resolve(const uint8_t *request)
    NETCHESSZX_FASTCALL __naked
{
    (void)request;
#asm
    ld d,(hl)
    inc hl
    ld e,(hl)
    inc hl
    ld a,(hl)
    ld (NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR + 7),a
    ld b,4
    jp board_rules_exec
#endasm
}
#else
uint8_t spectrum_board_snapshot_restore(const spectrum_board_snapshot_t *snapshot) NETCHESSZX_FASTCALL
{
#ifndef NETCHESSZX_HOST_TEST
    uint16_t addr = (uint16_t)snapshot;

    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_PTR_LO,
                           SPECTRUM_OVL_CTX_PTR_HI, addr);
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_BOARD,
                                        SPECTRUM_OVL_BOARD_SNAPSHOT_RESTORE);
#else
    uint8_t i;

    if (spectrum_board_host_fail) {
        return 0u;
    }
    memcpy(chess_board, snapshot->cells, 64u);
    for (i = 0u; i < 64u; ++i) {
        rules_board[i] = rules_piece_from_char(chess_board[i]);
    }
    side_to_move = snapshot->side;
    castle_rights = snapshot->castle;
    ep_square = snapshot->ep;
    return 1u;
#endif
}

char spectrum_board_cell(uint8_t row, uint8_t col)
{
    if (row >= 8u || col >= 8u) {
        return '.';
    }
    return chess_board[(uint8_t)((row << 3) + col)];
}

#ifndef NETCHESSZX_HOST_TEST
/* PLAY, CHECK and RESOLVE share one request layout (rules_stub.asm). */
static uint8_t board_rules_exec(uint8_t entry, uint8_t from_idx, uint8_t to_idx)
{
    uint16_t board_addr = (uint16_t)rules_board;

    spectrum_overlay_context[0] = (uint8_t)board_addr;
    spectrum_overlay_context[1] = (uint8_t)(board_addr >> 8);
    spectrum_overlay_context[2] = side_to_move;
    spectrum_overlay_context[3] = from_idx;
    spectrum_overlay_context[4] = to_idx;
    spectrum_overlay_context[5] = castle_rights;
    spectrum_overlay_context[6] = (uint8_t)ep_square;
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_RULES, entry);
}
#endif

uint8_t spectrum_board_is_legal_move_coords(uint8_t from_idx, uint8_t to_idx)
{
    if (from_idx >= 64u || to_idx >= 64u) {
        return 0u;
    }

#ifdef NETCHESSZX_HOST_TEST
    return netchesszx_compact_is_legal_move(rules_board,
                                            side_to_move,
                                            from_idx,
                                            to_idx,
                                            castle_rights,
                                            ep_square);
#else
    return board_rules_exec(SPECTRUM_OVL_RULES_PLAY, from_idx, to_idx);
#endif
}

uint8_t spectrum_board_resolve(const uint8_t *request) NETCHESSZX_FASTCALL
{
#ifdef NETCHESSZX_HOST_TEST
    /* The reference for _rules_resolve_ovl. */
    uint8_t filter = request[0];
    uint8_t to = request[1];
    uint8_t type = (uint8_t)(request[2] & 7u);
    int8_t want = (int8_t)(side_to_move ? -(int8_t)type : (int8_t)type);
    uint8_t found = 0u;
    uint8_t from;

    if (to >= 64u) {
        return 0u;
    }
    for (from = 0u; from < 64u; ++from) {
        uint8_t capture = (uint8_t)(rules_board[to] != NETCHESSZX_RULE_EMPTY ||
            (type == NETCHESSZX_RULE_WP && (from & 7u) != (to & 7u)));

        if (rules_board[from] != want ||
            ((filter & 0x0fu) != 0x0fu && (filter & 0x0fu) != (from & 7u)) ||
            ((filter & 0xf0u) != 0xf0u && (filter >> 4) != (from >> 3)) ||
            (uint8_t)(capture << 7) != (request[2] & 0x80u) ||
            !netchesszx_compact_is_legal_move(rules_board, side_to_move,
                from, to, filter == 0xffu ? 0u : castle_rights, ep_square)) {
            continue;
        }
        if (found) {
            return 0u;
        }
        found = (uint8_t)(0x80u | from);
    }
    return found;
#else
    spectrum_overlay_context[7] = request[2];
    return board_rules_exec(SPECTRUM_OVL_RULES_RESOLVE, request[0], request[1]);
#endif
}
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
typedef char board_legal_native_contract[
    (NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR & 0xffu) <= 0xc0u ? 1 : -1];
/* C body below. A pawn must carry a q/r/b/n suffix (any case) exactly when
   it reaches its last rank; any other piece must carry none. */
uint8_t spectrum_board_is_legal_move(const char *move) NETCHESSZX_FASTCALL __naked
{
    (void)move;
#asm
    ld d,h
    ld e,l
    call _netchesszx_asm_move_parse_coords
    ld a,h
    and l
    inc a
    jr z,board_legal_no
    push hl
    ld hl,4
    add hl,de
    ld a,(hl)
    ld c,a
    or a
    jr z,board_legal_piece
    inc hl
    ld a,(hl)
    or a
    jr nz,board_legal_pop_no
    ld a,c
    or 0x20
    cp 0x71
    jr z,board_legal_piece
    cp 0x72
    jr z,board_legal_piece
    cp 0x62
    jr z,board_legal_piece
    cp 0x6e
    jr nz,board_legal_pop_no
board_legal_piece:
    pop hl
    push hl
    ld a,l
    add a,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR & 0xff
    ld e,a
    ld d,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR / 256
    ld a,(de)
    cp 0x50
    jr z,board_legal_white
    cp 0x70
    jr nz,board_legal_other
    ld a,h
    cp 56
    ccf
    jr board_legal_pawn
board_legal_white:
    ld a,h
    cp 8
board_legal_pawn:
    sbc a,a
    ld b,a
    ld a,c
    cp 1
    sbc a,a
    xor b
    inc a
    jr nz,board_legal_pop_no
board_legal_coords:
    call _spectrum_board_is_legal_move_coords
    pop af
    ret
board_legal_other:
    ld a,c
    or a
    jr z,board_legal_coords
board_legal_pop_no:
    pop hl
board_legal_no:
    ld l,0
    ret
#endasm
}
#else
uint8_t spectrum_board_is_legal_move(const char *move) NETCHESSZX_FASTCALL
{
    uint16_t coords;
    uint8_t to_row;
    uint8_t from_idx;
    uint8_t to_idx;
    char promo;
    char piece;

    coords = netchesszx_move_parse_coords(move);
    if (coords == NETCHESSZX_MOVE_COORDS_INVALID) {
        return 0u;
    }

    promo = move[4];
    if (promo >= 'A' && promo <= 'Z') {
        promo = (char)(promo - ('A' - 'a'));
    }
    if (promo != '\0') {
        if (move[5] != '\0' ||
            (promo != 'q' && promo != 'r' && promo != 'b' && promo != 'n')) {
            return 0u;
        }
    }

    from_idx = NETCHESSZX_MOVE_FROM_INDEX(coords);
    to_idx = NETCHESSZX_MOVE_TO_INDEX(coords);
    to_row = (uint8_t)(to_idx >> 3);
    piece = chess_board[from_idx];
    if (promo != '\0' && piece != 'P' && piece != 'p') {
        return 0u;
    }
    if (((piece == 'P' && to_row == 0u) ||
         (piece == 'p' && to_row == 7u)) &&
        promo == '\0') {
        return 0u;
    }
    if ((piece == 'P' && to_row != 0u) ||
        (piece == 'p' && to_row != 7u)) {
        if (promo != '\0') {
            return 0u;
        }
    }

    return spectrum_board_is_legal_move_coords(from_idx, to_idx);
}
#endif

#if BOARD_RES_ASM
/* Shared request builder for PLAY, CHECK and RESOLVE (B=entry, D=from, E=to). */
uint8_t spectrum_board_check_state(void) __naked
{
#asm
    ld de,0
    ld b,1
board_rules_exec:
    ld hl,NETCHESSZX_LOWRAM_RULES_BOARD_ADDR
    ld (NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR),hl
    ld hl,NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR + 2
    ld a,(_side_to_move)
    ld (hl),a
    inc hl
    ld (hl),d
    inc hl
    ld (hl),e
    inc hl
    ld a,(_castle_rights)
    ld (hl),a
    inc hl
    ld a,(_ep_square)
    ld (hl),a
    ld h,b
    ld l,0
    jp _spectrum_overlay_exec_cached
#endasm
}

uint8_t spectrum_board_apply_trusted_move_with_undo(
    const char *move, spectrum_board_undo_t *undo) __naked
{
    (void)move;
    (void)undo;
#asm
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld l,e
    ld h,d
    call _netchesszx_asm_move_parse_coords
    ld a,h
    and l
    inc a
    jr z,batm_zero
    ex de,hl
    ld (NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR),hl
    ld hl,NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR + 2
    ld a,e
    rrca
    rrca
    rrca
    and 7
    ld (hl),a
    inc hl
    ld a,e
    and 7
    ld (hl),a
    inc hl
    ld a,d
    rrca
    rrca
    rrca
    and 7
    ld (hl),a
    inc hl
    ld a,d
    and 7
    ld (hl),a
    inc hl
    ex de,hl
    ld hl,4
    add hl,sp
    ldi
    ldi
    ld hl,0x0001
    jp _spectrum_overlay_exec
batm_zero:
    ld l,0
    ret
#endasm
}

uint8_t spectrum_board_undo_restore(const spectrum_board_undo_t *undo)
    NETCHESSZX_FASTCALL __naked
{
    (void)undo;
#asm
    ld (NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR),hl
    ld hl,0x0301
    jp _spectrum_overlay_exec
#endasm
}
#else
uint8_t spectrum_board_check_state(void)
{
#ifdef NETCHESSZX_HOST_TEST
    return netchesszx_compact_check_state(rules_board,
                                          side_to_move,
                                          castle_rights,
                                          ep_square);
#else
    return board_rules_exec(SPECTRUM_OVL_RULES_CHECK, 0u, 0u);
#endif
}

uint8_t spectrum_board_apply_trusted_move_with_undo(
    const char *move, spectrum_board_undo_t *undo)
{
    uint16_t coords;
    uint8_t from_col;
    uint8_t from_row;
    uint8_t to_col;
    uint8_t to_row;

    coords = netchesszx_move_parse_coords(move);
    if (coords == NETCHESSZX_MOVE_COORDS_INVALID) {
        return 0u;
    }
    from_col = NETCHESSZX_MOVE_FROM_INDEX(coords);
    to_col = NETCHESSZX_MOVE_TO_INDEX(coords);
    from_row = (uint8_t)(from_col >> 3);
    to_row = (uint8_t)(to_col >> 3);
    from_col &= 7u;
    to_col &= 7u;
#ifndef NETCHESSZX_HOST_TEST
    {
        SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_PTR_LO,
                               SPECTRUM_OVL_CTX_PTR_HI, (uint16_t)move);
        spectrum_overlay_context[2] = from_row;
        spectrum_overlay_context[3] = from_col;
        spectrum_overlay_context[4] = to_row;
        spectrum_overlay_context[5] = to_col;
        SPECTRUM_OVL_CTX_SET16(6u, 7u, (uint16_t)undo);
    }
    return spectrum_overlay_exec(SPECTRUM_OVL_BOARD, SPECTRUM_OVL_BOARD_APPLY);
#else
    return board_apply_parsed_move(move, from_row, from_col, to_row, to_col,
                                   undo);
#endif
}

#ifndef NETCHESSZX_SDCC_IY
uint8_t spectrum_board_apply_trusted_move(const char *move) NETCHESSZX_FASTCALL
{
    return spectrum_board_apply_trusted_move_with_undo(move, 0);
}
#endif

uint8_t spectrum_board_undo_restore(const spectrum_board_undo_t *undo)
    NETCHESSZX_FASTCALL
{
#ifndef NETCHESSZX_HOST_TEST
    uint16_t undo_addr = (uint16_t)undo;

    spectrum_overlay_context[0] = (uint8_t)undo_addr;
    spectrum_overlay_context[1] = (uint8_t)(undo_addr >> 8);
    return spectrum_overlay_exec(SPECTRUM_OVL_BOARD,
                                 SPECTRUM_OVL_BOARD_UNDO_RESTORE);
#else
    if (spectrum_board_host_fail) {
        return 0u;
    }
    board_apply_undo_restore(undo);
    return 1u;
#endif
}
#endif

#ifdef NETCHESSZX_HOST_TEST
uint8_t spectrum_board_apply_move(const char *move) NETCHESSZX_FASTCALL
{
    uint16_t coords;
    uint8_t from_col;
    uint8_t from_row;
    uint8_t to_col;
    uint8_t to_row;

    coords = netchesszx_move_parse_coords(move);
    if (coords == NETCHESSZX_MOVE_COORDS_INVALID ||
        !spectrum_board_is_legal_move(move)) {
        return 0u;
    }
    from_col = NETCHESSZX_MOVE_FROM_INDEX(coords);
    to_col = NETCHESSZX_MOVE_TO_INDEX(coords);
    from_row = (uint8_t)(from_col >> 3);
    to_row = (uint8_t)(to_col >> 3);
    from_col &= 7u;
    to_col &= 7u;
    return board_apply_parsed_move(move, from_row, from_col, to_row, to_col, 0);
}
#endif
