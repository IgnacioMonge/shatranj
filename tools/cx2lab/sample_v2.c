/* Neutral cn_static leaf sampler for CX5 Next 2 MB selfplay corpus generation.
 * Skips <8-piece KPK positions. Keeps quiet leaves with prob 1/one_q and
 * non-quiet leaves with prob 1/one_n. Returns 0 (zero perturbation).
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif

typedef struct {
    uint64_t t, tick, stop;
    uint32_t keys, pc, why, sp;
    uint64_t slow;
    uint32_t reg[17];
} Run;

enum { MAX_OUT = 1 << 20 };

static const int V[7] = {0, 1, 3, 3, 5, 9, 99};

static int att(const uint8_t *c, int q, int b) {
    int r = q >> 3, f = q & 7, best = 0;
#define TRY(t) do { if (!best || V[t] < best) best = V[t]; } while (0)
    int pr = b ? r - 1 : r + 1;
    for (int d = -1; d < 2; d += 2) {
        if (pr >= 0 && pr < 8 && f + d >= 0 && f + d < 8 && c[pr * 8 + f + d] == (b ? 7 : 1)) {
            TRY(1);
        }
    }
    for (int dr = -2; dr < 3; dr++) {
        for (int df = -2; df < 3; df++) {
            int R = r + dr, F = f + df;
            if (R < 0 || R > 7 || F < 0 || F > 7 || (!dr && !df)) continue;
            int p = c[R * 8 + F] - (b ? 6 : 0);
            if (abs(dr * df) == 2 && p == 2) TRY(2);
            if (abs(dr) < 2 && abs(df) < 2) {
                if (p == 6) TRY(6);
                for (R = r + dr, F = f + df; R >= 0 && R < 8 && F >= 0 && F < 8; R += dr, F += df) {
                    if (c[R * 8 + F]) {
                        p = c[R * 8 + F] - (b ? 6 : 0);
                        if (p == 5 || p == (dr && df ? 3 : 4)) TRY(p);
                        break;
                    }
                }
            }
        }
    }
#undef TRY
    return best;
}

static int is_quiet(const uint8_t *c) {
    for (int q = 0; q < 64; q++) {
        if (c[q]) {
            int b = c[q] > 6, t = c[q] - 6 * b, a = att(c, q, !b);
            if (t == 6) {
                if (a) return 0;
            } else if (a && (a < V[t] || !att(c, q, b))) {
                return 0;
            }
        }
    }
    return 1;
}

static uint32_t BH = 0, ONE_Q = 1, ONE_N = 1;
static uint64_t X = 88172645463325252ULL;

EXPORT uint8_t out[MAX_OUT][68];
EXPORT uint32_t got = 0;
EXPORT uint32_t q_cnt = 0;
EXPORT uint32_t n_cnt = 0;

EXPORT void s_init(uint32_t bh, uint32_t one_q, uint32_t one_n, uint32_t seed) {
    BH = bh;
    ONE_Q = one_q ? one_q : 1;
    ONE_N = one_n ? one_n : 1;
    X = 88172645463325252ULL ^ ((uint64_t)seed << 20) ^ (uint64_t)seed;
    if (!X) X = 1;
    got = 0;
    q_cnt = 0;
    n_cnt = 0;
}

EXPORT void s_reset(void) {
    got = 0;
    q_cnt = 0;
    n_cnt = 0;
}

EXPORT int s_hook(uint8_t *M, Run *r) {
    if (got >= MAX_OUT) return 0;
    uint32_t min_one = ONE_Q < ONE_N ? ONE_Q : ONE_N;
    X ^= X << 13;
    X ^= X >> 7;
    X ^= X << 17;
    if (min_one > 1 && (X % min_one)) return 0;

    uint32_t ix = r->reg[4];
    uint8_t *c = out[got];
    memset(c, 0, 64);
    int n_pcs = 0;
    for (int i = 0; i < 32; i++) {
        uint8_t s = M[BH + i];
        if (s == 0x7f || s < 0x44 || s > 0xbb) continue;
        int p = M[BH + s], k = p & 7;
        if (!k || k == 7) continue;
        int q = s - 0x44;
        c[(q >> 4) * 8 + (q & 7)] = (uint8_t)(k + (p >> 7) * 6);
        n_pcs++;
    }
    if (n_pcs < 8) return 0;

    int qflag = is_quiet(c);
    uint32_t one = qflag ? ONE_Q : ONE_N;
    if (one > min_one) {
        X ^= X << 13;
        X ^= X >> 7;
        X ^= X << 17;
        if (X % (one / min_one)) return 0;
    }

    int st = M[ix] >> 7;
    int16_t own = (int16_t)((M[ix + 6] | (M[ix + 7] << 8)) + 4 - (st ? 0x7fff : 0x8000));
    c[64] = (uint8_t)st;
    c[65] = (uint8_t)qflag;
    memcpy(c + 66, &own, 2);
    got++;
    if (qflag) q_cnt++;
    else n_cnt++;
    return 0;
}
