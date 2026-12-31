SECTION code_user

PUBLIC _status_phase_ovl_entry
PUBLIC _status_moves_header_ovl_entry
PUBLIC _chlog_render_ovl_entry
PUBLIC _help_render_ovl_entry

EXTERN _status_phase_ovl
EXTERN _status_moves_header_ovl
IFDEF NETCHESSZX_NEXT
EXTERN _status_help_step_ovl
ENDIF
IFDEF NETCHESSZX_SPECTRANEXT
EXTERN _status_help_step_ovl
ENDIF

    DEFB 5
    DW _status_phase_ovl_entry
    DW _status_moves_header_ovl_entry
    DW _chlog_render_ovl_entry
    DW _help_render_ovl_entry
    DW _status_help_step_ovl

IFNDEF NETCHESSZX_NEXT
IFNDEF NETCHESSZX_SPECTRANEXT
; Classic Help keys in MENU_LOGIC (entry 4), matching status_help_step_ovl.
; Entry: HL = _spectrum_overlay_context (+0 = key, +4 = help_state).
; Exit: L = 0 closed, 1 open; ctx+4 = new help_state. Preserves IX, IY.
_status_help_step_ovl:
    ld a, (hl)
    or a
    jr z, hs_keep                       ; no key
    push hl                             ; save ctx
    inc hl
    inc hl
    inc hl
    inc hl                              ; HL = ctx + 4
    cp 0x8a
    jr z, hs_close                      ; BREAK
    cp 27
    jr z, hs_close
    cp 12
    jr z, hs_close                      ; DELETE
    ld c, a                             ; C = key
    ld a, (hl)                          ; ctx+4 = help_state
    ld e, a
    and 0x0f
    ld b, a                             ; B = page
    ld a, e
    rrca
    rrca
    rrca
    rrca
    and 7
    ld d, a                             ; D = sel
    ld e, a                             ; E = prev
    ld a, c
    sub '1'
    cp 7
    jr nc, hs_not_digit
    ld d, a                             ; sel = page - 1
    inc a                               ; A = page 1..7
    cp b
    jr z, hs_keep_pop                   ; already there
    ld l, a
    ld a, b                             ; from the index: mode 3, else 2
    ld b, l
    or a
    ld a, 2
    jr nz, hs_commit
    inc a
    jr hs_commit
hs_keep_pop:
    pop hl
hs_keep:
    ld l, 1
    ret
hs_close:
    pop de
    xor a
    ld (hl), a
    ld l, a
    ret
hs_not_digit:
    ld a, c
    sub 0x81
    cp 4
    jr c, hs_dir
    cp (13 - 0x81) & 0xff
    ld a, 4
    jr z, hs_dir
    ld a, c
    or 0x20
    push bc
    ld hl, hs_keys
    ld bc, 6
    cpir
    ld a, c                             ; reversed table: C = code 0..5
    pop bc
    jr nz, hs_keep_pop                  ; any other key
hs_dir:
    inc b
    dec b
    jr nz, hs_topic
    cp 2
    jr nc, hs_index_open
    rra                                 ; down: carry, next row
    jr hs_move
hs_index_open:
    sub 3                               ; 3 (right) or 4 (Enter/Space) open
    cp 2
    jr nc, hs_keep_pop                  ; 2 (left) or 5 (I)
    ld b, d
    inc b                               ; page = sel + 1
    ld a, 3
    jr hs_commit
hs_topic_index:
    ld b, 0
    ld a, 3
    jr hs_commit
hs_topic:
    ld d, b
    dec d                               ; sel = page - 1
    cp 4
    jr z, hs_keep_pop                   ; Enter or Space
    jr nc, hs_topic_index               ; 5 = I
    rra                                 ; down or right: carry, next page
hs_move:
    ld a, d                             ; sel +/- 1 modulo 7
    jr nc, hs_move_back
    inc a
    cp 7
    jr c, hs_moved
    xor a
    jr hs_moved
hs_move_back:
    dec a
    jp p, hs_moved
    ld a, 6
hs_moved:
    ld d, a
    ld a, b
    or a
    ld a, 1
    jr z, hs_commit                     ; index cursor move, page 0
    ld b, d
    inc b                               ; topic: page = sel + 1
    inc a
hs_commit:
    pop hl                              ; ctx
    push hl
    ld (hl), b                          ; page
    inc hl
    ld (hl), d                          ; sel
    inc hl
    ld (hl), a                          ; mode
    inc hl
    ld (hl), e                          ; prev
    inc hl
    ld a, d
    add a, a
    add a, a
    add a, a
    add a, a
    or b
    or 0x80
    ld (hl), a                          ; new help_state
    pop de                              ; DE = ctx for _help_render_ovl_entry
    call _help_render_ovl_entry
    ld l, 1
    ret
hs_keys:
    DEFM "i poaq"                       ; reversed: CPIR leaves C = 0..5 directly
ENDIF
ENDIF

DEFC _status_phase_ovl_entry = _status_phase_ovl
DEFC _status_moves_header_ovl_entry = _status_moves_header_ovl

; uint8_t moves_header_white_new(const char *text) __z88dk_fastcall
; uint8_t moves_header_black_new(const char *text) __z88dk_fastcall
; Return non-zero and remember the exact text when that label changes.
; Inputs obey PLAYER_NAME_MAX, including the terminating NUL in the cache.
INCLUDE "asm/app/player_name_layout.inc"
PUBLIC _moves_header_white_new
PUBLIC _moves_header_black_new
EXTERN _spectrum_moves_header_shown
_moves_header_black_new:
    ld de, _spectrum_moves_header_shown + PLAYER_NAME_MAX + 1
    jr mhn_compare
_moves_header_white_new:
    ld de, _spectrum_moves_header_shown
mhn_compare:
    ld b, 0
mhn_loop:
    ld a, (de)
    cp (hl)
    jr z, mhn_same
    ld b, 1
mhn_same:
    ld a, (hl)
    ld (de), a
    inc de
    inc hl
    or a
    jr nz, mhn_loop
    ld l, b
    ret

IFDEF NETCHESSZX_NEXT_BANKING
; The banking Next build keeps its Layer 2 About and never opens this page.
_chlog_render_ovl_entry:
    ld hl, 0
    ret
ELSE
INCLUDE "asm/overlay/menu_logic/changelog.asm"
ENDIF

IFNDEF NETCHESSZX_HIGH_SCRATCH
; STATUS_HELP_STEP's C passes the context in HL only (fastcall); the
; dispatcher loads HL and DE, and the renderer reads it from DE.
PUBLIC _help_render_ovl_entry_hl
_help_render_ovl_entry_hl:
    ld d, h
    ld e, l
ENDIF
_help_render_ovl_entry:
INCLUDE "asm/overlay/menu_logic/help_render.asm"
