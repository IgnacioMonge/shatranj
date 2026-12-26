SECTION code_user

; SpectraNext DIRECT: the data phase only. Listen, connect, accept and the
; MATCH lobby are in LINK (entry_link_spectranext.asm, SPECTRUM_OVL_LINK).
EXTERN _direct_read_payload_ovl
EXTERN _direct_send_text_ovl
EXTERN _direct_close_ovl
EXTERN _direct_handshake_ovl
EXTERN netchesszx_load_stack_args2
EXTERN _spxn_poll
EXTERN _spxn_recv
EXTERN _net_wait_frame
PUBLIC _direct_close_wait_ovl
PUBLIC _netchesszx_asm_direct_parse_role_owner

    DEFB 4
    DW _direct_read_payload_ovl
    DW _direct_send_text_ovl
    DW _direct_close_wait_ovl
    DW _direct_handshake_ovl

INCLUDE "asm/spectrum/direct_role_owner.inc"

; ctx[0] is the bounded BYE close wait. The recv staging area is the same
; inactive MQTT buffer as direct_ovl.c; test_direct_close_wait.py binds it.
_direct_close_wait_ovl:
    ld b, (hl)
    ld a, b
    or a
    jr z, direct_close_wait_done
direct_close_wait_poll:
    push bc
    call _spxn_poll
    bit 7, h
    jr nz, direct_close_wait_stop
    ld a, l
    and 0x82                 ; POLLNVAL | POLLHUP
    jr nz, direct_close_wait_stop
    bit 2, l                 ; POLLIN grants one recv
    jr z, direct_close_wait_frame
    ld hl, 160
    push hl
    ld hl, 0x652d
    push hl
    call _spxn_recv          ; callee pops (buffer, capacity)
    dec hl
    bit 7, h
    jr nz, direct_close_wait_stop
direct_close_wait_frame:
    call _net_wait_frame
    pop bc
    djnz direct_close_wait_poll
direct_close_wait_done:
    jp _direct_close_ovl
direct_close_wait_stop:
    pop bc
    jr direct_close_wait_done
direct_close_wait_end:
