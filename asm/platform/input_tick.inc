    call spectrum_input_scan_raw
    ld a, l
    or a
    jr nz, skp_tick_got_key
    ld (key_last), a
    ld (key_repeat_timer), a
    ld (key_suppress), a
    ret

skp_tick_got_key:
    ld b, a
    ld a, (key_suppress)
    or a
    jr z, skp_tick_check_last
    cp b
    ret z
    xor a
    ld (key_suppress), a

skp_tick_check_last:
    ld a, (key_last)
    cp b
    jr z, skp_tick_same_key

    ld a, b
    ld (key_last), a
    call skp_delays
    ld a, (hl)
    ld (key_repeat_timer), a
    ld a, b
    jr skp_latch_event

skp_tick_same_key:                      ; A = B = key
    call skp_delays
    inc hl
    ld a, (hl)
    or a
    ret z                               ; this key does not repeat
    ld c, a
    ld hl, key_repeat_timer
    ld a, (hl)
    or a
    jr z, skp_tick_repeat_fire
    dec (hl)
    ret

skp_tick_repeat_fire:
    ld (hl), c
    ld a, b

skp_latch_event:
    jp spectrum_input_queue_latch

; A = key, kept with BC and DE. HL = its {frames before the first repeat,
; frames between repeats}; a period of 0 means the key does not repeat.
skp_delays:
    ld hl, skp_delay_rows
    cp 8
    jr z, skp_delays_backspace
    cp 33
    ret c
    cp 127
    jr c, skp_delays_text
    cp 0x81
    ret c
    cp 0x8a
    ret nc
    cp 0x83
    jr nc, skp_delays_nav
    inc hl                              ; up and down
    inc hl
skp_delays_text:
    inc hl
    inc hl
skp_delays_backspace:
    inc hl
    inc hl
skp_delays_nav:
    inc hl
    inc hl
    ret
skp_delay_rows:
    DEFB 20, 0                          ; no repeat
    DEFB 15, 2                          ; other navigation
    DEFB 12, 1                          ; backspace
    DEFB 20, 3                          ; text
    DEFB 15, 5                          ; up and down
