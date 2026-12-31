; CX Engine Mailbox ABI v1 header & command dispatcher (generic_flat target).
; Must occupy offset +0x00 .. <+0x100 of cpu_entry so single-byte table lookups
; (cpu_input, cpu_promo, cpu_text, cpu_phase, ck_type, eg_slot) stay in one page.

CX_CAPS_VAL EQU (P_TT * CX_CAP_TT) | (P_REP * CX_CAP_REP) | (P_BOOK * CX_CAP_BOOK) | (P_PERFT * CX_CAP_PERFT) | (CX_HAL_VECTORS * CX_CAP_VECTORS) | (CX_FAST_OPT * CX_CAP_FAST_OPT)

cpu_entry:
cx_entry:
cx_call:        jp cx_dispatch          ; +0x00
cx_magic:       defb 'C','X'            ; +0x03
cx_abi_ver:     defb CX_ABI_VERSION     ; +0x05
cx_engine_ver:  defb CX_VER_MAJOR,CX_VER_MINOR ; +0x06
cx_caps:        defw CX_CAPS_VAL        ; +0x08
cpu_frames:     defw 484                ; +0x0A (cx_budget)
cpu_max:        defb 7                  ; +0x0C (cx_max_depth)
cpu_noise:      defb 0                  ; +0x0D (cx_noise)
cx_flags:       defb 0                  ; +0x0E
cx_abort:       defb 0                  ; +0x0F
cpu_input:      defs 67                 ; +0x10 (cx_position)
cpu_move:       defs 6                  ; +0x53 (cx_move_str)
cpu_score:      defw 0                  ; +0x59 (cx_score)
cpu_result:     defb 0                  ; +0x5B (cx_status)
cpu_done:       defb 0                  ; +0x5C (cx_depth_done)
cpu_nodes:      defw 0,0                ; +0x5D (cx_nodes uint32 LE)
cx_move_bin:    defs 3                  ; +0x61 (from_sq, to_sq, promo)
cx_pv:          defb 0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff ; +0x64
cx_clock_val:   defw 0                  ; +0x6C
cx_vec_clock:   defw 0                  ; +0x6E
cx_vec_abort:   defw 0                  ; +0x70
cx_vec_trace:   defw 0                  ; +0x72
cx_scratch_base: defw CX_SCRATCH_BASE   ; +0x74
cx_scratch_size: defw CX_SCRATCH_SIZE   ; +0x76

; Internal engine state (still inside page 0 of cpu_entry)
cpu_extension:  defw EXT
cpu_mode:       defb 0
cpu_save:       defw 0
cpu_until:      defw 0
cpu_depth:      defb 0
cpu_pick:       defs 3
cpu_text:       defb ".PNBRQK"
cpu_promo:      defb "  nbrq"
cpu_pieces:     defb 0,0
cpu_phase:      defb 0,1,1,2,4,0
cpu_mass:       defb 0
ck_type:        defb 0,2,4,8,16,32,0
cpu_pv:         defb 0
cpu_side:       defb 0
cpu_slot:       defb 0
                defb 0
cpu_kind:       defb 0
cpu_only:       defb 0
cpu_bonus:      defb 0
eg_slot:        defs 5

ASSERT cx_magic - cpu_entry == CX_OFF_MAGIC
ASSERT cx_abi_ver - cpu_entry == CX_OFF_ABI_VER
ASSERT cx_caps - cpu_entry == CX_OFF_CAPS
ASSERT cpu_frames - cpu_entry == CX_OFF_BUDGET
ASSERT cpu_max - cpu_entry == CX_OFF_MAX_DEPTH
ASSERT cpu_noise - cpu_entry == CX_OFF_NOISE
ASSERT cx_flags - cpu_entry == CX_OFF_FLAGS
ASSERT cx_abort - cpu_entry == CX_OFF_ABORT
ASSERT cpu_input - cpu_entry == CX_OFF_POSITION
ASSERT cpu_move - cpu_entry == CX_OFF_MOVE_STR
ASSERT cpu_score - cpu_entry == CX_OFF_SCORE
ASSERT cpu_result - cpu_entry == CX_OFF_STATUS
ASSERT cpu_done - cpu_entry == CX_OFF_DEPTH_DONE
ASSERT cpu_nodes - cpu_entry == CX_OFF_NODES
ASSERT cx_move_bin - cpu_entry == CX_OFF_MOVE_BIN
ASSERT cx_pv - cpu_entry == CX_OFF_PV
ASSERT cx_clock_val - cpu_entry == CX_OFF_CLOCK_VAL
ASSERT cx_vec_clock - cpu_entry == CX_OFF_VEC_CLOCK
ASSERT cx_vec_abort - cpu_entry == CX_OFF_VEC_ABORT
ASSERT cx_vec_trace - cpu_entry == CX_OFF_VEC_TRACE
ASSERT cx_scratch_base - cpu_entry == CX_OFF_SCRATCH_BASE
ASSERT cx_scratch_size - cpu_entry == CX_OFF_SCRATCH_SIZE
ASSERT (cpu_input / 256) == ((cpu_input + 66) / 256)
ASSERT (cpu_promo / 256) == ((cpu_promo + 5) / 256)
ASSERT (eg_slot / 256) == ((eg_slot + 4) / 256)
