#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define NETCHESSZX_HOST_TEST 1
#define NETCHESSZX_CONFIG_PACK_APPLY_TEST 1
#define __z88dk_fastcall

#include "../../src/spectrum/config/app_config_format.h"

uint8_t esx_handle;
uint16_t esx_buf;
uint16_t esx_count;
uint16_t esx_result;
uint8_t setup_config_record[NETCHESSZX_APP_CONFIG_READ_SIZE];
#ifdef NETCHESSZX_BOARD_3D
uint8_t spectrum_next_3d_start_view;
#endif
static uint8_t mock_create_ok;
static uint8_t mock_close_result;
static uint8_t mock_write_ok;

typedef struct {
    uint8_t present;
    uint16_t size;
    uint8_t data[NETCHESSZX_APP_CONFIG_READ_SIZE];
} mock_config_file_t;

static mock_config_file_t mock_primary;
static mock_config_file_t mock_alt;
static mock_config_file_t mock_legacy;
static mock_config_file_t *mock_read_file;
static mock_config_file_t *mock_write_file;
static mock_config_file_t *mock_unlink_fail_file;
static mock_config_file_t *mock_read_fail_file;
static uint8_t mock_alt_open_count;
static uint8_t mock_open_error = 5u;

static mock_config_file_t *mock_file_for_path(const char *path)
{
    if (strstr(path, "/CONFIG/") != NULL) {
        return &mock_legacy;
    }
    if (strstr(path, ".CF2") != NULL) {
        return &mock_alt;
    }
    return &mock_primary;
}

uint8_t esx_fopen(const char *path)
{
    mock_read_file = mock_file_for_path(path);
    if (mock_read_file == &mock_alt) {
        ++mock_alt_open_count;
    }
    esx_handle = mock_read_file->present;
    return esx_handle ? 0u : mock_open_error;
}

void esx_fcreate(const char *path)
{
    (void)path;
    esx_handle = mock_create_ok;
}

void esx_fcreate_new(const char *path)
{
    mock_write_file = mock_file_for_path(path);
    if (!mock_create_ok || mock_write_file->present) {
        esx_handle = 0u;
        return;
    }
    mock_write_file->present = 1u;
    mock_write_file->size = 0u;
    esx_handle = 1u;
}

void esx_funlink(const char *path)
{
    mock_config_file_t *file = mock_file_for_path(path);

    if (file == mock_unlink_fail_file) {
        mock_unlink_fail_file = NULL;
        esx_result = 0u;
        return;
    }
    esx_result = file->present;
    file->present = 0u;
    file->size = 0u;
}

uint8_t config_read_close(void)
{
    uint16_t count;

    if (esx_handle == 0u || mock_read_file == NULL ||
        mock_read_file == mock_read_fail_file) {
        esx_result = 0u;
        return 1u;
    }
    count = mock_read_file->size;
    if (count > esx_count) {
        count = esx_count;
    }
    memcpy(setup_config_record, mock_read_file->data, count);
    esx_result = count;
    return mock_close_result;
}

void esx_fwrite(void)
{
    esx_result = mock_write_ok ? esx_count : 0u;
    if (mock_write_file != NULL && mock_write_ok) {
        mock_write_file->size = esx_count;
        memcpy(mock_write_file->data, setup_config_record, esx_count);
    }
}

uint8_t esx_fclose(void)
{
    return mock_close_result;
}

#include "../../src/spectrum/overlay/config_ovl.c"

/* CONFIG packs and applies its one record; these work on a copy. */
static void pack_record(uint8_t *record)
{
    config_pack();
    memcpy(record, setup_config_record, NETCHESSZX_APP_CONFIG_READ_SIZE);
}

static void apply_record(const uint8_t *record)
{
    memmove(setup_config_record, record, NETCHESSZX_APP_CONFIG_READ_SIZE);
    config_apply();
}

static int failures;

#define CHECK(expr) do { \
    if (!(expr)) { \
        fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #expr); \
        ++failures; \
    } \
} while (0)

static void mock_config_files_reset(void)
{
    memset(&mock_primary, 0, sizeof(mock_primary));
    memset(&mock_alt, 0, sizeof(mock_alt));
    memset(&mock_legacy, 0, sizeof(mock_legacy));
    mock_read_file = NULL;
    mock_write_file = NULL;
    mock_unlink_fail_file = NULL;
    mock_read_fail_file = NULL;
    mock_alt_open_count = 0u;
    mock_close_result = 0u;
    mock_open_error = 5u;
}

static void mock_config_file_set(mock_config_file_t *file,
                                 const uint8_t *record)
{
    file->present = 1u;
    file->size = NETCHESSZX_APP_CONFIG_FILE_SIZE;
    memcpy(file->data, record, NETCHESSZX_APP_CONFIG_FILE_SIZE);
}

static void config_runtime_sentinel(void)
{
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 NETCHESSZX_COLOR_BLACK);
    netchesszx_notation = NETCHESSZX_NOTATION_SAN;
    netchesszx_movement_hints = 1u;
    netchesszx_piece_set_index = 2u;
    netchesszx_board_theme_index = 4u;
    netchesszx_timezone = 7;
    netchesszx_timezone_last = 7;
    netchesszx_direct_port = 1234u;
    strcpy(netchesszx_mqtt_code, "NC1234");
    strcpy(netchesszx_direct_host, "10.0.0.1");
    strcpy(netchesszx_player_name, "SENTINEL");
}

static void test_config_player_name(const uint8_t *valid_record)
{
    uint8_t ctx[SPECTRUM_OVERLAY_CONTEXT_SIZE] = {0u};

    CHECK(strcmp((const char *)valid_record + NETCHESSZX_APP_CONFIG_NAME_OFF,
                 "IGNACIO") == 0);

    /* 1.3 file: record plus the name tail. */
    mock_config_files_reset();
    mock_config_file_set(&mock_primary, valid_record);
    CHECK(mock_primary.size == NETCHESSZX_APP_CONFIG_FILE_SIZE);
    config_runtime_sentinel();
    CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_SAVED);
    CHECK(strcmp(netchesszx_player_name, "IGNACIO") == 0);
    CHECK(strncmp(netchesszx_player_name_line, NETCHESS_PROTO_NAME_PREFIX,
                  NETCHESS_PROTO_NAME_PREFIX_LEN) == 0);

    /* 1.2 file: the bare 46-byte record loads with no name. */
    mock_config_files_reset();
    mock_config_file_set(&mock_primary, valid_record);
    mock_primary.size = NETCHESSZX_APP_CONFIG_SIZE;
    config_runtime_sentinel();
    CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_SAVED);
    CHECK(netchesszx_player_name[0] == '\0');
    CHECK(netchesszx_direct_port == 65535u);
    CHECK(strcmp(netchesszx_direct_host, "255.255.255.255") == 0);

    /* Any other length is invalid. */
    mock_config_files_reset();
    mock_config_file_set(&mock_primary, valid_record);
    mock_primary.size = NETCHESSZX_APP_CONFIG_SIZE + 1u;
    config_runtime_sentinel();
    CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_INVALID);
    /* The tail sits outside the record CRC and is copied raw, terminator
       byte included, so TIME_CONFIG init (time_config_vector.asm) can drop a
       name that lost its NUL instead of CONFIG truncating it. */
    mock_config_files_reset();
    mock_config_file_set(&mock_primary, valid_record);
    memset(mock_primary.data + NETCHESSZX_APP_CONFIG_NAME_OFF, 'Z',
           NETCHESS_PLAYER_NAME_SIZE);
    config_runtime_sentinel();
    CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_SAVED);
    CHECK(memcmp(netchesszx_player_name, "ZZZZZZZZZZZ",
                 NETCHESS_PLAYER_NAME_SIZE) == 0);
    /* A full-length name keeps its terminator in the last byte. */
    mock_config_files_reset();
    mock_config_file_set(&mock_primary, valid_record);
    memset(mock_primary.data + NETCHESSZX_APP_CONFIG_NAME_OFF, 'Z',
           NETCHESS_PLAYER_NAME_MAX);
    mock_primary.data[NETCHESSZX_APP_CONFIG_NAME_OFF +
                      NETCHESS_PLAYER_NAME_MAX] = '\0';
    config_runtime_sentinel();
    CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_SAVED);
    CHECK(strcmp(netchesszx_player_name, "ZZZZZZZZZZ") == 0);
}

static void check_game_setup_unchanged(void)
{
    CHECK(netchesszx_host_color == NETCHESSZX_COLOR_BLACK);
    CHECK(netchesszx_notation == NETCHESSZX_NOTATION_SAN);
    CHECK(netchesszx_movement_hints == 1u);
    CHECK(netchesszx_piece_set_index == 2u);
    CHECK(netchesszx_board_theme_index == 4u);
}

static void test_config_load_paths(const uint8_t *valid_record)
{
    uint8_t ctx[SPECTRUM_OVERLAY_CONTEXT_SIZE] = {0u};

    mock_config_files_reset();
    mock_create_ok = 0u;
    mock_config_file_set(&mock_primary, valid_record);
    mock_read_fail_file = &mock_primary;
    CHECK(config_save_record() == SPECTRUM_OVL_SAVELOAD_ERR_IO);
    CHECK(mock_write_file == NULL && mock_primary.present && !mock_alt.present);
    CHECK(mock_primary.size == NETCHESSZX_APP_CONFIG_FILE_SIZE);
    CHECK(memcmp(mock_primary.data, valid_record, mock_primary.size) == 0);
    CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_IO);

    mock_config_files_reset();
    config_runtime_sentinel();
    CHECK(config_load_ovl(ctx) == 0u);
    CHECK(ctx[SPECTRUM_OVL_CTX_SAVELOAD_RESULT] ==
          SPECTRUM_OVL_SAVELOAD_ERR_OPEN);
    CHECK(netchesszx_session_role == NETCHESSZX_SESSION_ROLE_HOST);
    CHECK(netchesszx_transport == NETCHESSZX_TRANSPORT_MQTT);
    CHECK(netchesszx_timezone == NETCHESSZX_TIME_RTC);
    CHECK(netchesszx_direct_port == NETCHESSZX_PORT);
    check_game_setup_unchanged();

    mock_config_files_reset();
    mock_open_error = 6u;
    config_runtime_sentinel();
    CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_IO);
    CHECK(ctx[SPECTRUM_OVL_CTX_SAVELOAD_RESULT] ==
          SPECTRUM_OVL_SAVELOAD_ERR_IO);
    CHECK(netchesszx_timezone == NETCHESSZX_TIME_RTC);
    check_game_setup_unchanged();

    mock_config_files_reset();
    mock_config_file_set(&mock_primary, valid_record);
    mock_primary.data[NETCHESSZX_APP_CONFIG_CRC_OFF] ^= 0x80u;
    config_runtime_sentinel();
    CHECK(config_load_ovl(ctx) == 4u);
    CHECK(ctx[SPECTRUM_OVL_CTX_SAVELOAD_RESULT] ==
          SPECTRUM_OVL_SAVELOAD_ERR_DATA);
    CHECK(netchesszx_timezone == NETCHESSZX_TIME_RTC);
    CHECK(netchesszx_session_role == NETCHESSZX_SESSION_ROLE_HOST);
    check_game_setup_unchanged();

    mock_config_files_reset();
    mock_config_file_set(&mock_primary, valid_record);
    mock_primary.size = NETCHESSZX_APP_CONFIG_SIZE - 1u;
    config_runtime_sentinel();
    CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_INVALID);
    CHECK(netchesszx_timezone == NETCHESSZX_TIME_RTC);
    check_game_setup_unchanged();

    mock_config_files_reset();
    mock_config_file_set(&mock_primary, valid_record);
    mock_primary.size = NETCHESSZX_APP_CONFIG_READ_SIZE;
    config_runtime_sentinel();
    CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_INVALID);
    CHECK(netchesszx_timezone == NETCHESSZX_TIME_RTC);
    check_game_setup_unchanged();

    mock_config_files_reset();
    mock_config_file_set(&mock_primary, valid_record);
    mock_primary.data[NETCHESSZX_APP_CONFIG_CRC_OFF] ^= 0x80u;
    mock_config_file_set(&mock_alt, valid_record);
    config_runtime_sentinel();
    CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_SAVED);
    CHECK(ctx[SPECTRUM_OVL_CTX_SAVELOAD_RESULT] ==
          SPECTRUM_OVL_SAVELOAD_OK);
    CHECK(mock_alt_open_count == 1u);
    CHECK(netchesszx_session_role == NETCHESSZX_SESSION_ROLE_JOIN);
    CHECK(netchesszx_transport == NETCHESSZX_TRANSPORT_DIRECT);
    CHECK(netchesszx_timezone == -11);
    CHECK(netchesszx_timezone_last == -11);
    CHECK(netchesszx_direct_port == 65535u);
    CHECK(strcmp(netchesszx_direct_host, "255.255.255.255") == 0);
    check_game_setup_unchanged();

    mock_config_files_reset();
    mock_config_file_set(&mock_primary, valid_record);
    config_runtime_sentinel();
    CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_SAVED);
    CHECK(mock_alt_open_count == 0u);
    check_game_setup_unchanged();
}

static void test_config_review(const uint8_t *valid_record)
{
    uint8_t record[NETCHESSZX_APP_CONFIG_READ_SIZE];
    uint8_t ctx[SPECTRUM_OVERLAY_CONTEXT_SIZE] = {0u};
    uint8_t flags;
    uint8_t every;
    uint8_t source;

    for (flags = 0u; flags < 0x80u; ++flags) {
        if ((flags & 8u) || (flags & NETCHESSZX_REVIEW_LIST_MASK) == 3u) {
            continue;
        }
        for (every = 1u; every <= 99u; ++every) {
            apply_record(valid_record);
            netchesszx_review_flags = flags;
            netchesszx_review_every_x = every ^ NETCHESSZX_REVIEW_EVERY_BIAS;
            pack_record(record);
            CHECK(netchesszx_app_config_validate(record));
            netchesszx_review_flags = netchesszx_review_every_x = 0u;
            apply_record(record);
            CHECK(netchesszx_review_flags == flags);
            CHECK(netchesszx_review_every() == every);
        }
    }
    /* Untagged 46/57-byte records retain the original REVIEW defaults. */
    memcpy(record, valid_record, sizeof(record));
    record[NETCHESSZX_APP_CONFIG_REVIEW_OFF] = 0u;
    record[NETCHESSZX_APP_CONFIG_EVERY_OFF] = 0u;
    record[NETCHESSZX_APP_CONFIG_CRC_OFF] = netchesszx_app_config_crc8(record);
    apply_record(record);
    CHECK(netchesszx_review_flags == 0u && netchesszx_review_every() == 3u);

    /* Incomplete JOIN cannot prevent saving REVIEW. Retain the validated
       connection from either current slot or the legacy path; otherwise use
       valid defaults, while the unfinished live connection stays untouched. */
    for (source = 0u; source < 4u; ++source) {
        mock_config_files_reset();
        if (source == 1u) mock_config_file_set(&mock_primary, valid_record);
        if (source == 2u) mock_config_file_set(&mock_alt, valid_record);
        if (source == 3u) mock_config_file_set(&mock_legacy, valid_record);
        apply_record(valid_record);
        netchesszx_direct_host[0] = '\0';
        netchesszx_direct_port = 0u;
        netchesszx_review_flags = 0x75u;
        netchesszx_review_every_x = 99u ^ NETCHESSZX_REVIEW_EVERY_BIAS;
        mock_create_ok = mock_write_ok = 1u;
        CHECK(config_save_ovl(ctx) == 1u);
        CHECK(netchesszx_session_role == NETCHESSZX_SESSION_ROLE_JOIN);
        CHECK(netchesszx_direct_host[0] == '\0' && netchesszx_direct_port == 0u);
        CHECK(netchesszx_review_flags == 0x75u && netchesszx_review_every() == 99u);
        netchesszx_review_flags = netchesszx_review_every_x = 0u;
        CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_SAVED);
        CHECK(netchesszx_review_flags == 0x75u && netchesszx_review_every() == 99u);
        CHECK(netchesszx_direct_port == (source ? 65535u : NETCHESSZX_PORT));
        CHECK(netchesszx_session_role == (source ? NETCHESSZX_SESSION_ROLE_JOIN
                                               : NETCHESSZX_SESSION_ROLE_HOST));
        CHECK(netchesszx_transport == (source ? NETCHESSZX_TRANSPORT_DIRECT
                                            : NETCHESSZX_TRANSPORT_MQTT));
        if (!source) {
            CHECK(strcmp(netchesszx_mqtt_code, NETCHESSZX_MQTT_CODE) == 0);
        }
    }
    mock_config_files_reset();
    mock_config_file_set(&mock_primary, valid_record);
    apply_record(valid_record);
    netchesszx_review_flags = NETCHESSZX_REVIEW_SETUP;
    netchesszx_direct_host[0] = '\0';
    mock_write_ok = 0u;
    CHECK(config_save_ovl(ctx) == 0u);
    CHECK(ctx[SPECTRUM_OVL_CTX_SAVELOAD_RESULT] == SPECTRUM_OVL_SAVELOAD_ERR_IO);
    CHECK(mock_primary.present && !mock_alt.present);
    apply_record(valid_record);
}

/* GAME: CPU, its COLOR and LEVEL come back as saved, also over a connection
   that SAVE could not store; the network game keeps its role and COLOR. */
static void test_config_cpu(const uint8_t *valid_record)
{
    uint8_t ctx[SPECTRUM_OVERLAY_CONTEXT_SIZE] = {0u};
    uint8_t color;
    uint8_t incomplete;

    for (color = 0u; color < 2u; ++color) {
        for (incomplete = 0u; incomplete < 2u; ++incomplete) {
            mock_config_files_reset();
            mock_config_file_set(&mock_primary, valid_record);
            apply_record(valid_record);
            if (incomplete) {
                netchesszx_direct_host[0] = '\0';
            }
            netchesszx_review_flags = NETCHESSZX_REVIEW_CPU;
            netchesszx_local_color = color;
            netchesszx_cpu_level = 17u;
            netchesszx_board_theme_index = 3u;
            mock_create_ok = mock_write_ok = 1u;
            CHECK(config_save_ovl(ctx) == 1u);
            netchesszx_local_color = color ^ 1u;
            netchesszx_cpu_level = netchesszx_board_theme_index = 0u;
            CHECK(config_load_ovl(ctx) == (SPECTRUM_CONFIG_STATE_SAVED | 8u));
            CHECK(netchesszx_local_color == color);
            CHECK(netchesszx_cpu_level == 17u);
            CHECK(netchesszx_board_theme_index == 3u);
            CHECK(netchesszx_review_flags == 0u);
            CHECK(netchesszx_session_role == NETCHESSZX_SESSION_ROLE_JOIN);
            CHECK(netchesszx_host_color == NETCHESSZX_COLOR_BLACK);
            CHECK(strcmp(netchesszx_direct_host, "255.255.255.255") == 0);
            /* A later network SAVE opens as the network game. */
            CHECK(config_save_ovl(ctx) == 1u);
            CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_SAVED);
            CHECK(netchesszx_cpu_level == 17u);
        }
    }
    apply_record(valid_record);
}

int main(void)
{
    uint8_t record[NETCHESSZX_APP_CONFIG_READ_SIZE];
    uint8_t valid_record[NETCHESSZX_APP_CONFIG_READ_SIZE];

    strcpy(netchesszx_mqtt_code, "OTHER");
#ifdef NETCHESSZX_BOARD_3D
    spectrum_next_3d_start_view = 1u;
#endif
    CHECK(config_defaults_ovl(NULL) == 1u);
#ifdef NETCHESSZX_BOARD_3D
    CHECK(spectrum_next_3d_start_view == 0u);
#endif
    CHECK(strcmp(netchesszx_mqtt_code, NETCHESSZX_MQTT_CODE) == 0);

    config_runtime_sentinel();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_JOIN,
                                 NETCHESSZX_TRANSPORT_DIRECT,
                                 NETCHESSZX_COLOR_BLACK);
    netchesszx_timezone = -11;
    netchesszx_timezone_last = -11;
    netchesszx_direct_port = 65535u;
    strcpy(netchesszx_mqtt_code, "NC1234");
    strcpy(netchesszx_direct_host, "255.255.255.255");
    strcpy(netchesszx_player_name, "IGNACIO");

    pack_record(record);
    CHECK(netchesszx_app_config_validate(record));
    memcpy(valid_record, record, sizeof(valid_record));
    CHECK(record[NETCHESSZX_APP_CONFIG_FILE_SIZE] == 0u);
    CHECK((record[NETCHESSZX_APP_CONFIG_FLAGS_OFF] &
           NETCHESSZX_APP_CONFIG_FLAG_ROLE) != 0u);
    CHECK((record[NETCHESSZX_APP_CONFIG_FLAGS_OFF] &
           NETCHESSZX_APP_CONFIG_FLAG_TRANSPORT) == 0u);
    CHECK((int8_t)record[NETCHESSZX_APP_CONFIG_TZ_OFF] == -11);

    config_runtime_sentinel();
    apply_record(record);
    CHECK(netchesszx_session_role == NETCHESSZX_SESSION_ROLE_JOIN);
    CHECK(netchesszx_transport == NETCHESSZX_TRANSPORT_DIRECT);
    CHECK(netchesszx_timezone == -11);
    CHECK(netchesszx_timezone_last == -11);
    CHECK(netchesszx_direct_port == 65535u);
    CHECK(strcmp(netchesszx_mqtt_code, "NC1234") == 0);
    CHECK(strcmp(netchesszx_direct_host, "255.255.255.255") == 0);
    check_game_setup_unchanged();

    /* SOUND OFF round-trips through the padding byte before REVIEW, keeps
       the room code, and a record from older firmware (0 there) is ON. */
    netchesszx_audio_mute = 1u;
    pack_record(record);
    CHECK(netchesszx_app_config_validate(record));
    CHECK(record[NETCHESSZX_APP_CONFIG_AUDIO_OFF] == 1u);
    netchesszx_audio_mute = 0u;
    apply_record(record);
    CHECK(netchesszx_audio_mute == 1u);
    CHECK(strcmp(netchesszx_mqtt_code, "NC1234") == 0);
    CHECK(valid_record[NETCHESSZX_APP_CONFIG_AUDIO_OFF] == 0u);
    apply_record(valid_record);
    CHECK(netchesszx_audio_mute == 0u);
    netchesszx_audio_mute = 1u;
    CHECK(config_defaults_ovl(NULL) == 1u);
    CHECK(netchesszx_audio_mute == 0u);
    apply_record(valid_record);

    /* GAME: CPU's LEVEL + THINK OFF offset round-trip too: 0 in an older record
       is the default (LEVEL 5, THINK ON), 10..19 keep THINK OFF, >= 20 -> 0. */
    netchesszx_cpu_level = 9u;
    pack_record(record);
    CHECK(netchesszx_app_config_validate(record));
    netchesszx_cpu_level = 0u;
    apply_record(record);
    CHECK(netchesszx_cpu_level == 9u);
    CHECK(strcmp(netchesszx_mqtt_code, "NC1234") == 0);
    record[NETCHESSZX_APP_CONFIG_LEVEL_OFF] = NETCHESSZX_CPU_LEVELS + 9u;
    apply_record(record);
    CHECK(netchesszx_cpu_level == NETCHESSZX_CPU_LEVELS + 9u);
    record[NETCHESSZX_APP_CONFIG_LEVEL_OFF] = NETCHESSZX_CPU_STORED;
    apply_record(record);
    CHECK(netchesszx_cpu_level == 0u);
    netchesszx_cpu_level = 9u;
    CHECK(valid_record[NETCHESSZX_APP_CONFIG_LEVEL_OFF] == 0u);
    apply_record(valid_record);
    CHECK(netchesszx_cpu_level == 0u);

#ifdef NETCHESSZX_BOARD_3D
    spectrum_next_3d_start_view = 1u;
    pack_record(record);
    CHECK(netchesszx_app_config_validate(record));
    CHECK(record[NETCHESSZX_APP_CONFIG_VIEW_OFF] == NETCHESSZX_APP_CONFIG_VIEW_3D);
    spectrum_next_3d_start_view = 0u;
    apply_record(record);
    CHECK(spectrum_next_3d_start_view == 1u);
    CHECK(strcmp(netchesszx_mqtt_code, "NC1234") == 0);
    apply_record(valid_record);
    CHECK(spectrum_next_3d_start_view == 0u);
#endif

#ifdef NETCHESSZX_BOARD_3D
    {
        uint8_t set;
        uint8_t view;

        for (view = 0u; view < 2u; ++view) {
            for (set = 0u; set < 3u; ++set) {
                spectrum_next_3d_start_view = view;
                netchesszx_piece_set_index = set;
                pack_record(record);
                CHECK(netchesszx_app_config_validate(record));
                apply_record(record);
                CHECK(spectrum_next_3d_start_view == view);
                CHECK(netchesszx_piece_set_index == set);
                /* Every view and set round-trips in the existing format. */
                pack_record(record);
                apply_record(record);
                CHECK(netchesszx_piece_set_index == set);
            }
        }
        memcpy(record, valid_record, sizeof(record));
        apply_record(valid_record);
    }
#endif

    test_config_load_paths(valid_record);
    test_config_player_name(valid_record);
    test_config_review(valid_record);
    test_config_cpu(valid_record);

    mock_config_files_reset();
    mock_create_ok = 1u;
    mock_write_ok = 1u;
    CHECK(config_save_record() == SPECTRUM_OVL_SAVELOAD_OK);
    CHECK(mock_primary.present && !mock_alt.present && !mock_legacy.present);

    mock_config_files_reset();
    mock_create_ok = 1u;
    mock_write_ok = 1u;
    mock_config_file_set(&mock_legacy, valid_record);
    CHECK(config_save_record() == SPECTRUM_OVL_SAVELOAD_OK);
    CHECK(mock_primary.present && mock_legacy.present);

    record[NETCHESSZX_APP_CONFIG_TZ_OFF] = NETCHESSZX_TIME_RTC;
    record[NETCHESSZX_APP_CONFIG_TZ_LAST_OFF] = 3u;
    record[NETCHESSZX_APP_CONFIG_CRC_OFF] =
        netchesszx_app_config_crc8(record);
    CHECK(netchesszx_app_config_validate(record));
    apply_record(record);
    CHECK(netchesszx_timezone == NETCHESSZX_TIME_RTC);
    CHECK(netchesszx_timezone_last == 3);
    check_game_setup_unchanged();

    mock_create_ok = 1u;
    mock_write_ok = 1u;
    mock_close_result = 0xffu;
    mock_config_file_set(&mock_primary, valid_record);
    CHECK(config_save_record() ==
          SPECTRUM_OVL_SAVELOAD_ERR_IO);
    CHECK(mock_primary.present && !mock_alt.present);
    mock_close_result = 0u;
    mock_write_ok = 0u;
    CHECK(config_save_record() ==
          SPECTRUM_OVL_SAVELOAD_ERR_IO);
    CHECK(mock_primary.present && !mock_alt.present);
    mock_write_ok = 1u;
    CHECK(config_save_record() == SPECTRUM_OVL_SAVELOAD_OK);
    CHECK(!mock_primary.present && mock_alt.present);
    mock_create_ok = 0u;
    CHECK(config_save_record() ==
          SPECTRUM_OVL_SAVELOAD_ERR_OPEN);
    CHECK(mock_alt.present);

    mock_config_files_reset();
    mock_create_ok = 1u;
    mock_write_ok = 0u;
    mock_config_file_set(&mock_primary, valid_record);
    mock_primary.data[NETCHESSZX_APP_CONFIG_CRC_OFF] ^= 0x80u;
    mock_config_file_set(&mock_alt, valid_record);
    CHECK(config_save_record() ==
          SPECTRUM_OVL_SAVELOAD_ERR_IO);
    CHECK(!mock_primary.present && mock_alt.present);
    CHECK(netchesszx_app_config_validate(mock_alt.data));

    mock_config_files_reset();
    mock_create_ok = 1u;
    mock_write_ok = 1u;
    mock_config_file_set(&mock_primary, valid_record);
    mock_unlink_fail_file = &mock_primary;
    CHECK(config_save_record() ==
          SPECTRUM_OVL_SAVELOAD_ERR_IO);
    CHECK(mock_primary.present && !mock_alt.present);

    if (failures != 0) {
        return 1;
    }
    puts("connection config overlay tests ok");
    return 0;
}
