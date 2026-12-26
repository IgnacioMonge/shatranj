; Setup row walk shared by SETUP and MENU_CONFIG: screen order, focusable
; rows and mask bits (ROW_* from asm/app/setup_rows_layout.inc). Classic
; keeps one resident copy (asm/spectrum/screen.asm), which leaves both
; overlays room for VIEW; the other targets assemble it into each overlay.

; A = 0 previous / 1 next. Returns the adjacent visible row, or the cursor.
setup_row_step:
    ld d, a
    ld a, (_setup_cursor)
setup_row_step_loop:
    call setup_row_order_step
    jr c, setup_row_step_restore
    call setup_row_visible
    ld a, e
    ret nz
    jr setup_row_step_loop
setup_row_step_restore:
    ld a, (_setup_cursor)
    ret

; A = row, D = 0 previous / 1 next. Returns A = neighbouring row in screen
; order; CF set past either end. Keeps D, E and HL.
setup_row_order_step:
    push hl
    ld hl, setup_row_order + 1
    ld bc, SETUP_ROW_ORDER_ROWS
    cpir
    bit 0, d
    jr nz, setup_row_order_at
    dec hl
    dec hl
setup_row_order_at:
    ld a, (hl)
    pop hl
    cp 0xff
    ccf
    ret

; Screen order between 0xff ends: NAME sits between TIME and NOTAT; COLOR
; follows NOTAT on its line, SOUND follows VIEW on the line below.
setup_row_order:
    DEFB 0xff, ROW_GAME, ROW_LINK1, ROW_LINK2, ROW_LINK2 + 1, ROW_LEVEL, ROW_TIME
    DEFB ROW_NAME, ROW_NOTATION, ROW_COLOR
IFDEF NETCHESSZX_BOARD_3D
    DEFB ROW_VIEW
ENDIF
    DEFB ROW_AUDIO, ROW_BOARD, ROW_SET, ROW_HINTS, ROW_ACTION, 0xff
SETUP_ROW_ORDER_ROWS EQU $ - setup_row_order - 2

; A = row. Returns E = row, NZ when the row takes focus.
setup_row_visible:
    ld e, a
IFDEF NETCHESSZX_SPECTRANEXT
    ; MATCH has one endpoint row: CODE (row 2) takes focus in both roles;
    ; PORT (row 3) stays hidden.
    sub ROW_LINK2
    cp 2
    jr nc, setup_row_va_not_match
    ld a, (_setup_choice + 1)
    or a
    jr nz, setup_row_va_not_match
    ld a, (LINK_MATCH)
    or a
    jr z, setup_row_va_not_match
    ld a, e
    cp 3
    jr z, setup_row_false
    jr setup_row_shown
setup_row_va_not_match:
    ld a, e
ENDIF
; A = E = row. Row 3 is DIRECT's PORT or MQTT's broker, beside the endpoint.
setup_row_va_mask:
    cp ROW_LINK2
    jr nz, setup_row_va_audio
    ld a, (_setup_choice + 1)
    or a
    jr nz, setup_row_va_bit_restore
    ld a, (_setup_choice)
    or a
    jr z, setup_row_false
setup_row_va_bit_restore:
    ld a, e
; GAME: REVIEW shows SOUND read-only OFF, like CREATE+DIRECT's static IP.
setup_row_va_audio:
    cp ROW_AUDIO
    jr nz, setup_row_shown
    ld hl, _setup_defined_mask + 1
    bit 4, (hl)
    jr nz, setup_row_false
; A = row. NZ when its bit is in the visible mask.
setup_row_shown:
    call setup_row_bit_bc
    ld hl, (_setup_visible_mask)
; HL = mask. NZ when it has a bit of BC.
setup_row_mask_has_bc:
    ld a, l
    and c
    ret nz
    ld a, h
    and b
    ret
setup_row_false:
    xor a
    ret

; A = row. Returns BC = its mask bit. VIEW and SOUND share NOTAT's: their
; line reprints with NOTAT's (MENU_CONFIG's mc_pair) and JOIN keeps them.
setup_row_bit_bc:
IFDEF NETCHESSZX_BOARD_3D
    cp ROW_VIEW
    jr z, setup_row_bit_notation
ENDIF
    cp ROW_AUDIO
    jr nz, setup_row_bit_setup
setup_row_bit_notation:
    ld a, ROW_NOTATION
setup_row_bit_setup:
    ld bc, 1
    or a
    ret z
setup_row_bit_shift:
    sla c
    rl b
    dec a
    jr nz, setup_row_bit_shift
    ret
