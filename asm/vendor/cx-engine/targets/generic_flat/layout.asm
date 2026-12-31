; Platform-agnostic relocatable flat-RAM layout for CX1.0 (Mailbox ABI v1).
; Single contiguous binary starting at CX_ORG (256-byte aligned, default 0x4000).
; Zero port I/O, zero Spectrum screen writes, zero hueco-* slot packing.

ORG CX_ORG
ASSERT (CX_ORG & 255) == 0

INCLUDE "include/cx_abi.inc"
INCLUDE "src/params.inc"

; ------------------------------------------------------------------
; Scratch RAM map (auto-placed after code by build_engine.py or user-set)
; ------------------------------------------------------------------
ASSERT (CX_SCRATCH_BASE & 255) == 0
WORK        EQU CX_SCRATCH_BASE             ; 1024 B (mailbox + piece lists + stack)
STACK_TOP   EQU WORK + 0x3E0
ARENA       EQU WORK + 0x400                ; 1920 B (HASH/HISTORY/MOVES)
EV_W        EQU ARENA + 0x800               ; 384 B (PST white)
EV_B1       EQU EV_W + 0x180                ; 192 B (PST black P/N/B)
EV_B2       EQU EV_B1 + 0x0C0               ; 192 B (PST black R/Q/K)
RMARK       EQU ARENA + 0xB00               ; 256 B (repetition marks)
MARK        EQU RMARK + 0x100               ; 256 B (evasion marks)
XRAM        EQU MARK + 0x100                ; 768 B (search frames)
TT          EQU XRAM + 0x300                ; TT_N * 8 B (4096 B when TT_N=512)
CX_SCRATCH_END  EQU TT + (TT_N * 8)
CX_SCRATCH_SIZE EQU CX_SCRATCH_END - CX_SCRATCH_BASE

; Flat layout keeps ck_vector page-aligned so EXT & 255 == 0 matches ck_vector & 255 == 0.
EXT EQU 0x0000

INCLUDE "targets/generic_flat/hal.inc"

; ------------------------------------------------------------------
; Page 0: ABI v1 mailbox + single-page lookup tables (< 256 B)
; ------------------------------------------------------------------
INCLUDE "src/api/header_v1.inc"
INCLUDE "src/api/state_defs.inc"
INCLUDE "src/eval/pst_table.inc"
INCLUDE "src/board/attacks_slider.inc"
INCLUDE "src/search/reward.inc"
ASSERT $ <= cpu_entry + 0x100

; ------------------------------------------------------------------
; Page-aligned lookup tables packed consecutively (1 B alignment pad)
; ------------------------------------------------------------------
defs (256 - ($ & 255)) & 255
ZT:
INCLUDE "src/tt/ztab.inc"
ASSERT (ZT & 255) == 0
INCLUDE "src/board/attacks_vector.inc"
ASSERT (ck_vector & 255) == 0
INCLUDE "src/eval/pst_unpack.inc"
ASSERT (cw_fast & 255) >= 4
INCLUDE "src/eval/endgame/eg_weights.inc"
INCLUDE "src/board/evasion_legacy.inc"

; ------------------------------------------------------------------
; Layer 1: API (dispatcher, lifecycle, history)
; ------------------------------------------------------------------
INCLUDE "src/api/dispatch_v1.inc"
INCLUDE "src/api/history.inc"
INCLUDE "src/api/lifecycle.inc"

; ------------------------------------------------------------------
; Layer 2: Board (attacks, movegen, evasions, make/unmake, validation)
; ------------------------------------------------------------------
INCLUDE "src/board/attacks_full.inc"
INCLUDE "src/board/attacks_jump.inc"
INCLUDE "src/board/attacks_check.inc"
INCLUDE "src/board/attacks_ray.inc"
INCLUDE "src/board/attacks_line.inc"
INCLUDE "src/board/movegen.inc"
INCLUDE "src/board/movegen_pst.inc"
INCLUDE "src/board/movegen_floor.inc"
INCLUDE "src/board/movegen_unrolled.inc"
INCLUDE "src/board/movegen_knights.inc"
INCLUDE "src/board/evasion_restore.inc"
INCLUDE "src/board/evasion_filter.inc"
IF P_EVA2
    INCLUDE "src/board/evasion_fast.inc"
ENDIF
INCLUDE "src/board/evasion_stamp.inc"
IF P_QCAP
    INCLUDE "src/board/qcap.inc"
ENDIF
INCLUDE "src/board/make_unmake.inc"
IF P_FTRY
    INCLUDE "src/board/make_promo.inc"
ENDIF
INCLUDE "src/board/rights.inc"
INCLUDE "src/board/validate.inc"
INCLUDE "src/board/validate_ep.inc"
INCLUDE "src/board/remember.inc"
INCLUDE "src/board/coords.inc"

; ------------------------------------------------------------------
; Layer 3: Evaluation (PST, root prep, mopup, 3-phase tables, endgames)
; ------------------------------------------------------------------
INCLUDE "src/eval/pst_gain.inc"
INCLUDE "src/eval/root_prep.inc"
INCLUDE "src/eval/mopup.inc"
INCLUDE "src/eval/ev_span.inc"
INCLUDE "src/eval/tables_filas3.inc"
INCLUDE "src/eval/tables_filas.inc"
INCLUDE "src/eval/tables_relac.inc"
INCLUDE "src/eval/endgame/eg_root.inc"
INCLUDE "src/eval/endgame/eg_minors.inc"
INCLUDE "src/eval/endgame/eg_pawn.inc"
INCLUDE "src/eval/endgame/eg_target.inc"
INCLUDE "src/eval/endgame/eg_table.inc"
INCLUDE "src/eval/endgame/eg_color.inc"
INCLUDE "src/eval/endgame/eg_node.inc"

; ------------------------------------------------------------------
; Layer 4: Transposition table & Zobrist hashing
; ------------------------------------------------------------------
INCLUDE "src/tt/zobrist_piece.inc"
INCLUDE "src/tt/zobrist_child.inc"
INCLUDE "src/tt/tt_begin.inc"
; tt_begin falls directly through into cx_marks.
INCLUDE "src/search/rep_marks.inc"
INCLUDE "src/tt/tt_store.inc"
INCLUDE "src/tt/tt_probe.inc"

; ------------------------------------------------------------------
; Layer 5: Search (init, ID, node, pruning, repetitions, clock, noise, PV)
; ------------------------------------------------------------------
INCLUDE "src/search/init.inc"
INCLUDE "src/search/iteration.inc"
INCLUDE "src/search/deeper.inc"
INCLUDE "src/search/node.inc"
INCLUDE "src/search/raise.inc"
INCLUDE "src/search/delta.inc"
IF P_FTRY
    INCLUDE "src/search/lmr_win.inc"
ENDIF
INCLUDE "src/search/rep_futile.inc"
INCLUDE "src/search/rep_man.inc"
INCLUDE "src/search/rep_ring.inc"
INCLUDE "src/search/rep_test.inc"
INCLUDE "src/search/clock.inc"
INCLUDE "src/search/clock_tail.inc"
IF P_PERFT=0
    INCLUDE "src/search/noise.inc"
ELSE
cx_noise EQU ci_verify
ENDIF
INCLUDE "src/search/pv1.inc"

; ------------------------------------------------------------------
; Target adapter: platform-agnostic PV tracer + optional vector shims
; ------------------------------------------------------------------
cpu_keys: defb 0x7f
INCLUDE "targets/generic_flat/trace_pv.inc"

; ------------------------------------------------------------------
; Optional Layer: 2 KiB Opening Book
; ------------------------------------------------------------------
IF P_BOOK
BOOK_DATA:
    BINARY "book.bin"
INCLUDE "src/book/book_probe.inc"
ENDIF

cx_code_end:
