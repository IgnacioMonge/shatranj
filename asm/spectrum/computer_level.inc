; The engine is mapped: give it LEVEL's limits. The stored value counts from
; level 5; 10 and up keep the level in the units digit. Levels 0 to 2 read one
; ply, 3 and 4 two and three, with root noise of +-256 down to +-16 (a pawn
; is 41). Levels 5 to 9 use a nominal 96 to 484 frames at 50 Hz; on Classic
; with neural nets (CX1.2), the host updates classic_level_frames per slot
; (LEVEL 9: 400/510/750/735/640/490/325 frames for 8..16+Q, 8..16noQ, 17..24+Q,
; 17..24noQ, 25..28, 29..32, <8 pieces, scaled on LEVEL 5..8; 510 fallback).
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
IFDEF THINK_CLASSIC_BOOK
    ld hl, classic_level_frames
    add hl, de
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)
    ex de, hl
ELSE
IFDEF THINK_SPXN
    ; spxn_cur_l9 holds LEVEL 9 frames / 5 (65..150); A = level - 5 (0..4).
    push bc
    ld c, a
    ld a, (spxn_cur_l9)
    ld l, a
    ld h, d                             ; D = 0
    ld e, a
    add hl, hl
    add hl, hl
    add hl, de                          ; HL = exact L9 (325..750)
    ld a, c
    cp 4
    jr z, cl_spxn_done
    ld d, h
    ld e, l
    add hl, hl
    add hl, de                          ; HL = 3 * L9 (975..2250)
    ld de, 8
    add hl, de                          ; < 4096
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl                          ; H = (3 * L9 + 8) >> 4 = exact L5
    ld l, h
    ld h, 0
    or a
    jr z, cl_spxn_done
    ld b, a                             ; 1..3 steps of (HL * 3 + 1) >> 1
cl_spxn_lp:
    ld d, h
    ld e, l
    add hl, hl
    add hl, de
    inc hl
    srl h
    rr l
    djnz cl_spxn_lp
cl_spxn_done:
    pop bc                              ; restore B = 7 (no ply limit), C = 0 (no noise)
ELSE
    ld hl, computer_level_halves
    add hl, de
    ld l, (hl)
    ld h, c                             ; C = 0
    add hl, hl
ENDIF
ENDIF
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
IFNDEF THINK_CLASSIC_BOOK
IFNDEF THINK_SPXN
computer_level_halves:                  ; frames / 2 for levels 5 to 9
    DEFB 48, 72, 108, 162, 242
ENDIF
ENDIF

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
