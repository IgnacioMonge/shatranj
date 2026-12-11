; Reusable descriptor-driven top option bar (`taboption`).
;
; Descriptor format (`taboption_menu`, changeable via `_taboption_set_menu`):
;   +0: DEFB tab_count          ; number of tabs in the menu
;   +1: DEFW general_labels_ptr ; NUL-terminated general tab labels back-to-back
;   +3: DEFW sub_labels_ptr     ; 5-char child labels per group tab (root is copied
;                               ; from general_labels_ptr and space-padded to 5)
;   +5: DEFB sub_count[tab_count] ; 0 = direct callback tab, N >= 1 = group tab
;   +5+tab_count: DEFW callbacks[...] ; 1 callback per direct tab, N per group tab

PUBLIC _taboption_set_menu
PUBLIC _spectrum_gui_hide_menu
PUBLIC _spectrum_gui_handle_menu_key
PUBLIC taboption_menu_ptr
PUBLIC taboption_find_tab
PUBLIC taboption_menu
PUBLIC _taboption_menu
DEFC _taboption_menu = taboption_menu

INCLUDE "asm/app/board3d_caps.inc"

IFNDEF NETCHESSZX_TABOPTION_STANDALONE
EXTERN _fileui_open
EXTERN _menu_disconnect
EXTERN _menu_reset
EXTERN _menu_takeback
EXTERN _menu_draw
EXTERN _menu_resign
EXTERN _menu_note
EXTERN _menu_flip
IFDEF NETCHESSZX_BOARD_3D
EXTERN _menu_view
ENDIF
EXTERN _menu_theme
EXTERN _menu_asset
EXTERN _menu_hints
EXTERN _game_stats_open
EXTERN _help_open
EXTERN _about_open
EXTERN _netchesszx_audio_mute
EXTERN _spectrum_audio_cue
EXTERN _spectrum_gui_notify_msg
ENDIF

_taboption_set_menu:
    ld (taboption_menu_ptr),hl
    xor a
    ld l,a
    ld h,a
    ld (taboption_focus_addr),hl
    ret

_spectrum_gui_hide_menu:
    ld hl,taboption_visible_addr
    ld a,(hl)
    or a
    ret z
    xor a
    ld (hl),a
    ld l,a
    jp _spectrum_render_menu

_netchesszx_asm_menu_roll:
    push ix
    ld a,h
    or 0x20
    ld (timer_roll_buffer),a
    ld a,l
    push hl
    ld hl,-6
    add hl,sp
    ld sp,hl
    rrca
    rrca
    rrca
    rrca
    and 15
    ld de,taboption_cache
    call taboption_copy_label
    ld hl,6
    add hl,sp
    ld a,(hl)
    and 15
    ld hl,0
    add hl,sp
    ex de,hl
    push de
    call taboption_copy_label
    ld a,(taboption_focus_addr)
    call taboption_find_tab
    ld b,5
    pop hl
    ld de,mr_after_tr
    push de
    push ix
    ld ix,timer_roll_buffer
    ld de,taboption_cache
    ld a,0x42
    jp tr_start
mr_after_tr:
    ld hl,8
    add hl,sp
    ld sp,hl
    pop ix
    ret

; Copy 5-char label for local item A (0 = focused root label space-padded to 5,
; 1..sub_count = sub_labels[d + A - 1]) into DE.
taboption_copy_label:
    or a
    jr z,tcl_root
    push af
    push de
    call taboption_focus_info
    ld a,d
    pop de
    pop bc
    add a,b
    dec a
    ld l,a
    ld h,0
    ld b,h
    ld c,l
    add hl,hl
    add hl,hl
    add hl,bc
    ex de,hl
    push hl
    ld hl,(taboption_menu_ptr)
    inc hl
    inc hl
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    add hl,de
    pop de
    ld bc,5
    ldir
    ret
tcl_root:
    push de
    ld hl,(taboption_menu_ptr)
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld a,(taboption_focus_addr)
    ld b,a
    inc b
    dec b
    jr z,tcl_root_copy
tcl_root_skip:
    ld a,(hl)
    inc hl
    or a
    jr nz,tcl_root_skip
    djnz tcl_root_skip
tcl_root_copy:
    pop de
    ld b,5
tcl_pad_loop:
    ld a,(hl)
    or a
    jr nz,tcl_pad_char
    ld a,' '
    jr tcl_pad_store
tcl_pad_char:
    inc hl
tcl_pad_store:
    ld (de),a
    inc de
    djnz tcl_pad_loop
    ret

_spectrum_gui_handle_menu_key:
_netchesszx_asm_menu_key:
    ld a,l
    cp 0x90
    jr nz,taboption_key_visible
    ld a,(_spectrum_gui_about_visible_state)
    or a
    ret nz
    jr taboption_key_toggle
taboption_key_visible:
    ld a,(taboption_visible_addr)
    or a
    ret z
    call _netchesszx_setup_nav_key_alias
    ld a,l
    cp 0x81
    jr c,taboption_key_enter_test
    sub 0x81
    cp 4
    jr nc,taboption_key_zero
    cp 2
    jr c,taboption_key_roll
    sub 2
    jr taboption_key_move
taboption_key_enter_test:
    cp 13
    jp z,taboption_key_enter
    cp 32
    jp z,taboption_key_enter
    jr taboption_key_zero

taboption_key_toggle:
    ld a,(taboption_visible_addr)
    xor 1
    ld (taboption_visible_addr),a
    jr z,taboption_key_render_zero
    call taboption_audio_label
    call taboption_select_root
    ld a,(taboption_focus_addr)
    inc a
; Focus landed on a tab: a group rolls straight into its first action, the
; mirror of the roll back to its label when focus leaves.
taboption_key_render_enter:
    ld l,a
    call _spectrum_render_menu
    ld a,1
    jr taboption_key_roll
taboption_key_render_zero:
    ld l,a
    call _spectrum_render_menu
    jr taboption_key_zero

taboption_key_move:
    push af
    ld a,2
    call taboption_key_roll
    call taboption_focus_info
    pop af
    ld a,(taboption_focus_addr)
    ld c,a
    jr nz,taboption_key_move_right
    dec a
    jp p,taboption_key_moved
    ld a,b
    dec a
    jr taboption_key_moved
taboption_key_move_right:
    inc a
    cp b
    jr c,taboption_key_moved
    xor a
taboption_key_moved:
    ld (taboption_focus_addr),a
    ld b,a
    ld a,c
    add a,a
    add a,a
    add a,a
    or b
    or 0x80
    push af
    call taboption_select_root
    pop af
    jr taboption_key_render_enter

taboption_key_zero:
    ld l,0
    ret

taboption_key_roll:
    push af
    call taboption_focus_info
    pop hl
    inc c
    dec c
    jr z,taboption_key_zero
    ld a,(taboption_item_addr)
    ld b,a
    bit 1,h
    jr z,taboption_key_roll_ud
    or a
    jr z,taboption_key_zero
    xor a
    ld h,0x41
    jr taboption_key_roll_next
taboption_key_roll_ud:
    dec h
    ld h,1
    jr z,taboption_key_roll_down
    ld h,0x41
    dec a
    jr nz,taboption_key_roll_next
    ld a,c
    jr taboption_key_roll_next
taboption_key_roll_down:
    cp c
    jr c,taboption_key_roll_inc
    xor a
taboption_key_roll_inc:
    inc a
taboption_key_roll_next:
    ld c,a
    ld a,b
    rlca
    rlca
    rlca
    rlca
    or c
    ld l,a
taboption_key_roll_phase:
    push hl
    call _netchesszx_asm_menu_roll
    pop hl
    inc h
    ld a,h
    and 7
    cp 5
    jr z,taboption_key_roll_done
    push hl
    call _spectrum_frame_wait
    call _spectrum_uart_background_pump
    pop hl
    jr taboption_key_roll_phase
taboption_key_roll_done:
    ld a,l
    and 15
    ld (taboption_item_addr),a
    jr taboption_key_zero

taboption_key_enter:
    call taboption_focus_info
    ld a,c
    or a
    jr z,tke_idx
    ld a,(taboption_item_addr)
    dec a
tke_idx:
    add a,e
    add a,a
    add a,b
    add a,5
    ld e,a
    ld d,0
    ld hl,(taboption_menu_ptr)
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    push de
    call _spectrum_gui_hide_menu
    ld hl,taboption_key_zero
    ex (sp),hl
    jp (hl)

taboption_select_root:
    call taboption_focus_info
    xor a
    ld (taboption_item_addr),a
    ret

; Output:
;   B = tab_count
;   C = sub_count of focused tab
;   D = child_label_base of focused tab (0-based in sub_labels_ptr)
;   E = base callback index of focused tab
taboption_focus_info:
    ld hl,(taboption_menu_ptr)
    ld b,(hl)
    ld de,5
    add hl,de
    ld e,d
    ld a,(taboption_focus_addr)
    cp b
    jr c,tfi_focus_ok
    xor a
    ld (taboption_focus_addr),a
tfi_focus_ok:
    ld c,a
    inc c
    jr tfi_next
tfi_loop:
    ld a,(hl)
    or a
    jr z,tfi_direct
    add a,d
    ld d,a
    ld a,(hl)
    DEFB 0xfe
tfi_direct:
    inc a
    add a,e
    ld e,a
    inc hl
tfi_next:
    dec c
    jr nz,tfi_loop
    ld c,(hl)
    ret

; Input: A = tab index
; Output: Carry = 1 if A < tab_count, B = len, C = start_col
taboption_find_tab:
    ld hl,(taboption_menu_ptr)
    cp (hl)
    ret nc
    ld d,a
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld c,NETCHESSZX_MENU_FILE_TEXT_COL
tft_tab:
    ld b,0
tft_len:
    ld a,(hl)
    inc hl
    or a
    jr z,tft_eol
    inc b
    jr tft_len
tft_eol:
    ld a,d
    or a
    scf
    ret z
    ld a,b
    inc a
    add a,c
    ld c,a
    dec d
    jr tft_tab

; THEME's last action switches the audio cues (asm/spectrum/audio.asm). Its
; label names the switch: MUTE while they play, SOUND while they are off.
; Turning them on rings MOVE; turning them off shows SOUND OFF, an INFO
; notice. SAVE in Setup keeps the choice.
audio_cue_move EQU 0
audio_msg_off EQU 63                    ; SPECTRUM_GUI_MSG_AUDIO_OFF
taboption_audio_slot EQU 11             ; after VIEW

taboption_menu_audio:
    ld hl,_netchesszx_audio_mute
    ld a,(hl)
    xor 1
    ld (hl),a
    ld hl,audio_msg_off                 ; H = SPECTRUM_GUI_MSG_KIND_INFO
    jp nz,_spectrum_gui_notify_msg
    ld l,audio_cue_move
    jp _spectrum_audio_cue

; Writes that label when the menu opens, so it follows Setup and the loaded
; config too: nothing else changes SOUND while the menu is open.
taboption_audio_label:
    ld a,(_netchesszx_audio_mute)
    ld hl,taboption_audio_labels
    ld bc,5
    or a
    jr z,taboption_audio_label_copy
    add hl,bc
taboption_audio_label_copy:
    ld de,taboption_game_sub_labels + 5 * taboption_audio_slot
    ldir
    ret

taboption_audio_labels:
    DEFM "MUTE SOUND"

taboption_menu_ptr:
    DEFW taboption_menu

taboption_menu:
    DEFB 6
    DEFW taboption_game_labels
    DEFW taboption_game_sub_labels
IFDEF NETCHESSZX_BOARD_3D
    DEFB 0, 2, 4, 6, 0, 2
ELSE
    DEFB 0, 2, 4, 4, 0, 2
ENDIF
    DEFW _fileui_open
    DEFW _menu_disconnect, _menu_reset
    DEFW _menu_takeback, _menu_draw, _menu_resign, _menu_note
    DEFW _menu_theme, _menu_asset, _menu_hints, _menu_flip
IFDEF NETCHESSZX_BOARD_3D
    DEFW _menu_view
    DEFW taboption_menu_audio
ENDIF
    DEFW _game_stats_open
    DEFW _help_open, _about_open
