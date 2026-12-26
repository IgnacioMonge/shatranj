; The engine is mapped: give it LEVEL's limits. The stored value counts from
; level 5; 10 and up keep the level in the units digit. Levels 0 to 2 read one
; ply, 3 and 4 two and three, with root noise of +-256 down to +-16 (a pawn
; is 41). Levels 5 to 9 use a nominal 96 to 484 frames at 50 Hz.
computer_set_level:
    ld a, (_netchesszx_cpu_level)
    cp 10
    jr c, computer_level_ready
    sub 10
computer_level_ready:
    ld hl, 484
    ld bc, 0x0700                       ; no ply limit, no noise
    cp 5
    jr nc, computer_level_noise         ; levels 0 to 4: A = 5 to 9
    ld e, a                             ; levels 5 to 9: A = 0 to 4
    ld d, c                             ; C = 0
    ld hl, computer_level_halves
    add hl, de
    ld l, (hl)
    ld h, c                             ; C = 0
    add hl, hl
    ld a, (computer_keys)
    inc a
    jr nz, computer_level_store
    ld b, computer_depth                ; THINK uses the depth cap until a hit
computer_level_store:
    ld a, b
    ld (0x2009), a
    ld a, c
    ld (0x2074), a                      ; cpu_noise
    ld (0x2006), hl
    ret
computer_level_noise:
    ld b, a                             ; A = 5..9 -> levels 0..4
    ld a, 14
    sub b
    ld c, a                             ; noise exponent 9 to 5
    ld a, b
    ld b, 1
    sub 8
    jr c, computer_level_store
    add a, 2
    ld b, a
    jr computer_level_store
computer_level_halves:                  ; frames / 2 for levels 5 to 9
    DEFB 48, 72, 108, 162, 242

; On a THINK hit for LEVEL 5-9, arm a 1.75x hard cap from now so stable
; replies stop after 3/16 of LEVEL and unstable ones keep 7/16..7/4.
computer_arm_hit:
    ld a, 0x87                          ; timed LEVEL, deadline already armed
    ld (0x2009), a
    ex de, hl                           ; computer_set_level and limits return the budget in HL
    ld hl, (0x5c78)
    add hl, de
    srl d
    rr e
    add hl, de
    srl d
    rr e
    add hl, de
    ld (computer_until), hl
    ret
