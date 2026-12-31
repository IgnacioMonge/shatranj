; MSX1 (64 KB) / MSX-DOS / MSX2 HAL template for CX Engine (Mailbox ABI v1).
;
; Constraints on MSX:
;   - Requires >= 64 KB RAM (MSX1 16/32 KB RAM cannot hold engine + scratch).
;   - Engine uses self-modifying code: ROM cartridges must copy the image to
;     RAM before calling cx_entry.
;   - MSX-DOS exposes flat RAM across 0x0100..0xDFFF; placing CX_ORG at 0x4000
;     (or 0x5000) keeps page 0 BIOS hooks and TPA stack cleanly separated.
;   - JIFFY at 0xFC9E is a 16-bit monotonic VDP tick (50 Hz PAL / 60 Hz NTSC)
;     maintained by the standard BIOS VBlank ISR (does not corrupt EXX? Verify
;     on target BIOS/TSR; if a resident TSR uses EXX, wrap HTIMI instead).
;   - Set cx_abort (offset +0x0F) from your HTIMI hook or abort key handler.
;
; Note on 60 Hz NTSC MSX: scale cx_budget by 6/5 compared to 50 Hz budgets.

CX_ORG          EQU 0x4000
CX_CLOCK_ADDR   EQU 0xFC9E              ; MSX BIOS JIFFY (uint16 LE)

INCLUDE "targets/generic_flat/hal.inc"
