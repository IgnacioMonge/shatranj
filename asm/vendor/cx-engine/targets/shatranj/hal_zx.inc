; ZX Spectrum inline HAL for Shatranj targets (0-diff vs original CX1.0/CX+1.0).
IFDEF TT_PAGE
MACRO CX_HAL_TT_PAGE_A
    defb 0xed,0x92,0x50           ; NEXTREG 0x50,A
ENDM
ENDIF

IFDEF DIVMMC_GAME_SP
    DEFINE CX_POLL_ROOT
ENDIF

MACRO CX_HAL_CLOCK_A
    ld a,(0x5c78)
ENDM

MACRO CX_HAL_CLOCK_HL
    ld hl,(0x5c78)
ENDM

MACRO CX_HAL_CLOCK_DE
    ld de,(0x5c78)
ENDM

MACRO CX_HAL_CLOCK_WRITE_HL
    ld (0x5c78),hl
ENDM

MACRO CX_HAL_ARM_LOCK
    di
ENDM

MACRO CX_HAL_ARM_UNLOCK
    ei
ENDM

; The nets are in divMMC banks 5 to 10 (nnc.inc); bank 14 holds the engine.
IFNDEF NNC_BASE
NNC_BASE        EQU 0x20          ; 8 KiB divMMC window at 0x2000..0x3FFF
ENDIF
IFNDEF NNC_AVOID_TRAP
NNC_AVOID_TRAP  EQU 1             ; keep 0x3D00..0x3DFF code-free (divMMC automap)
ENDIF
IFNDEF NNC_SLOT_BASE
NNC_SLOT_BASE   EQU 0x80 + NNC_BANK
ENDIF
IFNDEF NNC_CACHE_FIRST
NNC_CACHE_FIRST EQU 9             ; divMMC cache banks 9..10 (bit 0 flips 9->10->11)
ENDIF
IFNDEF NNC_CACHE_SLOT
NNC_CACHE_SLOT  EQU 0x80 + NNC_CACHE_FIRST
ENDIF
IFNDEF NNC_ENGINE_SLOT
NNC_ENGINE_SLOT EQU 0x8e          ; divMMC bank 14
ENDIF

IFDEF SPXN_NET_HAL
; Spectranext Option S1 NNC HAL: Page A (0x1000..0x1FFF) + Page B (0x2000..0x2FFF).
; Shadow-first SETPAGEA/B without DI/EI; 4 KiB cache lives in Page B only.
MACRO CX_HAL_NET_MAP
    call spxn_net_map
ENDM
MACRO CX_HAL_NET_NEXT
    ld a,(SPXN_NET_CUR)
    inc a
ENDM
MACRO CX_HAL_NET_CACHE_MAP
    ld a,(SPXN_NET_PAGES + 8)
    ld (SPXN_WIN_B),a
    call 0x3e36
ENDM
MACRO CX_HAL_NET_CACHE_RAW
    ld a,(SPXN_NET_PAGES + 8)
    ld (SPXN_WIN_B),a
    call 0x3e36
ENDM
MACRO CX_HAL_NET_RESTORE
    call spxn_net_restore
ENDM
MACRO CX_HAL_NET_THINK            ; Z if IM2 vectors to main RAM (0x6E6E), NZ if standalone 0x2121
    ld a,(SPXN_VECTORS * 256)
    cp 0x6e
ENDM
ELSE
MACRO CX_HAL_NET_MAP              ; A = 0x80 + bank: 14 the engine, others the net/cache
    ld (DIVMMC_GAME_SP-3),a       ; the bank THINK maps back after a pause
    out (0xe3),a
ENDM
MACRO CX_HAL_NET_NEXT             ; A = what maps the bank after the one CX_HAL_NET_MAP has mapped
    ld a,(DIVMMC_GAME_SP-3)
    inc a
ENDM
MACRO CX_HAL_NET_CACHE_MAP        ; A = cache bank index (0..1); map it and keep token in A
    add a,NNC_CACHE_SLOT
    CX_HAL_NET_MAP
ENDM
MACRO CX_HAL_NET_CACHE_RAW        ; B = NNC_CACHE_FIRST + index; map cache bank for wipe check
    ld a,b
    or 0x80
    CX_HAL_NET_MAP
ENDM
MACRO CX_HAL_NET_RESTORE          ; restore the engine's bank at 0x2000..0x3FFF
    ld a,NNC_ENGINE_SLOT
    CX_HAL_NET_MAP
ENDM
MACRO CX_HAL_NET_THINK            ; Z if interrupts may run while the net is mapped (THINK's vector is in main RAM)
    ld a,i
    cp 0xfe
ENDM
ENDIF

MACRO CX_HAL_TICK_IDLE skip_lbl, same_lbl
IFDEF DIVMMC_GAME_SP
    jr z,same_lbl
ELSE
    jr z,skip_lbl
ENDIF
ENDM

MACRO CX_HAL_SAMPLE_FRAME skip_lbl, same_lbl
IFDEF DIVMMC_GAME_SP
    jr skip_lbl
same_lbl:
    ld a,l
    and 3
    call z,cx_sample_frame
ENDIF
ENDM

MACRO CX_HAL_CHECK_ABORT_TICK skip_lbl, trace_lbl
    ld a,(cpu_keys)
    cp 0xff
IFDEF QCAP_IN_P14
    jp z,skip_lbl
ELSE
    jr z,skip_lbl
ENDIF
    in a,(0xfe)
    rra
    jr c,trace_lbl
    ld a,0xfe
    in a,(0xfe)
    rra
    jr c,trace_lbl
    ld a,(cpu_result)
    or a
    jp nz,cpu_return
ENDM

MACRO CX_HAL_CHECK_ABORT_ROOT cont_lbl
    ld a,(cpu_keys)
    in a,(0xfe)
    rra
    jr c,cont_lbl
    ld a,0xfe
    in a,(0xfe)
    rra
    jp nc,cpu_return
ENDM
