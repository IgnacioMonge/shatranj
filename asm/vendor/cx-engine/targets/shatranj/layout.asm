; Shatranj physical layout manifest (Reference, Classic, SpectraNext, Next 2 MB).
; Composes the modular src/ layers into the exact original memory islands.
INCLUDE "src/params.inc"
INCLUDE "targets/shatranj/layout_defs.inc"
INCLUDE "targets/shatranj/hal_zx.inc"

INCLUDE "src/api/header_ce02.inc"
INCLUDE "src/api/state_defs.inc"
INCLUDE "src/eval/pst_table.inc"
INCLUDE "src/board/attacks_slider.inc"
INCLUDE "src/search/rep_futile.inc"
INCLUDE "src/api/history.inc"
INCLUDE "src/api/isr_ce02.inc"
IF P_NN32
    INCLUDE "src/accel/next_nnue/nn_p14_macros.inc"
    NN_P14_EMIT_LEAF_CAP_16
    NN_P14_EMIT_STORE_EVAL_16
    ASSERT ($ - cpu_entry) <= 0x346
    defs 0x346 - ($ - cpu_entry)
ELSE
    INCLUDE "src/api/lifecycle.inc"
ENDIF
INCLUDE "src/board/attacks_full.inc"
INCLUDE "src/board/movegen.inc"
INCLUDE "src/board/make_unmake.inc"
INCLUDE "src/board/remember.inc"
IF P_NN32
    NN_P14_EMIT_STORED_16
    ASSERT ($ - cpu_entry) <= 0xb81
    defs 0xb81 - ($ - cpu_entry)
ELSE
    INCLUDE "src/eval/mopup.inc"
ENDIF
INCLUDE "src/board/attacks_jump.inc"
cpu_end:
IF P_PERFT=0
    INCLUDE "src/search/rep_man.inc"
    INCLUDE "src/tt/zobrist_piece.inc"
    INCLUDE "src/search/rep_ring.inc"
    INCLUDE "src/board/evasion_restore.inc"
    INCLUDE "src/board/movegen_knights.inc"
ENDIF
IF P_PERFT=0
    INCLUDE "src/eval/endgame/eg_weights.inc"
    INCLUDE "src/board/validate.inc"
    INCLUDE "src/board/movegen_floor.inc"
IF P_NNC
    INCLUDE "src/accel/classic_nnc/nnc_low.inc"
ENDIF
IF P_NN32
    INCLUDE "src/accel/next_nnue/nn_zk2_hot.inc"
ENDIF
ELSE
    defs 0xd00-($-cpu_entry)
    defs 257,0x21
ENDIF
IF NNC_CACHE != 1
    defs 0xe01-($-cpu_entry)
ENDIF
INCLUDE "src/board/coords.inc"
INCLUDE "src/search/reward.inc"
INCLUDE "src/board/rights.inc"
INCLUDE "src/board/attacks_check.inc"
INCLUDE "src/search/delta.inc"
cpu_more:
    INCLUDE "src/search/rep_test.inc"
    INCLUDE "src/tt/zobrist_child.inc"
    INCLUDE "src/board/evasion_legacy.inc"
IF P_NNC && (NNC_BASE == 0x20)
nt_add:
    push hl
    ld l,a
    ld h,nnc_par / 256
    ld a,(hl)
    ld h,a
    add a,e
    jp pe,nt_full
    ld e,a
nt_full:
    inc h
    dec h
    pop hl
    ret
ENDIF
    defs 0x1000-($-cpu_entry)
    PHASE EXT
    INCLUDE "src/eval/pst_unpack.inc"
IF P_NN32
    INCLUDE "src/board/attacks_ray.inc"
    INCLUDE "src/board/evasion_filter.inc"
    INCLUDE "src/search/raise.inc"
    INCLUDE "targets/shatranj/nmi_sample.inc"
    INCLUDE "src/tt/tt_store.inc"
    ASSERT $ <= NN_P14_LEAF_16
    defs NN_P14_LEAF_16 - $
    NN_P14_EMIT_LEAF_16
    NN_P14_EMIT_STORE_CAP_16
    ASSERT $ <= EXT + 768
ELSE
    INCLUDE "src/search/iteration.inc"
    INCLUDE "src/board/attacks_ray.inc"
    INCLUDE "src/board/evasion_filter.inc"
    INCLUDE "src/search/raise.inc"
    INCLUDE "targets/shatranj/nmi_sample.inc"
    INCLUDE "src/tt/tt_begin.inc"
    INCLUDE "src/search/rep_marks.inc"
    INCLUDE "src/search/deeper.inc"
    INCLUDE "src/tt/tt_store.inc"
    INCLUDE "src/eval/ev_span.inc"
    INCLUDE "src/eval/endgame/eg_root.inc"
IF P_NNC
nt_diags:
    defb -17,-15,15,17
nt_bishop:
    ld hl,nt_diags
    ld a,(nnc_victim + 4) & 255
    jp nt_rays
ENDIF
ENDIF
    defs EXT + 768 - $
    INCLUDE "src/board/attacks_vector.inc"
    INCLUDE "src/board/movegen_pst.inc"
    INCLUDE "src/eval/pst_gain.inc"
    INCLUDE "src/board/attacks_line.inc"
    INCLUDE "src/board/validate_ep.inc"
IF P_NN32
    ASSERT $ <= NN_P14_STORE_8
    defs NN_P14_STORE_8 - $
    NN_P14_EMIT_STORE_8
ELSE
    INCLUDE "src/search/init.inc"
    INCLUDE "src/search/clock_tail.inc"
    INCLUDE "src/eval/endgame/eg_minors.inc"
IF P_NNC && (NNC_BASE == 0x20)
nt_lines:
    defb -16,16,-1,1
ENDIF
ENDIF
cpu_ext_end:
    defs EXT + 1152 - $
    DEPHASE
ASSERT $-cpu_entry == 5248

IFDEF EVAL
    PHASE EVAL
    INCLUDE "src/eval/root_prep.inc"
IF P_NN32 == 0
    INCLUDE "src/eval/endgame/eg_table.inc"
    INCLUDE "src/eval/endgame/eg_target.inc"
ENDIF
IF P_NNC
nt_pawn:
    ld a,c
    add a,15                      ; a black pawn hits downwards
    bit 7,d
    jr z,nt_down
    sub 32
nt_down:
    ld l,a
    call nt_pawn1
    inc l
    inc l
nt_pawn1:
    ld a,(hl)
    xor d
    sub 2
    cp 4
    ret nc
    add a,(nnc_victim + 2) & 255
    jp nt_hit
ENDIF
ce_eval_end:
    DEPHASE
    PHASE ROWS
    INCLUDE "src/eval/tables_filas3.inc"
    INCLUDE "src/eval/tables_filas.inc"
    INCLUDE "src/eval/endgame/eg_pawn.inc"
    INCLUDE "src/eval/endgame/eg_color.inc"
IF P_NN32
    INCLUDE "src/accel/next_nnue/nn_zk2.inc"
    INCLUDE "src/eval/ev_span.inc"
    INCLUDE "src/eval/endgame/eg_minors.inc"
ENDIF
ce_rows_end:
    DEPHASE
IFDEF FAST_SEARCH
    PHASE FAST_SEARCH
    INCLUDE "src/search/node.inc"
    INCLUDE "src/tt/tt_probe.inc"
    INCLUDE "src/search/pv1.inc"
    INCLUDE "src/board/evasion_stamp.inc"
    INCLUDE "src/board/movegen_unrolled.inc"
IF P_QCAP
    INCLUDE "src/board/qcap_hot.inc"
ENDIF
ce_fast_end:
    ASSERT $ <= WORK
    DEPHASE
ENDIF
ELSE
    INCLUDE "src/eval/root_prep.inc"
    INCLUDE "src/eval/tables_filas3.inc"
    INCLUDE "src/eval/endgame/eg_table.inc"
ce_selector_end:
    ASSERT $-cpu_entry <= WORK-0x2000
    defs WORK+0x100-0x2000-($-cpu_entry)
    INCLUDE "src/eval/endgame/eg_pawn.inc"
    ASSERT $-cpu_entry <= WORK+0x144-0x2000
    defs WORK+0x1bc-0x2000-($-cpu_entry)
    INCLUDE "src/eval/endgame/eg_target.inc"
    INCLUDE "src/eval/endgame/eg_color.inc"
IF P_NNC
nt_pawn:
    ld a,c
    add a,15                      ; a black pawn hits downwards
    bit 7,d
    jr z,nt_down
    sub 32
nt_down:
    ld l,a
    call nt_pawn1
    inc l
    inc l
nt_pawn1:
    ld a,(hl)
    xor d
    sub 2
    cp 4
    ret nc
    add a,(nnc_victim + 2) & 255
    jp nt_hit
ENDIF
    ASSERT $-cpu_entry <= WORK+0x240-0x2000
    defs STACK_TOP-0x2000-($-cpu_entry)
    INCLUDE "src/eval/tables_filas.inc"
    ASSERT $-cpu_entry <= 0x1dc0
    defs 0x1dc0-($-cpu_entry)
ENDIF
    PHASE XBASE
ZT:
    INCLUDE "src/tt/ztab.inc"
    INCLUDE "targets/shatranj/trace_font.inc"
IFNDEF FAST_SEARCH
    INCLUDE "src/search/node.inc"
    INCLUDE "src/tt/tt_probe.inc"
    INCLUDE "src/search/pv1.inc"
    INCLUDE "src/board/evasion_stamp.inc"
    INCLUDE "src/board/movegen_unrolled.inc"
ENDIF
IF P_EVA2
    INCLUDE "src/board/evasion_fast.inc"
ENDIF
IF P_QCAP
    INCLUDE "src/board/qcap.inc"
ENDIF
IFNDEF RELAC_FETCH
    INCLUDE "src/eval/tables_relac.inc"
ELSE
    INCLUDE "targets/shatranj/relac_bank_zx.inc"
ENDIF
IF P_PERFT=0
    INCLUDE "src/eval/endgame/eg_node.inc"
    INCLUDE "src/search/noise.inc"
ELSE
cx_noise EQU ci_verify
ENDIF
cpu_keys:   defb 0x7f
    INCLUDE "targets/shatranj/trace_ula.inc"
    INCLUDE "src/search/clock.inc"
IF P_FTRY
    INCLUDE "src/board/make_promo.inc"
    INCLUDE "src/search/lmr_win.inc"
ENDIF
IFDEF QCAP_IN_P14
    INCLUDE "targets/shatranj/p14_cold_next.inc"
ENDIF
IFDEF KPK_PAGE
    INCLUDE "src/accel/next_kpk/kpk_next.inc"
ENDIF
IF P_NN32
    INCLUDE "src/accel/next_nnue/nn32_bridge.inc"
    INCLUDE "src/api/lifecycle.inc"
    INCLUDE "src/eval/mopup.inc"
    INCLUDE "src/search/iteration.inc"
    INCLUDE "src/tt/tt_begin.inc"
    INCLUDE "src/search/rep_marks.inc"
    INCLUDE "src/search/deeper.inc"
    INCLUDE "src/eval/endgame/eg_root.inc"
    INCLUDE "src/eval/endgame/eg_table.inc"
    INCLUDE "src/eval/endgame/eg_target.inc"
IFDEF TT_FAST_WIPE
    INCLUDE "src/accel/next_tt2mb/tt_wipe_next.inc"
ENDIF
    INCLUDE "src/search/init.inc"
    INCLUDE "src/search/clock_tail.inc"
ENDIF
IF P_NNC
    INCLUDE "src/accel/classic_nnc/nnc.inc"
IF NNC_BASE != 0x20
nt_add:
    push hl
    ld l,a
    ld h,nnc_par / 256
    ld a,(hl)
    ld h,a
    add a,e
    jp pe,nt_full
    ld e,a
nt_full:
    inc h
    dec h
    pop hl
    ret
nt_lines:
    defb -16,16,-1,1
ENDIF
IFDEF SPXN_NET_HAL
    INCLUDE "targets/shatranj/net_spxn_hal.inc"
ENDIF
ENDIF
cx_end:
    ASSERT cx_end <= XBASE_END
IF P_PERFT=0
    defs XBASE_END-$
ELSE
    defs TT+TT_N*8-$
    INCLUDE "src/eval/endgame/eg_weights.inc"
    INCLUDE "src/board/validate.inc"
    INCLUDE "src/board/movegen_floor.inc"
    INCLUDE "src/eval/endgame/eg_node.inc"
ENDIF
    DEPHASE
IF P_NNC
    INCLUDE "src/accel/classic_nnc/nnc_bank.inc"
ENDIF
