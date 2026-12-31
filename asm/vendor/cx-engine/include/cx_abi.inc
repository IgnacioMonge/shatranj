; CX Engine Mailbox ABI v1 — Platform-Agnostic Binary Contract
;
; Calling convention:
;   LD A, <CX_CMD_*>
;   CALL cx_entry        ; or CALL CX_ORG (default 0x4000)
;
; Preserves: IX, IY, caller SP (engine switches to private stack at WORK+$3E0).
; Clobbers:  AF, BC, DE, HL, AF', BC', DE', HL'.
; Return:    A = CX_STATUS_* (also written to cx_status at +0x5B).
;
; RAM constraint:
;   Engine uses self-modifying code and MUST reside in writable RAM.
;   See cx_scratch_base (+0x74) and cx_scratch_size (+0x76) for workspace.

CX_ABI_VERSION  EQU 1
CX_VER_MAJOR    EQU 1
CX_VER_MINOR    EQU 0

; Commands (passed in register A)
CX_CMD_INFO       EQU 0
CX_CMD_NEW_GAME   EQU 1
CX_CMD_SEARCH     EQU 2
CX_CMD_UNDO_HIST  EQU 3
CX_CMD_BOOK_PROBE EQU 4
CX_CMD_PERFT      EQU 5

; Statuses (returned in A and stored in cx_status)
CX_STATUS_OK        EQU 0
CX_STATUS_MATE      EQU 1
CX_STATUS_STALEMATE EQU 2
CX_STATUS_MOVE      EQU 3
CX_STATUS_BOOK_MOVE EQU 4
CX_STATUS_BAD_CMD   EQU 0xFF

; Search flags (cx_flags at +0x0E)
CX_FLAG_NO_TRACE EQU 1
CX_FLAG_NO_BOOK  EQU 2
CX_FLAG_PONDER   EQU 4

; Capability bits (cx_caps uint16 LE at +0x08)
CX_CAP_TT       EQU 0x0001
CX_CAP_REP      EQU 0x0002
CX_CAP_BOOK     EQU 0x0004
CX_CAP_PERFT    EQU 0x0008
CX_CAP_VECTORS  EQU 0x0010
CX_CAP_KPK      EQU 0x0020
CX_CAP_NNUE     EQU 0x0040
CX_CAP_FAST_OPT EQU 0x0080

; Fixed control block offsets from cx_entry
CX_OFF_CALL         EQU 0x00  ; 3 B: JP cx_dispatch
CX_OFF_MAGIC        EQU 0x03  ; 2 B: 'C', 'X'
CX_OFF_ABI_VER      EQU 0x05  ; 1 B: 1
CX_OFF_VER_MAJOR    EQU 0x06  ; 1 B: 1
CX_OFF_VER_MINOR    EQU 0x07  ; 1 B: 0
CX_OFF_CAPS         EQU 0x08  ; 2 B: uint16 LE bitmask
CX_OFF_BUDGET       EQU 0x0A  ; 2 B: uint16 LE tick budget
CX_OFF_MAX_DEPTH    EQU 0x0C  ; 1 B: 1..6 fixed, 7 adaptive, 9 ponder
CX_OFF_NOISE        EQU 0x0D  ; 1 B: 0 exact, n = +-2^(n-1) root noise
CX_OFF_FLAGS        EQU 0x0E  ; 1 B: CX_FLAG_*
CX_OFF_ABORT        EQU 0x0F  ; 1 B: nonzero requests early stop
CX_OFF_POSITION     EQU 0x10  ; 67 B: cells[64] (a8..h1 ASCII), side, castle, ep
CX_OFF_MOVE_STR     EQU 0x53  ; 6 B: zero-terminated coordinate move ("e2e4", "a7a8q")
CX_OFF_SCORE        EQU 0x59  ; 2 B: int16 LE centi-style score (pawn=41), 0x4000=none
CX_OFF_STATUS       EQU 0x5B  ; 1 B: CX_STATUS_*
CX_OFF_DEPTH_DONE   EQU 0x5C  ; 1 B: last completed iteration depth
CX_OFF_NODES        EQU 0x5D  ; 4 B: uint32 LE visited nodes
CX_OFF_MOVE_BIN     EQU 0x61  ; 3 B: from_sq (0..63), to_sq (0..63), promo (0/2/3/4/5)
CX_OFF_PV           EQU 0x64  ; 8 B: 4 pairs (from_sq, to_sq), 0xFF = empty
CX_OFF_CLOCK_VAL    EQU 0x6C  ; 2 B: built-in monotonic tick counter (if host uses it)
CX_OFF_VEC_CLOCK    EQU 0x6E  ; 2 B: optional uint16 (*clock)(void)->HL (CX_HAL_VECTORS=1)
CX_OFF_VEC_ABORT    EQU 0x70  ; 2 B: optional void (*abort)(void)->CF (CX_HAL_VECTORS=1)
CX_OFF_VEC_TRACE    EQU 0x72  ; 2 B: optional void (*trace)(HL=cx_pv, A=depth)
CX_OFF_SCRATCH_BASE EQU 0x74  ; 2 B: uint16 LE scratch RAM start address
CX_OFF_SCRATCH_SIZE EQU 0x76  ; 2 B: uint16 LE scratch RAM size in bytes
