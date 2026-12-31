
; Orden 2: olvidar la ultima jugada del motor (la partida retrocede una decision).
; Orden 3: partida nueva. El motor no distingue por si mismo deshacer de repetir.
cx_history:
    ld de,cx_ring
    ld b,6*RINGN
    jr nz,cx_forget               ; Z viene de CP 2 en cpu_start
    ld hl,cx_ring+6
    ld bc,6*RINGN-6
    ldir
    ld b,6
cx_forget:
    xor a
cx_wipe:
    ld (de),a
    inc de
    djnz cx_wipe
    ret
