SECTION code_user

PUBLIC test_start
PUBLIC test_done
PUBLIC test_result

EXTERN _rules_resolve_ovl
EXTERN resolve_case_table
EXTERN resolve_case_count

; Each case: DW board, DB side, castle, ep, DW requests, DW count. Each
; request: DB filter, to, piece, expected L.
test_start:
    ld sp, 0xff00
    ld a, 0xff
    ld (test_result), a
    ld hl, resolve_case_table
    ld (test_table_ptr), hl
    xor a
    ld (test_case_index), a

test_case_loop:
    ld hl, (test_table_ptr)
    ld de, test_ctx
    ldi
    ldi
    ldi
    inc de
    inc de
    ldi
    ldi
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld (test_req_ptr), de
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld (test_req_left), de
    ld (test_table_ptr), hl
    ld a, d
    or e
    jr z, test_next_case

test_req_loop:
    ld hl, (test_req_ptr)
    ld de, test_ctx + 3
    ldi
    ldi
    ld a, (hl)
    inc hl
    ld (test_ctx + 7), a
    ld a, (hl)
    inc hl
    ld (test_want), a
    ld (test_req_ptr), hl
    ld de, test_ctx
    call _rules_resolve_ovl
    ld a, l
    ld (test_got), a
    ld hl, test_want
    cp (hl)
    jr nz, test_fail
    ld hl, (test_req_left)
    dec hl
    ld (test_req_left), hl
    ld a, h
    or l
    jr nz, test_req_loop

test_next_case:
    ld a, (test_case_index)
    inc a
    ld (test_case_index), a
    ld hl, resolve_case_count
    cp (hl)
    jr nz, test_case_loop
    xor a
    jr test_store_result

test_fail:
    ld a, (test_case_index)
    inc a
test_store_result:
    ld (test_result), a
test_done:
    jp test_done

test_result: DEFB 0xff
test_case_index: DEFB 0
test_got: DEFB 0
test_want: DEFB 0
test_table_ptr: DEFW 0
test_req_ptr: DEFW 0
test_req_left: DEFW 0
test_ctx: DEFS 8, 0

INCLUDE "tests/spectrum/rules_vector_stubs.inc"
