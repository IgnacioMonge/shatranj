SECTION code_user

PUBLIC _gui_log_add_move_ovl_entry
PUBLIC _gui_log_add_chat_ovl_entry
PUBLIC _gui_log_notify_msg_ovl_entry
PUBLIC _gui_log_remove_last_move_ovl_entry
PUBLIC _gui_log_animate_board_ovl_entry
PUBLIC _gui_log_morph_board_ovl_entry
PUBLIC _gui_log_restore_side_panels_ovl_entry
PUBLIC _gui_log_apply_move_ovl_entry
PUBLIC _gui_log_add_chat_ovl
PUBLIC _gui_log_copy_move
PUBLIC _gui_log_parse_ply
PUBLIC _clear_move_line
PUBLIC _scroll_move_lines
PUBLIC _move_line_at
IFDEF NETCHESSZX_NEXT
EXTERN _spectrum_render_chat_at
ELSE
PUBLIC _spectrum_render_move_at
ENDIF

EXTERN _gui_log_add_move_ovl
EXTERN _gui_log_remove_last_move_ovl
EXTERN _chat_line_count
EXTERN _spectrum_gui_notify
EXTERN _spectrum_gui_notify_persistent
EXTERN _notify_internal
EXTERN _gui_log_animate_board_ovl
EXTERN _gui_log_morph_board_ovl
EXTERN _gui_log_restore_side_panels_ovl
IFDEF NETCHESSZX_SPECTRANEXT
EXTERN _gui_log_apply_move_ovl
ENDIF
IFDEF NETCHESSZX_CLASSIC_BOOT
EXTERN _spectrum_gui_about_visible_state
EXTERN _netchesszx_asm_move_parse_coords
EXTERN _spectrum_gui_redraw_square
EXTERN _spectrum_gui_flash_square
ENDIF
IFDEF NETCHESSZX_NEXT_BANKING
EXTERN _spectrum_render_chat_scroll
ENDIF
EXTERN _spectrum_audio_cue
EXTERN _netchesszx_local_color
EXTERN _setup_restart_requested
audio_cue_offer EQU 4        ; AUDIO_CUE_OFFER
audio_cue_chat EQU 5         ; AUDIO_CUE_CHAT

chat_clock_line_src EQU 0x5e92
chat_rows EQU 9              ; NETCHESSZX_CHAT_ROWS
chat_slot EQU 28             ; NETCHESSZX_CHAT_SLOT_SIZE
; lowram_map.h asserts the chat log ends where the clock text starts.
chat_lines EQU chat_clock_line_src - chat_rows * chat_slot
move_lines EQU chat_lines - 7 * 32
INCLUDE "asm/app/overlay_layout.inc"
INCLUDE "asm/app/board3d_caps.inc"
gui_log_msg_scratch EQU OVL_SCRATCH
gui_log_msg_count EQU 66     ; SPECTRUM_GUI_MSG_COUNT

    DEFB 8
    DW _gui_log_add_move_ovl_entry
    DW _gui_log_add_chat_ovl_entry
    DW _gui_log_notify_msg_ovl_entry
    DW _gui_log_remove_last_move_ovl_entry
    DW _gui_log_animate_board_ovl_entry
    DW _gui_log_morph_board_ovl_entry
    DW _gui_log_restore_side_panels_ovl_entry
    DW _gui_log_apply_move_ovl_entry

DEFC _gui_log_add_move_ovl_entry = _gui_log_add_move_ovl

DEFC _gui_log_notify_msg_ovl_entry = _gui_log_notify_msg_ovl

DEFC _gui_log_remove_last_move_ovl_entry = _gui_log_remove_last_move_ovl

DEFC _gui_log_animate_board_ovl_entry = _gui_log_animate_board_ovl
DEFC _gui_log_morph_board_ovl_entry = _gui_log_morph_board_ovl
DEFC _gui_log_restore_side_panels_ovl_entry = _gui_log_restore_side_panels_ovl
IFDEF NETCHESSZX_SPECTRANEXT
_gui_log_apply_move_ovl_entry:
    jp _gui_log_apply_move_ovl
ELSE
IFDEF NETCHESSZX_CLASSIC_BOOT
; Classic GUI_LOG entry 7: repaint moved/captured/castling squares and flash
; destination, matching gui_log_apply_move_ovl / chess_move_view.inc.
; Entry: HL = _spectrum_overlay_context (+0..1 = move ptr). Preserves IX, IY.
_gui_log_apply_move_ovl_entry:
    ld a, (_spectrum_gui_about_visible_state)
    or a
    jr nz, glam_done
    ld e, (hl)
    inc hl
    ld d, (hl)
    ex de, hl
    call _netchesszx_asm_move_parse_coords
    ld a, h
    and l
    inc a
    jr z, glam_done
    push hl
    ld a, l
    call glam_idx_bc
    call glam_redraw_bc
    pop hl
    push hl
    ld a, h
    call glam_idx_bc
    push bc
    call glam_redraw_bc
    pop bc
    push bc
    call _spectrum_gui_flash_square
    pop bc
    pop hl
    push hl
    ld e, h
    ld d, 0
    ld hl, 0x5f60                       ; NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR
    add hl, de
    ld a, (hl)
    pop hl
    and 0xdf
    cp 0x50
    jr z, glam_pawn
    cp 0x4b
    jr nz, glam_done
    ld a, l
    and 7
    cp 4
    jr nz, glam_done
    ld a, l
    xor h
    and 0x38
    jr nz, glam_done
    ld a, b
    ld b, 7
    ld e, 5
    cp 6
    jr z, glam_rook
    cp 2
    jr nz, glam_done
    ld b, 0
    ld e, 3
glam_rook:
    push de
    push bc
    call glam_redraw_bc
    pop bc
    pop de
    ld b, e
    call glam_redraw_bc
    jr glam_done
glam_pawn:
    ld a, l
    xor h
    and 7
    jr z, glam_done
    ld e, b
    ld a, l
    call glam_idx_bc
    ld b, e
    call glam_redraw_bc
glam_done:
    ld hl, 1
    ret
glam_idx_bc:
    ld c, a
    and 7
    ld b, a                             ; B = col (high byte of pushed word)
    ld a, c
    rrca
    rrca
    rrca
    and 7
    ld c, a                             ; C = row (low byte of pushed word)
    ret
glam_redraw_bc:
    push bc
    call _spectrum_gui_redraw_square
    pop bc
    ret
ELSE
_gui_log_apply_move_ovl_entry:
    ld hl, 1
    ret
ENDIF
ENDIF

_gui_log_notify_msg_ovl:
    ld a, (hl)
    ld b, a
    inc hl
    ld c, (hl)
    ld l, 0
    cp gui_log_msg_count
    ret nc
    ; The peer's Y/N requests ring OFFER, each time the prompt is shown.
    push bc
    ld hl, gui_log_offer_ids
    ld bc, gui_log_offer_ids_end - gui_log_offer_ids
    cpir
    ld l, audio_cue_offer
    call z, _spectrum_audio_cue
    pop bc
    push bc
    ld hl, gui_log_msg_blob
    inc b
    jr gui_log_msg_countdown
gui_log_msg_find:
    ld a, (hl)
    inc hl
    or a
    jr nz, gui_log_msg_find
gui_log_msg_countdown:
    djnz gui_log_msg_find
gui_log_msg_decode:
    ld de, gui_log_msg_scratch
gui_log_msg_decode_next:
    ld a, (hl)
    inc hl
    or a
    jp m, gui_log_msg_expand
    ld (de), a
    inc de
    jr nz, gui_log_msg_decode_next
    pop bc
    ld hl, gui_log_msg_scratch
    ld a, (_setup_restart_requested)
    and 4
    jr z, gui_log_notify_kind
    ; GAME: CPU has no opponent to ask and no chat.
    ld a, b
    cp 59                       ; SPECTRUM_GUI_MSG_TYPE_MOVE_CHAT
    jr nz, gui_log_notify_cpu_reset
    xor a
    ld (gui_log_msg_scratch + 13), a    ; ends after "Type move/cmd"
gui_log_notify_cpu_reset:
    cp 9                        ; SPECTRUM_GUI_MSG_RESET_CONFIRM
    jr nz, gui_log_notify_kind
    ASSERT (gui_log_msg_scratch & 255) + 8 < 256
    ld l, (gui_log_msg_scratch & 255) + 8   ; skips "REQUEST "
gui_log_notify_kind:
    ld a, c
    cp 2
    jr z, gui_log_notify_wait
    jr nc, gui_log_notify_timed
gui_log_notify_ready:
    push af
    inc sp
    push hl
    call _spectrum_gui_notify
    pop af
    inc sp
    jr gui_log_notify_done
gui_log_notify_wait:
    call _spectrum_gui_notify_persistent
    jr gui_log_notify_done
gui_log_notify_timed:
    ; SUCCESS (3): notify_internal(text, 0, 1, 250)
    ; ERROR_BRIEF (4): notify_internal(text, 1, 0, 250)
    sub 3
    ld e, a
    xor 1
    ld d, a
    ld a, 250
    push af
    inc sp
    push de
    push hl
    call _notify_internal
    pop hl
    pop de
    inc sp
gui_log_notify_done:
    ld l, 1
    ret
gui_log_msg_expand:
    push hl
    and 0x7f
    ld b, a
    ld hl, gui_log_msg_dictionary
    jr z, gui_log_msg_token
gui_log_msg_seek_token:         ; each dictionary word ends with bit 7 set
    bit 7, (hl)
    inc hl
    jr z, gui_log_msg_seek_token
    djnz gui_log_msg_seek_token
gui_log_msg_token:
    ld a, (hl)
    inc hl
    rlca
    srl a                       ; bit 7 to carry, character in A
    ld (de), a
    inc de
    jr nc, gui_log_msg_token
    pop hl
    jr gui_log_msg_decode_next

; SPECTRUM_GUI_MSG_* ids of the peer's requests and the resume offer.
gui_log_offer_ids:
    DEFB 10, 11, 17, 22, 32, 47
gui_log_offer_ids_end:
DEFC _gui_log_add_chat_ovl_entry = _gui_log_add_chat_ovl

; Word-wraps ctx text into chat rows: row 0 holds who, the clock and text
; from column 7, later rows text from column 1; text stops before column 25
; and rows are zeroed first, so each stays NUL-terminated. A word that does
; not fit after a space moves to the next row; a first word too long for its
; row is split there. Callers pass who 'W' or 'B' (maybe | 0x80), never 0, so
; a zero who marks a continuation row. Byte-for-byte the C it replaces
; (tests/spectrum/gui_log_chat_vector.asm).
_gui_log_add_chat_ovl:
    ld a, (_setup_restart_requested)
    and 4                       ; ANALYSIS takes the CHAT panel
    jr z, gui_log_chat_enabled
    ld l, 1
    ret
gui_log_chat_enabled:
IFDEF NETCHESSZX_SDCC_IY
IFNDEF NETCHESSZX_SPECTRANEXT
    ; The sdcc_iy build preserves the shared live-interrupt IY contract while
    ; chat render/scroll runs; SpectraNext retains its separate policy.
    ei
ENDIF
ENDIF
    ; A chat line from the peer (who is its plain side letter; events carry
    ; bit 7, local lines our letter, notes 'C') rings CHAT first.
    ld a, (_netchesszx_local_color)
    or a
    ld a, 'B'
    jr z, gui_log_chat_peer
    ld a, 'W'
gui_log_chat_peer:
    cp (hl)
    jr nz, gui_log_chat_add
    push hl
    ld l, audio_cue_chat
    call _spectrum_audio_cue
    pop hl
gui_log_chat_add:
    ld c, (hl)              ; who
    inc hl
    ld e, (hl)
    inc hl
    ld d, (hl)              ; text
    inc hl
    inc hl
    ld b, (hl)              ; render
    ex de, hl
chat_new_row:               ; HL = text, B = render, C = who (0 after row 0)
    push hl
    push bc
    ld hl, _chat_line_count
    ld a, (hl)
    cp chat_rows
    jr c, chat_row_free
    ld de, chat_lines
    ld hl, chat_lines + chat_slot
    ld bc, (chat_rows - 1) * chat_slot
    ldir
    pop bc
    push bc
    inc b
    dec b
    call nz, _spectrum_render_chat_scroll
    ld a, chat_rows - 1
    jr chat_row_at
chat_row_free:
    inc (hl)
chat_row_at:
    ld hl, chat_lines - chat_slot
    ld de, chat_slot
    inc a
chat_row_seek:
    add hl, de
    dec a
    jr nz, chat_row_seek
    ld d, h
    ld e, l
    ld b, chat_slot
chat_row_clear:
    ld (hl), a
    inc hl
    djnz chat_row_clear
    pop bc
    pop hl
    ld a, c
    ld c, 0
    push bc                 ; render, who 0 for the next rows
    push de                 ; row
    ld (de), a
    inc de
    ld b, 24                ; room: columns 1..24
    or a
    jr z, chat_skip
    push hl
    ld hl, chat_clock_line_src
    ld bc, 6
    ldir                    ; columns 1..6 = clock, C = 0
    pop hl
    ld b, 18                ; room: columns 7..24
chat_skip:                  ; DE = column, B = room, C = 1 after a word
    ld a, (hl)
    cp ' '
    jr nz, chat_word
    inc hl
    jr chat_skip
chat_word:
    or a
    jr z, chat_row_done
    inc b
    dec b
    jr z, chat_row_done
    dec c
    jr nz, chat_copy        ; first word: copy what fits, the rest wraps
    push hl
    push bc
chat_fit:                   ; does ' ' + word fit in B columns?
    ld a, (hl)
    or a
    jr z, chat_fit_done
    cp ' '
    jr z, chat_fit_done
    inc hl
    djnz chat_fit
chat_fit_done:              ; Z: it fits
    pop bc
    pop hl
    jr nz, chat_row_done
    ld a, ' '
    ld (de), a
    inc de
    dec b
chat_copy:
    ld a, (hl)
    or a
    jr z, chat_copied
    sub ' '
    jr z, chat_copied
    cp '~' - ' ' + 1
    jr c, chat_char
    xor a                   ; controls, DEL and high bytes print as spaces
chat_char:
    add a, ' '
    ld (de), a
    inc de
    inc hl
    djnz chat_copy
chat_copied:
    ld c, 1
    jr chat_skip
chat_row_done:
    pop de                  ; row
    pop bc                  ; render
    push hl
    push bc
    ex de, hl
    inc b
    dec b
    call nz, _spectrum_render_chat_at
    pop bc
    pop hl
    ld a, (hl)
    or a
    jp nz, chat_new_row
    ld l, 1
    ret

; void gui_log_copy_move(char *out, const char *move) __z88dk_callee
; Writes the clock ("--:-- " before the first tick), the move cut or padded
; to 7 columns and a NUL; a NULL move writes the RESTORED marker instead.
_gui_log_copy_move:
    pop bc
    pop de                  ; out
    pop hl                  ; move
    push bc
    ld a, h
    or l
    jr z, gcm_restored
    push hl
    ld hl, chat_clock_line_src
    ld a, (hl)
    or a
    jr nz, gcm_clock
    ld hl, gcm_no_clock
gcm_clock:
    ld bc, 6
    ldir
    pop hl
    ld b, 7
gcm_move:
    ld a, (hl)
    or a
    jr nz, gcm_char
    ld a, ' '               ; past the move's NUL: pad, staying on the NUL
    dec hl
gcm_char:
    inc hl
    ld (de), a
    inc de
    djnz gcm_move
    xor a
    ld (de), a
    ret
gcm_restored:
    ld hl, gcm_restored_text
gcm_text:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, gcm_text
    ret

gcm_no_clock:
    DEFB "--:-- "
gcm_restored_text:
    DEFB "RESTORED", 0      ; NETCHESSZX_UI_EVENT_RESTORED

_gui_log_parse_ply:
    ld b, h
    ld c, l
    ld hl, 0
glpp_loop:
    ld a, (bc)
    sub '0'
    ret c
    cp 10
    ret nc
    inc bc
    add hl, hl
    ld d, h
    ld e, l
    add hl, hl
    add hl, hl
    add hl, de
    ld e, a
    ld d, 0
    add hl, de
    jr glpp_loop

_clear_move_line:
    ld a, ' '
    ld b, 32
cll_loop:
    ld (hl), a
    inc hl
    djnz cll_loop
    ret

_scroll_move_lines:
    push hl
    pop de
    ld bc, 32
    add hl, bc
    ld bc, 192
    ldir
    ret

_move_line_at:
    ld h, 0
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    ld de, move_lines
    add hl, de
    ret

INCLUDE "ui_layout.inc"
EXTERN tmp_scan
IFNDEF NETCHESSZX_NEXT_BANKING
EXTERN compute_pixel_base
EXTERN pixel_down_hl
EXTERN piece_scan
INCLUDE "asm/ula/log_scroll.inc"
ENDIF
IFNDEF NETCHESSZX_NEXT
EXTERN move_ptr
EXTERN render_skip_clear
EXTERN clear_right_pixel_band_abs
EXTERN render_current_log_line
INCLUDE "asm/overlay/gui_log/log_at.inc"
ENDIF

gui_log_msg_blob:
    DEFB "C", 0x84, 0x96, 0
    DEFB "C", 0x84, 0x8d, 0
    DEFB 0x88, "SELEC", 0x98, 0x86, "E", 0
    DEFB 0x87, "o", 0x85, 0
    DEFB 0x90, "ADY", 0xa2, "P", 0x90, "SS ", 0x8a, 0
    DEFB "O", 0x85, 0xa5, "ady", 0xa2, "wait", 0
    DEFB "O", 0x85, 0xa8, "urn", 0
    DEFB 0x95, 0xad, " s", 0x8f, 0x8d, 0
    DEFB "Disc", 0x84, 0x80, 0
    DEFB 0x90, "QUES", 0x98, 0x90, 0xa1, "? y/n", 0
    DEFB "O", 0x85, 0xae, 0x97, "et", 0x80, 0
    DEFB 0x83, "ACCEP", 0x98, 0x90, 0x8a, 0x80, 0
    DEFB 0x90, 0xa1, 0x8c, 0
    DEFB 0x87, 0x9e, 0
    DEFB "GAM", 0x9d, 0x8a, 0xa9, 0
    DEFB "DRAW", 0x8c, 0
    DEFB 0x9a, 0x80, 0
    DEFB "O", 0x85, 0xae, 0x9a, 0x80, 0
    DEFB 0x97, "ign", 0x80, 0
    DEFB 0x83, " ", 0x90, 0x8a, 0x80, 0
    DEFB "R", 0xab, " conflict", 0
    DEFB 0x81, 0x80, 0
    DEFB "O", 0x85, 0xae, 0x81, 0x80, 0
    DEFB 0x81, 0xa5, "que", 0xa3, 0x8d, 0
    DEFB 0x81, " accept", 0x8d, 0
    DEFB 0x81, 0x8c, 0
    DEFB "No m", 0xa4, 0xa8, "o", 0xa8, "ak", 0xa0, "back", 0
    DEFB 0x95, "s", 0x9b, 0x8d, 0
    DEFB 0x95, 0x99, 0x8d, 0
    DEFB "Write", 0x82, 0
    DEFB 0xaf, 0x82, 0
    DEFB 0xaf, " un", 0x9b, "ailable", 0
    DEFB 0x8b, " WA", 0x9c, "LOAD Y/N", 0
    DEFB 0x87, "o", 0x85, " appro", 0xaa, 0
    DEFB 0xaf, 0x96, 0
    DEFB 0xaf, " declin", 0x8d, 0
    DEFB "Illegal m", 0xa4, 0
    DEFB "O", 0x85, " s", 0x8f, "s", 0
    DEFB "S", 0x8f, 0x96, 0
    DEFB "BUSY", 0
    DEFB "R", 0xa6, "or U", 0xa6, "-11..+13", 0
    DEFB 0x93, "IP", 0
    DEFB 0x93, "port", 0
    DEFB "In", 0xaa, "id MQT", 0x98, "r", 0xab, 0
    DEFB 0x8e, "NVALID", 0
    DEFB "Erase", 0x80, 0
    DEFB 0x8e, 0x9f, 0xa7, "ROR", 0
    DEFB 0x97, "um", 0xa0, "la", 0xa3, 0x94, 0x80, 0
    DEFB "HI", 0x9c, 0xac, 0
    DEFB "HI", 0x9c, "ON", 0
    DEFB 0x83, " ", 0x89, 0x8b, 0
    DEFB 0x86, 0x9d, 0x88, "CHANGE", 0
    DEFB "Set ", 0x99, 0x82, 0
    DEFB "FIL", 0x9d, "I", 0x9f, "FAIL", 0xa9, 0
    DEFB "Rec", 0xa4, "ry", 0x82, 0
    DEFB "NEW", 0xa7, 0x92, 0x9d, "V", 0xa7, "SION", 0
    DEFB 0x91, 0x9d, "LIMIT", 0
    DEFB 0x91, "E", 0x92, 0xa9, 0
    DEFB 0x91, 0x9d, 0x91, 0x92, 0xa9, 0
    DEFB "Typ", 0xa0, "m", 0xa4, "/cmd/chat", 0
    DEFB 0x87, "ho", 0xa3, 0
    DEFB 0x89, 0x90, "SIGN ", 0x9e, 0
    DEFB "S", 0x8f, 0x82, 0
    DEFB "SOUND ", 0xac, 0
    DEFB "S", 0x9b, 0xa0, 0xad, "e", 0x80, 0
    DEFB "Le", 0x9b, "e", 0x94, 0x80, 0

gui_log_msg_dictionary:
    DEFB "? Y/", 'N' | 0x80
    DEFB "Takebac", 'k' | 0x80
    DEFB " faile", 'd' | 0x80
    DEFB "S:STATS", ' ' | 0x80
    DEFB "onnec", 't' | 0x80
    DEFB "pponen", 't' | 0x80
    DEFB "ARROWS=MO", 'V' | 0x80
    DEFB "Waiting", ' ' | 0x80
    DEFB "ENTER/SPC", '=' | 0x80
    DEFB "WAITING", ' ' | 0x80
    DEFB "STAR", 'T' | 0x80
    DEFB "OPPONEN", 'T' | 0x80
    DEFB " rejecte", 'd' | 0x80
    DEFB "e", 'd' | 0x80
    DEFB "CONFIG ", 'I' | 0x80
    DEFB "tar", 't' | 0x80
    DEFB "R", 'E' | 0x80
    DEFB "NO", 'T' | 0x80
    DEFB " SA", 'V' | 0x80
    DEFB "Bad", ' ' | 0x80
    DEFB " gam", 'e' | 0x80
    DEFB "Game", ' ' | 0x80
    DEFB "in", 'g' | 0x80
    DEFB "Re", 's' | 0x80
    DEFB "T", ' ' | 0x80
    DEFB "loa", 'd' | 0x80
    DEFB "Dra", 'w' | 0x80
    DEFB "a", 'v' | 0x80
    DEFB "NTS", ' ' | 0x80
    DEFB "E", ' ' | 0x80
    DEFB "AC", 'K' | 0x80
    DEFB "/O", ' ' | 0x80
    DEFB "e", ' ' | 0x80
    DEFB "SE", 'T' | 0x80
    DEFB " -", ' ' | 0x80
    DEFB "s", 't' | 0x80
    DEFB "ov", 'e' | 0x80
    DEFB " r", 'e' | 0x80
    DEFB "TC", ' ' | 0x80
    DEFB "E", 'R' | 0x80
    DEFB " ", 't' | 0x80
    DEFB "E", 'D' | 0x80
    DEFB "va", 'l' | 0x80
    DEFB "oo", 'm' | 0x80
    DEFB "OF", 'F' | 0x80
    DEFB "no", 't' | 0x80
    DEFB ":", ' ' | 0x80
    DEFB "Loa", 'd' | 0x80
