#include "spectrum/study/study.h"
typedef char study_xfs_cache_path_size[
    STUDY_XFS_CACHE_PATH_SIZE == sizeof("/CFG/SHATREV.TMP") ? 1 : -1];
#include "spectrum/ui/setup.h"
#include "spectrum/ui/gui.h"
#include "spectrum/ui/board_view.h"
#include "spectrum/ui/info_panel.h"
#include "spectrum/session/timing.h"
#include "common/savegame/journal.h"
#include "common/savegame/savegame_wire.h"
#include "common/chess/pgn_internal.h"
#include "spectrum/overlay/overlay.h"
#include "spectrum/restore/restore.h"
#include "spectrum/board/san.h"
#include "spectrum/study/panel.h"
#include "spectrum/config/session.h"
#include <stdio.h>
#include <string.h>

static spectrum_study_t workspace;
spectrum_study_t *spectrum_study_host_workspace = &workspace;
volatile uint8_t netchesszx_host_overlay_context[8];
static unsigned failures;
#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "FAIL %d: %s\n", __LINE__, #x); ++failures; } } while (0)

const uint8_t taboption_menu[] = {0u};
static const void *menu_descriptor = taboption_menu;
static uint8_t menu_visible, menu_focus, menu_item;
static unsigned flips, themes, sets, restores;
#ifdef NETCHESSZX_BOARD_3D
static unsigned views;
#endif
static uint8_t in_study_ui;
uint8_t netchesszx_board_theme_index, netchesszx_piece_set_index;
uint8_t netchesszx_review_flags, netchesszx_review_every_x;
uint8_t net_uart_direct_idle_ticks = 75u;

void taboption_set_menu(const void *menu)
{
    menu_descriptor = menu;
    menu_focus = menu_item = 0u;
}
void spectrum_gui_hide_menu(void) { menu_visible = 0u; }
uint8_t spectrum_gui_handle_menu_key(uint8_t k)
{
    const spectrum_study_menu_t *menu = menu_descriptor;
    uint8_t tab = menu->tabs[menu_focus];
    uint8_t count = (uint8_t)(tab & 7u);
    CHECK(menu == &spectrum_study_menu);
    if (k == SPECTRUM_GUI_KEY_MENU) {
        menu_visible ^= 1u;
    } else if (menu_visible) {
        if (k == 0x83u || k == 0x84u) {
            menu_focus = (uint8_t)((menu_focus +
                (k == 0x84u ? 1u : (uint8_t)(menu->count - 1u))) % menu->count);
            menu_item = 0u;
        } else if (k == 0x81u || k == 0x82u) {
            if (count) {
                menu_item = (uint8_t)((menu_item + (k == 0x82u ? 1u :
                    count - 1u)) % count);
            }
        } else if (k == 13u || k == 32u) {
            spectrum_gui_hide_menu();
            menu->callbacks[(tab >> 3u) + menu_item]();
        }
    }
    return 0u;
}
void spectrum_gui_toggle_board_view(void) { ++flips; }
void netchesszx_board_theme_apply(uint8_t theme)
{
    netchesszx_board_theme_index = (uint8_t)(theme % 5u);
    ++themes;
}
void spectrum_gui_restore_board_area(void) { ++restores; }
uint8_t spectrum_help_open(uint8_t page) { (void)page; return 0u; }
uint8_t spectrum_help_step(uint8_t key) { (void)key; return 0u; }
#ifdef NETCHESSZX_BOARD_3D
void spectrum_next_3d_toggle(void)
{
    CHECK(!menu_visible && menu_descriptor == taboption_menu);
    ++views;
}
#endif
void spectrum_setup_next_piece_set(void)
{
    CHECK(!in_study_ui && menu_descriptor == taboption_menu && !menu_visible);
    netchesszx_piece_set_index = (uint8_t)((netchesszx_piece_set_index + 1u) % 3u);
    ++sets;
}

uint8_t review_step_ovl(uint8_t *ctx);
uint8_t review_notes_ovl(uint8_t *ctx);
uint8_t review_pgn_step_ovl(uint8_t *ctx);
uint8_t study_step_ovl(uint8_t *ctx);
uint8_t review_io_ovl(uint8_t *ctx);
uint8_t pgn_parse_san_ovl(uint8_t *ctx);
uint8_t pgn_finish_ovl(uint8_t *ctx);
uint8_t review_info_ovl(uint8_t *ctx);
uint8_t esx_handle;
uint16_t esx_buf, esx_count, esx_result;
static uint8_t source[8192], original[8192], cache_bytes[16384];
/* SHATNOT.TMP: handle 3. */
static uint8_t notes_bytes[1024], notes_exist;
static uint16_t notes_len;
static unsigned notes_creates, notes_deletes, chat_clears;
static unsigned notes_opens;
/* Fault stages: index, first source chunk, continuation; operations:
   open, seek, read, close, short index read. */
static uint8_t note_fail_stage, note_fail_op;
static uint8_t note_fault(uint8_t op, uint8_t handle)
{
    uint8_t stage = handle == 3u ? 1u : handle == 1u ?
        (workspace.chat & STUDY_CHAT_WRAP ? 3u : 2u) : 0u;
    if (workspace.owner == STUDY_PGN && stage == note_fail_stage &&
        op == note_fail_op) {
        note_fail_op = 0u;
        return 1u;
    }
    return 0u;
}
static uint32_t file_pos;
static uint16_t source_len, cache_len;
static uint8_t cache_exists, read_error, fail_read, fail_write, fail_close;
static uint8_t fail_cache_close;
static uint8_t fail_create, fail_open, fail_seek;
static unsigned source_writes, deletes, creates;
static struct {
    unsigned open, create, update, close, seek, read, write, unlink;
} sd_calls;
#ifdef NETCHESSZX_CLASSIC_BOOT
#define RAM_CAPACITY 14336u
static uint8_t ram_cache[RAM_CAPACITY];
static uint16_t ram_capacity;
static uint8_t fail_ram_read, fail_ram_write;
static unsigned ram_reads, ram_writes;

uint16_t study_ram_capacity(void) { return ram_capacity; }
uint8_t study_ram_transfer(uint16_t request)
{
    uint16_t offset = request & 0x7fffu;
    uint8_t writing = (uint8_t)((request & 0x8000u) != 0u);
    uint8_t *fault = writing ? &fail_ram_write : &fail_ram_read;
    if (writing) { ++ram_writes; } else { ++ram_reads; }
    if (*fault) { *fault = 0u; return 0u; }
    if (!ram_capacity || offset > ram_capacity ||
        esx_count > ram_capacity - offset) { return 0u; }
    CHECK(esx_count <= sizeof(workspace.io));
    if (writing) { memcpy(ram_cache + offset, workspace.io, esx_count); }
    else { memcpy(workspace.io, ram_cache + offset, esx_count); }
    return 1u;
}

static unsigned sd_total(void)
{
    return sd_calls.open + sd_calls.create + sd_calls.update + sd_calls.close +
        sd_calls.seek + sd_calls.read + sd_calls.write + sd_calls.unlink;
}
#endif
static uint8_t keys[128], key_count, key_pos, key_release, press_without_release;
static char status_text[64];
static uint8_t coordinator_test, cancel_when, cancel_delivered, pieces_visible;
static uint8_t fail_ui_once, fail_io_delete;
static unsigned source_polls, overlay_calls, flushes, board_renders;
static unsigned pgn_owner_calls, pgn_san_calls, pgn_resolve_bounces;
static unsigned source_reads_with_batch;
static spectrum_board_snapshot_t rendered[16];
static uint16_t rendered_cursor[16];
/* What the board on screen shows: a full paint copies every square, a step
   only the squares it redraws, so a missed square stays stale here too. */
static char shown[64];

void esx_fopen(const char *path)
{
    ++sd_calls.open;
    if (fail_open) { fail_open = esx_handle = 0u; return; }
    esx_handle = strcmp(path, workspace.path) == 0 ? 1u :
        (cache_exists && strstr(path, "SHATREV.TMP") ? 2u :
         (notes_exist && strstr(path, "SHATNOT.TMP") ? 3u : 0u));
    if (strstr(path, "SHATNOT.TMP")) { ++notes_opens; }
    if (note_fault(1u, esx_handle)) { esx_handle = 0u; }
    file_pos = 0u;
}
void esx_fcreate(const char *path)
{
    ++sd_calls.create;
    if (fail_create) { fail_create = esx_handle = 0u; return; }
    if (strstr(path, "SHATNOT.TMP")) {
        esx_handle = 3u;
        notes_exist = 1u;
        notes_len = 0u;
        ++notes_creates;
        return;
    }
    if (!strstr(path, "SHATREV.TMP")) { ++source_writes; }
    esx_handle = 2u;
    cache_exists = 1u;
    cache_len = 0u;
    ++creates;
}
void study_open_update(const char *path)
{
    ++sd_calls.update;
    if (fail_open) { fail_open = esx_handle = 0u; return; }
    if (strstr(path, "SHATNOT.TMP")) {
        esx_handle = notes_exist ? 3u : 0u;
        return;
    }
    if (!strstr(path, "SHATREV.TMP")) { ++source_writes; }
    esx_handle = cache_exists ? 2u : 0u;
}
uint8_t esx_fclose(void)
{
    uint8_t failed = (uint8_t)(fail_close || note_fault(4u, esx_handle));
    ++sd_calls.close;
    if (esx_handle == 2u && fail_cache_close) {
        failed = 1u;
        fail_cache_close = 0u;
    }
    fail_close = 0u;
    esx_handle = 0u;
    return failed;
}
uint8_t study_seek32(const uint32_t *offset)
{
    ++sd_calls.seek;
    if (fail_seek || note_fault(2u, esx_handle)) { fail_seek = 0u; return 0u; }
    file_pos = *offset;
    return 1u;
}
void esx_fread(void)
{
    uint16_t len = esx_handle == 1u ? source_len :
        esx_handle == 3u ? notes_len : cache_len;
    const uint8_t *bytes = esx_handle == 1u ? source :
        esx_handle == 3u ? notes_bytes : cache_bytes;
    ++sd_calls.read;
    esx_result = 0u;
    read_error = (uint8_t)(fail_read || note_fault(3u, esx_handle));
    fail_read = 0u;
    if (!read_error && file_pos < len) {
        esx_result = (uint16_t)(len - file_pos);
        if (esx_result > esx_count) { esx_result = esx_count; }
        if (note_fault(5u, esx_handle) && esx_result) { --esx_result; }
        uint8_t *buffer = esx_buf == (uint16_t)(uintptr_t)workspace.io ?
            STUDY_HEADER_BYTES(&workspace) : workspace.input;
        CHECK(esx_buf == (uint16_t)(uintptr_t)buffer);
        memcpy(buffer, bytes + file_pos, esx_result);
        file_pos += esx_result; /* sequential reads, like esxDOS and XFS */
    }
}
static unsigned source_reads;
uint8_t study_read(void)
{
    if (esx_handle == 1u && workspace.io_op == STUDY_READ_SOURCE) {
        ++source_reads;
        source_reads_with_batch += workspace.kind && workspace.batch_count;
    }
    esx_fread();
    return (uint8_t)!read_error;
}
void esx_fwrite(void)
{
    ++sd_calls.write;
    CHECK(esx_handle == 2u || esx_handle == 3u);
    esx_result = fail_write ? (uint16_t)(esx_count - 1u) : esx_count;
    fail_write = 0u;
    if (esx_handle == 3u) {
        const void *entry = workspace.kind ? (void *)&workspace.record : (void *)workspace.io;
        CHECK(esx_buf == (uint16_t)(uintptr_t)entry);
        CHECK(file_pos + esx_count <= sizeof(notes_bytes));
        memcpy(notes_bytes + file_pos, entry, esx_result);
        if (file_pos + esx_result > notes_len) {
            notes_len = (uint16_t)(file_pos + esx_result);
        }
        return;
    }
    CHECK(file_pos + esx_count <= sizeof(cache_bytes));
    memcpy(cache_bytes + file_pos, workspace.io, esx_result);
    if (file_pos + esx_result > cache_len) {
        cache_len = (uint16_t)(file_pos + esx_result);
    }
}
static uint8_t fail_unlink;
void esx_funlink(const char *path)
{
    ++sd_calls.unlink;
    if (strstr(path, "SHATNOT.TMP")) {
        esx_result = notes_exist;
        notes_deletes += notes_exist;
        notes_exist = 0u;
        return;
    }
    CHECK(strstr(path, "SHATREV.TMP") != 0);
    ++deletes;
    if (fail_unlink) {
        esx_result = 0u; /* F_UNLINK failed: the file stays */
        return;
    }
    esx_result = cache_exists;
    cache_exists = 0u;
}

static unsigned frame_ticks, frame_waits, key_delay;
static uint8_t tick_pending;
void spectrum_input_frame_tick(void) { ++frame_ticks; tick_pending = 1u; }
void spectrum_gui_tick(void) {}
void spectrum_frame_wait(void) { ++frame_waits; }
uint8_t spectrum_key_poll(void)
{
    if (key_delay) { --key_delay; return 0u; }
    if (coordinator_test && workspace.owner == STUDY_SOURCE &&
        workspace.request != STUDY_UI) {
        ++source_polls;
        if (!tick_pending) { return 0u; }
        tick_pending = 0u;
        if (!cancel_delivered &&
            ((cancel_when == 1u && workspace.request == STUDY_IO &&
              workspace.io_op == STUDY_CREATE_CACHE && !workspace.cache_owned) ||
             (cancel_when == 2u && workspace.cache_owned) ||
             (cancel_when == 3u && workspace.error == 5u) ||
             (cancel_when == 4u && workspace.batch_count != 0u))) {
            cancel_delivered = 1u;
            return 27u;
        }
        return 0u;
    }
    if (press_without_release) {
        press_without_release = 0u;
        CHECK(key_pos < key_count);
        return keys[key_pos++];
    }
    key_release ^= 1u;
    if (key_release) { return 0u; }
    if (key_pos < key_count && keys[key_pos] == 1u) {
        if (workspace.playing && workspace.cursor < workspace.total) { return 0u; }
        ++key_pos;
        return 0u;
    }
    if (key_pos == key_count && workspace.playing) { return 0u; }
    CHECK(key_pos < key_count);
    return key_pos < key_count ? keys[key_pos++] : 27u;
}
static unsigned panel_clears;
void spectrum_info_clear_tail(uint8_t row) { (void)row; ++panel_clears; }
/* Review move panel: one text row per 6-pixel line, columns from the panel
   text column; the header row is kept apart. */
uint8_t netchesszx_notation = NETCHESSZX_NOTATION_SAN;
uint8_t netchesszx_review_flags; /* Setup's REVIEW options */
/* study.c takes NOTAT from Setup's shown choice. */
static spectrum_setup_view_t study_setup_view = {
    .choice = {[SETUP_CHOICE_NOTATION] = NETCHESSZX_NOTATION_SAN}
};
const volatile spectrum_setup_view_t *netchesszx_host_setup_view(void)
{
    return &study_setup_view;
}
static char panel[STUDY_PANEL_ROWS][STUDY_PANEL_WIDTH + 1u];
static unsigned panel_paints, panel_games;
/* The CHAT area and the header labels PGN_TAG and PGN_SAN paint. */
static char chat[NETCHESSZX_CHAT_ROWS][STUDY_PANEL_WIDTH + 1u];
static uint8_t chat_attr[NETCHESSZX_CHAT_ROWS];
static char labels[2][STUDY_INFO_NAME + 1u];
static unsigned chat_paints, label_paints;
void spectrum_info_show_game(uint8_t profile)
{
    CHECK(profile == (netchesszx_review_flags &
          (NETCHESSZX_REVIEW_INFO | NETCHESSZX_REVIEW_NOTES) ?
          SPECTRUM_PANEL_INFO : SPECTRUM_PANEL_MOVES));
    memset(panel, 0, sizeof(panel));
    memset(chat, 0, sizeof(chat));
    memset(labels, 0, sizeof(labels));
    ++panel_games;
}
void spectrum_render_ikkle_abs_at(const char *spec)
{
    uint8_t y = (uint8_t)spec[0];
    uint8_t col = (uint8_t)(spec[1] - STUDY_PANEL_COL);
    uint8_t row = (uint8_t)((y - NETCHESSZX_INFO_MOVES_FIRST_Y) /
                            NETCHESSZX_INFO_TIGHT_LINE_STEP);
    size_t n = strlen(spec + 3);
    uint8_t rows = (uint8_t)(0u - workspace.panel_neg_rows);

    if (y == STUDY_HEADER_Y) {
        uint8_t black = (uint8_t)spec[1] == NETCHESSZX_MOVES_HEADER_BLACK_TEXT_COL;
        CHECK(black || (uint8_t)spec[1] == NETCHESSZX_MOVES_HEADER_WHITE_TEXT_COL);
        CHECK(n == STUDY_INFO_NAME && (uint8_t)spec[2] == NETCHESSZX_ATTR_STATUS);
        memcpy(labels[black], spec + 3, STUDY_INFO_NAME);
        ++label_paints;
        return;
    }
    if (rows == NETCHESSZX_MOVE_ROWS && y >= NETCHESSZX_INFO_CHAT_FIRST_Y) {
        /* CHAT rows below the game's moves area, from the panel column. */
        row = (uint8_t)((y - NETCHESSZX_INFO_CHAT_FIRST_Y) /
                        NETCHESSZX_INFO_TIGHT_LINE_STEP);
        CHECK(STUDY_CHAT_Y(row) == y);
        CHECK(row < NETCHESSZX_CHAT_ROWS && col + n <= STUDY_PANEL_WIDTH);
        if (row < NETCHESSZX_CHAT_ROWS && col + n <= STUDY_PANEL_WIDTH) {
            memcpy(&chat[row][col], spec + 3, n + 1u);
            chat_attr[row] = (uint8_t)spec[2];
            ++chat_paints;
        }
        return;
    }
    CHECK(y >= NETCHESSZX_INFO_MOVES_FIRST_Y && row < rows);
    CHECK(STUDY_PANEL_Y(row) == y && col + n <= STUDY_PANEL_WIDTH);
    if (row < STUDY_PANEL_ROWS && col + n <= STUDY_PANEL_WIDTH) {
        memcpy(&panel[row][col], spec + 3, n);
        panel_paints += n == STUDY_PANEL_WIDTH;
    }
}
/* PGN_SAN blanks the note rows: pixels from y down to the notice row. */
void study_chat_clear(uint8_t y)
{
    uint8_t row = (uint8_t)((y - NETCHESSZX_INFO_CHAT_FIRST_Y) /
                            NETCHESSZX_INFO_TIGHT_LINE_STEP);

    CHECK(STUDY_CHAT_Y(row) == y && row < NETCHESSZX_CHAT_ROWS);
    while (row < NETCHESSZX_CHAT_ROWS) {
        chat[row++][0] = '\0';
    }
    ++chat_clears;
}

void spectrum_render_board_area(const char *board)
{
    if (coordinator_test) {
        CHECK(pieces_visible == 1u);
        CHECK(board_renders < sizeof(rendered) / sizeof(rendered[0]));
        if (board_renders < sizeof(rendered) / sizeof(rendered[0])) {
            spectrum_board_snapshot_save(&rendered[board_renders]);
            CHECK(memcmp(board, rendered[board_renders].cells, 64u) == 0);
            rendered_cursor[board_renders] = workspace.cursor;
            ++board_renders;
        }
    }
    memcpy(shown, board, 64u);
}
void spectrum_gui_set_board_pieces_visible(uint8_t visible) { pieces_visible = visible; }
/* 2 = FILE page: square redraws are skipped while it covers the board. */
static uint8_t board_page = 2u;
uint8_t spectrum_gui_show_board_page(uint8_t page) { board_page = page; return 1u; }
void spectrum_input_flush_until_release(void) { ++flushes; key_release = 0u; }
/* The input row, and the last non-empty text it showed (GOTO's prompt). */
static char input_text[64], prompt_text[64];
static unsigned input_renders;
void spectrum_render_input(const char *text)
{
    snprintf(input_text, sizeof(input_text), "%s", text);
    if (*text) { snprintf(prompt_text, sizeof(prompt_text), "%s", text); }
    ++input_renders;
}
void spectrum_render_input_cell(const char *spec)
{
    size_t col = (uint8_t)spec[0];
    CHECK(col == strlen(input_text) || col + 1u == strlen(input_text));
    if (col + 1u >= sizeof(input_text)) { return; }
    input_text[col] = spec[1] == ' ' ? '\0' : spec[1];
    input_text[col + 1u] = '\0';
    snprintf(prompt_text, sizeof(prompt_text), "%s", input_text);
}
static unsigned progress_paints;
static char progress_last[40];
static uint8_t status_padded;
void spectrum_render_status(const char *text)
{
    snprintf(status_text, sizeof(status_text), "%s", text);
    status_padded = 0u; /* la marca dice si la última pintura rellenó la fila */
    if (strncmp(text, "VALIDATING GAME... ", 19u) == 0) {
        ++progress_paints;
        snprintf(progress_last, sizeof(progress_last), "%s", text);
    }
}
void spectrum_gui_set_status(const char *text) { spectrum_render_status(text); status_padded = 1u; }
static char notice_text[64];
static uint8_t notice_error;
static unsigned notice_paints;
void spectrum_gui_notify(const char *text, uint8_t is_error)
{
    snprintf(notice_text, sizeof(notice_text), "%s", text);
    notice_error = is_error;
}
void spectrum_gui_notify_persistent(const char *text)
{
    spectrum_gui_notify(text, 0u);
    ++notice_paints;
}
static unsigned square_redraws;
static unsigned header_paints;
void spectrum_gui_redraw_square(uint8_t row, uint8_t col)
{
    CHECK(board_page == 0u);
    shown[(row << 3) + col] = spectrum_board_cell(row, col);
    ++square_redraws;
}
void spectrum_gui_redraw_board_squares(void)
{
    CHECK(board_page == 0u);
    memcpy(shown, spectrum_board_cells(), 64u);
}
char *spectrum_append_text(char *dst, const char *src)
{
    while (*src) { *dst++ = *src++; }
    *dst = '\0';
    return dst;
}
char *spectrum_append_u16(char *dst, uint16_t value)
{
    int n = sprintf(dst, "%u", value);
    return dst + n;
}

static void pgn_effect(uint8_t *ctx)
{
    spectrum_pgn_state_t *p = &workspace.source.pgn;
    uint8_t active;
    int rc;

    switch (workspace.pgn_op) {
    case SPECTRUM_PGN_INIT:
        memset(p, 0, sizeof(*p));
        netchesszx_pgn_init(&p->parser);
        break;
    case SPECTRUM_PGN_FINISH:
        CHECK(pgn_finish_ovl(ctx));
        break;
    case SPECTRUM_PGN_PARSE_SAN:
        CHECK(pgn_parse_san_ovl(ctx));
        break;
    default:
        active = p->parser.tag_active;
        p->status = 0;
        while (workspace.input_pos < workspace.input_len) {
            p->byte = workspace.input[workspace.input_pos++];
            rc = active ? netchesszx_pgn_tag_feed(&p->parser, p->byte) :
                          netchesszx_pgn_lex(&p->parser, p->byte);
            p->status = (int8_t)rc;
            if (rc || active != p->parser.tag_active) { break; }
        }
        if (ctx != 0) {
            ctx[7] = (uint8_t)(workspace.input_len - workspace.input_pos);
        }
        break;
    }
}

uint8_t spectrum_restore_decode(const char *b64, spectrum_board_snapshot_t *snap,
                                netchesszx_save_meta_t *meta)
{
    uint8_t wire[45];
    netchesszx_save_state_t saved;
    if (netchesszx_save_wire_b64_decode(wire, sizeof(wire), b64, 60u) != 0 ||
        netchesszx_save_wire_unpack(&saved, wire, sizeof(wire)) != 0) {
        return 0u;
    }
    memcpy(snap->cells, saved.cells, 64u);
    snap->side = saved.side;
    snap->castle = saved.castle;
    snap->ep = (int8_t)saved.ep;
    meta->ply = saved.ply;
    meta->flags = saved.flags;
    meta->host_color = saved.host_color;
    meta->view_flags = saved.view_flags;
    memcpy(meta->timers, &saved.game_hour, sizeof(meta->timers));
    return 1u;
}

uint8_t spectrum_overlay_exec_cached(uint8_t overlay, uint8_t entry)
{
    uint8_t *ctx = (uint8_t *)netchesszx_host_overlay_context;
    CHECK(++overlay_calls < 100000u);
    if (overlay_calls >= 100000u) { return 0u; }
    switch (overlay) {
    case SPECTRUM_OVL_STUDY:
        CHECK(entry == 0u);
        if (fail_ui_once && workspace.cache_owned && workspace.ui_phase == 2u) {
            fail_ui_once = 0u;
            return 0u;
        }
        in_study_ui = 1u;
        {
            uint8_t result = study_step_ovl(ctx);
            in_study_ui = 0u;
            return result;
        }
    case SPECTRUM_OVL_REVIEW:
        CHECK(entry == 0u);
        return review_step_ovl(ctx);
    case SPECTRUM_OVL_REVIEW_PGN:
        CHECK(entry == 0u);
        ++pgn_owner_calls;
        pgn_resolve_bounces += workspace.phase == 22u &&
            workspace.source.pgn.status >= 0;
        return review_pgn_step_ovl(ctx);
    case SPECTRUM_OVL_REVIEW_IO:
        CHECK(entry == 0u);
        if (fail_io_delete && workspace.io_op == STUDY_DELETE_CACHE) {
            return 0u;
        }
        return review_io_ovl(ctx);
    case SPECTRUM_OVL_STATUS:
        /* The review header: colour words, once per review. */
        CHECK(entry == SPECTRUM_OVL_STATUS_MOVES_HEADER &&
              ctx[SPECTRUM_OVL_CTX_STATUS_REVIEW] == 1u);
        ++header_paints;
        return 1u;
    case SPECTRUM_OVL_BOARD:
        if (entry == SPECTRUM_OVL_BOARD_REVIEW_NOTES) { return review_notes_ovl(ctx); }
        CHECK(entry == SPECTRUM_OVL_BOARD_SNAPSHOT_SAVE);
        spectrum_board_snapshot_save(workspace.snapshot_current ?
            (spectrum_board_snapshot_t *)workspace.io : &workspace.source.stj.final);
        return 1u;
    case SPECTRUM_OVL_RESTORE:
        CHECK(entry == SPECTRUM_OVL_RESTORE_REVIEW_INFO);
        return review_info_ovl(ctx);
    case SPECTRUM_OVL_PGN_TEXT:
        CHECK(entry == 0u && workspace.pgn_op == SPECTRUM_PGN_FEED);
        break;
    case SPECTRUM_OVL_PGN_TAG:
        CHECK((entry == 0u && workspace.pgn_op == SPECTRUM_PGN_TAG) ||
              (entry == 1u && workspace.pgn_op == SPECTRUM_PGN_INIT) ||
              (entry == 2u && workspace.pgn_op == SPECTRUM_PGN_FINISH));
        break;
    case SPECTRUM_OVL_PGN_SAN:
        CHECK(entry == 0u && workspace.pgn_op == SPECTRUM_PGN_PARSE_SAN);
        ++pgn_san_calls;
        break;
    default:
        CHECK(0);
        return 0u;
    }
    CHECK(ctx[7] == workspace.input_len - workspace.input_pos);
    pgn_effect(ctx);
    return 1u;
}

/* Board effects the review UI requested, by action. */
static unsigned ui_effects[STUDY_RESOLVE + 1];

static void step(void)
{
    spectrum_study_t *w = &workspace;
    uint8_t ctx[8] = {0};
    uint8_t action = w->request;

    if (w->owner == STUDY_UI && action <= STUDY_RESOLVE) {
        ++ui_effects[action];
    }
    switch (action) {
    case STUDY_STJ_NOTES:
        CHECK(review_notes_ovl(ctx));
        return;
    case STUDY_NEXT_SET:
        spectrum_setup_next_piece_set();
        break;
    case STUDY_SOURCE:
        if (w->kind && w->owner != STUDY_UI) { CHECK(review_pgn_step_ovl(ctx)); }
        else { CHECK(review_step_ovl(ctx)); }
        return;
    case STUDY_UI:
        CHECK(study_step_ovl(ctx));
        return;
    case STUDY_IO:
        CHECK(review_io_ovl(ctx));
        break;
    case STUDY_RESET:
        spectrum_board_reset();
        w->result = 1u;
        break;
    case STUDY_LEGAL:
        w->result = spectrum_board_is_legal_move(w->move);
        break;
    case STUDY_RESOLVE:
        w->result = spectrum_board_resolve((const uint8_t *)&w->source.pgn.action);
        break;
    case STUDY_APPLY: {
        /* Mirrors study.c: validation records SAN and the board state. */
        char san[SPECTRUM_SAN_TEXT_MAX];
        uint8_t san_ok = (uint8_t)(w->owner == STUDY_SOURCE &&
                                   spectrum_board_move_san_base(w->move, san));
        w->result = spectrum_board_apply_trusted_move_with_undo(w->move,
                                                               &w->record.undo);
        if (w->result && w->owner == STUDY_SOURCE) {
            memset(w->record.san, 0, STUDY_SAN_SIZE);
            if (san_ok) {
                w->check = spectrum_board_san_append_suffix(san);
                strncpy(w->record.san, san, STUDY_SAN_SIZE - 1u);
            } else {
                w->check = spectrum_board_check_state();
            }
        }
        break;
    }
    case STUDY_UNDO:
        w->result = spectrum_board_undo_restore(&w->record.undo);
        break;
    case STUDY_DECODE:
        w->result = spectrum_restore_decode(w->source.stj.b64,
            &w->source.stj.final, &w->source.stj.meta);
        break;
    case STUDY_SNAPSHOT:
        spectrum_board_snapshot_save(w->snapshot_current ?
            (spectrum_board_snapshot_t *)w->io : &w->source.stj.final);
        w->result = 1u;
        break;
    case STUDY_RESTORE:
        w->result = spectrum_board_snapshot_restore(&w->source.stj.final);
        break;
    case STUDY_CHECK:
        w->result = spectrum_board_check_state();
        break;
    case STUDY_PGN:
        pgn_effect(0);
        if (w->pgn_op == SPECTRUM_PGN_PARSE_SAN ||
            w->request == STUDY_INFO) { return; }
        break;
    case STUDY_INFO:
        CHECK(review_info_ovl(0));
        break;
    default:
        CHECK(0);
    }
    w->request = w->owner;
}

static void until_ready(void)
{
    unsigned budget = 100000u;
    do {
        step();
    } while ((workspace.request != STUDY_UI || workspace.ui_phase == 1u) && --budget);
    CHECK(budget != 0u);
    CHECK(memcmp(source, original, source_len) == 0);
    CHECK(source_writes == 0u);
}

static void start(uint8_t kind)
{
    memset(&workspace, 0, sizeof(workspace));
    workspace.kind = kind;
    strcpy(workspace.path, kind ? "/SYS/CONFIG/TEST.PGN" : "/SYS/CONFIG/TEST.STJ");
    workspace.request = STUDY_SOURCE;
    memcpy(original, source, source_len);
    until_ready();
    memcpy(shown, spectrum_board_cells(), 64u); /* study.c paints it once */
    board_page = 0u; /* and leaves the FILE page while it shows */
}

/* Runs until every key is read and the UI waits again. */
static void run_keys(const uint8_t *seq, uint8_t n)
{
    memcpy(keys, seq, n);
    key_count = n;
    key_pos = key_release = 0u;
    step();
    while (workspace.request != STUDY_EXIT &&
           !(workspace.request == STUDY_UI && workspace.ui_phase == 2u &&
             key_pos == key_count)) {
        step();
    }
    CHECK(memcmp(source, original, source_len) == 0);
    /* The partial redraws left the screen equal to the board. */
    if (workspace.request == STUDY_UI && workspace.ui_phase == 2u) {
        CHECK(memcmp(shown, spectrum_board_cells(), 64u) == 0);
    }
}

static void command(uint8_t key)
{
    run_keys(&key, 1u);
}

static uint16_t packed(const char *move)
{
    uint8_t from = (uint8_t)(('8' - move[1]) * 8u + move[0] - 'a');
    uint8_t to = (uint8_t)(('8' - move[3]) * 8u + move[2] - 'a');
    uint8_t promo = !move[4] ? 0u : move[4] == 'q' ? 1u :
        move[4] == 'r' ? 2u : move[4] == 'b' ? 3u : 4u;
    return NETCHESSZX_JOURNAL_PACK_MOVE(from, to, promo);
}

static void put_word(uint8_t *bytes, uint16_t value)
{
    bytes[0] = (uint8_t)value;
    bytes[1] = (uint8_t)(value >> 8);
}

static void make_stj(const uint16_t *records, uint16_t count,
                     const spectrum_board_snapshot_t *final, uint16_t ply)
{
    netchesszx_save_state_t state = {0};
    uint8_t wire[45];
    uint16_t i;

    memset(source, 0, sizeof(source));
    memcpy(source, "STJ1\1\1\114\0", 8u);
    put_word(source + 8u, count);
    memcpy(state.cells, final->cells, 64u);
    state.side = final->side;
    state.castle = final->castle;
    state.ep = (uint8_t)final->ep;
    state.ply = ply;
    CHECK(netchesszx_save_wire_pack(wire, sizeof(wire), &state) == 0);
    CHECK(netchesszx_save_wire_b64_encode((char *)source + 16u, 60u,
                                          wire, sizeof(wire)) == 0);
    for (i = 0u; i < count; ++i) { put_word(source + 76u + i * 2u, records[i]); }
    put_word(source + 10u, netchesszx_crc16_ccitt(0xffffu, source + 76u,
                                                (uint16_t)(count * 2u)));
    put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 76u));
    source_len = (uint16_t)(76u + count * 2u);
}

/* Rewrite the STJ1 in source as STJ2: INFO at 76..107 (covered by the
   header CRC), the body moved after it (docs/save-format-stj2.md). */
static void upgrade_stj2(void)
{
    static const uint8_t info[32] = {
        'P', 'E', 'P', 'E', 0, 0, 0, 0, 0, 0,
        'I', 'G', 'N', 'A', 'C', 'I', 'O', 0, 0, 0,
        2u, 0u, 0u, 2u, 0x7eu, 0x5du, 0xa0u, 0x80u, 0, 0, 0, 0};
    uint16_t crc;

    CHECK(source_len + 32u <= sizeof(source));
    memmove(source + 108u, source + 76u, (size_t)(source_len - 76u));
    memcpy(source + 76u, info, sizeof(info));
    source[3] = '2';
    source[4] = 2u;
    source[6] = 108u;
    put_word(source + 14u, 0u);
    crc = netchesszx_crc16_ccitt(0xffffu, source, 108u);
    put_word(source + 14u, crc);
    source_len = (uint16_t)(source_len + 32u);
}

/* Clear the STJ1 COMPLETE flag and reseal the header. */
static void no_history(void)
{
    source[5] = 0u;
    put_word(source + 14u, 0u);
    put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 76u));
}

static void roundtrip(const char *const *moves, uint16_t count)
{
    spectrum_board_snapshot_t snapshots[32];
    spectrum_board_snapshot_t got;
    uint16_t records[32];
    uint16_t i;

    CHECK(count < 32u);
    spectrum_board_reset();
    spectrum_board_snapshot_save(&snapshots[0]);
    for (i = 0u; i < count; ++i) {
        CHECK(spectrum_board_apply_move(moves[i]));
        spectrum_board_snapshot_save(&snapshots[i + 1u]);
        records[i] = packed(moves[i]);
    }
    make_stj(records, count, &snapshots[count], count);
    start(0u);
    CHECK(workspace.ui_phase == 2u && workspace.total == count);
    CHECK(workspace.cursor == 0u && memcmp(spectrum_board_cells(), snapshots[0].cells, 64u) == 0);
    command('a');
    for (i = count; i != 0u; --i) {
        command('o');
        CHECK(workspace.cursor == i - 1u);
        spectrum_board_snapshot_save(&got);
        CHECK(memcmp(&got, &snapshots[i - 1u], sizeof(got)) == 0);
    }
    for (i = 0u; i < count; ++i) {
        command('p');
        CHECK(workspace.cursor == i + 1u);
        spectrum_board_snapshot_save(&got);
        CHECK(memcmp(&got, &snapshots[i + 1u], sizeof(got)) == 0);
    }
    command('q');
    spectrum_board_snapshot_save(&got);
    CHECK(workspace.cursor == 0u && memcmp(&got, &snapshots[0], sizeof(got)) == 0);
    command('a');
    spectrum_board_snapshot_save(&got);
    CHECK(workspace.cursor == count &&
          memcmp(&got, &snapshots[count], sizeof(got)) == 0);
    command(27u);
    CHECK(workspace.request == STUDY_EXIT && !cache_exists);
}

static void test_games(void)
{
    static const char *const castle[] = {"e2e4", "e7e5", "g1f3", "b8c6",
        "f1e2", "g8f6", "e1g1"};
    static const char *const ep[] = {"e2e4", "a7a6", "e4e5", "d7d5", "e5d6"};
    static const char *const promo[] = {"a2a4", "b7b5", "a4b5", "a7a6",
        "b5a6", "g8f6", "a6a7", "h7h6", "a7b8n"};
    spectrum_board_snapshot_t final;
    uint16_t records[] = {0u, 0u, 0x8000u, 0u, 0x8000u, 0u};

    roundtrip(castle, 7u);
    roundtrip(ep, 5u);
    roundtrip(promo, 9u);
    spectrum_board_reset();
    CHECK(spectrum_board_apply_move("e2e4"));
    CHECK(spectrum_board_apply_move("e7e5"));
    spectrum_board_snapshot_save(&final);
    records[0] = packed("e2e4");
    records[1] = packed("c7c5");
    records[3] = packed("d7d5");
    records[5] = packed("e7e5");
    make_stj(records, 6u, &final, 2u);
    start(0u);
    CHECK(workspace.ui_phase == 2u && workspace.total == 2u);
    command('a');
    command('o');
    command('p');
    CHECK(memcmp(spectrum_board_cells(), final.cells, 64u) == 0);
    command(27u);

    strcpy((char *)source, "[Event \"test\"]\n1.e4 e5 2.Nf3 Nc6 3.Be2 Nf6 4.O-O *");
    source_len = (uint16_t)strlen((char *)source);
    start(1u);
    CHECK(workspace.ui_phase == 2u && workspace.total == 7u);
    command('q');
    command('p');
    CHECK(spectrum_board_cell(4u, 4u) == 'P');
    command('a');
    CHECK(spectrum_board_cell(7u, 6u) == 'K');
    command(27u);
}

static void cleanup_error(void)
{
    CHECK(workspace.ui_phase == 8u);
    /* The rejection goes to the notice row like any other error and waits
       for no key: the browser stays open behind it. */
    status_padded = 0u;
    notice_text[0] = '\0';
    notice_error = 0u;
    command('p');
    CHECK(key_pos == 0u);
    CHECK(workspace.request == STUDY_EXIT && !cache_exists);
    /* The status row drops the progress back to the Setup phase, padded. */
    CHECK(status_padded && strcmp(status_text, "GAME SETUP") == 0);
    CHECK(notice_error);
    CHECK(strcmp(notice_text, workspace.error == 1u ? "STUDY I/O FAILED" :
          workspace.error == 2u ? "INVALID STJ FILE" :
          workspace.error == 4u ? "INVALID / UNSUPPORTED PGN" :
          "INVALID GAME HISTORY") == 0);
}

static void test_king_notation(void)
{
    const char *tokens[][6] = {
        {"O-O", "O-O-O", "Kg1", "Kc1", "Kf1", "Kd1"},
        {"O-O", "O-O-O", "Kg8", "Kc8", "Kf8", "Kd8"}
    };
    spectrum_board_snapshot_t position;
    spectrum_board_snapshot_t after;
    unsigned side, move;

    memset(position.cells, '.', sizeof(position.cells));
    memcpy(position.cells, "r...k..r", 8u);
    memcpy(position.cells + 56u, "R...K..R", 8u);
    position.castle = 15u;
    position.ep = -1;
    for (side = 0u; side < 2u; ++side) {
        position.side = (uint8_t)side;
        CHECK(spectrum_board_snapshot_restore(&position));
        for (move = 0u; move < 6u; ++move) {
            uint8_t expected = move == 2u || move == 3u ? 0u :
                (uint8_t)(0x80u | (side ? 4u : 60u));
            workspace.depth = (uint16_t)side;
            strcpy(workspace.source.pgn.parser.text, tokens[side][move]);
            CHECK(pgn_parse_san_ovl(0));
            CHECK(workspace.source.pgn.status == 0 && workspace.request == STUDY_RESOLVE);
            CHECK(spectrum_board_resolve((const uint8_t *)&workspace.source.pgn.action) == expected);
            spectrum_board_snapshot_save(&after);
            CHECK(memcmp(&after, &position, sizeof(after)) == 0);
        }
    }
    spectrum_board_reset();
    strcpy((char *)source, "1.e4 e5 2.Nf3 Nc6 3.Be2 Nf6 4.Kg1 *");
    source_len = (uint16_t)strlen((char *)source);
    start(1u);
    CHECK(workspace.error == 4u);
    cleanup_error();
}

/* STJ2: the INFO header and private notes. A note is a 0x81LL start word and
   its text words; none of them is a ply. */
static void test_stj2(void)
{
    spectrum_board_snapshot_t initial;
    spectrum_board_snapshot_t final;
    uint16_t records[9];

    spectrum_board_reset();
    spectrum_board_snapshot_save(&initial);
    CHECK(spectrum_board_apply_move("e2e4"));
    CHECK(spectrum_board_apply_move("e7e5"));
    spectrum_board_snapshot_save(&final);
    records[0] = 0x8103u;                       /* note "abc" on ply 0 */
    records[1] = (uint16_t)('a' | (('b' | 0x80) << 8));
    records[2] = (uint16_t)('c' | (0xa0u << 8));
    records[3] = packed("e2e4");
    records[4] = 0x8102u;                       /* note "ok" on ply 1 */
    records[5] = (uint16_t)('o' | (('k' | 0x80) << 8));
    records[6] = packed("e7e5");
    records[7] = 0x8100u;                       /* deletes ply 2's note */
    make_stj(records, 8u, &final, 2u);
    upgrade_stj2();
    start(0u);
    CHECK(workspace.ui_phase == 2u && workspace.total == 2u);
    command('a');
    CHECK(memcmp(spectrum_board_cells(), final.cells, 64u) == 0);
    command(27u);
    /* The same body read as STJ1 is accepted too (notes are skipped). */
    make_stj(records, 8u, &final, 2u);
    start(0u);
    CHECK(workspace.ui_phase == 2u && workspace.total == 2u);
    command(27u);
    /* INFO is covered by the header CRC. */
    make_stj(records, 8u, &final, 2u);
    upgrade_stj2();
    source[80] ^= 1u;
    start(0u);
    CHECK(workspace.error == 2u);
    cleanup_error();
    /* Unknown versions and a size that does not match are refused. */
    make_stj(records, 8u, &final, 2u);
    upgrade_stj2();
    source[3] = '3';
    source[4] = 3u;
    put_word(source + 14u, 0u);
    put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 108u));
    start(0u);
    CHECK(workspace.error == 2u);
    cleanup_error();
    make_stj(records, 8u, &final, 2u);
    source[6] = 108u;
    put_word(source + 14u, 0u);
    put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 76u));
    start(0u);
    CHECK(workspace.error == 2u);
    cleanup_error();
    /* 0x80xx other than UNDO_ONE stays invalid. */
    records[7] = 0x8001u;
    make_stj(records, 8u, &final, 2u);
    upgrade_stj2();
    start(0u);
    CHECK(workspace.error == 3u);
    cleanup_error();
}

static void test_errors(void)
{
    spectrum_board_snapshot_t initial;
    spectrum_board_snapshot_t final;
    uint16_t records[2] = {0u, 0x8000u};
    unsigned prior;

    spectrum_board_reset();
    spectrum_board_snapshot_save(&initial);
    records[0] = packed("e2e5");
    make_stj(records, 2u, &initial, 0u);
    start(0u);
    CHECK(workspace.error == 3u);
    cleanup_error();
    records[0] = packed("e2e4");
    make_stj(records, 1u, &initial, 0u);
    start(0u);
    CHECK(workspace.error == 2u);
    cleanup_error();
    /* Matching ply with a different, individually valid board is rejected. */
    final = initial;
    final.side = 1u;
    make_stj(records, 1u, &final, 1u);
    start(0u);
    CHECK(workspace.error == 2u && workspace.phase == 12u);
    cleanup_error();
    spectrum_board_reset();
    CHECK(spectrum_board_apply_move("e2e4"));
    spectrum_board_snapshot_save(&final);
    make_stj(records, 1u, &final, 1u);
    put_word(source + 76u, packed("e2e3"));
    start(0u);
    CHECK(workspace.error == 2u && workspace.phase == 11u);
    cleanup_error();
    records[0] = 0x8001u;
    make_stj(records, 1u, &initial, 0u);
    start(0u);
    CHECK(workspace.error == 3u);
    cleanup_error();
    records[0] = 0x5000u;
    make_stj(records, 1u, &initial, 0u);
    start(0u);
    CHECK(workspace.error == 3u);
    cleanup_error();
    make_stj(0, 0u, &initial, 0u);
    source[5] = 0u;
    put_word(source + 14u, 0u);
    put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 76u));
    /* No history (STJ1 without the flag, or a legacy 60-byte snapshot):
       the saved position is shown with nothing to step and no cache. */
    prior = creates;
    start(0u);
    CHECK(workspace.error == 0u && creates == prior);
    CHECK(workspace.ui_phase == 2u && workspace.total == 0u && !workspace.cache_owned);
    /* Stepping keys are ignored without history; BREAK leaves directly. */
    keys[0] = 'p';
    keys[1] = 27u;
    key_count = 2u;
    key_pos = key_release = 0u;
    do { step(); } while (workspace.request != STUDY_EXIT);
    CHECK(key_pos == 2u && workspace.cursor == 0u && creates == prior);
    /* A history-less STJ1 still has its body checked: a stray byte, or a
       record the header counts but the file lacks, rejects it; a valid
       record, even an undo that reaches before the journal, is accepted. */
    make_stj(0, 0u, &initial, 0u);
    source[76] = 0xa5u;
    source_len = 77u;
    no_history();
    start(0u);
    CHECK(workspace.error == 2u && creates == prior);
    command(27u);
    make_stj(0, 0u, &initial, 0u);
    put_word(source + 8u, 1u);
    no_history();
    start(0u);
    CHECK(workspace.error != 0u && creates == prior);
    command(27u);
    {
        static const uint16_t undo = NETCHESSZX_JOURNAL_UNDO_ONE;
        make_stj(&undo, 1u, &initial, 0u);
    }
    no_history();
    start(0u);
    CHECK(workspace.error == 0u && workspace.ui_phase == 2u && creates == prior);
    CHECK(workspace.total == 0u && !workspace.cache_owned);
    command(27u);
    make_stj(0, 0u, &initial, 0u);
    memmove(source, source + 16u, 60u);
    source_len = 60u;
    start(0u);
    CHECK(workspace.error == 0u && creates == prior);
    CHECK(workspace.ui_phase == 2u && workspace.total == 0u);
    command(27u);
    CHECK(workspace.request == STUDY_EXIT);
    make_stj(0, 0u, &initial, 0u);
    source[16] = '@';
    put_word(source + 14u, 0u);
    put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 76u));
    start(0u);
    CHECK(workspace.error == 2u && creates == prior);
    cleanup_error();
    make_stj(0, 0u, &initial, 0u);
    source[source_len++] = 0u;
    start(0u);
    CHECK(workspace.error == 2u);
    cleanup_error();
    make_stj(0, 0u, &initial, 0u);
    --source_len;
    start(0u);
    CHECK(workspace.error == 1u);
    cleanup_error();
    make_stj(0, 0u, &initial, 0u);
    fail_cache_close = 1u;
    start(0u);
    CHECK(workspace.error == 1u && workspace.cache_owned);
    cleanup_error();
    make_stj(0, 0u, &initial, 0u);
    fail_read = 1u;
    start(0u);
    CHECK(workspace.error == 1u);
    cleanup_error();
    fail_close = 1u;
    start(0u);
    CHECK(workspace.error == 1u);
    cleanup_error();
    records[0] = packed("e2e4");
    make_stj(records, 1u, &initial, 0u);
    fail_write = 1u;
    start(0u);
    CHECK(workspace.error == 1u);
    cleanup_error();
    strcpy((char *)source, "1.e5 *");
    source_len = (uint16_t)strlen((char *)source);
    start(1u);
    CHECK(workspace.error == 4u);
    cleanup_error();
    strcpy((char *)source, "1.f3 e5 2.g4 Qh4+ *");
    source_len = (uint16_t)strlen((char *)source);
    start(1u);
    CHECK(workspace.error == 4u && workspace.phase == 25u);
    cleanup_error();
    strcpy((char *)source, "1.f3 e5 2.g4 Qh4 *");
    source_len = (uint16_t)strlen((char *)source);
    start(1u);
    CHECK(workspace.ui_phase == 2u && workspace.total == 4u);
    command(27u);
    strcpy((char *)source, "1.f3 e5 2.g4 Qh4# *");
    source_len = (uint16_t)strlen((char *)source);
    start(1u);
    CHECK(workspace.ui_phase == 2u && workspace.total == 4u);
    command(27u);
    /* Bypassing the filename UI still cannot select the owned cache as input. */
    memset(&workspace, 0, sizeof(workspace));
    strcpy(workspace.path, "/SYS/CONFIG/SHATREV.TMP");
    workspace.kind = 1u;
    workspace.request = STUDY_SOURCE;
    prior = creates;
    until_ready();
    CHECK(workspace.error && creates == prior);
    cleanup_error();
    /* Cancel before selecting a source neither deletes nor reports failure. */
    memset(&workspace, 0, sizeof(workspace));
    workspace.request = STUDY_UI;
    prior = deletes;
    command(27u);
    CHECK(workspace.request == STUDY_EXIT && deletes == prior);
    /* A clean retry after failures works, including an empty complete game. */
    make_stj(0, 0u, &initial, 0u);
    start(0u);
    CHECK(workspace.ui_phase == 2u && workspace.total == 0u);
    command(27u);
}

static void test_stj_block_reads(void)
{
    static const char *const shuffle[] = {"g1f3", "g8f6", "f3g1", "f6g8"};
    spectrum_board_snapshot_t final32, final33, final40;
    uint16_t records[40];
    uint16_t i;

    spectrum_board_reset();
    for (i = 0u; i < 40u; ++i) {
        CHECK(spectrum_board_apply_move(shuffle[i & 3u]));
        records[i] = packed(shuffle[i & 3u]);
        if (i == 31u) { spectrum_board_snapshot_save(&final32); }
        if (i == 32u) { spectrum_board_snapshot_save(&final33); }
    }
    spectrum_board_snapshot_save(&final40);

    /* 40 registros: cuerpo de 80 B = un bloque lleno + uno corto. */
    make_stj(records, 40u, &final40, 40u);
    source_reads = 0u;
    progress_paints = 0u;
    start(0u);
    CHECK(workspace.ui_phase == 2u && workspace.total == 40u);
    CHECK(source_reads == 2u);            /* antes: 41 */
    CHECK(progress_paints == 6u);                         /* seen 0,8,16,24,32,40 */
    CHECK(strcmp(progress_last, "VALIDATING GAME... 40/40") == 0);
    /* La fase 2 pinta la leyenda dentro de command(), no en start(). */
    status_padded = 0u;
    command(27u);
    CHECK(status_padded);             /* la leyenda tapa la cola de «40/40» */

    /* 32 registros: cuerpo justo de 64 B = bloque lleno + lectura vacía. */
    make_stj(records, 32u, &final32, 32u);
    source_reads = 0u;
    start(0u);
    CHECK(workspace.ui_phase == 2u && workspace.total == 32u);
    CHECK(source_reads == 2u);
    command(27u);

    /* Un byte tras el límite de 64 B: bytes tras EOF => INVALID STJ FILE. */
    make_stj(records, 32u, &final32, 32u);
    source[source_len++] = 0u;
    start(0u);
    CHECK(workspace.error == 2u);
    cleanup_error();

    /* Registro partido al final del fichero: STUDY I/O FAILED, como hoy. */
    make_stj(records, 33u, &final33, 33u);
    --source_len;
    start(0u);
    CHECK(workspace.error == 1u);
    cleanup_error();

    /* Deshacer cuenta en el offset de recarga: g1f3, (g8f6 UNDO)x19, g8f6. */
    spectrum_board_reset();
    CHECK(spectrum_board_apply_move("g1f3"));
    CHECK(spectrum_board_apply_move("g8f6"));
    spectrum_board_snapshot_save(&final40);
    records[0] = packed("g1f3");
    for (i = 1u; i < 40u; ++i) {
        records[i] = (i & 1u) ? packed("g8f6") : NETCHESSZX_JOURNAL_UNDO_ONE;
    }
    make_stj(records, 40u, &final40, 2u);
    source_reads = 0u;
    start(0u);
    CHECK(workspace.ui_phase == 2u && workspace.total == 2u);
    CHECK(source_reads == 2u);
    command(27u);

    /* PGN: progreso cada 8 jugadas, sin total. */
    strcpy((char *)source, "1.Nf3 Nf6 2.Ng1 Ng8 3.Nf3 Nf6 4.Ng1 Ng8 *");
    source_len = (uint16_t)strlen((char *)source);
    progress_paints = 0u;
    start(1u);
    CHECK(workspace.ui_phase == 2u && workspace.total == 8u);
    CHECK(progress_paints == 1u && strcmp(progress_last, "VALIDATING GAME... 8") == 0);
    command(27u);
}

static uint8_t last_run; /* spectrum_study_run's result */
static void run_coordinator(const char *name, const char *script,
                            uint8_t cancellation)
{
    size_t n = strlen(script);
    uint8_t result;

    CHECK(n < sizeof(keys));
    memcpy(keys, script, n);
    key_count = (uint8_t)n;
    key_pos = key_release = 0u;
    cancel_when = cancellation;
    cancel_delivered = 0u;
    source_polls = overlay_calls = flushes = board_renders = 0u;
    board_page = 2u; /* the review opens from the FILE page */
    frame_ticks = frame_waits = 0u;
    tick_pending = 0u;
    pieces_visible = 0u; /* Setup deliberately hides pieces before Study. */
    memcpy(original, source, source_len);
    coordinator_test = 1u;
    panel_clears = 0u;
    result = spectrum_study_run(name);
    last_run = result;
    CHECK((result & 1u) == (uint8_t)(board_renders != 0u));
    CHECK((uint8_t)((result >> 1) & 1u) == (uint8_t)(workspace.error != 0u));
    CHECK(frame_ticks == source_polls);
    /* STUDY drops CHAT on its first panel paint, unless it never loaded. */
    CHECK(panel_clears == 0u);
    CHECK(strcmp(workspace.path + 12, name) == 0);
    CHECK(memcmp(workspace.path, "/SYS/CONFIG/", 12u) == 0);
    coordinator_test = 0u;
    CHECK(workspace.request == STUDY_EXIT);
    CHECK(key_pos == key_count);
    CHECK(flushes == 2u);
    CHECK(memcmp(source, original, source_len) == 0);
    CHECK(source_writes == 0u);
}

static void test_pgn_batches(void)
{
    static const char *const moves[] = {"g1f3", "g8f6", "f3g1", "f6g8"};
    static const char *const san[] = {"Nf3", "Nf6", "Ng1", "Ng8"};
    static const uint16_t lengths[] = {1u, 2u, 3u, 4u, 5u, 6u, 7u, 8u,
                                      954u, 955u, 956u, 957u, 958u, 959u, 960u};
    static uint8_t expected[960u * 15u];
    uint16_t records[960];
    spectrum_board_snapshot_t final;
    unsigned c, i, writes, owners, parses, reads;
    uint16_t n;
    char *end;

#ifdef NETCHESSZX_CLASSIC_BOOT
    ram_capacity = RAM_CAPACITY;
#endif
    for (c = 0u; c < sizeof(lengths) / sizeof(lengths[0]); ++c) {
        n = lengths[c];
        spectrum_board_reset();
        for (i = 0u; i < n; ++i) {
            CHECK(spectrum_board_apply_move(moves[i & 3u]));
            records[i] = packed(moves[i & 3u]);
        }
        spectrum_board_snapshot_save(&final);
        make_stj(records, n, &final, n);
        start(0u);
        CHECK(workspace.error == 0u && cache_len == n * STUDY_RECORD_SIZE);
        memcpy(expected, cache_bytes, cache_len);
        command(27u);

        end = (char *)source;
        for (i = 0u; i < n; ++i) {
            end = spectrum_append_text(end, san[i & 3u]);
            /* Cross 64-byte reads with one, two and three cached records. */
            if (n < 9u) {
                end = spectrum_append_text(end,
                    " {xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx}");
            }
            *end++ = ' ';
        }
        *end++ = '*';
        source_len = (uint16_t)(end - (char *)source);
        writes = sd_calls.write;
        owners = pgn_owner_calls;
        parses = pgn_san_calls;
        reads = source_reads_with_batch;
        run_coordinator("TEST.PGN", "\033", 0u);
        CHECK(workspace.error == 0u && workspace.total == n);
        CHECK(workspace.batch_count == 0u && cache_len == n * STUDY_RECORD_SIZE);
        CHECK(memcmp(cache_bytes, expected, cache_len) == 0);
        CHECK(sd_calls.write - writes == (n <= 955u ? (n + 3u) / 4u :
              239u + (n - 955u + 3u) / 4u));
        CHECK(pgn_san_calls - parses == n && pgn_resolve_bounces == 0u);
        if (n > 1u && n < 9u) { CHECK(source_reads_with_batch > reads); }
#ifdef NETCHESSZX_CLASSIC_BOOT
        CHECK(memcmp(ram_cache, expected,
                     (n > 955u ? 955u : n) * STUDY_RECORD_SIZE) == 0);
#endif
        if (n == 960u) {
            printf("PGN 960: SD writes 960 -> %u; SAN bounces 960 -> %u; owner calls %u\n",
                sd_calls.write - writes, pgn_resolve_bounces, pgn_owner_calls - owners);
        }
    }
    /* A pending final batch still uses the normal SD failure cleanup. */
    for (n = 1u; n <= 3u; ++n) {
        end = (char *)source;
        for (i = 0u; i < n; ++i) {
            end = spectrum_append_text(spectrum_append_text(end, san[i]), " ");
        }
        *end++ = '*';
        source_len = (uint16_t)(end - (char *)source);
        fail_write = 1u;
        run_coordinator("TEST.PGN", "", 0u);
        CHECK(workspace.error == 1u && !cache_exists && workspace.total == 0u);
    }
    strcpy((char *)source, "Nf3 Nf6 Ng1 Ng8 *");
    source_len = (uint16_t)strlen((char *)source);
    run_coordinator("TEST.PGN", "", 4u);
    CHECK(cancel_delivered && workspace.batch_count == 1u && !cache_exists);
#ifdef NETCHESSZX_CLASSIC_BOOT
    ram_capacity = 0u;
#endif
}

static void test_coordinator(void)
{
    static const char *const moves[] = {"e2e4", "e7e5", "g1f3"};
    static const uint16_t cursors[] = {0u, 1u, 0u, 1u, 3u};
    spectrum_board_snapshot_t snapshots[4];
    uint16_t records[3];
    unsigned prior_creates;
    unsigned prior_deletes;
    unsigned i;
    uint8_t kind;

    spectrum_board_reset();
    spectrum_board_snapshot_save(&snapshots[0]);
    for (i = 0u; i < 3u; ++i) {
        CHECK(spectrum_board_apply_move(moves[i]));
        spectrum_board_snapshot_save(&snapshots[i + 1u]);
        records[i] = packed(moves[i]);
    }
    /* BREAK while a history-less STJ is checked: its internal sentinel 5
       must not come back as an error the caller would keep on screen. */
    make_stj(records, 3u, &snapshots[3], 3u);
    no_history();
    run_coordinator("TEST.STJ", "", 3u);
    CHECK(cancel_delivered && board_renders == 0u);
    CHECK(workspace.error == 0u && (last_run & 2u) == 0u);
    CHECK(strcmp(status_text, "GAME SETUP") == 0);
    for (kind = 0u; kind < 2u; ++kind) {
        if (kind) {
            strcpy((char *)source, "[Event \"coordinator\"] 1.e4 e5 2.Nf3 *");
            source_len = (uint16_t)strlen((char *)source);
        } else {
            make_stj(records, 3u, &snapshots[3], 3u);
        }
        prior_creates = creates;
        prior_deletes = deletes;
        square_redraws = notice_paints = header_paints = 0u;
        run_coordinator(kind ? "TORNEO~2.pGn" : "TEST.STJ", "opqpa\033", 0u);
        CHECK(workspace.error == 0u);
        /* Starts on the initial board; O at 0 and Q at 0 are harmless. */
        CHECK(board_renders == 1u && pieces_visible == 1u && header_paints == 1u &&
              board_page == 2u);
        CHECK(rendered_cursor[0] == cursors[0] &&
              memcmp(&rendered[0], &snapshots[0], sizeof(rendered[0])) == 0);
        CHECK(square_redraws != 0u && notice_paints == 5u);
        CHECK(memcmp(shown, snapshots[3].cells, 64u) == 0);
        CHECK(strcmp(notice_text, "REVIEW 3/3") == 0);
        CHECK(source_polls != 0u && overlay_calls != 0u);
        CHECK(creates == prior_creates + 1u && deletes == prior_deletes + 1u);
        CHECK(!cache_exists);

        /* Cancellation before ownership must preserve even a stale cache. */
        cache_exists = 1u;
        cache_len = 1u;
        cache_bytes[0] = 0xa5u;
        prior_creates = creates;
        prior_deletes = deletes;
        run_coordinator(kind ? "TEST.PGN" : "TEST.STJ", "", 1u);
        CHECK(cancel_delivered && board_renders == 0u);
        CHECK(frame_waits == 0u); /* validar nunca espera un frame */
        CHECK(creates == prior_creates && deletes == prior_deletes);
        CHECK(cache_exists && cache_len == 1u && cache_bytes[0] == 0xa5u);
        CHECK(strcmp(status_text, "GAME SETUP") == 0);
        CHECK(status_padded);
        cache_exists = 0u;

        /* Once creation succeeds, cancellation must delete only our cache. */
        run_coordinator(kind ? "TEST.PGN" : "TEST.STJ", "", 2u);
        CHECK(cancel_delivered && board_renders == 0u);
        CHECK(frame_waits == 0u); /* validar nunca espera un frame */
        CHECK(creates == prior_creates + 1u && deletes == prior_deletes + 1u);
        CHECK(!cache_exists);
        CHECK(strcmp(status_text, "GAME SETUP") == 0);
        CHECK(status_padded);
    }
    prior_creates = creates;
    prior_deletes = deletes;

    /* A failed review UI overlay cannot strand its successfully built cache. */
    fail_ui_once = 1u;
    run_coordinator("TEST.PGN", "", 0u);
    /* Nothing reported that failure: bit 2 asks the caller to. */
    CHECK(!fail_ui_once && workspace.error == 1u && (last_run & 4u));
    CHECK(creates == prior_creates + 1u && deletes == prior_deletes + 1u);
    CHECK(!cache_exists);

    /* A cache delete whose REVIEW_IO image cannot load must report once and
       exit: the error page must not ask for the same delete again. */
    prior_creates = creates;
    prior_deletes = deletes;
    fail_io_delete = 1u;
    notice_text[0] = '\0';
    notice_error = 0u;
    run_coordinator("TEST.PGN", "\033", 0u);
    fail_io_delete = 0u;
    CHECK(workspace.error == 1u && !workspace.cache_owned);
    CHECK(creates == prior_creates + 1u && deletes == prior_deletes);
    CHECK(cache_exists);
    CHECK(notice_error && strcmp(notice_text, "STUDY CACHE CLEANUP FAILED") == 0);
    cache_exists = 0u;

    /* A real F_UNLINK failure is an error too, so the caller keeps the
       notice (bit 1) instead of replacing it. */
    fail_unlink = 1u;
    run_coordinator("TEST.PGN", "\033", 0u);
    fail_unlink = 0u;
    CHECK((last_run & 3u) == 3u && workspace.error == 1u && cache_exists);
    CHECK(notice_error && strcmp(notice_text, "STUDY CACHE CLEANUP FAILED") == 0);
    cache_exists = 0u;

    /* A finished game of 0 plies is a reviewed history: REVIEW 0/0, not the
       history-less SAVED POSITION, NO MOVES. */
    strcpy((char *)source, "[Event \"x\"] *");
    source_len = (uint16_t)strlen((char *)source);
    run_coordinator("TEST.PGN", "\033", 0u);
    CHECK(workspace.error == 0u && workspace.total == 0u);
    CHECK(strcmp(notice_text, "REVIEW 0/0") == 0);
}

/* 42 plies: knights out and back ten times, then 1.e4 e5. The panel holds 19
   rows (38 plies), so the window must page. */
static void test_panel(void)
{
    static const char *const cycle[] = {"g1f3", "g8f6", "f3g1", "f6g8"};
    static const char *const sans[] = {"Nf3", "Nf6", "Ng1", "Ng8"};
    spectrum_board_snapshot_t final;
    uint16_t records[42];
    const spectrum_study_record_t *r;
    uint16_t i;

    spectrum_board_reset();
    for (i = 0u; i < 42u; ++i) {
        const char *move = i < 40u ? cycle[i & 3u] : (i == 40u ? "e2e4" : "e7e5");
        CHECK(spectrum_board_apply_move(move));
        records[i] = packed(move);
    }
    spectrum_board_snapshot_save(&final);
    make_stj(records, 42u, &final, 42u);
    memset(panel, 0, sizeof(panel));
    panel_paints = 0u;
    start(0u);
    CHECK(workspace.ui_phase == 2u && workspace.total == 42u);
    /* Validation stored each SAN with the record. */
    for (i = 0u; i < 42u; ++i) {
        r = (const spectrum_study_record_t *)(cache_bytes + i * STUDY_RECORD_SIZE);
        CHECK(strcmp(r->san, i < 40u ? sans[i & 3u] : (i == 40u ? "e4" : "e5")) == 0);
    }
    /* Opening shows the first window, at 0/42 with no marker. */
    workspace.san_mode = 1u; /* study.c copies the notation setting */
    command('o');
    CHECK(workspace.cursor == 0u && workspace.view_row == 0u);
    CHECK(panel_paints == STUDY_PANEL_ROWS);
    CHECK(strcmp(panel[0], "  1. Nf3       Nf6         ") == 0);
    for (i = 0u; i < STUDY_PANEL_ROWS; ++i) {
        CHECK(strchr(panel[i], '>') == 0);
    }
    command('a');
    command('o');
    CHECK(workspace.cursor == 41u && workspace.view_row == 2u);
    CHECK(panel_paints == 2u * STUDY_PANEL_ROWS);
    /* White column: 14 cells; black SAN after its marker cell. */
    CHECK(strcmp(panel[0], "  3. Nf3       Nf6         ") == 0);
    CHECK(strcmp(panel[18], " 21. e4       >e5          ") == 0);
    CHECK(panel[18][STUDY_PANEL_WHITE_MARK_COL - STUDY_PANEL_COL] == ' ');
    CHECK(panel[18][STUDY_PANEL_BLACK_MARK_COL - STUDY_PANEL_COL] == '>');
    /* Inside the window only the marker moves. */
    command('o');
    CHECK(workspace.cursor == 40u && panel_paints == 2u * STUDY_PANEL_ROWS);
    CHECK(panel[18][STUDY_PANEL_WHITE_MARK_COL - STUDY_PANEL_COL] == '>');
    CHECK(panel[18][STUDY_PANEL_BLACK_MARK_COL - STUDY_PANEL_COL] == ' ');
    command('q');
    CHECK(workspace.cursor == 0u && panel_paints == 2u * STUDY_PANEL_ROWS);
    CHECK(panel[17][STUDY_PANEL_BLACK_MARK_COL - STUDY_PANEL_COL] == '>');
    /* The first position pages to the top and shows no marker. */
    command('p');
    CHECK(workspace.view_row == 0u && panel_paints == 3u * STUDY_PANEL_ROWS);
    CHECK(strcmp(panel[0], "  1. Nf3       Nf6         ") == 0);
    for (i = 0u; i < STUDY_PANEL_ROWS; ++i) {
        CHECK(strchr(panel[i], '>') == 0);
    }
    command('a');
    CHECK(workspace.cursor == 42u && panel_paints == 3u * STUDY_PANEL_ROWS);
    CHECK(panel[0][STUDY_PANEL_WHITE_MARK_COL - STUDY_PANEL_COL] == '>');
    /* The last position pages back to the end. */
    command(27u);
    CHECK(workspace.view_row == 2u && panel_paints == 4u * STUDY_PANEL_ROWS);
    CHECK(panel[18][STUDY_PANEL_BLACK_MARK_COL - STUDY_PANEL_COL] == '>');
    CHECK(workspace.request == STUDY_EXIT && !cache_exists);
    /* Coordinates when the notation is not SAN. */
    start(0u);
    workspace.san_mode = 0u;
    command(27u);
    CHECK(strstr(panel[0], "g1f3") && strstr(panel[0], "g8f6"));
    CHECK(strchr(panel[0], '>') == 0);
}

/* PLAY's child group comes first: [START, GOTO, BOARD, ASSET, FLIP, ...]. */
static const char *play_action_label(void)
{
    return spectrum_study_menu.sub_labels;
}

static const char *notat_action_label(void)
{
    return spectrum_study_menu.sub_labels +
           5u * (2u + (spectrum_study_menu.tabs[2] & 7u) - 1u);
}

/* Setup's NOTES or INFO keeps the game's CHAT area: the same 42 plies page
   through the seven rows of the game's moves area, and CHAT's title and
   rule stay. */
static void split_panel_game(void)
{
    static const char *const cycle[] = {"g1f3", "g8f6", "f3g1", "f6g8"};
    uint16_t records[42];
    spectrum_board_snapshot_t final;
    uint16_t i;

    spectrum_board_reset();
    for (i = 0u; i < 42u; ++i) {
        const char *move = i < 40u ? cycle[i & 3u] : (i == 40u ? "e2e4" : "e7e5");
        CHECK(spectrum_board_apply_move(move));
        records[i] = packed(move);
    }
    spectrum_board_snapshot_save(&final);
    make_stj(records, 42u, &final, 42u);
}

static void test_split_panel(void)
{
    uint16_t i;

    split_panel_game();
    netchesszx_review_flags = NETCHESSZX_REVIEW_NOTES;
    memset(panel, 0, sizeof(panel));
    panel_paints = panel_clears = 0u;
    start(0u);
    workspace.san_mode = 1u;
    command('o');
    CHECK(workspace.view_row == 0u && panel_paints == NETCHESSZX_MOVE_ROWS);
    CHECK(panel_clears == 0u);
    CHECK(strcmp(panel[0], "  1. Nf3       Nf6         ") == 0);
    /* The last window starts at row 21 - 7; ply 41 sits in its last row. */
    command('a');
    command('o');
    CHECK(workspace.cursor == 41u && workspace.view_row == 14u);
    CHECK(panel_paints == 2u * NETCHESSZX_MOVE_ROWS);
    CHECK(strcmp(panel[6], " 21. e4       >e5          ") == 0);
    /* Off the window's top, the row is centred: row 13 - 3. */
    for (i = 0u; i < 14u; ++i) {
        command('o');
    }
    CHECK(workspace.cursor == 27u && workspace.view_row == 10u);
    CHECK(panel_paints == 3u * NETCHESSZX_MOVE_ROWS);
    CHECK(panel[3][STUDY_PANEL_BLACK_MARK_COL - STUDY_PANEL_COL] == '>');
    command(27u);
    CHECK(workspace.request == STUDY_EXIT && !cache_exists);
    netchesszx_review_flags = 0u;
    /* INFO alone splits the panel too. */
    netchesszx_review_flags = NETCHESSZX_REVIEW_INFO;
    start(0u);
    command(27u);
    CHECK(panel_clears == 0u && workspace.panel_neg_rows ==
          (uint16_t)(0u - NETCHESSZX_MOVE_ROWS));
    netchesszx_review_flags = 0u;
}

/* Setup's INFO: White and Black replace the header's colour words, Event,
   Round, Date and the result fill the first CHAT lines, once. */
static void test_info(void)
{
    strcpy((char *)source,
           "[Event \"Club Open 2026\"]\n[Site \"?\"]\n[Date \"2026.11.30\"]\n"
           "[Round \"3\"]\n[White \"Carlsen, Magnus\"]\n[Black \"Ding\"]\n"
           "[Result \"1-0\"]\n\n1. e4 e5 2. Nf3 1-0\n");
    source_len = (uint16_t)strlen((char *)source);
    netchesszx_review_flags = NETCHESSZX_REVIEW_INFO;
    chat_paints = label_paints = 0u;
    start(1u);
    CHECK(workspace.error == 0u && workspace.total == 3u);
    command('p');
    CHECK(label_paints == 2u && chat_paints == 5u);
    CHECK(strcmp(labels[0], "Carlsen, M") == 0);
    CHECK(strcmp(labels[1], "Ding      ") == 0);
    CHECK(strcmp(chat[0], "Club Open 2026, ROUND 3") == 0);
    CHECK(strcmp(chat[1], "DATE: 2026.11.30") == 0 &&
          strcmp(chat[2], "RESULT: WHITE won") == 0);
    CHECK(strcmp(chat[3], "MOVES: 2") == 0 &&
          strcmp(chat[4], "DURATION: UNKNOWN") == 0);
    CHECK(chat_attr[0] == NETCHESSZX_ATTR_TEXT && chat_attr[1] == NETCHESSZX_ATTR_TEXT);
    /* Steps leave INFO as painted. */
    command('p');
    command('a');
    CHECK(label_paints == 2u && chat_paints == 5u);
    command(27u);

    /* Unknown values keep the colour word; long ones are cut to the line;
       a game without moves still has its result. */
    strcpy((char *)source,
           "[Event \"Tata Steel Chess Tournament\"]\n[Round \"10.2\"]\n"
           "[White \"?\"]\n[Date \"????.??.??\"]\n\n1/2-1/2");
    source_len = (uint16_t)strlen((char *)source);
    chat_paints = label_paints = 0u;
    start(1u);
    command(27u);
    CHECK(label_paints == 0u && chat_paints == 5u);
    CHECK(strcmp(chat[0], "Tata Steel Chess Tourn, ROU") == 0);
    CHECK(strcmp(chat[1], "DATE: UNKNOWN") == 0 &&
          strcmp(chat[2], "RESULT: DRAW") == 0);
    CHECK(strcmp(chat[3], "MOVES: 0") == 0 &&
          strcmp(chat[4], "DURATION: UNKNOWN") == 0);
    strcpy((char *)source, "1. d4 *");
    source_len = (uint16_t)strlen((char *)source);
    chat_paints = 0u;
    start(1u);
    command(27u);
    CHECK(chat_paints == 4u && strcmp(chat[0], "DATE: UNKNOWN") == 0 &&
          strcmp(chat[1], "RESULT: UNFINISHED") == 0);
    CHECK(strcmp(chat[2], "MOVES: 1") == 0 &&
          strcmp(chat[3], "DURATION: UNKNOWN") == 0);

    /* INFO off paints no CHAT. STJ1 still has count and elapsed timers. */
    netchesszx_review_flags = 0u;
    chat_paints = label_paints = 0u;
    start(1u);
    command(27u);
    netchesszx_review_flags = NETCHESSZX_REVIEW_INFO;
    split_panel_game();
    start(0u);
    command('p');
    command(27u);
    CHECK(chat_paints == 4u && label_paints == 0u);
    CHECK(strcmp(chat[0], "DATE: UNKNOWN") == 0 &&
          strcmp(chat[1], "RESULT: UNFINISHED") == 0);
    CHECK(strcmp(chat[2], "MOVES: 21") == 0 &&
          strcmp(chat[3], "DURATION: 00:00:00") == 0);
    netchesszx_review_flags = 0u;
}

/* A saved GAME timer is elapsed evidence; FAT TIME is only the start stamp. */
static void test_info_elapsed(void)
{
    static const char *const invalid[] = {
        "", "-1:02:03", "1:60:00", "01:00:60", "ab:cd:ef", "12:34:56x"
    };
    uint8_t wire[45];
    netchesszx_save_state_t state;
    unsigned i;

    netchesszx_review_flags = NETCHESSZX_REVIEW_INFO;
    for (i = 0u; i != 2u; ++i) {
        sprintf((char *)source,
                "[Duration \"%s\"]\n1. e4 e5 0-1", i ? "12:34:56" : "1:02:03");
        source_len = (uint16_t)strlen((char *)source);
        start(1u);
        command(27u);
        CHECK(strcmp(chat[0], "DATE: UNKNOWN") == 0 &&
          strcmp(chat[1], "RESULT: BLACK won") == 0);
        CHECK(strcmp(chat[2], "MOVES: 1") == 0 &&
              strcmp(chat[3], i ? "DURATION: 12:34:56" : "DURATION: 01:02:03") == 0);
    }
    for (i = 0u; i != sizeof(invalid) / sizeof(invalid[0]); ++i) {
        sprintf((char *)source, "[Duration \"%s\"]\n*", invalid[i]);
        source_len = (uint16_t)strlen((char *)source);
        start(1u);
        command(27u);
        CHECK(workspace.error == 0u);
        CHECK(strcmp(chat[2], "MOVES: 0") == 0 &&
          strcmp(chat[3], "DURATION: UNKNOWN") == 0);
    }
    strcpy((char *)source, "[Time \"12:34:56\"]\n1. e4 *");
    source_len = (uint16_t)strlen((char *)source);
    start(1u);
    command(27u);
    CHECK(strcmp(chat[2], "MOVES: 1") == 0 &&
          strcmp(chat[3], "DURATION: UNKNOWN") == 0);

    split_panel_game();
    CHECK(netchesszx_save_wire_b64_decode(wire, sizeof(wire),
                                        (char *)source + 16u, 60u) == 0);
    CHECK(netchesszx_save_wire_unpack(&state, wire, sizeof(wire)) == 0);
    state.game_hour = 2u;
    state.game_minute = 3u;
    state.game_second = 4u;
    CHECK(netchesszx_save_wire_pack(wire, sizeof(wire), &state) == 0);
    CHECK(netchesszx_save_wire_b64_encode((char *)source + 16u, 60u,
                                        wire, sizeof(wire)) == 0);
    put_word(source + 14u, 0u);
    put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 76u));
    start(0u);
    command(27u);
    CHECK(strcmp(chat[2], "MOVES: 21") == 0 &&
          strcmp(chat[3], "DURATION: 02:03:04") == 0);

    upgrade_stj2();
    source[76u + NETCHESSZX_STJ_INFO_RESULT] = NETCHESSZX_STJ_RESULT_WHITE;
    put_word(source + 14u, 0u);
    put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 108u));
    start(0u);
    command(27u);
    CHECK(strcmp(labels[0], "PEPE      ") == 0);
    CHECK(strcmp(labels[1], "IGNACIO   ") == 0);
    CHECK(strcmp(chat[0], "DATE: 2026.11.30 16:05") == 0 &&
          strcmp(chat[1], "RESULT: WHITE won") == 0);
    CHECK(strcmp(chat[2], "MOVES: 21") == 0 &&
          strcmp(chat[3], "DURATION: 02:03:04") == 0);

    /* A partial STJ retains absolute ply and elapsed timer in the snapshot. */
    source[5] = 0u;
    put_word(source + 14u, 0u);
    put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 108u));
    start(0u);
    command(27u);
    CHECK(strcmp(chat[2], "MOVES: 21") == 0 &&
          strcmp(chat[3], "DURATION: 02:03:04") == 0);
    state.ply = 65535u;
    state.side = 1u;
    state.ep = NETCHESSZX_SAVE_EP_NONE;
    CHECK(netchesszx_save_wire_pack(wire, sizeof(wire), &state) == 0);
    CHECK(netchesszx_save_wire_b64_encode((char *)source + 16u, 60u,
                                        wire, sizeof(wire)) == 0);
    put_word(source + 14u, 0u);
    put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 108u));
    start(0u);
    command(27u);
    CHECK(strcmp(chat[2], "MOVES: 32768") == 0 &&
          strcmp(chat[3], "DURATION: 02:03:04") == 0);
    /* A finished snapshot without outcome metadata must not say unfinished. */
    state.flags |= NETCHESSZX_SAVE_FLAG_GAME_OVER;
    CHECK(netchesszx_save_wire_pack(wire, sizeof(wire), &state) == 0);
    CHECK(netchesszx_save_wire_b64_encode((char *)source + 16u, 60u,
                                        wire, sizeof(wire)) == 0);
    source[76u + NETCHESSZX_STJ_INFO_RESULT] = NETCHESSZX_STJ_RESULT_NONE;
    put_word(source + 14u, 0u);
    put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 108u));
    start(0u);
    command(27u);
    CHECK(strcmp(chat[0], "DATE: 2026.11.30 16:05") == 0 &&
          strcmp(chat[1], "RESULT: UNKNOWN") == 0);
    netchesszx_review_flags = 0u;
}

/* NOTES labels each main-line comment in the panel's current notation. */
static void test_notes(void)
{
    unsigned row;

    strcpy((char *)source,
           "[White \"A\"]\n{ Opening book } 1. e4 {[%clk 0:03:00]} e5 "
           "{[%eval 0.2] Solid reply} {second} 2. Nf3 (2. Bc4 {side}) ; a line\n"
           "Nc6 {This comment is long enough to wrap over the rows of CHAT, then "
           "averyveryverylongwordthatcannotfit [%clk 0:01:00] ends} *");
    source_len = (uint16_t)strlen((char *)source);
    netchesszx_review_flags = NETCHESSZX_REVIEW_NOTES | NETCHESSZX_REVIEW_INFO;
    chat_clears = 0u;
    start(1u);
    workspace.san_mode = 1u;
    /* Plies 0, 2, 3 and 4: clocks alone, variations and a second comment
       on a ply add nothing. */
    CHECK(workspace.error == 0u && workspace.notes == 4u && notes_exist);
    CHECK(notes_len == 4u * STUDY_RECORD_SIZE);
    CHECK(notes_bytes[STUDY_NOTE_PLY] == 0u && notes_bytes[15 + STUDY_NOTE_PLY] == 2u);
    CHECK(notes_bytes[30 + STUDY_NOTE_PLY + 1u] == 0x80u); /* ';' */
    command('p');
    CHECK(strcmp(chat[0], "DATE: UNKNOWN") == 0 &&
          strcmp(chat[1], "RESULT: UNFINISHED") == 0 &&
          strcmp(chat[2], "MOVES: 2") == 0 &&
          strcmp(chat[3], "DURATION: UNKNOWN") == 0);
    CHECK(strcmp(chat[4], "COMMENT") == 0 && strcmp(chat[5], "Opening book ") == 0);
    command('p');
    CHECK(chat[4][0] == '\0' && chat[5][0] == '\0' && chat_clears == 1u); /* e4: none */
    command('p');
    CHECK(strcmp(chat[4], "COMMENT 1... e5") == 0 && strcmp(chat[5], "Solid reply") == 0 && chat[6][0] == '\0');
    command('p');
    CHECK(strcmp(chat[4], "COMMENT 2. Nf3") == 0 && strcmp(chat[5], "a line") == 0);
    command('p');
    CHECK(strcmp(chat[4], "COMMENT 2... Nc6") == 0);
    CHECK(strcmp(chat[5], "This comment is long enough") == 0);
    CHECK(strcmp(chat[6], "to wrap over the rows of") == 0);
    CHECK(strcmp(chat[7], "CHAT, then") == 0);
    CHECK(strcmp(chat[8], "averyveryverylongwordthatca") == 0);
    for (row = 0u; row < NETCHESSZX_CHAT_ROWS; ++row) {
        CHECK(chat_attr[row] == NETCHESSZX_ATTR_TEXT);
    }
    /* The panel's notation applies to the note's move too. */
    command(STUDY_KEY_NOTAT);
    command('o');
    CHECK(strcmp(chat[4], "COMMENT 2... b8c6") == 0);
    command(27u);
    CHECK(!notes_exist && !cache_exists);

    /* Event shifts INFO down one row, placing comments from row 5. */
    strcpy((char *)source, "[Event \"Open\"]\n{ Opening } 1. e4 *");
    source_len = (uint16_t)strlen((char *)source);
    start(1u);
    command('p');
    CHECK(strcmp(chat[0], "Open") == 0 &&
          strcmp(chat[1], "DATE: UNKNOWN") == 0 &&
          strcmp(chat[4], "DURATION: UNKNOWN") == 0);
    CHECK(strcmp(chat[5], "COMMENT") == 0 && strcmp(chat[6], "Opening ") == 0);
    command(27u);

    /* NOTES alone starts at the top chat row directly below the rule. */
    strcpy((char *)source,
           "[White \"A\"]\n{ Opening book } 1. e4 {[%clk 0:03:00]} e5 "
           "{[%eval 0.2] Solid reply} {second} 2. Nf3 (2. Bc4 {side}) ; a line\n"
           "Nc6 {This comment is long enough to wrap over the rows of CHAT, then "
           "averyveryverylongwordthatcannotfit [%clk 0:01:00] ends} *");
    source_len = (uint16_t)strlen((char *)source);
    netchesszx_review_flags = NETCHESSZX_REVIEW_NOTES;
    start(1u);
    workspace.san_mode = 1u;
    command('q');
    CHECK(strcmp(chat[0], "COMMENT") == 0 &&
          strcmp(chat[1], "Opening book ") == 0);
    command('a');
    command('q'); /* paint the destination before reading the next key */
    CHECK(strcmp(chat[0], "COMMENT 2... Nc6") == 0);
    CHECK(strcmp(chat[4], "averyveryverylongwordthatca") == 0);
    CHECK(strcmp(chat[5], "nnotfit ends") == 0);
    command(27u);

    /* Without NOTES nothing is written. */
    netchesszx_review_flags = NETCHESSZX_REVIEW_INFO;
    notes_creates = 0u;
    start(1u);
    command(27u);
    CHECK(notes_creates == 0u && workspace.notes == 0u);
    netchesszx_review_flags = 0u;
}

/* Drive only the note effects, leaving STUDY to check their final result. */
static void paint_note_at(uint16_t ply)
{
    unsigned budget = 100u;
    workspace.cursor = ply;
    workspace.io_op = STUDY_PAINT_CHAT;
    workspace.request = STUDY_IO;
    workspace.ui_phase = 11u;
    do { step(); } while (workspace.request != STUDY_UI && --budget);
    CHECK(budget != 0u);
}

static uint16_t append_note(uint16_t *records, const char *text)
{
    size_t i, len = strlen(text);
    CHECK(len <= NETCHESSZX_JOURNAL_NOTE_MAX);
    records[0] = NETCHESSZX_JOURNAL_NOTE_START(len);
    for (i = 0u; i < len; i += 2u) {
        uint8_t second = (uint8_t)(i + 1u < len ? text[i + 1u] : ' ');
        records[1u + i / 2u] = NETCHESSZX_JOURNAL_NOTE_TEXT(text[i], second);
    }
    return (uint16_t)(1u + NETCHESSZX_JOURNAL_NOTE_WORDS(len));
}

/* Replay the same encoded note records written by /comment and TAB > NOTE. */
static void test_saved_notes(void)
{
    uint16_t records[160], n = 0u;
    unsigned i;
    spectrum_board_snapshot_t final;

    spectrum_board_reset();
    CHECK(spectrum_board_apply_move("e2e4"));
    CHECK(spectrum_board_apply_move("c7c5"));
    spectrum_board_snapshot_save(&final);
    /* A cold resume resets the writer counter. The effective index here
       remains small, even with 65 deletions on the initial position. */
    for (i = 0u; i < 65u; ++i) { n += append_note(records + n, ""); }
    n += append_note(records + n, "Root");
    records[n++] = packed("e2e4");
    n += append_note(records + n, "Before");
    records[n++] = packed("e7e5");
    n += append_note(records + n, "Discarded");
    records[n++] = NETCHESSZX_JOURNAL_UNDO_ONE;
    n += append_note(records + n, "Edit }[after]; undo");
    records[n++] = packed("c7c5");
    n += append_note(records + n, "Deleted");
    n += append_note(records + n, "");
    make_stj(records, n, &final, 2u);
    upgrade_stj2();
    netchesszx_review_flags = NETCHESSZX_REVIEW_INFO | NETCHESSZX_REVIEW_NOTES;
    start(0u);
    CHECK(workspace.error == 0u && workspace.notes == 2u && workspace.total == 2u);
    if (workspace.error) { cleanup_error(); return; }
    workspace.san_mode = 1u;
    command('p');
    CHECK(strcmp(chat[4], "COMMENT") == 0 && strcmp(chat[5], "Root") == 0);
    command('p');
    CHECK(strcmp(chat[4], "COMMENT 1. e4") == 0 && strcmp(chat[5], "Edit }[after]; undo") == 0);
    command('p');
    CHECK(!chat[4][0] && !chat[5][0]);
    command('o');
    command('q');
    CHECK(strcmp(chat[4], "COMMENT 1. e4") == 0 && strcmp(chat[5], "Edit }[after]; undo") == 0);
    command(27u);
    CHECK(!notes_exist && !cache_exists);

    /* A full-length final note can only yield a short read at physical EOF. */
    n += append_note(records + n, "12345678901234567890123456789012");
    make_stj(records, n, &final, 2u);
    upgrade_stj2();
    netchesszx_review_flags = NETCHESSZX_REVIEW_NOTES;
    start(0u);
    if (workspace.error) { CHECK(0); cleanup_error(); return; }
    workspace.san_mode = 0u;
    paint_note_at(2u);
    CHECK(strcmp(chat[0], "COMMENT 1... c7c5") == 0);
    CHECK(strcmp(chat[1], "123456789012345678901234567") == 0 &&
          strcmp(chat[2], "89012") == 0);
    CHECK(chat_attr[0] == NETCHESSZX_ATTR_TEXT && chat_attr[1] == NETCHESSZX_ATTR_TEXT);
    command(27u);
    CHECK(!notes_exist && !cache_exists);

    /* Delete the sole note in a game without moves. */
    spectrum_board_reset();
    spectrum_board_snapshot_save(&final);
    n = append_note(records, "obsolete");
    n += append_note(records + n, "");
    make_stj(records, n, &final, 0u);
    upgrade_stj2();
    start(0u);
    CHECK(!workspace.error && !workspace.notes);
    command(27u);
    CHECK(!notes_exist && !cache_exists);
    /* A short write may leave the first index file behind before it has
       any entries. Report the failure and remove both temporary files. */
    fail_write = 1u;
    start(0u);
    CHECK(workspace.error == 1u && workspace.notes == 0u);
    cleanup_error();
    CHECK(!notes_exist && !cache_exists && !esx_handle);
    netchesszx_review_flags = 0u;
}

static void note_error_exit(void)
{
    unsigned budget = 10u;
    CHECK(workspace.result == 0u && workspace.request == STUDY_UI);
    do { step(); } while (workspace.request != STUDY_EXIT && --budget);
    CHECK(budget != 0u && workspace.error == 1u);
    CHECK(strcmp(notice_text, "STUDY I/O FAILED") == 0 && notice_error);
    CHECK(!notes_exist && !cache_exists && esx_handle == 0u);
}

static void note_long_source(void)
{
    source[0] = '{';
    memset(source + 1u, 'x', 140u);
    strcpy((char *)source + 141u, "} *");
    source_len = (uint16_t)strlen((char *)source);
}

static void test_note_io(void)
{
    unsigned opens, stage, op;
    uint16_t full_len;

    netchesszx_review_flags = NETCHESSZX_REVIEW_NOTES;
    strcpy((char *)source,
        "1. e4 e5 {first} 2. Nf3 Nc6 3. Bb5 a6 {last} 4. Ba4 Nf6 *");
    source_len = (uint16_t)strlen((char *)source);
    start(1u);
    CHECK(workspace.notes == 2u);
    paint_note_at(0u);
    CHECK(workspace.result && !workspace.io_len && !workspace.error);
    opens = notes_opens;
    paint_note_at(1u);
    paint_note_at(0u);
    CHECK(notes_opens == opens); /* before first: both interval boundaries */
    paint_note_at(2u);
    CHECK(notes_opens == opens + 1u && strstr(chat[1], "first"));
    paint_note_at(3u);
    opens = notes_opens;
    paint_note_at(4u);
    paint_note_at(5u);
    paint_note_at(3u);
    CHECK(notes_opens == opens); /* sparse interior, both boundaries */
    paint_note_at(6u);
    CHECK(notes_opens == opens + 1u && strstr(chat[1], "last"));
    paint_note_at(7u);
    opens = notes_opens;
    paint_note_at(8u);
    paint_note_at(7u);
    CHECK(notes_opens == opens); /* after last, including final ply */
    command(27u);

    /* A new source invalidates the interval retained by the previous game. */
    strcpy((char *)source, "{new game} *");
    source_len = (uint16_t)strlen((char *)source);
    start(1u);
    paint_note_at(0u);
    CHECK(workspace.result && strcmp(chat[1], "new game") == 0);
    command(27u);

    /* Index, initial source read and continuation each propagate all four
       esxDOS failures, including on the first paint with FRESH INFO. */
    netchesszx_review_flags |= NETCHESSZX_REVIEW_INFO;
    for (stage = 1u; stage <= 3u; ++stage) {
        for (op = 1u; op <= 4u; ++op) {
            note_long_source();
            start(1u);
            note_fail_stage = (uint8_t)stage;
            note_fail_op = (uint8_t)op;
            paint_note_at(0u);
            CHECK(note_fail_op == 0u);
            note_error_exit();
        }
    }
    note_long_source();
    start(1u);
    note_fail_stage = 1u;
    note_fail_op = 5u;
    paint_note_at(0u);
    CHECK(!note_fail_op);
    note_error_exit(); /* index entry must be complete */

    /* A persistent SD fault can also prevent removal of the temporary
       cache. The user must still see the original read error. */
    note_long_source();
    start(1u);
    note_fail_stage = 1u;
    note_fail_op = 3u;
    paint_note_at(0u);
    fail_unlink = 1u;
    {
        unsigned budget = 10u;
        do { step(); } while (workspace.request != STUDY_EXIT && --budget);
        CHECK(budget && workspace.error == 1u && cache_exists);
        CHECK(notice_error && strcmp(notice_text, "STUDY I/O FAILED") == 0);
    }
    fail_unlink = 0u;

    /* EOF is valid only after the line comment's contents; braces must
       terminate, on both short initial reads and later source chunks. */
    for (stage = 0u; stage != 3u; ++stage) {
        note_long_source();
        start(1u);
        full_len = source_len;
        source_len = stage == 0u ? 1u : stage == 1u ? 32u : 65u;
        paint_note_at(0u);
        source_len = full_len;
        note_error_exit();
    }
    for (stage = 0u; stage != 2u; ++stage) {
        memcpy(source, "* ;", 3u);
        memset(source + 3u, 'x', stage ? 64u : 20u);
        source_len = stage ? 67u : 23u;
        source[source_len] = '\0';
        start(1u);
        paint_note_at(0u);
        CHECK(workspace.result && !workspace.error && chat[5][0] == 'x');
        command(27u);
    }
    for (stage = 0u; stage != 2u; ++stage) {
        memcpy(source, "* ;", 3u);
        memset(source + 3u, 'x', 140u);
        source_len = 143u;
        source[source_len] = '\0';
        start(1u);
        source_len = stage ? 99u : 35u;
        paint_note_at(0u);
        source_len = 143u;
        note_error_exit(); /* successful short read before validated EOF */
    }
    note_fail_stage = 0u;
    netchesszx_review_flags = 0u;
}

static void choose_menu(uint8_t tab, uint8_t item)
{
    uint16_t cursor = workspace.cursor;
    command(SPECTRUM_GUI_KEY_MENU);
    CHECK(menu_visible && workspace.menu_open);
    /* The tab stays PLAY; its first action names what a pick does. */
    CHECK(spectrum_study_menu.count == 5u);
    CHECK(strcmp(spectrum_study_menu.labels + 5u, "PLAY ") == 0);
    CHECK(strcmp(spectrum_study_menu.labels + 17u, "HELP") == 0);
    CHECK(strcmp(spectrum_study_menu.labels + 22u, "EXIT") == 0);
    CHECK(spectrum_study_menu.tabs[1] == STUDY_MENU_TAB(0u, 2u));
    CHECK(memcmp(play_action_label(),
                 workspace.playing ? "STOP GOTO " : "STARTGOTO ", 10u) == 0);
    /* The notation item names the notation a pick switches to. */
    CHECK(memcmp(notat_action_label(),
                 workspace.san_mode ? "COORD" : " SAN ", 5u) == 0);
    while (tab--) { command(0x84u); }
    while (item--) { command(0x82u); }
    CHECK(workspace.cursor == cursor); /* menu arrows never step the game */
    command(13u);
    CHECK(!menu_visible && !workspace.menu_open && menu_descriptor == taboption_menu);
}

static void test_review_menu(void)
{
    spectrum_board_snapshot_t position;
    unsigned reads, before;
#ifdef NETCHESSZX_BOARD_3D
    unsigned repaints;
#endif

    uint8_t notat_item = (uint8_t)((spectrum_study_menu.tabs[2] & 7u) - 1u);

    strcpy((char *)source, "[Event \"menu\"] 1.e4 e5 2.Nf3 *");
    source_len = (uint16_t)strlen((char *)source);
    start(1u);
    reads = source_reads;
    command('p');
    spectrum_board_snapshot_save(&position);
    choose_menu(2u, notat_item); /* SAN: toggles the notation */
    CHECK(workspace.san_mode && workspace.cursor == 1u);
    CHECK(strstr(panel[0], "e4") && !strstr(panel[0], "e2e4"));
    choose_menu(2u, notat_item); /* COORD */
    CHECK(!workspace.san_mode && workspace.cursor == 1u);
    CHECK(strstr(panel[0], "e2e4") && strstr(panel[0], "e7e5"));
    before = flips;
    choose_menu(2u, 2u); /* FLIP */
    CHECK(flips == before + 1u);
    before = themes;
    choose_menu(2u, 0u); /* BOARD */
    CHECK(themes == before + 1u);
    before = sets;
    choose_menu(2u, 1u); /* ASSET: outside STUDY */
    CHECK(sets == before + 1u && workspace.cursor == 1u);
#ifdef NETCHESSZX_BOARD_3D
    CHECK(spectrum_study_menu.tabs[2] == STUDY_MENU_TAB(2u, 5u) &&
          memcmp(spectrum_study_menu.sub_labels + 25u, "VIEW ", 5u) == 0);
    before = views;
    repaints = restores;
    choose_menu(2u, 3u); /* VIEW: switched and repainted inside STUDY */
    CHECK(views == before + 1u && restores == repaints + 1u);
    CHECK(workspace.cursor == 1u && workspace.request == STUDY_UI);
#else
    CHECK(spectrum_study_menu.tabs[2] == STUDY_MENU_TAB(2u, 4u));
#endif
    CHECK(memcmp(spectrum_board_cells(), position.cells, 64u) == 0);
    CHECK(source_reads == reads);

    choose_menu(1u, 0u); /* PLAY */
    CHECK(workspace.playing);
    before = frame_waits;
    command(0u); /* no real key: the next move follows three seconds of frames */
    CHECK(workspace.cursor == 2u && workspace.playing);
    CHECK(frame_waits - before == 3u * NETCHESSZX_SESSION_FRAME_RATE);
    command(' ');
    CHECK(!workspace.playing && workspace.cursor == 2u);
    choose_menu(1u, 0u);
    /* TAB retains playback, even without an observed ENTER release. */
    press_without_release = 1u;
    command(SPECTRUM_GUI_KEY_MENU);
    CHECK(workspace.playing && workspace.menu_open && workspace.cursor == 2u);
    CHECK(memcmp(play_action_label(), "STOP ", 5u) == 0);
    key_delay = 4u * NETCHESSZX_SESSION_FRAME_RATE;
    before = frame_waits;
    command(0x84u);
    CHECK(workspace.cursor == 2u && workspace.playing);
    CHECK(frame_waits - before > 3u * NETCHESSZX_SESSION_FRAME_RATE);
    command(27u); /* BREAK first closes the menu */
    CHECK(!workspace.menu_open && workspace.playing && workspace.request == STUDY_UI);
    choose_menu(1u, 0u); /* STOP does not advance or restart the game. */
    CHECK(!workspace.playing && workspace.cursor == 2u);
    choose_menu(1u, 0u); /* The label returns to PLAY. */
    CHECK(workspace.playing);
    press_without_release = 1u;
    command(' '); /* A different non-menu key pauses without a release too. */
    CHECK(!workspace.playing && workspace.cursor == 2u);
    choose_menu(1u, 0u);
    command(0u);
    command(' '); /* final position stays stopped */
    CHECK(workspace.cursor == 3u && !workspace.playing);
    choose_menu(1u, 0u); /* PLAY at the end never wraps */
    CHECK(!workspace.playing && workspace.cursor == 3u);
    command(27u);
    CHECK(workspace.request == STUDY_EXIT && !cache_exists);
    CHECK(menu_descriptor == taboption_menu && !menu_visible);

    /* Real coordinator: FILE returns a flag for reopening REVIEW GAMES. */
    run_coordinator("TEST.PGN", "\220\015", 0u);
    CHECK((last_run & 9u) == 9u && !cache_exists);
    CHECK(menu_descriptor == taboption_menu && !menu_visible);
    /* EXIT tab leaves back to Setup (without opening REVIEW GAMES). */
    run_coordinator("TEST.PGN", "\220\203\015", 0u);
    CHECK((last_run & 9u) == 1u && !cache_exists);
    CHECK(menu_descriptor == taboption_menu && !menu_visible);
    /* PLAY runs to the end, then BREAK exits. */
    run_coordinator("TEST.PGN", "\220\204\015\001\033", 0u);
    CHECK(workspace.cursor == 3u && !workspace.playing && !(last_run & 8u));
    CHECK(menu_descriptor == taboption_menu && !menu_visible);
    /* SAN stays in its cache slot while the real coordinator applies the
       move/undo, including castling, en passant and promotion. */
    {
        static const char *const games[] = {
            "1.e4 e5 2.Nf3 Nc6 3.Be2 Nf6 4.O-O *",
            "1.e4 a6 2.e5 d5 3.exd6 *",
            "1.a4 b5 2.axb5 a6 3.bxa6 Nf6 4.a7 h6 5.axb8=N *"
        };
        uint8_t i;
        for (i = 0u; i < 3u; ++i) {
            strcpy((char *)source, games[i]);
            source_len = (uint16_t)strlen((char *)source);
            run_coordinator("TEST.PGN", "\220\204\015\001\033", 0u);
            CHECK(!workspace.error && workspace.cursor == workspace.total);
            CHECK(spectrum_board_cell(i == 0u ? 7u : i == 1u ? 2u : 0u,
                                       i == 0u ? 6u : i == 1u ? 3u : 1u) ==
                  (i == 0u ? 'K' : i == 1u ? 'P' : 'N'));
        }
    }
}

/* TAB lets the UI paint the current position without advancing or pausing. */
static void check_review_marker(void)
{
    uint8_t row;
    command(SPECTRUM_GUI_KEY_MENU);
    for (row = 0u; row < STUDY_PANEL_ROWS; ++row) {
        uint16_t white = (uint16_t)(2u * (workspace.view_row + row) + 1u);
        CHECK(panel[row][STUDY_PANEL_WHITE_MARK_COL - STUDY_PANEL_COL] ==
              (workspace.cursor == white ? '>' : ' '));
        CHECK(panel[row][STUDY_PANEL_BLACK_MARK_COL - STUDY_PANEL_COL] ==
              (workspace.cursor == white + 1u ? '>' : ' '));
    }
    command(SPECTRUM_GUI_KEY_MENU);
}

static void test_play_navigation(void)
{
    static const struct { uint8_t key; uint16_t cursor; } moves[] = {
        {'P', 2u}, {'O', 0u}, {'Q', 0u}, {'A', 3u},
        {0x84u, 2u}, {0x83u, 0u}, {0x81u, 0u}, {0x82u, 3u}
    };
    uint8_t i;
    strcpy((char *)source, "1.e4 e5 2.Nf3 *");
    source_len = (uint16_t)strlen((char *)source);
    start(1u);
    for (i = 0u; i < sizeof(moves) / sizeof(moves[0]); ++i) {
        command('q');
        command('p'); /* start each case at ply 1 */
        choose_menu(1u, 0u);
        CHECK(workspace.playing && workspace.cursor == 1u);
        command(moves[i].key);
        CHECK(!workspace.playing && workspace.cursor == moves[i].cursor);
        if (workspace.playing) { command(27u); return; }
        check_review_marker();
    }
    /* An automatic step followed by a manual step moves the marker and pauses. */
    command('q');
    choose_menu(1u, 0u);
    command(0u);
    CHECK(workspace.playing && workspace.cursor == 1u);
    command('p');
    CHECK(!workspace.playing && workspace.cursor == 2u);
    check_review_marker();
    choose_menu(1u, 0u);
    {
        unsigned before = frame_waits;
        command(0u);
        CHECK(frame_waits - before == 3u * NETCHESSZX_SESSION_FRAME_RATE);
        command(' '); /* process final-position UI */
        CHECK(!workspace.playing && workspace.cursor == 3u);
    }
    /* Pausing at the first position also refreshes the PLAY/STOP label. */
    command('q');
    choose_menu(1u, 0u);
    command('o');
    CHECK(!workspace.playing && workspace.cursor == 0u);
    check_review_marker();
    choose_menu(1u, 0u);
    command('q');
    CHECK(!workspace.playing && workspace.cursor == 0u);
    check_review_marker();
    /* With PLAY paused, four seconds without a key must not advance. */
    key_delay = 4u * NETCHESSZX_SESSION_FRAME_RATE;
    command('p');
    CHECK(!workspace.playing && workspace.cursor == 1u);
    command(27u);
    /* Consuming PLAY for the notice must preserve a later FILE request. */
    run_coordinator("TEST.PGN", "\220\204\015\220\015", 0u);
    CHECK((last_run & 9u) == 9u && !cache_exists);
    CHECK(menu_descriptor == taboption_menu && !menu_visible);
}

/* PLAY > GOTO: the prompt, then a walk from the nearest of start, here and
   end that paints only once it arrives. A last ignored key lets the walk's
   final pass paint before the UI waits again. */
static void goto_move(const char *typed)
{
    uint8_t seq[16] = {SPECTRUM_GUI_KEY_MENU, 0x84u, 0x82u, 13u};
    size_t n = strlen(typed);

    CHECK(n + 5u <= sizeof(seq));
    memcpy(seq + 4u, typed, n);
    seq[4u + n] = 'x';
    input_renders = 0u;
    prompt_text[0] = '\0';
    run_keys(seq, (uint8_t)(5u + n));
    CHECK(!menu_visible && !workspace.menu_open && menu_descriptor == taboption_menu);
    CHECK(input_text[0] == '\0' && !workspace.jump);
}

static void test_review_goto(void)
{
    static const char *const cycle[] = {"g1f3", "g8f6", "f3g1", "f6g8"};
    /* from: the anchor effect (RESET start, RESTORE end, 0 here); then
       steps applies (+) or undos (-). */
    static const struct {
        const char *typed;
        uint16_t cursor;
        const char *prompt;
        uint8_t from;
        int steps;
    } cases[] = {
        {"3\r", 5u, "GOTO MOVE: 3", 0u, 5},          /* ply 5 from 0 */
        {"20\r", 39u, "GOTO MOVE: 20", STUDY_RESTORE, -3},
        {"2\r", 3u, "GOTO MOVE: 2", STUDY_RESET, 3},
        {"0\r", 0u, "GOTO MOVE: 0", STUDY_RESET, 0}, /* the start */
        {"1234\r\033", 0u, "GOTO MOVE: 123", 0u, 0}, /* rejected, then BREAK */
        {"12\b5\r", 29u, "GOTO MOVE: 15", STUDY_RESTORE, -13}, /* DELETE */
        {"15\r", 29u, "GOTO MOVE: 15", 0u, 0},       /* already there */
        {"7\033", 29u, "GOTO MOVE: 7", 0u, 0},       /* BREAK cancels */
        {"7\220", 29u, "GOTO MOVE: 7", 0u, 0},       /* EDIT/TAB cancels */
        {"\b\r", 29u, "GOTO MOVE: ", 0u, 0},        /* nothing typed */
        {"x14\r", 27u, "GOTO MOVE: 14", 0u, -2},     /* x is ignored */
    };
    static const char *const pgn_moves[] = {
        "e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6"};
    static const struct {
        const char *typed;
        uint16_t cursor;
        uint8_t from;
    } pgn_cases[] = {
        {"2\r", 3u, 0u},             /* here, 3 applies */
        {"9\r\033", 3u, 0u},         /* rejected, then BREAK */
        {"9\r\b3\r", 5u, STUDY_RESTORE}, /* correct to the last move */
        {"0\r", 0u, STUDY_RESET},
    };
    spectrum_board_snapshot_t snapshots[43], got;
    uint16_t records[42];
    unsigned i, redraws;

    spectrum_board_reset();
    spectrum_board_snapshot_save(&snapshots[0]);
    for (i = 0u; i < 42u; ++i) {
        const char *move = i < 40u ? cycle[i & 3u] : (i == 40u ? "e2e4" : "e7e5");
        CHECK(spectrum_board_apply_move(move));
        spectrum_board_snapshot_save(&snapshots[i + 1u]);
        records[i] = packed(move);
    }
    make_stj(records, 42u, &snapshots[42], 42u);
    start(0u);
    command(SPECTRUM_GUI_KEY_MENU); /* first paint */
    command(SPECTRUM_GUI_KEY_MENU);
    for (i = 0u; i < sizeof(cases) / sizeof(cases[0]); ++i) {
        redraws = square_redraws;
        memset(ui_effects, 0, sizeof(ui_effects));
        goto_move(cases[i].typed);
        CHECK(workspace.cursor == cases[i].cursor);
        CHECK(strcmp(prompt_text, cases[i].prompt) == 0);
        spectrum_board_snapshot_save(&got);
        CHECK(memcmp(&got, &snapshots[workspace.cursor], sizeof(got)) == 0);
        /* No square-by-square repaint: the whole board once at the end. */
        CHECK(square_redraws == redraws);
        CHECK(ui_effects[STUDY_RESET] == (cases[i].from == STUDY_RESET));
        CHECK(ui_effects[STUDY_RESTORE] == (cases[i].from == STUDY_RESTORE));
        CHECK((int)ui_effects[STUDY_APPLY] - (int)ui_effects[STUDY_UNDO] ==
              cases[i].steps);
        CHECK(ui_effects[STUDY_APPLY] + ui_effects[STUDY_UNDO] ==
              (unsigned)(cases[i].steps < 0 ? -cases[i].steps : cases[i].steps));
        check_review_marker(); /* also paints the notice and marker */
        {
            char notice[24];
            snprintf(notice, sizeof(notice), "REVIEW %u/42", workspace.cursor);
            CHECK(strcmp(notice_text, notice) == 0);
        }
        if (failures) {
            fprintf(stderr, "GOTO case %u\n", i);
            break;
        }
    }
    /* GOTO stops playback, even when cancelled. */
    choose_menu(1u, 0u);
    CHECK(workspace.playing);
    goto_move("3\r");
    CHECK(!workspace.playing && workspace.cursor == 5u);
    check_review_marker();
    CHECK(strcmp(notice_text, "REVIEW 5/42") == 0);
    choose_menu(1u, 0u);
    goto_move("\033");
    CHECK(!workspace.playing && workspace.cursor == 5u);
    check_review_marker();
    CHECK(strcmp(notice_text, "REVIEW 5/42") == 0);
    command(27u);
    CHECK(workspace.request == STUDY_EXIT && !cache_exists);

    /* A PGN review reuses REVIEW's prompt and preserves its PGN source. */
    strcpy((char *)source, "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 *");
    source_len = (uint16_t)strlen((char *)source);
    spectrum_board_reset();
    spectrum_board_snapshot_save(&snapshots[0]);
    for (i = 0u; i < 6u; ++i) {
        CHECK(spectrum_board_apply_move(pgn_moves[i]));
        spectrum_board_snapshot_save(&snapshots[i + 1u]);
    }
    start(1u);
    command(SPECTRUM_GUI_KEY_MENU);
    command(SPECTRUM_GUI_KEY_MENU);
    for (i = 0u; i < sizeof(pgn_cases) / sizeof(pgn_cases[0]); ++i) {
        memset(ui_effects, 0, sizeof(ui_effects));
        goto_move(pgn_cases[i].typed);
        CHECK(workspace.cursor == pgn_cases[i].cursor);
        CHECK(ui_effects[STUDY_SOURCE] == 1u &&
              ui_effects[STUDY_RESET] == (pgn_cases[i].from == STUDY_RESET) &&
              ui_effects[STUDY_RESTORE] == (pgn_cases[i].from == STUDY_RESTORE));
        spectrum_board_snapshot_save(&got);
        CHECK(memcmp(&got, &snapshots[workspace.cursor], sizeof(got)) == 0);
        check_review_marker();
    }
    command(27u);
    CHECK(workspace.request == STUDY_EXIT && !cache_exists);
}

#ifdef NETCHESSZX_NEXT
/* Start the same phase-7 walk as the prompt, stopping before panel I/O. */
static unsigned goto_walk(uint16_t target)
{
    unsigned reads = 0u, budget = 10000u;

    workspace.target = target;
    workspace.jump = 1u;
    workspace.batch_count = 0u;
    workspace.result = 1u;
    workspace.owner = workspace.request = STUDY_UI;
    workspace.ui_phase = 7u;
    do {
        if (workspace.request == STUDY_IO && workspace.io_op == STUDY_READ_CACHE) {
            ++reads;
            CHECK(workspace.io_len <= 4u * STUDY_RECORD_SIZE);
        }
        step();
    } while (workspace.jump && workspace.ui_phase != 8u && --budget);
    CHECK(budget != 0u);
    return reads;
}

static void goto_roundtrip(const char *const *moves, uint8_t count)
{
    spectrum_board_snapshot_t snapshots[10], got;
    uint16_t records[9];
    uint8_t i;

    CHECK(count <= 9u);
    spectrum_board_reset();
    spectrum_board_snapshot_save(&snapshots[0]);
    for (i = 0u; i < count; ++i) {
        CHECK(spectrum_board_apply_move(moves[i]));
        spectrum_board_snapshot_save(&snapshots[i + 1u]);
        records[i] = packed(moves[i]);
    }
    make_stj(records, count, &snapshots[count], count);
    start(0u);
    CHECK(goto_walk(count) == (count + 3u) / 4u);
    spectrum_board_snapshot_save(&got);
    CHECK(memcmp(&got, &snapshots[count], sizeof(got)) == 0);
    CHECK(goto_walk(0u) == (count + 3u) / 4u);
    spectrum_board_snapshot_save(&got);
    CHECK(memcmp(&got, &snapshots[0], sizeof(got)) == 0);
    command(27u);
    CHECK(workspace.request == STUDY_EXIT && !cache_exists);
}

static void test_goto_batches(void)
{
    static const char *const cycle[] = {"g1f3", "g8f6", "f3g1", "f6g8"};
    static const char *const pawns[] = {"e2e4", "e7e5", "d2d4", "d7d5",
        "e4d5", "e5d4", "c2c3", "c7c6"};
    static const char *const castle[] = {"e2e4", "e7e5", "g1f3", "b8c6",
        "f1e2", "g8f6", "e1g1"};
    static const char *const ep[] = {"e2e4", "a7a6", "e4e5", "d7d5", "e5d6"};
    static const char *const promo[] = {"a2a4", "b7b5", "a4b5", "a7a6",
        "b5a6", "g8f6", "a6a7", "h7h6", "a7b8n"};
    spectrum_board_snapshot_t snapshots[305], got;
    uint16_t records[304], saved_len;
    unsigned i, before_read, before_open, before_close;
    uint8_t saved;

    goto_roundtrip(castle, 7u);
    goto_roundtrip(ep, 5u);
    goto_roundtrip(promo, 9u);
    spectrum_board_reset();
    spectrum_board_snapshot_save(&snapshots[0]);
    for (i = 0u; i < 304u; ++i) {
        const char *move = i >= 100u && i < 104u ? pawns[i - 100u] :
            i >= 200u && i < 204u ? pawns[i - 196u] : cycle[i & 3u];
        CHECK(spectrum_board_apply_move(move));
        spectrum_board_snapshot_save(&snapshots[i + 1u]);
        records[i] = packed(move);
    }
    make_stj(records, 304u, &snapshots[304], 304u);
    start(0u);
    command('p');
    CHECK(workspace.cursor == 1u); /* ordinary navigation still reads one */
    for (i = 0u; i < 3u; ++i) {
        uint16_t target = i == 1u ? 201u : 101u;
        before_read = sd_calls.read;
        before_open = sd_calls.open;
        before_close = sd_calls.close;
        memset(ui_effects, 0, sizeof(ui_effects));
        CHECK(goto_walk(target) == 25u);
        CHECK(sd_calls.read - before_read == 25u);
        CHECK(sd_calls.open - before_open == 25u);
        CHECK(sd_calls.close - before_close == 25u);
        CHECK(workspace.cursor == target && !workspace.jump && !workspace.batch_count);
        CHECK(ui_effects[i == 2u ? STUDY_UNDO : STUDY_APPLY] == 100u);
        spectrum_board_snapshot_save(&got);
        CHECK(memcmp(&got, &snapshots[target], sizeof(got)) == 0);
    }
    /* Every short final batch, both directions, including a one-record tail. */
    for (i = 1u; i <= 7u; ++i) {
        CHECK(spectrum_board_snapshot_restore(&snapshots[100]));
        workspace.cursor = 100u;
        CHECK(goto_walk((uint16_t)(100u + i)) == (i + 3u) / 4u);
        spectrum_board_snapshot_save(&got);
        CHECK(memcmp(&got, &snapshots[100u + i], sizeof(got)) == 0);
        CHECK(goto_walk(100u) == (i + 3u) / 4u);
        spectrum_board_snapshot_save(&got);
        CHECK(memcmp(&got, &snapshots[100], sizeof(got)) == 0);
    }
    /* Open, seek, read and close failures never apply a partial batch. */
    for (i = 0u; i < 4u; ++i) {
        if (i == 0u) { fail_open = 1u; }
        if (i == 1u) { fail_seek = 1u; }
        if (i == 2u) { fail_read = 1u; }
        if (i == 3u) { fail_close = 1u; }
        CHECK(goto_walk(108u) == 1u);
        CHECK(workspace.ui_phase == 8u && workspace.cursor == 100u);
        spectrum_board_snapshot_save(&got);
        CHECK(memcmp(&got, &snapshots[100], sizeof(got)) == 0);
    }
    saved_len = cache_len;
    /* EOF after 0, 1, 2, 3 complete records, then a truncated fourth. */
    for (i = 0u; i < 5u; ++i) {
        cache_len = (uint16_t)(100u * STUDY_RECORD_SIZE +
                     (i == 4u ? 4u * STUDY_RECORD_SIZE - 1u : i * STUDY_RECORD_SIZE));
        CHECK(goto_walk(108u) == 1u);
        CHECK(workspace.ui_phase == 8u && workspace.cursor == 100u);
    }
    cache_len = saved_len;
    /* Reject a malformed later record at that ply, after prior moves succeed. */
    saved = cache_bytes[102u * STUDY_RECORD_SIZE + 1u];
    cache_bytes[102u * STUDY_RECORD_SIZE + 1u] |= 0x80u;
    CHECK(goto_walk(108u) == 1u);
    CHECK(workspace.ui_phase == 8u && workspace.cursor == 102u);
    spectrum_board_snapshot_save(&got);
    CHECK(memcmp(&got, &snapshots[102], sizeof(got)) == 0);
    cache_bytes[102u * STUDY_RECORD_SIZE + 1u] = saved;
    /* BOARD failure retains the previous single-step cursor semantics. */
    put_word(cache_bytes + 102u * STUDY_RECORD_SIZE, packed("a3a4"));
    CHECK(goto_walk(108u) == 1u);
    CHECK(workspace.ui_phase == 8u && workspace.cursor == 102u);
    put_word(cache_bytes + 102u * STUDY_RECORD_SIZE, records[102]);
    spectrum_board_host_fail = 1u;
    CHECK(goto_walk(100u) == 1u);
    CHECK(workspace.ui_phase == 8u && workspace.cursor == 101u);
    spectrum_board_host_fail = 0u;
    spectrum_board_snapshot_save(&got);
    CHECK(memcmp(&got, &snapshots[102], sizeof(got)) == 0);
    workspace.request = STUDY_UI;
    step(); /* error notice and cache cleanup */
    step();
    step();
    CHECK(workspace.request == STUDY_EXIT && !cache_exists);
}
#endif

/* AUTO plays from the first position at once; EVERY sets the pause, up to
   99 s of frames (more than eight bits). A game without moves stays still. */
static void test_review_auto(void)
{
    spectrum_board_snapshot_t initial;
    unsigned before;

    strcpy((char *)source, "1.e4 e5 2.Nf3 *");
    source_len = (uint16_t)strlen((char *)source);
    netchesszx_review_flags = NETCHESSZX_REVIEW_AUTO;
    netchesszx_review_every_x = 99u ^ NETCHESSZX_REVIEW_EVERY_BIAS;
    start(1u);
    CHECK(!workspace.playing && workspace.cursor == 0u);
    step(); /* the first UI call starts playback */
    CHECK(workspace.playing && workspace.cursor == 0u);
    before = frame_waits;
    command(0u);
    CHECK(workspace.playing && workspace.cursor == 1u);
    CHECK(frame_waits - before == 99u * NETCHESSZX_SESSION_FRAME_RATE);
    CHECK(strcmp(notice_text, "PLAY 0/3") == 0); /* shown before the step */
    netchesszx_review_every_x = 1u ^ NETCHESSZX_REVIEW_EVERY_BIAS;
    before = frame_waits;
    command(0u);
    CHECK(workspace.playing && workspace.cursor == 2u);
    CHECK(frame_waits - before == NETCHESSZX_SESSION_FRAME_RATE);
    command(' ');
    CHECK(!workspace.playing && workspace.cursor == 2u);
    command(27u);
    CHECK(workspace.request == STUDY_EXIT && !cache_exists);

    spectrum_board_reset();
    spectrum_board_snapshot_save(&initial);
    make_stj(0, 0u, &initial, 0u);
    no_history();
    start(0u);
    step();
    CHECK(!workspace.playing && workspace.total == 0u);
    command(27u);
    CHECK(workspace.request == STUDY_EXIT);
    netchesszx_review_flags = netchesszx_review_every_x = 0u;
}

static void test_cache_offsets(void)
{
    static const struct {
        uint16_t index;
        uint32_t bytes;
    } cases[] = {{0u, 0u}, {1u, 15u}, {4369u, 65535u},
                 {4370u, 65550u}, {32766u, 491490u}};
    unsigned i;

    memset(&workspace, 0, sizeof(workspace));
    strcpy(workspace.path, "TEST.PGN");
    source_len = cache_len = 0u;
    for (i = 0u; i < sizeof(cases) / sizeof(cases[0]); ++i) {
        cache_exists = 1u; /* Empty cache: seek succeeds, read returns EOF. */
        workspace.io_op = STUDY_READ_CACHE;
        workspace.io_offset = cases[i].index;
        workspace.io_len = STUDY_RECORD_SIZE;
        CHECK(review_io_ovl(0));
        CHECK(workspace.result && workspace.io_len == 0u);
        CHECK(workspace.io_offset == cases[i].bytes && file_pos == cases[i].bytes);

        cache_exists = 0u; /* A failed update open must still convert only once. */
        workspace.io_op = STUDY_WRITE_CACHE;
        workspace.io_offset = cases[i].index;
        CHECK(review_io_ovl(0));
        CHECK(!workspace.result && workspace.io_offset == cases[i].bytes);
    }
    workspace.io_op = STUDY_READ_SOURCE;
    workspace.io_offset = 0x12345678u;
    CHECK(review_io_ovl(0));
    CHECK(workspace.io_offset == 0x12345678u && file_pos == 0x12345678u);
    workspace.io_op = STUDY_READ_HEADER;
    workspace.io_offset = 0x12345678u;
    CHECK(review_io_ovl(0));
    CHECK(workspace.io_offset == 0x12345678u && file_pos == 0x12345678u);
}

#ifdef NETCHESSZX_CLASSIC_BOOT
static uint8_t cache_io(uint8_t op, uint16_t index)
{
    workspace.io_op = op;
    workspace.io_offset = index;
    workspace.io_len = STUDY_RECORD_SIZE;
    CHECK(review_io_ovl(0));
    return workspace.result;
}

static void test_ram_navigation(void)
{
    uint8_t expected[3u * STUDY_RECORD_SIZE];
    char expected_panel[sizeof(panel)];
    spectrum_board_snapshot_t expected_board, got;
    unsigned before;

    strcpy((char *)source, "1.e4 e5 2.Nf3 *");
    source_len = (uint16_t)strlen((char *)source);
    ram_capacity = 0u;
    start(1u);
    memcpy(expected, cache_bytes, sizeof(expected));
    command('p');
    memcpy(expected_panel, panel, sizeof(panel));
    spectrum_board_snapshot_save(&expected_board);
    command(27u);

    ram_capacity = RAM_CAPACITY;
    start(1u);
    CHECK(cache_len == sizeof(expected));
    CHECK(memcmp(cache_bytes, expected, sizeof(expected)) == 0);
    CHECK(memcmp(ram_cache, expected, sizeof(expected)) == 0);
    before = sd_total();
    command('p'); /* window painting and navigation must both stay in RAM */
    CHECK(sd_total() == before);
    CHECK(memcmp(panel, expected_panel, sizeof(panel)) == 0);
    spectrum_board_snapshot_save(&got);
    CHECK(memcmp(&got, &expected_board, sizeof(got)) == 0);
    CHECK(cache_io(STUDY_READ_CACHE, 2u));
    CHECK(memcmp(&workspace.record, expected + 2u * STUDY_RECORD_SIZE,
                 STUDY_RECORD_SIZE) == 0);
    CHECK(strcmp(workspace.record.san, "Nf3") == 0);
    CHECK(strcmp(workspace.move, "g1f3") == 0);
    CHECK(sd_total() == before);
    command('o');
    CHECK(workspace.cursor == 0u && sd_total() == before);
    command(27u);
    CHECK(workspace.ram_bytes == 0xffffu && !cache_exists);

    /* A second source cannot reuse the first source's bytes. */
    strcpy((char *)source, "1.d4 d5 *");
    source_len = (uint16_t)strlen((char *)source);
    start(1u);
    CHECK(cache_io(STUDY_READ_CACHE, 0u));
    CHECK(strcmp(workspace.record.san, "d4") == 0);
    command(27u);
    CHECK(sizeof(workspace) <= 476u);
}

static void test_ram_prefix(void)
{
    static const char *const shuffle[] = {"g1f3", "g8f6", "f3g1", "f6g8"};
    spectrum_board_snapshot_t final;
    uint16_t records[960];
    uint16_t i;
    unsigned before, reads;

    spectrum_board_reset();
    for (i = 0u; i < 960u; ++i) {
        CHECK(spectrum_board_apply_move(shuffle[i & 3u]));
        records[i] = packed(shuffle[i & 3u]);
    }
    spectrum_board_snapshot_save(&final);
    make_stj(records, 960u, &final, 960u);
    start(0u);
    CHECK(!workspace.error && workspace.total == 960u);
    CHECK(cache_len == 960u * STUDY_RECORD_SIZE);
    CHECK(workspace.ram_bytes >= 955u * STUDY_RECORD_SIZE &&
          workspace.ram_bytes <= RAM_CAPACITY);
    CHECK(memcmp(ram_cache, cache_bytes, workspace.ram_bytes) == 0);
    before = sd_total();
    CHECK(cache_io(STUDY_READ_CACHE, 954u));
    CHECK(sd_total() == before);
    CHECK(memcmp(&workspace.record, cache_bytes + 954u * STUDY_RECORD_SIZE,
                 STUDY_RECORD_SIZE) == 0);
    CHECK(cache_io(STUDY_READ_CACHE, 955u));
    CHECK(sd_total() > before && sd_calls.read != 0u);
    CHECK(memcmp(&workspace.record, cache_bytes + 955u * STUDY_RECORD_SIZE,
                 STUDY_RECORD_SIZE) == 0);
    before = sd_total();
    reads = ram_reads;
    CHECK(cache_io(STUDY_READ_CACHE, 4000u)); /* SD EOF at 60000, no signed wrap */
    CHECK(workspace.io_len == 0u && sd_total() > before && ram_reads == reads);

    workspace.view_row = 0u;
    workspace.san_mode = 1u;
    before = sd_total();
    reads = ram_reads;
    CHECK(cache_io(STUDY_PAINT_WINDOW, 0u));
    CHECK(sd_total() == before && ram_reads == reads + STUDY_PANEL_ROWS);
    workspace.view_row = 477u; /* one cached record, then the SD-only suffix */
    CHECK(cache_io(STUDY_PAINT_WINDOW, 0u));
    CHECK(sd_total() > before);
    workspace.total = 955u; /* last odd row needs only the final cached record */
    before = sd_total();
    CHECK(cache_io(STUDY_PAINT_WINDOW, 0u));
    CHECK(sd_total() == before && strstr(panel[0], "Ng1"));
    workspace.total = 960u;

    /* Failed RAM reads retry the authoritative SD and invalidate the prefix. */
    fail_ram_read = 1u;
    before = sd_total();
    CHECK(cache_io(STUDY_READ_CACHE, 0u));
    CHECK(sd_total() > before && workspace.ram_bytes == 0xffffu);
    CHECK(memcmp(&workspace.record, cache_bytes, STUDY_RECORD_SIZE) == 0);
    command(27u);
}

static void test_ram_failures(void)
{
    uint8_t first[STUDY_RECORD_SIZE], second[STUDY_RECORD_SIZE];
    unsigned before;

    memset(&workspace, 0, sizeof(workspace));
    strcpy(workspace.path, "TEST.PGN");
    workspace.panel_neg_rows = (uint16_t)(0u - STUDY_PANEL_ROWS);
    memset(first, 0, sizeof(first));
    put_word(first, packed("e2e4"));
    memcpy(first + offsetof(spectrum_study_record_t, san), "e4", 3u);
    memcpy(second, first, sizeof(second));
    put_word(second, packed("d2d4"));
    memcpy(second + offsetof(spectrum_study_record_t, san), "d4", 3u);
    CHECK(cache_io(STUDY_CREATE_CACHE, 0u));
    memcpy(workspace.io, first, sizeof(first));
    CHECK(cache_io(STUDY_WRITE_CACHE, 0u));
    memcpy(workspace.io, first, sizeof(first));
    CHECK(cache_io(STUDY_WRITE_CACHE, 1u));
    memcpy(workspace.io, second, sizeof(second));
    CHECK(cache_io(STUDY_WRITE_CACHE, 0u));
    CHECK(cache_io(STUDY_READ_CACHE, 0u));
    CHECK(memcmp(&workspace.record, second, sizeof(second)) == 0);
    CHECK(cache_io(STUDY_READ_CACHE, 1u));
    CHECK(memcmp(&workspace.record, first, sizeof(first)) == 0);

    memcpy(workspace.io, first, sizeof(first));
    fail_ram_write = 1u;
    CHECK(cache_io(STUDY_WRITE_CACHE, 0u));
    CHECK(workspace.ram_bytes == 0xffffu);
    before = sd_total();
    CHECK(cache_io(STUDY_READ_CACHE, 0u));
    CHECK(sd_total() > before && memcmp(&workspace.record, first, sizeof(first)) == 0);

    /* A gap cannot be advertised as a contiguous cached prefix. */
    CHECK(cache_io(STUDY_CREATE_CACHE, 0u));
    memcpy(workspace.io, second, sizeof(second));
    CHECK(cache_io(STUDY_WRITE_CACHE, 2u));
    before = sd_total();
    CHECK(cache_io(STUDY_READ_CACHE, 2u));
    CHECK(sd_total() > before);

    CHECK(cache_io(STUDY_CREATE_CACHE, 0u));
    memcpy(workspace.io, first, sizeof(first));
    CHECK(cache_io(STUDY_WRITE_CACHE, 0u));
    workspace.total = 1u;
    workspace.view_row = 0u;
    fail_ram_read = 1u;
    before = sd_total();
    CHECK(cache_io(STUDY_PAINT_WINDOW, 0u));
    CHECK(sd_total() > before && workspace.ram_bytes == 0xffffu && strstr(panel[0], "e4"));

    /* SD remains authoritative: its failures cannot be hidden by a RAM copy. */
    CHECK(cache_io(STUDY_CREATE_CACHE, 0u));
    memcpy(workspace.io, first, sizeof(first));
    CHECK(cache_io(STUDY_WRITE_CACHE, 0u));
    CHECK(workspace.ram_bytes == STUDY_RECORD_SIZE);
    fail_create = 1u;
    CHECK(!cache_io(STUDY_CREATE_CACHE, 0u) && workspace.ram_bytes == 0xffffu);
    CHECK(cache_io(STUDY_CREATE_CACHE, 0u));
    memcpy(workspace.io, first, sizeof(first));
    CHECK(cache_io(STUDY_WRITE_CACHE, 0u));
    fail_write = 1u;
    memcpy(workspace.io, second, sizeof(second));
    CHECK(!cache_io(STUDY_WRITE_CACHE, 0u));
    CHECK(workspace.ram_bytes == 0xffffu);
    fail_open = 1u;
    CHECK(!cache_io(STUDY_READ_CACHE, 0u));
    fail_seek = 1u;
    CHECK(!cache_io(STUDY_READ_CACHE, 0u));
    fail_read = 1u;
    CHECK(!cache_io(STUDY_READ_CACHE, 0u));
    fail_close = 1u;
    CHECK(!cache_io(STUDY_READ_CACHE, 0u));
    memcpy(workspace.io, first, sizeof(first));
    fail_close = 1u;
    CHECK(!cache_io(STUDY_WRITE_CACHE, 0u) && workspace.ram_bytes == 0xffffu);
    memcpy(workspace.io, first, sizeof(first));
    CHECK(cache_io(STUDY_WRITE_CACHE, 0u));
    fail_unlink = 1u;
    CHECK(!cache_io(STUDY_DELETE_CACHE, 0u));
    CHECK(cache_exists && workspace.ram_bytes == 0xffffu);
    fail_unlink = 0u;
    CHECK(cache_io(STUDY_DELETE_CACHE, 0u));
    CHECK(!cache_exists && workspace.ram_bytes == 0xffffu);

    ram_capacity = 0u; /* Classic 48K: every operation keeps the SD path. */
    CHECK(cache_io(STUDY_CREATE_CACHE, 0u));
    memcpy(workspace.io, first, sizeof(first));
    CHECK(cache_io(STUDY_WRITE_CACHE, 0u));
    before = sd_total();
    CHECK(cache_io(STUDY_READ_CACHE, 0u));
    CHECK(sd_total() > before);
    CHECK(cache_io(STUDY_DELETE_CACHE, 0u));
}
#endif

static void test_end_suffixes(void)
{
    static const char *const stalemate_moves[] = {
        "e2e3", "a7a5", "d1h5", "a8a6", "h5a5", "h7h5", "h2h4", "a6h6",
        "a5c7", "f7f6", "c7d7", "e8f7", "d7b7", "d8d3", "b7b8", "d3h7",
        "b8c8", "f7g6", "c8e6"
    };
    static const char *const mate_moves[] = {"f2f3", "e7e5", "g2g4", "d8h4"};
    static const struct {
        const char *pgn;
        uint16_t total;
        const char *last_san;
    } pgn_cases[] = {
        {"1. e4 e5 2. Nf3 1-0", 3u, "Nf3$"},
        {"1. e4 e5 2. Nf3 Nc6 {resign} 0-1", 4u, "Nc6$"},
        {"1. e4 e5 1/2-1/2", 2u, "e5="},
        {"1. e3 a5 2. Qh5 Ra6 3. Qxa5 h5 4. h4 Rah6 5. Qxc7 f6 6. Qxd7+ Kf7 "
         "7. Qxb7 Qd3 8. Qxb8 Qh7 9. Qxc8 Kg6 10. Qe6 1/2-1/2", 19u, "Qe6="},
        {"1. f3 e5 2. g4 Qh4 0-1", 4u, "Qh4#"},
        {"1. e4 e5 *", 2u, "e5"}
    };
    uint16_t records[20];
    spectrum_board_snapshot_t final;
    const spectrum_study_record_t *r;
    unsigned i;

    for (i = 0u; i < sizeof(pgn_cases) / sizeof(pgn_cases[0]); ++i) {
        strcpy((char *)source, pgn_cases[i].pgn);
        source_len = (uint16_t)strlen((char *)source);
        netchesszx_review_flags = 0u;
        start(1u);
        CHECK(!workspace.error && workspace.total == pgn_cases[i].total);
        r = (const spectrum_study_record_t *)
            (cache_bytes + (pgn_cases[i].total - 1u) * STUDY_RECORD_SIZE);
        CHECK(strcmp(r->san, pgn_cases[i].last_san) == 0);
        if (i == 1u) {
            workspace.san_mode = 1u;
            command('o');
            CHECK(strcmp(panel[1], "  2. Nf3       Nc6$        ") == 0);
            command('p');
            command('p');
            command('p');
            command('p');
            CHECK(workspace.cursor == 4u && !workspace.error);
        }
        command(27u);
    }

    {
        static const struct {
            uint8_t result;
            uint8_t reason;
            const char *last_san;
        } stj_cases[] = {
            {NETCHESSZX_STJ_RESULT_WHITE, NETCHESSZX_STJ_REASON_RESIGNATION, "e5$"},
            {NETCHESSZX_STJ_RESULT_DRAW, NETCHESSZX_STJ_REASON_DRAW_AGREED, "e5="},
            {NETCHESSZX_STJ_RESULT_NONE, NETCHESSZX_STJ_REASON_NONE, "e5"}
        };

        spectrum_board_reset();
        CHECK(spectrum_board_apply_move("e2e4"));
        CHECK(spectrum_board_apply_move("e7e5"));
        spectrum_board_snapshot_save(&final);
        records[0] = packed("e2e4");
        records[1] = packed("e7e5");
        for (i = 0u; i < 3u; ++i) {
            make_stj(records, 2u, &final, 2u);
            upgrade_stj2();
            source[76u + NETCHESSZX_STJ_INFO_RESULT] = stj_cases[i].result;
            source[76u + NETCHESSZX_STJ_INFO_REASON] = stj_cases[i].reason;
            put_word(source + 14u, 0u);
            put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 108u));
            start(0u);
            CHECK(!workspace.error && workspace.total == 2u);
            r = (const spectrum_study_record_t *)(cache_bytes + STUDY_RECORD_SIZE);
            CHECK(strcmp(r->san, stj_cases[i].last_san) == 0);
            command(27u);
        }
        /* UNDO before the final move leaves the remaining final move suffixed. */
        records[1] = packed("d7d5");
        records[2] = NETCHESSZX_JOURNAL_UNDO_ONE;
        records[3] = packed("e7e5");
        make_stj(records, 4u, &final, 2u);
        upgrade_stj2();
        source[76u + NETCHESSZX_STJ_INFO_RESULT] = NETCHESSZX_STJ_RESULT_WHITE;
        source[76u + NETCHESSZX_STJ_INFO_REASON] = NETCHESSZX_STJ_REASON_RESIGNATION;
        put_word(source + 14u, 0u);
        put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 108u));
        start(0u);
        CHECK(!workspace.error && workspace.total == 2u);
        r = (const spectrum_study_record_t *)(cache_bytes + STUDY_RECORD_SIZE);
        CHECK(strcmp(r->san, "e5$") == 0);
        command(27u);
    }

    spectrum_board_reset();
    for (i = 0u; i < 19u; ++i) {
        CHECK(spectrum_board_apply_move(stalemate_moves[i]));
        records[i] = packed(stalemate_moves[i]);
    }
    spectrum_board_snapshot_save(&final);
    make_stj(records, 19u, &final, 19u);
    upgrade_stj2();
    source[76u + NETCHESSZX_STJ_INFO_RESULT] = NETCHESSZX_STJ_RESULT_DRAW;
    source[76u + NETCHESSZX_STJ_INFO_REASON] = NETCHESSZX_STJ_REASON_STALEMATE;
    put_word(source + 14u, 0u);
    put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 108u));
    start(0u);
    CHECK(!workspace.error && workspace.total == 19u);
    r = (const spectrum_study_record_t *)(cache_bytes + 18u * STUDY_RECORD_SIZE);
    CHECK(strcmp(r->san, "Qe6=") == 0);
    command(27u);

    spectrum_board_reset();
    for (i = 0u; i < 4u; ++i) {
        CHECK(spectrum_board_apply_move(mate_moves[i]));
        records[i] = packed(mate_moves[i]);
    }
    spectrum_board_snapshot_save(&final);
    make_stj(records, 4u, &final, 4u);
    upgrade_stj2();
    source[76u + NETCHESSZX_STJ_INFO_RESULT] = NETCHESSZX_STJ_RESULT_BLACK;
    source[76u + NETCHESSZX_STJ_INFO_REASON] = NETCHESSZX_STJ_REASON_CHECKMATE;
    put_word(source + 14u, 0u);
    put_word(source + 14u, netchesszx_crc16_ccitt(0xffffu, source, 108u));
    start(0u);
    CHECK(!workspace.error && workspace.total == 4u);
    r = (const spectrum_study_record_t *)(cache_bytes + 3u * STUDY_RECORD_SIZE);
    CHECK(strcmp(r->san, "Qh4#") == 0);
    command(27u);
}

int main(void)
{
    test_panel();
    test_split_panel();
    test_info();
    test_info_elapsed();
    test_end_suffixes();
    test_notes();
    test_note_io();
    test_games();
    test_king_notation();
    test_errors();
    test_stj2();
    test_saved_notes();
    test_stj_block_reads();
    test_coordinator();
    test_pgn_batches();
    test_review_menu();
    test_play_navigation();
    test_review_auto();
    test_review_goto();
#ifdef NETCHESSZX_NEXT
    test_goto_batches();
    net_uart_direct_idle_ticks = 90u;
    test_review_menu(); /* the live 60 Hz mode keeps the same three-second wait */
    test_play_navigation();
    test_review_auto();
#endif
    test_cache_offsets();
#ifdef NETCHESSZX_CLASSIC_BOOT
    test_ram_navigation();
    test_games(); /* captures/undo, castling, en passant, promotion, takebacks */
    test_errors();
    test_stj2();
    test_saved_notes();
    test_stj_block_reads();
    test_coordinator();
    test_panel();
    test_split_panel();
    test_info();
    test_info_elapsed();
    test_end_suffixes();
    test_notes();
    test_note_io();
    test_review_menu();
    test_play_navigation();
    test_review_goto();
    test_ram_prefix();
    test_ram_failures();
    CHECK(ram_reads != 0u && ram_writes != 0u);
#endif
    CHECK(source_writes == 0u);
    if (failures) { return 1; }
    printf("native study flow ok (workspace %lu/%u B)\n",
        (unsigned long)sizeof(workspace), (unsigned)SPECTRUM_STUDY_ARENA_SIZE);
    return 0;
}
