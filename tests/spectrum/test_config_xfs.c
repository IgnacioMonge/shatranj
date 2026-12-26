#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define NETCHESSZX_HOST_TEST 1
#define NETCHESSZX_SPECTRANEXT 1
#define NETCHESSZX_TZ 0
#define NETCHESSZX_CONFIG_PACK_APPLY_TEST 1
#define __z88dk_fastcall

#include "spectrum/config/app_config_format.h"

uint8_t esx_handle;
uint16_t esx_buf;
uint16_t esx_count;
uint16_t esx_result;
uint8_t setup_config_record[NETCHESSZX_APP_CONFIG_READ_SIZE];
uint8_t spectrum_next_3d_start_view;
uint8_t netchesszx_link_match;
char netchesszx_match_code[NETCHESSZX_LOWRAM_SPXN_MATCH_CODE_SIZE];
uint8_t netchesszx_match_code_on;

static int failures;

#define CHECK(expr) do { \
    if (!(expr)) { \
        fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #expr); \
        ++failures; \
    } \
} while (0)

static uint8_t mock_dir_present;
static uint8_t mock_write_ok;
static uint8_t mock_close_result;
static uint8_t mock_mkdir_ok = 1u;
static uint8_t mock_commit_ok = 1u;
static uint8_t mock_mkdir_count;
static uint8_t mock_commit_count;
static uint8_t mock_replace_count;
static int16_t mock_replace_result;
static uint16_t mock_replace_len;
static const void *mock_replace_buf;
static char mock_last_replace[64];
static char mock_last_temp[64];
static char mock_last_commit[64];
static uint8_t mock_rom_error = 2u;

static void mock_path_copy(char *dst, const char *src)
{
    (void)strncpy(dst, src, 63u);
    dst[63] = '\0';
}

void esx_fopen(const char *path)
{
    (void)path;
    esx_handle = 0u;
}

uint8_t spxn_rom_error(void)
{
    return mock_rom_error;
}

void esx_fcreate(const char *path)
{
    (void)path;
    esx_handle = 0u;
}

uint8_t config_read_close(void)
{
    esx_result = 0u;
    return mock_close_result;
}

void esx_fwrite(void)
{
    esx_result = mock_write_ok ? esx_count : 0u;
}

uint8_t esx_fclose(void)
{
    uint8_t was_file = (uint8_t)(esx_handle == 1u);

    esx_handle = 0u;
    return was_file ? mock_close_result : 0u;
}

int16_t spxf_replace_atomic(const char *target, const char *temp,
                            const void *buf, uint16_t len)
{
    ++mock_replace_count;
    mock_path_copy(mock_last_replace, target);
    mock_path_copy(mock_last_temp, temp);
    mock_replace_buf = buf;
    mock_replace_len = len;
    return mock_replace_result;
}

void esx_opendir(const char *path)
{
    CHECK(strcmp(path, "/CFG") == 0);
    esx_handle = mock_dir_present ? 2u : 0u;
}

void esx_mkdir(const char *path)
{
    CHECK(strcmp(path, "/CFG") == 0);
    ++mock_mkdir_count;
    esx_result = mock_mkdir_ok;
    if (esx_result) {
        mock_dir_present = 1u;
    }
}

void esx_commit(const char *path)
{
    ++mock_commit_count;
    mock_path_copy(mock_last_commit, path);
    esx_result = mock_commit_ok;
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

static void reset_mock(void)
{
    esx_handle = 0u;
    esx_buf = 0u;
    esx_count = 0u;
    esx_result = 0u;
    mock_dir_present = 0u;
    mock_write_ok = 1u;
    mock_close_result = 0u;
    mock_mkdir_ok = 1u;
    mock_commit_ok = 1u;
    mock_mkdir_count = 0u;
    mock_commit_count = 0u;
    mock_replace_count = 0u;
    mock_replace_result = 0;
    mock_replace_len = 0u;
    mock_replace_buf = NULL;
    mock_last_replace[0] = mock_last_temp[0] = 0;
    mock_last_commit[0] = '\0';
    mock_rom_error = 2u;
}

static void set_valid_runtime(void)
{
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_timezone = NETCHESSZX_TZ;
    netchesszx_timezone_last = NETCHESSZX_TZ;
    netchesszx_direct_port = NETCHESSZX_PORT;
    strcpy(netchesszx_mqtt_code, NETCHESSZX_MQTT_CODE);
    netchesszx_direct_host[0] = '\0';
}

int main(void)
{
    uint8_t record[NETCHESSZX_APP_CONFIG_READ_SIZE];
    uint8_t ctx[SPECTRUM_OVERLAY_CONTEXT_SIZE] = {0u};

    {
        uint8_t set;
        uint8_t view;

        for (view = 0u; view < 2u; ++view) {
            for (set = 0u; set < 3u; ++set) {
                reset_mock();
                set_valid_runtime();
                spectrum_next_3d_start_view = view;
                netchesszx_piece_set_index = set;
                pack_record(record);
                CHECK(netchesszx_app_config_validate(record));
                apply_record(record);
                CHECK(spectrum_next_3d_start_view == view);
                CHECK(netchesszx_piece_set_index == set);
            }
        }
    }

    reset_mock();
    netchesszx_timezone = 9;
    netchesszx_timezone_last = -4;
    CHECK(config_defaults_ovl(NULL) == 1u);
    CHECK(netchesszx_timezone == NETCHESSZX_TIME_RTC);
    CHECK(netchesszx_timezone_last == 0);
    CHECK(config_load_ovl(ctx) == 0u);
    mock_rom_error = 6u;
    CHECK(config_load_ovl(ctx) == SPECTRUM_CONFIG_STATE_IO);
    CHECK(ctx[SPECTRUM_OVL_CTX_SAVELOAD_RESULT] ==
          SPECTRUM_OVL_SAVELOAD_ERR_IO);
    set_valid_runtime();
    /* A first save creates /CFG and commits the directory, then replaces
       the record in one transaction. The directory is now the only commit:
       the stored record is never opened for truncation. */
    CHECK(config_save_record() == SPECTRUM_OVL_SAVELOAD_OK);
    CHECK(mock_mkdir_count == 1u);
    CHECK(mock_commit_count == 1u);
    CHECK(strcmp(mock_last_commit, "/CFG") == 0);
    CHECK(mock_replace_count == 1u);
    CHECK(strcmp(mock_last_replace, "/CFG/SHATRANJ.CFG") == 0);
    CHECK(strcmp(mock_last_temp, "/CFG/SHATRANJ.TMP") == 0);
    CHECK(mock_replace_buf == (const void *)setup_config_record);
    CHECK(mock_replace_len == NETCHESSZX_APP_CONFIG_FILE_SIZE);

    /* Overwriting an existing record re-materializes /CFG (harmless if RAM-backed). */
    CHECK(config_save_record() == SPECTRUM_OVL_SAVELOAD_OK);
    CHECK(mock_replace_count == 2u);
    CHECK(mock_mkdir_count == 2u);
    CHECK(mock_commit_count == 1u);

    /* A failed transaction reports IO and leaves nothing to roll back:
       the stored record was never touched. */
    mock_replace_result = -1;
    CHECK(config_save_record() == SPECTRUM_OVL_SAVELOAD_ERR_IO);
    CHECK(mock_replace_count == 3u);
    CHECK(mock_commit_count == 1u);

    /* Without a usable directory the transaction is never attempted. */
    mock_replace_result = 0;
    mock_mkdir_ok = 0u;
    mock_dir_present = 0u;
    CHECK(config_save_record() == SPECTRUM_OVL_SAVELOAD_ERR_OPEN);
    CHECK(mock_replace_count == 3u);

    /* Post-reboot flash-only /CFG passes OPENDIR and re-MKDIR may report
       EEXIST (0 here); the save still proceeds without recommitting /CFG. */
    reset_mock();
    set_valid_runtime();
    mock_dir_present = 1u;
    mock_mkdir_ok = 0u;
    CHECK(config_save_record() == SPECTRUM_OVL_SAVELOAD_OK);
    CHECK(mock_mkdir_count == 1u);
    CHECK(mock_commit_count == 0u);
    CHECK(mock_replace_count == 1u);

    /* MATCH persists as flags bit 2 beside DIRECT and needs no IP. */
    set_valid_runtime();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_JOIN,
                                 NETCHESSZX_TRANSPORT_DIRECT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_link_match = 1u;
    netchesszx_match_code_on = 1u;
    pack_record(record);
    CHECK(record[NETCHESSZX_APP_CONFIG_FLAGS_OFF] ==
          (NETCHESSZX_APP_CONFIG_FLAG_ROLE | NETCHESSZX_APP_CONFIG_FLAG_MATCH |
           NETCHESSZX_APP_CONFIG_FLAG_MATCH_CODE));
    CHECK(netchesszx_app_config_validate(record));
    netchesszx_link_match = 0u;
    netchesszx_match_code_on = 0u;
    strcpy(netchesszx_match_code, "7Q2X");
    apply_record(record);
    CHECK(netchesszx_link_match == 1u);
    CHECK(netchesszx_transport_is_match());
    /* The CODE choice is saved; the typed code is not. */
    CHECK(netchesszx_match_code_on == 1u);
    CHECK(netchesszx_match_code[0] == '\0');
    /* Never with MQTT; plain JOIN DIRECT still needs its IP. */
    record[NETCHESSZX_APP_CONFIG_FLAGS_OFF] |=
        NETCHESSZX_APP_CONFIG_FLAG_TRANSPORT;
    record[NETCHESSZX_APP_CONFIG_CRC_OFF] = netchesszx_app_config_crc8(record);
    CHECK(!netchesszx_app_config_validate(record));
    record[NETCHESSZX_APP_CONFIG_FLAGS_OFF] = NETCHESSZX_APP_CONFIG_FLAG_ROLE;
    record[NETCHESSZX_APP_CONFIG_CRC_OFF] = netchesszx_app_config_crc8(record);
    CHECK(!netchesszx_app_config_validate(record));
    record[NETCHESSZX_APP_CONFIG_FLAGS_OFF] = 0x10u;
    record[NETCHESSZX_APP_CONFIG_CRC_OFF] = netchesszx_app_config_crc8(record);
    CHECK(!netchesszx_app_config_validate(record));
    /* A stale flag under MQTT is never written. */
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_link_match = 1u;
    pack_record(record);
    CHECK((record[NETCHESSZX_APP_CONFIG_FLAGS_OFF] &
           NETCHESSZX_APP_CONFIG_FLAG_MATCH) == 0u);
    netchesszx_match_code_on = 1u;
    strcpy(netchesszx_match_code, "7Q2X");
    CHECK(config_defaults_ovl(NULL) == 1u);
    CHECK(netchesszx_link_match == 0u);
    CHECK(netchesszx_match_code_on == 0u && netchesszx_match_code[0] == '\0');
    /* The flag is low RAM the TAP never zeroes: a boot without a stored
       record must clear whatever the byte held. */
    netchesszx_link_match = 0xa5u;
    mock_rom_error = 2u;
    CHECK(config_load_ovl(ctx) == 0u);
    CHECK(netchesszx_link_match == 0u);

    if (failures != 0) {
        return 1;
    }
    puts("Spectranext XFS config tests ok");
    return 0;
}
