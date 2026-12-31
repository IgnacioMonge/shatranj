; SpectraNext THINK + CX1.2 runtime services in borrowed cartridge Page 4 at 0x1000..0x1fff.
; Executed via computer_gate (Page 0 at 0x2000, Page 4 at 0x1000, DI, IM 1, IX/IY saved).
; CX5 engine entries switch to Page 1 (0x1000) and IM 2 (I = spxn_vectors, vectors at
; 0xAB00 -> 0x6E6E main RAM) via resident unpaged spxn_call / spxn_resume.
INCLUDE "asm/spectrum/computer_spxn_stage.inc"
INCLUDE "cx5_spxn.inc"
INCLUDE "spxn_think_defs.asm"

NETCHESSZX_CHESS_BOARD EQU 0x5f60
spxn_isr_plain   EQU computer_stage + computer_isr_plain_at
spxn_reserve_dyn EQU computer_stage + computer_reserve_dyn_at

ASSERT computer_think_vars = spxn_think_vars
think_vector    EQU spxn_think_vars
think_game_sp   EQU think_vector + 2
think_engine_sp EQU think_game_sp + 2
think_regs      EQU think_engine_sp + 2
think_regs_end  EQU think_regs + 20
think_stack     EQU think_regs_end
think_stack_end EQU think_stack + 12
ASSERT think_stack_end = spxn_win_a
ASSERT spxn_eng_p1 = spxn_eng_p0 + 1
ASSERT spxn_win_b = spxn_win_a + 1

; Mutable THINK/book/clock state lives inside idle _mqtt_stream during GAME: CPU
; (0x650F..0x6573, strictly < NETCHESSZX_LOWRAM_PLAYER_NAME_LINE_ADDR = 0x65D9).
; Only Page 4 touches these addresses, and load() initializes book + clock before use.
think_ring  EQU computer_dyn_pages + 3
book_valid  EQU think_ring + COMPUTER_RING_LEN
book_tag    EQU book_valid + 1
spxn_cur_l9 EQU book_tag + 3            ; LEVEL 9 frames / 5 (65..150)
ASSERT spxn_cur_l9 + 1 <= 0x65d9

; Prove patch-site page ownership at assembly time (Page 1 needs +0x1000 via PUSHPAGEB).
ASSERT spxn_patch_asp_lo >= 0x1000 && spxn_patch_asp_hi < 0x2000
ASSERT spxn_patch_lmrrate_lo >= 0x2000 && spxn_patch_lmrfrom_lo >= 0x2000
ASSERT spxn_patch_streak >= 0x9000 && spxn_patch_drop >= 0x9000
ASSERT spxn_patch_lmrrate_hi >= 0x9000 && spxn_patch_lmp1_a >= 0x9000
ASSERT spxn_patch_lmp1_b >= 0x9000 && spxn_patch_lmprate >= 0x9000
ASSERT spxn_patch_razor >= 0x9000 && spxn_patch_fut1 >= 0x9000
ASSERT spxn_patch_fut2 = spxn_patch_fut1 + 1 && spxn_patch_fut3 = spxn_patch_fut1 + 2
ASSERT spxn_patch_nnc_hi >= 0x9000 && spxn_patch_nnc_lo >= 0x9000
ASSERT spxn_patch_stat1 >= 0x9000 && spxn_patch_stat2 >= 0x9000
ASSERT spxn_patch_lmrfrom_hi >= 0x9000 && spxn_patch_lmp2 >= 0x9000

ORG 0x1000

think_entry:
    jp load                             ; +0  spxn_think_load (E = ovl_spxn_page_total -> L = 1)
    jp search                           ; +3  spxn_think_search
    jp slice                            ; +6  spxn_think_slice
    jp turn_guarded                     ; +9  spxn_think_turn
    jp reply_guarded                    ; +12 spxn_think_reply
    jp cancel                           ; +15 spxn_think_cancel
    jp warm                             ; +18 spxn_think_warm
    jp net_prep_svc                     ; +21 spxn_think_prep (DE=snap -> L=0..5 reload or 0xFF ok)
    jp net_post_svc                     ; +24 spxn_think_post (D=slot, E=0 ok / !=0 err)

load:
    push de                             ; save E = ovl_spxn_page_total
    call load_head
    jr nz, load_bad_pop
    ; Stage relac.inc from Engine Page 1 (0x2000) to non-borrowed relac page tail
    ; before cpu_start clears WORK/ARENA, and initialize engine/net page shadows.
    ld hl, (_spxn_overlay_page_table)   ; L = P0, H = P1
    ld (spxn_eng_p0), hl
    ld a, h
    ld (spxn_relac_p1), a
    call spxn_reset_win                 ; HL = (P1, P0)
    ld (spxn_net_pages), hl             ; default bank 0 = Engine (P1, P0): 0x2892 != "S8"
    ld a, l
    ld hl, 0x2000
    ld de, 0xe500
    call relac_copy
    ld a, (spxn_relac_page_slot)
    ld (spxn_relac_page), a
    ld hl, 0xe500
    ld de, 0x1000 + spxn_relac_at
    call relac_copy
    call load_reset
    ; CX5 binary starts with row-7 defaults; set fallback clock and phase.
    ld a, 102                           ; row-7 fallback L9 = 510 frames
    ld (spxn_cur_l9), a
    ld a, 0xfe                          ; default: latched CX1.0 fallback
    ld (computer_net_phase), a
    pop de
    ld a, (spxn_net_avail)
    or a
    jr z, load_ok
    call spxn_reserve_dyn               ; E = ovl_spxn_page_total -> 3 unique dyn pages
    jr c, load_dyn_fail
    ; Populate spxn_net_pages[2..8] = [dyn2, P5, P6, P7, P8, P10, P9].
    ld a, (computer_dyn_pages + 2)
    ld (spxn_net_pages + 2), a
    ld hl, _spxn_overlay_page_table + 5
    ld de, spxn_net_pages + 3
    ld bc, 4
    ldir
    ld a, (hl)                          ; P9
    inc hl                              ; -> P10
    ldi                                 ; [7] = P10
    ld (de), a                          ; [8] = P9
    ld a, 0xff                          ; CX1.2 ready (lazy net/OVL borrow on first search)
    ld (computer_net_phase), a
    jr load_ok
load_dyn_fail:
    xor a
    ld (spxn_net_avail), a
load_ok:
    ld l, 1
    ret
load_bad_pop:
    pop de
    ret

relac_copy:
    call 0x3e87                         ; PUSHPAGEB(A)
    ld bc, spxn_relac_size
    ldir
    call 0x3e8a                         ; POPPAGEB -> Engine Page 0 (never JP!)
    ret

warm:
    call load_head
    ret nz
    call load_reset
    jr load_ok

load_reset:
    ld a, 3
    ld (0x2008), a
    call spxn_call
    xor a
    ld (0x2008), a
    jp book_init

load_head:
    ld hl, (0x2003)
    ld de, 0x4543                       ; "CE", interface version 2
    or a
    sbc hl, de
    ld l, 0
    ret nz
    ld a, (0x2005)
    cp 2
    ret nz
    ld hl, spxn_isr_plain
    ld (think_vector), hl
    xor a
    ret

; Load HL = (eng_p1, eng_p0) so L = eng_p1, H = eng_p0.
load_eng_pair:
    ld hl, (spxn_eng_p0)
    ld a, h
    ld h, l
    ld l, a
    ret

spxn_reset_win:
    call load_eng_pair
    ld (spxn_win_a), hl
    ret

turn_guarded:
    call spxn_reset_win
    jp turn

reply_guarded:
    call spxn_reset_win
    ld a, (computer_net_phase)
    cp 0xfe
    jr z, reply_ok                      ; CX1.0 fallback: tables-only ponder always safe
    ld hl, NETCHESSZX_CHESS_BOARD
    call net_match7                     ; B = want_slot (0..6)
    ld a, (computer_net_phase)
    cp b
    ret nz                              ; predicted reply changes phase or net evicted
    cp 6
    jr z, reply_ok                      ; slot 6 (<8 pieces): no net/cache touched
    ld a, (computer_ovl_borrowed)
    cp 0x3f                             ; all 6 pages P5..P10 (incl. P9 cache) must be owned
    ret nz
    call restore_bank0_pages            ; recover dyn0/dyn1 if a failed P9 restore disarmed bank 0
reply_ok:
    jp reply

defc THINK_SPXN = 1
INCLUDE "asm/spectrum/think_core.inc"

finish:
    ld hl, spxn_isr_plain
    jp spxn_resume

INCLUDE "asm/spectrum/think_ring.inc"
INCLUDE "asm/spectrum/computer_level.inc"
INCLUDE "asm/spectrum/computer_book.inc"

BOOK_DATA:
    INCBIN "opening_book.bin"

; Restore spxn_net_pages[0..1] = (dyn0, dyn1).
restore_bank0_pages:
    ld hl, (computer_dyn_pages)
    ld (spxn_net_pages), hl
    ret

; Prepare CX1.2 net/clocks/params before search (single gate call for hot path).
; In: DE = 67-byte board snapshot.
; Out: L = 0xFF if ready for search (no XFS I/O needed), or L = 0..5 if resident
;      must stream net L via computer_net_load (THINK already cancelled).
net_prep_svc:
    ld a, (computer_net_phase)
    cp 0xfe
    jr z, np_ready                      ; latched CX1.0 fallback (load/net_post configured)
    ex de, hl
    call net_match7                     ; B = want_slot (0..6)
    ld a, b
    cp 6
    jr z, np_slot6
    ; want_slot is 0..5. Check if already loaded and P5..P8,P10 (0x2F) intact.
    ld a, (computer_net_phase)
    cp b
    jr nz, np_reload
    ld a, (computer_ovl_borrowed)
    and 0x2f
    cp 0x2f
    jr nz, np_reload
    push bc
    call restore_bank0_pages
    call net_check_internal             ; L = 1 iff 4 banks hold "S8" + 5..8
    pop bc
    dec l
    jr nz, np_reload
    ; Net weights intact! Check if P9 (4 KiB cache, bit 4) was evicted by INFO/ABOUT.
    ld hl, computer_ovl_borrowed
    bit 4, (hl)
    jr nz, np_ready                     ; all intact -> keep THINK hit, 0 XFS I/O!
    set 4, (hl)
    ld e, b
    ld d, 1                             ; clear P9 cache stamp (0x2DF8)
    call net_cfg_internal
    jr np_ready
np_slot6:
    ld a, (computer_net_phase)
    cp 6
    jr z, np_ready
    call cancel
    ld de, 0x0006
    ld a, e
    ld (computer_net_phase), a
    call net_cfg_internal
np_ready:
    ld l, 0xff
    ret
np_reload:
    push bc
    call cancel                         ; stop THINK and free TT (0xE500..0xF4FF)
    call restore_bank0_pages
    pop bc
    ld l, b                             ; L = 0..5: tell resident to stream net L
    ret

; Finalize after resident computer_net_load.
; In: D = want_slot (0..5), E = 0 on load ok, != 0 on XFS read error.
net_post_svc:
    ld a, e
    or a
    jr nz, npo_fail
    push de
    call net_check_internal
    pop de
    dec l
    jr nz, npo_fail
    ld hl, computer_ovl_borrowed
    set 4, (hl)                         ; claim P9 for 4 KiB cache
    ld a, d
    ld e, a
    ld d, 1                             ; clear P9 cache stamp + apply clocks & 20 sites
npo_cfg:
    ld (computer_net_phase), a
    jp net_cfg_internal
npo_fail:
    xor a
    ld (spxn_net_avail), a              ; reflect fallback in CORE/status
    ld d, a
    ld a, 0xfe
    ld e, a                             ; E >= 7 -> row-7 fallback + Engine P1/P0 bank 0
    jr npo_cfg

; In: HL = 64 ASCII board cells (snapshot or NETCHESSZX_CHESS_BOARD).
; Out: B = want_slot (0..5 = nets 0..5 for >=8 pieces, 6 = <8 pieces without net).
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

; In: E = slot (0..5 = active net, 6 = <8 pieces, >=7 = fallback),
;     D = 1 to also clear 4 KiB cache stamp (0x2DF8) in spxn_net_pages[8], else 0.
; Updates spxn_cur_l9 and patches all 20 SPSA sites (16 MAIN, 2 Page 0, 2 Page 1).
net_cfg_internal:
    dec d
    jr nz, nca_no_cache_clr
    ld a, (spxn_net_pages + 8)
    call 0x3e87                         ; PUSHPAGEB(P9 cache page)
    xor a
    ld (0x2df8), a                      ; force nnc_root wipe of 4 KiB cache
    call 0x3e8a                         ; POPPAGEB -> Engine Page 0
nca_no_cache_clr:
    ld a, e
    cp 7
    jr c, nca_active
    call load_eng_pair
    ld (spxn_net_pages), hl             ; fallback: bank 0 = Engine P1/P0 (0x2892 != "S8")
    ld hl, 0x0b05                       ; L = P_STREAK (5), H = P_DROP (11)
    ld a, 7
    jr nca_streak
nca_active:
    ld hl, 0x0904                       ; L = P_STREAK (4), H = P_DROP (9)
nca_streak:
    ld e, a                             ; E = clamped slot (0..7)
    ld a, l
    ld (spxn_patch_streak), a
    ld a, h
    ld (spxn_patch_drop), a
    ; Row offset = slot * 15 into net_cfg_param_tbl (0..105).
    ld a, e
    add a, a                            ; *2
    add a, a                            ; *4
    add a, a                            ; *8
    add a, a                            ; *16
    sub e                               ; *15
    ld e, a
    ld d, 0
    ld hl, net_cfg_param_tbl
    add hl, de
    ex de, hl                           ; DE = 15-byte row
    ; Cols 0..10: 11 single-target destinations via 0x0000-terminated table.
    ld hl, net_cfg_dests
nca_lp:
    ld c, (hl)
    inc hl
    ld b, (hl)
    inc hl
    ld a, b
    or a
    jr z, nca_lp_done
    ld a, (de)
    inc de
    ld (bc), a
    jr nca_lp
nca_lp_done:
    ; Col 11: P_LMRRATE (Page 0 + MAIN)
    ld a, (de)
    inc de
    ld (spxn_patch_lmrrate_lo), a
    ld (spxn_patch_lmrrate_hi), a
    ; Col 12: P_LMP1 (MAIN x2)
    ld a, (de)
    inc de
    ld (spxn_patch_lmp1_a), a
    ld (spxn_patch_lmp1_b), a
    ; Col 13: P_LMRFROM (Page 0 + MAIN-1)
    ld a, (de)
    inc de
    ld (spxn_patch_lmrfrom_lo), a
    dec a
    ld (spxn_patch_lmrfrom_hi), a
    ; Col 14: P_ASP (Page 1 via PUSHPAGEB)
    ld a, (de)
    ld e, a
    neg
    ld d, a                             ; D = -P_ASP
    ld a, e
    add a, a
    ld e, a                             ; E = 2 * P_ASP
    ld a, (spxn_eng_p1)
    call 0x3e87                         ; PUSHPAGEB(Engine Page 1 -> 0x2000..0x2FFF)
    ld a, d
    ld (spxn_patch_asp_lo + 0x1000), a
    ld a, e
    ld (spxn_patch_asp_hi + 0x1000), a
    call 0x3e8a                         ; POPPAGEB -> Engine Page 0 (never JP!)
    ret

; Verify all 4 net banks (spxn_net_pages[1,3,5,7]) hold spxn_net_mark ("S8")
; at 0x2892 and bank numbers 5..8 at 0x2DF9. Out: L = 1 ok, L = 0 fail.
net_check_internal:
    ld hl, spxn_net_pages + 1
    ld b, 5
ncs_loop:
    ld a, (hl)
    inc hl
    inc hl
    push hl
    push bc
    call 0x3e87                         ; PUSHPAGEB(odd net page)
    ld hl, (0x2892)
    ld de, spxn_net_mark                ; 0x3853 ("S8")
    or a
    sbc hl, de
    ld a, (0x2df9)
    xor b
    or h
    or l
    ld c, a                             ; C = 0 iff BOTH "S8" and bank id match
    call 0x3e8a                         ; POPPAGEB -> Engine Page 0
    ld a, c
    pop bc
    pop hl
    or a
    jr nz, ncs_fail
    inc b
    ld a, b
    cp 9
    jr nz, ncs_loop
    ld l, 1
    ret
ncs_fail:
    ld l, 0
    ret

net_cfg_dests:
    DEFW spxn_cur_l9
    DEFW spxn_patch_lmprate, spxn_patch_razor
    DEFW spxn_patch_fut1, spxn_patch_fut2, spxn_patch_fut3
    DEFW spxn_patch_nnc_hi, spxn_patch_nnc_lo
    DEFW spxn_patch_stat1, spxn_patch_stat2, spxn_patch_lmp2
    DEFW 0

; 8 rows x 15 B (slots 0..6 + row 7 fallback; P_STREAK/P_DROP set by nca_active/fallback):
;   L9/5, P_LMPRATE, P_RAZOR, FUT1, FUT2, FUT3, P_NNC_HI, (256-P_NNC_LO),
;   P_STAT1, P_STAT2, (P_LMP2-1), P_LMRRATE, P_LMP1, P_LMRFROM, P_ASP.
net_cfg_param_tbl:
    DEFB  80, 162, 20, 37, 32,  9, 46, 192, 6, 18, 16, 126, 17,  8, 5
    DEFB 102, 156, 14, 35, 30,  9, 53, 187, 5, 17, 16, 129, 14,  8, 5
    DEFB 150, 157, 18, 42, 31,  9, 56, 189, 6, 18, 16, 119, 18,  8, 5
    DEFB 147, 159, 17, 38, 32,  9, 48, 207, 5, 17, 16, 121, 15,  8, 5
    DEFB 128, 160, 15, 36, 29, 10, 53, 194, 6, 13, 14, 123, 17, 11, 6
    DEFB  98, 155, 16, 31, 25, 10, 66, 199, 6, 13, 14, 127, 18, 11, 6
    DEFB  65, 159, 17, 38, 32,  8, 55, 199, 7, 19, 18, 126, 16,  8, 5
    DEFB 102, 159, 17, 38, 32,  9, 55, 199, 6, 18, 17, 126, 16,  9, 6

think_spxn_end:
ASSERT (think_spxn_end - think_entry) <= 4096
