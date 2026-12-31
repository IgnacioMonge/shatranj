#include "common/update/update_manifest.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>

static uint8_t failures;

#define CHECK(expr) do { \
    if (!(expr)) { \
        fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #expr); \
        ++failures; \
    } \
} while (0)

#define HASH_A "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
#define HASH_B "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210"
#define HASH_C "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

static void test_versions(void)
{
    shatranj_version_t v;

    CHECK(shatranj_version_parse("1.6.1", &v) && v.major == 1u &&
          v.minor == 6u && v.patch == 1u && v.is_dev == 0u);
    CHECK(shatranj_version_parse("1.6", &v) && v.major == 1u &&
          v.minor == 6u && v.patch == 0u && v.is_dev == 0u);
    CHECK(shatranj_version_parse("1.6.2-dev001", &v) && v.major == 1u &&
          v.minor == 6u && v.patch == 2u && v.is_dev == 1u);
    CHECK(shatranj_version_parse("1.6-devESP", &v) && v.major == 1u &&
          v.minor == 6u && v.patch == 0u && v.is_dev == 1u);

    /* Invalid version strings. */
    CHECK(!shatranj_version_parse(0, &v));
    CHECK(!shatranj_version_parse("", &v));
    CHECK(!shatranj_version_parse("v1.6.2", &v));
    CHECK(!shatranj_version_parse("01.6.2", &v));
    CHECK(!shatranj_version_parse("1.6.2.3", &v));
    CHECK(!shatranj_version_parse("1.6.2-dev", &v));
    CHECK(!shatranj_version_parse("1.6.2-beta", &v));
    CHECK(!shatranj_version_parse("1.6.65536", &v));

    /* Comparisons. */
    CHECK(shatranj_version_is_newer("1.6.1", "1.6.2"));
    CHECK(shatranj_version_is_newer("1.6", "1.6.2"));
    CHECK(shatranj_version_is_newer("1.6.2-dev001", "1.6.2"));
    CHECK(shatranj_version_is_newer("1.6-devESP", "1.6.0"));
    CHECK(shatranj_version_is_newer("1.6.1", "1.7"));
    CHECK(shatranj_version_is_newer("1.9.9", "2.0"));

    CHECK(!shatranj_version_is_newer("1.6.2", "1.6.2"));
    CHECK(!shatranj_version_is_newer("1.6.0", "1.6"));
    CHECK(!shatranj_version_is_newer("1.6.2", "1.6.1"));
    CHECK(!shatranj_version_is_newer("1.6.1", "1.6.2-dev001"));
    CHECK(!shatranj_version_is_newer("1.6.1", "v1.6.2"));
}

static void test_manifests(void)
{
    static const char classic_ok[] =
        "SHATRANJ-UPD 1\n"
        "V 1.6.2\n"
        "F SHATRANJ.tap 327701 " HASH_C "\n";
    static const char next_ok[] =
        "SHATRANJ-UPD 1\r\n"
        "V 1.6.2\r\n"
        "F SHATRANJ.nex 360960 " HASH_A "\r\n";
    static const char next_no_eol[] =
        "SHATRANJ-UPD 1\n"
        "V 1.6.2\n"
        "F SHATRANJ.nex 360960 " HASH_A;
    shatranj_update_manifest_t m;

    CHECK(shatranj_update_manifest_parse(
        classic_ok, (uint16_t)strlen(classic_ok),
        SHATRANJ_UPDATE_TARGET_CLASSIC, &m));
    CHECK(strcmp(m.version, "1.6.2") == 0);
    CHECK(m.file_count == 1u);
    CHECK(strcmp(m.files[0].name, "SHATRANJ.tap") == 0 &&
          m.files[0].size == 327701UL &&
          m.files[0].sha256[0] == 0xaau && m.files[0].sha256[31] == 0xaau);

    CHECK(shatranj_update_manifest_parse(
        next_ok, (uint16_t)strlen(next_ok),
        SHATRANJ_UPDATE_TARGET_NEXT, &m));
    CHECK(m.file_count == 1u &&
          strcmp(m.files[0].name, "SHATRANJ.nex") == 0 &&
          m.files[0].size == 360960UL);

    CHECK(shatranj_update_manifest_parse(
        next_no_eol, (uint16_t)strlen(next_no_eol),
        SHATRANJ_UPDATE_TARGET_NEXT, &m));

    /* Rejections: wrong target, duplicates, dev version, bad magic, size bounds, hex. */
    CHECK(!shatranj_update_manifest_parse(
        next_ok, (uint16_t)strlen(next_ok),
        SHATRANJ_UPDATE_TARGET_CLASSIC, &m));
    CHECK(!shatranj_update_manifest_parse(
        classic_ok, (uint16_t)strlen(classic_ok),
        SHATRANJ_UPDATE_TARGET_NEXT, &m));
    CHECK(!shatranj_update_manifest_parse(
        classic_ok, (uint16_t)strlen(classic_ok), 9u, &m));

    {
        static const char bad_magic[] =
            "SHATRANJ-UPD 2\nV 1.6.2\nF SHATRANJ.nex 360960 " HASH_A "\n";
        static const char bad_dev[] =
            "SHATRANJ-UPD 1\nV 1.6.2-dev001\nF SHATRANJ.nex 360960 " HASH_A "\n";
        static const char bad_dup[] =
            "SHATRANJ-UPD 1\nV 1.6.2\n"
            "F SHATRANJ.tap 100 " HASH_A "\n"
            "F SHATRANJ.tap 100 " HASH_B "\n";
        static const char bad_legacy_ovl[] =
            "SHATRANJ-UPD 1\nV 1.6.2\n"
            "F SHATRANJ.OVL 45860 " HASH_B "\n";
        static const char bad_name[] =
            "SHATRANJ-UPD 1\nV 1.6.2\nF ../evil.nex 360960 " HASH_A "\n";
        static const char bad_small[] =
            "SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 511 " HASH_A "\n";
        static const char bad_big[] =
            "SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 1048577 " HASH_A "\n";
        static const char bad_classic_big[] =
            "SHATRANJ-UPD 1\nV 1.6.2\n"
            "F SHATRANJ.tap 524289 " HASH_A "\n";
        static const char bad_upper_hex[] =
            "SHATRANJ-UPD 1\nV 1.6.2\n"
            "F SHATRANJ.nex 360960 "
            "0123456789ABCDEF0123456789abcdef0123456789abcdef0123456789abcdef\n";
        static const char bad_short_hex[] =
            "SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 360960 0123\n";
        static const char bad_extra_line[] =
            "SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 360960 " HASH_A "\nX extra\n";
        static const char bad_lone_cr[] =
            "SHATRANJ-UPD 1\rV 1.6.2\nF SHATRANJ.nex 360960 " HASH_A "\n";
        static const char bad_blank[] =
            "SHATRANJ-UPD 1\n\nV 1.6.2\nF SHATRANJ.nex 360960 " HASH_A "\n";
        static const char bad_trailing_blank[] =
            "SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 360960 " HASH_A "\n\n";
        static const char bad_trailing_ws[] =
            "SHATRANJ-UPD 1\nV 1.6.2 \nF SHATRANJ.nex 360960 " HASH_A "\n";
        static const char bad_leading_zero[] =
            "SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.tap 0100 " HASH_A "\n";
        static const char bad_nul[] =
            "SHATRANJ-UPD 1\nV 1.6.2\0\nF SHATRANJ.nex 360960 " HASH_A "\n";
        /* 96-byte line passes length cap (fails version parse); 97-byte line hits cap. */
        static const char bad_line_97[] =
            "SHATRANJ-UPD 1\nV 1.6.2\n"
            "F SHATRANJ.nex 360960 " HASH_A " 0123456789\n";

        CHECK(!shatranj_update_manifest_parse(
            bad_magic, (uint16_t)strlen(bad_magic), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_dev, (uint16_t)strlen(bad_dev), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_dup, (uint16_t)strlen(bad_dup), SHATRANJ_UPDATE_TARGET_CLASSIC, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_legacy_ovl, (uint16_t)strlen(bad_legacy_ovl), SHATRANJ_UPDATE_TARGET_CLASSIC, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_name, (uint16_t)strlen(bad_name), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_small, (uint16_t)strlen(bad_small), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_big, (uint16_t)strlen(bad_big), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_classic_big, (uint16_t)strlen(bad_classic_big), SHATRANJ_UPDATE_TARGET_CLASSIC, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_upper_hex, (uint16_t)strlen(bad_upper_hex), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_short_hex, (uint16_t)strlen(bad_short_hex), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_extra_line, (uint16_t)strlen(bad_extra_line), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_lone_cr, (uint16_t)strlen(bad_lone_cr), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_blank, (uint16_t)strlen(bad_blank), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_trailing_blank, (uint16_t)strlen(bad_trailing_blank), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_trailing_ws, (uint16_t)strlen(bad_trailing_ws), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_leading_zero, (uint16_t)strlen(bad_leading_zero), SHATRANJ_UPDATE_TARGET_CLASSIC, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_nul, (uint16_t)(sizeof(bad_nul) - 1u), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(!shatranj_update_manifest_parse(
            bad_line_97, (uint16_t)strlen(bad_line_97), SHATRANJ_UPDATE_TARGET_NEXT, &m));
        CHECK(m.version[0] == '\0' && m.file_count == 0u);
    }
}

int main(void)
{
    test_versions();
    test_manifests();
    if (failures != 0u) {
        fprintf(stderr, "test_update_manifest: %u failures\n", failures);
        return 1;
    }
    printf("test_update_manifest: all checks passed\n");
    return 0;
}
