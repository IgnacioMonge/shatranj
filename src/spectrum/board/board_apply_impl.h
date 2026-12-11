#ifndef NETCHESSZX_SPECTRUM_BOARD_APPLY_IMPL_H
#define NETCHESSZX_SPECTRUM_BOARD_APPLY_IMPL_H

#include "common/chess/action.h"

/* Shared source for the production BOARD overlay and host board tests.
   Resident builds of board.c deliberately do not include this file. */
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define BOARD_APPLY_ASM 1
/* Literals the kernels below hard-code; both boards share one 256-byte page. */
typedef char board_apply_asm_contract[
    NETCHESSZX_LOWRAM_RULES_BOARD_ADDR ==
        NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR + 64 &&
    (NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR & 0xff) <= 0x80 &&
    NETCHESSZX_RULE_CASTLE_WK == 1u && NETCHESSZX_RULE_CASTLE_WQ == 2u &&
    NETCHESSZX_RULE_CASTLE_BK == 4u && NETCHESSZX_RULE_CASTLE_BQ == 8u &&
    NETCHESSZX_RULE_NO_SQUARE == -1 && NETCHESSZX_RULE_WHITE == 0u &&
    SPECTRUM_BOARD_UNDO_PROMOTION == 0x80u &&
    SPECTRUM_BOARD_UNDO_INDEX_MASK == 0x3fu &&
    sizeof(netchesszx_action_t) == 3u
        ? 1 : -1];

/* C ABI: index@sp+2, piece@sp+3. board_apply_put: A = index (0..63),
   L = piece; preserves BC and DE. board_apply_cell: A = index; returns the
   cell in A and its address in HL. board_apply_side: A = piece; returns
   piece_side(piece) in A. */
static void board_apply_set_cell(uint8_t index, char piece) __naked
{
    (void)index;
    (void)piece;
#asm
    EXTERN _rules_piece_from_char
    ld hl,2
    add hl,sp
    ld a,(hl)
    inc hl
    ld l,(hl)
board_apply_put:
    push de
    ld e,l
    call board_apply_cell
    ld (hl),e
    ld a,l
    add a,64                    ; rules_board[index]
    ld l,a
    push hl
    push de
    call _rules_piece_from_char
    pop de
    ld a,l
    pop hl
    ld (hl),a
    pop de
    ret
board_apply_cell:
    add a,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR & 0xff
    ld l,a
    ld h,NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR >> 8
    ld a,(hl)
    ret
board_apply_side:
    sub 'a'
    cp 26
    sbc a,a
    and 1
    ret
#endasm
}
#else
#define BOARD_APPLY_ASM 0
static void board_apply_set_cell(uint8_t index, char piece)
{
    chess_board[index] = piece;
    rules_board[index] = rules_piece_from_char(piece);
}
#endif

#if BOARD_APPLY_ASM
/* Accepted action: caller has checked coordinates (0..63) and rules for this
   position. This owner checks promotion/piece consistency before writing
   board or undo. B = from, C = to, D = piece, E = target throughout. */
static uint8_t board_apply_action(const netchesszx_action_t *action,
                                  spectrum_board_undo_t *undo) __naked
{
    (void)action;
    (void)undo;
#asm
    EXTERN _side_to_move
    EXTERN _castle_rights
    EXTERN _ep_square
    ld hl,2
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld b,(hl)                   ; from
    inc hl
    ld c,(hl)                   ; to
    inc hl
    ld a,(hl)
    push af                     ; promo
    ld a,b
    call board_apply_cell
    ld d,a                      ; piece
    ld a,c
    call board_apply_cell
    ld e,a                      ; target
    ld a,d
    cp '.'
    jr z,board_apply_reject
    call board_apply_side
    ld hl,_side_to_move
    cp (hl)
    jr nz,board_apply_reject
    ld a,e
    cp '.'
    jr z,board_apply_target_ok
    call board_apply_side
    cp (hl)
    jr z,board_apply_reject
board_apply_target_ok:
    ld a,d                      ; promotion: 'P' to row 0 or 'p' to row 7
    cp 'P'
    ld a,c
    jr z,board_apply_promo_row
    ld a,d
    cp 'p'
    jr nz,board_apply_no_promo
    ld a,c
    cpl
board_apply_promo_row:
    and 0x38
    jr nz,board_apply_no_promo
    pop af
    cp 'q'
    jr z,board_apply_promo_ok
    cp 'r'
    jr z,board_apply_promo_ok
    cp 'b'
    jr z,board_apply_promo_ok
    cp 'n'
    jr nz,board_apply_reject_popped
board_apply_promo_ok:
    bit 5,d                     ; promotion_piece: upper case for 'P'
    jr nz,board_apply_promo_black
    sub 0x20
board_apply_promo_black:
    set 7,b                     ; SPECTRUM_BOARD_UNDO_PROMOTION
    jr board_apply_accept
board_apply_reject:
    pop af
board_apply_reject_popped:
    ld l,0
    ret
board_apply_no_promo:
    pop af
    or a
    jr nz,board_apply_reject_popped
    ld a,d
board_apply_accept:
    push af                     ; piece for the to square
    ld hl,6
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    or h
    jr z,board_apply_no_undo
    ld (hl),b
    inc hl
    ld (hl),c
    inc hl
    ld (hl),e
    inc hl
    ld a,(_castle_rights)
    ld (hl),a
    inc hl
    ld a,(_ep_square)
    ld (hl),a
board_apply_no_undo:
    res 7,b
    ; board_apply_clear_castle_rights(from, to, piece, target)
    ld a,d
    ld l,0xfc                   ; ~(WK | WQ)
    cp 'K'
    jr z,board_apply_rights_king
    ld l,0xf3                   ; ~(BK | BQ)
    cp 'k'
    jr z,board_apply_rights_king
    ld a,b
    ld h,d
    call board_apply_rook_rights
    jr board_apply_rights_target
board_apply_rights_king:
    call board_apply_and_rights
board_apply_rights_target:
    ld a,c
    ld h,e
    call board_apply_rook_rights
    call board_apply_castle_rook
    jr nz,board_apply_no_castle
    push af
    call board_apply_cell       ; the piece on rook_from
    ld l,a
    ld a,b
    add a,c
    rra                         ; rook_to = (from + to) / 2
    call board_apply_put
    pop af
    ld l,'.'
    call board_apply_put
board_apply_no_castle:
    ld a,d
    or 0x20
    cp 'p'
    jr nz,board_apply_not_pawn
    ld a,e                      ; en passant: empty target on ep_square
    cp '.'
    jr nz,board_apply_no_ep
    ld a,(_ep_square)
    cp c
    jr nz,board_apply_no_ep
    ld a,b
    xor c
    and 7
    jr z,board_apply_no_ep
    xor b                       ; from row, to column
    ld l,'.'
    call board_apply_put
board_apply_no_ep:
    ld a,b
    and 0x38
    ld l,a
    ld a,c
    and 0x38
    ld h,a
    sub l
    add a,16
    and 0xdf                    ; Z: the rows differ by two
    ld a,0xff
    jr nz,board_apply_set_ep
    ld a,h
    add a,l
    rra                         ; middle row * 8
    ld h,a
    ld a,b
    and 7
    or h
    jr board_apply_set_ep
board_apply_not_pawn:
    ld a,0xff                   ; NETCHESSZX_RULE_NO_SQUARE
board_apply_set_ep:
    ld (_ep_square),a
    pop hl
    ld l,h
    ld a,c
    call board_apply_put
    ld a,b
    ld l,'.'
    call board_apply_put
    ld hl,_side_to_move
    ld a,(hl)
    xor 1
    ld (hl),a
    ld l,1
    ret
; A = square, H = piece: a rook on its own corner drops that right.
board_apply_rook_rights:
    ld l,0xfd                   ; 56: ~WQ
    cp 56
    jr z,board_apply_corner
    ld l,0xfe                   ; 63: ~WK
    cp 63
    jr z,board_apply_corner
    ld l,0xf7                   ; 0: ~BQ
    or a
    jr z,board_apply_corner
    ld l,0xfb                   ; 7: ~BK
    cp 7
    ret nz
board_apply_corner:
    and 0x20                    ; white corners: 'R' becomes 'r'
    xor h
    cp 'r'
    ret nz
board_apply_and_rights:
    ld a,(_castle_rights)
    and l
    ld (_castle_rights),a
    ret
; D = piece, B = from, C = to. Z when this is castling, with A = rook_from.
board_apply_castle_rook:
    ld a,d
    cp 'K'
    ld a,60
    jr z,board_apply_castle_home
    ld a,d
    cp 'k'
    ret nz
    ld a,4
board_apply_castle_home:
    cp b
    ret nz
    add a,2
    cp c
    jr z,board_apply_castle_side
    sub 4
    cp c
    ret nz
    sub 3                       ; queen side: rook_from = to - 2
board_apply_castle_side:
    inc a                       ; king side: rook_from = to + 1
    cp a
    ret
#endasm
}
#else
static void board_apply_clear_castle_rights(uint8_t from_idx, uint8_t to_idx,
                                            char piece, char target)
{
    if (piece == 'K') {
        castle_rights &= (uint8_t)~(NETCHESSZX_RULE_CASTLE_WK |
                                    NETCHESSZX_RULE_CASTLE_WQ);
    } else if (piece == 'k') {
        castle_rights &= (uint8_t)~(NETCHESSZX_RULE_CASTLE_BK |
                                    NETCHESSZX_RULE_CASTLE_BQ);
    } else if (piece == 'R') {
        if (from_idx == 56u) {
            castle_rights &= (uint8_t)~NETCHESSZX_RULE_CASTLE_WQ;
        } else if (from_idx == 63u) {
            castle_rights &= (uint8_t)~NETCHESSZX_RULE_CASTLE_WK;
        }
    } else if (piece == 'r') {
        if (from_idx == 0u) {
            castle_rights &= (uint8_t)~NETCHESSZX_RULE_CASTLE_BQ;
        } else if (from_idx == 7u) {
            castle_rights &= (uint8_t)~NETCHESSZX_RULE_CASTLE_BK;
        }
    }

    if (target == 'R') {
        if (to_idx == 56u) {
            castle_rights &= (uint8_t)~NETCHESSZX_RULE_CASTLE_WQ;
        } else if (to_idx == 63u) {
            castle_rights &= (uint8_t)~NETCHESSZX_RULE_CASTLE_WK;
        }
    } else if (target == 'r') {
        if (to_idx == 0u) {
            castle_rights &= (uint8_t)~NETCHESSZX_RULE_CASTLE_BQ;
        } else if (to_idx == 7u) {
            castle_rights &= (uint8_t)~NETCHESSZX_RULE_CASTLE_BK;
        }
    }
}

/* Accepted action: caller has checked coordinates and rules for this position.
   This owner checks promotion/piece consistency before writing board or undo. */
static uint8_t board_apply_action(const netchesszx_action_t *action,
                                  spectrum_board_undo_t *undo)
{
    uint8_t from_idx = action->from;
    uint8_t to_idx = action->to;
    uint8_t from_row = (uint8_t)(from_idx >> 3);
    uint8_t from_col = (uint8_t)(from_idx & 7u);
    uint8_t to_row = (uint8_t)(to_idx >> 3);
    uint8_t to_col = (uint8_t)(to_idx & 7u);
    char piece = chess_board[from_idx];
    char target = chess_board[to_idx];
    uint8_t promotion = (uint8_t)((piece == 'P' && to_row == 0u) ||
                                  (piece == 'p' && to_row == 7u));
    char promo = action->promo;

    if (piece == '.' || piece_side(piece) != side_to_move ||
        (target != '.' && piece_side(target) == side_to_move)) {
        return 0u;
    }
    if ((promotion &&
         (promo != 'q' && promo != 'r' && promo != 'b' && promo != 'n')) ||
        (!promotion && promo != '\0')) {
        return 0u;
    }

    if (undo != 0) {
        undo->from = (uint8_t)(from_idx |
            (promotion ? SPECTRUM_BOARD_UNDO_PROMOTION : 0u));
        undo->to = to_idx;
        undo->captured = target;
        undo->castle = castle_rights;
        undo->ep = ep_square;
    }

    board_apply_clear_castle_rights(from_idx, to_idx, piece, target);
    if (((piece == 'K' && from_row == 7u) ||
         (piece == 'k' && from_row == 0u)) &&
        to_row == from_row && from_col == 4u &&
        (to_col == 6u || to_col == 2u)) {
        uint8_t rook_from = (uint8_t)((from_row << 3) +
                                      (to_col == 6u ? 7u : 0u));
        uint8_t rook_to = (uint8_t)((from_row << 3) +
                                    (to_col == 6u ? 5u : 3u));

        board_apply_set_cell(rook_to, chess_board[rook_from]);
        board_apply_set_cell(rook_from, '.');
    }

    if ((piece == 'P' || piece == 'p') &&
        from_col != to_col && target == '.' &&
        ep_square == (int8_t)to_idx) {
        board_apply_set_cell((uint8_t)((from_row << 3) + to_col), '.');
    }

    ep_square = NETCHESSZX_RULE_NO_SQUARE;

    if ((piece == 'P' || piece == 'p') &&
        abs_delta(from_row, to_row) == 2u) {
        ep_square = (int8_t)(((from_row + to_row) >> 1) << 3);
        ep_square = (int8_t)(ep_square + (int8_t)from_col);
    }

    if (promotion) {
        piece = promotion_piece(piece, promo);
    }

    board_apply_set_cell(to_idx, piece);
    board_apply_set_cell(from_idx, '.');
    side_to_move ^= 1u;
    return 1u;
}
#endif

#ifdef NETCHESSZX_HOST_TEST
/* Preserve the resident/BOARD context ABI and its borrowed move buffer.
   Decode immediately; the action lives only during this synchronous call. */
static uint8_t board_apply_parsed_move(const char *move,
                                       uint8_t from_row, uint8_t from_col,
                                       uint8_t to_row, uint8_t to_col,
                                       spectrum_board_undo_t *undo)
{
    netchesszx_action_t action;
    char promo = move[4];

    if (promo != '\0') {
        if (move[5] != '\0') {
            return 0u;
        }
        /* Only q/r/b/n survive the action owner's validation below. */
        promo = (char)(promo | 0x20u);
    }
    action.from = (uint8_t)((from_row << 3) + from_col);
    action.to = (uint8_t)((to_row << 3) + to_col);
    action.promo = promo;
    return board_apply_action(&action, undo);
}
#endif

#if BOARD_APPLY_ASM
/* The restored side, rights and ep are stored first: nothing below reads
   them back except ep, which equals undo->ep. */
static void board_apply_undo_restore(const spectrum_board_undo_t *undo) __naked
{
    (void)undo;
#asm
    ld hl,2
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld b,(hl)                   ; from | promotion
    inc hl
    ld c,(hl)                   ; to
    inc hl
    ld e,(hl)                   ; captured
    inc hl
    ld a,(hl)
    ld (_castle_rights),a
    inc hl
    ld a,(hl)
    ld (_ep_square),a
    ld a,c
    call board_apply_cell
    ld d,a                      ; moved
    call board_apply_side
    ld (_side_to_move),a
    ld l,d
    bit 7,b
    jr z,board_undo_original
    ld l,'P'
    call board_undo_letter
board_undo_original:
    ld a,b
    and 0x3f
    ld b,a
    call board_apply_put        ; from <- original
    ld a,c
    ld l,e
    call board_apply_put        ; to <- captured
    ld a,d
    or 0x20
    cp 'p'
    jr nz,board_undo_castle
    ld a,e                      ; en passant: empty captured, to == ep
    cp '.'
    ret nz
    ld a,(_ep_square)
    cp c
    ret nz
    ld a,b
    xor c
    and 7
    ret z
    xor b                       ; from row, to column
    ld l,'p'                    ; the captured pawn is the other colour
    call board_undo_letter
    jp board_apply_put
board_undo_castle:
    call board_apply_castle_rook
    ret nz
    ld l,'R'
    call board_undo_letter
    call board_apply_put        ; rook_from <- rook of the side to move
    ld a,b
    add a,c
    rra
    ld l,'.'
    jp board_apply_put          ; rook_to <- empty
; L = white letter: returns it in the colour of side_to_move. Preserves A.
board_undo_letter:
    ld h,a
    ld a,(_side_to_move)
    rrca
    rrca
    rrca
    xor l
    ld l,a
    ld a,h
    ret
#endasm
}
#else
static void board_apply_undo_restore(const spectrum_board_undo_t *undo)
{
    char moved = chess_board[undo->to];
    char original = moved;
    uint8_t side = piece_side(moved);
    uint8_t from_idx = (uint8_t)(undo->from &
                                  SPECTRUM_BOARD_UNDO_INDEX_MASK);
    uint8_t from_row = (uint8_t)(from_idx >> 3);
    uint8_t from_col = (uint8_t)(from_idx & 7u);
    uint8_t to_row = (uint8_t)(undo->to >> 3);
    uint8_t to_col = (uint8_t)(undo->to & 7u);

    if (undo->from & SPECTRUM_BOARD_UNDO_PROMOTION) {
        original = side == NETCHESSZX_RULE_WHITE ? 'P' : 'p';
    }
    board_apply_set_cell(from_idx, original);
    board_apply_set_cell(undo->to, undo->captured);

    if ((moved == 'P' || moved == 'p') && from_col != to_col &&
        undo->captured == '.' && undo->ep == (int8_t)undo->to) {
        board_apply_set_cell((uint8_t)((from_row << 3) + to_col),
                             side == NETCHESSZX_RULE_WHITE ? 'p' : 'P');
    } else if (((moved == 'K' && from_row == 7u) ||
                (moved == 'k' && from_row == 0u)) && from_col == 4u &&
               to_row == from_row && (to_col == 6u || to_col == 2u)) {
        uint8_t rook_from = (uint8_t)((from_row << 3) +
                                      (to_col == 6u ? 7u : 0u));
        uint8_t rook_to = (uint8_t)((from_row << 3) +
                                    (to_col == 6u ? 5u : 3u));

        board_apply_set_cell(rook_from,
                             side == NETCHESSZX_RULE_WHITE ? 'R' : 'r');
        board_apply_set_cell(rook_to, '.');
    }
    side_to_move = side;
    castle_rights = undo->castle;
    ep_square = undo->ep;
}
#endif

#endif
