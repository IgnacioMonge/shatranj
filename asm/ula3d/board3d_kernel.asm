; ULA 3D board kernel for Classic (divMMC bank at 0x2000) and Spectranext
; (two cartridge pages at 0x1000, behind an IM 2 vector table). The includer sets ORG C3D_ORG and defines the
; resident addresses the kernel reads:
;   C3D_RES_THEME                   board theme index (c3d_theme_attrs)
;   C3D_RES_SET                     0 original, 1 isometric, 2 Escultura; invalid -> original
;   C3D_RES_FLIP                    nonzero when the board is flipped
;   C3D_RES_HINTS_ON                HINTS setting
;   C3D_RES_HINTED_ROWS             8 logical rows of legal-target bits
; Generated data comes from tools/ula_3d_assets.py (ula3d_data.asm).
;
; One call draws everything that changed since the last call: changed squares
; are composed in a buffer (floor, pieces far to near, XOR marks) and copied
; to the screen in one pass, so the screen never shows a half-built square.
; A full redraw composes the window in bands of C3D_BAND_LINES lines.
; The kernel uses only its own image and the screen; it never calls ROM, so
; interrupts stay on: Classic's IM2 ISR lives in high RAM, Spectranext's in
; the image.

INCLUDE "asm/ula3d/board3d_ula_contract.inc"

c3d_base:
IF C3D_ORG = C3D_SPXN_ORG
; Spectranext IM 2 vector table: any bus byte fetches C3D_SPXN_ISR.
    DEFS 257, C3D_SPXN_IM2_FILL
ENDIF
c3d_header:
    DEFW C3D_MAGIC
    jp c3d_present
    DEFW C3D_RES_KEY                ; the loader refuses another build's image
ASSERT $ - c3d_header == C3D_KEY_OFFSET + 2
IF C3D_ORG = C3D_SPXN_ORG
ASSERT c3d_header - c3d_base = C3D_SPXN_HEADER - C3D_SPXN_ORG
    DEFS C3D_SPXN_ISR - C3D_SPXN_ORG - ($ - c3d_base)
; Interrupts stay on during a Spectranext call; keep FRAMES counting like
; Classic's resident ISR (the application reads only its low word).
c3d_spxn_isr:
    push hl
    ld hl, (0x5c78)
    inc hl
    ld (0x5c78), hl
    pop hl
    ei
    reti
ASSERT c3d_spxn_isr - c3d_base = C3D_SPXN_ISR - C3D_SPXN_ORG
ENDIF

; Span edge masks, kept low in a page (c3d_span indexes them with 8-bit adds).
c3d_lmask:
    DEFB 0xff, 0x7f, 0x3f, 0x1f, 0x0f, 0x07, 0x03, 0x01
c3d_rmask:
    DEFB 0x80, 0xc0, 0xe0, 0xf0, 0xf8, 0xfc, 0xfe, 0xff
ASSERT (c3d_lmask & 0xff) <= 0xf0

C3D_VIEW_Y0 EQU 24
C3D_VIEW_ROWS EQU 19
C3D_VIEW_COLS EQU 18
C3D_MAX_DIRTY EQU 12
C3D_ATTR_TOP EQU 0x5800 + C3D_VIEW_Y0 / 8 * 32

c3d_cache_piece EQU C3D_ORG + C3D_CACHE_OFFSET
c3d_cache_flag EQU C3D_ORG + C3D_FLAGS_OFFSET
c3d_cache_coord EQU C3D_ORG + C3D_COORD_OFFSET
c3d_shown_piece EQU C3D_ORG + 0x1e00
c3d_shown_flag EQU C3D_ORG + 0x1e40
c3d_cur_flag EQU C3D_ORG + 0x1e80
c3d_shown_coord EQU C3D_ORG + 0x1ec0
c3d_shown_flip EQU C3D_ORG + 0x1ec3
c3d_shown_theme EQU C3D_ORG + 0x1ec4
; Cursor scratch lives beside the shown state in the kernel bank.
c3d_mark_flags EQU C3D_ORG + 0x1ec5
c3d_mark_sq EQU C3D_ORG + 0x1ec6
c3d_mark_col EQU C3D_ORG + 0x1ec7
c3d_mark_x EQU C3D_ORG + 0x1ec8
c3d_inset EQU C3D_ORG + 0x1eca
c3d_top EQU C3D_ORG + 0x1ecb
c3d_bottom EQU C3D_ORG + 0x1ecc

; A = request bits (C3D_REQ_*). Returns A = 0.
c3d_present:
    push iy                         ; the blit dispatches through IY
    exx
    push bc                         ; the blit uses B' and DE' for rows and stride
    push de
    exx
    ld (c3d_req), a
    call c3d_expand_pieces
    ld a, (C3D_RES_FLIP)
    or a
    jr z, cp_flip_ready
    ld a, 1
cp_flip_ready:
    ld (c3d_flip_now), a
    ld hl, c3d_cache_flag
    ld de, c3d_cur_flag
    ld bc, 64
    ldir
    ld a, (C3D_RES_HINTS_ON)
    or a
    call nz, c3d_add_hints

    ld a, (c3d_req)
    and C3D_REQ_FULL
    jp nz, cp_full
    ld a, (c3d_flip_now)
    ld hl, c3d_shown_flip
    cp (hl)
    jp nz, cp_full

    ; Collect changed squares; more than C3D_MAX_DIRTY means a full redraw.
    ld de, c3d_dirty_list
    ld b, 0
    ld l, 0
cp_scan:
    ld h, c3d_cache_piece / 256
    ld a, (hl)
    ld h, c3d_shown_piece / 256
    cp (hl)
    jr nz, cp_dirty
    set 7, l
    ld a, (hl)                      ; current flag (0x..80 + sq)
    res 7, l
    set 6, l
    cp (hl)                         ; shown flag (0x..40 + sq)
    res 6, l
    jr z, cp_next
cp_dirty:
    ld a, b
    cp C3D_MAX_DIRTY
    jr nc, cp_full
    push bc
    push hl
    push de
    ld a, l
    call c3d_dirty_rect
    pop de
    ld hl, c3d_rx0
    ld bc, 4
    ldir                            ; append the rect to the dirty list
    pop hl
    pop bc
    inc b
cp_next:
    inc l
    ld a, l
    cp 64
    jr nz, cp_scan
    ; A new coordinate inverts, on the screen, the boxes of the labels it
    ; lights or puts out. The rects drawn next compose their labels lit by
    ; the new coordinate, whatever the screen held.
    ld a, (c3d_shown_coord)
    ld c, a
    ld a, (c3d_cache_coord)
    cp c
    jr z, cp_rects
    push bc
    push de
    call c3d_coord_labels           ; the new coordinate's labels
    ld a, (c3d_cache_coord)
    ld c, a
    ld a, (c3d_shown_coord)
    call c3d_coord_labels           ; the old one's
    pop de
    pop bc
    ld a, (c3d_cache_coord)
    ld (c3d_shown_coord), a
cp_rects:
    ld a, b
    or a
    jr z, cp_attrs
    push bc
    call c3d_commit_state
    pop bc
    ld hl, c3d_dirty_list
cp_square:
    push bc
    ld de, c3d_rx0
    ld bc, 4
    ldir
    push hl
    call c3d_render_rect
    pop hl
    pop bc
    djnz cp_square
    jr cp_attrs

cp_full:
    call c3d_commit_state
    ld a, (c3d_flip_now)
    ld (c3d_shown_flip), a
    xor a
    ld (c3d_rx0), a
    ld a, C3D_VIEW_COLS
    ld (c3d_rx1), a
    ld a, C3D_BAND_LINES
    call c3d_prepare_rect           ; every full band has the same buffer layout
    ld a, C3D_VIEW_Y0
cp_band:
    ld (c3d_ry0), a
    add a, C3D_BAND_LINES
    ld (c3d_ry1), a
    call c3d_draw_rect
    ld a, (c3d_ry1)
    cp C3D_VIEW_Y0 + C3D_VIEW_ROWS * 8
    jr c, cp_band
    ld a, 1
    ld (c3d_attr_force), a

cp_attrs:
    ld a, (c3d_attr_force)
    or a
    jr nz, cp_write_attrs
    ld a, (C3D_RES_THEME)
    ld hl, c3d_shown_theme
    cp (hl)
    jr z, cp_done
cp_write_attrs:
    call c3d_write_attrs
cp_done:
    xor a
    ld (c3d_attr_force), a
    exx
    pop de
    pop bc
    exx
    pop iy
    ret

; OR C3D_FLAG_HINT into c3d_cur_flag for every display square whose logical
; square has its bit in the hint rows (bit c = logical column c).
c3d_add_hints:
    ld de, c3d_cur_flag
    ld c, 0
cah_row:
    ld a, (c3d_flip_now)
    or a
    ld a, c
    jr z, cah_row_ready
    ld a, 7
    sub c
cah_row_ready:
    ld hl, C3D_RES_HINTED_ROWS
    add a, l
    ld l, a
    jr nc, cah_row_ptr
    inc h
cah_row_ptr:
    ld a, (hl)
    or a
    jr nz, cah_bits
    ld a, e
    add a, 8                        ; no hint on this row
    ld e, a
    jr cah_row_next
cah_bits:
    ld l, a
    ld b, 8
cah_col:
    ld a, (c3d_flip_now)
    or a
    jr nz, cah_flipped
    srl l
    jr cah_test
cah_flipped:
    sla l
cah_test:
    jr nc, cah_next
    ld a, (de)
    or C3D_FLAG_HINT
    ld (de), a
cah_next:
    inc de
    djnz cah_col
cah_row_next:
    inc c
    ld a, c
    cp 8
    jr nz, cah_row
    ret

; A = coordinate X, C = coordinate Y (display square + 1, 0 none): invert
; on the screen the boxes of X's file and rank labels that Y does not light too.
c3d_coord_labels:
    or a
    ret z
    dec a
    ld h, a                         ; H = X's square
    ld l, 0xff                      ; L, C = Y's file and rank labels
    ld a, c
    or a
    ld c, l
    jr z, ccl_file
    dec a
    ld c, a
    and 7
    ld l, a
    ld a, c
    rrca
    rrca
    rrca
    and 7
    add a, 8
    ld c, a
ccl_file:
    ld a, h
    and 7
    cp l
    call nz, c3d_label_xor
    ld a, h
    rrca
    rrca
    rrca
    and 7
    add a, 8
    cp c
    ret z
; A = label: XOR its lit box on the screen. Keeps BC and HL.
c3d_label_xor:
    push hl
    push bc
    call c3d_label_box
    call c3d_label_shift
    ld c, b                         ; screen line
    ex de, hl                       ; bits in the first and second screen bytes
    ld b, C3D_LABEL_ROWS
clx_line:
    call c3d_ula_line
    ld a, (c3d_mark_col)
    or e
    ld e, a
    ld a, (de)
    xor h
    ld (de), a
    inc e
    ld a, (de)
    xor l
    ld (de), a
    inc c
    djnz clx_line
    pop bc
    pop hl
    ret

; C = screen line -> DE = its ULA bitmap address at column 0.
c3d_ula_line:
    ld a, c
    and 0xc0
    rrca
    rrca
    rrca
    or 0x40
    ld d, a
    ld a, c
    and 7
    or d
    ld d, a
    ld a, c
    and 0x38
    add a, a
    add a, a
    ld e, a
    ret

; A = display label index -> A = (c3d_mark_col) = byte column of its box,
; B = top line of its box, E = its left pixel, HL = the top's entry. Keeps C.
c3d_label_box:
    add a, a
    ld e, a
    ld d, 0
    ld hl, c3d_label_xy
    add hl, de
    ld e, (hl)                      ; box left
    inc hl
    ld b, (hl)                      ; box top
    ld a, e
    rrca
    rrca
    rrca
    and 0x1f
    ld (c3d_mark_col), a
    ret

; E = box left: point c3d_label_split at its pixel offset, then split the
; lit box (five pixels) into D, E. Keeps BC.
c3d_label_shift:
    ld a, e
    and 7
    ld d, a
    ld hl, c3d_lmask
    add a, l
    ld l, a
    ld a, (hl)
    ld (cls_mask + 1), a            ; the first byte's pixels: 0xff >> offset
    ld a, 7
    sub d
    ld (cls_rot + 1), a             ; rotate right by the offset
    ld a, 0xf8
; A = pixel row of a box from its left edge -> D, E = its first and second
; screen bytes at the offset c3d_label_shift set. Keeps BC and HL.
c3d_label_split:
cls_rot:
    jr cls_rotate                   ; displacement 7 - offset skips that many RRCA
cls_rotate:
    rrca
    rrca
    rrca
    rrca
    rrca
    rrca
    rrca
    ld e, a
cls_mask:
    and 0
    ld d, a
    xor e
    ld e, a
    ret

c3d_commit_state:
    ld a, (c3d_cache_coord)
    ld (c3d_shown_coord), a
    ld hl, c3d_cache_piece
    ld de, c3d_shown_piece
    ld bc, 64
    ldir
    ld hl, c3d_cur_flag
    ld de, c3d_shown_flag
    ld c, 64
    ldir
    ret

; A = display square: rect covering every change on it (its floor box, where
; marks live, and, when the piece changes, the boxes of the piece shown and
; the piece to show, which also reach the hint behind that a piece here lifts).
c3d_dirty_rect:
    ld c, a
    ld e, a
    ld d, 0
    ld hl, c3d_square_box
    add hl, de
    ld a, (hl)
    and 15
    ld (c3d_rx0), a
    ld e, a
    ld a, (hl)
    rrca
    rrca
    rrca
    rrca
    and 15
    add a, e
    ld (c3d_rx1), a
    ld a, c
    rrca
    rrca
    rrca
    and 7
    ld e, a
    ld hl, c3d_row_y
    add hl, de
    ld a, (hl)
    ld (c3d_ry0), a
    inc hl
    ld a, (hl)
    ld (c3d_ry1), a
    ld l, c
    ld h, c3d_cache_piece / 256
    ld b, (hl)
    ld h, c3d_shown_piece / 256
    ld a, (hl)
    cp b
    jr z, cdr_flags
    push bc
    call c3d_union_piece
    pop af                          ; the piece to show
; A = piece char, C = display square: the rect grows to its sprite box
; (three byte columns from X >> 3). Keeps C.
c3d_union_piece:
    call c3d_sprite_entry
    ret nc
    ld a, c
    ld de, c3d_anchor_x
    add a, e
    ld e, a
    jr nc, cup_ax
    inc d
cup_ax:
    ld a, (de)
    add a, (hl)                     ; X
    inc hl
    rrca
    rrca
    rrca
    and 0x1f
    ld b, a                         ; col0
    ld de, c3d_rx0
    ld a, (de)
    cp b
    jr c, cup_x0
    ld a, b
    ld (de), a
cup_x0:
    inc de
    ld a, b
    add a, 3
    cp C3D_VIEW_COLS + 1
    jr c, cup_x1_clip
    ld a, C3D_VIEW_COLS
cup_x1_clip:
    ex de, hl
    cp (hl)
    jr c, cup_x1
    ld (hl), a
cup_x1:
    ex de, hl
    inc de
    ld a, c
    rrca
    rrca
    rrca
    and 7
    push de
    ld de, c3d_sprite_anchor_y
    add a, e
    ld e, a
    jr nc, cup_ay
    inc d
cup_ay:
    ld a, (de)
    add a, (hl)                     ; Y
    inc hl
    ld b, a
    ld a, e
    add a, c3d_hint_pad - c3d_sprite_anchor_y
    ld e, a
    jr nc, cup_pad
    inc d
cup_pad:
    ld a, (de)                      ; top of the hint this row lifts behind it
    pop de
    cp b
    jr c, cup_top
    ld a, b
cup_top:                            ; A = min(Y, that top)
    ex de, hl
    cp (hl)
    jr nc, cup_y0
    ld (hl), a
cup_y0:
    ex de, hl
    inc de
    ld a, b
    add a, (hl)                     ; Y + height
    ex de, hl
    cp (hl)
    ret c
    ld (hl), a
    ret

; Same piece on square C, HL = its shown piece: marks stay in the floor box,
; and a hint alone changes only its diamond.
cdr_flags:
    set 7, l
    ld a, (hl)                      ; current flag
    res 7, l
    set 6, l
    xor (hl)                        ; shown flag
    cp C3D_FLAG_HINT
    ret nz
    call c3d_hint_x
    add a, 3
    ld b, a
    sub 6
    rrca
    rrca
    rrca
    and 0x1f
    ld (c3d_rx0), a
    ld a, b
    rrca
    rrca
    rrca
    and 0x1f
    inc a
    ld (c3d_rx1), a
    call c3d_hint_line
    ld a, b
    sub 2
    ld (c3d_ry0), a
    add a, 5
    ld (c3d_ry1), a
    ret

; A = piece char, C = display square -> C set and HL = sprite dir entry
; (dx, dy, height, planes) for a piece; NC for an empty square. Keeps C.
c3d_sprite_entry:
    sub 0x40
    ccf
    ret nc
c3d_sprite_entry_index:
    ld e, a
    ld d, 0
    ld hl, c3d_char_sprite
    add hl, de
    ld a, (hl)
    cp 12
    ret nc
    ld e, a
    ld a, c
    rrca
    rrca
    rrca
    xor c
    rrca                            ; CY = dark square (display row + column odd)
    ld a, e
    jr nc, cse_set
    add a, 12                       ; sprite set of the dark squares
cse_set:
    ld e, a
    add a, a
    add a, a
    add a, e                        ; entry <= 23: five-byte offset fits in A
    ld l, a
    ld h, d                         ; D is still zero from the table lookup
cse_dir:
    ld de, c3d_sprite_dir           ; patched when the shared plane cache changes set
    add hl, de
    scf
    ret

; Window attributes: the theme's colour on black.
c3d_write_attrs:
    ld a, (C3D_RES_THEME)
    ld (c3d_shown_theme), a
    ld hl, c3d_theme_attrs
    add a, l
    ld l, a
    jr nc, cwa_attr
    inc h
cwa_attr:
    ld e, (hl)
    ld hl, C3D_ATTR_TOP
    ld c, C3D_VIEW_ROWS
cwa_row:
    ld b, C3D_VIEW_COLS
cwa_col:
    ld (hl), e
    inc hl
    djnz cwa_col
    ld a, l
    add a, 32 - C3D_VIEW_COLS
    ld l, a
    jr nc, cwa_next
    inc h
cwa_next:
    dec c
    jr nz, cwa_row
    ret

; A = line count. Set up the dimensions and the virtual column 0 pointers.
c3d_prepare_rect:
    ld (c3d_lines), a
    ld a, (c3d_rx0)
    ld e, a
    add a, a
    add a, a
    add a, a
    ld (c3d_rx0x8), a
    ld a, (c3d_rx1)
    ld c, a
    add a, a
    add a, a
    add a, a
    ld (c3d_rx1x8), a
    ld a, c
    sub e
    ld (c3d_rw), a
    add a, 4
    ld (c3d_stride), a
    ld c, a                        ; stride for the line table
    exx
    ld e, a                        ; stride for the sprite blitter
    ld d, 0
    exx
    ld d, 0
    ld hl, c3d_buffer + 2
    or a
    sbc hl, de
    ex de, hl
    ld hl, c3d_line_tab
    ld a, (c3d_lines)
    ld b, a
crr_tab:
    ld (hl), e
    inc hl
    ld (hl), d
    inc hl
    ld a, e
    add a, c
    ld e, a
    jr nc, crr_tab_next
    inc d
crr_tab_next:
    djnz crr_tab
    ret

; Set up and compose a dirty rect. Full bands enter at c3d_draw_rect.
c3d_render_rect:
    ld a, (c3d_ry1)
    ld hl, c3d_ry0
    sub (hl)
    call c3d_prepare_rect
c3d_draw_rect:
    call c3d_draw_floor
    call c3d_draw_pieces
    call c3d_draw_marks
    call c3d_draw_labels

; Copy the visible bytes of each buffer line to the ULA bitmap. Initial DE
; points at (rx0, ry0). After each line, step through the ULA's interleave.
c3d_copy_rect:
    ld a, (c3d_ry0)
    ld c, a
    call c3d_ula_line
    ld a, (c3d_rx0)
    or e
    ld e, a

    call c3d_ldi_entry
    ld iy, crr_copied_line
    ld hl, c3d_buffer + 2
    ld a, (c3d_lines)
    ld b, a
crr_copy_line:
    ld c, 0                        ; LDI decrements B once and leaves C = -rw
    jp (ix)
crr_copied_line:
    ld a, b
    or a
    ret z
    inc hl                         ; skip the two margins between lines
    inc hl
    inc hl
    inc hl
    ld a, e
    add a, c                       ; rewind to the first ULA column
    ld e, a
    inc d
    ld a, d
    and 7
    jr nz, crr_copy_line
    ld a, e                        ; next group of eight scanlines
    add a, 32
    ld e, a
    jr c, crr_copy_line             ; carry crosses a 64-line third
    ld a, d
    sub 8
    ld d, a
    jr crr_copy_line

; XOR span [B, C) of screen pixels on the line at (c3d_lp), clipped to the rect.
c3d_span:
    call c3d_span_bytes
    jr nz, csp_wide
    ld a, b
    and c
    xor (hl)
    ld (hl), a
    ret
csp_wide:
    ld d, a
    ld a, b
    xor (hl)
    ld (hl), a
    inc hl
    dec d
    jr z, csp_last
csp_mid:
    ld a, (hl)
    cpl
    ld (hl), a
    inc hl
    dec d
    jr nz, csp_mid
csp_last:
    ld a, c
    xor (hl)
    ld (hl), a
    ret

; Fill span [B, C) with E (0 or 0xff), clipped like c3d_span. Keeps E.
c3d_fill_span:
    call c3d_span_bytes
    jr nz, cfs_wide
    ld a, b
    and c
    ld b, a
    jr cfs_edge
cfs_wide:
    ld d, a
    call cfs_edge
    inc hl
    dec d
    jr z, cfs_last
cfs_mid:
    ld (hl), e
    inc hl
    dec d
    jr nz, cfs_mid
cfs_last:
    ld b, c
cfs_edge:                           ; the bits of B take E
    ld a, (hl)
    xor e
    and b
    xor (hl)
    ld (hl), a
    ret

; [B, C) on the line at (c3d_lp), clipped to the rect -> HL = its first byte,
; B and C = left and right masks, Z when one byte holds it (else A = bytes - 1).
; An empty span returns from the caller.
c3d_span_bytes:
    ld a, (c3d_rx0x8)
    cp b
    jr c, csp_left_ok
    ld b, a
csp_left_ok:
    ld a, (c3d_rx1x8)
    cp c
    jr nc, csp_right_ok
    ld c, a
csp_right_ok:
    ld a, b
    cp c
    jr c, csp_some
    pop hl
    ret
csp_some:
    dec c                           ; C = last pixel
    ld a, b
    rrca
    rrca
    rrca
    and 0x1f
    ld d, a                         ; D = first column
    ld hl, (c3d_lp)
    add a, l
    ld l, a
    jr nc, csp_ptr_ready
    inc h
csp_ptr_ready:
    push hl
    ld a, b
    and 7
    ld hl, c3d_lmask
    add a, l
    ld l, a
    ld b, (hl)                      ; B = left mask
    ld a, c
    and 7
    add a, c3d_rmask - c3d_lmask
    ld hl, c3d_lmask
    add a, l
    ld l, a
    ld a, c
    ld c, (hl)                      ; C = right mask
    rrca
    rrca
    rrca
    and 0x1f
    sub d                           ; A = last - first
    pop hl
    ret

; Copy the visible columns from each pre-rendered floor line. The two bytes
; on each side are scratch for clipped sprites and labels, never copied out.
c3d_draw_floor:
    call c3d_ldi_entry
    ld iy, cdf_copied_line
    ld a, (c3d_ry0)
    sub C3D_VIEW_Y0
    add a, a
    ld e, a
    ld d, 0
    rl d
    ld hl, c3d_floor_lines
    add hl, de
    ld de, c3d_buffer + 2
    ld a, (c3d_lines)
    ld b, a
cdf_line:
    ld a, (c3d_rx0)
    add a, (hl)
    ld c, a
    inc hl
    ld a, (hl)
    adc a, 0
    inc hl
    push hl                        ; next entry in the floor line directory
    ld h, a
    ld l, c
    ld c, 0                        ; LDI decrements B once per line
    jp (ix)
cdf_copied_line:
    pop hl
    ld a, b
    or a
    ret z
    inc de
    inc de
    inc de
    inc de
    jr cdf_line

; IX = the last rw LDIs of the ladder shared by the floor and the ULA copy;
; each sets IY to the code that follows its line.
c3d_ldi_entry:
    ld a, (c3d_rw)
    add a, a                       ; rw <= 18, so carry is clear
    ld c, a
    ld b, 0
    ld hl, c3d_ldi_end
    sbc hl, bc
    push hl
    pop ix
    ret
    REPT C3D_VIEW_COLS
        ldi
    ENDR
c3d_ldi_end:
    jp (iy)

; Pieces far to near, left to right. Skip ranks ending above the rect and
; stop once the earliest sprite of a rank starts below it.
c3d_draw_pieces:
    ld c, 0
cdp_row:
    ld a, c
    rrca
    rrca
    rrca
    ld e, a                         ; row (C is a multiple of 8)
    ld d, 0
    ld hl, c3d_row_bottom
    add hl, de
    ld a, (c3d_ry0)
    cp (hl)
    jr nc, cdp_skip_row             ; ry0 >= bottom
    ld e, 8
    add hl, de
    ld a, (c3d_ry1)
    cp (hl)
    ret c                           ; ry1 <= top for all remaining ranks
    ret z
    ld b, 8
cdp_col:
    ld l, c
    ld h, c3d_shown_piece / 256
    ld a, (hl)
    sub 0x40
    jr c, cdp_empty                 ; no stack frame or lookup for empty squares
    push bc
    call c3d_sprite_entry_index
    call c, c3d_piece
cdp_next:
    pop bc
cdp_empty:
    inc c
    djnz cdp_col
    jr cdp_row_next
cdp_skip_row:
    ld a, c
    add a, 8
    ld c, a
cdp_row_next:
    ld a, c
    cp 64
    jr c, cdp_row
    ret

; HL = sprite dir entry, C = display square. Clips the sprite to the rect
; and blits it.
c3d_piece:
    ld a, c
    ld de, c3d_anchor_x
    add a, e
    ld e, a
    jr nc, cpc_ax
    inc d
cpc_ax:
    ld a, (de)
    add a, (hl)                     ; X = anchor + dx
    inc hl
    ld (c3d_bl_x), a
    ; Horizontal: bytes col0..col0+2 must meet [rx0, rx1).
    rrca
    rrca
    rrca
    and 0x1f
    ld e, a                         ; col0
    ld a, (c3d_rx1)
    dec a
    cp e
    ret c                           ; col0 >= rx1
    ld a, e
    add a, 3
    ld d, a
    ld a, (c3d_rx0)
    cp d
    ret nc                          ; col0 + 3 <= rx0
    ld a, e
    ld (c3d_bl_col), a
    ld a, c
    rrca
    rrca
    rrca
    and 7
    ld de, c3d_sprite_anchor_y
    add a, e
    ld e, a
    jr nc, cpc_ay
    inc d
cpc_ay:
    ld a, (de)
    add a, (hl)                     ; Y = anchor + dy
    inc hl
    ld c, a                         ; C = Y
    ld b, (hl)                      ; B = height
    inc hl
    ld e, (hl)
    inc hl
    ld d, (hl)                      ; DE = planes
    ; Vertical: rows [i0, i1) of the sprite inside [ry0, ry1).
    ld a, (c3d_ry1)
    sub c
    ret c                           ; Y beyond the rect
    ret z
    cp b
    jr c, cpc_i1
    ld a, b
cpc_i1:
    ld b, a                         ; B = i1
    ld a, (c3d_ry0)
    sub c
    jr nc, cpc_i0
    xor a
cpc_i0:
    ld h, a                         ; H = i0
    ld a, b
    sub h
    ret c
    ret z
    exx
    ld b, a                         ; B' = rows
    exx
    ; Four bytes per cached row: ink and opacity for each byte column.
    ld a, h
    add a, a
    add a, a
    ld l, a
    ld a, h
    ld h, 0
    add hl, de
    push hl
    ; First line = Y + i0; IX = its line pointer + col0.
    add a, c
    ld hl, c3d_ry0
    sub (hl)
    add a, a
    ld e, a
    ld d, 0
    ld hl, c3d_line_tab
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)
    ld a, (c3d_bl_col)
    add a, e
    ld e, a
    jr nc, cpc_dest
    inc d
cpc_dest:
    push de
    pop ix
    ; Shift routine for X & 7.
    ld a, (c3d_bl_x)
    and 7
    add a, a
    ld e, a
    ld d, 0
    ld hl, c3d_shift_tab
    add hl, de
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    push hl
    pop iy
    pop hl
cbl_row:
    ld b, (hl)                      ; ink 0
    inc hl
    ld d, (hl)                      ; mask 0
    inc hl
    ld c, (hl)                      ; ink 1
    inc hl
    ld e, (hl)                      ; mask 1
    inc hl
    push hl
    ld hl, 0
    jp (iy)                         ; alignment chosen once per sprite

; Shifts 1-4 go right. Output is mask D E H, ink B C L.
c3d_rshift_four:
    srl b
    rr c
    rr l
    srl d
    rr e
    rr h
c3d_rshift_three:
    srl b
    rr c
    rr l
    srl d
    rr e
    rr h
c3d_rshift_two:
    srl b
    rr c
    rr l
    srl d
    rr e
    rr h
c3d_rshift_one:
    srl b
    rr c
    rr l
    srl d
    rr e
    rr h                           ; Z when the third byte is transparent
    jr z, cbl_two
    ld a, h
cbl_third:
    cpl
    and (ix+2)
    or l
    ld (ix+2), a
cbl_two:
    push ix
    pop hl
    ld a, d
    cpl
    and (hl)
    or b
    ld (hl), a
    inc hl
    ld a, e
    cpl
    and (hl)
    or c
    ld (hl), a
    pop hl
    exx
    add ix, de                      ; DE' = buffer stride
    dec b
    exx
    jr nz, cbl_row
    ret

; Shift 5 is three left from one byte earlier. Double each 16-bit plane
; and collect its three outgoing bits in A.
c3d_lshift_three:
    ex de, hl
    xor a
    add hl, hl
    rla
    add hl, hl
    rla
    add hl, hl
    rla
    ld d, a
    ld e, h
    ld a, l
    ld h, b
    ld l, c
    ld c, a                        ; save the trailing mask byte
    xor a
    add hl, hl
    rla
    add hl, hl
    rla
    add hl, hl
    rla
    ld b, a
    ld a, c
    ld c, h
    ld h, a
    or a
    jp z, cbl_two
    jp cbl_third

; Shifts 6 and 7 go left from one byte earlier, then reorder into D E H / B C L.
c3d_lshift_two:
    sla e
    rl d
    rl h
    sla c
    rl b
    rl l
c3d_lshift_one:
    sla e
    rl d
    rl h
    sla c
    rl b
    rl l
    ld a, h
    ld h, e
    ld e, d
    ld d, a
    ld a, l
    ld l, c
    ld c, b
    ld b, a
    ld a, h
    or a
    jp z, cbl_two
    jp cbl_third
c3d_shift_tab:
    DEFW cbl_two, c3d_rshift_one, c3d_rshift_two, c3d_rshift_three
    DEFW c3d_rshift_four, c3d_lshift_three, c3d_lshift_two, c3d_lshift_one

; Marks: a HINT diamond, then XOR outlines for MARK/SELECTED. Marks stay in
; their square's floor box, so rows outside the rect are skipped.
c3d_draw_marks:
    ld c, 0
cdm_row:
    ld a, c
    rrca
    rrca
    rrca
    ld e, a
    ld d, 0
    ld hl, c3d_row_y
    add hl, de
    ld a, (c3d_ry1)
    cp (hl)
    jr c, cdm_skip_row              ; ry1 <= first line of the row
    jr z, cdm_skip_row
    inc hl
    ld a, (c3d_ry0)
    cp (hl)
    jr nc, cdm_skip_row             ; ry0 >= first line of the next row
    ld b, 8
cdm_col:
    ld h, c3d_shown_flag / 256
    ld a, c
    or c3d_shown_flag & 0xff
    ld l, a
    ld a, (hl)
    or a
    jr z, cdm_next
    ld (c3d_mark_flags), a
    ld a, c
    ld (c3d_mark_sq), a
    push bc
    ; The cursor outline XORs over the hint's floor-coloured ring unbroken.
    ld a, (c3d_mark_flags)
    and C3D_FLAG_HINT
    call nz, c3d_diamond
    ld a, (c3d_mark_flags)
    and C3D_FLAG_MARK | C3D_FLAG_SELECTED
    ld a, 1
    call nz, c3d_outline
    ld a, (c3d_mark_flags)
    and C3D_FLAG_SELECTED
    ld a, 2
    call nz, c3d_outline
    pop bc
cdm_next:
    inc c
    djnz cdm_col
    jr cdm_row_next
cdm_skip_row:
    ld a, c
    add a, 8
    ld c, a
cdm_row_next:
    ld a, c
    cp 64
    jr c, cdm_row
    ret

; A = inset; outline of square c3d_mark_sq.
c3d_outline:
    ld (c3d_inset), a
    ld a, (c3d_mark_sq)
    ld b, a
    and 7
    ld (c3d_mark_col), a
    ld a, b
    rrca
    rrca
    rrca
    and 7
    ld e, a
    ld d, 0
    ld hl, c3d_row_y
    add hl, de
    ld a, (c3d_inset)
    ld b, a
    ld a, (hl)
    add a, b
    ld (c3d_top), a
    inc hl
    ld a, (hl)
    dec a
    sub b
    ld (c3d_bottom), a
    ld a, (c3d_top)
cou_line:
    ld (c3d_y), a
    call c3d_line_ptr
    jr c, cou_next
    call c3d_bounds_at              ; HL = e0 of this line
    ld a, (c3d_mark_col)
    add a, l
    ld l, a
    jr nc, cou_b
    inc h
cou_b:
    ld a, (c3d_inset)
    ld e, a
    ld a, (hl)
    add a, e
    ld b, a                         ; left pixel
    inc hl
    ld a, (hl)
    dec a
    sub e
    ld c, a                         ; right pixel
    ld a, (c3d_y)
    ld hl, c3d_top
    cp (hl)
    jr z, cou_full
    ld hl, c3d_bottom
    cp (hl)
    jr z, cou_full
    ld a, c
    push af
    ld a, b
    call c3d_xor_px
    pop af
    call c3d_xor_px
    jr cou_next
cou_full:
    inc c
    call c3d_span
cou_next:
    ld a, (c3d_y)
    ld hl, c3d_bottom
    cp (hl)
    ret z
    inc a
    jr cou_line

; A = x: XOR that pixel on line (c3d_lp) if it is inside the rect.
c3d_xor_px:
    ld hl, c3d_rx0x8
    cp (hl)
    ret c
    inc hl                          ; c3d_rx1x8
    cp (hl)
    ret nc
    ld c, a
    and 7
    ld e, a
    ld d, 0
    ld hl, c3d_bit
    add hl, de
    ld b, (hl)
    ld a, c
    rrca
    rrca
    rrca
    and 0x1f
    ld hl, (c3d_lp)
    add a, l
    ld l, a
    jr nc, cxp_ptr
    inc h
cxp_ptr:
    ld a, (hl)
    xor b
    ld (hl), a
    ret

c3d_bit:
    DEFB 0x80, 0x40, 0x20, 0x10, 0x08, 0x04, 0x02, 0x01

; Hint of c3d_mark_sq, drawn over the pieces: a ring in the square's floor
; colour, then a diamond in the other colour, on the anchor's column. A piece
; on the square in front lifts it above a pawn's head (c3d_hint_y).
c3d_diamond:
    ld a, (c3d_mark_sq)
    ld c, a
    call c3d_hint_x
    ld (c3d_mark_x), a
    call c3d_hint_line
    ld a, c
    rrca
    rrca
    rrca
    xor c
    rrca                            ; CY = dark square
    sbc a, a
    cpl
    ld e, a                         ; E = floor: 0xff light, 0 dark
    ld a, b
    sub 2
    ld d, 1
    call cdi_row
    ld d, 2
    call cdi_row
    ld d, 3
    call cdi_row
    ld d, 2
    call cdi_row
    ld d, 1
    call cdi_row
    sub 4                           ; the line above the centre
    ld b, a
    ld a, e
    cpl
    ld e, a
    ld a, b
    ld d, 1
    call cdi_row
    ld d, 2
    call cdi_row
    ld d, 1
cdi_row:                            ; A = y, D = half width, E = fill; returns A = y + 1
    ld (c3d_y), a
    push de
    call c3d_line_ptr
    pop de
    jr c, cdi_skip
    ld a, (c3d_mark_x)
    sub d
    ld b, a
    ld a, (c3d_mark_x)
    add a, d
    inc a
    ld c, a
    call c3d_fill_span
cdi_skip:
    ld a, (c3d_y)
    inc a
    ret

; C = square -> A = the column of its anchor. Keeps C.
c3d_hint_x:
    ld a, c
    ld hl, c3d_anchor_x
    add a, l
    ld l, a
    jr nc, cdi_x
    inc h
cdi_x:
    ld a, (hl)
    ret

; C = square -> B = the centre line of its hint. Keeps C.
c3d_hint_line:
    ld a, c
    add a, 8
    cp 64
    jr nc, cdi_anchor_line          ; the nearest row has nothing in front
    ld e, a
    ld d, c3d_shown_piece / 256
    ld a, (de)
    call c3d_sprite_entry           ; CY: a piece stands in front
    ld hl, c3d_hint_y
    jr c, cdi_line_table
cdi_anchor_line:
    ld hl, c3d_anchor_y
cdi_line_table:
    ld a, c
    rrca
    rrca
    rrca
    and 7
    add a, l
    ld l, a
    jr nc, cdi_y
    inc h
cdi_y:
    ld b, (hl)
    ret

; (c3d_y) -> (c3d_lp) for that line; C if outside the rect.
c3d_line_ptr:
    ld a, (c3d_ry0)
    ld b, a
    ld a, (c3d_y)
    sub b
    ret c
    ld hl, c3d_lines
    cp (hl)
    ccf
    ret c
    add a, a
    ld e, a
    ld d, 0
    ld hl, c3d_line_tab
    add hl, de
    ld a, (hl)
    ld (c3d_lp), a
    inc hl
    ld a, (hl)
    ld (c3d_lp + 1), a
    or a                            ; NC
    ret

; (c3d_y) on a board line -> HL = its square edges e0..e8.
c3d_bounds_at:
    ld a, (c3d_y)
    sub C3D_BOARD_Y0
    ld e, a
    ld d, 0
    ld hl, c3d_edge_index
    add hl, de
    ld e, (hl)
    ld l, e
    ld h, d
    add hl, hl
    add hl, de                      ; the index holds offset / 3
    ld de, c3d_floor_edges
    add hl, de
    ret

; Draw the visible rows of each coordinate, its 3x5 glyph shifted into the
; two-byte rows of its box. Labels are outside the board and sprites, so the
; same pass can invert their boxes. The render buffer has a margin on either
; side of the rect.
c3d_draw_labels:
    ld c, 0
    ld hl, c3d_label_xy + 1         ; the box tops
    jr cdl_loop
cdl_next:
    pop hl
cdl_skip:
    inc hl
    inc hl
    inc c
    ld a, c
    cp 16
    ret z
cdl_loop:
    ld a, (c3d_ry1)
    sub (hl)
    jr c, cdl_skip                  ; the rect ends above the box
    ld a, (c3d_ry0)
    sub (hl)
    jr c, cdl_rows
    cp C3D_LABEL_ROWS
    jr nc, cdl_skip                 ; the rect starts below the box
cdl_rows:
    push hl
    ld a, c
    call c3d_label_box              ; A = first byte column, B = box top
    ld d, a
    ld a, (c3d_rx1)
    sub d
    jp c, cdl_next
    jp z, cdl_next
    ld a, (c3d_rx0)
    sub d
    jr c, cdl_left
    cp 2                            ; a box occupies at most two bytes
    jp nc, cdl_next
cdl_left:
    ld a, (c3d_ry1)
    sub b
    jp c, cdl_next
    jp z, cdl_next
    cp C3D_LABEL_ROWS
    jr c, cdl_bottom
    ld a, C3D_LABEL_ROWS
cdl_bottom:
    ld e, a                         ; exclusive end row, relative to box top
    ld a, (c3d_ry0)
    sub b
    jr nc, cdl_top
    xor a
cdl_top:
    ld d, a                         ; first visible row
    add a, b
    ld (c3d_y), a                   ; first visible screen line
    ld a, e
    sub d
    jp c, cdl_next
    jp z, cdl_next
    ld b, a                         ; rows to draw
    push bc
    ld a, d
    add a, a
    add a, 0xff & c3d_label_rows2
    dec hl
    ld e, (hl)                      ; box left
    ld l, a
    ld h, c3d_label_rows2 / 256
    push hl                         ; the first visible row of the box
    call c3d_label_shift            ; D, E = the lit box
    ld a, (c3d_cache_coord)
    or a
    jr z, cdl_unlit
    dec a
    ld l, a
    and 7
    cp c
    jr z, cdl_lit
    ld a, l
    rrca
    rrca
    rrca
    and 7
    add a, 8
    cp c
    jr z, cdl_lit
cdl_unlit:
    ld de, 0
cdl_lit:
    ld a, d
    ld (cdl_xor_left + 1), a
    ld a, e
    ld (cdl_xor_right + 1), a
    ; Shift the glyph into the box rows between its blank first and last
    ; rows, which stay zero. Flipped, label L shows the glyph of label L ^ 7.
    ld a, (c3d_flip_now)
    or a
    ld a, c
    jr z, cdl_glyph
    xor 7
cdl_glyph:
    ld e, a
    add a, a
    add a, a
    add a, e                        ; five rows per glyph
    ld e, a
    ld d, 0
    ld hl, c3d_glyphs
    add hl, de
    ex de, hl
    ld hl, c3d_label_rows2 + 2
    ld b, C3D_LABEL_H
cdl_shift:
    ld a, (de)
    inc de
    push de
    call c3d_label_split
    ld (hl), d
    inc l
    ld (hl), e
    inc l
    pop de
    djnz cdl_shift
    call c3d_line_ptr
    ld hl, (c3d_lp)
    ld a, (c3d_mark_col)
    add a, l
    ld l, a
    jr nc, cdl_ptr
    inc h
cdl_ptr:
    ex de, hl
    pop hl
    pop bc
    push bc
    ld a, (c3d_stride)
    dec a                           ; increment past the other byte done below
    ld c, a
cdl_row:
    ld a, (hl)
cdl_xor_left:
    xor 0
    ex de, hl
    or (hl)
    ld (hl), a
    inc hl
    ex de, hl
    inc hl
    ld a, (hl)
cdl_xor_right:
    xor 0
    ex de, hl
    or (hl)
    ld (hl), a
    ld a, l
    add a, c
    ld l, a
    jr nc, cdl_row_ptr
    inc h
cdl_row_ptr:
    ex de, hl
    inc hl
    djnz cdl_row
    pop bc
    jp cdl_next

INCLUDE "asm/ula3d/expand_pieces.inc"

c3d_code_end:

INCLUDE "ula3d_data.asm"
ASSERT C3D_VIEW_ROWS * 8 % C3D_BAND_LINES == 0  ; cp_band ends exactly on the last line

c3d_data_end:

; State. Everything below is zero in the image.
c3d_req: DEFS 1
c3d_flip_now: DEFS 1
c3d_attr_force: DEFS 1
c3d_rx0: DEFS 1                     ; rects are copied here as 4 bytes
c3d_rx1: DEFS 1
c3d_ry0: DEFS 1
c3d_ry1: DEFS 1
c3d_rx0x8: DEFS 1
c3d_rx1x8: DEFS 1
c3d_rw: DEFS 1
c3d_stride: DEFS 1
c3d_lines: DEFS 1
c3d_y: DEFS 1
c3d_lp: DEFS 2
c3d_bl_x: DEFS 1
c3d_bl_col: DEFS 1
; Reuse the unused tails after shown state and the 129-byte presentation cache.
c3d_dirty_list EQU C3D_ORG + 0x1ece
c3d_line_tab EQU C3D_ORG + 0x1f81
ASSERT c3d_dirty_list + 4 * C3D_MAX_DIRTY <= c3d_cache_piece
ASSERT c3d_line_tab + 2 * C3D_MAX_RECT_LINES <= C3D_ORG + C3D_SIZE
; A label box's rows for c3d_draw_labels, after the line table: seven rows of
; one byte (unused), then seven of two. Only the glyph rows are ever written,
; so the first and last row keep the image's zeros.
c3d_label_rows EQU c3d_line_tab + 2 * C3D_MAX_RECT_LINES
c3d_label_rows2 EQU c3d_label_rows + C3D_LABEL_ROWS
ASSERT C3D_LABEL_ROWS = C3D_LABEL_H + 2
ASSERT (c3d_label_rows & 0xff) + 3 * C3D_LABEL_ROWS <= 0x100
ASSERT c3d_label_rows + 3 * C3D_LABEL_ROWS <= C3D_ORG + C3D_SIZE
c3d_buffer: DEFS C3D_BUFFER_BYTES
c3d_planes_ready: DEFS 1
c3d_planes: DEFS C3D_COLOUR_BYTES
c3d_state_end:
; The image is padded with zeros to C3D_SIZE by tools/gen_ula_3d_kernel.py,
; which also checks that c3d_state_end stays below c3d_shown_piece.
ASSERT (c3d_shown_piece & 0xff) = 0
ASSERT (c3d_shown_flag & 0xff) = 0x40
ASSERT (c3d_cache_piece & 0xff) = 0
