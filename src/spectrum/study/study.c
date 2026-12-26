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
#include "spectrum/study/study_run_layout.h"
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

/* The vector of the body predefines 1 to keep it here on SpectraNext too. */
#ifndef STUDY_RUN_RESIDENT
#ifdef NETCHESSZX_SPECTRANEXT
#define STUDY_RUN_RESIDENT 0
#else
#define STUDY_RUN_RESIDENT 1
#endif
#endif
#if STUDY_RUN_RESIDENT
uint8_t spectrum_study_run(const char *name) __z88dk_fastcall __naked
{
    (void)name;
#include "spectrum/study/study_run_asm.inc"
}
#else
typedef char spectrum_study_stage_contract[
    NETCHESSZX_LOWRAM_SPXN_OVERLAY_STAGE_ADDR == 0x6820 &&
    SPECTRUM_OVL_PAIR(SPECTRUM_OVL_STUDY, SPECTRUM_OVL_STUDY_INSTALL) ==
        0x0116 &&
    SPECTRUM_OVL_PAIR(SPECTRUM_OVL_STUDY, SPECTRUM_OVL_STUDY_COMPUTER) ==
        0x0216 ? 1 : -1];

/* STUDY copies the body to the overlay loading stage, idle outside a cold
   boot, the MATCH picker and GAME: CPU. It calls overlays itself, so it runs
   once the installer has returned. 6: an error the caller reports. */
uint8_t spectrum_study_run(const char *name) __z88dk_fastcall __naked
{
    (void)name;
#asm
    push hl
    ld hl,0x0116
    call _spectrum_overlay_exec_cached
    ld a,l
    pop hl
    or a
    jp nz,NETCHESSZX_LOWRAM_SPXN_OVERLAY_STAGE_ADDR
    ld l,6
    ret
#endasm
}
#endif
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
