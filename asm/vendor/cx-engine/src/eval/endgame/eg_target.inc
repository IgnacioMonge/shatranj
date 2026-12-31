; A = casilla objetivo. Alfil sin valor; los dos reyes y el peon de torre valen 100 menos 8 por paso hasta ella.
eg_goal:
    ld (eg_to+1),a
    ld a,c
    rrca
    rrca
    rrca
    and 2
    ld c,a
    ld a,2
    call ev_table
    ld b,64
    xor a
eg_zero:
    ld (de),a
    inc e
    djnz eg_zero
    call eg_table                 ; peon
    ld a,5
    call eg_table                 ; rey fuerte
    ld hl,eg_to+1
    ld a,(hl)
    xor 0x70
    ld (hl),a
    ld a,c
    xor 2
    ld c,a
    ld a,5
    call eg_table                 ; rey solo
    jp eg_none

; DE = nota para el bando fuerte. Guarda la del hijo y sigue en ct_window.
eg_note:
    ld a,(ix+S_COLOR)
eg_side:
    xor 0
    ld a,d
    cpl
    jr z,eg_store
    ld a,e
    cpl
    ld e,a
    ld a,d
eg_store:
    ld (ix+FRAME+S_VALUE+1),a
    jp ct_low
