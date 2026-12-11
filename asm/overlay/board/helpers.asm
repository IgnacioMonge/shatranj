SECTION code_user

PUBLIC _rules_piece_from_char

_rules_piece_from_char:
    ; piece@sp+2. Preserves BC and DE: board_apply_put keeps them live.
    ld hl, 2
    add hl, sp
    ld a, (hl)
    push bc
    ld hl, rpfc_pieces
    ld bc, 12
    cpir
    ld a, c                     ; C = 11 - index
    pop bc
    ld l, 0
    ret nz                      ; not a piece
    sub 6                       ; black: C - 6 = -1..-6
    ccf
    adc a, 0                    ; white: C - 5 = 1..6
    ld l, a
    ret
rpfc_pieces:
    DEFM "KQRBNPpnbrqk"
