/* Chess-specific repaint/animation consequences. Composed in gui.c to retain
   private borrowed views, function placement and the existing render ABI. */
#ifdef GUI_GEOMETRY_ASM
/* C bodies below. gui_flash_bc is the ASM flash_square: B = row, C = col. */
void spectrum_gui_prepare_move(const char *move) NETCHESSZX_FASTCALL __naked
{
    (void)move;
#asm
    ld a,(_spectrum_gui_about_visible_state)
    or a
    ret nz
    call _netchesszx_asm_move_parse_coords
    ld a,h
    and l
    inc a
    ret z
    ld a,l
    call gui_idx_bc
    call gui_board_cell_bc
    cp 0x2e
    ret z
gui_flash_bc:
    ld a,2
gui_flash_loop:
    push af
    push bc
    ld e,0x46
    push de
    call gui_disp_bc
    push hl
    ld hl,0
    add hl,sp
    call _spectrum_render_square_attr
    pop hl
    pop hl
    ld l,6
    call _wait_frames
    pop bc
    push bc
    call gui_square_bc
    ld l,6
    call _wait_frames
    pop bc
    pop af
    dec a
    jr nz,gui_flash_loop
    ret
#endasm
}

#if defined(NETCHESSZX_SPECTRANEXT) || \
    (defined(NETCHESSZX_CLASSIC_BOOT) && !defined(NETCHESSZX_HOST_TEST))
/* GUI_LOG's apply-move flashes through gui_flash_bc; (row, col) arrive
   as one packed stack word: row low, col high. */
void spectrum_gui_flash_square(uint8_t row, uint8_t col) __naked
{
    (void)row;
    (void)col;
#asm
    pop hl
    pop bc
    push bc
    push hl
    ld a,c
    ld c,b
    ld b,a
    jp gui_flash_bc
#endasm
}
#else
void spectrum_gui_apply_move(const char *move) NETCHESSZX_FASTCALL __naked
{
    (void)move;
#asm
    ld a,(_spectrum_gui_about_visible_state)
    or a
    ret nz
    call _netchesszx_asm_move_parse_coords
    ld a,h
    and l
    inc a
    ret z
    push hl
    ld a,l
    call gui_idx_bc
    call gui_square_bc
    pop hl
    push hl
    ld a,h
    call gui_idx_bc
    push bc
    call gui_square_bc
    pop bc
    push bc
    call gui_flash_bc
    pop bc
    call gui_board_cell_bc
    pop hl
    and 0xdf
    cp 0x50
    jr z,gui_apply_pawn
    cp 0x4b
    ret nz
    ld a,l
    and 7
    cp 4
    ret nz
    ld a,l
    xor h
    and 0x38
    ret nz
    ld a,c
    ld c,7
    ld e,5
    cp 6
    jr z,gui_apply_rook
    cp 2
    ret nz
    ld c,0
    ld e,3
gui_apply_rook:
    push de
    push bc
    call gui_square_bc
    pop bc
    pop de
    ld c,e
    jp gui_square_bc
gui_apply_pawn:
    ld a,l
    xor h
    and 7
    ret z
    ld e,c
    ld a,l
    call gui_idx_bc
    ld c,e
    jp gui_square_bc
#endasm
}
#endif
#else
void spectrum_gui_prepare_move(const char *move) NETCHESSZX_FASTCALL
{
    uint16_t coords;
    uint8_t from_idx;

    if (about_visible) {
        return;
    }
    coords = netchesszx_move_parse_coords(move);
    if (coords == NETCHESSZX_MOVE_COORDS_INVALID) {
        return;
    }
    from_idx = NETCHESSZX_MOVE_FROM_INDEX(coords);
    if (gui_board_cell((uint8_t)(from_idx >> 3),
                       (uint8_t)(from_idx & 7u)) != '.') {
        flash_square((uint8_t)(from_idx >> 3),
                     (uint8_t)(from_idx & 7u));
    }
}

#if !defined(NETCHESSZX_SPECTRANEXT) && \
    (!defined(NETCHESSZX_CLASSIC_BOOT) || defined(NETCHESSZX_HOST_TEST))
void spectrum_gui_apply_move(const char *move) NETCHESSZX_FASTCALL
{
    uint16_t coords;
    uint8_t from_col;
    uint8_t from_row;
    uint8_t to_col;
    uint8_t to_row;
    char piece;

    if (about_visible) {
        return;
    }
    coords = netchesszx_move_parse_coords(move);
    if (coords == NETCHESSZX_MOVE_COORDS_INVALID) {
        return;
    }
    from_col = NETCHESSZX_MOVE_FROM_INDEX(coords);
    to_col = NETCHESSZX_MOVE_TO_INDEX(coords);
    from_row = (uint8_t)(from_col >> 3);
    to_row = (uint8_t)(to_col >> 3);
    from_col &= 7u;
    to_col &= 7u;

    render_square_from_board(from_row, from_col);
    render_square_from_board(to_row, to_col);
    flash_square(to_row, to_col);

    piece = gui_board_cell(to_row, to_col);
    if ((piece == 'P' || piece == 'p') && from_col != to_col) {
        render_square_from_board(from_row, to_col);
    }
    if ((piece == 'K' || piece == 'k') &&
        from_row == to_row && from_col == 4u) {
        if (to_col == 6u) {
            render_square_from_board(from_row, 7u);
            render_square_from_board(from_row, 5u);
        } else if (to_col == 2u) {
            render_square_from_board(from_row, 0u);
            render_square_from_board(from_row, 3u);
        }
    }
}
#endif
#endif
