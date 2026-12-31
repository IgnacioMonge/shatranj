; Minimal-resident auto-updater coordinator and bridge (Classic & Next).
; Excluded from SpectraNext builds.

IFNDEF NETCHESSZX_SPECTRANEXT
PUBLIC _spectrum_update_on_boot
PUBLIC _spectrum_update_manual
PUBLIC _spectrum_update_take_notice
PUBLIC _spectrum_update_pulse

IFDEF NETCHESSZX_UPDATE_ENABLED
IF NETCHESSZX_UPDATE_ENABLED
EXTERN _spectrum_gui_about_visible_state
EXTERN _spectrum_gui_reset_logs
EXTERN _spectrum_overlay_loaded_id
EXTERN upd_boot_state

SECTION code_user
_spectrum_update_take_notice:
    ld hl, upd_boot_state
    ld a, (hl)
    res 7, (hl)
    rlca
    and 1
    ld l, a
    ret

; Software non-FLASH blink for Row 19 UPDATE (0x5A72..0x5A75):
; Locked to hardware 50 Hz FRAMES (0x5C78): 48 frames bright red (0x42),
; 16 frames black-on-black (0x00) on phase 0x30..0x3F.
; Leaves focused button (0x38) and ABOUT view untouched.
_spectrum_update_pulse:
    ld hl, upd_boot_state
    bit 1, (hl)
    ret z
    ld a, (_spectrum_gui_about_visible_state)
    or a
    ret nz
    ld a, (0x5a72)
    cp 0x38
    ret z
    ld a, (0x5c78)
    and 0x30
    cp 0x30
    ld a, 0x42
    jr nz, sup_fill
    xor a
sup_fill:
    ld hl, 0x5a72
    ld b, 4
sup_loop:
    ld (hl), a
    inc hl
    djnz sup_loop
    ret

IFDEF NETCHESSZX_NEXT_BANKING
INCLUDE "asm/next/extension_bank_layout.asm"
EXTERN nextreg_read

upd_next_fetch_page  EQU 78
upd_next_check_page  EQU 79
upd_next_verify_page EQU 80
upd_next_slot3       EQU 0x6000

_spectrum_update_on_boot:
    ld hl, upd_boot_state
    bit 0, (hl)
    ret nz
    set 0, (hl)
    xor a
    jr l_upd_dispatch

_spectrum_update_manual:
    ld a, l                             ; 1 = toggle auto, 2 = install

l_upd_dispatch:
    ld e, a                             ; E = mode (0=boot, 1=toggle, 2=install)
    push de
    ld a, 0xff
    ld (_spectrum_overlay_loaded_id), a
    ld a, 0x07
    call nextreg_read
    and 3
    pop de                              ; E = mode
    push af                             ; [saved_speed]
    DEFB 0xed, 0x91, 0x07, 3            ; 28 MHz for fast transfer and SHA-256

    ld hl, -512
    add hl, sp
    ld sp, hl
    push hl                             ; [raw_buf]

    ld a, e
    or a
    jr nz, l_upd_next_manual

    ld a, upd_next_check_page
    call l_upd_next_map3
    call upd_next_slot3 + 3             ; auto_is_off -> L
    ld a, l
    or a
    jr nz, l_upd_next_done

    ld a, upd_next_fetch_page
    call l_upd_next_map3
    pop hl
    push hl                             ; HL = raw_buf
    call upd_next_slot3                 ; upd_next_fetch_manifest -> HL = len
    ld a, h
    or l
    jr z, l_upd_next_done

    pop de
    push de                             ; DE = raw_buf, HL = len
    ld a, upd_next_check_page
    call l_upd_next_map3
    call upd_next_slot3                 ; upd_next_check_boot
    jr l_upd_next_done

l_upd_next_manual:
    ld a, upd_next_check_page
    call l_upd_next_map3
    call upd_next_slot3 + 9             ; _upd_confirm_yn -> L = 1 (Y) / 0 (N/BREAK)
    ld a, l
    or a
    jr z, l_upd_next_done

    ld a, upd_next_fetch_page
    call l_upd_next_map3
    pop hl
    push hl                             ; HL = raw_buf
    call upd_next_slot3 + 6             ; _upd_next_fetch_install -> HL = len
    ld a, h
    or l
    jr nz, l_upd_next_parse
    pop hl
    push hl
    ld l, (hl)                          ; L = failure rc stashed in raw_buf[0]
    jr l_upd_next_verify

l_upd_next_parse:
    pop de
    push de                             ; DE = raw_buf, HL = len
    ld a, upd_next_check_page
    call l_upd_next_map3
    call upd_next_slot3 + 6             ; _upd_next_parse_install -> L = UPDATE_RC_*
    ld a, l
    cp 3                                ; UPDATE_RC_OK
    jr nz, l_upd_next_verify

    ld a, upd_next_fetch_page
    call l_upd_next_map3
    call upd_next_slot3 + 3             ; _upd_next_download_file -> L = download rc

l_upd_next_verify:
    ld a, upd_next_verify_page
    call l_upd_next_map3
    call upd_next_slot3                 ; L = rc

l_upd_next_done:
    DEFB 0xed, 0x91, 0x51, next_extension_page
    pop hl
    ld hl, 512
    add hl, sp
    ld sp, hl
    pop af
    DEFB 0xed, 0x92, 0x07               ; restore pre-update CPU speed
    jp _spectrum_gui_reset_logs

l_upd_next_map3:
    DEFB 0xed, 0x92, 0x53               ; NEXTREG 0x53, A (MMU3)
    DEFB 0xed, 0x91, 0x51, next_extension_page
    ret
ELSE
INCLUDE "asm/esxdos/classic_dat.inc"

EXTERN ovl_dat_read
EXTERN computer_prepare_window, computer_restore_window

upd_classic_org EQU 0x9000

_spectrum_update_on_boot:
    ld hl, upd_boot_state
    bit 0, (hl)
    ret nz
    set 0, (hl)
    ld l, 0

_spectrum_update_manual:
    push hl                             ; L = mode (0=boot, 1=toggle, 2=install)
    call computer_prepare_window
    ld hl, classic_upd_dat
    ld de, upd_classic_org
    ld bc, classic_upd_slot
    call ovl_dat_read
    pop hl                              ; L = mode (preserves CF)
    call nc, upd_classic_org
    call computer_restore_window
    jp _spectrum_gui_reset_logs
ENDIF
ELSE
SECTION code_user
_spectrum_update_take_notice:
    ld l, 0
    ret
_spectrum_update_on_boot:
_spectrum_update_manual:
_spectrum_update_pulse:
    ret
ENDIF
ELSE
SECTION code_user
_spectrum_update_take_notice:
    ld l, 0
    ret
_spectrum_update_on_boot:
_spectrum_update_manual:
_spectrum_update_pulse:
    ret
ENDIF

ENDIF
