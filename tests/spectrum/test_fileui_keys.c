/* Resident FILEUI key dispatcher: the review browser erases through the
   same pick as the game browser, paging supports a 16-bit page number and a shrunken page keeps the cursor on a real
   row. The overlay is replaced by a counting stub. */
#include <stdint.h>
#include <stdio.h>

#define NETCHESSZX_HOST_TEST 1
#define NETCHESSZX_HOST_SESSION_TEST 1
volatile uint8_t netchesszx_host_overlay_context[32];
#include "spectrum/overlay/overlay.h"
#include "../../src/spectrum/fileui/fileui.c"

static unsigned renders, picks, favourites, failures;
static uint8_t page_count = 10u; /* entries the overlay lists on a page */
static uint16_t page_used = 1u;  /* review mode: entries after the page */
static uint8_t fail_action;
static uint8_t repair_needed, repair_ok;
static uint8_t pick_action = SPECTRUM_FILEUI_ACT_LOAD;
static uint8_t fail_exec;            /* el siguiente exec falla */
static uint16_t empty_page = 0xffffu;   /* página que el overlay pinta vacía */

#define CHECK(x) do { if (!(x)) { ++failures; \
    fprintf(stderr, "FAIL %d: %s\n", __LINE__, #x); } } while (0)

void spectrum_render_fileui_select(uint16_t slot_on) { (void)slot_on; }

uint8_t spectrum_saveload_run(uint8_t entry, const char *name, const char *buf)
{
    CHECK(entry == SPECTRUM_STORAGE_REPAIR);
    CHECK(name == 0 && buf == 0 && repair_needed);
    return repair_ok;
}

uint8_t netchesszx_setup_nav_key_alias(uint8_t key)
{
    return key == '5' || key == 'o' ? 0x83u : key == '6' || key == 'a' ? 0x82u :
           key == '7' || key == 'q' ? 0x81u : key == '8' || key == 'p' ? 0x84u : key;
}

uint8_t spectrum_overlay_exec_cached(uint8_t overlay, uint8_t entry)
{
    (void)overlay;
    if (fail_exec) { fail_exec = 0u; return 0u; }
    if (entry == SPECTRUM_OVL_FILEUI_RENDER) {
        ++renders;
        if (repair_needed && spectrum_overlay_context[SPECTRUM_OVL_CTX_FILEUI_KEY] !=
            SPECTRUM_OVL_FILEUI_RENDER_AFTER_REPAIR) {
            spectrum_overlay_context[SPECTRUM_OVL_CTX_FILEUI_ACTION] = SPECTRUM_OVL_FILEUI_ACT_REPAIR;
            return 1u;
        }
        spectrum_fileui_count =
            ((uint16_t)spectrum_overlay_context[SPECTRUM_OVL_CTX_FILEUI_PAGE] |
             ((uint16_t)spectrum_overlay_context[SPECTRUM_OVL_CTX_FILEUI_PAGE_HI] << 8)) == empty_page
                ? 0u : page_count;
        spectrum_fileui_used_mask = page_used;
    } else if (spectrum_overlay_context[SPECTRUM_OVL_CTX_FILEUI_KEY] == 'F') {
        ++favourites;
    } else {
        ++picks;
    }
    spectrum_overlay_context[SPECTRUM_OVL_CTX_FILEUI_ACTION] = fail_action ? 0xffu :
        spectrum_overlay_context[SPECTRUM_OVL_CTX_FILEUI_KEY] == 'F' ? 0u : pick_action;
    fail_action = 0u;
    return 1u;
}

static void test_review_erase(void)
{
    CHECK(spectrum_fileui_open_review());
    picks = 0u;
    /* Erase resolves the name through the same pick as ENTER. */
    CHECK(spectrum_fileui_send_key('E') == SPECTRUM_FILEUI_ACT_ERASE);
    CHECK(picks == 1u);
    CHECK(spectrum_fileui_send_key(13u) == SPECTRUM_FILEUI_ACT_LOAD);
    CHECK(picks == 2u);
}

static void test_review_favourite(void)
{
    CHECK(spectrum_fileui_open_review());
    favourites = 0u;
    CHECK(spectrum_fileui_send_key('F') == SPECTRUM_FILEUI_ACT_NONE);
    CHECK(favourites == 1u && fileui_sel == 0u && fileui_page == 0u);
    CHECK(spectrum_fileui_send_key('f') == SPECTRUM_FILEUI_ACT_NONE);
    CHECK(favourites == 2u);
    fail_action = 1u;
    CHECK(spectrum_fileui_send_key('F') == SPECTRUM_FILEUI_ACT_IO);
    fail_exec = 1u;
    CHECK(spectrum_fileui_send_key('F') == SPECTRUM_FILEUI_ACT_FAIL);
    page_count = 0u;
    CHECK(spectrum_fileui_open_review());
    CHECK(spectrum_fileui_send_key('F') == SPECTRUM_FILEUI_ACT_NONE);
    CHECK(favourites == 2u);
    page_count = 10u;
    CHECK(spectrum_fileui_open_render());
    CHECK(spectrum_fileui_send_key('F') == SPECTRUM_FILEUI_ACT_NONE);
    CHECK(favourites == 2u);
}

static void test_review_rerender_clamps(void)
{
    unsigned i;

    CHECK(spectrum_fileui_open_review());
    for (i = 0u; i < 9u; ++i) {
        (void)spectrum_fileui_send_key(FILEUI_KEY_DOWN);
    }
    CHECK(fileui_sel == 9u);
    /* The page lost entries (an erase): the cursor moves onto the last row. */
    page_count = 4u;
    CHECK(spectrum_fileui_rerender());
    CHECK(fileui_sel == 3u);
    page_count = 10u;
    /* The game browser keeps free slots selectable, so it never clamps. */
    page_count = 3u;
    CHECK(spectrum_fileui_open_render());
    for (i = 0u; i < 5u; ++i) {
        (void)spectrum_fileui_send_key(FILEUI_KEY_DOWN);
    }
    CHECK(spectrum_fileui_rerender());
    CHECK(fileui_sel == 5u);
    page_count = 10u;
}

static void test_game_erase(void)
{
    page_count = 3u;
    CHECK(spectrum_fileui_open_render());
    picks = 0u;
    CHECK(spectrum_fileui_send_key('E') == SPECTRUM_FILEUI_ACT_ERASE);
    CHECK(picks == 1u);
    page_count = 10u;
}

static void test_game_save_key(void)
{
    CHECK(spectrum_fileui_open_render());
    picks = 0u;
    CHECK(spectrum_fileui_send_key('s') == SPECTRUM_FILEUI_ACT_OVERWRITE);
    CHECK(spectrum_fileui_send_key('S') == SPECTRUM_FILEUI_ACT_OVERWRITE);
    CHECK(spectrum_fileui_send_key(13u) == SPECTRUM_FILEUI_ACT_LOAD);
    CHECK(spectrum_fileui_send_key(' ') == SPECTRUM_FILEUI_ACT_LOAD);
    CHECK(picks == 4u && fileui_sel == 0u);
    pick_action = SPECTRUM_FILEUI_ACT_SAVE;
    CHECK(spectrum_fileui_send_key('s') == SPECTRUM_FILEUI_ACT_SAVE);
    CHECK(spectrum_fileui_send_key(13u) == SPECTRUM_FILEUI_ACT_SAVE);
    /* A game with the computer: every save asks first, E still erases. */
    pick_action = SPECTRUM_FILEUI_ACT_OVERWRITE;
    CHECK(spectrum_fileui_send_key('s') == SPECTRUM_FILEUI_ACT_OVERWRITE);
    CHECK(spectrum_fileui_send_key(13u) == SPECTRUM_FILEUI_ACT_OVERWRITE);
    CHECK(spectrum_fileui_send_key('e') == SPECTRUM_FILEUI_ACT_ERASE);
    pick_action = SPECTRUM_FILEUI_ACT_LOAD;
    fail_exec = 1u;
    CHECK(spectrum_fileui_send_key('S') == SPECTRUM_FILEUI_ACT_FAIL);
    CHECK(spectrum_fileui_open_review());
    picks = 0u;
    CHECK(spectrum_fileui_send_key('s') == SPECTRUM_FILEUI_ACT_NONE);
    CHECK(spectrum_fileui_send_key('S') == SPECTRUM_FILEUI_ACT_NONE);
    CHECK(picks == 0u);
}

static void test_review_page_cap(void)
{
    unsigned i;

    CHECK(spectrum_fileui_open_review());
    renders = 0u;
    /* An endless directory: nine cursor moves, then one page turn. */
    for (i = 0u; i < 400u; ++i) {
        CHECK(spectrum_fileui_send_key(FILEUI_KEY_DOWN) ==
              SPECTRUM_FILEUI_ACT_NONE);
    }
    CHECK(fileui_page == 40u && fileui_sel == 0u);
    CHECK(renders == 40u);
    CHECK(spectrum_fileui_send_key(FILEUI_KEY_UP) == SPECTRUM_FILEUI_ACT_NONE);
    CHECK(fileui_page == 39u && fileui_sel == 9u);
    fileui_page = 255u;
    fileui_sel = 9u;
    CHECK(spectrum_fileui_send_key(FILEUI_KEY_DOWN) == SPECTRUM_FILEUI_ACT_NONE);
    CHECK(fileui_page == 256u && fileui_sel == 0u);
    CHECK(spectrum_overlay_context[SPECTRUM_OVL_CTX_FILEUI_PAGE] == 0u &&
          spectrum_overlay_context[SPECTRUM_OVL_CTX_FILEUI_PAGE_HI] == 1u);
    fileui_page = 0xffffu;
    fileui_sel = 9u;
    CHECK(spectrum_fileui_send_key(FILEUI_KEY_DOWN) == SPECTRUM_FILEUI_ACT_NONE);
    CHECK(fileui_page == 0xffffu && fileui_sel == 9u);
}

static void test_numeric_aliases(void)        /* U-07 */
{
    CHECK(spectrum_fileui_open_review());
    CHECK(spectrum_fileui_send_key('6') == SPECTRUM_FILEUI_ACT_NONE && fileui_sel == 1u);
    CHECK(spectrum_fileui_send_key('7') == SPECTRUM_FILEUI_ACT_NONE && fileui_sel == 0u);
    CHECK(spectrum_fileui_send_key('8') == SPECTRUM_FILEUI_ACT_NONE && fileui_sel == 0u);
    CHECK(spectrum_fileui_send_key('e') == SPECTRUM_FILEUI_ACT_ERASE);
}

static void test_overlay_failure_propagates(void)   /* U-06 */
{
    unsigned i;
    CHECK(spectrum_fileui_open_review());
    fail_exec = 1u;
    CHECK(spectrum_fileui_send_key(13u) == SPECTRUM_FILEUI_ACT_FAIL);
    fail_action = 1u;
    CHECK(spectrum_fileui_send_key(13u) == SPECTRUM_FILEUI_ACT_FAIL);
    fail_action = 1u;
    CHECK(!spectrum_fileui_rerender());
    for (i = 0u; i < 9u; ++i) { (void)spectrum_fileui_send_key(FILEUI_KEY_DOWN); }
    fail_exec = 1u;
    CHECK(spectrum_fileui_send_key(FILEUI_KEY_DOWN) == SPECTRUM_FILEUI_ACT_FAIL);
}

static void test_review_erase_empties_last_page(void)   /* S-06 */
{
    unsigned i;
    CHECK(spectrum_fileui_open_review());
    for (i = 0u; i < 10u; ++i) { (void)spectrum_fileui_send_key(FILEUI_KEY_DOWN); }
    CHECK(fileui_page == 1u && fileui_sel == 0u);
    empty_page = 1u;                  /* ERASE vació la página 1 */
    renders = 0u;
    CHECK(spectrum_fileui_rerender());
    CHECK(fileui_page == 0u && fileui_sel == 9u);
    CHECK(spectrum_fileui_count == 10u && renders == 2u);
    /* La única página vacía es la 0: se queda en -NONE-. */
    empty_page = 0u;
    CHECK(spectrum_fileui_rerender());
    CHECK(fileui_page == 0u && spectrum_fileui_count == 0u);
    empty_page = 0xffffu;
}

int main(void)
{
    repair_needed = 1u;
    CHECK(!spectrum_fileui_open_render());
    repair_ok = 1u;
    CHECK(spectrum_fileui_open_render() && renders == 3u);
    repair_needed = 0u;
    test_review_erase();
    test_review_favourite();
    test_review_rerender_clamps();
    test_game_erase();
    test_game_save_key();
    test_review_page_cap();
    test_numeric_aliases();
    test_overlay_failure_propagates();
    test_review_erase_empties_last_page();
    if (failures) { return 1; }
    printf("fileui keys ok\n");
    return 0;
}
