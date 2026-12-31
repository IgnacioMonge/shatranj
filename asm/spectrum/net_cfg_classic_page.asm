; Classic divMMC bank 13 CX1.2 7-slot selector, phase clock and per-phase parameter
; patcher (0x3E00..0x3FFF, 512 B). Loaded once from SHATRANJ.DAT at classic_net_cfg_dat
; (+0xA800) during _computer_load, before CX5 HIGH is loaded at 0x9000. Placed above
; 0x3D00..0x3DFF (divMMC auto-map trap and esxDOS NMI bank shadow).
INCLUDE "cx5_classic.inc"
INCLUDE "asm/esxdos/classic_dat.inc"

classic_level_frames EQU classic_think_vars - 11
classic_tt_scratch   EQU 0xeb00

ASSERT classic_net_cfg >= 0x3e00
ASSERT classic_net_cfg + classic_net_cfg_size <= 0x4000

ORG classic_net_cfg

; Fixed entry table in Bank 13:
;   +0 (0x3E00): net_cfg_apply  (C = slot 0..6, >=7 fallback; DI on entry; unmaps divMMC)
;   +3 (0x3E03): net_match7     (HL = 64 ASCII cells -> B = slot 0..6; preserves DE, IX, IY)
net_cfg_entry:
    jp net_cfg_apply
ASSERT ($ - net_cfg_entry) = 3

net_match7:
    ld bc, 0x4080                       ; B = 64, C bit7 = no_queens (1), bits0..6 = count
nm7_loop:
    ld a, (hl)
    inc hl
    cp 0x41                             ; pieces >= 'A'; empty '.' = 0x2E
    jr c, nm7_empty
    inc c
    or 0x20
    cp 'q'
    jr nz, nm7_empty
    res 7, c                            ; queen present -> no_queens = 0
nm7_empty:
    djnz nm7_loop
    sla c                               ; CF = no_queens, C = count * 2 (0..128)
    rl b                                ; B = no_queens (0 or 1); B was 0 after djnz
    ld a, c                             ; A = count * 2
    cp 16                               ; count < 8? (no net: slot 6)
    jr nc, nm7_ge8
    ld b, 6
    ret
nm7_ge8:
    cp 34                               ; count <= 16?
    ret c                               ; -> 0 (queen) / 1 (no queens)
    inc b
    inc b
    cp 50                               ; count <= 24?
    ret c                               ; -> 2 (queen) / 3 (no queens)
    ld b, 4                             ; 25..28 -> 4
    cp 58                               ; count <= 28?
    ret c                               ; -> 4
    inc b                               ; >= 29 -> 5
    ret

; In: C = slot (0..5 = active net, 6 = <8 pieces without net, >=7 = fallback 510 + defaults).
; Runs under DI with Bank 13 mapped. Patches classic_level_frames, 14 MAIN sites,
; and (via a 24-byte stub copied to idle TT scratch 0xEB00) 4 Bank-14 sites, then
; unmaps divMMC (CONMEM = 0) and returns directly to computer_bridge.asm.
; Preserves IX, IY.
net_cfg_apply:
    ld a, c
    cp 7
    jr c, nca_ok
    ld a, 7                             ; fallback: clock row 7 (510), param row 7 (defaults)
nca_ok:
    push af                             ; save clamped slot index (0..7)
    ; 1) Copy 10-byte LEVEL 5..9 clock row to classic_level_frames (0xB5CD).
    add a, a                            ; *2
    ld e, a
    add a, a                            ; *4
    add a, a                            ; *8
    add a, e                            ; *10 (0..70)
    ld e, a
    ld d, 0
    ld hl, net_cfg_clock_tbl
    add hl, de
    ld de, classic_level_frames
    ld bc, 10
    ldir
    ; 2) Copy Bank-14 mirror stub into idle TT scratch (0xEB00, free after _computer_cancel).
    ld hl, nca_b14_stub
    ld de, classic_tt_scratch
    ld bc, nca_b14_stub_end - nca_b14_stub
    ldir
    ; 3) Patch all 14 MAIN sites (0x9000..0xB1FF) and stage the 4 Bank-14 bytes in B, C, D, E.
    pop af                              ; A = 0..7
    add a, a                            ; *2
    add a, a                            ; *4
    add a, a                            ; *8
    add a, a                            ; *16 (0..112)
    ld e, a
    ld d, 0
    ld hl, net_cfg_param_tbl
    add hl, de
    ld a, (hl)                          ; col 0: P_STREAK
    inc hl
    ld (0xa3bc), a
    ld a, (hl)                          ; col 1: P_DROP
    inc hl
    ld (0xa38f), a
    ld a, (hl)                          ; col 2: P_LMRRATE
    inc hl
    ld b, a                             ; B -> Bank 14 (0x296E)
    ld (0x979b), a
    ld a, (hl)                          ; col 3: P_LMP1
    inc hl
    ld (0x94cf), a
    ld (0x97a3), a
    ld a, (hl)                          ; col 4: P_LMPRATE
    inc hl
    ld (0x9664), a
    ld a, (hl)                          ; col 5: P_RAZOR
    inc hl
    ld (0x9419), a
    ld a, (hl)                          ; col 6: FUT1
    inc hl
    ld (0x9883), a
    ld a, (hl)                          ; col 7: FUT2
    inc hl
    ld (0x9884), a
    ld a, (hl)                          ; col 8: FUT3
    inc hl
    ld (0x9885), a
    ld a, (hl)                          ; col 9: P_NNC_HI
    inc hl
    ld (0xa49d), a
    ld a, (hl)                          ; col 10: 256 - P_NNC_LO
    inc hl
    ld (0xa4be), a
    ld a, (hl)                          ; col 11: P_STAT1
    inc hl
    ld (0x9558), a
    ld a, (hl)                          ; col 12: P_STAT2
    inc hl
    ld (0x955d), a
    ld a, (hl)                          ; col 13: P_LMRFROM
    inc hl
    ld c, a                             ; C -> Bank 14 (0x2967)
    dec a
    ld (0x9793), a                      ; MAIN uses P_LMRFROM - 1
    ld a, (hl)                          ; col 14: P_LMP2 - 1
    inc hl
    ld (0x966e), a
    ld a, (hl)                          ; col 15: P_ASP
    ld e, a
    neg
    ld d, a                             ; D -> Bank 14 (0x3060) = -P_ASP
    ld a, e
    add a, a
    ld e, a                             ; E -> Bank 14 (0x3067) = 2 * P_ASP
    jp classic_tt_scratch

; Copied to 0xEB00 (TT scratch) and executed under DI: patches Bank 14, unmaps divMMC, returns.
nca_b14_stub:
    ld a, 0x8e                          ; CONMEM | 14 (CX5 low)
    out (0xe3), a
    ld a, b
    ld (0x296e), a                      ; P_LMRRATE
    ld a, c
    ld (0x2967), a                      ; P_LMRFROM
    ld a, d
    ld (0x3060), a                      ; -P_ASP
    ld a, e
    ld (0x3067), a                      ; 2 * P_ASP
    xor a
    out (0xe3), a                       ; CONMEM = 0
    ret
nca_b14_stub_end:

; Classic CX1.2 LEVEL 5..9 7-slot phase clocks (frames at 50 Hz, scaled round(L9 * f / 511)):
;   slot 0 = 8..16 +Q   (400)
;   slot 1 = 8..16 noQ  (510)
;   slot 2 = 17..24 +Q  (750)
;   slot 3 = 17..24 noQ (735)
;   slot 4 = 25..28     (640)
;   slot 5 = 29..32     (490)
;   slot 6 = <8 pieces  (325, no net)
;   row 7  = fallback   (510 nominal, nets absent/error)
net_cfg_clock_tbl:
    DEFW 75, 113, 169, 254, 400
    DEFW 96, 144, 216, 323, 510
    DEFW 141, 211, 317, 476, 750
    DEFW 138, 207, 311, 466, 735
    DEFW 120, 180, 271, 406, 640
    DEFW 92, 138, 207, 311, 490
    DEFW 61, 92, 137, 206, 325
    DEFW 96, 144, 216, 324, 510

; Per-slot CX1.2 search constants (CLASSIC_NET_CX12_PARAMS in cx-engine/tools/build_engine.py):
;   P_STREAK, P_DROP, P_LMRRATE, P_LMP1, P_LMPRATE, P_RAZOR, FUT1, FUT2, FUT3,
;   P_NNC_HI, (256 - P_NNC_LO), P_STAT1, P_STAT2, P_LMRFROM, (P_LMP2 - 1), P_ASP.
;   row 7 = computer.bin defaults (used when nets are absent or on read error).
net_cfg_param_tbl:
    DEFB 4, 9, 126, 17, 162, 20, 37, 32,  9, 46, 192, 6, 18,  8, 16, 5  ; slot 0 (8..16 +Q)
    DEFB 4, 9, 129, 14, 156, 14, 35, 30,  9, 53, 187, 5, 17,  8, 16, 5  ; slot 1 (8..16 noQ)
    DEFB 4, 9, 119, 18, 157, 18, 42, 31,  9, 56, 189, 6, 18,  8, 16, 5  ; slot 2 (17..24 +Q)
    DEFB 4, 9, 121, 15, 159, 17, 38, 32,  9, 48, 207, 5, 17,  8, 16, 5  ; slot 3 (17..24 noQ)
    DEFB 4, 9, 123, 17, 160, 15, 36, 29, 10, 53, 194, 6, 13, 11, 14, 6  ; slot 4 (25..28)
    DEFB 4, 9, 127, 18, 155, 16, 31, 25, 10, 66, 199, 6, 13, 11, 14, 6  ; slot 5 (29..32)
    DEFB 4, 9, 126, 16, 159, 17, 38, 32,  8, 55, 199, 7, 19,  8, 18, 5  ; slot 6 (<8 pieces)
    DEFB 5, 11, 126, 16, 159, 17, 38, 32, 9, 55, 199, 6, 18,  9, 17, 6  ; row 7: defaults

net_cfg_end:
ASSERT (net_cfg_end - net_cfg_entry) <= classic_net_cfg_size
DEFS classic_net_cfg_size - (net_cfg_end - net_cfg_entry)
ASSERT ($ - net_cfg_entry) = classic_net_cfg_size
