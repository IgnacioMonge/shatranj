IF P_EVA2=0
cx_evrestore:
    ld hl,0x4dc5                  ; PUSH BC / LD C,L
    ld (cg_quiet),hl
    ld a,0x24                     ; INC H
    ld (cg_quiet+2),a
    ld hl,0x07e6                  ; AND 7
    ld (cg_capture),hl
    ld a,0x87                     ; ADD A,A
    ld (cg_capture+2),a
    ret
ENDIF
