/* Exact C quantizer & held-out MSE evaluator for NNUE v2 (no numpy required).
 *
 * Modes:
 *   quant_v2 eval-legacy Q_LEGACY.bin TEST_BIN
 *   quant_v2 quant NET_V2.bin OUT_QV2.bin OUT_LEGACY_OR_DASH TEST_BIN CALIB_BIN
 */

#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAGIC_NET_V2 0x32564E4Eu
#define MAGIC_Q_V2   0x3256514Eu
#define K_CP 360.0

#pragma pack(push, 1)
typedef struct {
    uint8_t c[64];
    uint8_t stm, mass;
    int16_t own, cp;
    uint16_t g;
    uint8_t pad[8];
} Rec;
#pragma pack(pop)

static inline double sigmoid(double x) {
    return 1.0 / (1.0 + exp(-x));
}

static inline int phase_bucket(int phase, int ob) {
    if (ob <= 1) return 0;
    if (ob == 4) return phase <= 6 ? 0 : (phase <= 12 ? 1 : (phase <= 18 ? 2 : 3));
    int b = phase / 3;
    return b > 7 ? 7 : b;
}

static inline int king_bucket(int ksq, int kb, int *mirror_out) {
    if (kb <= 1) { *mirror_out = 0; return 0; }
    int file = ksq & 7;
    int rh = 7 - (ksq >> 3); /* g1.bin is FEN top-down: 0=own back rank (rank 1/8) */
    int m = (file >= 4) ? 7 : 0;
    *mirror_out = m;
    int fm = file ^ m;
    if (kb == 2) return fm >= 2 ? 1 : 0;
    if (kb == 4) return (rh >= 1 ? 2 : 0) + (fm >= 2 ? 1 : 0);
    int rb = (rh == 0) ? 0 : (rh == 1 ? 1 : (rh <= 3 ? 2 : 3));
    return rb * 2 + (fm >= 2 ? 1 : 0);
}

static Rec *load_recs(const char *path, size_t max_n, size_t *out_n) {
    FILE *f = fopen(path, "rb");
    if (!f) { fprintf(stderr, "Cannot open %s\n", path); exit(1); }
    fseek(f, 0, SEEK_END);
    size_t m = (size_t)(ftell(f) / (long)sizeof(Rec));
    rewind(f);
    if (max_n && m > max_n) m = max_n;
    Rec *r = (Rec *)malloc(m * sizeof(Rec));
    m = fread(r, sizeof(Rec), m, f);
    fclose(f);
    *out_n = m;
    return r;
}

static void extract_features(const Rec *r, int ob, int kb, int *out_ob, int kbs[2], int f[2][32], int *out_n) {
    static const int pv[13] = {0, 0, 1, 1, 2, 4, 0, 0, 1, 1, 2, 4, 0};
    int st = r->stm ? 1 : 0;
    int phase = 0, wk = 4, bk = 60;
    for (int q = 0; q < 64; q++) {
        uint8_t pc = r->c[q];
        if (!pc) continue;
        phase += pv[pc];
        if (pc == 6) wk = q;
        else if (pc == 12) bk = q;
    }
    int mir[2];
    kbs[0] = king_bucket(st ? (bk ^ 56) : wk, kb, &mir[0]);
    kbs[1] = king_bucket(st ? wk : (bk ^ 56), kb, &mir[1]);
    *out_ob = phase_bucket(phase, ob);
    int n = 0;
    for (int q = 0; q < 64; q++) {
        uint8_t pc = r->c[q];
        if (!pc) continue;
        int p = (int)pc - 1;
        int bl = p > 5;
        int pt = p % 6;
        if (!st) {
            f[0][n] = p * 64 + (q ^ mir[0]);
            f[1][n] = ((bl ^ 1) * 6 + pt) * 64 + ((q ^ 56) ^ mir[1]);
        } else {
            f[0][n] = ((bl ^ 1) * 6 + pt) * 64 + ((q ^ 56) ^ mir[0]);
            f[1][n] = p * 64 + (q ^ mir[1]);
        }
        n++;
    }
    *out_n = n;
}

static int eval_legacy(const char *q_path, const char *test_path) {
    FILE *f = fopen(q_path, "rb");
    if (!f) { fprintf(stderr, "Cannot open %s\n", q_path); return 1; }
    int32_t hd[3];
    fread(hd, 4, 3, f);
    int H = hd[0], R = hd[1], cst = hd[2];
    int8_t *W = (int8_t *)malloc((size_t)768 * H);
    uint8_t *B1 = (uint8_t *)malloc((size_t)H);
    uint8_t *T = (uint8_t *)malloc((size_t)2 * H * 256);
    fread(W, 1, (size_t)768 * H, f);
    fread(B1, 1, (size_t)H, f);
    fread(T, 1, (size_t)2 * H * 256, f);
    fclose(f);

    size_t n_test = 0;
    Rec *test = load_recs(test_path, 0, &n_test);
    double mse = 0.0, mae = 0.0;
    /* Legacy q_f3_2_0.bin uses FIXA=1.35: (own + D) * a * 4 / 360 */
    const double scale = 1.35 * 4.0 / K_CP;
    for (size_t i = 0; i < n_test; i++) {
        int ob, kbs[2], feat[2][32], nf;
        extract_features(&test[i], 1, 1, &ob, kbs, feat, &nf);
        uint8_t a[2][64];
        for (int v = 0; v < 2; v++) {
            for (int j = 0; j < H; j++) a[v][j] = B1[j];
            for (int k = 0; k < nf; k++) {
                const int8_t *w = W + (size_t)feat[v][k] * H;
                for (int j = 0; j < H; j++) a[v][j] = (uint8_t)(a[v][j] + w[j]);
            }
        }
        int s = cst;
        for (int j = 0; j < H; j++) {
            s += T[(0 * H + j) * 256 + a[0][j]];
            s += T[(1 * H + j) * 256 + a[1][j]];
        }
        int D = (s >= 0) ? ((s + R / 2) / R) : -((-s + R / 2) / R);
        double q = sigmoid((double)(test[i].own + D) * scale);
        double y = sigmoid((double)test[i].cp / K_CP);
        double d = q - y;
        mse += d * d;
        mae += fabs(d);
    }
    printf("LEGACY %s: H=%d R=%d cst=%d n=%zu test_mse=%.6f test_mae=%.5f\n",
           q_path, H, R, cst, n_test, mse / n_test, mae / n_test);
    free(W); free(B1); free(T); free(test);
    return 0;
}

static int run_quant(const char *net_path, const char *out_v2, const char *out_leg,
                     const char *test_path, const char *cal_path) {
    FILE *f = fopen(net_path, "rb");
    if (!f) { fprintf(stderr, "Cannot open %s\n", net_path); return 1; }
    int32_t hd[6];
    fread(hd, 4, 6, f);
    if ((uint32_t)hd[0] != MAGIC_NET_V2) { fprintf(stderr, "Bad magic in %s\n", net_path); return 1; }
    int H = hd[1], ACT = hd[2], OB = hd[3], KB = hd[4];
    size_t off_t = 1;
    size_t off_w1 = off_t + (size_t)OB;
    size_t off_b1 = off_w1 + (size_t)KB * 768 * H;
    size_t off_w2 = off_b1 + (size_t)KB * H;
    size_t np = off_w2 + (size_t)OB * 2 * H;
    float *P = (float *)malloc(np * 4);
    fread(P, 4, np, f);
    fclose(f);

    double a = P[0];
    const float *tempo = P + off_t;
    const float *W1 = P + off_w1;
    const float *B1 = P + off_b1;
    const float *W2 = P + off_w2;

    size_t n_test = 0, n_cal = 0;
    Rec *test = load_recs(test_path, 0, &n_test);
    Rec *cal = load_recs(cal_path, 100000, &n_cal);

    /* Float MSE on test */
    double f_mse = 0.0, max_w1 = 0.0, max_w2 = 0.0;
    for (size_t i = 0; i < (size_t)KB * 768 * H; i++) if (fabs(W1[i]) > max_w1) max_w1 = fabs(W1[i]);
    for (size_t i = 0; i < (size_t)OB * 2 * H; i++) if (fabs(W2[i]) > max_w2) max_w2 = fabs(W2[i]);
    for (size_t i = 0; i < n_test; i++) {
        int ob, kbs[2], feat[2][32], nf;
        extract_features(&test[i], OB, KB, &ob, kbs, feat, &nf);
        double o = a * ((double)test[i].own / 0.25 / K_CP) + tempo[ob];
        for (int v = 0; v < 2; v++) {
            const float *w1k = W1 + (size_t)kbs[v] * 768 * H;
            const float *b1k = B1 + (size_t)kbs[v] * H;
            const float *w2v = W2 + ((size_t)ob * 2 + v) * H;
            for (int j = 0; j < H; j++) {
                double acc = b1k[j];
                for (int k = 0; k < nf; k++) acc += w1k[(size_t)feat[v][k] * H + j];
                double y = acc < 0.0 ? 0.0 : (acc > 1.0 ? 1.0 : acc);
                o += (ACT ? y * y : y) * w2v[j];
            }
        }
        double d = sigmoid(o) - sigmoid((double)test[i].cp / K_CP);
        f_mse += d * d;
    }
    f_mse /= (double)n_test;

    /* Auto-select max integer scale s in {48..16} with |q|<=127 and overflow <0.005% */
    static const int scales[] = {48, 44, 40, 38, 36, 34, 32, 30, 28, 24, 20, 16};
    int best_s = 16;
    double best_ovf = 999.0;
    int best_wovf = 0, best_amin = 0, best_amax = 0;
    for (int si = 0; si < (int)(sizeof(scales) / sizeof(scales[0])); si++) {
        int s = scales[si];
        int w_ovf = 0;
        for (size_t i = 0; i < (size_t)KB * 768 * H; i++) {
            int q = (int)lrint((double)W1[i] * s);
            if (q > 127 || q < -127) w_ovf++;
        }
        if (w_ovf > 0) continue;
        size_t tot_acc = 0, ovf_acc = 0;
        int amin = 99999, amax = -99999;
        for (size_t i = 0; i < n_cal; i += 2) {
            int ob, kbs[2], feat[2][32], nf;
            extract_features(&cal[i], OB, KB, &ob, kbs, feat, &nf);
            for (int v = 0; v < 2; v++) {
                const float *w1k = W1 + (size_t)kbs[v] * 768 * H;
                const float *b1k = B1 + (size_t)kbs[v] * H;
                for (int j = 0; j < H; j++) {
                    int acc = (int)lrint((double)b1k[j] * s);
                    for (int k = 0; k < nf; k++) acc += (int)lrint((double)w1k[(size_t)feat[v][k] * H + j] * s);
                    if (acc < amin) amin = acc;
                    if (acc > amax) amax = acc;
                    if (acc < -128 || acc > 127) ovf_acc++;
                    tot_acc++;
                }
            }
        }
        double ovf_pct = 100.0 * (double)ovf_acc / (double)tot_acc;
        best_s = s; best_ovf = ovf_pct; best_wovf = w_ovf; best_amin = amin; best_amax = amax;
        if (ovf_pct < 0.005) break;
    }
    int S = best_s;
    size_t n_w1 = (size_t)KB * 768 * H;
    size_t n_b1 = (size_t)KB * H;
    int8_t *qW = (int8_t *)malloc(n_w1);
    uint8_t *qB = (uint8_t *)malloc(n_b1);
    for (size_t i = 0; i < n_w1; i++) {
        int v = (int)lrint((double)W1[i] * S);
        if (v > 127) v = 127;
        if (v < -127) v = -127;
        qW[i] = (int8_t)v;
    }
    for (size_t i = 0; i < n_b1; i++) {
        int v = (int)lrint((double)B1[i] * S);
        qB[i] = (uint8_t)(v & 255);
    }

    /* Engine score scale (matches quant.py: SC = 90 / a) */
    double SC = 90.0 / a;
    double w2_eng_max = max_w2 * SC;
    int R = 1;
    while (R < 16 && (double)(R * 2) * w2_eng_max <= 255.0) R *= 2;
    /* Also verify rounded table range fits in uint8 [0..255] */
    uint8_t *T = (uint8_t *)malloc((size_t)OB * 2 * H * 256);
    int32_t cst[8] = {0};
    for (;; R = (R > 1 ? R / 2 : 1)) {
        int ok = 1;
        for (int ob = 0; ob < OB && ok; ob++) {
            double base_sum = 0.0;
            for (int v = 0; v < 2 && ok; v++) {
                for (int j = 0; j < H && ok; j++) {
                    double tmp[256];
                    double tmin = 1e18, tmax = -1e18;
                    for (int bx = 0; bx < 256; bx++) {
                        int x = bx > 127 ? bx - 256 : bx;
                        double y = (double)x / (double)S;
                        if (y < 0.0) y = 0.0;
                        if (y > 1.0) y = 1.0;
                        double act = ACT ? y * y : y;
                        double val = rint(act * (double)W2[((size_t)ob * 2 + v) * H + j] * SC * (double)R);
                        tmp[bx] = val;
                        if (val < tmin) tmin = val;
                        if (val > tmax) tmax = val;
                    }
                    double span = tmax - tmin;
                    if (span > 255.0) { ok = 0; break; }
                    base_sum += -tmin;
                    uint8_t *dst = T + (((size_t)ob * 2 + v) * H + j) * 256;
                    for (int bx = 0; bx < 256; bx++) dst[bx] = (uint8_t)(int)lrint(tmp[bx] - tmin);
                }
            }
            cst[ob] = (int32_t)lrint((double)tempo[ob] * SC * (double)R - base_sum);
        }
        if (ok || R == 1) break;
    }

    /* Evaluate quantized int8 LUT MSE on held-out test set */
    double q_mse = 0.0, d_sq = 0.0, d_max = 0.0;
    const double eng_to_logit = a * 4.0 / K_CP;
    for (size_t i = 0; i < n_test; i++) {
        int ob, kbs[2], feat[2][32], nf;
        extract_features(&test[i], OB, KB, &ob, kbs, feat, &nf);
        uint8_t acc[2][64];
        for (int v = 0; v < 2; v++) {
            const int8_t *wk = qW + (size_t)kbs[v] * 768 * H;
            const uint8_t *bk = qB + (size_t)kbs[v] * H;
            for (int j = 0; j < H; j++) acc[v][j] = bk[j];
            for (int k = 0; k < nf; k++) {
                const int8_t *w = wk + (size_t)feat[v][k] * H;
                for (int j = 0; j < H; j++) acc[v][j] = (uint8_t)(acc[v][j] + w[j]);
            }
        }
        int s = cst[ob];
        for (int j = 0; j < H; j++) {
            s += T[(((size_t)ob * 2 + 0) * H + j) * 256 + acc[0][j]];
            s += T[(((size_t)ob * 2 + 1) * H + j) * 256 + acc[1][j]];
        }
        int D = (int)floor((double)(s) / (double)R + 0.5);
        double q = sigmoid((double)(test[i].own + D) * eng_to_logit);
        double y = sigmoid((double)test[i].cp / K_CP);
        double d = q - y;
        q_mse += d * d;
        /* quantization delta vs float */
        double o_f = a * ((double)test[i].own / 0.25 / K_CP) + tempo[ob];
        double nn_f = 0.0;
        for (int v = 0; v < 2; v++) {
            const float *w1k = W1 + (size_t)kbs[v] * 768 * H;
            const float *b1k = B1 + (size_t)kbs[v] * H;
            const float *w2v = W2 + ((size_t)ob * 2 + v) * H;
            for (int j = 0; j < H; j++) {
                double ac = b1k[j];
                for (int k = 0; k < nf; k++) ac += w1k[(size_t)feat[v][k] * H + j];
                double yy = ac < 0.0 ? 0.0 : (ac > 1.0 ? 1.0 : ac);
                nn_f += (ACT ? yy * yy : yy) * w2v[j];
            }
        }
        double df = (double)D - (nn_f + tempo[ob]) * SC;
        d_sq += df * df;
        if (fabs(df) > d_max) d_max = fabs(df);
        (void)o_f;
    }
    q_mse /= (double)n_test;
    size_t ram_kb = (n_w1 + n_b1 + (size_t)OB * 2 * H * 256) / 1024;
    printf("QUANT %s: H=%d ACT=%s OB=%d KB=%d a=%.3f s=%d R=%d acc=[%d,%d] ovf=%.4f%% wovf=%d maxW1=%.2f maxW2e=%.0f "
           "float_mse=%.6f q_mse=%.6f dq_mse=%+.6f rmsD=%.2f maxD=%.0f ram=%zuKiB\n",
           out_v2, H, ACT ? "screlu" : "crelu", OB, KB, a, S, R, best_amin, best_amax, best_ovf, best_wovf,
           max_w1, w2_eng_max, f_mse, q_mse, q_mse - f_mse, sqrt(d_sq / n_test), d_max, ram_kb);

    FILE *fo = fopen(out_v2, "wb");
    if (!fo) { fprintf(stderr, "Cannot write %s\n", out_v2); return 1; }
    int32_t qhd[6] = {(int32_t)MAGIC_Q_V2, H, ACT, OB, KB, R};
    fwrite(qhd, 4, 6, fo);
    fwrite(cst, 4, (size_t)OB, fo);
    fwrite(qW, 1, n_w1, fo);
    fwrite(qB, 1, n_b1, fo);
    fwrite(T, 1, (size_t)OB * 2 * H * 256, fo);
    fclose(fo);

    if (strcmp(out_leg, "-") != 0 && OB == 1 && KB == 1) {
        FILE *fl = fopen(out_leg, "wb");
        if (!fl) { fprintf(stderr, "Cannot write %s\n", out_leg); return 1; }
        int32_t lhd[3] = {H, R, cst[0]};
        fwrite(lhd, 4, 3, fl);
        fwrite(qW, 1, n_w1, fl);
        fwrite(qB, 1, n_b1, fl);
        fwrite(T, 1, (size_t)2 * H * 256, fl);
        fclose(fl);
        printf("WROTE LEGACY %s (R=%d, cst=%d)\n", out_leg, R, cst[0]);
    }
    free(P); free(qW); free(qB); free(T); free(test); free(cal);
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 4) {
        fprintf(stderr, "Usage: quant_v2 eval-legacy Q.bin TEST.bin | quant NET.bin OUT_QV2.bin OUT_LEG|- TEST.bin CAL.bin\n");
        return 1;
    }
    if (strcmp(argv[1], "eval-legacy") == 0) {
        return eval_legacy(argv[2], argv[3]);
    }
    if (strcmp(argv[1], "quant") == 0 && argc == 7) {
        return run_quant(argv[2], argv[3], argv[4], argv[5], argv[6]);
    }
    fprintf(stderr, "Bad args\n");
    return 1;
}
