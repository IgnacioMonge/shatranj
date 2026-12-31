; Amstrad CPC 464 / 6128 HAL template for CX Engine (Mailbox ABI v1).
;
; Constraints on CPC:
;   - Firmware IM1 ISR at 0x0038 runs at 300 Hz and clobbers EXX/EX AF,AF'.
;     CX uses alternate registers throughout search, so install a minimal
;     custom 0x0038 ISR while calling cx_entry (divide 300 Hz by 6 -> 50 Hz
;     increment of cx_clock_val, save/restore AF and HL only, avoid firmware
;     calls inside the ISR). Restore firmware ISR on return.
;   - Standard 48 KiB contiguous RAM below video (0x0040..0xBFFF) easily holds
;     both engine code and scratch workspace (e.g. CX_ORG EQU 0x4000).
;   - Do NOT enable port 0xFE reads; update cx_abort (offset +0x0F) from your
;     ISR or keyboard matrix check (PPI port A/C via PSG reg 14).
;
; Build example:
;   INCLUDE "targets/templates/cpc_hal.inc"
;   (or use generic_flat with CX_ORG=0x4000 and wire your own 50 Hz tick ISR)

CX_ORG          EQU 0x4000
CX_CLOCK_ADDR   EQU cx_clock_val

; Example minimal 50 Hz tick ISR fragment (install at 0x0038 with DI):
; cpc_cx_isr:
;     push af
;     push hl
;     ld hl, cpc_div6
;     dec (hl)
;     jr nz, cpc_cx_isr_done
;     ld (hl), 6
;     ld hl, (cx_clock_val)
;     inc hl
;     ld (cx_clock_val), hl
; cpc_cx_isr_done:
;     pop hl
;     pop af
;     ei
;     reti
; cpc_div6: defb 6

INCLUDE "targets/generic_flat/hal.inc"
