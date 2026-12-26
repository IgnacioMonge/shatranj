/* Portable OpenMP NNUE v2 trainer for CX5 Next 2 MB.
 *
 * Architecture:
 *   o = a * own + tempo[ob] + sum_{v in 0,1} sum_{j=0..H-1} act(b1[kb[v]][j] + sum W1[kb[v]][f[v][k]][j]) * W2[ob][v][j]
 *   act = crelu (clamp(x,0,1)) or screlu (clamp(x,0,1)^2)
 *   ob  = phase bucket from material mass (P=0,N=1,B=1,R=2,Q=4, total 0..24)
 *   kb  = horizontally-mirrored king bucket (1, 4, or 8) per perspective
 *
 * Build (Windows w64devkit gcc):
 *   gcc -O3 -march=native -fopenmp -o tr_v2.exe tr_v2.c -lm
 *
 * CLI:
 *   tr_v2 OUT_NET H ACT(crelu|screlu) OB(1|4|8) KB(1|4|8) EPOCHS THREADS LR FIXA RNG TEST_BIN TRAIN_BINS...
 */

#include <math.h>
#include <omp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAGIC_NET_V2 0x32564E4Eu
#define K_CP 360.0f
#define MAX_H 64
#define MAX_OB 8
#define MAX_KB 8
#define PEN 2e-3f
#define BS 4096

#pragma pack(push, 1)
typedef struct {
    uint8_t c[64];
    uint8_t stm, mass;
    int16_t own, cp;
    uint16_t g;
    uint8_t pad[8];
} Rec;
#pragma pack(pop)

typedef struct {
    uint16_t f[2][32];
    uint8_t n;
    uint8_t ob;
    uint8_t kb[2];
    uint8_t is_val;
    float own;
    float y;
} Sample;

static int G_H, G_ACT, G_OB, G_KB;
static size_t G_NP, G_OFF_TEMPO, G_OFF_W1, G_OFF_B1, G_OFF_W2;
static float G_FIXA, G_RNG, G_MAXW, G_MAXO;

static inline float sigmoidf(float x) {
    return 1.0f / (1.0f + expf(-x));
}

static inline uint64_t xorshift64(uint64_t *s) {
    uint64_t x = *s;
    x ^= x << 13;
    x ^= x >> 7;
    x ^= x << 17;
    *s = x;
    return x;
}

static inline int phase_bucket(int phase, int ob) {
    if (ob <= 1) return 0;
    if (ob == 4) {
        return phase <= 6 ? 0 : (phase <= 12 ? 1 : (phase <= 18 ? 2 : 3));
    }
    int b = phase / 3;
    return b > 7 ? 7 : b;
}

static inline int king_bucket(int ksq, int kb, int *mirror_out) {
    if (kb <= 1) {
        *mirror_out = 0;
        return 0;
    }
    int file = ksq & 7;
    int rh = 7 - (ksq >> 3); /* g1.bin is FEN top-down: 0=own back rank (rank 1/8) */
    int m = (file >= 4) ? 7 : 0;
    *mirror_out = m;
    int fm = file ^ m; /* 0=a/h, 1=b/g, 2=c/f, 3=d/e */
    if (kb == 2) {
        return fm >= 2 ? 1 : 0;
    }
    if (kb == 4) {
        return (rh >= 1 ? 2 : 0) + (fm >= 2 ? 1 : 0);
    }
    /* kb == 8 */
    int rb = (rh == 0) ? 0 : (rh == 1 ? 1 : (rh <= 3 ? 2 : 3));
    return rb * 2 + (fm >= 2 ? 1 : 0);
}

static void encode_rec(const Rec *r, Sample *x, int ob, int kb, int mark_val) {
    static const int pv[13] = {0, 0, 1, 1, 2, 4, 0, 0, 1, 1, 2, 4, 0};
    int st = r->stm ? 1 : 0;
    int phase = 0;
    int wk = -1, bk = -1;
    for (int q = 0; q < 64; q++) {
        uint8_t pc = r->c[q];
        if (!pc) continue;
        phase += pv[pc];
        if (pc == 6) wk = q;
        else if (pc == 12) bk = q;
    }
    if (wk < 0) wk = 4;
    if (bk < 0) bk = 60;
    int own_k0 = st ? (bk ^ 56) : wk;
    int own_k1 = st ? wk : (bk ^ 56);
    int mir[2];
    x->kb[0] = (uint8_t)king_bucket(own_k0, kb, &mir[0]);
    x->kb[1] = (uint8_t)king_bucket(own_k1, kb, &mir[1]);
    x->ob = (uint8_t)phase_bucket(phase, ob);
    x->own = (float)r->own / 0.25f / K_CP;
    x->y = sigmoidf((float)r->cp / K_CP);
    x->is_val = mark_val ? ((r->g % 8u) == 0u ? 1u : 0u) : 0u;
    int n = 0;
    for (int q = 0; q < 64; q++) {
        uint8_t pc = r->c[q];
        if (!pc) continue;
        int p = (int)pc - 1;
        int bl = p > 5;
        int pt = p % 6;
        int qw = q;
        int qb = q ^ 56;
        if (!st) {
            /* v=0 White view (mir[0]), v=1 Black view (mir[1]) */
            x->f[0][n] = (uint16_t)(p * 64 + (qw ^ mir[0]));
            x->f[1][n] = (uint16_t)(((bl ^ 1) * 6 + pt) * 64 + (qb ^ mir[1]));
        } else {
            /* v=0 Black view (mir[0]), v=1 White view (mir[1]) */
            x->f[0][n] = (uint16_t)(((bl ^ 1) * 6 + pt) * 64 + (qb ^ mir[0]));
            x->f[1][n] = (uint16_t)(p * 64 + (qw ^ mir[1]));
        }
        n++;
    }
    x->n = (uint8_t)n;
}

static size_t load_file(const char *path, Sample **arr, size_t *cap, size_t cur, int mark_val) {
    FILE *f = fopen(path, "rb");
    if (!f) {
        fprintf(stderr, "Cannot open %s\n", path);
        exit(1);
    }
#ifdef _WIN32
    _fseeki64(f, 0, SEEK_END);
    int64_t sz = _ftelli64(f);
    _fseeki64(f, 0, SEEK_SET);
#else
    fseeko(f, 0, SEEK_END);
    int64_t sz = (int64_t)ftello(f);
    fseeko(f, 0, SEEK_SET);
#endif
    size_t m = (size_t)(sz / (int64_t)sizeof(Rec));
    Rec *buf = (Rec *)malloc(m * sizeof(Rec));
    if (!buf) {
        fprintf(stderr, "OOM reading %s\n", path);
        exit(1);
    }
    m = fread(buf, sizeof(Rec), m, f);
    fclose(f);
    if (cur + m > *cap) {
        *cap = cur + m;
        *arr = (Sample *)realloc(*arr, *cap * sizeof(Sample));
        if (!*arr) {
            fprintf(stderr, "OOM realloc samples\n");
            exit(1);
        }
    }
    Sample *dst = *arr + cur;
    #pragma omp parallel for schedule(static)
    for (int64_t j = 0; j < (int64_t)m; j++) {
        encode_rec(&buf[j], &dst[j], G_OB, G_KB, mark_val);
    }
    free(buf);
    return cur + m;
}

static inline float fwd(const float *p, const Sample *s, float a[2][MAX_H]) {
    const float *tempo = p + G_OFF_TEMPO;
    const float *W1 = p + G_OFF_W1;
    const float *B1 = p + G_OFF_B1;
    const float *W2 = p + G_OFF_W2 + (size_t)s->ob * 2 * G_H;
    float o = p[0] * s->own + tempo[s->ob];
    int H = G_H;
    int n = s->n;
    for (int v = 0; v < 2; v++) {
        int kb = s->kb[v];
        const float *w1k = W1 + (size_t)kb * 768 * H;
        const float *b1k = B1 + (size_t)kb * H;
        float *av = a[v];
        for (int j = 0; j < H; j++) av[j] = b1k[j];
        for (int k = 0; k < n; k++) {
            const float *w = w1k + (size_t)s->f[v][k] * H;
            for (int j = 0; j < H; j++) av[j] += w[j];
        }
        const float *w2v = W2 + v * H;
        if (G_ACT == 0) {
            for (int j = 0; j < H; j++) {
                float y = av[j] < 0.0f ? 0.0f : (av[j] > 1.0f ? 1.0f : av[j]);
                o += y * w2v[j];
            }
        } else {
            for (int j = 0; j < H; j++) {
                float y = av[j] < 0.0f ? 0.0f : (av[j] > 1.0f ? 1.0f : av[j]);
                o += (y * y) * w2v[j];
            }
        }
    }
    return o;
}

static inline float back(const float *p, float *g, const Sample *s) {
    float a[2][MAX_H];
    float q = sigmoidf(fwd(p, s, a));
    float d = q - s->y;
    float e = 2.0f * d * q * (1.0f - q);
    g[0] += e * s->own;
    g[G_OFF_TEMPO + s->ob] += e;
    const float *W2 = p + G_OFF_W2 + (size_t)s->ob * 2 * G_H;
    float *gW1 = g + G_OFF_W1;
    float *gB1 = g + G_OFF_B1;
    float *gW2 = g + G_OFF_W2 + (size_t)s->ob * 2 * G_H;
    int H = G_H;
    int n = s->n;
    for (int v = 0; v < 2; v++) {
        int kb = s->kb[v];
        float *gw1k = gW1 + (size_t)kb * 768 * H;
        float *gb1k = gB1 + (size_t)kb * H;
        const float *w2v = W2 + v * H;
        float *gw2v = gW2 + v * H;
        float dh[MAX_H];
        int any = 0;
        for (int j = 0; j < H; j++) {
            float x = a[v][j];
            float y = x < 0.0f ? 0.0f : (x > 1.0f ? 1.0f : x);
            float act = (G_ACT == 0) ? y : (y * y);
            gw2v[j] += e * act;
            float deriv = (x > 0.0f && x < 1.0f) ? ((G_ACT == 0) ? 1.0f : (2.0f * y)) : 0.0f;
            float grad = e * w2v[j] * deriv;
            if (x > G_RNG) grad += PEN * (x - G_RNG);
            else if (x < -G_RNG) grad += PEN * (x + G_RNG);
            dh[j] = grad;
            gb1k[j] += grad;
            if (grad != 0.0f) any = 1;
        }
        if (any) {
            for (int k = 0; k < n; k++) {
                float *w = gw1k + (size_t)s->f[v][k] * H;
                for (int j = 0; j < H; j++) w[j] += dh[j];
            }
        }
    }
    return d * d;
}

static double eval_mse(const float *p, const Sample *arr, size_t n) {
    double sum = 0.0;
    #pragma omp parallel for reduction(+:sum) schedule(static)
    for (int64_t i = 0; i < (int64_t)n; i++) {
        float a[2][MAX_H];
        double d = (double)sigmoidf(fwd(p, &arr[i], a)) - (double)arr[i].y;
        sum += d * d;
    }
    return sum / (double)n;
}

int main(int argc, char **argv) {
    if (argc < 13) {
        fprintf(stderr, "Usage: tr_v2 OUT H ACT(crelu|screlu) OB KB EPOCHS THREADS LR FIXA RNG TEST_BIN TRAIN_BINS...\n");
        return 1;
    }
    const char *out_path = argv[1];
    G_H = atoi(argv[2]);
    if (strcmp(argv[3], "crelu") == 0) G_ACT = 0;
    else if (strcmp(argv[3], "screlu") == 0) G_ACT = 1;
    else { fprintf(stderr, "Bad ACT: %s\n", argv[3]); return 1; }
    G_OB = atoi(argv[4]);
    G_KB = atoi(argv[5]);
    int epochs = atoi(argv[6]);
    int threads = atoi(argv[7]);
    float lr = (float)atof(argv[8]);
    G_FIXA = (float)atof(argv[9]);
    G_RNG = (float)atof(argv[10]);
    if (G_RNG > 0.0f) { G_MAXW = 1.9f; G_MAXO = 1.8f; }
    else { G_RNG = 1e9f; G_MAXW = 1e9f; G_MAXO = 1e9f; }
    const char *test_path = argv[11];

    if (G_H < 1 || G_H > MAX_H || G_OB < 1 || G_OB > MAX_OB || G_KB < 1 || G_KB > MAX_KB) {
        fprintf(stderr, "Invalid dims H=%d OB=%d KB=%d\n", G_H, G_OB, G_KB);
        return 1;
    }
    omp_set_num_threads(threads);

    G_OFF_TEMPO = 1;
    G_OFF_W1 = G_OFF_TEMPO + (size_t)G_OB;
    G_OFF_B1 = G_OFF_W1 + (size_t)G_KB * 768 * G_H;
    G_OFF_W2 = G_OFF_B1 + (size_t)G_KB * G_H;
    G_NP = G_OFF_W2 + (size_t)G_OB * 2 * G_H;

    /* Load held-out test set (never used for training or model selection!) */
    Sample *test = NULL;
    size_t test_cap = 0;
    size_t n_test = load_file(test_path, &test, &test_cap, 0, 0);

    /* Load train files and split g%8==0 as validation */
    Sample *all = NULL;
    size_t all_cap = 0, n_all = 0;
    for (int i = 12; i < argc; i++) {
        n_all = load_file(argv[i], &all, &all_cap, n_all, 1);
    }
    size_t nt = 0;
    for (size_t i = 0; i < n_all; i++) {
        if (!all[i].is_val) {
            Sample tmp = all[nt];
            all[nt++] = all[i];
            all[i] = tmp;
        }
    }
    Sample *val = all + nt;
    size_t nv = n_all - nt;

    /* Print bucket distributions */
    size_t ob_cnt[MAX_OB] = {0}, kb_cnt[MAX_KB] = {0};
    for (size_t i = 0; i < nt; i++) {
        ob_cnt[all[i].ob]++;
        kb_cnt[all[i].kb[0]]++;
        kb_cnt[all[i].kb[1]]++;
    }
    printf("CFG H=%d ACT=%s OB=%d KB=%d NP=%zu train=%zu val=%zu test=%zu thr=%d ep=%d lr=%.4f fixa=%.2f rng=%.2f\n",
           G_H, argv[3], G_OB, G_KB, G_NP, nt, nv, n_test, threads, epochs, lr, G_FIXA, G_RNG);
    printf("OB_CNT:");
    for (int i = 0; i < G_OB; i++) printf(" %zu", ob_cnt[i]);
    printf(" | KB_CNT:");
    for (int i = 0; i < G_KB; i++) printf(" %zu", kb_cnt[i]);
    printf("\n");
    fflush(stdout);

    float *P = (float *)calloc(G_NP, sizeof(float));
    float *m1 = (float *)calloc(G_NP, sizeof(float));
    float *m2 = (float *)calloc(G_NP, sizeof(float));
    float *best = (float *)calloc(G_NP, sizeof(float));
    float **G = (float **)malloc((size_t)threads * sizeof(float *));
    for (int t = 0; t < threads; t++) {
        G[t] = (float *)calloc(G_NP, sizeof(float));
    }
    float *gsum = (float *)calloc(G_NP, sizeof(float));

    uint64_t rng = 0x9E3779B97F4A7C15ULL;
    P[0] = G_FIXA > 0.0f ? G_FIXA : 0.6f;
    float *W1 = P + G_OFF_W1;
    float *B1 = P + G_OFF_B1;
    float *W2 = P + G_OFF_W2;
    for (size_t i = 0; i < (size_t)G_KB * 768 * G_H; i++) {
        double u = (double)(xorshift64(&rng) >> 11) * (1.0 / 9007199254740992.0);
        W1[i] = (float)((u - 0.5) * 0.08);
    }
    for (size_t i = 0; i < (size_t)G_KB * G_H; i++) B1[i] = 0.2f;
    for (size_t i = 0; i < (size_t)G_OB * 2 * G_H; i++) {
        double u = (double)(xorshift64(&rng) >> 11) * (1.0 / 9007199254740992.0);
        W2[i] = (float)((u - 0.5) * 0.2);
    }

    double best_val = 9.0;
    int best_ep = 0;
    long step = 0;
    double t_start = omp_get_wtime();

    for (int ep = 0; ep <= epochs; ep++) {
        double vm = eval_mse(P, val, nv);
        if (vm < best_val) {
            best_val = vm;
            best_ep = ep;
            memcpy(best, P, G_NP * sizeof(float));
        }
        if (ep % 4 == 0 || ep == epochs) {
            double tm = eval_mse(P, test, n_test);
            printf("ep %2d val %.6f test %.6f a %.3f elapsed %.1fs\n",
                   ep, vm, tm, P[0], omp_get_wtime() - t_start);
            fflush(stdout);
        }
        if (ep == epochs) break;

        /* Fisher-Yates shuffle */
        for (size_t i = nt - 1; i > 0; i--) {
            size_t j = (size_t)(xorshift64(&rng) % (i + 1));
            Sample tmp = all[i];
            all[i] = all[j];
            all[j] = tmp;
        }
        float l = lr * 0.5f * (1.0f + cosf(3.14159265f * (float)ep / (float)epochs)) + lr * 0.02f;
        for (size_t b = 0; b + BS <= nt; b += BS) {
            #pragma omp parallel
            {
                int tid = omp_get_thread_num();
                float *gt = G[tid];
                memset(gt, 0, G_NP * sizeof(float));
                #pragma omp for schedule(static)
                for (int i = 0; i < BS; i++) {
                    back(P, gt, &all[b + (size_t)i]);
                }
            }
            step++;
            float c1 = 1.0f - powf(0.9f, (float)step);
            float c2 = 1.0f - powf(0.999f, (float)step);
            float inv_bs = 1.0f / (float)BS;
            #pragma omp parallel for schedule(static)
            for (int64_t i = 0; i < (int64_t)G_NP; i++) {
                float gs = 0.0f;
                for (int t = 0; t < threads; t++) gs += G[t][i];
                gs *= inv_bs;
                m1[i] = 0.9f * m1[i] + 0.1f * gs;
                m2[i] = 0.999f * m2[i] + 0.001f * gs * gs;
                P[i] -= l * (m1[i] / c1) / (sqrtf(m2[i] / c2) + 1e-8f);
            }
            if (G_FIXA > 0.0f) P[0] = G_FIXA;
            for (size_t i = 0; i < (size_t)G_KB * 768 * G_H; i++) {
                if (W1[i] > G_MAXW) W1[i] = G_MAXW;
                else if (W1[i] < -G_MAXW) W1[i] = -G_MAXW;
            }
            for (size_t i = 0; i < (size_t)G_OB * 2 * G_H; i++) {
                if (W2[i] > G_MAXO) W2[i] = G_MAXO;
                else if (W2[i] < -G_MAXO) W2[i] = -G_MAXO;
            }
        }
    }

    double test_best = eval_mse(best, test, n_test);
    double sy = 0.0, sy2 = 0.0;
    for (size_t i = 0; i < n_test; i++) { sy += test[i].y; sy2 += test[i].y * test[i].y; }
    double var = sy2 / (double)n_test - (sy / (double)n_test) * (sy / (double)n_test);
    printf("DONE best_ep=%d best_val=%.6f test_mse=%.6f test_var=%.6f wall=%.1fs\n",
           best_ep, best_val, test_best, var, omp_get_wtime() - t_start);

    FILE *fo = fopen(out_path, "wb");
    if (!fo) { fprintf(stderr, "Cannot write %s\n", out_path); return 1; }
    int32_t hd[6] = {(int32_t)MAGIC_NET_V2, G_H, G_ACT, G_OB, G_KB, 0};
    fwrite(hd, 4, 6, fo);
    fwrite(best, 4, G_NP, fo);
    fclose(fo);

    for (int t = 0; t < threads; t++) free(G[t]);
    free(G); free(gsum); free(P); free(m1); free(m2); free(best);
    free(all); free(test);
    return 0;
}
