; Classic RTC probe behind MQTT_TX entry 6, adapted from the proven SpecTalkZX
; chain: documented driver API, M_GETDATE, then direct DivTIESUS PCF8563 I2C.
; A hit leaves second/minute/hour at context offsets 0/1/2 and the FAT date at
; 3/4 (save names stamp it; the PCF8563 read already covers those bytes) and
; applies them; a miss returns L = 0. Next reads its RTC in mqtt_tx_ovl.c.
SECTION code_user

PUBLIC _mqtt_tx_rtc_clock_ovl
EXTERN _mqtt_tx_apply_clock_ovl

INCLUDE "asm/app/overlay_layout.inc"
CTX             EQU OVL_CONTEXT
CTX_FLAGS       EQU CTX + 6
ZXUNOADDR       EQU 0xfc3b
I2CREG          EQU 0xf8
I2CADDR_W       EQU 0xa2
I2CADDR_R       EQU 0xa3
SCL0SDA0        EQU 0
SCL0SDA1        EQU 1
SCL1SDA0        EQU 2
SCL1SDA1        EQU 3

_mqtt_tx_rtc_clock_ovl:
    call rtc_try_drvapi
    call c, rtc_try_getdate
    call c, rtc_try_pcf8563
    jp nc, _mqtt_tx_apply_clock_ovl
    ld l, 0
    ret

rtc_try_drvapi:
    push ix
    xor a
    ld b, a
    ld c, a
    ld d, a
    ld e, a
    ld h, a
    ld l, a
    push iy
    ld iy, 0x5c3a
    rst 8
    DEFB 0x92                   ; M_DRVAPI
    pop iy
    jr rtc_esx_epilogue

rtc_try_getdate:
    push ix
    push iy
    ld iy, 0x5c3a
    rst 8
    DEFB 0x8e                   ; M_GETDATE
    pop iy

rtc_esx_epilogue:
    pop ix
    ret c

rtc_decode_msdos:
    ld (CTX + 3), bc            ; FAT date as the ROM reports it
    ld a, b
    sub 88
    cp 24
    jr nc, rtc_fail
    ld a, c
    and 31
    jr z, rtc_fail
    ld h, b
    ld l, c
    add hl, hl
    add hl, hl
    add hl, hl
    ld a, h
    and 15
    jr z, rtc_fail
    cp 13
    jr nc, rtc_fail

    ld a, d
    and 0xf8
    rrca
    rrca
    rrca
    cp 24
    jr nc, rtc_fail
    ld (CTX + 2), a

    ld h, d
    ld l, e
    add hl, hl
    add hl, hl
    add hl, hl
    ld a, h
    and 63
    cp 60
    jr nc, rtc_fail
    ld (CTX + 1), a

    ld a, e
    and 31
    cp 30
    jr nc, rtc_fail
    add a, a
    ld (CTX), a
    ret

rtc_fail:
    scf
    ret

rtc_try_pcf8563:
    ld a, 1
rtc_pcf_mask_loop:
    ld (CTX_FLAGS), a
    push af
    call rtc_try_pcf8563_mask
    jr nc, rtc_pcf_mask_ok
    pop af
    add a, a
    jr nc, rtc_pcf_mask_loop
    scf
    ret
rtc_pcf_mask_ok:
    pop af
    or a
    ret

rtc_try_pcf8563_mask:
    ld bc, ZXUNOADDR
    ld a, I2CREG
    out (c), a
    inc b
    di

    call rtc_i2c_start
    ld a, I2CADDR_W
    call rtc_i2c_send_byte
    ld a, 2
    call rtc_i2c_send_byte

    call rtc_i2c_start
    ld a, I2CADDR_R
    call rtc_i2c_send_byte

    ld hl, CTX
    ld e, 6
rtc_pcf_read_ack:
    call rtc_i2c_read_byte
    ld (hl), a
    inc hl
    call rtc_i2c_ack
    dec e
    jr nz, rtc_pcf_read_ack

    call rtc_i2c_read_byte
    ld (hl), a
    call rtc_i2c_nack
    call rtc_i2c_stop
    jr rtc_pcf_validate

rtc_i2c_start:
    ld a, SCL1SDA1
    out (c), a
    ld a, SCL1SDA0
    out (c), a
    ret

rtc_i2c_stop:
    ld a, SCL0SDA0
    out (c), a
    ld a, SCL1SDA0
    out (c), a
    ld a, SCL1SDA1
    out (c), a
    ret

rtc_i2c_send_byte:
    scf
rtc_i2c_tx_bit:
    adc a, a
    jr z, rtc_i2c_nack
    call c, rtc_i2c_nack
    call nc, rtc_i2c_ack
    and a
    jr rtc_i2c_tx_bit

rtc_i2c_nack:
    ld d, SCL0SDA1
    jr rtc_i2c_clock_pulse
rtc_i2c_ack:
    ld d, SCL0SDA0
rtc_i2c_clock_pulse:
    out (c), d
    set 1, d
    out (c), d
    res 1, d
    out (c), d
    ret

rtc_i2c_read_byte:
    push hl
    push de
    ld e, 8
    ld h, 0
rtc_i2c_rx_bit:
    ld d, SCL0SDA1
    out (c), d
    ld d, SCL1SDA1
    out (c), d
    in d, (c)
    ld a, (CTX_FLAGS)
    and d
    add a, 0xff
    rl h
    ld d, SCL0SDA1
    out (c), d
    dec e
    jr nz, rtc_i2c_rx_bit
    ld a, h
    pop de
    pop hl
    ret

; Read (HL) & D, convert BCD to binary in A; C on invalid BCD or A >= E.
; Keeps DE and HL.
rtc_bcd_max:
    ld a, (hl)
    and d
    call rtc_bcd_to_bin
    ret c
    cp e
    ccf
    ret

rtc_bcd_store:
    call rtc_bcd_max
    ret c
    ld (hl), a
    inc hl
    ret

rtc_pcf_validate:
    ld hl, CTX
    ld a, (hl)
    rlca
    ret c                       ; VL bit 7 set -> fail
    ld de, 0x7f3c               ; mask 0x7f, < 60
    call rtc_bcd_store       ; sec (CTX + 0)
    ret c
    call rtc_bcd_store       ; min (CTX + 1)
    ret c
    ld de, 0x3f18               ; mask 0x3f, < 24
    call rtc_bcd_store       ; hour (CTX + 2)
    ret c
    ld e, 32                    ; mask 0x3f, 1..31
    call rtc_bcd_max
    ret c
    or a
    jr z, rtc_pcf_fail
    ld (hl), a                  ; validated day temporarily in CTX + 3
    inc hl
    inc hl
    ld de, 0x1f0d               ; mask 0x1f, 1..12
    call rtc_bcd_max
    ret c
    or a
    jr z, rtc_pcf_fail
    ld (hl), a                  ; validated month temporarily in CTX + 5
    inc hl
    ld de, 0xff24               ; mask 0xff, 24..35
    call rtc_bcd_max
    ret c
    cp 24
    jr c, rtc_pcf_fail
    ld hl, CTX + 3
    ld e, (hl)                  ; day
    inc hl
    inc hl
    ld d, (hl)                  ; month

    ; FAT date (year - 1980) << 9 | month << 5 | day over the raw day bytes.
    add a, 20
    add a, a
    ld c, a
    ld a, d
    rrca
    rrca
    rrca
    ld b, a
    and 1
    or c
    ld (CTX + 4), a
    ld a, b
    and 0xe0
    or e
    ld (CTX + 3), a
    xor a
    ret

rtc_pcf_fail:
rtc_bcd_fail:
    scf
    ret

rtc_bcd_to_bin:
    ld b, a
    and 0x0f
    cp 10
    jr nc, rtc_bcd_fail
    ld c, a
    ld a, b
    and 0xf0
    rrca
    rrca
    rrca
    rrca
    ld b, a
    add a, a
    add a, a
    add a, b
    add a, a
    add a, c
    or a
    ret
