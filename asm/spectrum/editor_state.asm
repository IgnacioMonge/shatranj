; Resident editor storage. Order is the existing INPUT_EDIT ABI.
; Only INPUT_EDIT receives these private addresses from the resident map.
editor_input EQU 0x5eb2
editor_input_max EQU 42
; NOTE mode (src/spectrum/ui/editor.h): "COMMENT: " prompt + 32 characters,
; "nn/32" counter in input cells 57-61.
editor_mode_note EQU 3
editor_note_prompt_len EQU 9
editor_note_text_max EQU 32
editor_note_max EQU editor_note_prompt_len + editor_note_text_max
editor_note_counter_cell EQU 57

SECTION bss_compiler
_local_input_len: DEFS 1
_local_input_cursor: DEFS 1
_local_input_mode: DEFS 1
_input_history_count: DEFS 1
_input_history_pos: DEFS 1

; Application sees only a read-only activity view, not editor internals.
PUBLIC _spectrum_editor_active
DEFC _spectrum_editor_active = _local_input_mode

SECTION code_user

PUBLIC _spectrum_editor_append_hot
PUBLIC _spectrum_editor_note_counter
PUBLIC _spectrum_editor_floor
PUBLIC _spectrum_editor_max_len
EXTERN _spectrum_render_input_cell
EXTERN _spectrum_overlay_context

; L=key. Return L=1 when an ordinary append-at-end was handled, including a
; printable no-op at the full-buffer limit; otherwise return 0.
; The cold INPUT_EDIT overlay retains cursor, deletion and history operations.
_spectrum_editor_append_hot:
    ld a, l
    cp 32
    jr c, editor_append_cold
    cp 127
    jr nc, editor_append_cold
    ld c, a
    call _spectrum_editor_max_len
    ld a, (_local_input_len)
    cp l
    jr nc, editor_append_handled
    ld b, a
    ld a, (_local_input_cursor)
    cp b
    jr nz, editor_append_cold

    ld hl, editor_input
    ld d, 0
    ld e, b
    add hl, de
    ld (hl), c
    inc hl
    ld (hl), 0
    inc b
    ld a, b
    ld (_local_input_len), a
    ld (_local_input_cursor), a
    ld a, 0xff
    ld (_input_history_pos), a
    ld a, b
    dec a
    ld b, 0
    call editor_paint_cell
    ld a, (_local_input_cursor)
    ld c, ' '
    ld b, 1
    call editor_paint_cell
    call _spectrum_editor_note_counter
editor_append_handled:
    ld l, 1
    ret

editor_append_cold:
    ld l, 0
    ret

; L = longest local_input for the mode (editor_note_max in NOTE).
; Clobbers A and H only: the append path keeps the key in C across it.
_spectrum_editor_max_len:
    ld hl, editor_note_max * 256 + editor_input_max
    jr editor_by_mode
; L = first editable index: the prompt length in NOTE, otherwise 0.
_spectrum_editor_floor:
    ld hl, editor_note_prompt_len * 256
editor_by_mode:
    ld a, (_local_input_mode)
    cp editor_mode_note
    ret nz
    ld l, h
    ret

; NOTE counter "nn/32" in input cells 57-61: note length 0-32, tens blank
; below 10. Returns at once outside NOTE.
; Clobbers overlay context bytes 0-2, which INPUT_EDIT has read on entry.
_spectrum_editor_note_counter:
    ld a, (_local_input_mode)
    cp editor_mode_note
    ret nz
    ld a, editor_note_counter_cell + 2
    ld bc, '/'
    call editor_paint_cell
    ld a, editor_note_counter_cell + 3
    ld bc, '0' + editor_note_text_max / 10
    call editor_paint_cell
    ld a, editor_note_counter_cell + 4
    ld bc, '0' + editor_note_text_max % 10
    call editor_paint_cell
    ld a, (_local_input_len)
    sub editor_note_prompt_len
    ld c, '0' - 1
editor_note_tens:
    inc c
    sub 10
    jr nc, editor_note_tens
    add a, '0' + 10
    push af
    ld a, c
    cp '0'
    jr nz, editor_note_tens_ok
    ld c, ' '
editor_note_tens_ok:
    ld a, editor_note_counter_cell
    ld b, 0
    call editor_paint_cell
    pop af
    ld c, a
    ld a, editor_note_counter_cell + 1
    ld b, 0

; A=index, C=glyph, B=cursor flag. HL = context for fastcall paint.
editor_paint_cell:
    ld hl, _spectrum_overlay_context
    ld (hl), a
    inc hl
    ld (hl), c
    inc hl
    ld (hl), b
    dec hl
    dec hl
    jp _spectrum_render_input_cell
editor_append_hot_end:

; Preview spec/last phase share the edit buffer. FRAMES bit 4 gives a blink
; without loading INPUT_EDIT or disturbing the active transport overlay.
PUBLIC _spectrum_editor_preview_tick
EXTERN _spectrum_render_square
EXTERN _spectrum_render_square_mark
_spectrum_editor_preview_tick:
    ld a, (_local_input_mode)
    cp 2
    ret nz
    ld a, (0x5c78)
    and 16
    ld hl, editor_input + 9
    cp (hl)
    ret z
    ld (hl), a
    push af
    ld hl, editor_input + 6
    call _spectrum_render_square
    pop af
    or a
    ret nz
    ld hl, editor_input + 8
    ld a, (hl)
    push af
    ld (hl), 1
    dec hl
    dec hl
    call _spectrum_render_square_mark
    pop af
    ld (editor_input + 8), a
    ret
editor_preview_tick_end:
