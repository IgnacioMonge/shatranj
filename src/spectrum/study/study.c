#include "spectrum/study/study.h"
#include "spectrum/board/san.h"
#include "spectrum/overlay/overlay.h"
#include "spectrum/restore/restore.h"
#include "spectrum/ui/gui.h"
#include "spectrum/ui/board_view.h"
#include "spectrum/ui/render.h"
#include "spectrum/ui/info_panel.h"
#include "spectrum/ui/layout.h"
#include "spectrum/config/session.h"
#include "spectrum/ui/setup.h"
#include "spectrum/app/setup_ports.h"
#include "spectrum/platform/input.h"
#include "spectrum/platform/net_runtime.h"
#include "spectrum/platform/platform.h"
#include "spectrum/platform/text.h"
#include <string.h>

/* spectrum_study_run below runs in ASM wherever the study kernels do; a
   test may predefine 0 for its C. */
#ifndef STUDY_RUN_ASM
#define STUDY_RUN_ASM STUDY_ASM_KERNELS
#endif

#if STUDY_RUN_ASM
#define SR_WS NETCHESSZX_LOWRAM_MOVE_LOG_ADDR
#define SR_CTX NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR
#ifdef SPECTRUM_STUDY_RAM_CACHE
#define SR_SIZE 461
#else
#define SR_SIZE 459
#endif
/* The overlay ids follow REVIEW_IO in one order on every target. */
#if defined(NETCHESSZX_NEXT)
#define SR_IO 18
#elif defined(NETCHESSZX_SPECTRANEXT)
#define SR_IO 20
#else
#define SR_IO 19
#endif
typedef char spectrum_study_run_asm_contract[
    sizeof(spectrum_study_t) == SR_SIZE &&
    SPECTRUM_OVL_REVIEW_IO == SR_IO && SPECTRUM_OVL_REVIEW == SR_IO + 1 &&
    SPECTRUM_OVL_STUDY == SR_IO + 2 && SPECTRUM_OVL_REVIEW_PGN == SR_IO + 3 &&
    SPECTRUM_OVL_PGN_TEXT == SR_IO + 4 && SPECTRUM_OVL_PGN_TAG == SR_IO + 5 &&
    SPECTRUM_OVL_PGN_SAN == SR_IO + 6 &&
    SPECTRUM_OVL_BOARD == 1 && SPECTRUM_OVL_BOARD_SNAPSHOT_SAVE == 1 &&
    SPECTRUM_OVL_BOARD_REVIEW_NOTES == 4 && SPECTRUM_OVL_STATUS == 7 &&
    SPECTRUM_OVL_STATUS_MOVES_HEADER == 1 && SPECTRUM_OVL_RESTORE == 11 &&
    SPECTRUM_OVL_RESTORE_REVIEW_INFO == 2 &&
    SPECTRUM_OVL_CTX_STATUS_REVIEW == 0 &&
    SPECTRUM_PANEL_INFO == 2 && SPECTRUM_PANEL_MOVES == 0 &&
    SPECTRUM_GUI_KEY_MENU_FILE == 0x91 &&
    SETUP_CHOICE_NOTATION == 3 && NETCHESSZX_NOTATION_SAN == 1 &&
    offsetof(spectrum_setup_view_t, choice) == 0 &&
    (NETCHESSZX_REVIEW_INFO | NETCHESSZX_REVIEW_NOTES) == 0x30 &&
    offsetof(spectrum_study_t, source.stj.b64) == 67 &&
    offsetof(spectrum_study_t, source.stj.meta) == 127 &&
    offsetof(spectrum_study_t, source.pgn.action) == 172 &&
    offsetof(spectrum_study_t, total) == 194 &&
    offsetof(spectrum_study_t, request) == 198 &&
    offsetof(spectrum_study_t, owner) == 199 &&
    offsetof(spectrum_study_t, ui_phase) == 201 &&
    offsetof(spectrum_study_t, result) == 202 &&
    offsetof(spectrum_study_t, key) == 203 &&
    offsetof(spectrum_study_t, io_op) == 204 &&
    offsetof(spectrum_study_t, input_pos) == 206 &&
    offsetof(spectrum_study_t, input_len) == 207 &&
    offsetof(spectrum_study_t, kind) == 208 &&
    offsetof(spectrum_study_t, pgn_op) == 209 &&
    offsetof(spectrum_study_t, error) == 211 &&
    offsetof(spectrum_study_t, snapshot_current) == 212 &&
    offsetof(spectrum_study_t, cache_owned) == 213 &&
    offsetof(spectrum_study_t, check) == 214 &&
    offsetof(spectrum_study_t, san_mode) == 215 &&
    offsetof(spectrum_study_t, key_held) == 219 &&
    offsetof(spectrum_study_t, marked) == 222 &&
    offsetof(spectrum_study_t, path) == 224 &&
    offsetof(spectrum_study_t, io) == 267 &&
    offsetof(spectrum_study_t, input) == 347 &&
    offsetof(spectrum_study_t, record.undo) == 413 &&
    offsetof(spectrum_study_t, record.san) == 418 &&
    offsetof(spectrum_study_t, move) == 426 &&
    offsetof(spectrum_study_t, chat) == 439 &&
    STUDY_SAN_SIZE == 8 && STUDY_CHAT_INFO == 1 && STUDY_CHAT_NOTES == 2 &&
    STUDY_CHAT_FRESH == 4 && STUDY_CHAT_SHOWN == 8 &&
    STUDY_UI == 1 && STUDY_SOURCE == 2 && STUDY_IO == 3 && STUDY_RESET == 4 &&
    STUDY_APPLY == 6 && STUDY_CHECK == 11 && STUDY_PGN == 12 &&
    STUDY_NEXT_SET == 13 && STUDY_RESOLVE == 14 && STUDY_INFO == 15 &&
    STUDY_STJ_NOTES == 16 && STUDY_HELP == 17 &&
    STUDY_PAINT_WINDOW == 6 && STUDY_DELETE_CACHE == 4 &&
    SPECTRUM_PGN_TAG == 0 && SPECTRUM_PGN_FEED == 3 &&
    SPECTRUM_PGN_PARSE_SAN == 4 ? 1 : -1];

/* The C below, call for call: the same callees with the same arguments,
   workspace and results, which tests/tools/test_c2asm_study_run_res.py
   checks. C keeps the action across the loop body; drawn and lost live in
   a two-byte frame at IX. Callees may change every register but IX and IY. */
uint8_t spectrum_study_run(const char *name) __z88dk_fastcall __naked
{
    (void)name;
#asm
    push ix
    ld bc,0
    push bc
    ld ix,0
    add ix,sp
    push hl
    ld hl,SR_WS
    ld de,SR_WS + 1
    ld bc,SR_SIZE - 1
    ld (hl),0
    ldir
    ld hl,sr_dir
    push hl
    ld hl,SR_WS + 224
    push hl
    call _spectrum_append_text
    push hl
    call _spectrum_append_text
; kind: the name ends in n or N (.PGN).
    dec hl
    ld a,(hl)
    or 0x20
    sub 0x6e
    sub 1
    sbc a,a
    and 1
    ld (SR_WS + 208),a
    ld a,(_spectrum_setup_view + 3)
    dec a
    sub 1
    sbc a,a
    and 1
    ld (SR_WS + 215),a
    ld a,2
    ld (SR_WS + 198),a
    call _spectrum_input_flush_until_release
sr_loop:
    ld a,(SR_WS + 198)
    or a
    jp z,sr_exit
    ld c,a
    ld a,(SR_WS + 199)
    cp 2
    jr nz,sr_dispatch
    ld a,c
    dec a
    jr z,sr_dispatch
; Validation never waits for a frame, so scan the keyboard here.
    push bc
    call _spectrum_input_frame_tick
    call _spectrum_key_poll
    pop bc
    ld a,l
    ld (SR_WS + 203),a
    cp 0x1b
    jr z,sr_cancel
    cp 0x8a
    jr nz,sr_dispatch
sr_cancel:
    ld a,10
    ld (SR_WS + 201),a
    ld a,1
    ld (SR_WS + 198),a
    jr sr_loop
sr_dispatch:
    ld a,c
    sub 4
    jr z,sr_reset
    dec a
    jr z,sr_legal
    dec a
    jr z,sr_apply
    dec a
    jr z,sr_undo
    dec a
    jr z,sr_decode
    dec a
    jr z,sr_snapshot
    dec a
    jr z,sr_restore
    dec a
    jr z,sr_check
    sub 2
    jr z,sr_next_set
    dec a
    jp nz,sr_default
    ld hl,SR_WS + 172
    call _spectrum_board_resolve
    jr sr_result_l
sr_next_set:
    call _spectrum_setup_next_piece_set
    jr sr_owner
sr_reset:
    call _spectrum_board_reset
    ld a,1
    jr sr_result
sr_legal:
    ld hl,SR_WS + 426
    call _spectrum_board_is_legal_move
    jr sr_result_l
sr_undo:
    ld hl,SR_WS + 413
    call _spectrum_board_undo_restore
    jr sr_result_l
sr_restore:
    ld hl,SR_WS
    call _spectrum_board_snapshot_restore
    jr sr_result_l
sr_check:
    call _spectrum_board_check_state
    jr sr_result_l
sr_decode:
    ld hl,SR_WS + 67
    push hl
    ld hl,SR_WS + 127
    push hl
    ld hl,SR_WS
    push hl
    call _spectrum_restore_decode_ctx
    pop af
    pop af
    pop af
    jr sr_result_l
sr_snapshot:
    ld a,(SR_WS + 212)
    or a
    ld hl,SR_WS
    jr z,sr_snapshot_from
    ld hl,SR_WS + 267
sr_snapshot_from:
    ld (SR_CTX),hl
    ld de,0x0101
    push de
    call _spectrum_overlay_exec_cached
sr_result_l:
    ld a,l
sr_result:
    ld (SR_WS + 202),a
; Effects return to their owner.
sr_owner:
    ld a,(SR_WS + 199)
    ld (SR_WS + 198),a
    jp sr_loop
; Validation also records the SAN with its +/# for the panel.
sr_apply:
    ld c,0
    ld a,(SR_WS + 199)
    cp 2
    jr nz,sr_apply_move
    ld hl,SR_WS + 418
    ld b,8
sr_san_clear:
    ld (hl),c
    inc hl
    djnz sr_san_clear
    ld hl,SR_WS + 418
    push hl
    ld hl,SR_WS + 426
    push hl
    call _spectrum_board_move_san_base
    pop af
    pop af
    ld c,l
sr_apply_move:
    push bc
    ld hl,SR_WS + 413
    push hl
    ld hl,SR_WS + 426
    push hl
    call _spectrum_board_apply_trusted_move_with_undo
    pop af
    pop af
    pop bc
    ld a,l
    ld (SR_WS + 202),a
    or a
    jr z,sr_owner
    ld a,(SR_WS + 199)
    cp 2
    jr nz,sr_owner
    ld a,c
    or a
    jr z,sr_check_state
    ld hl,SR_WS + 418
    call _spectrum_board_san_append_suffix
    jr sr_suffix
sr_check_state:
    call _spectrum_board_check_state
sr_suffix:
    ld a,l
    ld (SR_WS + 214),a
    jr sr_owner
; The game panel and its moves header, as the first paint and after HELP.
sr_show_game:
    ld a,(_netchesszx_review_flags)
    and 0x30
    ld l,0
    jr z,sr_panel
    ld l,2
sr_panel:
    call _spectrum_info_show_game
    ld a,1
    ld (SR_CTX),a
    ld de,0x0107
    push de
    call _spectrum_overlay_exec_cached
    ret
sr_default:
    ld a,c
    dec a
    jr nz,sr_painted
    ld a,(SR_WS + 201)
    cp 2
    jr nz,sr_painted
    or (ix+0)
    cp 2
    jr nz,sr_painted
    push bc
    call sr_show_game
    ld (ix+0),1
    ld l,0
    call _spectrum_gui_show_board_page
    ld l,1
    call _spectrum_gui_set_board_pieces_visible
    call _spectrum_board_cells
    call _spectrum_render_board_area
    pop bc
sr_painted:
    ld a,c
    cp 17
    jr nz,sr_overlay
    ld l,7
    call _spectrum_help_open
    ld a,l
    or a
    jr z,sr_help_done
    call _spectrum_input_flush_until_release
sr_help_key:
    call _spectrum_frame_wait
    call _spectrum_gui_tick
    call _spectrum_key_poll
    ld a,l
    or a
    jr z,sr_help_key
    call _spectrum_help_step
    ld a,l
    or a
    jr nz,sr_help_key
    call _spectrum_input_flush_until_release
    call sr_show_game
    ld hl,0xffff
    ld (SR_WS + 222),hl
    ld hl,SR_WS + 439
    ld a,(hl)
    and 0x0b
    jr z,sr_help_total
    ld a,(hl)
    and 0xf7
    or 4
    ld (hl),a
sr_help_total:
    ld hl,(SR_WS + 194)
    ld a,h
    or l
    jr z,sr_help_done
    ld a,6
    ld (SR_WS + 204),a
    ld a,11
    ld (SR_WS + 201),a
    ld hl,0x0103
    ld (SR_WS + 198),hl
    jp sr_loop
sr_help_done:
    ld a,2
    ld (SR_WS + 201),a
    dec a
    ld (SR_WS + 198),a
    jp sr_loop
; The overlay for UI and SOURCE (STJ or PGN), REVIEW_IO for the rest.
sr_overlay:
    ld e,SR_IO + 2
    dec a
    jr z,sr_entry
    ld e,SR_IO
    dec a
    jr nz,sr_entry
    inc e
    ld a,(SR_WS + 208)
    or a
    jr z,sr_entry
    ld a,(SR_WS + 199)
    dec a
    jr z,sr_entry
    ld e,SR_IO + 3
sr_entry:
    ld d,0
    ld a,c
    ld hl,0x0401
    cp 16
    jr z,sr_board
    ld hl,0x020b
    cp 15
    jr z,sr_board
    cp 12
    jr nz,sr_exec
; PGN: ctx[5..6] the next input byte, ctx[7] the bytes left.
    ld hl,(SR_WS + 206)
    ld a,h
    sub l
    ld (SR_CTX + 7),a
    ld h,d
    ld de,SR_WS + 347
    add hl,de
    ld (SR_CTX + 5),hl
    ld de,SR_IO + 4
    ld a,(SR_WS + 209)
    cp 3
    jr nc,sr_pgn_san
    ld e,SR_IO + 5
    ld d,a
    jr sr_exec
sr_pgn_san:
    cp 4
    jr nz,sr_exec
    ld e,SR_IO + 6
    jr sr_exec
sr_board:
    ex de,hl
sr_exec:
    push bc
    push de
    call _spectrum_overlay_exec_cached
    pop bc
    ld a,l
    or a
    jr nz,sr_ran
; Nothing loaded. A lost UI is the caller to report (bit 2), after the
; cache cleanup, which cannot depend on the UI image.
    ld a,c
    dec a
    jr nz,sr_failed
    ld (ix+1),4
    ld a,(SR_WS + 213)
    or a
    jr z,sr_failed
    ld a,4
    ld (SR_WS + 204),a
    push bc
    ld de,SR_IO
    push de
    call _spectrum_overlay_exec_cached
    pop bc
; A failed cache delete (phase 9 pending) keeps any earlier notice.
sr_failed:
    xor a
    ld (SR_WS + 202),a
    ld a,(SR_WS + 201)
    cp 9
    jr nz,sr_notice
    ld a,c
    dec a
    jr nz,sr_reported
sr_notice:
    ld a,1
    ld (SR_WS + 211),a
    ld a,8
    ld (SR_WS + 201),a
sr_reported:
    ld a,c
    dec a
    add a,0xff
    sbc a,a
    and 1
    ld (SR_WS + 198),a
    jp sr_loop
; UI, SOURCE and the notes choose their next request; PGN may have.
sr_ran:
    ld a,c
    cp 16
    jp z,sr_loop
    cp 3
    jp c,sr_loop
    cp 12
    jp nz,sr_owner
    ld a,(SR_WS + 209)
    cp 3
    jr z,sr_consumed
    or a
    jr nz,sr_pgn_next
sr_consumed:
    ld a,(SR_WS + 207)
    ld hl,SR_CTX + 7
    sub (hl)
    ld (SR_WS + 206),a
sr_pgn_next:
    ld a,(SR_WS + 198)
    cp 12
    jp nz,sr_loop
    jp sr_owner
sr_exit:
    call _spectrum_input_flush_until_release
    ld a,(ix+0)
    or a
    jr z,sr_bits
    ld l,2
    call _spectrum_gui_show_board_page
sr_bits:
    pop bc
    pop ix
    ld a,c
    or b
    ld c,a
    ld a,(SR_WS + 211)
    or a
    jr z,sr_no_error
    set 1,c
sr_no_error:
    ld a,(SR_WS + 203)
    cp 0x91
    jr nz,sr_return
    set 3,c
sr_return:
    ld l,c
    ret
sr_dir:
    DEFM STUDY_DIR
    DEFB 0
#endasm
}
#else
/* The only hot addition: effects that must execute outside a cold overlay. */
uint8_t spectrum_study_run(const char *name) __z88dk_fastcall
{
#ifdef NETCHESSZX_HOST_TEST
    spectrum_study_t *w = spectrum_study_host_workspace;
#else
    /* A pointer here is smaller than study.h's fixed-address form. */
    spectrum_study_t *w = (spectrum_study_t *)NETCHESSZX_LOWRAM_MOVE_LOG_ADDR;
#endif
    uint8_t action;
    uint8_t overlay;
    uint8_t entry;
    uint8_t drawn = 0u;
    uint8_t lost = 0u;
    uint8_t san_ok;
    volatile uint8_t *ctx = spectrum_overlay_context;

    /* Not memset: zsdcc expands an even-length one into a call to
       l_setmem_hl, which nothing else resident links (+33 B). */
    {
        uint8_t *p = (uint8_t *)w;
        uint16_t n = sizeof(*w);

        do {
            *p++ = 0u;
        } while (--n);
    }
    entry = (uint8_t)((spectrum_append_text(
        spectrum_append_text(w->path, STUDY_DIR), name)[-1] | 0x20u) == 'n');
    w->kind = entry;
    /* Setup's NOTAT as shown: a review never commits Setup, while BOARD
       and SET already apply on selection. */
    w->san_mode = (uint8_t)(spectrum_setup_view.choice[SETUP_CHOICE_NOTATION] ==
                            NETCHESSZX_NOTATION_SAN);
    w->request = STUDY_SOURCE;
    spectrum_input_flush_until_release();
    while ((action = w->request) != STUDY_EXIT) {
        if (w->owner == STUDY_SOURCE && action != STUDY_UI) {
            /* Validation never waits for a frame, so scan the keyboard here. */
            spectrum_input_frame_tick();
            w->key = spectrum_key_poll();
            if (w->key == 27u || w->key == 0x8au) {
                w->ui_phase = 10u;
                w->request = STUDY_UI;
                continue;
            }
        }
        switch (action) {
        case STUDY_NEXT_SET:
            spectrum_setup_next_piece_set();
            break;
        case STUDY_RESET:
            spectrum_board_reset();
            w->result = 1u;
            break;
        case STUDY_LEGAL:
            w->result = spectrum_board_is_legal_move(w->move);
            break;
        case STUDY_RESOLVE:
            w->result = spectrum_board_resolve(
                (const uint8_t *)&w->source.pgn.action);
            break;
        case STUDY_APPLY:
            /* Validation records the SAN with its +/# for the panel; stepping
               replays records that already carry it. */
            san_ok = 0u;
            if (w->owner == STUDY_SOURCE) {
                /* BOARD's undo writes only record.undo; SAN can stay in its
                   final cache slot across the following overlay call. */
                memset(w->record.san, 0, STUDY_SAN_SIZE);
                san_ok = spectrum_board_move_san_base(w->move, w->record.san);
            }
            w->result = spectrum_board_apply_trusted_move_with_undo(
                w->move, &w->record.undo);
            if (w->result && w->owner == STUDY_SOURCE) {
                if (san_ok) {
                    w->check = spectrum_board_san_append_suffix(w->record.san);
                } else {
                    w->check = spectrum_board_check_state();
                }
            }
            break;
        case STUDY_UNDO:
            w->result = spectrum_board_undo_restore(&w->record.undo);
            break;
        case STUDY_DECODE:
            w->result = spectrum_restore_decode(w->source.stj.b64,
                &w->source.stj.final, &w->source.stj.meta);
            break;
        case STUDY_SNAPSHOT:
            SPECTRUM_OVL_CTX_SET16(0u, 1u, (uint16_t)(w->snapshot_current ?
                (spectrum_board_snapshot_t *)w->io : &w->source.stj.final));
            w->result = spectrum_overlay_exec_cached(SPECTRUM_OVL_BOARD,
                SPECTRUM_OVL_BOARD_SNAPSHOT_SAVE);
            break;
        case STUDY_RESTORE:
            w->result = spectrum_board_snapshot_restore(&w->source.stj.final);
            break;
        case STUDY_CHECK:
            w->result = spectrum_board_check_state();
            break;
        default:
            if (action == STUDY_UI && w->ui_phase == 2u && !drawn) {
                /* Painted once: banner and frame stay, and the Setup panel
                   becomes the game panel (STUDY and REVIEW_IO paint its
                   move list, which may take the chat area too). Steps
                   redraw only the squares they change; the caller repaints
                   Setup after. */
                spectrum_info_show_game(netchesszx_review_flags &
                    (NETCHESSZX_REVIEW_INFO | NETCHESSZX_REVIEW_NOTES) ?
                    SPECTRUM_PANEL_INFO : SPECTRUM_PANEL_MOVES);
                ctx[SPECTRUM_OVL_CTX_STATUS_REVIEW] = 1u;
                (void)spectrum_overlay_exec_cached(SPECTRUM_OVL_STATUS,
                    SPECTRUM_OVL_STATUS_MOVES_HEADER);
                drawn = 1u;
                /* Off the FILE page while the board shows: square redraws
                   skip a covered board. Exit puts the page back, so the
                   caller's close repaints the board area. */
                (void)spectrum_gui_show_board_page(0u);
                spectrum_gui_set_board_pieces_visible(1u);
                spectrum_render_board_area(spectrum_board_cells());
            }
            if (action == STUDY_HELP) {
                if (spectrum_help_open(7u)) {
                    spectrum_input_flush_until_release();
                    for (;;) {
                        uint8_t hk;
                        spectrum_frame_wait();
                        spectrum_app_tick();
                        hk = spectrum_key_poll();
                        if (hk && !spectrum_help_step(hk)) {
                            break;
                        }
                    }
                    spectrum_input_flush_until_release();
                    spectrum_info_show_game(netchesszx_review_flags &
                        (NETCHESSZX_REVIEW_INFO | NETCHESSZX_REVIEW_NOTES) ?
                        SPECTRUM_PANEL_INFO : SPECTRUM_PANEL_MOVES);
                    ctx[SPECTRUM_OVL_CTX_STATUS_REVIEW] = 1u;
                    (void)spectrum_overlay_exec_cached(SPECTRUM_OVL_STATUS,
                        SPECTRUM_OVL_STATUS_MOVES_HEADER);
                    w->marked = 0xffffu;
                    if (w->chat & (STUDY_CHAT_INFO | STUDY_CHAT_NOTES | STUDY_CHAT_SHOWN)) {
                        w->chat = (uint8_t)((w->chat & (uint8_t)~STUDY_CHAT_SHOWN) | STUDY_CHAT_FRESH);
                    }
                    if (w->total) {
                        w->io_op = STUDY_PAINT_WINDOW;
                        w->owner = STUDY_UI;
                        w->request = STUDY_IO;
                        w->ui_phase = 11u;
                        continue;
                    }
                }
                w->request = STUDY_UI;
                w->ui_phase = 2u;
                continue;
            }
            overlay = action == STUDY_UI ? SPECTRUM_OVL_STUDY :
                      action == STUDY_SOURCE ? (w->kind && w->owner != STUDY_UI ?
                          SPECTRUM_OVL_REVIEW_PGN : SPECTRUM_OVL_REVIEW) :
                      SPECTRUM_OVL_REVIEW_IO;
            entry = 0u;
            /* Study and PGN overlays reach the workspace at its fixed
               address (study.h, pgn.h); only FEED/TAG take ctx input. */
            if (action == STUDY_STJ_NOTES) {
                overlay = SPECTRUM_OVL_BOARD;
                entry = SPECTRUM_OVL_BOARD_REVIEW_NOTES;
            } else if (action == STUDY_INFO) {
                overlay = SPECTRUM_OVL_RESTORE;
                entry = SPECTRUM_OVL_RESTORE_REVIEW_INFO;
            } else if (action == STUDY_PGN) {
                SPECTRUM_OVL_CTX_SET16(5u, 6u,
                    (uint16_t)(w->input + w->input_pos));
                ctx[7] = (uint8_t)(w->input_len - w->input_pos);
                overlay = SPECTRUM_OVL_PGN_TEXT;
                if (w->pgn_op < 3u) {
                    overlay = SPECTRUM_OVL_PGN_TAG;
                    entry = w->pgn_op;
                } else if (w->pgn_op == SPECTRUM_PGN_PARSE_SAN) {
                    overlay = SPECTRUM_OVL_PGN_SAN;
                }
            }
            if (!spectrum_overlay_exec_cached(overlay, entry)) {
                if (action == STUDY_UI) {
                    /* Nothing reported it: the caller does (bit 2). */
                    lost = 4u;
                    if (w->cache_owned) {
                        /* Cleanup cannot depend on the UI image loading. */
                        w->io_op = STUDY_DELETE_CACHE;
                        spectrum_overlay_exec_cached(SPECTRUM_OVL_REVIEW_IO, 0u);
                    }
                }
                /* A failed cache delete (phase 9 pending) reports as a
                   cleanup failure and exits. Preserve any earlier notice. */
                w->result = 0u;
                if (w->ui_phase != 9u || action == STUDY_UI) {
                    w->error = 1u;
                    w->ui_phase = 8u;
                }
                w->request = action == STUDY_UI ? STUDY_EXIT : STUDY_UI;
                continue;
            }
            if (action == STUDY_PGN &&
                (w->pgn_op == SPECTRUM_PGN_FEED || w->pgn_op == SPECTRUM_PGN_TAG)) {
                w->input_pos = (uint8_t)(w->input_len - ctx[7]);
            }
            if (action == STUDY_STJ_NOTES ||
                (action == STUDY_PGN && w->request != STUDY_PGN)) {
                continue; /* SAN or the INFO header requested another effect. */
            }
            /* UI/SOURCE choose their next request; effects return to owner. */
            if (action <= STUDY_SOURCE) {
                continue;
            }
            break;
        }
        w->request = w->owner;
    }
    spectrum_input_flush_until_release();
    if (drawn) {
        (void)spectrum_gui_show_fileui();
    }
    return (uint8_t)(drawn | lost | (w->error ? 2u : 0u) |
                     (w->key == SPECTRUM_GUI_KEY_MENU_FILE ? 8u : 0u));
}
#endif
