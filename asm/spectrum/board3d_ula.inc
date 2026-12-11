; VIEW 3D on the ULA (Classic, Spectranext): resident side of the ULA 3D board
; (asm/ula3d). The 2D paint entries keep their callers and, while the 3D view
; is on, only refresh the kernel's presentation cache. The frame wait then
; lets the kernel draw what changed. Classic keeps the cache in the kernel's
; divMMC bank at 0x2000; Spectranext keeps it in low RAM and copies it into
; the kernel's cartridge pages before each call.
; Same C contract as the Next resident 3D board.

INCLUDE "asm/ula3d/board3d_ula_contract.inc"

IFDEF NETCHESSZX_SPECTRANEXT
EXTERN c3d_spxn_pages               ; kernel pages for Page A, Page B
; Pieces, mark flags and lit coordinate in the kernel's cache layout, in the
; dead boot stage below app_workspace (NETCHESSZX_LOWRAM_SPXN_C3D_CACHE_ADDR;
; tools/check_lowmem_layout.py). Every whole-board paint refills it before
; the view first draws.
PUBLIC c3d_cache
c3d_cache EQU 0x6d3a
ASSERT C3D_CACHE_SIZE == 129        ; NETCHESSZX_LOWRAM_SPXN_C3D_CACHE_SIZE
c3d_cache_coord_addr EQU c3d_cache + C3D_COORD_OFFSET - C3D_CACHE_OFFSET
ELSE
c3d_cache_piece_base EQU C3D_CLASSIC_ORG + C3D_CACHE_OFFSET
c3d_cache_coord_addr EQU C3D_CLASSIC_ORG + C3D_COORD_OFFSET
ASSERT (c3d_cache_piece_base & 0xff) == 0
ENDIF
C3D_SUSPENDED EQU 7                 ; c3d_dirty bit: a panel owns the window
; The window is the 2D board footprint (frame and coordinates included) plus
; the empty row above it, under the menu bar. Leaving 3D clears its pixels;
; that row keeps the window's black-paper attribute, which shows nothing.
C3D_WINDOW_TOP EQU NETCHESSZX_GAME_BOARD_TOP_ROW - 2
ASSERT NETCHESSZX_GAME_BOARD_LEFT_COL == 1
ASSERT C3D_FLAGS_OFFSET - C3D_CACHE_OFFSET == 64

PUBLIC next3d_mode, _next3d_mode, next3d_present
PUBLIC _spectrum_next_3d_start_view
PUBLIC _spectrum_next_3d_toggle, _spectrum_next_3d_leave
PUBLIC _spectrum_next_3d_apply_setup_view, _spectrum_board3d_suspend
PUBLIC c3d_change
IFNDEF NETCHESSZX_SPECTRANEXT
PUBLIC c3d_ready
EXTERN _spectrum_gui_notify_persistent
ENDIF
EXTERN _spectrum_gui_restore_board_area
DEFC _next3d_mode = next3d_mode

SECTION bss_user
_spectrum_next_3d_start_view: DEFS 1
next3d_mode: DEFS 1
c3d_dirty: DEFS 1                   ; C3D_REQ_* bits, C3D_SUSPENDED
IFNDEF NETCHESSZX_SPECTRANEXT
c3d_ready: DEFS 1                   ; 1: the boot capsule loaded this build's kernel
ENDIF

SECTION code_user

IFDEF NETCHESSZX_SPECTRANEXT
INCLUDE "asm/spectrum/board3d_ula_spxn.inc"

; Display square from board_row/board_col: HL = its cache byte.
c3d_square_hl:
    ld a, (board_row)
    add a, a
    add a, a
    add a, a
    ld hl, board_col
    add a, (hl)
    ld hl, c3d_cache
    add a, l
    ld l, a
    ret nc
    inc h
    ret

; HL = piece byte -> HL = its mark flags byte.
c3d_flag_hl:
    ld de, C3D_FLAGS_OFFSET - C3D_CACHE_OFFSET
    add hl, de
    ret

ELSE
; Frame wait, interrupts on: the kernel touches only its bank and the screen.
next3d_present:
    ld a, (next3d_mode)
    or a
    ret z
    ld hl, c3d_dirty
    ld a, (hl)
    or a
    ret z
    ret m
    ld (hl), 0
    push ix
    ld b, a
    call c3d_map
    ld a, b
    call C3D_CLASSIC_ORG + C3D_ENTRY_OFFSET
    out (C3D_DIVMMC_PORT), a        ; the kernel returns A = 0
    pop ix
    ret

c3d_map:
    ld a, C3D_CLASSIC_MAP
    out (C3D_DIVMMC_PORT), a
    ret

; Display square from board_row/board_col: bank mapped, HL = its cache byte.
c3d_square_hl:
    ld a, (board_row)
    add a, a
    add a, a
    add a, a
    ld hl, board_col
    add a, (hl)
    ld l, a
    ld h, c3d_cache_piece_base / 256
    jr c3d_map
ENDIF

; draw_one_board_square: the piece goes to the cache and clears its marks.
c3d_store_piece:
    call c3d_square_hl
    ld a, (piece_char)
    ld (hl), a
IFDEF NETCHESSZX_SPECTRANEXT
    call c3d_flag_hl
    ld (hl), 0
ELSE
    set 6, l
    ld (hl), 0
c3d_unmap_change:
    xor a
    out (C3D_DIVMMC_PORT), a
ENDIF
c3d_change:
    ld hl, c3d_dirty
    set 0, (hl)
    ret

; draw_square_mark: tmp_attr nonzero is the selected (double) outline.
c3d_store_mark:
    ld a, (tmp_attr)
    or a
    ld c, C3D_FLAG_MARK
    jr z, csm_flag
    ld c, C3D_FLAG_MARK | C3D_FLAG_SELECTED
csm_flag:
    call c3d_square_hl
IFDEF NETCHESSZX_SPECTRANEXT
    call c3d_flag_hl
ELSE
    set 6, l
ENDIF
    ld a, c
    or (hl)
    ld (hl), a
IFDEF NETCHESSZX_SPECTRANEXT
    jr c3d_change
ELSE
    jr c3d_unmap_change
ENDIF

; HL -> display row, column and lit flag (_spectrum_render_board_coord_mark).
c3d_mark_coord:
    ld a, (hl)
    add a, a
    add a, a
    add a, a
    inc hl
    add a, (hl)
    inc a
    inc hl
    ld c, (hl)
    inc c
    dec c
    jr nz, cmc_store
    xor a
cmc_store:
IFDEF NETCHESSZX_SPECTRANEXT
    ld (c3d_cache_coord_addr), a
    jr c3d_change
ELSE
    ld c, a
    call c3d_map
    ld a, c
    ld (c3d_cache_coord_addr), a
    jr c3d_unmap_change
ENDIF

; Called first by the whole-board paints: in 3D, refill the cache from
; board_ptr and redraw the window at the next frame instead of painting.
c3d_board_hook:
    ld a, (next3d_mode)
    or a
    ret z
    pop af
    ld a, C3D_REQ_FULL
    ld (c3d_dirty), a               ; also ends a suspension
IFDEF NETCHESSZX_SPECTRANEXT
    xor a
    ld (c3d_cache_coord_addr), a
ELSE
    call c3d_map
    xor a
    ld (c3d_cache_coord_addr), a
    out (C3D_DIVMMC_PORT), a
ENDIF
    jp draw_board

; A page is about to cover the board (FILE, statistics, About): stop drawing
; and leave the 2D frame the pages are laid out on.
_spectrum_board3d_suspend:
    ld a, (next3d_mode)
    or a
    ret z
    ld hl, c3d_dirty
    bit C3D_SUSPENDED, (hl)
    ret nz
    ld (hl), 1 << C3D_SUSPENDED
c3d_clear_window:
    ld a, C3D_WINDOW_TOP
c3d_clear_row:
    push af
    call compute_screen_base
    ld d, h
    ld e, l
    ld c, C3D_WINDOW_COLS - 1
    call clear_pixels_8
    pop af
    inc a
    cp C3D_WINDOW_TOP + C3D_WINDOW_ROWS
    jr c, c3d_clear_row
    call rbfa_2d
    jp draw_board_frame
C3D_WINDOW_COLS EQU 18
C3D_WINDOW_ROWS EQU 19

; A changed Setup choice repaints the board through the usual area entry.
_spectrum_next_3d_apply_setup_view:
    ld hl, _spectrum_next_3d_start_view
    ld a, (next3d_mode)
    cp (hl)
    ret z
    push af
    call _spectrum_next_3d_toggle
    pop bc
    ld a, (next3d_mode)
    cp b
    ret z
    jp _spectrum_gui_restore_board_area

_spectrum_next_3d_toggle:
    ld a, (next3d_mode)
    or a
    jr nz, c3d_toggle_off
IFDEF NETCHESSZX_SPECTRANEXT
    ; Boot fails closed unless every SHATRANJ.OVL page, the kernel's
    ; included, is in the cartridge.
    inc a
ELSE
    ld a, (c3d_ready)
    or a
    jr z, c3d_unavailable
ENDIF
    ld (next3d_mode), a
    ld (_spectrum_next_3d_start_view), a
    ld a, C3D_REQ_FULL
    ld (c3d_dirty), a
    ret
c3d_toggle_off:
    xor a
    ld (_spectrum_next_3d_start_view), a
_spectrum_next_3d_leave:
    ld a, (next3d_mode)
    or a
    ret z
    call c3d_clear_window
    xor a
    ld (next3d_mode), a
    ld (c3d_dirty), a
    ret
IFNDEF NETCHESSZX_SPECTRANEXT
c3d_unavailable:
    ld (_spectrum_next_3d_start_view), a
    ld hl, c3d_unavailable_msg
    jp _spectrum_gui_notify_persistent
c3d_unavailable_msg:
    DEFB "3D VIEW UNAVAILABLE", 0
ENDIF
