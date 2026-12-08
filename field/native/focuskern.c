/* SPDX-License-Identifier: GPL-3.0-or-later */
/* focuskern: compiled kernels for field/focus_abs.py and field/sharp.py (optional).
 *
 * Every function reproduces the numpy code it replaces operation for operation, so the
 * results are bit-identical to the pure-numpy path (field/native.py checks this on load
 * and falls back to numpy on any mismatch):
 *   - fk_gblur_f32 / fk_gblur_f64: focus_abs._gblur, a separable Gaussian with edge
 *     padding. numpy computes sum(k[i] * p[:, i:i + W]) left to right in float64 (the
 *     kernel is a float64 array, so a float32 image is promoted), first over the columns,
 *     then over the rows. The same sums are done here in the same order.
 *   - fk_local_range_f32: sharp.local_range on a float32 image (2x2 binning, running
 *     max / min over kb samples per axis with edge clamping, expansion back to full size).
 *   - fk_run_u8: sharp._run on uint8 with np.maximum / np.minimum (used by focus_abs._morph).
 *   - fk_luma_mhc_u16: rawcrop.luma, from the uint16 mosaic window to the float32 luma in one pass: black
 *     subtraction, clamp and gain in float32, the Malvar-He-Cutler demosaic of rawcrop._demosaic (each filter
 *     only on the sites that use it; the taps are added to 0.0f in the order of rawcrop's tap lists, every
 *     product rounded to float32 first) and the luma weights.
 *   - fk_box_resample_u8: PIL's Image.BOX resize of a uint8 grey image converted to 'F' (Pillow's Resample.c maths:
 *     the same coefficients, double sums stored to float), for the preview descriptors gdesc and bdesc.
 *   - fk_demosaic_mhc_f32: rawcrop._demosaic on a float32 white-balanced mosaic (the same filters and tap order), for
 *     the numpy RAW render and the Pair Rating crops (rawcrop.demosaic).
 *
 * Build (see docs/INSTALL.md):
 *   Linux / macOS:  cc -O3 -shared -fPIC -ffp-contract=off -o field/native/libfocuskern.so field/native/focuskern.c
 *   Windows (MSVC): cl /O2 /fp:precise /LD field\native\focuskern.c /Fe:field\native\focuskern.dll
 *   or CMake:       cmake -S field/native -B field/native/build && cmake --build field/native/build --config Release
 * -ffp-contract=off matters: a fused multiply-add rounds differently from numpy's separate
 * multiply and add. Vectorisation (-O3, -march=native) does not change the results.
 */
#include <math.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#define KERN_API __declspec(dllexport)
#else
#define KERN_API __attribute__((visibility("default")))
#endif

#if defined(__clang__)
#pragma STDC FP_CONTRACT OFF
#endif

#define FOCUSKERN_VERSION 1

KERN_API int fk_version(void) { return FOCUSKERN_VERSION; }

static int clampi(int v, int lo, int hi) { return v < lo ? lo : (v > hi ? hi : v); }

/* Both passes keep a block of XB outputs in registers while they run over the taps; every
 * output is still 0.0 + k[0] * v[0] + k[1] * v[1] + ... added left to right, as numpy does. */
#define XB 32

/* horizontal pass of one row: t[x] = sum_i k[i] * p[x + i], p = row padded by r (edge values) */
static void hpass(const double *p, int W, const double *k, int r, double *t)
{
    int n = 2 * r + 1, x = 0;
    for (; x + XB <= W; x += XB) {
        double acc[XB];
        for (int j = 0; j < XB; j++)
            acc[j] = 0.0;
        for (int i = 0; i < n; i++) {
            double ki = k[i];
            const double *q = p + x + i;
            for (int j = 0; j < XB; j++)
                acc[j] += ki * q[j];
        }
        memcpy(t + x, acc, sizeof acc);
    }
    for (; x < W; x++) {
        double a = 0.0;
        for (int i = 0; i < n; i++)
            a += k[i] * p[x + i];
        t[x] = a;
    }
}

/* vertical pass: dst row y = sum_i k[i] * t[clamp(y + i - r)] */
static int vpass(const double *t, int H, int W, const double *k, int r, double *dst)
{
    int n = 2 * r + 1;
    const double **rows = (const double **)malloc(sizeof(double *) * (size_t)n);
    if (!rows)
        return -2;
    for (int y = 0; y < H; y++) {
        double *o = dst + (size_t)y * W;
        for (int i = 0; i < n; i++)
            rows[i] = t + (size_t)clampi(y + i - r, 0, H - 1) * W;
        int x = 0;
        for (; x + XB <= W; x += XB) {
            double acc[XB];
            for (int j = 0; j < XB; j++)
                acc[j] = 0.0;
            for (int i = 0; i < n; i++) {
                double ki = k[i];
                const double *q = rows[i] + x;
                for (int j = 0; j < XB; j++)
                    acc[j] += ki * q[j];
            }
            memcpy(o + x, acc, sizeof acc);
        }
        for (; x < W; x++) {
            double a = 0.0;
            for (int i = 0; i < n; i++)
                a += k[i] * rows[i][x];
            o[x] = a;
        }
    }
    free((void *)rows);
    return 0;
}

/* focus_abs._gblur on a float64 image; k: 2r+1 taps (the normalised kernel from Python). 0 = ok */
KERN_API int fk_gblur_f64(const double *src, int H, int W, const double *k, int r, double *dst)
{
    if (H <= 0 || W <= 0 || r < 0)
        return -1;
    double *t = (double *)malloc(sizeof(double) * (size_t)H * W);
    double *p = (double *)malloc(sizeof(double) * (size_t)(W + 2 * r));
    if (!t || !p) {
        free(t);
        free(p);
        return -2;
    }
    for (int y = 0; y < H; y++) {
        const double *s = src + (size_t)y * W;
        for (int i = 0; i < r; i++) {
            p[i] = s[0];
            p[r + W + i] = s[W - 1];
        }
        memcpy(p + r, s, sizeof(double) * W);
        hpass(p, W, k, r, t + (size_t)y * W);
    }
    int rc = vpass(t, H, W, k, r, dst);
    free(t);
    free(p);
    return rc;
}

/* the same on a float32 image (numpy promotes it to float64 in k[i] * p) */
KERN_API int fk_gblur_f32(const float *src, int H, int W, const double *k, int r, double *dst)
{
    if (H <= 0 || W <= 0 || r < 0)
        return -1;
    double *t = (double *)malloc(sizeof(double) * (size_t)H * W);
    double *p = (double *)malloc(sizeof(double) * (size_t)(W + 2 * r));
    if (!t || !p) {
        free(t);
        free(p);
        return -2;
    }
    for (int y = 0; y < H; y++) {
        const float *s = src + (size_t)y * W;
        for (int i = 0; i < r; i++) {
            p[i] = (double)s[0];
            p[r + W + i] = (double)s[W - 1];
        }
        for (int x = 0; x < W; x++)
            p[r + x] = (double)s[x];
        hpass(p, W, k, r, t + (size_t)y * W);
    }
    int rc = vpass(t, H, W, k, r, dst);
    free(t);
    free(p);
    return rc;
}

/* sharp._run along one axis of a 2-D float32 array: running max (mx = 1) or min over a
 * centred window of k samples, edges clamped. max/min are exact, so any evaluation order
 * gives numpy's result; this is the direct O(k) form over a clamped window. */
static void run_f32(const float *a, int H, int W, int k, int axis, int mx, float *out)
{
    int r = k / 2;
    if (axis == 1) {
        for (int y = 0; y < H; y++) {
            const float *s = a + (size_t)y * W;
            float *o = out + (size_t)y * W;
            for (int x = 0; x < W; x++) {
                int lo = x - r, hi = x - r + k - 1;
                float v = s[clampi(lo, 0, W - 1)];
                for (int j = lo + 1; j <= hi; j++) {
                    float w = s[clampi(j, 0, W - 1)];
                    v = mx ? (w > v ? w : v) : (w < v ? w : v);
                }
                o[x] = v;
            }
        }
    } else {
        for (int y = 0; y < H; y++) {
            float *o = out + (size_t)y * W;
            memcpy(o, a + (size_t)clampi(y - r, 0, H - 1) * W, sizeof(float) * W);
            for (int j = y - r + 1; j <= y - r + k - 1; j++) {
                const float *s = a + (size_t)clampi(j, 0, H - 1) * W;
                if (mx) {
                    for (int x = 0; x < W; x++)
                        o[x] = s[x] > o[x] ? s[x] : o[x];
                } else {
                    for (int x = 0; x < W; x++)
                        o[x] = s[x] < o[x] ? s[x] : o[x];
                }
            }
        }
    }
}

/* sharp.local_range(y, k) on float32 y (H x W) -> out (H x W), float32. 0 = ok.
 * numpy: b = 0.25 * (a00 + a10 + a01 + a11) (float32, left to right); kb = max(3, k // 2 | 1);
 * r = max_kb(max_kb(b, 0), 1) - min_kb(min_kb(b, 0), 1); repeat 2x per axis; pad with edge values. */
KERN_API int fk_local_range_f32(const float *y, int H, int W, int k, float *out)
{
    int h = H / 2, w = W / 2;
    if (h <= 0 || w <= 0)
        return -1;
    int kb = (k / 2) | 1;
    if (kb < 3)
        kb = 3;
    size_t n = (size_t)h * w;
    float *b = (float *)malloc(sizeof(float) * n * 3);
    if (!b)
        return -2;
    float *t = b + n, *u = b + 2 * n;
    for (int i = 0; i < h; i++) {
        const float *r0 = y + (size_t)(2 * i) * W, *r1 = r0 + W;
        float *o = b + (size_t)i * w;
        for (int j = 0; j < w; j++) {
            float s = r0[2 * j] + r1[2 * j];
            s = s + r0[2 * j + 1];
            s = s + r1[2 * j + 1];
            o[j] = 0.25f * s;
        }
    }
    run_f32(b, h, w, kb, 0, 1, t);
    run_f32(t, h, w, kb, 1, 1, u);          /* u = max */
    run_f32(b, h, w, kb, 0, 0, t);
    run_f32(t, h, w, kb, 1, 0, b);          /* b = min (b no longer needed) */
    for (size_t i = 0; i < n; i++)
        u[i] = u[i] - b[i];
    for (int Y = 0; Y < H; Y++) {
        const float *s = u + (size_t)(Y / 2 < h ? Y / 2 : h - 1) * w;
        float *o = out + (size_t)Y * W;
        for (int X = 0; X < W; X++)
            o[X] = s[X / 2 < w ? X / 2 : w - 1];
    }
    free(b);
    return 0;
}

/* sharp._run on a 2-D uint8 array along axis (0 rows, 1 columns), mx = 1 np.maximum else np.minimum.
 * van Herk / Gil-Werman: O(1) comparisons per sample. 0 = ok */
KERN_API int fk_run_u8(const unsigned char *a, int H, int W, int k, int axis, int mx, unsigned char *out)
{
    if (H <= 0 || W <= 0 || k < 1)
        return -1;
    int r = k / 2;
    int L = axis == 0 ? H : W;           /* samples along the axis */
    int M = axis == 0 ? W : H;           /* lines */
    int P = L + k - 1;                   /* padded length */
    int nb = (P + k - 1) / k;
    unsigned char *pad = (unsigned char *)malloc((size_t)nb * k * 3);
    if (!pad)
        return -2;
    unsigned char *g = pad + (size_t)nb * k, *hh = g + (size_t)nb * k;
    for (int m = 0; m < M; m++) {
        for (int i = 0; i < nb * k; i++) {
            int j = clampi(i - r, 0, L - 1);
            pad[i] = axis == 0 ? a[(size_t)j * W + m] : a[(size_t)m * W + j];
        }
        for (int s = 0; s < nb * k; s += k) {
            g[s] = pad[s];
            for (int i = s + 1; i < s + k; i++)
                g[i] = mx ? (pad[i] > g[i - 1] ? pad[i] : g[i - 1]) : (pad[i] < g[i - 1] ? pad[i] : g[i - 1]);
            hh[s + k - 1] = pad[s + k - 1];
            for (int i = s + k - 2; i >= s; i--)
                hh[i] = mx ? (pad[i] > hh[i + 1] ? pad[i] : hh[i + 1]) : (pad[i] < hh[i + 1] ? pad[i] : hh[i + 1]);
        }
        for (int x = 0; x < L; x++) {
            unsigned char u = hh[x], v = g[x + k - 1];
            unsigned char o = mx ? (u > v ? u : v) : (u < v ? u : v);
            if (axis == 0)
                out[(size_t)x * W + m] = o;
            else
                out[(size_t)m * W + x] = o;
        }
    }
    free(pad);
    return 0;
}


/* ---- rawcrop.luma ----------------------------------------------------------------------------
 * Malvar-He-Cutler filters on the float32 white-balanced mosaic. p points at the centre site, s is the row
 * stride. Each function adds weight * sample to o = 0.0f tap by tap in the order of the tap lists in
 * field/rawcrop.py (_G_AT_RB, _C_AT_G_ROW, _C_AT_G_COL, _C_AT_C); the weights are exact in float32. */
#define TAP(w, q) o += (w) * (q)

static inline float g_at_rb(const float *p, int s)
{
    float o = 0.0f;
    TAP(0.5f, p[0]);
    TAP(0.25f, p[-s]);
    TAP(0.25f, p[s]);
    TAP(0.25f, p[-1]);
    TAP(0.25f, p[1]);
    TAP(-0.125f, p[-2 * s]);
    TAP(-0.125f, p[2 * s]);
    TAP(-0.125f, p[-2]);
    TAP(-0.125f, p[2]);
    return o;
}

static inline float c_at_g_row(const float *p, int s)
{
    float o = 0.0f;
    TAP(0.625f, p[0]);
    TAP(0.5f, p[-1]);
    TAP(0.5f, p[1]);
    TAP(-0.125f, p[-2]);
    TAP(-0.125f, p[2]);
    TAP(0.0625f, p[-2 * s]);
    TAP(0.0625f, p[2 * s]);
    TAP(-0.125f, p[-s - 1]);
    TAP(-0.125f, p[-s + 1]);
    TAP(-0.125f, p[s - 1]);
    TAP(-0.125f, p[s + 1]);
    return o;
}

static inline float c_at_g_col(const float *p, int s)
{
    float o = 0.0f;
    TAP(0.625f, p[0]);
    TAP(0.5f, p[-s]);
    TAP(0.5f, p[s]);
    TAP(-0.125f, p[-2 * s]);
    TAP(-0.125f, p[2 * s]);
    TAP(0.0625f, p[-2]);
    TAP(0.0625f, p[2]);
    TAP(-0.125f, p[-s - 1]);
    TAP(-0.125f, p[s - 1]);
    TAP(-0.125f, p[-s + 1]);
    TAP(-0.125f, p[s + 1]);
    return o;
}

static inline float c_at_c(const float *p, int s)
{
    float o = 0.0f;
    TAP(0.75f, p[0]);
    TAP(0.25f, p[-s - 1]);
    TAP(0.25f, p[-s + 1]);
    TAP(0.25f, p[s - 1]);
    TAP(0.25f, p[s + 1]);
    TAP(-0.1875f, p[-2 * s]);
    TAP(-0.1875f, p[2 * s]);
    TAP(-0.1875f, p[-2]);
    TAP(-0.1875f, p[2]);
    return o;
}

/* one row of output sites x = px, px + 2, ... of one phase. mode 0: G site in a row that holds red (R = row filter,
 * B = column filter); 1: G site in a row without red (R = column filter, B = row filter); 2: R site; 3: B site.
 * m: float mosaic with the 2-sample pad, already at the row's centre site (p = m + x); out: luma row. */
#define LUMA_ROW(MODE)                                                                                                 \
    for (int x = px; x < w; x += 2) {                                                                                  \
        const float *p = m + x;                                                                                        \
        float r, g, b;                                                                                                 \
        if (MODE == 0 || MODE == 1) {                                                                                  \
            float rw = c_at_g_row(p, s), cl = c_at_g_col(p, s);                                                        \
            g = p[0];                                                                                                  \
            r = MODE == 0 ? rw : cl;                                                                                   \
            b = MODE == 0 ? cl : rw;                                                                                   \
        } else {                                                                                                       \
            float cc = c_at_c(p, s);                                                                                   \
            g = g_at_rb(p, s);                                                                                         \
            r = MODE == 2 ? p[0] : cc;                                                                                 \
            b = MODE == 2 ? cc : p[0];                                                                                 \
        }                                                                                                              \
        out[x] = wy[0] * r + wy[1] * g + wy[2] * b;                                                                    \
    }

static void luma_row(int mode, const float *m, int s, int w, int px, const float *wy, float *out)
{
    switch (mode) {
    case 0:
        LUMA_ROW(0)
        break;
    case 1:
        LUMA_ROW(1)
        break;
    case 2:
        LUMA_ROW(2)
        break;
    default:
        LUMA_ROW(3)
        break;
    }
}

/* win: uint16 mosaic (h + 4) x (w + 4), row stride ws samples; cw[4]: colour index (0 R, 1 G, 2 B) of the window pixel
 * (y, x) at cw[2 * (y & 1) + (x & 1)]; bk / gain / wy: float32 black level and gain per colour, luma weights.
 * Writes the h x w float32 luma. Returns 0, or -1 on bad arguments, -2 when out of memory. */
KERN_API int fk_luma_mhc_u16(const unsigned short *win, long ws, int h, int w, const int *cw, const float *bk,
                             const float *gain, const float *wy, float *out)
{
    const int pad = 2;
    if (!win || !cw || !bk || !gain || !wy || !out || h < 1 || w < 1)
        return -1;
    for (int i = 0; i < 4; i++)
        if (cw[i] < 0 || cw[i] > 2)
            return -1;
    int H = h + 2 * pad, W = w + 2 * pad;
    float *m = (float *)malloc((size_t)H * W * sizeof(float));
    if (!m)
        return -2;
    for (int y = 0; y < H; y++) {
        const unsigned short *src = win + (size_t)y * ws;
        float *dst = m + (size_t)y * W;
        for (int px = 0; px < 2; px++) {
            int c = cw[2 * (y & 1) + px];
            float b = bk[c], g = gain[c];
            for (int x = px; x < W; x += 2) {
                float v = (float)src[x] - b;
                v = v > 0.0f ? v : 0.0f;
                dst[x] = v * g;
            }
        }
    }
    for (int y = 0; y < h; y++) {
        int py = y & 1;
        const float *row = m + (size_t)(y + pad) * W + pad;
        /* red in this row: any window column of window row y + pad (same parity as y, since pad is even) */
        int has_red = cw[2 * py] == 0 || cw[2 * py + 1] == 0;
        for (int px = 0; px < 2 && px < w; px++) {
            int k = cw[2 * py + px];
            int mode = k == 1 ? (has_red ? 0 : 1) : (k == 0 ? 2 : 3);
            luma_row(mode, row, W, w, px, wy, out + (size_t)y * w);
        }
    }
    free(m);
    return 0;
}

/* rawcrop._demosaic: m: float32 white-balanced mosaic (h + 4) x (w + 4) with the 2-sample pad, row stride ms floats;
 * cw[4]: colour index (0 R, 1 G, 2 B) of the mosaic pixel (y, x) at cw[2 * (y & 1) + (x & 1)]. Writes R, G, B as three
 * h x w float32 planes one after the other in out (3 h w floats), the same values as numpy: each filter only on the sites
 * that use it, the taps added to 0.0f in rawcrop's order. Returns 0, or -1 on bad arguments. */
KERN_API int fk_demosaic_mhc_f32(const float *m, long ms, int h, int w, const int *cw, float *out)
{
    const int pad = 2;
    if (!m || !cw || !out || h < 1 || w < 1 || ms < w + 2 * pad)
        return -1;
    for (int i = 0; i < 4; i++)
        if (cw[i] < 0 || cw[i] > 2)
            return -1;
    const int s = (int)ms;
    float *R = out, *G = out + (size_t)h * w, *B = out + 2 * (size_t)h * w;
    for (int y = 0; y < h; y++) {
        const int py = y & 1;
        const float *row = m + (size_t)(y + pad) * ms + pad;
        const int has_red = cw[2 * py] == 0 || cw[2 * py + 1] == 0;
        float *r = R + (size_t)y * w, *g = G + (size_t)y * w, *b = B + (size_t)y * w;
        for (int px = 0; px < 2 && px < w; px++) {
            const int k = cw[2 * py + px];
            for (int x = px; x < w; x += 2) {
                const float *p = row + x;
                if (k == 1) {
                    const float rw = c_at_g_row(p, s), cl = c_at_g_col(p, s);
                    g[x] = p[0];
                    r[x] = has_red ? rw : cl;
                    b[x] = has_red ? cl : rw;
                } else {
                    const float cc = c_at_c(p, s);
                    g[x] = g_at_rb(p, s);
                    r[x] = k == 0 ? p[0] : cc;
                    b[x] = k == 0 ? cc : p[0];
                }
            }
        }
    }
    return 0;
}

/* Pillow's BOX resample (src/libImaging/Resample.c: precompute_coeffs with box_filter, then the horizontal pass and the
 * vertical pass of the FLOAT32 branches, double accumulators stored to float) of a uint8 grey image as PIL computes it
 * on Image.fromarray(src).convert('F').resize((ow, oh), Image.BOX, box): the same coefficients and the same sums, so the
 * result equals PIL's. src: H x W uint8, row stride ss bytes; b0..b3: the box (x0, y0, x1, y1) as PIL's float; out:
 * oh x ow float32. Returns 0, -1 on bad arguments, -2 when out of memory. */
static double box_w(double x) { return (x > -0.5 && x <= 0.5) ? 1.0 : 0.0; }

static int box_coeffs(int in_size, float in0, float in1, int out_size, int **boundsp, double **kkp)
{
    double scale, filterscale, support;
    filterscale = scale = (double)(in1 - in0) / out_size;
    if (filterscale < 1.0)
        filterscale = 1.0;
    support = 0.5 * filterscale;
    int ksize = (int)ceil(support) * 2 + 1;
    double *kk = (double *)malloc((size_t)out_size * ksize * sizeof(double));
    int *bounds = (int *)malloc((size_t)out_size * 2 * sizeof(int));
    if (!kk || !bounds) {
        free(kk);
        free(bounds);
        return 0;
    }
    for (int xx = 0; xx < out_size; xx++) {
        double center = in0 + (xx + 0.5) * scale, ww = 0.0, ss = 1.0 / filterscale;
        int xmin = (int)(center - support + 0.5);
        if (xmin < 0)
            xmin = 0;
        int xmax = (int)(center + support + 0.5);
        if (xmax > in_size)
            xmax = in_size;
        xmax -= xmin;
        double *k = &kk[(size_t)xx * ksize];
        int x;
        for (x = 0; x < xmax; x++) {
            double w = box_w((x + xmin - center + 0.5) * ss);
            k[x] = w;
            ww += w;
        }
        for (x = 0; x < xmax; x++)
            if (ww != 0.0)
                k[x] /= ww;
        for (; x < ksize; x++)
            k[x] = 0;
        bounds[xx * 2] = xmin;
        bounds[xx * 2 + 1] = xmax;
    }
    *boundsp = bounds;
    *kkp = kk;
    return ksize;
}

KERN_API int fk_box_resample_u8(const unsigned char *src, long ss, int H, int W, float b0, float b1, float b2, float b3,
                                int ow, int oh, float *out)
{
    if (!src || !out || H < 1 || W < 1 || ow < 1 || oh < 1 || ss < W)
        return -1;
    int need_h = ow != W || b0 != 0.0f || b2 != (float)ow;
    int need_v = oh != H || b1 != 0.0f || b3 != (float)oh;
    int *bh = NULL, *bv = NULL;
    double *kh = NULL, *kv = NULL;
    int ksh = box_coeffs(W, b0, b2, ow, &bh, &kh);
    int ksv = ksh ? box_coeffs(H, b1, b3, oh, &bv, &kv) : 0;
    if (!ksh || !ksv) {
        free(bh);
        free(kh);
        return -2;
    }
    /* Pillow 13 (ImagingResampleInner): when the height shrinks more than twice as much as the width, the vertical
     * pass runs first, over every column of the input, then the horizontal pass on its rows (need_v holds then:
     * H > oh). Pillow 12 and older always ran the horizontal pass first; field/native.py's self-test compares with the installed
     * Pillow and turns this kernel off on a mismatch. */
    if ((H - oh) > 0 && (H - oh) > (W - ow) * 2) {
        float *tv = (float *)malloc((size_t)oh * W * sizeof(float));
        if (!tv) {
            free(bh), free(kh), free(bv), free(kv);
            return -2;
        }
        for (int yy = 0; yy < oh; yy++) {
            int ymin = bv[yy * 2], ymax = bv[yy * 2 + 1];
            const double *k = &kv[(size_t)yy * ksv];
            for (int xx = 0; xx < W; xx++) {
                double acc = 0.0;
                for (int y = 0; y < ymax; y++)
                    acc += (double)src[(size_t)(y + ymin) * ss + xx] * k[y];
                tv[(size_t)yy * W + xx] = (float)acc;
            }
        }
        for (int yy = 0; yy < oh; yy++) {
            const float *row = tv + (size_t)yy * W;
            if (!need_h) { /* no horizontal pass means ow == W with the identity kernel: the row is the output */
                memcpy(out + (size_t)yy * ow, row, (size_t)ow * sizeof(float));
                continue;
            }
            for (int xx = 0; xx < ow; xx++) {
                int xmin = bh[xx * 2], xmax = bh[xx * 2 + 1];
                const double *k = &kh[(size_t)xx * ksh];
                double acc = 0.0;
                for (int x = 0; x < xmax; x++)
                    acc += (double)row[x + xmin] * k[x];
                out[(size_t)yy * ow + xx] = (float)acc;
            }
        }
        free(tv), free(bh), free(kh), free(bv), free(kv);
        return 0;
    }
    int y_first = bv[0], y_last = bv[oh * 2 - 2] + bv[oh * 2 - 1];
    /* the image after the horizontal pass (or the input as float): rows y_first .. y_last when need_h, else all */
    int th = need_h ? y_last - y_first : H, tw = need_h ? ow : W;
    float *tmp = (float *)malloc((size_t)(th > 0 ? th : 1) * tw * sizeof(float));
    if (!tmp) {
        free(bh), free(kh), free(bv), free(kv);
        return -2;
    }
    if (need_h) {
        for (int i = 0; i < oh; i++)
            bv[i * 2] -= y_first;
        /* four rows at a time: four independent sums (each in PIL's order), so the add latency overlaps */
        int yy = 0;
        for (; yy + 4 <= th; yy += 4) {
            const unsigned char *r0 = src + (size_t)(yy + y_first) * ss, *r1 = r0 + ss, *r2 = r1 + ss, *r3 = r2 + ss;
            for (int xx = 0; xx < ow; xx++) {
                int xmin = bh[xx * 2], xmax = bh[xx * 2 + 1];
                const double *k = &kh[(size_t)xx * ksh];
                double a0 = 0.0, a1 = 0.0, a2 = 0.0, a3 = 0.0;
                for (int x = 0; x < xmax; x++) {
                    double kx = k[x];
                    a0 += (double)r0[x + xmin] * kx;
                    a1 += (double)r1[x + xmin] * kx;
                    a2 += (double)r2[x + xmin] * kx;
                    a3 += (double)r3[x + xmin] * kx;
                }
                tmp[(size_t)yy * tw + xx] = (float)a0;
                tmp[(size_t)(yy + 1) * tw + xx] = (float)a1;
                tmp[(size_t)(yy + 2) * tw + xx] = (float)a2;
                tmp[(size_t)(yy + 3) * tw + xx] = (float)a3;
            }
        }
        for (; yy < th; yy++) {
            const unsigned char *row = src + (size_t)(yy + y_first) * ss;
            for (int xx = 0; xx < ow; xx++) {
                int xmin = bh[xx * 2], xmax = bh[xx * 2 + 1];
                const double *k = &kh[(size_t)xx * ksh];
                double acc = 0.0;
                for (int x = 0; x < xmax; x++)
                    acc += (double)row[x + xmin] * k[x];
                tmp[(size_t)yy * tw + xx] = (float)acc;
            }
        }
    } else {
        for (int yy = 0; yy < H; yy++)
            for (int x = 0; x < W; x++)
                tmp[(size_t)yy * tw + x] = (float)src[(size_t)yy * ss + x];
    }
    if (need_v) {
        for (int yy = 0; yy < oh; yy++) {
            int ymin = bv[yy * 2], ymax = bv[yy * 2 + 1];
            const double *k = &kv[(size_t)yy * ksv];
            for (int xx = 0; xx < tw; xx++) {
                double acc = 0.0;
                for (int y = 0; y < ymax; y++)
                    acc += (double)tmp[(size_t)(y + ymin) * tw + xx] * k[y];
                out[(size_t)yy * ow + xx] = (float)acc;
            }
        }
    } else {
        for (int yy = 0; yy < oh; yy++)
            memcpy(out + (size_t)yy * ow, tmp + (size_t)yy * tw, (size_t)ow * sizeof(float));
    }
    free(tmp), free(bh), free(kh), free(bv), free(kv);
    return 0;
}
