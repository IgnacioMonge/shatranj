; Shared 0-wait BRAM Page 14 (MMU1 0x2000..0x3FFF) unrolled NNUE hot inner loops.
; Called directly from Page 104 (H=32, H=64, H=96, H=128) with zero NEXTREG switches
; and zero IM2 disruption (SP untouched, nn_isr remains mapped at 0x8000).
; Eliminates 13..16 T/unit of 1-wait SRAM opcode fetch wait (~-14..15% kernel T).

NN_P14_LEAF_CAP_16      EQU 0x212d  ; 257 B (Slot 1:  0x212d..0x222d)
NN_P14_STORE_EVAL_16    EQU 0x222e  ; 257 B (Slot 1:  0x222e..0x232e)
NN_P14_STORED_16        EQU 0x2b1e  ;  97 B (Slot 1b: 0x2b1e..0x2b7e)
NN_P14_LEAF_16          EQU 0x3140  ; 209 B (Slot 2a: 0x3140..0x3210)
NN_P14_STORE_CAP_16     EQU 0x3211  ; 209 B (Slot 2a: 0x3211..0x32e1)
NN_P14_STORE_8          EQU 0x3400  ;  81 B (Slot 2b: 0x3400..0x3450)

MACRO NN_P14_EMIT_LEAF_CAP_16
nn_fast_leaf_cap_16:
ASSERT nn_fast_leaf_cap_16 - cpu_entry == NN_P14_LEAF_CAP_16 - 0x2000
REPT 16
    ld a, (bc)
    sub (hl)
    inc l
    ex de, hl
    sub (hl)
    inc l
    inc c
    exx
    add a, (hl)
    inc l
    ld e, a
    inc d
    ld a, (de)
    defb 0xed, 0x33
    exx
ENDR
    ret
ENDM

MACRO NN_P14_EMIT_STORE_EVAL_16
nn_fast_store_eval_16:
ASSERT nn_fast_store_eval_16 - cpu_entry == NN_P14_STORE_EVAL_16 - 0x2000
REPT 16
    ld a, (bc)
    sub (hl)
    inc l
    inc c
    exx
    add a, (hl)
    inc l
    ld e, a
    inc d
    ld a, (de)
    defb 0xed, 0x33
    ld a, e
    exx
    ld (de), a
    inc e
ENDR
    ret
ENDM

MACRO NN_P14_EMIT_STORED_16
nn_fast_stored_16:
ASSERT nn_fast_stored_16 - cpu_entry == NN_P14_STORED_16 - 0x2000
REPT 16
    ld e, (hl)
    inc l
    inc d
    ld a, (de)
    defb 0xed, 0x33
ENDR
    ret
ENDM

MACRO NN_P14_EMIT_LEAF_16
nn_fast_leaf_16:
ASSERT nn_fast_leaf_16 == NN_P14_LEAF_16
REPT 16
    ld a, (bc)
    sub (hl)
    inc l
    inc c
    exx
    add a, (hl)
    inc l
    ld e, a
    inc d
    ld a, (de)
    defb 0xed, 0x33
    exx
ENDR
    ret
ENDM

MACRO NN_P14_EMIT_STORE_CAP_16
nn_fast_store_cap_16:
ASSERT nn_fast_store_cap_16 == NN_P14_STORE_CAP_16
REPT 16
    ld a, (bc)
    sub (hl)
    inc l
    ex de, hl
    sub (hl)
    inc l
    inc c
    exx
    add a, (hl)
    inc l
    ld (de), a
    inc e
    exx
ENDR
    ret
ENDM

MACRO NN_P14_EMIT_STORE_8
nn_fast_store_8:
ASSERT nn_fast_store_8 == NN_P14_STORE_8
REPT 8
    ld a, (bc)
    sub (hl)
    inc l
    inc c
    exx
    add a, (hl)
    inc l
    ld (de), a
    inc e
    exx
ENDR
    ret
ENDM
