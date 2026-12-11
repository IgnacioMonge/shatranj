SECTION code_user

IFDEF NETCHESSZX_SPECTRANEXT
PUBLIC _netchesszx_asm_direct_parse_role_owner
ENDIF
PUBLIC _netchesszx_asm_proto_copy_token
PUBLIC _netchesszx_asm_move_parse_coords
PUBLIC _netchesszx_asm_move_syntax_ok
PUBLIC _netchess_proto_copy_digits
PUBLIC _netchess_proto_copy_rest
IFDEF NETCHESSZX_SPECTRANEXT
PUBLIC _netchesszx_asm_put_timer_digit
ENDIF
PUBLIC netchesszx_put_timer_digit_de_b
PUBLIC _netchesszx_asm_timer_tick_one_second
PUBLIC netchesszx_timer_tick_regs
PUBLIC _netchess_mqtt_session_parse_u16_token
PUBLIC _netchesszx_asm_line_has
PUBLIC _netchesszx_asm_mqtt_strlen8
IFDEF NETCHESSZX_SPECTRANEXT
PUBLIC _netchesszx_asm_mqtt_copy
ENDIF
PUBLIC _netchess_after_prefix
PUBLIC _netchess_text_is
PUBLIC _netchesszx_asm_net_copy
PUBLIC _netchesszx_asm_net_move
IFDEF NETCHESSZX_SDCC_IY
IFNDEF NETCHESSZX_SPECTRANEXT
PUBLIC _netchesszx_asm_direct_pop
ENDIF
ENDIF
PUBLIC _netchesszx_session_send_ack_move
PUBLIC _netchesszx_session_send_nack_move
PUBLIC session_reply_copyz
PUBLIC _netchesszx_asm_restore_chunk_step
PUBLIC _netchesszx_asm_ld_hl_ix4
PUBLIC _netchesszx_asm_ld_hl_ix6
PUBLIC _netchesszx_asm_ld_hl_ixm2
PUBLIC _netchesszx_asm_ld_hl_ixm4
PUBLIC _netchesszx_asm_ld_hl_ixm8
PUBLIC _netchesszx_asm_ld_bc_ix4
PUBLIC _netchesszx_asm_ld_de_ix6
PUBLIC _netchesszx_asm_ld_de_sp2
PUBLIC _netchesszx_asm_ld_hl_ix_d
PUBLIC _netchesszx_asm_leave_ix
PUBLIC _netchesszx_asm_enter_ix_hl
PUBLIC netchesszx_load_stack_args2

EXTERN _line_buf
PUBLIC _NETCHESS_PROTO_ACK_PREFIX
PUBLIC _NETCHESS_PROTO_DRAW
PUBLIC _NETCHESS_PROTO_TAKEBACK_PREFIX
EXTERN _NETCHESS_PROTO_NACK_PREFIX
EXTERN _NETCHESS_PROTO_CANCEL_DRAW
EXTERN _NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX
; Wire strings that are the tails of others; game_protocol.c defines them
; only off the Spectrum. "ACK ", "DRAW" and "TAKEBACK ".
defc _NETCHESS_PROTO_ACK_PREFIX = _NETCHESS_PROTO_NACK_PREFIX + 1
defc _NETCHESS_PROTO_DRAW = _NETCHESS_PROTO_CANCEL_DRAW + 7
defc _NETCHESS_PROTO_TAKEBACK_PREFIX = _NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX + 7
EXTERN _spectrum_net_payload_scratch
EXTERN _netchesszx_session_send_ack_text
IFDEF NETCHESSZX_SDCC_IY
IFNDEF NETCHESSZX_SPECTRANEXT
EXTERN _direct_rx_payload
EXTERN _direct_rx_payload2
EXTERN _direct_rx_link
EXTERN _direct_rx_link2
EXTERN _direct_rx_count
EXTERN _direct_rx_head
EXTERN _spectrum_overlay_context
ENDIF
ENDIF

IFDEF NETCHESSZX_NEXT_BANKING
direct_rx_spill EQU 0x39f9
ELSE
direct_rx_spill EQU 0x64fa
ENDIF

; Custom COPT turns 6-byte IX-frame 16-bit loads into CALL here. Only the
; loaded pair changes; flags and every other register are kept.
_netchesszx_asm_ld_hl_ix4:
    ld l, (ix + 4)
    ld h, (ix + 5)
    ret
_netchesszx_asm_ld_hl_ix6:
    ld l, (ix + 6)
    ld h, (ix + 7)
    ret
_netchesszx_asm_ld_hl_ixm2:
    ld l, (ix - 2)
    ld h, (ix - 1)
    ret
_netchesszx_asm_ld_hl_ixm4:
    ld l, (ix - 4)
    ld h, (ix - 3)
    ret
_netchesszx_asm_ld_hl_ixm8:
    ld l, (ix - 8)
    ld h, (ix - 7)
    ret
_netchesszx_asm_ld_bc_ix4:
    ld c, (ix + 4)
    ld b, (ix + 5)
    ret
_netchesszx_asm_ld_de_ix6:
    ld e, (ix + 6)
    ld d, (ix + 7)
    ret
; Custom COPT turns SDCC's 7-byte load of the first stack argument into
; CALL here. DE gets the word at caller SP+2; HL and flags end exactly as
; the inline "ld hl,2; add hl,sp; ld e,(hl); inc hl; ld d,(hl)".
_netchesszx_asm_ld_de_sp2:
    ld hl, 4
    add hl, sp
    ld e, (hl)
    inc hl
    ld d, (hl)
    ret
; Custom COPT turns any other "ld l,(ix+d); ld h,(ix+d+1)" into CALL here
; followed by DEFB d (signed). Returns past that byte with HL = word at IX+d;
; AF, BC, DE, IX, IY and the alternate set are kept. 6 bytes of stack.
_netchesszx_asm_ld_hl_ix_d:
    pop hl                              ; HL = address of d
    push de
    ld e, (hl)
    inc hl                              ; return address past d
    ex (sp), hl                         ; stack it, HL = caller DE
    push hl
    push af
    ld a, e
    rla
    sbc a, a
    ld d, a                             ; DE = d sign-extended
    push ix
    pop hl
    add hl, de
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    pop af
    pop de
    ret

; Custom COPT turns the 5-byte SDCC frame epilogue into JP here.
_netchesszx_asm_leave_ix:
    ld sp, ix
    pop ix
    ret

; Custom COPT turns the 8-byte inline frame prologue (used where HL carries a
; fastcall argument, so ___sdcc_enter_ix cannot run) into CALL here. Keeps
; HL, DE and BC; IX points at the saved IX exactly as the inline form.
_netchesszx_asm_enter_ix_hl:
    ex (sp), ix
    push ix
    ld ix, 2
    add ix, sp
    ret

; Fixed RESTORE RS state kernel. The event classifier has already proved
; frame[3] is '0' or '1' and the frame is 35 bytes. Normal SDCC/IY ABI:
; mask at SP+2, cache at SP+4, frame at SP+6. It returns the C action code
; REJECT=0, PARTIAL=1, COMPLETE=2, REACK=3. C owns every send/apply/EXIT.
_netchesszx_asm_restore_chunk_step:
    call netchesszx_load_stack_args2    ; DE = mask, BC = cache
    inc hl
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    push hl
    ld h, b
    ld l, c
    pop bc                              ; HL = cache, BC = frame
    ld a, (de)
    and 0x30                            ; APPLIED (bit 5) or RECEIVE (bit 4)
    jr z, restore_step_reject
    ; Both paths address the same cache half: frame[3] is '0' or '1'.
    push de
    ex af, af'
    inc bc
    inc bc
    inc bc
    ld a, (bc)
    sub '0'
    inc bc
    inc bc
    push af
    jr z, restore_step_offset_ready
    ld de, 30
    add hl, de
restore_step_offset_ready:
    ld d, b
    ld e, c                             ; DE = the frame's 30 bytes
    ex af, af'
    bit 5, a
    jr nz, restore_step_applied
    ex de, hl
    ld bc, 30
    ldir
    pop af
    inc a
    ld c, a
    pop de
    ld a, (de)
    or c
    ld (de), a
    and 3
    cp 3
    ld l, 1
    ret nz
    inc l
    ret

restore_step_applied:
    pop af
    ld b, 30
restore_step_equal_loop:
    ld a, (de)
    cp (hl)
    jr nz, restore_step_conflict
    inc de
    inc hl
    djnz restore_step_equal_loop
    pop de
    ld l, 3
    ret
restore_step_conflict:
    pop de
    xor a
    ld (de), a
restore_step_reject:
    ld l, 0
    ret

; Compact ACK/NACK builder. Golden wire vectors, including 0 and 65535, live in
; tests/spectrum/test_session_outgoing.c::test_ack_nack. The normal SDCC/IY ABI
; leaves the text pointer at SP+2. Build into the inactive transport scratch,
; then pass that pointer in HL to the session ACK sender's fastcall ABI.
_netchesszx_session_send_ack_move:
    ld bc, _NETCHESS_PROTO_ACK_PREFIX
    jr session_send_prefixed_text

_netchesszx_session_send_nack_move:
    ld bc, _NETCHESS_PROTO_NACK_PREFIX

session_send_prefixed_text:
    push bc
    call _spectrum_net_payload_scratch
    ex de, hl
    pop bc
    push de

    ld hl, 4
    add hl, sp
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    push hl
    call session_reply_copyz
    dec de
    pop bc
    call session_reply_copyz
    pop hl
    jp _netchesszx_session_send_ack_text

session_reply_copyz:
    ld a, (bc)
    inc bc
    ld (de), a
    inc de
    or a
    jr nz, session_reply_copyz
    ret

; Load the first two normal C stack arguments. CALL adds its own return
; address, so the first argument is at SP+4 here.
netchesszx_load_stack_args2:
    ld hl, 4
    add hl, sp
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld c, (hl)
    inc hl
    ld b, (hl)
    ret

; DIRECT assembles the role-owner parser on Classic and Next.
IFDEF NETCHESSZX_SPECTRANEXT
INCLUDE "asm/spectrum/direct_role_owner.inc"
ENDIF

_netchesszx_asm_proto_copy_token:
    scf
    jr cpb_load_args

_netchess_proto_copy_digits:
    or a

cpb_load_args:
    ex af, af'
    call netchesszx_load_stack_args2
    inc hl
    ld a, (hl)
    or a
    jr z, cpb_ret0
    push de
    push af
    ld a, (de)
    ld l, a
    inc de
    ld h, (de)
    ld d, b
    ld e, c
    pop af
    ld b, a
    dec b
    ld c, 0
    ex af, af'
    jr nc, cpb_digit_loop
    ld a, b
    or a
    jr z, cpb_done
cpb_token_loop:
    ld a, (hl)
    or a
    jr z, cpb_done
    cp ' '
    jr z, cpb_done
    ld (de), a
    inc de
    inc hl
    inc c
    djnz cpb_token_loop
    jr cpb_done

cpb_digit_loop:
    ld a, b
    or a
    jr z, cpb_done
    ld a, (hl)
    sub '0'
    cp 10
    jr nc, cpb_done
    add a, '0'
    ld (de), a
    inc de
    inc hl
    inc c
    djnz cpb_digit_loop

cpb_done:
    xor a
    ld (de), a
    pop de
    ld a, l
    ld (de), a
    inc de
    ld a, h
    ld (de), a
    ld l, c
    ret

cpb_ret0:
    ex af, af'
    ld l, 0
    ret

_netchess_proto_copy_rest:
    call netchesszx_load_stack_args2
    inc hl
    ld a, (hl)
    or a
    ret z
    dec a
    ld l, e
    ld h, d
    ld d, b
    ld e, c
    ld b, a
cprest_loop:
    ld a, b
    or a
    jr z, cprest_done
    ld a, (hl)
    or a
    jr z, cprest_done
    ld (de), a
    inc hl
    inc de
    djnz cprest_loop
cprest_done:
    xor a
    ld (de), a
    ret

; __z88dk_fastcall: HL=move, return HL=(to_index<<8)|from_index or $ffff.
; Clobbers AF/BC/HL and flags; preserves DE/IX/IY and the caller's stack.
_netchesszx_asm_move_parse_coords:
    ld a, (hl)
    sub 'a'
    cp 8
    jr nc, move_coords_invalid
    ld c, a
    inc hl
    ld a, '8'
    sub (hl)
    cp 8
    jr nc, move_coords_invalid
    rlca
    rlca
    rlca
    add a, c
    ld c, a
    inc hl
    ld a, (hl)
    sub 'a'
    cp 8
    jr nc, move_coords_invalid
    ld b, a
    inc hl
    ld a, '8'
    sub (hl)
    cp 8
    jr nc, move_coords_invalid
    rlca
    rlca
    rlca
    add a, b
    cp c
    jr z, move_coords_invalid
    ld h, a
    ld l, c
    ret
move_coords_invalid:
    ld hl, $ffff
    ret

_netchesszx_asm_move_syntax_ok:
    ld hl, 2
    add hl, sp
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld b, (hl)
    ld l, 0
    ld a, b
    cp 4
    jr z, mso_len_ok
    cp 5
    ret nz
mso_len_ok:
    ld a, (de)
    call mso_file
    ret nc
    inc de
    ld a, (de)
    call mso_rank
    ret nc
    inc de
    ld a, (de)
    call mso_file
    ret nc
    inc de
    ld a, (de)
    call mso_rank
    ret nc
    ld a, b
    cp 4
    jr z, mso_ret1
    inc de
    ld a, (de)
    cp 'b'
    jr z, mso_ret1
    cp 'n'
    jr z, mso_ret1
    sub 'q'
    cp 2
    ret nc
mso_ret1:
    inc l
    ret
mso_file:
    sub 'a'
    jr mso_coord
mso_rank:
    sub '1'
mso_coord:
    cp 8
    ret

IFDEF NETCHESSZX_SPECTRANEXT
_netchesszx_asm_put_timer_digit:
    ld hl, 2
    add hl, sp
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld b, (hl)
ENDIF
netchesszx_put_timer_digit_de_b:
    ld c, 0
ptd_loop:
    ld a, b
    cp 10
    jr c, ptd_store
    sub 10
    ld b, a
    inc c
    jr ptd_loop
ptd_store:
    ld a, c
    add a, '0'
    ld (de), a
    inc de
    ld a, b
    add a, '0'
    ld (de), a
    ret

_netchesszx_asm_timer_tick_one_second:
    call netchesszx_load_stack_args2
    inc hl
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
; DE = hours, BC = minutes, HL = seconds.
netchesszx_timer_tick_regs:
    ld a, (de)
    cp 99
    jr nz, ttos_inc_second
    ld a, (bc)
    cp 59
    jr nz, ttos_inc_second
    ld a, (hl)
    cp 59
    ret z
ttos_inc_second:
    inc (hl)
    ld a, (hl)
    cp 60
    ret c
    ld (hl), 0
    ld a, (bc)
    inc a
    ld (bc), a
    cp 60
    ret c
    xor a
    ld (bc), a
    ld a, (de)
    inc a
    ld (de), a
    ret

; Callee: pops p and out.
_netchess_mqtt_session_parse_u16_token:
    pop hl
    pop de                              ; DE = p
    ex (sp), hl                         ; HL = out, return address on top
    push hl
    ld hl, 0
    ld b, 0
mqtt_u16_loop:
    ld a, (de)
    sub '0'
    cp 10
    jr nc, mqtt_u16_done
    ld c, a
    ld a, h
    cp 0x19
    jr c, mqtt_u16_safe
    jr nz, mqtt_u16_fail
    ld a, l
    cp 0x99
    jr c, mqtt_u16_safe
    jr nz, mqtt_u16_fail
    ld a, c
    cp 6
    jr nc, mqtt_u16_fail
mqtt_u16_safe:
    push de
    ld d, h
    ld e, l
    add hl, hl
    add hl, hl
    add hl, de
    add hl, hl
    ld e, c
    ld d, 0
    add hl, de
    pop de
    inc de
    inc b
    jr mqtt_u16_loop
mqtt_u16_done:
    ld a, b
    or a
    jr z, mqtt_u16_fail
    pop bc
    ld a, l
    ld (bc), a
    inc bc
    ld a, h
    ld (bc), a
    ex de, hl
    ret
mqtt_u16_fail:
    pop bc
    ld hl, 0
    ret

_netchesszx_asm_line_has:
    ld de, _line_buf
line_has_loop:
    ld a, (hl)
    or a
    jr z, line_has_ret1
    ld c, a
    ld a, (de)
    cp c
    jr nz, line_has_ret0
    inc hl
    inc de
    jr line_has_loop
line_has_ret1:
    ld l, 1
    ret
line_has_ret0:
    ld l, 0
    ret
_netchesszx_asm_mqtt_strlen8:
    ld b, 0
mqtt_strlen8_loop:
    ld a, (hl)
    or a
    jr z, mqtt_strlen8_done
    inc hl
    inc b
    jr mqtt_strlen8_loop
mqtt_strlen8_done:
    ld l, b
    ret

; Only SpectraNext's C PUBLISH and SUBSCRIBE builders copy through here.
IFDEF NETCHESSZX_SPECTRANEXT
_netchesszx_asm_mqtt_copy:
    call netchesszx_load_stack_args2
    inc hl
    ld a, (hl)
    or a
    ret z
    push bc
    ld c, a
    ld b, 0
    pop hl
    ldir
    ret
ENDIF

; uint8_t netchess_text_is(text, token): nonzero only when text == token.
_netchess_text_is:
    ld a, 1
    jr after_prefix_mode
; const char *netchess_after_prefix(text, prefix): tail or NULL.
_netchess_after_prefix:
    xor a
after_prefix_mode:
    ; __z88dk_callee: take both arguments off the stack, A kept.
    pop hl
    pop de                              ; DE = text
    pop bc                              ; BC = prefix
    push hl
    ld h, a
after_prefix_loop:
    ld a, (bc)
    or a
    jr z, after_prefix_match
    ld l, a
    ld a, (de)
    cp l
    jr nz, after_prefix_fail
    inc de
    inc bc
    jr after_prefix_loop
after_prefix_match:
    ld a, h
    ex de, hl
    or a
    ret z
    ld a, (hl)                          ; whole text: the tail must be empty
    sub 1
    sbc a, a
    and 1
    ld l, a
    ret
after_prefix_fail:
    ld hl, 0
    ret

_netchesszx_asm_net_copy:
    ; Memmove semantics are valid for every net_copy caller.
_netchesszx_asm_net_move:
    call netchesszx_load_stack_args2
    inc hl
    push bc
    ld c, (hl)
    inc hl
    ld b, (hl)
    pop hl
    ld a, b
    or c
    ret z
    or a
    sbc hl, de
    jr c, nm_backward
    add hl, de
    ldir
    ret
nm_backward:
    add hl, de
    ex de, hl
    add hl, bc
    dec hl
    push hl
    ex de, hl
    add hl, bc
    dec hl
    pop de
    lddr
    ret

IFDEF NETCHESSZX_SDCC_IY
IFNDEF NETCHESSZX_SPECTRANEXT
; Pop one already-queued Classic/Next DIRECT payload without loading the cold
; DIRECT overlay. The caller stores destination/capacity in overlay context.
; Return L=link id. IY/IX and the caller's stack are preserved.
_netchesszx_asm_direct_pop:
    ld a, (_direct_rx_head)
    or a
    jr nz, direct_pop_not_first
    ld hl, _direct_rx_payload
    ld a, (_direct_rx_link)
    jr direct_pop_selected
direct_pop_not_first:
    dec a
    jr nz, direct_pop_third
    ld hl, _direct_rx_payload2
    ld a, (_direct_rx_link2)
    jr direct_pop_selected
direct_pop_third:
    ld hl, direct_rx_spill
    ld a, (direct_rx_spill + 48)
direct_pop_selected:
    push af
    ld a, (_spectrum_overlay_context + 2)
    or a
    jr z, direct_pop_advance
    ld c, a
    ld de, (_spectrum_overlay_context)
direct_pop_copy:
    dec c
    jr z, direct_pop_terminate
    ld a, (hl)
    or a
    jr z, direct_pop_terminate
    ld (de), a
    inc hl
    inc de
    jr direct_pop_copy
direct_pop_terminate:
    xor a
    ld (de), a
direct_pop_advance:
    ld hl, _direct_rx_count
    dec (hl)
    ld hl, _direct_rx_head
    inc (hl)
    ld a, (hl)
    cp 3
    jr c, direct_pop_done
    ld (hl), 0
direct_pop_done:
    pop af
    ld l, a
    ret
netchesszx_asm_direct_pop_end:
ENDIF
ENDIF
