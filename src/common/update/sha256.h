#ifndef NETCHESSZX_COMMON_UPDATE_SHA256_H
#define NETCHESSZX_COMMON_UPDATE_SHA256_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SHATRANJ_SHA256_DIGEST_SIZE 32u
#define SHATRANJ_SHA256_BLOCK_SIZE 64u

typedef struct {
    uint32_t state[8];
    uint64_t total_bits;
    uint8_t buffer[SHATRANJ_SHA256_BLOCK_SIZE];
    uint8_t buffer_len;
} shatranj_sha256_ctx_t;

void shatranj_sha256_init(shatranj_sha256_ctx_t *ctx);
void shatranj_sha256_update(shatranj_sha256_ctx_t *ctx,
                            const void *data, size_t len);
void shatranj_sha256_final(shatranj_sha256_ctx_t *ctx,
                           uint8_t out[SHATRANJ_SHA256_DIGEST_SIZE]);
void shatranj_sha256(const void *data, size_t len,
                     uint8_t out[SHATRANJ_SHA256_DIGEST_SIZE]);

#ifdef __cplusplus
}
#endif

#endif
