; CX5 fills NEX banks 44 and 45: pages 88 and 89 (MMU1 and MMU3), 90 and 91 (MMU4
; and MMU5). tools/build_cx5.py lays them out. MMU0 shows, one page at a time over
; the ROM, its transposition table (pages 128 to 191, or 24 to 31 on a 1 MB Next)
; and the KPK bitbase (92 to 94, NEX banks 46 and 47). Everything that runs with the
; engine mapped lives in the spare half of page 90 (asm/next/think_page.asm).
;
; THINK: LEVEL 0..9 (default 0 = LEVEL 5) also thinks in the player's turn;
; 10..19 turns THINK off. The engine runs as a
; second thread in the idle part of each frame. It searches the player's likely
; move, then LEVEL's own search answers it. When the player plays that move the
; answer is already there; any other move, or a new game, forgets both and the
; engine's history of repeated positions is put back as it was.
INCLUDE "asm/next/think_layout.inc"
PUBLIC _computer_wait_frame, _computer_think, _computer_cancel
PUBLIC ponder_state, ponder_undo, ponder_move
EXTERN _spectrum_net_runtime_wait_frame_plain, spectrum_frame_woke, _spectrum_gui_tick
EXTERN _spectrum_board_undo_restore, _spectrum_board_apply_trusted_move_with_undo

SECTION bss_user
; 0 none, 1 searching the likely move, 2 it is in, 3 searching the answer,
; 4 it is in, 6 the player has no move.
ponder_state:   DEFS 1
ponder_undo:    DEFS 5
ponder_move:    DEFS 6
SECTION code_user

; Every frame of the game loop. Without a search in progress, the usual wait.
_computer_wait_frame:
    ld a, (ponder_state)
    rra
    jp nc, _spectrum_net_runtime_wait_frame_plain
    ld l, think_slice & 255
    call computer_gate
    call spectrum_frame_woke
    jp _spectrum_gui_tick

; Every frame of the player's turn.
_computer_think:
    ld a, (_netchesszx_cpu_level)
    cp 10
    jr nc, _computer_cancel
    ld a, (ponder_state)
    and 0xfd
    ret nz                              ; neither 0 nor 2
    ld l, think_turn & 255
    call computer_gate
    ret nz                              ; else HL = ponder_undo, DE = ponder_move
    push hl
    push de
    call _spectrum_board_apply_trusted_move_with_undo
    pop de
    pop de
    dec l
    ret nz
    ld l, think_reply & 255
    call computer_gate
    ld hl, ponder_undo
    jp _spectrum_board_undo_restore

; The pages outlive a game: forget the positions of the last one. L = 1.
_computer_load:
    ld l, think_load & 255
    jr computer_gate

; Stop any THINK search in the player's turn and restore history/ring.
_computer_cancel:
    ld a, (ponder_state)
    or a
    ret z
    ld l, think_cancel & 255
    jr computer_gate

; HL points to a board snapshot, replaced with the coordinate move (6 bytes)
; and the engine's score (2). L = 3 when there is one.
_computer_search:
    ex de, hl
    ld l, think_search & 255
    ; fall through

; L = service of page 90. Keeps DE on entry, and HL, DE and the flags on return.
computer_gate:
    di
    DEFB 0xed, 0x91, 0x54, computer_page + 2
    call think_entry
    DEFB 0xed, 0x91, 0x54, 4
    ei
    ret
