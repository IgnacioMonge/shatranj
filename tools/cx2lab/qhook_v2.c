/* Exact-cost NNUE v2 hook for CX5 Next 2 MB (fd275c9d P_NN32=0 binary + hooks).
 * Supports both legacy q-f3.2-0.bin (magic != MAGIC_Q_V2) and q_v2 format (H=32, OB=1/4/8, KB=1/2/4/8).
 * Tracks exact king-bucket transitions and charges honest 28 MHz 1-wait costs.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif

#define MAGIC_Q_V2 0x3256514Eu

typedef struct {
    uint64_t t, tick, stop;
    uint32_t keys, pc, why, sp;
    uint64_t slow;
    uint32_t reg[17];
} Run;

enum { FR = 52, MAXP = 40, MAX_OB = 8, MAX_KB = 8 };

static int H = 32, ACT = 0, OB = 1, KB = 1, R = 2, R_SHIFT = 1, IS_LEGACY = 0;
static int32_t cst[MAX_OB];
static int8_t *W = NULL;   /* [KB][768][H] */
static uint8_t *B1 = NULL; /* [KB][H] */
static uint8_t *T = NULL;  /* [OB][2][H][256] */

static uint32_t BH, ST, RZ, DL, FU, FL;
static int KQ, KC, KS, KM, KX, KP, MARGIN, NEUTRAL, KPRUNE, KFL0, KFL1;
static int K_OB_SW, K_KB_UPD, K_KB_REFRESH;

static uint32_t dkey[MAXP], mkey[MAXP];
static int dval[MAXP];
static uint8_t m_kb[MAXP][2], m_mir[MAXP][2];

/* [0]=static calls, [1]=evals, [2]=cap evals, [3]=stored, [4]=later stores,
 * [5]=skipped(margin), [6]=prune reads, [7]=kb_refreshes */
EXPORT uint64_t q_n[8];

static inline int phase_bucket(int phase, int ob) {
    if (ob <= 1) return 0;
    if (ob == 4) return phase <= 6 ? 0 : (phase <= 12 ? 1 : (phase <= 18 ? 2 : 3));
    int b = phase / 3;
    return b > 7 ? 7 : b;
}

static inline int king_bucket(int ksq, int kb, int *mirror_out) {
    if (kb <= 1) { *mirror_out = 0; return 0; }
    int file = ksq & 7;
    int rh = 7 - (ksq >> 3); /* CX5 mailbox 0x44..0xBB -> sq 0..7 is rank 8, rh=0 is own back rank */
    int m = (file >= 4) ? 7 : 0;
    *mirror_out = m;
    int fm = file ^ m;
    if (kb == 2) return fm >= 2 ? 1 : 0;
    if (kb == 4) return (rh >= 1 ? 2 : 0) + (fm >= 2 ? 1 : 0);
    int rb = (rh == 0) ? 0 : (rh == 1 ? 1 : (rh <= 3 ? 2 : 3));
    return rb * 2 + (fm >= 2 ? 1 : 0);
}

EXPORT void q_init(const char *f, const uint32_t *a, const int *k) {
    FILE *h = fopen(f, "rb");
    if (!h) { fprintf(stderr, "q_init: cannot open %s\n", f); abort(); }
    int32_t first = 0;
    if (fread(&first, 4, 1, h) != 1) abort();
    free(W); free(B1); free(T);
    memset(cst, 0, sizeof cst);
    if ((uint32_t)first == MAGIC_Q_V2) {
        int32_t rest[5];
        if (fread(rest, 4, 5, h) != 5) abort();
        H = rest[0]; ACT = rest[1]; OB = rest[2]; KB = rest[3]; R = rest[4]; IS_LEGACY = 0;
        if (H != 32 || OB < 1 || OB > MAX_OB || KB < 1 || KB > MAX_KB || R < 1) {
            fprintf(stderr, "q_init: bad v2 header H=%d OB=%d KB=%d R=%d\n", H, OB, KB, R);
            abort();
        }
        if (fread(cst, 4, (size_t)OB, h) != (size_t)OB) abort();
    } else {
        /* legacy q_f3_2_0.bin */
        int32_t rest[2];
        if (fread(rest, 4, 2, h) != 2) abort();
        H = first; ACT = 0; OB = 1; KB = 1; R = rest[0]; cst[0] = rest[1]; IS_LEGACY = 1;
    }
    R_SHIFT = 0;
    for (int t = R; t > 1; t >>= 1) R_SHIFT++;
    if ((1 << R_SHIFT) != R) {
        fprintf(stderr, "q_init: non-pow2 R=%d\n", R);
        abort();
    }
    size_t n_w = (size_t)KB * 768 * H;
    size_t n_b = (size_t)KB * H;
    size_t n_t = (size_t)OB * 2 * H * 256;
    W = (int8_t *)malloc(n_w);
    B1 = (uint8_t *)malloc(n_b);
    T = (uint8_t *)malloc(n_t);
    if (!W || !B1 || !T) abort();
    if (fread(W, 1, n_w, h) != n_w || fread(B1, 1, n_b, h) != n_b || fread(T, 1, n_t, h) != n_t) {
        fprintf(stderr, "q_init: short read %s\n", f);
        abort();
    }
    fclose(h);

    BH = a[0]; ST = a[1]; RZ = a[2]; DL = a[3]; FU = a[4]; FL = a[5];
    KQ = k[0]; KC = k[1]; KS = k[2]; KM = k[3]; KX = k[4]; KP = k[5];
    MARGIN = k[6]; NEUTRAL = k[7]; KPRUNE = k[8]; KFL0 = k[9]; KFL1 = k[10];
    K_OB_SW = k[11]; K_KB_UPD = k[12]; K_KB_REFRESH = k[13];

    memset(dkey, 0, sizeof dkey);
    memset(mkey, 0, sizeof mkey);
    memset(dval, 0, sizeof dval);
    memset(m_kb, 0, sizeof m_kb);
    memset(m_mir, 0, sizeof m_mir);
    memset((void *)q_n, 0, sizeof q_n);
}

EXPORT void q_reset(void) {
    memset(dkey, 0, sizeof dkey);
    memset(mkey, 0, sizeof mkey);
    memset(dval, 0, sizeof dval);
    memset(m_kb, 0, sizeof m_kb);
    memset(m_mir, 0, sizeof m_mir);
}

static uint32_t zk(const uint8_t *M, uint32_t ix) {
    int p = M[ix + 5];
    uint32_t f = ix - p * FR;
    uint32_t h = 2166136261u ^ (M[ix] >> 7);
    for (int i = 0; i < 4; i++) h = (h ^ M[f + 43 + i]) * 16777619u;
    for (int q = 0; q < p; q++, f += FR) {
        static const uint8_t o[6] = {15, 16, 17, 18, 19, 51};
        for (int i = 0; i < 6; i++) h = (h ^ M[f + o[i]]) * 16777619u;
    }
    return h | 1;
}

static void get_kbs(const uint8_t *M, uint32_t ix, uint8_t kbs_wb[2], int mir_wb[2]) {
    (void)ix;
    if (KB <= 1) {
        kbs_wb[0] = kbs_wb[1] = 0;
        mir_wb[0] = mir_wb[1] = 0;
        return;
    }
    int wk = 60, bk = 4;
    for (int i = 0; i < 32; i++) {
        uint8_t q = M[BH + i];
        if (q == 0x7f || q < 0x44 || q > 0xbb) continue;
        int pc = M[BH + q];
        if ((pc & 7) == 6) {
            int r = q - 0x44;
            int sq = (r >> 4) * 8 + (r & 7);
            if (pc & 0x80) bk = sq;
            else wk = sq;
        }
    }
    kbs_wb[0] = (uint8_t)king_bucket(wk, KB, &mir_wb[0]);
    kbs_wb[1] = (uint8_t)king_bucket(bk ^ 56, KB, &mir_wb[1]);
}

static int net(const uint8_t *M, uint32_t ix, uint8_t out_kb_wb[2], uint8_t out_mir_wb[2]) {
    static const int pv[7] = {0, 0, 1, 1, 2, 4, 0};
    int st = M[ix] >> 7;
    int phase = 0;
    uint8_t kbs_wb[2];
    int mir_wb[2];
    get_kbs(M, ix, kbs_wb, mir_wb);
    out_kb_wb[0] = kbs_wb[0];
    out_kb_wb[1] = kbs_wb[1];
    out_mir_wb[0] = (uint8_t)mir_wb[0];
    out_mir_wb[1] = (uint8_t)mir_wb[1];

    uint8_t a[2][32];
    memcpy(a[0], B1 + (size_t)kbs_wb[0] * 32, 32);
    memcpy(a[1], B1 + (size_t)kbs_wb[1] * 32, 32);
    const int8_t *W0 = W + (size_t)kbs_wb[0] * 768 * 32;
    const int8_t *W1p = W + (size_t)kbs_wb[1] * 768 * 32;

    for (int i = 0; i < 32; i++) {
        uint8_t q = M[BH + i];
        if (q == 0x7f || q < 0x44 || q > 0xbb) continue;
        int pc = M[BH + q];
        int k = (pc & 7) - 1;
        if (k < 0 || k > 5) continue;
        phase += pv[k + 1];
        int r = q - 0x44, sq = (r >> 4) * 8 + (r & 7), b = pc >> 7;
        const int8_t *w = W0 + (size_t)((b * 6 + k) * 64 + (sq ^ mir_wb[0])) * 32;
        const int8_t *x = W1p + (size_t)(((b ^ 1) * 6 + k) * 64 + ((sq ^ 56) ^ mir_wb[1])) * 32;
        for (int j = 0; j < 32; j++) {
            a[0][j] = (uint8_t)(a[0][j] + w[j]);
            a[1][j] = (uint8_t)(a[1][j] + x[j]);
        }
    }
    int ob = phase_bucket(phase, OB);
    const uint8_t *T0 = T + ((size_t)ob * 2 + 0) * 32 * 256;
    const uint8_t *T1 = T + ((size_t)ob * 2 + 1) * 32 * 256;
    int s = cst[ob];
    for (int j = 0; j < 32; j++) {
        s += T0[(size_t)j * 256 + a[st][j]];
        s += T1[(size_t)j * 256 + a[st ^ 1][j]];
    }
    return IS_LEGACY ? (s >> R_SHIFT) : ((s + (R >> 1)) >> R_SHIFT);
}

static int extra(const uint8_t *M, uint32_t ix) {
    uint32_t f = ix - FR;
    return (M[f + 19] ? KC : 0) + (M[f + 51] || M[f + 16] != M[f + 18] ? KX : 0);
}

static void need(const uint8_t *M, uint32_t ix, int p, Run *r) {
    if (p < 0 || p >= MAXP) return;
    uint32_t k = zk(M, ix);
    if (mkey[p] == k) return;
    if (p == 0) {
        if (KB > 1) {
            int mir[2];
            get_kbs(M, ix, m_kb[0], mir);
            m_mir[0][0] = (uint8_t)mir[0];
            m_mir[0][1] = (uint8_t)mir[1];
        }
        mkey[0] = k;
        return;
    }
    need(M, ix - FR, p - 1, r);
    uint8_t kbs[2] = {0, 0};
    int mir[2] = {0, 0};
    int cap_split = 0;
    if (KB > 1) {
        get_kbs(M, ix, kbs, mir);
        int ref = (m_kb[p - 1][0] != kbs[0] || m_mir[p - 1][0] != (uint8_t)mir[0])
                + (m_kb[p - 1][1] != kbs[1] || m_mir[p - 1][1] != (uint8_t)mir[1]);
        if (ref) { r->t += (uint64_t)ref * K_KB_REFRESH; q_n[7] += (uint64_t)ref; }
        if (M[ix - FR + 19]) cap_split = K_KB_UPD / 2;
    }
    mkey[p] = k;
    m_kb[p][0] = kbs[0];
    m_kb[p][1] = kbs[1];
    m_mir[p][0] = (uint8_t)mir[0];
    m_mir[p][1] = (uint8_t)mir[1];
    r->t += KM + extra(M, ix) + (KB > 1 ? K_KB_UPD + cap_split : 0);
    q_n[4]++;
}

EXPORT int q_hook(uint8_t *M, Run *r) {
    uint32_t ix = r->reg[4], pc = r->pc;
    int p = M[ix + 5];
    if (pc != ST && pc != RZ && pc != DL && pc != FU && pc != FL) {
        r->why = 97;
        return 0;
    }
    if (p >= MAXP) { r->why = 98; return 0; }
    if (NEUTRAL || M[ST] == 0xC3) {
        if (pc == ST) dkey[p] = 0;
        return 0;
    }
    int st = M[ix] >> 7;
    int bias = st ? 0x7fff : 0x8000;
    uint32_t k = zk(M, ix);
    if (pc == ST) {
        int v = (M[ix + 6] | (M[ix + 7] << 8)) + 4, D = 0;
        q_n[0]++;
        r->t += 69;
        int lo = M[ix + 8] | (M[ix + 9] << 8);
        int hi = M[ix + 10] | (M[ix + 11] << 8);
        r->t += KP;
        if (MARGIN && (v >= hi + MARGIN || v <= lo - MARGIN)) {
            q_n[5]++;
            dkey[p] = 0;
        } else {
            if (p) need(M, ix - FR, p - 1, r);
            uint8_t kbs[2], mirs[2];
            D = net(M, ix, kbs, mirs);
            int cap_split = 0;
            if (KB > 1 && p > 0) {
                int ref = (m_kb[p - 1][0] != kbs[0] || m_mir[p - 1][0] != mirs[0])
                        + (m_kb[p - 1][1] != kbs[1] || m_mir[p - 1][1] != mirs[1]);
                if (ref) { r->t += (uint64_t)ref * K_KB_REFRESH; q_n[7] += (uint64_t)ref; }
                if (M[ix - FR + 19]) cap_split = K_KB_UPD / 2;
            } else if (KB > 1 && p == 0) {
                m_kb[0][0] = kbs[0];
                m_kb[0][1] = kbs[1];
                m_mir[0][0] = mirs[0];
                m_mir[0][1] = mirs[1];
            }
            dkey[p] = k;
            dval[p] = D;
            r->t += KQ + (p ? extra(M, ix) : 0) + (OB > 1 ? K_OB_SW : 0) + (KB > 1 ? K_KB_UPD + cap_split : 0);
            q_n[1]++;
            if (p && M[ix - FR + 19]) q_n[2]++;
            if (M[ix + 14] && M[ix + 14] < 128 && mkey[p] != k) {
                mkey[p] = k;
                m_kb[p][0] = kbs[0];
                m_kb[p][1] = kbs[1];
                m_mir[p][0] = mirs[0];
                m_mir[p][1] = mirs[1];
                r->t += KS;
                q_n[3]++;
            }
        }
        int o = v - bias + D;
        if (o > 9000) o = 9000;
        if (o < -9000) o = -9000;
        r->reg[3] = (uint32_t)(bias + o);
        r->reg[2] = 4;
        r->reg[6] = 0;
        return 1;
    }
    int D = (dkey[p] == k) ? dval[p] : 0;
    r->t += KPRUNE;
    q_n[6]++;
    if (pc == RZ || pc == DL) {
        r->reg[3] = (r->reg[3] + D) & 0xffff;
        return 0;
    }
    if (pc == FU) {
        r->reg[2] = (r->reg[2] + D) & 0xffff;
        return 0;
    }
    if (pc == FL) {
        static const int pv[5] = {247, 155, 102, 91, 34};
        int gap = (M[ix + 8] | (M[ix + 9] << 8)) - (M[ix + 6] | (M[ix + 7] << 8)) - D;
        int b = r->reg[1] >> 8;
        if (gap > 255) b = 6;
        else if (gap >= 0) {
            b = 0;
            for (int i = 0; i < 5; i++)
                if (pv[i] < gap) { b = 6 - i; break; }
        }
        r->reg[1] = ((uint32_t)b << 8) | (r->reg[1] & 255);
        r->reg[6] = (gap < 0);
        r->t += (gap < 0) ? KFL0 : KFL1;
        return 1;
    }
    r->why = 97;
    return 0;
}
