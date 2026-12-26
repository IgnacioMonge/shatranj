; Private, banked Next renderer. The bridge owns DI/EI and restores MMU0/1/2.
; All mutable state is outside the executable; no ROM/resident calls.
INCLUDE "asm/next/board3d_contract.inc"
PUBLIC b3_entry, b3_end

b3_dirty       EQU B3_VARS
b3_phase       EQU B3_VARS+1
b3_front       EQU B3_VARS+2
b3_back        EQU B3_VARS+3
b3_style       EQU B3_VARS+4 ; piece set*2 + flipped
b3_index       EQU B3_VARS+6
b3_source_page EQU B3_VARS+7
b3_dest_page   EQU B3_VARS+8
b3_pointer     EQU B3_VARS+9
b3_remaining   EQU B3_VARS+11
b3_left        EQU B3_VARS+13
b3_top         EQU B3_VARS+14
b3_color       EQU B3_VARS+15
b3_decoded_frame EQU B3_VARS+16 ; descriptor of the frame in B3_SCRATCH, zero after RESET
b3_edge_end_y   EQU B3_VARS+18
b3_clip_left   EQU B3_VARS+28
b3_clip_right  EQU B3_VARS+29 ; exclusive pair column
b3_clip_top    EQU B3_VARS+30
b3_clip_bottom EQU B3_VARS+31 ; exclusive row
b3_partial     EQU B3_VARS+32
b3_saved       EQU B3_VARS+33
b3_width       EQU B3_VARS+35
b3_coord       EQU B3_VARS+36
b3_coord_file  EQU B3_VARS+37
b3_coord_rank  EQU B3_VARS+38
b3_union_left   EQU B3_VARS+39
b3_union_right  EQU B3_VARS+40
b3_union_top    EQU B3_VARS+41
b3_union_bottom EQU B3_VARS+42
b3_box0         EQU B3_VARS+43 ; 4 bytes: left, right, top, bottom
b3_box1         EQU B3_VARS+47 ; 4 bytes: left, right, top, bottom
b3_box_count    EQU B3_VARS+51
b3_box_idx      EQU B3_VARS+52
b3_old_file     EQU B3_VARS+53
b3_old_rank     EQU B3_VARS+54
b3_height4      EQU B3_VARS+55
b3_coord_filter EQU B3_VARS+56 ; 0=full 64px, 1=delta 256px, 2=skip
b3_qbox         EQU B3_VARS+57 ; 4-byte scratch quad bbox
b3_snapshots    EQU B3_BOARD-256 ; one 128-byte copy per framebuffer
b3_valid        EQU B3_VARS+61
b3_saved_style  EQU B3_VARS+63
b3_saved_coord  EQU B3_VARS+65
b3_initialized  EQU B3_VARS+255

b3_entry:
    di
    or a
    jp z, b3_reset
    dec a
    jp z, b3_cell
    dec a
    jp z, b3_mark
    dec a
    jp z, b3_present
    dec a
    jp z, b3_commit
    dec a
    jp z, b3_sync
    dec a
    jp z, b3_recommit
    xor a
    ret
b3_reset:
    ld a, (b3_front)
    cp B3_BUFFER_A_PAGE
    jr z, b3_reset_front
    cp B3_BUFFER_B_PAGE
    jr z, b3_reset_front
    ld a, B3_BUFFER_A_PAGE
b3_reset_front:
    push af
    ld hl, B3_VARS
    ld de, B3_VARS+1
    ld bc, 254
    ld (hl), 0
    ldir
    ld hl, B3_BOARD
    ld de, B3_BOARD+1
    ld bc, 63
    ld (hl), ' '
    ldir
    ld hl, B3_MARKS
    ld de, B3_MARKS+1
    ld bc, 63
    ld (hl), 0
    ldir
    ld a, 1
    ld (b3_dirty), a
    pop af
    ld (b3_front), a
    xor a
    dec a
    ld (b3_saved_coord), a
    ld (b3_saved_coord+1), a
    inc a
    ret
b3_cell:
    ld a, b
    cp 64
    ret nc
    ld h, B3_BOARD / 256
    ld l, b
    ld (hl), c
    set 6, l
    ld (hl), 0
    jr b3_changed
b3_mark:
    ld a, b
    cp 64
    ret nc
    ld h, B3_MARKS / 256
    ld a, b
    or 64
    ld l, a
    ld a, (hl)
    or c
    ld (hl), a
b3_changed:
    ld a, 1
    ld (b3_dirty), a
    xor a
    ret

; SYNC reads the presentation cache before mapping a framebuffer.
b3_sync:
    ld de, B3_BOARD
    ld b, 128
b3_sync_byte:
    ld a, (de)
    cp (hl)
    jr z, b3_sync_equal
    ld a, 1
    ld (b3_dirty), a
b3_sync_equal:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    djnz b3_sync_byte
    xor a
    ret

; One bounded raster operation per call, with UART service in the bridge.
; Phases: idle, clear, background, marks, pieces, coordinates, hints, ready.
b3_present:
    ld a, (b3_phase)
    or a
    jp nz, b3_dispatch
    ld a, (b3_style)
    xor b
    ld d, a
    ld a, (b3_coord)
    xor c
    or d
    ld d, a
    ld a, (b3_dirty)
    or d
    jr nz, b3_begin
    xor a
    ret
b3_begin:
    ld a, b
    ld (b3_style), a
    ld a, c
    ld (b3_coord), a
    call b3_decode_coord
    ld a, b
    ld (b3_coord_file), a
    ld a, c
    ld (b3_coord_rank), a
    xor a
    ld (b3_dirty), a
    ld (b3_index), a
    ld hl, B3_BOARD
    ld de, B3_SNAPSHOT
    ld bc, 128
    ldir
    ld a, (b3_front)
    cp B3_BUFFER_A_PAGE
    ld a, B3_BUFFER_A_PAGE
    jr nz, b3_back_selected
    ld a, B3_BUFFER_B_PAGE
b3_back_selected:
    ld (b3_back), a
    xor a
    ld (b3_partial), a
    ld (b3_coord_filter), a
    call b3_saved_address
    ld (b3_saved), hl
    ld hl, b3_valid
    add hl, de
    ld a, (hl)
    or a
    jp z, b3_full
    ld hl, b3_saved_style
    add hl, de
    ld a, (b3_style)
    cp (hl)
    jp nz, b3_full
    call b3_reset_boxes
    ld hl, (b3_saved)
    push de
    ld de, B3_SNAPSHOT
    ld bc, 64*256+4 ; castling changes four squares
b3_compare_chars:
    ld a, (de)
    cp (hl)
    jr nz, b3_compare_changed
b3_compare_next:
    inc hl
    inc de
    djnz b3_compare_chars
    pop bc
    push hl
    push de
    ld hl, b3_saved_coord
    ld b, 0
    add hl, bc
    ld a, (hl)
    cp 0xff
    jr z, b3_coord_filter_done
    ld hl, b3_coord
    cp (hl)
    jr z, b3_coord_same
    call b3_decode_coord
    ld a, b
    ld (b3_old_file), a
    ld a, c
    ld (b3_old_rank), a
    ld a, 1
    jr b3_coord_filter_set
b3_coord_same:
    ld a, 2
b3_coord_filter_set:
    ld (b3_coord_filter), a
b3_coord_filter_done:
    pop de
    pop hl
    call b3_changed_rectangle
    ld a, (b3_union_right)
    or a
    jr nz, b3_partial_marks
    ld a, (b3_coord_filter)
    cp 2
    jr nz, b3_partial_coord_only
    ld a, 7
    ld (b3_phase), a
    ld a, 2
    ret
b3_partial_coord_only:
    ld a, 1
    ld (b3_partial), a
    ld a, 5
    jr b3_begin_phase
b3_partial_marks:
    ld a, 1
    ld (b3_partial), a
    ld a, (b3_box_count)
    or a
    jr nz, b3_partial_erase
    ld hl, b3_union_left
    call b3_load_clip
    ld a, 5
    jr b3_begin_phase
b3_partial_erase:
    ld hl, b3_box0
    call b3_load_erase_clip
    ld a, (b3_clip_left)
    ld (b3_index), a
    ld a, 2
    ld (b3_phase), a
    jp b3_busy
b3_compare_changed:
    dec c
    jp m, b3_compare_mismatch
    push bc
    push hl
    push de
    push af
    ld a, (hl)
    call b3_changed_piece
    pop af
    pop de
    push de
    call b3_changed_piece
    pop de
    pop hl
    pop bc
    jp b3_compare_next
b3_compare_mismatch:
    pop de
b3_full:
    call b3_buffer_bit
    ld hl, b3_initialized
    and (hl)
    ld a, 1
    jr z, b3_begin_phase
    call b3_background_start
    ld a, 2
b3_begin_phase:
    ld (b3_phase), a
b3_dispatch:
    ld a, (b3_phase)
    dec a
    jp z, b3_clear
    dec a
    jp z, b3_background
    dec a
    jp z, b3_marks
    dec a
    jp z, b3_piece
    dec a
    jp z, b3_coordinates
    dec a
    jr z, b3_hints
    ld a, 2
    ret

; Decode coord (0=none, 1..64=sq+1) -> B=file (0..7/255), C=rank (8..15/255).
b3_decode_coord:
    dec a
    jp m, b3_decode_coord_none
    ld c, a
    and 7
    ld b, a
    ld a, c
    rrca
    rrca
    rrca
    and 7
    or 8
    ld c, a
    ret
b3_decode_coord_none:
    ld a, 0xff
    ld b, a
    ld c, a
    ret

b3_load_clip:
    ld de, b3_clip_left
    ld bc, 4
    ldir
    ret

b3_load_erase_clip:
    call b3_load_clip
    ld a, (b3_coord_filter)
    or a
    ret z
    ; The erase can cover a glyph even when its cursor colour stays the same.
    ld de, (b3_clip_top)
    ld a, d
    sub e
    ld b, a
    ld d, 0
    ld hl, b3_coord_row_right - 64
    add hl, de
    ld a, (b3_clip_left)
b3_check_erase_row:
    cp (hl)
    jr c, b3_restore_coordinates
    inc hl
    djnz b3_check_erase_row
    ret
b3_restore_coordinates:
    xor a
    ld (b3_coord_filter), a
    ret

; Draw hints over the pieces so occluded squares and captures stay visible.
; Draw at most 16 active hints per call while skipping empty squares in-kernel.
b3_hints:
    ld a, (b3_partial)
    or a
    jr z, b3_hints_run
    ld a, (b3_clip_right)
    or a
    jr z, b3_hints_finish
b3_hints_run:
    ld a, (b3_index)
    ld hl, B3_SNAPSHOT+64
    ld e, a
    ld d, 0
    add hl, de
    ld c, a
    ld b, 16
b3_hints_square:
    bit 0, (hl)
    jr z, b3_hints_next
    push hl
    push bc
    ld a, c
    ld (b3_index), a
    call b3_hint
    pop bc
    pop hl
    dec b
    jr z, b3_hints_advance
b3_hints_next:
    inc hl
    inc c
    ld a, c
    cp 64
    jr c, b3_hints_square
b3_hints_finish:
    ld a, 7
    ld (b3_phase), a
    ld a, 2
    ret
b3_hints_advance:
    inc c
    ld a, c
    ld (b3_index), a
    cp 64
    jr nc, b3_hints_finish
    jr b3_busy
b3_busy:
    ld a, 1
    ret
b3_next_phase:
    xor a
    ld (b3_index), a
    ld hl, b3_phase
    inc (hl)
    jr b3_busy

; Twenty-four 2048-byte chunks clear x0..383; the clip stays within them.
b3_clear:
    ld a, (b3_index)
    ld d, a
    srl a
    srl a
    ld hl, b3_back
    add a, (hl)
    DEFB 0xed, 0x92, 0x51
    ld a, d
    and 3
    rlca
    rlca
    rlca
    or 0x20
    ld h, a
    ld l, 0
    ld d, h
    ld e, 1
    ld bc, 2047
    ld (hl), 0
    call b3_copy_15
    ld hl, b3_index
    inc (hl)
    ld a, (hl)
    cp 24
    jp nz, b3_busy
    call b3_buffer_bit
    ld hl, b3_initialized
    or (hl)
    ld (hl), a
    call b3_background_start
    jp b3_next_phase
b3_buffer_bit:
    ld a, (b3_back)
    cp B3_BUFFER_A_PAGE
    ld a, 1
    ret z
    add a, a
    ret
b3_background_start:
    ld a, B3_RESOURCE_PAGE
    ld (b3_source_page), a
    ld hl, 0
    ld (b3_pointer), hl
    ret

; Eight pair columns * 144 rows = 1152 bytes, including page crossings.
b3_background:
    ld a, (b3_partial)
    or a
    jp nz, b3_background_rectangle
    ld a, (b3_source_page)
    call b3_map_source
    ld hl, (b3_pointer)
    ld a, (b3_index)
    add a, 32
    call b3_column_address
    ld b, 8
b3_background_column:
    push bc
    ld e, 64
    ld bc, 144
    ld a, h
    cp 0x1f
    jr nz, b3_background_fast
    ld a, l
    cp 256-144
    jr c, b3_background_fast
    call b3_bg_copy_col
    jr b3_background_copied
b3_background_fast:
    call b3_copy_16
b3_background_copied:
    pop bc
    call b3_next_column
    djnz b3_background_column
    ld (b3_pointer), hl
    ld a, (b3_index)
    add a, 8
    ld (b3_index), a
    cp 144
    jp nz, b3_busy
    jp b3_next_phase
b3_background_next_source:
    ld h, 0
    ld a, (b3_source_page)
    inc a
    jp b3_map_source

; Copy C rows (1..144) from HL (0..0x1fff) to (D, E), handling page crossing.
b3_bg_copy_col:
    ld a, h
    cp 0x1f
    jr nz, b3_bg_no_split
    ld a, l
    or a
    jr z, b3_bg_no_split
    neg
    cp c
    jr nc, b3_bg_no_split
    ld b, a
    ld a, c
    sub b
    push af
    ld c, b
    ld b, 0
    ldir
    call b3_background_next_source
    pop af
    ld c, a
b3_bg_no_split:
    ld b, 0
    ldir
    bit 5, h
    call nz, b3_background_next_source
    ret

; BC must be positive and match the entry length modulo 16.
b3_copy_16:
    ldi
b3_copy_15:
    REPT 15
        ldi
    ENDR
    jp pe, b3_copy_16
    ret

; The back buffer can lag by several commits; compare its own committed image.
; Return HL=snapshot and DE=buffer index, without mapping framebuffer memory.
b3_saved_address:
    ld a, (b3_back)
b3_saved_for_page:
    cp B3_BUFFER_A_PAGE
    ld hl, b3_snapshots
    ld de, 0
    ret z
    ld l, 128
    inc e
    ret

; Bound changed pieces and marks together. Erase at most two disjoint boxes.
b3_reset_boxes:
    ld hl, 0x00ff
    ld (b3_union_left), hl
    ld (b3_union_top), hl
    xor a
    ld (b3_box_count), a
    ld (b3_box_idx), a
    ld (b3_clip_right), a
    ret

; A = piece character, E = low byte of its snapshot address.
b3_changed_piece:
    res 7, e
    call b3_piece_geometry
    ret c
    ld hl, b3_qbox
    ld (hl), d
    inc hl
    ld a, d
    add a, (iy+0)
    ld (hl), a
    inc hl
    ld (hl), e
    inc hl
    ld a, e
    add a, (iy+1)
    ld (hl), a
    call b3_add_erase_box
    ld hl, b3_union_left
    ld de, b3_qbox
    jp b3_box_merge

; Add changed mark quads, erasing except for pure hint additions.
; Inputs: HL=saved+64, DE=B3_SNAPSHOT+64.
b3_changed_rectangle:
    ld b, 64
b3_changed_square:
    ld a, (de)
    cp (hl)
    jr z, b3_changed_next
    push bc
    push hl
    push de
    ld a, 64
    sub b
    add a, a
    add a, a
    ld l, a
    ld h, 0
    ld de, b3_quad_boxes
    add hl, de
    ld de, b3_qbox
    ld bc, 4
    ldir
    ld hl, b3_union_left
    ld de, b3_qbox
    call b3_box_merge
    pop de
    pop hl
    ld a, (de)
    xor (hl)
    cp 1
    jr nz, b3_changed_erase
    ld a, (de)
    rra
    jr c, b3_changed_pop_next
b3_changed_erase:
    push hl
    push de
    call b3_add_erase_box
    pop de
    pop hl
b3_changed_pop_next:
    pop bc
b3_changed_next:
    inc hl
    inc de
    djnz b3_changed_square
    ret

b3_box_copy:
    ex de, hl
    ld bc, 4
    ldir
    ret

b3_box_merge:
    ld a, (de)
    cp (hl)
    jr nc, b3_bm_r
    ld (hl), a
b3_bm_r:
    inc de
    inc hl
    ld a, (de)
    cp (hl)
    jr c, b3_bm_t
    ld (hl), a
b3_bm_t:
    inc de
    inc hl
    ld a, (de)
    cp (hl)
    jr nc, b3_bm_b
    ld (hl), a
b3_bm_b:
    inc de
    inc hl
    ld a, (de)
    cp (hl)
    ret c
    ld (hl), a
    ret

; Return C if box [DE] and box [HL] are separated beyond 2 pair-cols or 4 rows.
b3_boxes_near:
    ld a, (de)
    ld b, a
    inc hl
    ld a, (hl)
    add a, 2
    dec hl
    cp b
    ret c
    inc de
    ld a, (de)
    add a, 2
    dec de
    cp (hl)
    ret c
    inc hl
    inc hl
    inc de
    inc de
    ld a, (de)
    ld b, a
    inc hl
    ld a, (hl)
    add a, 4
    dec hl
    cp b
    ret c
    inc de
    ld a, (de)
    add a, 4
    dec de
    cp (hl)
    ret

b3_add_erase_box:
    ld a, (b3_box_count)
    or a
    jr nz, b3_add_has_box0
    ld hl, b3_box0
    ld de, b3_qbox
    call b3_box_copy
    ld a, 1
    ld (b3_box_count), a
    ret
b3_add_has_box0:
    cp 1
    jr nz, b3_add_has_two
    ld hl, b3_box0
    ld de, b3_qbox
    call b3_boxes_near
    jr c, b3_add_new_box1
    ld hl, b3_box0
    ld de, b3_qbox
    jp b3_box_merge
b3_add_new_box1:
    ld hl, b3_box1
    ld de, b3_qbox
    call b3_box_copy
    ld a, 2
    ld (b3_box_count), a
    ret
b3_add_has_two:
    ld hl, b3_box0
    ld de, b3_qbox
    call b3_boxes_near
    jr c, b3_try_box1
    ld hl, b3_box0
    ld de, b3_qbox
    call b3_box_merge
    jr b3_check_merge_boxes
b3_try_box1:
    ld hl, b3_box1
    ld de, b3_qbox
    call b3_boxes_near
    jr c, b3_collapse_all
    ld hl, b3_box1
    ld de, b3_qbox
    call b3_box_merge
b3_check_merge_boxes:
    ld hl, b3_box0
    ld de, b3_box1
    call b3_boxes_near
    ret c
b3_collapse_box1:
    ld hl, b3_box0
    ld de, b3_box1
    call b3_box_merge
    ld a, 1
    ld (b3_box_count), a
    ret
b3_collapse_all:
    call b3_collapse_box1
    ld hl, b3_box0
    ld de, b3_qbox
    jp b3_box_merge

; Up to 8 partial columns per call using Z80N MUL+LDIR (1 col if direct test call).
b3_background_rectangle:
    ld a, (b3_clip_right)
    ld hl, b3_index
    sub (hl)
    jr c, b3_bg_rect_next
    jr z, b3_bg_rect_next
    ld b, a
    ld a, (b3_phase)
    cp 2
    jr z, b3_bg_rect_batch
    ld b, 1
    jr b3_bg_rect_col
b3_bg_rect_batch:
    ld a, b
    cp 9
    jr c, b3_bg_rect_col
    ld b, 8
b3_bg_rect_col:
    push bc
    ld a, (b3_index)
    sub 32
    ld d, a
    ld e, 144
    DEFB 0xed, 0x30
    ld a, (b3_clip_top)
    sub 64
    ld l, a
    ld h, 0
    add hl, de
    ld a, h
    rlca
    rlca
    rlca
    and 7
    add a, B3_RESOURCE_PAGE
    res 5, h
    res 6, h
    res 7, h
    call b3_map_source
    ld a, (b3_index)
    call b3_column_address
    ld a, (b3_clip_top)
    ld e, a
    ld a, (b3_clip_bottom)
    sub e
    jr z, b3_bg_rect_pop_next
    ld c, a
    call b3_bg_copy_col
    ld hl, b3_index
    inc (hl)
    pop bc
    djnz b3_bg_rect_col
    ld a, (b3_clip_right)
    ld hl, b3_index
    cp (hl)
    jp nz, b3_busy
b3_bg_rect_next:
    jp b3_next_phase
b3_bg_rect_pop_next:
    pop bc
    jr b3_bg_rect_next

; Marks are behind pieces; skip unmarked squares in-kernel (max 2 drawn per call).
b3_marks:
    ld a, (b3_index)
    cp 64
    jp nc, b3_next_phase
    ld b, 2
b3_marks_loop:
    ld a, (b3_index)
    ld l, a
    ld h, 0
    ld de, B3_SNAPSHOT+64
    add hl, de
    ld c, (hl)
    ld a, c
    and 6
    jr z, b3_marks_skip
    push bc
    bit 2, c
    jr z, b3_cursor
    ld a, 0xbb
    call b3_outline
    jr b3_marks_drawn
b3_cursor:
    bit 1, c
    jr z, b3_marks_drawn
    ld a, 0xff
    call b3_outline
b3_marks_drawn:
    pop bc
    dec b
b3_marks_skip:
    ld hl, b3_index
    inc (hl)
    ld a, (hl)
    cp 64
    jp nc, b3_next_phase
    ld a, b
    or a
    jr nz, b3_marks_loop
    jp b3_busy
b3_center:
    ld a, (b3_index)
b3_center_at:
    ld l, a
    ld h, 0
    add hl, hl
    ld de, b3_centers
    add hl, de
    ld a, (hl)
    ld d, a
    inc hl
    ld e, (hl)
    ret
b3_hint:
    call b3_center
    dec d
    ld a, e
    sub 5
    ld e, a
    ld b, 3
b3_hint_column:
    push de
    ld c, 4
    ld a, b
    cp 2
    jr z, b3_hint_row
    inc e
    ld c, 2
b3_hint_row:
    ld a, d
    call b3_clip_pixel
    jr c, b3_hint_next_row
    push de
    call b3_column_address
    ld a, 0xdd
    ld (de), a
    pop de
b3_hint_next_row:
    inc e
    dec c
    jr nz, b3_hint_row
    pop de
    inc d
    djnz b3_hint_column
    ret
b3_outline:
    push bc
    ld (b3_color), a
    ld a, (b3_index)
    ld e, a
    and 56
    rrca
    rrca
    rrca
    ld l, a
    ld h, 0
    ld bc, b3_grid_y
    add hl, bc
    ld c, (hl)
    inc hl
    ld b, (hl)
    ; The vertex grid has nine columns, so its index is square + rank.
    add a, e
    ld hl, b3_grid_x
    ld e, a
    ld d, 0
    add hl, de
    ; Push the end points in reverse perimeter order.
    ld d, c
    ld e, (hl)
    push de                     ; top left (closes the outline)
    ld de, 9
    add hl, de
    ld d, b
    ld e, (hl)
    push de                     ; bottom left
    inc hl
    ld e, (hl)
    push de                     ; bottom right
    ld de, -9
    add hl, de
    ld d, c
    ld e, (hl)
    push de                     ; top right
    dec hl
    ld e, (hl)                  ; start at top left
    ld b, 4
b3_edge:
    pop hl                      ; DE = start (Y:X), HL = end
    push hl
    push bc
    call b3_line
    pop bc
    pop de                      ; next edge starts at this endpoint
    djnz b3_edge
    pop bc
    ret

; Each rank edge is horizontal. The generator checks the side edges are
; Y-major, so their Bresenham walk advances exactly one row per iteration.
b3_line:
    ld a, h
    sub d
    jr z, b3_horizontal
    ld b, 1
    jr nc, b3_side_down
    neg
    ld b, 255
b3_side_down:
    ld c, a                     ; C = dy, B = signed Y step
    ld a, h
    ld (b3_edge_end_y), a
    ld a, l
    sub e
    ld h, 1
    jr nc, b3_side_right
    neg
    ld h, 255
b3_side_right:
    ld l, a                     ; L = dx, H = signed X step
    ld a, e
    ld e, d
    ld d, a                     ; D = pair column, E = pixel row
    ld a, c
    dec a
    srl a                       ; round exact half steps toward the start
b3_side_pixel:
    ex af, af'
    ld a, d
    call b3_clip_pixel
    jr c, b3_side_next
    push de
    call b3_column_address
    ld a, (b3_color)
    ld (de), a
    pop de
b3_side_next:
    ld a, (b3_edge_end_y)
    cp e
    ret z
    ld a, e
    add a, b
    ld e, a
    ex af, af'
    add a, l
    cp c
    jr c, b3_side_pixel
    sub c
    ex af, af'
    ld a, d
    add a, h
    ld d, a
    ex af, af'
    jr b3_side_pixel

; Draw the inclusive span left to right, mapping each destination page once.
b3_horizontal:
    ld a, l
    cp e
    jr nc, b3_span_ordered
    ld a, e
    ld e, l
b3_span_ordered:
    ld c, a                     ; E = left, C = right, D = row
    ld a, (b3_partial)
    or a
    jr z, b3_span_bounds
    ld hl, b3_clip_top
    ld a, d
    cp (hl)
    ret c
    inc hl
    cp (hl)
    ret nc
    ld hl, b3_clip_left
    ld a, e
    cp (hl)
    jr nc, b3_span_right
    ld e, (hl)
b3_span_right:
    inc hl
    ld a, c
    cp (hl)
    jr c, b3_span_bounds
    ld a, (hl)
    dec a
    ld c, a
b3_span_bounds:
    ld a, c
    sub e
    ret c
    inc a
    ld b, a
    ld a, e
    ld e, d
    call b3_column_address
    ld a, (b3_color)
    ld c, a
b3_span_column:
    ld a, c
    ld (de), a
    call b3_next_column
    djnz b3_span_column
    ret

; Carry means outside the partial repaint; preserve the painter registers.
b3_clip_pixel:
    push hl
    push bc
    ld c, a
    ld a, (b3_partial)
    or a
    jr z, b3_clip_done
    ld a, c
    ld hl, b3_clip_left
    cp (hl)
    jr c, b3_clip_done
    inc hl
    cp (hl)
    jr nc, b3_clip_outside
    inc hl
    ld a, e
    cp (hl)
    jr c, b3_clip_done
    inc hl
    cp (hl)
    jr nc, b3_clip_outside
    or a
    jr b3_clip_done
b3_clip_outside:
    scf
b3_clip_done:
    ld a, c
    pop bc
    pop hl
    ret

; One presentation square, one independent Compact frame, far-to-near order.
; Skip empty and clipped-out squares in-kernel without yielding to bridge.
b3_piece:
    ld a, (b3_index)
    cp 64
    jp nc, b3_pieces_done
    ld l, a
    ld h, 0
    ld de, B3_SNAPSHOT
    add hl, de
    ld a, (hl)
    cp 'A'
    jp c, b3_piece_skip
    ld e, l
    res 7, e
    call b3_piece_find
    jp c, b3_piece_skip
    ld a, d
    ld (b3_left), a
    ld a, e
    ld (b3_top), a
    ld a, (iy+0)
    ld (b3_width), a
    ld a, (iy+1)
    srl a
    srl a
    ld (b3_height4), a
    ld a, (b3_partial)
    or a
    jr z, b3_piece_decode
    ld a, (b3_clip_left)
    ld b, a
    ld a, (b3_left)
    ld c, a
    add a, (iy+0)
    cp b
    jp c, b3_piece_skip
    jp z, b3_piece_skip
    ld a, (b3_clip_right)
    cp c
    jp c, b3_piece_skip
    jp z, b3_piece_skip
    ld a, (b3_clip_top)
    ld b, a
    ld a, (b3_top)
    ld c, a
    add a, (iy+1)
    cp b
    jp c, b3_piece_skip
    jp z, b3_piece_skip
    ld a, (b3_clip_bottom)
    cp c
    jp c, b3_piece_skip
    jp z, b3_piece_skip
b3_piece_decode:
    ; Neighbouring pawns on one rank share a frame in the kernel scratch buffer.
    ld hl, (b3_decoded_frame)
    push ix
    pop de
    or a
    sbc hl, de
    jr z, b3_piece_ready
    ld (b3_decoded_frame), de
    ; The four banks fit a 16-bit offset. MMU0 takes its top three bits.
    ld l, (ix+0)
    ld h, (ix+1)
    ld a, h
    rlca
    rlca
    rlca
    and 7
    add a, B3_RESOURCE_PAGE
    call b3_map_source
    ld a, h
    and 31
    ld h, a
    ld de, B3_SCRATCH
    call b3_dzx0_standard
b3_piece_ready:
    ld hl, B3_SCRATCH
    ld a, (b3_partial)
    or a
    jr z, b3_piece_full_width
    ld a, (b3_left)
    ld c, a
    ld a, (b3_clip_left)
    sub c
    jr c, b3_piece_clip_right
    jr z, b3_piece_clip_right
    ld b, a
    ld a, (b3_width)
    sub b
    ld (b3_width), a
    ld a, (b3_height4)
    ld e, a
    add a, a
    add a, a
    add a, e
    ld e, a
    ld d, 0
b3_piece_skip_column:
    add hl, de
    djnz b3_piece_skip_column
    ld a, (b3_clip_left)
    ld c, a
b3_piece_clip_right:
    ld a, (b3_width)
    add a, c
    ld b, a
    ld a, (b3_clip_right)
    cp b
    jr nc, b3_piece_clipped_width
    sub c
    ld (b3_width), a
b3_piece_clipped_width:
    ld a, c
    jr b3_piece_address
b3_piece_full_width:
    ld a, (b3_left)
b3_piece_address:
    call b3_column_address
    ld a, (b3_width)
    ld b, a
b3_piece_column:
    ld a, (b3_top)
    ld e, a
    ld a, (b3_height4)
    ld c, a
b3_piece_group:
    push bc
    ld a, (b3_partial)
    or a
    jr z, b3_piece_inside_group
    ld bc, (b3_clip_top)
    ld a, e
    cp c
    jr c, b3_piece_group_above
    add a, 4
    cp b
    jr c, b3_piece_inside_group
    jr z, b3_piece_inside_group
    ld a, e
    cp b
    jr nc, b3_piece_skip_group
    jp b3_piece_boundary_group
b3_piece_group_above:
    add a, 4
    cp c
    jr c, b3_piece_skip_group
    jr z, b3_piece_skip_group
    jp b3_piece_boundary_group
b3_piece_skip_group:
    inc hl
    jp b3_piece_empty_group
b3_piece_inside_group:
    ld a, (hl)
    inc hl
    or a
    jr z, b3_piece_empty_group
    cp 255
    jp z, b3_piece_opaque_group
    ld c, a
    ld b, 4
b3_piece_row:
    srl c
    jr c, b3_piece_right
    srl c
    jr nc, b3_piece_transparent
    ld a, (de)
    and 0x0f
    jr b3_piece_merge
b3_piece_right:
    srl c
    jr c, b3_piece_opaque
    ld a, (de)
    and 0xf0
b3_piece_merge:
    or (hl)
    jr b3_piece_store
b3_piece_opaque:
    ld a, (hl)
b3_piece_store:
    ld (de), a
b3_piece_transparent:
    inc hl
    inc e
    djnz b3_piece_row
b3_piece_group_done:
    pop bc
    dec c
    jr nz, b3_piece_group
    call b3_next_column
    djnz b3_piece_column
    ld hl, b3_index
    inc (hl)
    ld a, (hl)
    cp 64
    jp c, b3_busy
b3_pieces_done:
    ld a, (b3_partial)
    or a
    jp z, b3_next_phase
    ld a, (b3_box_idx)
    inc a
    ld hl, b3_box_count
    cp (hl)
    jr nc, b3_pieces_restore_union
    ld (b3_box_idx), a
    ld hl, b3_box1
    call b3_load_erase_clip
    ld a, (b3_clip_left)
    ld (b3_index), a
    ld a, 2
    ld (b3_phase), a
    jp b3_busy
b3_pieces_restore_union:
    ld a, (b3_box_count)
    or a
    jp z, b3_next_phase
    ld hl, b3_union_left
    call b3_load_clip
    jp b3_next_phase
b3_piece_skip:
    ld hl, b3_index
    inc (hl)
    jp b3_piece
b3_piece_empty_group:
    ld bc, 4
    add hl, bc
    ld a, e
    add a, 4
    ld e, a
    jr b3_piece_group_done
b3_piece_boundary_group:
    ld c, (hl)
    inc hl
    ld b, 4
b3_piece_boundary_row:
    ld a, (b3_clip_top)
    cp e
    jr z, b3_piece_boundary_bottom
    jr nc, b3_piece_boundary_skip
b3_piece_boundary_bottom:
    ld a, (b3_clip_bottom)
    cp e
    jr c, b3_piece_boundary_skip
    jr z, b3_piece_boundary_skip
    ld a, c
    and 3
    jr z, b3_piece_boundary_skip
    cp 3
    jr z, b3_piece_boundary_opaque
    cp 1
    ld a, (de)
    jr z, b3_piece_boundary_right
    and 0x0f
    jr b3_piece_boundary_merge
b3_piece_boundary_right:
    and 0xf0
b3_piece_boundary_merge:
    or (hl)
    jr b3_piece_boundary_store
b3_piece_boundary_opaque:
    ld a, (hl)
b3_piece_boundary_store:
    ld (de), a
b3_piece_boundary_skip:
    inc hl
    inc e
    srl c
    srl c
    djnz b3_piece_boundary_row
    jp b3_piece_group_done
b3_piece_opaque_group:
    ldi
    ldi
    ldi
    ldi
    jp b3_piece_group_done

; A = piece character, E = display square. Carry means no sprite.
; Return IX = frame, IY = shared geometry, D/E = left pair column/top row.
b3_piece_geometry:
    cp 'A'
    ret c
b3_piece_find:
    ld hl, b3_piece_chars
    ld bc, 12
    cpir
    jr z, b3_piece_known
    scf
    ret
b3_piece_known:
    ld a, 11
    sub c
    ld c, a
    ld a, e
    push de
    and 56
    ld d, a
    rrca
    add a, d
    add a, c
    ld d, a
    ld e, 3
    DEFB 0xed, 0x30
    ex de, hl
    ld a, (b3_style)
    and 6
    ld de, b3_frames_cali
    jr z, b3_piece_frame
    cp 2
    ld de, b3_frames_mpchess
    jr z, b3_piece_frame
    cp 4
    ld de, b3_frames_totoy
    jr z, b3_piece_frame
    ld de, b3_frames_cali
b3_piece_frame:
    add hl, de
    push hl
    pop ix
    ld e, (ix+2)
    ld d, 0
    ld hl, b3_geometry
    add hl, de
    push hl
    pop iy
    pop de
    ld a, e
    call b3_center_at
    ld a, (iy+2)
    add a, d
    ld d, a
    ld a, (iy+3)
    add a, e
    ld e, a
    or a
    ret
b3_piece_chars:
    DEFM "prnbqkPRNBQK"

; Up to 64 coordinate pixels per call (or 256 in delta filter mode).
; X carries the glyph above bit 9.
b3_coordinates:
    ld a, (b3_index)
    or a
    jr nz, b3_coordinates_resume
    ld a, (b3_partial)
    or a
    jr z, b3_coordinates_begin
    ld a, (b3_coord_filter)
    cp 2
    jp z, b3_next_phase
b3_coordinates_begin:
    ld a, 1
    ld (b3_index), a
    ld a, (b3_style)
    and 1
    ld a, b3_coordinates_normal_page
    ld hl, b3_coordinates_normal_address
    jr z, b3_coordinates_start
    ld a, b3_coordinates_flipped_page
    ld hl, b3_coordinates_flipped_address
b3_coordinates_start:
    call b3_map_source
    call b3_read_byte
    ld c, a
    call b3_read_byte
    ld b, a
    ld (b3_remaining), bc
    jr b3_coordinate_chunk
b3_coordinates_resume:
    ld a, (b3_source_page)
    call b3_map_source
    ld hl, (b3_pointer)
b3_coordinate_chunk:
    ld a, 0xff
    ld (b3_dest_page), a
    ld b, 64
    ld a, (b3_partial)
    or a
    jr z, b3_coordinate
    ld a, (b3_coord_filter)
    or a
    jr z, b3_coordinate
    ld b, 0
b3_coordinate:
    push bc
    ld bc, (b3_remaining)
    ld a, b
    or c
    jp z, b3_coordinates_done
    dec bc
    ld (b3_remaining), bc
    call b3_read_byte
    ld e, a
    and 1
    ld b, a
    call b3_read_byte
    ld d, a
    srl a
    srl a
    ld c, a
    ld a, (b3_coord_file)
    cp c
    jr z, b3_coordinate_highlight
    ld a, (b3_coord_rank)
    cp c
    jr z, b3_coordinate_highlight
    ld a, (b3_partial)
    or a
    jr z, b3_coord_default
    ld a, (b3_coord_filter)
    or a
    jr nz, b3_coord_check_old
b3_coord_default:
    ld a, 14
    jr b3_coordinate_color
b3_coord_check_old:
    ld a, (b3_old_file)
    cp c
    jr z, b3_coordinate_old
    ld a, (b3_old_rank)
    cp c
    jr z, b3_coordinate_old
    call b3_read_byte
    jr b3_coord_next
b3_coordinate_old:
    ld a, 14
    jr b3_coordinate_color
b3_coordinate_highlight:
    ld a, 10
b3_coordinate_color:
    ld (b3_color), a
    ld a, d
    and 3
    ld d, a
    call b3_read_byte
    ld c, a
    push hl
    srl d
    rr e
    ; Full 9-bit pair column: page = pairX >> 5, offset = pairX &31.
    ld a, d
    rlca
    rlca
    rlca
    ld h, a
    ld a, e
    rlca
    rlca
    rlca
    and 7
    or h
    ld hl, b3_back
    add a, (hl)
    ld hl, b3_dest_page
    cp (hl)
    jr z, b3_coord_page_ok
    ld (hl), a
    DEFB 0xed, 0x92, 0x51
b3_coord_page_ok:
    ld a, e
    and 31
    or 0x20
    ld h, a
    ld l, c
    ld a, b
    or a
    jr nz, b3_coordinate_right
    ld a, (b3_color)
    rlca
    rlca
    rlca
    rlca
    ld c, a
    ld a, (hl)
    and 0x0f
    jr b3_coordinate_store
b3_coordinate_right:
    ld a, (b3_color)
    ld c, a
    ld a, (hl)
    and 0xf0
b3_coordinate_store:
    or c
    ld (hl), a
    pop hl
b3_coord_next:
    pop bc
    dec b
    jp nz, b3_coordinate
    ld (b3_pointer), hl
    jp b3_busy
b3_coordinates_done:
    pop bc
    jp b3_next_phase

b3_commit:
    ld a, (b3_phase)
    cp 7
    jp nz, b3_commit_done
    push de
    call b3_saved_address
    push de
    ex de, hl
    ld hl, B3_SNAPSHOT
    ld bc, 128
    ldir
    pop de
    ld hl, b3_valid
    add hl, de
    ld (hl), 1
    ld hl, b3_saved_style
    add hl, de
    ld a, (b3_style)
    ld (hl), a
    ld hl, b3_saved_coord
    add hl, de
    ld a, (b3_coord)
    ld (hl), a
    pop de
    ld a, (b3_back)
    ld (b3_front), a
b3_apply_hw:
    srl a
    DEFB 0xed, 0x92, 0x12
    DEFB 0xed, 0x92, 0x13
    DEFB 0xed, 0x91, 0x16, 0
    DEFB 0xed, 0x91, 0x17, 0
    DEFB 0xed, 0x91, 0x71, 0
    DEFB 0xed, 0x91, 0x1c, 1
    DEFB 0xed, 0x91, 0x18, 16
    DEFB 0xed, 0x91, 0x18, 87
    DEFB 0xed, 0x91, 0x18, 64
    DEFB 0xed, 0x91, 0x18, 207
    DEFB 0xed, 0x91, 0x70, 0x20
    DEFB 0xed, 0x91, 0x43, 0x10
    DEFB 0xed, 0x91, 0x40, 0
    call b3_palette_for_theme
    ld d, 32
    ld bc, 0x243b
    ld a, 0x44
    out (c), a
    inc b
b3_palette_loop:
    ld a, (hl)
    out (c), a
    inc hl
    dec d
    jr nz, b3_palette_loop
    ld bc, 0x123b
    ld a, 2
    out (c), a
    DEFB 0xed, 0x91, 0x6b, 0xe1
    xor a
    ld (b3_phase), a
b3_commit_done:
    xor a
    ret

b3_recommit:
    ld a, (b3_front)
    cp B3_BUFFER_A_PAGE
    jr z, b3_recommit_check
    cp B3_BUFFER_B_PAGE
    jr nz, b3_recommit_unbuilt
b3_recommit_check:
    push de
    call b3_saved_for_page
    ld hl, b3_valid
    add hl, de
    pop de
    ld a, (hl)
    or a
    jr z, b3_recommit_unbuilt
    ld a, (b3_front)
    jp b3_apply_hw
b3_recommit_unbuilt:
    ld a, 1
    ld (b3_dirty), a
    ret

b3_palette_for_theme:
    ld a, d
    cp 5
    jr c, b3_palette_valid
    xor a
b3_palette_valid:
    rrca
    rrca
    rrca
    ld e, a
    ld d, 0
    ld hl, b3_palettes
    add hl, de
    ret

b3_map_source:
    ld (b3_source_page), a
    DEFB 0xed, 0x92, 0x50
    ret
b3_read_byte:
    ld a, (hl)
    inc hl
    bit 5, h
    ret z
    push af
    ld h, 0
    ld a, (b3_source_page)
    inc a
    call b3_map_source
    pop af
    ret
; A is a pair column, not a pixel x. Rotate right by five = rotate left three.
b3_column_address:
    ld d, a
    rlca
    rlca
    rlca
    and 7
    push hl
    ld hl, b3_back
    add a, (hl)
    pop hl
    ld (b3_dest_page), a
    DEFB 0xed, 0x92, 0x51
    ld a, d
    and 31
    or 0x20
    ld d, a
    ret
b3_next_column:
    inc d
    ld a, d
    cp 0x40
    ret nz
    ld d, 0x20
    ld a, (b3_dest_page)
    inc a
    ld (b3_dest_page), a
    DEFB 0xed, 0x92, 0x51
    ret

; TramaZX Compact short, derived from ZX0 (tools/tramazx/LICENSE-zx0).
b3_dzx0_standard:
    ld bc, 0xffff
    push bc
    inc bc
    ld a, 0x80
b3_dzx0_literals:
    call b3_dzx0_elias
    ldir
    add a, a
    jr c, b3_dzx0_new_offset
    call b3_dzx0_elias
b3_dzx0_copy:
    ex (sp), hl
    push hl
    add hl, de
    ldir
    pop hl
    ex (sp), hl
    add a, a
    jr nc, b3_dzx0_literals
b3_dzx0_new_offset:
    call b3_dzx0_elias
    ex af, af'
    pop af
    xor a
    sub c
    cp 256-TRAMAZX_END
    ret z
    ld b, a
    ex af, af'
    ld c, (hl)
    inc hl
    rr b
    rr c
    push bc
    ld bc, 1
    call nc, b3_dzx0_elias_backtrack
    inc bc
    jr b3_dzx0_copy
b3_dzx0_elias:
    inc c
b3_dzx0_elias_loop:
    add a, a
    jr nz, b3_dzx0_elias_skip
    ld a, (hl)
    inc hl
    rla
b3_dzx0_elias_skip:
    ret c
b3_dzx0_elias_backtrack:
    add a, a
    rl c                       ; --short checks every Elias value
    jr b3_dzx0_elias_loop

INCLUDE "next_3d_runtime_defs.inc"
b3_end:
B3_SCRATCH EQU b3_end             ; dictionary ends at DE-1
ASSERT b3_coord_row_right - b3_dzx0_standard = 69
ASSERT b3_end - b3_entry + 1024 <= b3_snapshots - 0x4000
