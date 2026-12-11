EXTERN compute_square_bc
EXTERN compute_attr_base
EXTERN set_square_attr_2x2
EXTERN compute_screen_base
EXTERN board_row
EXTERN board_col
EXTERN tmp_attr
IFNDEF NETCHESSZX_NEXT
EXTERN render_square_hint_loaded
ENDIF
INCLUDE "asm/app/board3d_caps.inc"
IFDEF NETCHESSZX_ULA_3D
EXTERN next3d_mode, c3d_change
ENDIF

; HL points at the coordinator-owned row, column, and ink/mode result.
; The ULA 3D kernel reads the hint rows itself: only ask for a redraw.
draw_square_hint:
IFDEF NETCHESSZX_ULA_3D
    ld a, (next3d_mode)
    or a
    jp nz, c3d_change
ENDIF
    ld a, (hl)
    ld (board_row), a
    inc hl
    ld a, (hl)
    ld (board_col), a
    inc hl
    ld a, (hl)
    ld (tmp_attr), a
IFNDEF NETCHESSZX_NEXT
    ; Classic and SpectraNext resident hints draw the same dots.
    jp render_square_hint_loaded
ELSE
    ; Next resident hints drop BRIGHT by mark_mode; keep the Classic look.
    call compute_square_bc
    ld a, b
    call compute_attr_base
    ld a, c
    add a, l
    ld l, a
    ld a, (hl)
    and 0x78
    ld d, a
    ld a, (tmp_attr)
    and 0x07
    or d
    call set_square_attr_2x2

    ld a, (tmp_attr)
    add a, a
    ret c

    ld a, b
    call compute_screen_base
    ld a, 6
    add a, h
    ld h, a
    ld a, c
    add a, l
    ld l, a

    ld de, 0x8001
    call draw_dot_row
    dec l
    inc h
    ld de, 0xc003
    call draw_dot_row

    ld a, b
    inc a
    call compute_screen_base
    ld a, c
    add a, l
    ld l, a

    ld de, 0xc003
    call draw_dot_row
    dec l
    inc h
    ld de, 0x8001
draw_dot_row:
    ld a, (hl)
    or e
    ld (hl), a
    inc l
    ld a, (hl)
    or d
    ld (hl), a
    ret
ENDIF
