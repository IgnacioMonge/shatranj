#include "common/update/sha256.h"

#include <string.h>

static uint32_t sha256_rotr(uint32_t value, uint8_t bits)
{
    return (value >> bits) | (value << (32u - bits));
}

static uint32_t sha256_load_be32(const uint8_t *p)
{
    return ((uint32_t)p[0] << 24) |
           ((uint32_t)p[1] << 16) |
           ((uint32_t)p[2] << 8) |
           (uint32_t)p[3];
}

static void sha256_store_be32(uint8_t *p, uint32_t value)
{
    p[0] = (uint8_t)(value >> 24);
    p[1] = (uint8_t)(value >> 16);
    p[2] = (uint8_t)(value >> 8);
    p[3] = (uint8_t)value;
}

static const uint32_t sha256_k[64] = {
    0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u,
    0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
    0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u,
    0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
    0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu,
    0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
    0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u,
    0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
    0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u,
    0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
    0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u,
    0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
    0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u,
    0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
    0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u,
    0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u
};

static void sha256_transform(shatranj_sha256_ctx_t *ctx, const uint8_t *block)
{
    uint32_t w[16];
    uint32_t a, b, c, d, e, f, g, h;
    uint8_t i;

    for (i = 0u; i < 16u; ++i) {
        w[i] = sha256_load_be32(block + (size_t)i * 4u);
    }

    a = ctx->state[0];
    b = ctx->state[1];
    c = ctx->state[2];
    d = ctx->state[3];
    e = ctx->state[4];
    f = ctx->state[5];
    g = ctx->state[6];
    h = ctx->state[7];

    for (i = 0u; i < 64u; ++i) {
        uint32_t wi;
        uint32_t s0, s1, ch, maj, temp1, temp2;

        if (i < 16u) {
            wi = w[i];
        } else {
            uint32_t w15 = w[(i + 1u) & 15u];
            uint32_t w2 = w[(i + 14u) & 15u];
            uint32_t sig0 = sha256_rotr(w15, 7u) ^ sha256_rotr(w15, 18u) ^ (w15 >> 3);
            uint32_t sig1 = sha256_rotr(w2, 17u) ^ sha256_rotr(w2, 19u) ^ (w2 >> 10);

            wi = w[i & 15u] + sig0 + w[(i + 9u) & 15u] + sig1;
            w[i & 15u] = wi;
        }

        s1 = sha256_rotr(e, 6u) ^ sha256_rotr(e, 11u) ^ sha256_rotr(e, 25u);
        ch = (e & f) ^ ((~e) & g);
        temp1 = h + s1 + ch + sha256_k[i] + wi;
        s0 = sha256_rotr(a, 2u) ^ sha256_rotr(a, 13u) ^ sha256_rotr(a, 22u);
        maj = (a & b) ^ (a & c) ^ (b & c);
        temp2 = s0 + maj;

        h = g;
        g = f;
        f = e;
        e = d + temp1;
        d = c;
        c = b;
        b = a;
        a = temp1 + temp2;
    }

    ctx->state[0] += a;
    ctx->state[1] += b;
    ctx->state[2] += c;
    ctx->state[3] += d;
    ctx->state[4] += e;
    ctx->state[5] += f;
    ctx->state[6] += g;
    ctx->state[7] += h;
}

void shatranj_sha256_init(shatranj_sha256_ctx_t *ctx)
{
    ctx->state[0] = 0x6a09e667u;
    ctx->state[1] = 0xbb67ae85u;
    ctx->state[2] = 0x3c6ef372u;
    ctx->state[3] = 0xa54ff53au;
    ctx->state[4] = 0x510e527fu;
    ctx->state[5] = 0x9b05688cu;
    ctx->state[6] = 0x1f83d9abu;
    ctx->state[7] = 0x5be0cd19u;
    ctx->total_bits = 0u;
    ctx->buffer_len = 0u;
}

void shatranj_sha256_update(shatranj_sha256_ctx_t *ctx,
                            const void *data, size_t len)
{
    const uint8_t *bytes = (const uint8_t *)data;
    size_t offset = 0u;

    if (len == 0u) {
        return;
    }

    ctx->total_bits += (uint64_t)len * 8u;

    if (ctx->buffer_len != 0u) {
        size_t need = (size_t)(SHATRANJ_SHA256_BLOCK_SIZE - ctx->buffer_len);
        size_t take = len < need ? len : need;

        memcpy(ctx->buffer + ctx->buffer_len, bytes, take);
        ctx->buffer_len = (uint8_t)(ctx->buffer_len + take);
        offset += take;
        if (ctx->buffer_len == SHATRANJ_SHA256_BLOCK_SIZE) {
            sha256_transform(ctx, ctx->buffer);
            ctx->buffer_len = 0u;
        }
    }

    while (len - offset >= SHATRANJ_SHA256_BLOCK_SIZE) {
        sha256_transform(ctx, bytes + offset);
        offset += SHATRANJ_SHA256_BLOCK_SIZE;
    }

    if (offset < len) {
        size_t rem = len - offset;

        memcpy(ctx->buffer, bytes + offset, rem);
        ctx->buffer_len = (uint8_t)rem;
    }
}

void shatranj_sha256_final(shatranj_sha256_ctx_t *ctx,
                           uint8_t out[SHATRANJ_SHA256_DIGEST_SIZE])
{
    uint8_t i;

    ctx->buffer[ctx->buffer_len++] = 0x80u;
    if (ctx->buffer_len > 56u) {
        memset(ctx->buffer + ctx->buffer_len, 0,
               (size_t)(SHATRANJ_SHA256_BLOCK_SIZE - ctx->buffer_len));
        sha256_transform(ctx, ctx->buffer);
        ctx->buffer_len = 0u;
    }
    memset(ctx->buffer + ctx->buffer_len, 0, (size_t)(56u - ctx->buffer_len));

    sha256_store_be32(ctx->buffer + 56u, (uint32_t)(ctx->total_bits >> 32));
    sha256_store_be32(ctx->buffer + 60u, (uint32_t)ctx->total_bits);
    sha256_transform(ctx, ctx->buffer);

    for (i = 0u; i < 8u; ++i) {
        sha256_store_be32(out + (size_t)i * 4u, ctx->state[i]);
    }
}

void shatranj_sha256(const void *data, size_t len,
                     uint8_t out[SHATRANJ_SHA256_DIGEST_SIZE])
{
    shatranj_sha256_ctx_t ctx;

    shatranj_sha256_init(&ctx);
    shatranj_sha256_update(&ctx, data, len);
    shatranj_sha256_final(&ctx, out);
}
