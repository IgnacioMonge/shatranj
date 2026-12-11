/* Chess UX policy for the board interaction ports (ux_ports.h): piece
   ownership, square names, promotion selection and the turn's
   default cursor square. Game-owned; included once by app.c at this
   point. */

/* The UX ports below as hand-written Z80 (APP_UX_ASM). Their C under #else
   is the host-test path and the reference that
   tests/tools/test_c2asm_app_ux_res.py compares the ASM with (APP_UX_ASM=0).
   The ASM reads the local colour through _session_fact_local_color of
   transitions.inc, which exists unless APP_KEY_ASM and APP_LOOP_ASM are both
   off (both are defined after this point, so only a -D can turn them off);
   is_local_piece() and cursor_try_square() are folded into it. */
#ifndef APP_UX_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST) && !defined(NETCHESSZX_SPECTRANEXT) && \
    !(defined(APP_KEY_ASM) && !APP_KEY_ASM && defined(APP_LOOP_ASM) && !APP_LOOP_ASM)
#define APP_UX_ASM 1
#else
#define APP_UX_ASM 0
#endif
#endif

#if APP_UX_ASM
/* The ASM below hard-codes these values. */
typedef char app_ux_asm_check[
    NETCHESSZX_COLOR_WHITE == 0u && GAME_MOVE_TEXT_LEN + 1u == 6u &&
    UX_MOVE_REJECTED == 1u && UX_MOVE_EDITING == 3u &&
    SPECTRUM_EDITOR_PREVIEW == 2u && SPECTRUM_EDITOR_PROMOTION_BEGIN == 0x90u &&
    sizeof(spectrum_editor_active) == 1u && GAME_CURSOR_HOME == 0x0406u ? 1 : -1];

/* HL = the cell, row in L and column in H: L = 1 when the local side owns
   its piece, else 0. */
uint8_t spectrum_ux_selectable(uint16_t square) NETCHESSZX_FASTCALL __naked
{
    (void)square;
#asm
    push hl
    call _spectrum_board_cell
    pop af
    ld h,l
ux_local:
    ; H = a piece: A = L = 1 and NZ when it is the local side, else 0 and Z.
    ; A..Z (White) or a..z (Black) as one unsigned compare.
    call _session_fact_local_color
    ld a,h
    jr z,ux_local_white
    sub 0x20
ux_local_white:
    sub 0x41
    cp 26
    sbc a,a
    and 1
    ld l,a
    ret
ux_name:
    ; HL = a cell: HL = its square name, the file in L and the rank in H.
    ld a,0x38
    sub l
    ld l,h
    ld h,a
    ld a,l
    add a,0x61
    ld l,a
    ret
#endasm
}

/* HL = the cell. notify_info() copies the text: the two side lines go as
   they are, "Empty " and "Sel " get the square name 10 bytes under SP. */
void spectrum_ux_selection_notice(uint16_t position) NETCHESSZX_FASTCALL __naked
{
    (void)position;
#asm
    push hl
    call _spectrum_board_cell
    pop de
    ld bc,ux_text_empty
    ld a,l
    cp 0x2e
    jr z,ux_notice_square
    ld h,l
    call ux_local
    ld bc,ux_text_sel
    jr nz,ux_notice_square
    call _session_fact_local_color
    ld hl,ux_text_white
    jp z,_notify_info
    ld hl,ux_text_black
    jp _notify_info
ux_notice_square:
    ; BC = the prefix, DE = the cell.
    ex de,hl
    call ux_name
    ex de,hl
    ld hl,-10
    add hl,sp
    ld sp,hl
    push hl
ux_notice_copy:
    ld a,(bc)
    or a
    jr z,ux_notice_name
    ld (hl),a
    inc hl
    inc bc
    jr ux_notice_copy
ux_notice_name:
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld (hl),a
    pop hl
    call _notify_info
    ld hl,10
    add hl,sp
    ld sp,hl
    ret
ux_text_empty:
    DEFM "Empty "
    DEFB 0
ux_text_sel:
    DEFM "Sel "
    DEFB 0
ux_text_white:
    DEFM "You play WHITE"
    DEFB 0
ux_text_black:
    DEFM "You play BLACK"
    DEFB 0
#endasm
}

/* The move text goes on the stack as three words: the NUL pair (or "q" and
   NUL for a promotion), the target square, then the source square. A legal
   promotion pops them into local_input. */
uint8_t spectrum_ux_move_intent(uint16_t from, uint16_t to) __naked
{
    (void)from;
    (void)to;
#asm
    pop bc
    pop hl
    pop de
    push de
    push hl
    push bc
    push de
    push hl
    call _spectrum_board_cell
    pop de
    ld a,l
    pop hl
    ld bc,0
    ; A pawn on its last row: P to row 0, p (P XOR 0x20) to row 7.
    xor 0x50
    jr z,ux_intent_row
    cp 0x20
    jr nz,ux_intent_text
    ld a,7
ux_intent_row:
    cp l
    jr nz,ux_intent_text
    ld c,0x71
ux_intent_text:
    push bc
    call ux_name
    push hl
    ex de,hl
    call ux_name
    push hl
    ld hl,0
    add hl,sp
    inc c
    dec c
    jr nz,ux_intent_promote
    push hl
    call _send_local_move
    pop af
ux_intent_ret:
    pop bc
    pop bc
    pop bc
    ret
ux_intent_promote:
    call _spectrum_board_is_legal_move
    inc l
    dec l
    jr nz,ux_intent_legal
    call _notify_local_move_rejected
    ld l,1
    jr ux_intent_ret
ux_intent_legal:
    call _cursor_hide
    pop hl
    ld (NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR),hl
    pop hl
    ld (NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR+2),hl
    pop hl
    ld (NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR+4),hl
    ld l,0x90
    call _netchesszx_input_edit_key_overlay
    ld a,(_spectrum_editor_active)
    cp 2
    jr z,ux_intent_editing
    ld hl,_spectrum_app_overlay_load_error
    call _notify_error
    call _cursor_show
ux_intent_editing:
    ld l,3
    ret
#endasm
}

/* e2 then e4 for White, e7 then e5 for Black (the row XOR 2), then the
   first selectable square from row 0, else GAME_CURSOR_HOME. */
static void cursor_reset_default_square(void) __naked
{
#asm
    call _session_fact_local_color
    ld hl,0x0406
    jr z,ux_default_first
    ld l,1
ux_default_first:
    call ux_default_try
    ld a,l
    xor 2
    ld l,a
    call ux_default_try
    ld hl,0
ux_default_scan:
    call ux_default_try
    inc h
    bit 3,h
    jr z,ux_default_scan
    ld h,0
    inc l
    bit 3,l
    jr z,ux_default_scan
    ld hl,0x0406
    jp _cursor_home
ux_default_try:
    ; HL = a cell: home the cursor there and return from the search when the
    ; local side owns it, else return with HL kept.
    push hl
    call _spectrum_ux_selectable
    ld a,l
    pop hl
    or a
    ret z
    pop af
    jp _cursor_home
#endasm
}
#else
static uint8_t is_local_piece(char piece) NETCHESSZX_FASTCALL
{
    /* 'A'..'Z' (White) or 'a'..'z' (Black) as one unsigned compare. */
    return (uint8_t)((uint8_t)(piece - (netchesszx_local_is_white() ? 'A' : 'a')) < 26u);
}

uint8_t spectrum_ux_selectable(uint16_t square) NETCHESSZX_FASTCALL
{
    return is_local_piece(spectrum_board_cell((uint8_t)square, (uint8_t)(square >> 8)));
}

void spectrum_ux_selection_notice(uint16_t position) NETCHESSZX_FASTCALL
{
    uint8_t row = (uint8_t)position;
    uint8_t col = (uint8_t)(position >> 8);
    char piece = spectrum_board_cell(row, col);
    char square[3];
    char msg[16];

    square[0] = (char)('a' + col);
    square[1] = (char)('8' - row);
    square[2] = '\0';
    if (piece == '.') {
        (void)spectrum_append_text(spectrum_append_text(msg, "Empty "), square);
    } else if (!is_local_piece(piece)) {
        (void)spectrum_append_text(spectrum_append_text(msg, "You play "),
                                   netchesszx_local_side_name());
    } else {
        (void)spectrum_append_text(spectrum_append_text(msg, "Sel "), square);
    }
    notify_info(msg);
}

uint8_t spectrum_ux_move_intent(uint16_t from, uint16_t to)
{
    char move[GAME_MOVE_TEXT_LEN + 1u];
    uint8_t from_row = (uint8_t)from;
    uint8_t to_row = (uint8_t)to;
    char piece = spectrum_board_cell(from_row, (uint8_t)(from >> 8));

    move[0] = (char)('a' + (uint8_t)(from >> 8));
    move[1] = (char)('8' - from_row);
    move[2] = (char)('a' + (uint8_t)(to >> 8));
    move[3] = (char)('8' - to_row);
    move[4] = '\0';
    if ((piece == 'P' && to_row == 0u) || (piece == 'p' && to_row == 7u)) {
        move[4] = 'q';
        move[5] = '\0';
        if (!spectrum_board_is_legal_move(move)) {
            notify_local_move_rejected();
            return UX_MOVE_REJECTED;
        }
        cursor_hide();
        memcpy(local_input, move, 6u);
        netchesszx_input_edit_key_overlay(SPECTRUM_EDITOR_PROMOTION_BEGIN);
        if (spectrum_editor_active != SPECTRUM_EDITOR_PREVIEW) {
            notify_error(spectrum_app_overlay_load_error);
            cursor_show();
        }
        return UX_MOVE_EDITING;
    }
    return send_local_move(move);
}

/* Row in the low byte, column in the high byte (ux_ports.h). */
#define UX_CELL(row, col) ((uint16_t)((row) | ((uint16_t)(col) << 8)))

static uint8_t cursor_try_square(uint16_t cell) NETCHESSZX_FASTCALL
{
    if (!spectrum_ux_selectable(cell)) {
        return 0u;
    }
    cursor_home(cell);
    return 1u;
}

static void cursor_reset_default_square(void)
{
    uint8_t row;
    uint8_t col;

    if (netchesszx_local_is_white()) {
        if (cursor_try_square(UX_CELL(6u, 4u)) || cursor_try_square(UX_CELL(4u, 4u))) {
            return;
        }
    } else {
        if (cursor_try_square(UX_CELL(1u, 4u)) || cursor_try_square(UX_CELL(3u, 4u))) {
            return;
        }
    }
    for (row = 0u; row < 8u; ++row) {
        for (col = 0u; col < 8u; ++col) {
            if (cursor_try_square(UX_CELL(row, col))) {
                return;
            }
        }
    }
    cursor_home(GAME_CURSOR_HOME);
}
#endif
