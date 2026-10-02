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
 *
 * Build (see docs/INSTALL.md):
 *   Linux / macOS:  cc -O3 -shared -fPIC -ffp-contract=off -o field/native/libfocuskern.so field/native/focuskern.c
 *   Windows (MSVC): cl /O2 /fp:precise /LD field\native\focuskern.c /Fe:field\native\focuskern.dll
 *   or CMake:       cmake -S field/native -B field/native/build && cmake --build field/native/build --config Release
 * -ffp-contract=off matters: a fused multiply-add rounds differently from numpy's separate
 * multiply and add. Vectorisation (-O3, -march=native) does not change the results.
 */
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
