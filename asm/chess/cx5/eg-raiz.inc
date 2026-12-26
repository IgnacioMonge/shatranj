; Finales especiales. cpu_start llama aqui con las listas de piezas hechas, en lugar de LD DE,0x8000.
;   alfil y caballo, o dos alfiles, contra rey: ct_window salta a eg_kbn y la futilidad se apaga durante la busqueda;
;   rey solo contra un peon, o contra peones de torre con o sin alfil de la otra casilla: eg_pawns.
; En cualquier otra posicion solo deshace el parche de la busqueda anterior.
eg_root:
    ld hl,0x2f7a                  ; LD A,D / CPL: entrada normal de ct_window
    ld (ct_window),hl
    ld a,0xdd
    ld (ct_window+2),a
    ld a,P_FUT
    ld (cx_futtop+1),a
    ; C = primera ficha del bando fuerte, B = la del rey solo, A = piezas del fuerte.
    ld hl,(cpu_pieces)            ; L blancas, H negras
    ld bc,0x1000
    ld a,l
    dec h
    jr z,eg_bare
    ld b,c
    ld c,16
    ld a,h
    inc a
    dec l
    jr nz,eg_none                 ; los dos bandos tienen piezas
eg_bare:
    ld hl,eg_slot+3
    ld (hl),b
    ld b,a
    xor a
    ld d,a                        ; D = casilla de un peon, 0 si no hay
    dec a
    dec l
    ld (hl),a
    dec l
    ld (hl),a
eg_scan:
    ld h,BH
    ld l,c
    ld l,(hl)
    ld e,l
    ld a,(hl)
    and 7
    dec a
    jr nz,eg_man
    ld a,d
    or a
    jr z,eg_first
    xor e
    and 15
    jr nz,eg_none                 ; peones en columnas distintas
    bit 4,c                       ; de la fila 8 a la 1: el mas avanzado es el primer
    jr z,eg_more                  ; peon blanco o el ultimo negro
eg_first:
    ld d,e
    jr eg_more
eg_man:
    cp 5
    jr nz,eg_keep
    xor a                         ; el rey ocupa el sitio del peon
eg_keep:
    add a,eg_slot & 255
    ld l,a
    ld h,eg_slot / 256
    ld (hl),c
eg_more:
    inc c
    djnz eg_scan
    ld a,d
    or a
    ld a,(cpu_mass)
    jp nz,eg_pawns
    cp 2
    jp z,eg_minors
eg_none:
    ld de,0x8000
    ret
