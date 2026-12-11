#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define NETCHESSZX_HOST_TEST

static char input_buffer[64], recall_buffer[128];
#define NETCHESSZX_SPECTRUM_LOWRAM_MAP_H
#define NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR ((uintptr_t)input_buffer)
#define NETCHESSZX_LOWRAM_LOCAL_INPUT_SIZE sizeof(input_buffer)
#define NETCHESSZX_LOWRAM_INPUT_HISTORY_ADDR ((uintptr_t)recall_buffer)
#define NETCHESSZX_LOWRAM_INPUT_HISTORY_SIZE sizeof(recall_buffer)
#define NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR 0u
#define NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_SIZE 8u
#include "editor_fixture.h"
#include "spectrum/overlay/input_edit_ovl.c"
#include "spectrum/ui/log_contract.h"

uint8_t spectrum_gui_about_visible_state;
uint8_t spectrum_board_view_flipped;
static char preview[64];
static char notice[NETCHESSZX_NOTICE_TEXT_SIZE];
static unsigned restored;
void spectrum_render_square(const char *spec)
{
    assert((uint8_t)spec[0] < 8u && (uint8_t)spec[1] < 8u);
    preview[(uint8_t)spec[0] * 8u + (uint8_t)spec[1]] = spec[2];
}
void spectrum_gui_redraw_square(uint8_t row, uint8_t col)
{
    assert(row < 8u && col < 8u);
    ++restored;
}
static char row[64];
void spectrum_render_input_cell(const char *spec)
{
    assert((uint8_t)spec[0] < sizeof row);
    row[(uint8_t)spec[0]] = spec[1];
}
/* Host model of the resident counter (asm/spectrum/editor_state.asm). */
void spectrum_editor_note_counter(void)
{
    uint8_t n;

    if (local_input_mode != SPECTRUM_EDITOR_NOTE) {
        return;
    }
    n = (uint8_t)(local_input_len - SPECTRUM_EDITOR_NOTE_PROMPT_LEN);
    row[SPECTRUM_EDITOR_NOTE_COUNTER_CELL] = n >= 10u ? (char)('0' + n / 10u) : ' ';
    row[SPECTRUM_EDITOR_NOTE_COUNTER_CELL + 1u] = (char)('0' + n % 10u);
    memcpy(row + SPECTRUM_EDITOR_NOTE_COUNTER_CELL + 2u, "/32", 3u);
}
void spectrum_render_input(const char *text) { (void)text; }
void spectrum_gui_set_input(const char *text) { assert(text[0] == '\0'); }
void spectrum_gui_notify_persistent(const char *text)
{
    assert(strlen(text) < sizeof notice);
    snprintf(notice, sizeof notice, "%s", text);
}

static void key(uint8_t value)
{
    uint8_t ctx[8] = {0};
    ctx[SPECTRUM_OVL_CTX_INPUT_KEY] = value;
    assert(input_edit_key_ovl(ctx));
}

static void begin(uint8_t mode)
{
    uint8_t ctx[8] = {0};
    ctx[SPECTRUM_OVL_CTX_INPUT_KEY] = mode;
    assert(input_edit_begin_empty_ovl(ctx));
}

static void counter(const char *text)
{
    assert(memcmp(row + SPECTRUM_EDITOR_NOTE_COUNTER_CELL, text, 5) == 0);
}

/* TAB > OFFER > NOTE: fixed prompt, 32 characters, live counter. */
static void check_note(void)
{
    uint8_t i;

    memset(row, 0, sizeof row);
    begin(SPECTRUM_EDITOR_NOTE);
    assert(local_input_mode == SPECTRUM_EDITOR_NOTE);
    assert(strcmp(local_input, "COMMENT: ") == 0);
    assert(local_input_len == 9u && local_input_cursor == 9u);
    counter(" 0/32");
    key(8u); key(KEY_LEFT); key(KEY_HOME);
    assert(strcmp(local_input, "COMMENT: ") == 0 && local_input_cursor == 9u);
    assert(input_history_count == 2u);
    key(KEY_UP); key(KEY_DOWN);
    assert(strcmp(local_input, "COMMENT: ") == 0 && local_input_len == 9u);
    for (i = 0; i < 9u; ++i) {
        key((uint8_t)('a' + i));
    }
    counter(" 9/32");
    for (i = 9; i < 40u; ++i) {
        key((uint8_t)('a' + i % 26u));
    }
    assert(local_input_len == 41u && local_input[40] == 'f');
    counter("32/32");
    key(KEY_HOME);
    assert(local_input_cursor == 9u);
    key(KEY_RIGHT); key(8u);
    assert(local_input_len == 40u && local_input_cursor == 9u);
    assert(memcmp(local_input, "COMMENT: b", 10) == 0);
    counter("31/32");
    key('z');
    assert(local_input_len == 41u && memcmp(local_input, "COMMENT: zb", 11) == 0);
    key('y');
    assert(local_input_len == 41u && local_input_cursor == 10u);
    assert(input_edit_render_ovl(0));
    counter("32/32");
    assert(input_edit_stop_clear_ovl(0) && !local_input_mode && !local_input_len);
}

static void check_promotion(void)
{
    uint8_t black, flipped, choice;
    for (black = 0; black < 2u; ++black) {
        for (flipped = 0; flipped < 2u; ++flipped) {
            uint8_t dest = (uint8_t)((black ? 7u : 0u) * 8u + 4u);
            uint8_t source = (uint8_t)((black ? 6u : 1u) * 8u + 3u);
            spectrum_board_view_flipped = flipped;
            if (flipped) { dest = (uint8_t)(63u - dest); source = (uint8_t)(63u - source); }
            memset(preview, '.', sizeof preview);
            preview[source] = black ? 'p' : 'P';
            strcpy(local_input, black ? "d2e1q" : "d7e8q");
            key(SPECTRUM_EDITOR_PROMOTION_BEGIN);
            assert(local_input_mode == SPECTRUM_EDITOR_PREVIEW);
            assert(strcmp(notice, "ARROWS: PIECE  ENTER: SELECT") == 0);
            assert(preview[source] == '.' && preview[dest] == (black ? 'q' : 'Q'));
            for (choice = 0; choice < 4u; ++choice) {
                char piece = "qrbn"[choice];
                assert(local_input[4] == piece && local_input[5] == '\0');
                assert(preview[dest] == (black ? piece : piece - ('a' - 'A')));
                key(KEY_RIGHT);
            }
            key(KEY_UP); assert(local_input[4] == 'n');
            key(KEY_DOWN); assert(local_input[4] == 'q');
            key(KEY_LEFT); assert(local_input[4] == 'n');
            key('x'); key(8u); key(KEY_HOME); key(32u);
            assert(local_input[4] == 'n' && local_input_len == 5u);
            restored = 0;
            assert(input_edit_stop_clear_ovl(0));
            assert(!local_input_mode && restored == 2u && !local_input[0]);
        }
    }
}

int main(void)
{
    begin(1u);
    assert(local_input_mode == 1u && !local_input_len);
    key('a'); key('c'); key(KEY_LEFT); key('b');
    assert(strcmp(local_input, "abc") == 0 && local_input_cursor == 2);
    key(8);
    assert(strcmp(local_input, "ac") == 0 && local_input_cursor == 1);
    key(KEY_HOME); key(8);
    assert(strcmp(local_input, "ac") == 0 && local_input_cursor == 0);
    key(KEY_END);
    assert(local_input_cursor == 2);
    strcpy(input_history_slot(0), "first");
    strcpy(input_history_slot(1), "second");
    input_history_count = 2;
    key(KEY_UP); assert(strcmp(local_input, "second") == 0);
    key(KEY_UP); key(KEY_UP); assert(strcmp(local_input, "first") == 0);
    key(KEY_DOWN); assert(strcmp(local_input, "second") == 0);
    key(KEY_DOWN); assert(local_input_len == 0);
    key('x');
    assert(input_edit_render_ovl(0) && strcmp(local_input, "x") == 0);
    assert(input_edit_stop_clear_ovl(0) && !local_input_mode && !local_input_len);
    assert(input_history_count == 2);
    check_promotion();
    check_note();
    puts("UX editing/recall/restore/cancel/note contracts passed");
    return 0;
}
