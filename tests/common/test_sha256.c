#include "common/update/sha256.h"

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

static void hex_to_bytes(const char *hex, uint8_t *out, size_t nbytes)
{
    size_t i;

    for (i = 0u; i < nbytes; ++i) {
        unsigned int byte = 0u;
        sscanf(hex + i * 2u, "%2x", &byte);
        out[i] = (uint8_t)byte;
    }
}

static void check_vector(const void *data, size_t len, const char *expected_hex)
{
    uint8_t actual[SHATRANJ_SHA256_DIGEST_SIZE];
    uint8_t expected[SHATRANJ_SHA256_DIGEST_SIZE];
    shatranj_sha256_ctx_t ctx;
    const uint8_t *bytes = (const uint8_t *)data;
    size_t pos = 0u;

    hex_to_bytes(expected_hex, expected, SHATRANJ_SHA256_DIGEST_SIZE);
    shatranj_sha256(data, len, actual);
    CHECK(memcmp(actual, expected, SHATRANJ_SHA256_DIGEST_SIZE) == 0);

    /* Multi-chunk streaming: odd 1, 7, 13, 64 byte pieces. */
    shatranj_sha256_init(&ctx);
    while (pos < len) {
        size_t step = (pos % 3u == 0u) ? 1u : ((pos % 3u == 1u) ? 7u : 19u);
        if (step > len - pos) {
            step = len - pos;
        }
        shatranj_sha256_update(&ctx, bytes + pos, step);
        pos += step;
    }
    shatranj_sha256_final(&ctx, actual);
    CHECK(memcmp(actual, expected, SHATRANJ_SHA256_DIGEST_SIZE) == 0);
}

int main(void)
{
    static const char msg_448[] =
        "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq";
    static const char msg_896[] =
        "abcdefghbcdefghicdefghijdefghijkefghijklfghijklmghijklmnhijklmno"
        "ijklmnopjklmnopqklmnopqrlmnopqrsmnopqrstnopqrstu";
    uint8_t boundary[130];
    size_t i;

    check_vector("", 0u,
                 "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    check_vector("abc", 3u,
                 "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    check_vector(msg_448, 56u,
                 "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");
    check_vector(msg_896, 112u,
                 "cf5b16a778af8380036ce59e7b0492370b249b11e8f07a51afac45037afee9d1");

    /* Block-padding boundary checks: 55, 56, 63, 64, 65, 128, 129 bytes. */
    for (i = 0u; i < sizeof(boundary); ++i) {
        boundary[i] = (uint8_t)((i * 37u + 11u) & 0xffu);
    }
    check_vector(boundary, 55u,
                 "2900465fcb533e05a158fd2b3be0e5e3b03740d83060aa3580e0d98a96bf2384");
    check_vector(boundary, 56u,
                 "31454ff48ef36af2f08fd511bdc37d9d5855ac23e992e5ff5445cb6b7674a674");
    check_vector(boundary, 63u,
                 "5f6401b96532c36de4e65beec0409b69b1d181864c8009b7a04f43e5d56350d1");
    check_vector(boundary, 64u,
                 "94eb5de4943613fd048dc93393ab06877405faa39c11f53e9386083339833e7e");
    check_vector(boundary, 65u,
                 "fc518669b6eb4b4dd91827ecacef86689c725bd5bab888fd3b26dbb196eec954");
    check_vector(boundary, 128u,
                 "0aedd4856f8eba0963627336ad5144a9a7dbe12498e6066f0165fc97d8ddee4c");
    check_vector(boundary, 129u,
                 "4f1757ae4bffbae86d775b831765b75af154d52f7deaa46dd378051a2d3ad57f");

    if (failures != 0u) {
        fprintf(stderr, "test_sha256: %u failures\n", failures);
        return 1;
    }
    printf("test_sha256: all checks passed\n");
    return 0;
}
