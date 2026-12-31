; Platform-agnostic HAL for generic_flat target (ZERO port I/O).
;
; Configuration symbols (defined before INCLUDE):
;   CX_CLOCK_ADDR  : uint16 LE monotonic tick counter (defaults to cx_clock_val)
;   CX_HAL_VECTORS : 0 = inline memory reads only (default, fastest)
;                    1 = also invoke optional cx_vec_clock / cx_vec_abort / cx_vec_trace
;   CX_HAL_NO_DI   : 0 = wrap clock arming with DI/EI (default)
;                    1 = skip DI/EI (for polling hosts or non-interrupt environments)

IFNDEF CX_CLOCK_ADDR
CX_CLOCK_ADDR EQU cx_clock_val
ENDIF
IFNDEF CX_HAL_VECTORS
CX_HAL_VECTORS EQU 0
ENDIF
IFNDEF CX_HAL_NO_DI
CX_HAL_NO_DI EQU 0
ENDIF

MACRO CX_HAL_CLOCK_A
IF CX_HAL_VECTORS
    call cx_hal_clock_a
ELSE
    ld a,(CX_CLOCK_ADDR)
ENDIF
ENDM

MACRO CX_HAL_CLOCK_HL
IF CX_HAL_VECTORS
    call cx_hal_clock_hl
ELSE
    ld hl,(CX_CLOCK_ADDR)
ENDIF
ENDM

MACRO CX_HAL_CLOCK_DE
IF CX_HAL_VECTORS
    call cx_hal_clock_de
ELSE
    ld de,(CX_CLOCK_ADDR)
ENDIF
ENDM

MACRO CX_HAL_CLOCK_WRITE_HL
    ld (CX_CLOCK_ADDR),hl
ENDM

MACRO CX_HAL_ARM_LOCK
IF CX_HAL_NO_DI = 0
    di
ENDIF
ENDM

MACRO CX_HAL_ARM_UNLOCK
IF CX_HAL_NO_DI = 0
    ei
ENDIF
ENDM

MACRO CX_HAL_TICK_IDLE skip_lbl, same_lbl
    jr z,skip_lbl
ENDM

MACRO CX_HAL_SAMPLE_FRAME skip_lbl, same_lbl
ENDM

; Generic abort delegates to cx_hal_check_abort (checks cpu_result != 0,
; cx_abort (+0x0F), and optional cx_vec_abort when CX_HAL_VECTORS=1).
; Never reads hardware ports. Preserves trace gating via CX_FLAG_NO_TRACE.
MACRO CX_HAL_CHECK_ABORT_TICK skip_lbl, trace_lbl
    call cx_hal_check_abort
    jp c,cpu_return
    ld a,(cx_flags)
    and CX_FLAG_NO_TRACE
    jr nz,skip_lbl
    ld a,(cpu_keys)
    cp 0xff
    jr z,skip_lbl
ENDM

MACRO CX_HAL_CHECK_ABORT_ROOT cont_lbl
    call cx_hal_check_abort
    jp c,cpu_return
    jr cont_lbl
ENDM
