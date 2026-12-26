#define NETCHESSZX_HOST_TEST 1
#define NETCHESSZX_HOST_SESSION_TEST 1
#define NETCHESSZX_RECOVERY 1
#define __z88dk_fastcall

#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "spectrum/board/board.h"
#include "spectrum/overlay/overlay_context.h"
#include "spectrum/session/state.h"

volatile uint8_t netchesszx_host_overlay_context[SPECTRUM_OVERLAY_CONTEXT_SIZE];
/* The product encodes into the overlay-scratch record and stages the live
   position beside it; the host test owns both. */
static char test_record_snapshot[64];
#define RECOVERY_RECORD_SNAPSHOT test_record_snapshot
static spectrum_board_snapshot_t test_live;
#define RECOVERY_LIVE_SNAPSHOT (&test_live)
static char test_cells[64];
#define RECOVERY_BOARD_CELLS test_cells
uint8_t side_to_move;
uint8_t castle_rights;
int8_t ep_square;
/* STJ2 INFO: the result notice the app leaves at OVER. */
static const char *test_result_text;
#define RECOVERY_RESULT_TEXT test_result_text

#include "../../src/spectrum/overlay/restore_ovl.c"
#include "../../src/spectrum/overlay/recovery_ovl.c"
#include "../../src/spectrum/saveload/saveload.c"

netchesszx_session_state_t netchesszx_session_state;
static spectrum_time_view_t test_time;
static uint8_t test_flipped;
static uint8_t *test_ctx;
static uint8_t test_writes;
static char test_saved[NETCHESSZX_SAVE_WIRE_B64_SIZE];
static uint8_t test_overlay;
static uint8_t test_entry;

uint8_t netchesszx_host_color;
uint8_t netchesszx_session_role;
uint8_t netchesszx_local_color;
uint8_t spectrum_board_view_flipped;
static uint16_t test_write_source;
static uint8_t test_link;
uint8_t netchesszx_transport;
uint8_t spectrum_stj_info[NETCHESSZX_STJ_INFO_SIZE];
char netchesszx_player_name_line[NETCHESS_PROTO_NAME_LINE_SIZE] =
    "MNAME IGNACIO";
char netchesszx_peer_name[NETCHESS_PLAYER_NAME_SIZE] = "PEPE";
static uint16_t test_fat_date;
static uint16_t test_fat_time;
static int16_t test_day_delta;

uint16_t spectrum_net_runtime_fat_date(void)
{
    return test_fat_date;
}

uint16_t spectrum_net_runtime_fat_time(void)
{
    return test_fat_time;
}

int16_t spectrum_net_runtime_fat_day_delta(void)
{
    return test_day_delta;
}

static int fail(const char *message);

#define TEST_FAT_DATE(y, m, d) \
    ((uint16_t)((((y) - 1980u) << 9) | ((m) << 5) | (d)))

static uint16_t test_info_word(uint8_t at)
{
    return (uint16_t)(spectrum_stj_info[at] |
                      (spectrum_stj_info[at + 1u] << 8));
}

/* A SAVE's name stamp: YMDHmm from today's date and the clock. */
static int check_save_stamp(void)
{
    char stamp[7] = "";

    test_fat_date = TEST_FAT_DATE(2026u, 11u, 30u);
    test_fat_time = (uint16_t)((16u << 11) | (5u << 5));
    test_day_delta = 1;
    recovery_save_stamp(stamp);
    if (strcmp(stamp, "6C1G05") != 0) {
        return fail("a SAVE stamp is not YMDHmm");
    }
    test_fat_date = TEST_FAT_DATE(2052u, 1u, 1u);
    test_day_delta = 0;
    recovery_save_stamp(stamp);
    if (strcmp(stamp, "000000") != 0) {
        return fail("a year past 2051 is not stamped 000000");
    }
    test_fat_date = 0u;
    recovery_save_stamp(stamp);
    if (strcmp(stamp, "000000") != 0) {
        return fail("a SAVE without a clock is not stamped 000000");
    }
    return 0;
}

/* docs/save-format-stj2.md 3.3: an empty INFO (no LINK, no DATE) is filled once from
   the session; the result is added once at OVER. */
static int check_info_fill(uint8_t *ctx)
{
    static const uint8_t white_pepe[10] = {'P', 'E', 'P', 'E'};
    static const uint8_t black_ignacio[10] = {'I', 'G', 'N', 'A', 'C', 'I', 'O'};

    memset(spectrum_stj_info, 0, sizeof spectrum_stj_info);
    netchesszx_local_color = NETCHESSZX_COLOR_BLACK;
    netchesszx_transport = NETCHESSZX_TRANSPORT_DIRECT;
    netchesszx_session_state.game_over = 0u;
    test_fat_date = TEST_FAT_DATE(2026u, 11u, 30u);
    test_fat_time = (uint16_t)((16u << 11) | (5u << 5));
    test_day_delta = 1;
    test_result_text = 0;
    if (!recovery_capture_live_ovl(NETCHESSZX_SAVE_FLAG_ACTIVE, ctx) ||
        memcmp(spectrum_stj_info + NETCHESSZX_STJ_INFO_WHITE, white_pepe, 10u) ||
        memcmp(spectrum_stj_info + NETCHESSZX_STJ_INFO_BLACK, black_ignacio,
               10u) ||
        spectrum_stj_info[NETCHESSZX_STJ_INFO_LINK] != NETCHESSZX_STJ_LINK_DIRECT ||
        test_info_word(NETCHESSZX_STJ_INFO_DATE) !=
            TEST_FAT_DATE(2026u, 12u, 1u) ||
        test_info_word(NETCHESSZX_STJ_INFO_TIME) != test_fat_time ||
        spectrum_stj_info[NETCHESSZX_STJ_INFO_RESULT] != 0u) {
        return fail("an empty INFO is not filled by colour, link and date");
    }
    /* Filled once: a later checkpoint keeps the start values. */
    strcpy(netchesszx_peer_name, "OTRO");
    test_day_delta = 0;
    if (!recovery_capture_live_ovl(NETCHESSZX_SAVE_FLAG_ACTIVE, ctx) ||
        memcmp(spectrum_stj_info + NETCHESSZX_STJ_INFO_WHITE, white_pepe, 10u) ||
        test_info_word(NETCHESSZX_STJ_INFO_DATE) !=
            TEST_FAT_DATE(2026u, 12u, 1u)) {
        return fail("INFO changes after the first checkpoint");
    }
    /* SAVE clears the LINK of a CPU game; its date still marks the start. */
    spectrum_stj_info[NETCHESSZX_STJ_INFO_LINK] = 0u;
    test_fat_time = (uint16_t)((17u << 11) | (40u << 5));
    if (!recovery_capture_live_ovl(NETCHESSZX_SAVE_FLAG_ACTIVE, ctx) ||
        spectrum_stj_info[NETCHESSZX_STJ_INFO_LINK] != 0u ||
        memcmp(spectrum_stj_info + NETCHESSZX_STJ_INFO_WHITE, white_pepe, 10u) ||
        test_info_word(NETCHESSZX_STJ_INFO_TIME) !=
            ((16u << 11) | (5u << 5))) {
        return fail("a later SAVE moves the start of a CPU game");
    }
    /* Black (local) gives mate: 0-1 by checkmate. */
    netchesszx_session_state.game_over = 1u;
    test_result_text = "CHECKMATE: YOU WON";
    if (!recovery_capture_live_ovl(NETCHESSZX_SAVE_FLAG_GAME_OVER, ctx) ||
        spectrum_stj_info[NETCHESSZX_STJ_INFO_RESULT] !=
            NETCHESSZX_STJ_RESULT_BLACK ||
        spectrum_stj_info[NETCHESSZX_STJ_INFO_REASON] !=
            NETCHESSZX_STJ_REASON_CHECKMATE) {
        return fail("OVER does not record 0-1 by checkmate");
    }
    test_result_text = "DRAW AGREED";
    (void)recovery_capture_live_ovl(NETCHESSZX_SAVE_FLAG_GAME_OVER, ctx);
    if (spectrum_stj_info[NETCHESSZX_STJ_INFO_RESULT] !=
            NETCHESSZX_STJ_RESULT_BLACK) {
        return fail("a recorded result is overwritten");
    }
    spectrum_stj_info[NETCHESSZX_STJ_INFO_RESULT] = 0u;
    (void)recovery_capture_live_ovl(NETCHESSZX_SAVE_FLAG_GAME_OVER, ctx);
    if (spectrum_stj_info[NETCHESSZX_STJ_INFO_RESULT] !=
            NETCHESSZX_STJ_RESULT_DRAW ||
        spectrum_stj_info[NETCHESSZX_STJ_INFO_REASON] !=
            NETCHESSZX_STJ_REASON_DRAW_AGREED) {
        return fail("a draw by agreement is not 1/2-1/2");
    }
    spectrum_stj_info[NETCHESSZX_STJ_INFO_RESULT] = 0u;
    test_result_text = "RESIGNATION: YOU LOST";
    (void)recovery_capture_live_ovl(NETCHESSZX_SAVE_FLAG_GAME_OVER, ctx);
    if (spectrum_stj_info[NETCHESSZX_STJ_INFO_RESULT] !=
            NETCHESSZX_STJ_RESULT_WHITE ||
        spectrum_stj_info[NETCHESSZX_STJ_INFO_REASON] !=
            NETCHESSZX_STJ_REASON_RESIGNATION) {
        return fail("black resigning is not 1-0 by resignation");
    }
    spectrum_stj_info[NETCHESSZX_STJ_INFO_RESULT] = 0u;
    test_result_text = "STALEMATE: DRAW";
    (void)recovery_capture_live_ovl(NETCHESSZX_SAVE_FLAG_GAME_OVER, ctx);
    if (spectrum_stj_info[NETCHESSZX_STJ_INFO_RESULT] !=
            NETCHESSZX_STJ_RESULT_DRAW ||
        spectrum_stj_info[NETCHESSZX_STJ_INFO_REASON] !=
            NETCHESSZX_STJ_REASON_STALEMATE) {
        return fail("stalemate is not 1/2-1/2");
    }
    /* A loaded OVER game has no notice: nothing is invented. */
    spectrum_stj_info[NETCHESSZX_STJ_INFO_RESULT] = 0u;
    spectrum_stj_info[NETCHESSZX_STJ_INFO_REASON] = 0u;
    test_result_text = 0;
    (void)recovery_capture_live_ovl(NETCHESSZX_SAVE_FLAG_GAME_OVER, ctx);
    if (spectrum_stj_info[NETCHESSZX_STJ_INFO_RESULT] != 0u) {
        return fail("an OVER game without a notice gets a result");
    }
    /* No clock: date and time stay unknown; MQTT, white local. */
    memset(spectrum_stj_info, 0, sizeof spectrum_stj_info);
    netchesszx_session_state.game_over = 0u;
    netchesszx_local_color = NETCHESSZX_COLOR_WHITE;
    netchesszx_transport = NETCHESSZX_TRANSPORT_MQTT;
    test_fat_date = 0u;
    (void)recovery_capture_live_ovl(NETCHESSZX_SAVE_FLAG_ACTIVE, ctx);
    if (spectrum_stj_info[NETCHESSZX_STJ_INFO_LINK] != NETCHESSZX_STJ_LINK_MQTT ||
        spectrum_stj_info[NETCHESSZX_STJ_INFO_WHITE] != 'I' ||
        test_info_word(NETCHESSZX_STJ_INFO_DATE) != 0u ||
        test_info_word(NETCHESSZX_STJ_INFO_TIME) != 0u) {
        return fail("no clock or MQTT is not recorded as such");
    }
    /* Month and year roll in both directions. */
    memset(spectrum_stj_info, 0, sizeof spectrum_stj_info);
    test_fat_date = TEST_FAT_DATE(2026u, 1u, 1u);
    test_day_delta = -1;
    (void)recovery_capture_live_ovl(NETCHESSZX_SAVE_FLAG_ACTIVE, ctx);
    if (test_info_word(NETCHESSZX_STJ_INFO_DATE) !=
            TEST_FAT_DATE(2025u, 12u, 31u)) {
        return fail("a negative day delta does not roll back the year");
    }
    memset(spectrum_stj_info, 0, sizeof spectrum_stj_info);
    test_fat_date = TEST_FAT_DATE(2028u, 2u, 28u);
    test_day_delta = 2;
    (void)recovery_capture_live_ovl(NETCHESSZX_SAVE_FLAG_ACTIVE, ctx);
    if (test_info_word(NETCHESSZX_STJ_INFO_DATE) !=
            TEST_FAT_DATE(2028u, 3u, 1u)) {
        return fail("a leap February is not 29 days");
    }
    test_day_delta = 0;
    test_fat_date = 0u;
    netchesszx_session_state.game_over = 0u;
    return 0;
}

const spectrum_time_view_t *spectrum_time_snapshot(void)
{
    return &test_time;
}

uint8_t recovery_write_ovl_entry(void)
{
    /* The product context carries 16-bit Spectrum pointers. */
    test_write_source = (uint16_t)(
        (uint16_t)test_ctx[SPECTRUM_OVL_CTX_RECOVERY_BUF_LO] |
        ((uint16_t)test_ctx[SPECTRUM_OVL_CTX_RECOVERY_BUF_HI] << 8));
    test_link = test_ctx[SPECTRUM_OVL_CTX_RECOVERY_LINK];
    memcpy(test_saved, test_record_snapshot, sizeof test_saved);
    test_ctx[SPECTRUM_OVL_CTX_RECOVERY_RESULT] = 0u;
    ++test_writes;
    return 1u;
}

uint8_t spectrum_overlay_exec_cached(uint8_t overlay, uint8_t entry)
{
    test_overlay = overlay;
    test_entry = entry;
    netchesszx_host_overlay_context[SPECTRUM_OVL_CTX_SAVELOAD_RESULT] = 0u;
    return 1u;
}

static int fail(const char *message)
{
    fprintf(stderr, "FAIL: %s\n", message);
    return 1;
}

int main(void)
{
    static const char cells[] =
        "rnbqkbnrpppppppp................................PPPPPPPPRNBQKBNR";
    spectrum_board_snapshot_t source;
    spectrum_board_snapshot_t decoded;
    netchesszx_save_meta_t meta;
    uint8_t ctx[SPECTRUM_OVERLAY_CONTEXT_SIZE] = { 0 };
    uint8_t cache[NETCHESSZX_SAVE_WIRE_B64_SIZE];
    uint8_t before[NETCHESSZX_SAVE_WIRE_B64_SIZE];

    memcpy(source.cells, cells, sizeof source.cells);
    source.side = 1u;
    source.castle = 15u;
    source.ep = -1;
    netchesszx_session_state.game_ply = 17u;
    netchesszx_host_color = NETCHESSZX_SAVE_HOST_BLACK;
    netchesszx_session_role = NETCHESSZX_SESSION_ROLE_HOST;
    netchesszx_local_color = NETCHESSZX_COLOR_BLACK;
    test_flipped = 1u;
    spectrum_board_view_flipped = test_flipped;
    test_time.game_timers[0] = 1u;
    test_time.game_timers[1] = 2u;
    test_time.game_timers[2] = 3u;
    test_time.game_timers[3] = 4u;
    test_time.game_timers[4] = 5u;
    test_time.game_timers[5] = 6u;
    memset(cache, 0xa5, sizeof cache);
    memcpy(before, cache, sizeof before);
    ctx[SPECTRUM_OVL_CTX_RECOVERY_FLAGS] =
        NETCHESSZX_SAVE_FLAG_ACTIVE | NETCHESSZX_SAVE_FLAG_CHECK;
    test_ctx = ctx;
    /* The live position: CAPTURE reads it, never a caller's snapshot. */
    memcpy(test_cells, source.cells, sizeof test_cells);
    side_to_move = source.side;
    castle_rights = source.castle;
    ep_square = source.ep;

    if (!recovery_capture_live_ovl(ctx[SPECTRUM_OVL_CTX_RECOVERY_FLAGS],
                                   ctx) || test_writes != 1u ||
        ctx[SPECTRUM_OVL_CTX_RECOVERY_RESULT] != 0u) {
        return fail("capture does not dispatch one successful WRITE");
    }
    if (!spectrum_restore_decode(test_saved, &decoded, &meta)) {
        return fail("captured payload does not decode");
    }
    if (memcmp(&decoded, &source, sizeof source) != 0 || meta.ply != 17u ||
        meta.flags != ctx[SPECTRUM_OVL_CTX_RECOVERY_FLAGS] ||
        meta.host_color != NETCHESSZX_SAVE_HOST_BLACK ||
        meta.view_flags != NETCHESSZX_SAVE_VIEW_FLIPPED ||
        memcmp(meta.timers, test_time.game_timers, sizeof meta.timers) != 0) {
        return fail("capture omits board or resident metadata");
    }
    if (test_write_source != (uint16_t)(uintptr_t)test_record_snapshot) {
        return fail("capture does not encode in place in the record");
    }
    if (test_link != SPECTRUM_RECOVERY_LINK_PLAYED) {
        return fail("capture does not flag a played checkpoint");
    }
    if (memcmp(cache, before, sizeof cache) != 0) {
        return fail("capture changes the pending RESTORE cache");
    }
    /* A move on the board is what the next capture records. */
    test_cells[52] = '.';
    test_cells[36] = 'P';
    if (!recovery_capture_live_ovl(ctx[SPECTRUM_OVL_CTX_RECOVERY_FLAGS],
                                   ctx) ||
        !spectrum_restore_decode(test_saved, &decoded, &meta) ||
        memcmp(decoded.cells, test_cells, sizeof decoded.cells) != 0) {
        return fail("capture does not follow the live board");
    }
    memcpy(test_cells, source.cells, sizeof test_cells);
    if (!spectrum_saveload_erase("MANUAL.NCZS") ||
        test_overlay != SPECTRUM_OVL_JOURNAL ||
        test_entry != SPECTRUM_OVL_JOURNAL_ERASE) {
        return fail("erase routes to JOURNAL despite sharing entry 2");
    }
    if (!spectrum_recovery_capture(ctx[SPECTRUM_OVL_CTX_RECOVERY_FLAGS],
                                   test_saved) ||
        test_overlay != SPECTRUM_OVL_RECOVERY ||
        test_entry != SPECTRUM_RECOVERY_CAPTURE) {
        return fail("manual encode routes to RECOVERY CAPTURE");
    }
    if (!spectrum_recovery_read(0) ||
        test_overlay != SPECTRUM_OVL_CONTROL ||
        test_entry != SPECTRUM_OVL_CONTROL_RECOVERY_RESUME) {
        return fail("resume probe routes to CONTROL RESUME");
    }
    netchesszx_session_state.game_ply = 0u;
    netchesszx_session_role = NETCHESSZX_SESSION_ROLE_JOIN;
    netchesszx_local_color = NETCHESSZX_COLOR_WHITE;
    test_writes = 0u;
    if (!recovery_capture_live_ovl(ctx[SPECTRUM_OVL_CTX_RECOVERY_FLAGS],
                                   ctx) || test_writes != 1u ||
        test_link != 0u) {
        return fail("ply-zero checkpoint is flagged as played");
    }
    netchesszx_session_state.game_ply = 17u;
    if (!recovery_capture_live_ovl(NETCHESSZX_SAVE_FLAG_GAME_OVER, ctx) ||
        test_link != 0u) {
        return fail("finished game is flagged as resumable");
    }

    /* RETIRE writes a live game as the newest OVER checkpoint of the exact
       position, into the record even if a caller left an output pointer.
       Outside a live game only the host writes one: its N to the resume
       offer, or a chosen exit before START, declines the offered game. */
    test_writes = 0u;
    netchesszx_session_state.game_status_active = 0u;
    netchesszx_session_state.game_over = 0u;
    netchesszx_session_role = NETCHESSZX_SESSION_ROLE_JOIN;
    if (!recovery_retire_ovl(ctx) || test_writes != 0u) {
        return fail("guest retire outside a live game writes a checkpoint");
    }
    netchesszx_session_role = NETCHESSZX_SESSION_ROLE_HOST;
    test_link = 0xffu;
    if (!recovery_retire_ovl(ctx) || test_writes != 1u || test_link != 0u) {
        return fail("host retire before a game does not decline the offer");
    }
    test_writes = 0u;
    netchesszx_session_state.game_status_active = 1u;
    netchesszx_session_state.game_over = 1u;
    if (!recovery_retire_ovl(ctx) || test_writes != 0u) {
        return fail("retire rewrites a finished game");
    }
    netchesszx_session_state.game_over = 0u;
    test_link = 0xffu;
    ctx[SPECTRUM_OVL_CTX_RECOVERY_OUT_LO] = 0x34u;
    ctx[SPECTRUM_OVL_CTX_RECOVERY_OUT_HI] = 0x12u;
    if (!recovery_retire_ovl(ctx) || test_writes != 1u || test_link != 0u ||
        test_write_source != (uint16_t)(uintptr_t)test_record_snapshot) {
        return fail("retire does not write one unoffered record");
    }
    if (!spectrum_restore_decode(test_saved, &decoded, &meta) ||
        memcmp(&decoded, &source, sizeof source) != 0 || meta.ply != 17u ||
        meta.flags != (NETCHESSZX_SAVE_FLAG_ACTIVE |
                       NETCHESSZX_SAVE_FLAG_GAME_OVER)) {
        return fail("retire does not keep the exact position marked OVER");
    }
    spectrum_recovery_retire();
    if (test_overlay != SPECTRUM_OVL_RECOVERY ||
        test_entry != SPECTRUM_OVL_RECOVERY_RETIRE) {
        return fail("retire routes to RECOVERY RETIRE");
    }
    if (check_save_stamp() || check_info_fill(ctx)) {
        return 1;
    }
    puts("Recovery CAPTURE codec/context vector and STJ2 INFO ok");
    return 0;
}
