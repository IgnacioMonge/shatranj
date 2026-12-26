; Next C5 (P_FP14=1): Tier 0 + Tier 1 cold routines moved from FAST_SEARCH (page 14)
; into XBASE (SRAM) to make room for qcap_mid.inc in 0-wait page 14.
; Only included under IFDEF QCAP_IN_P14.

cn_tick:
    ld (cn_frame+1),a
    ld hl,(0x5c78)
    ld de,(cpu_until)
    or a
    sbc hl,de
    jp p,cpu_return
    ld a,(cpu_keys)
    cp 0xff
    jp z,cn_limit
    in a,(0xfe)
    rra
    jr c,cn_trace
    ld a,0xfe
    in a,(0xfe)
    rra
    jr c,cn_trace
    ld a,(cpu_result)
    or a
    jp nz,cpu_return
cn_trace:
    ld a,(0x5c78)
    and 0xf8
trace_last:
    cp 1
    call nz,cpu_trace
    jp cn_limit

cn_draw_value:
    ld hl,0x8000
    bit 7,(ix+S_COLOR)
    ret z
    dec hl
    ret

    INCLUDE "cx_cu_null.inc"
IF P_FUT && P_FUTDROP
cx_redo:
    ld (ix+S_STAGE),8
    jp cn_plain
ENDIF

IF P_FUT
cx_king:
IF P_FUTDBG=0
    ld a,(ix+S_LEGAL)
    or a
    jp nz,cx_next
ENDIF
    ld c,(ix+S_TO)
    ld d,(ix+FRAME+S_COLOR)
    call cpu_attacked
    jp nz,cx_legal
    jp cx_next
ENDIF

IF P_KEYS
IF P_REP
    INCLUDE "cx_oldgo.inc"
    INCLUDE "cx_same.inc"
ENDIF

IF P_REP
    INCLUDE "cx_depout.inc"
ENDIF

IF P_TT
    INCLUDE "cx_pnew.inc"

IFDEF TT_PAGE
    INCLUDE "cx_tt_begin.inc"
ENDIF
ENDIF

IFDEF TT_KEEP
cx_hist_keep:
    ld a,1
    ld (cx_tt_dirty),a
    jp cx_history
ENDIF
cx_reply: defs 4
cx_pv1:   defs 3
cx_pv1_check:
    ld hl,cx_reply
    ld de,ROOT+S_ZK
    ld b,4
cx_pv1_same:
    ld a,(de)
    cp (hl)
    ret nz
    inc hl
    inc de
    djnz cx_pv1_same
    ld de,cpu_pick
    ld c,3
    ldir
    dec hl
    dec hl
    ld (hl),b
    call cpu_publish
    jp cpu_return
cx_pv1_note:
    xor a
    bit 2,(ix+FRAME+S_STAGE)
    jr z,cx_pv1_none
    ld a,(ix+FRAME+S_BM)
    ld c,a
    and 31
    ld l,a
    ld h,BH
    ld a,(hl)
    ld (cx_pv1),a
    ld a,c
    rlca
    rlca
    rlca
    and 7
    ld (cx_pv1+2),a
    ld a,(ix+FRAME+S_BM+1)
cx_pv1_none:
    ld (cx_pv1+1),a
    ret
ENDIF

IF P_EVA
cx_qdirs: defb 1,-1,15,-15,16,-16,17,-17,0
cx_stamp: defb 0
ENDIF
