; HL is NUL-terminated IPv4 text. CONFIG uses a two-byte stack local and
; returns L; SETUP uses its existing scratch and returns A/flags.
    ld b, 4
ip_segment:
    push bc
; The parser pops its arguments; a copy of the segment start comes back.
IFDEF CONFIG_IP_STACK
    ld de, 0
    push de
    ex de, hl
    add hl, sp
    push de
    push hl
    push de
ELSE
    push hl
    ld de, su_scratch
    push de
    push hl
ENDIF
    call _netchess_mqtt_session_parse_u16_token
    pop de
    pop bc
    ld a, h
    or l
    jr z, ip_fail_pending
    sbc hl, de
    ld a, h
    or a
    jr nz, ip_fail_pending
    ld a, l
    cp 4
    jr nc, ip_fail_pending
    add hl, de
IFDEF CONFIG_IP_STACK
    ld a, b
    or a
    pop bc
ELSE
    ld a, (su_scratch + 1)
    or a
ENDIF
    jr nz, ip_fail
    dec b
    jr z, ip_end
    ld a, (hl)
    cp '.'
    jr nz, ip_fail
    inc hl
    jr ip_segment
ip_end:
    ld a, (hl)
    or a
    jr nz, ip_fail
IFDEF CONFIG_IP_STACK
    ld l, 1
ELSE
    inc a
ENDIF
    ret
ip_fail_pending:
IFDEF CONFIG_IP_STACK
    pop bc
ENDIF
ip_fail:
IFDEF CONFIG_IP_STACK
    ld l, 0
ELSE
    xor a
ENDIF
    ret
