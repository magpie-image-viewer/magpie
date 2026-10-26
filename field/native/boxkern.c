/* SPDX-License-Identifier: GPL-3.0-or-later */
/* boxkern: compiled whole-feature kernels for field/fastbox.py (optional, like focuskern.c).
 *
 * focus_abs.measure spends most of its time in numpy temporaries: full-window float64 blurs,
 * gradients, hypot, coherence and boolean masks, each a pass over memory. These kernels compute
 * the same per-pixel quantities only where they are used (the box, the points), in one pass, with
 * the same arithmetic as the numpy code:
 *   - bk_tile_values:  focus_abs._tile_values (coherent-edge steepness per 160 px tile);
 *   - bk_outline:      focus_abs._outline_points (per-point blur sigma of major step edges);
 *   - bk_noise_hb:     the per-block residual std of focus_abs.noise_sigma, for the chosen blocks;
 *   - bk_sharp_stripe: the per-pixel part of sharp.measures for one stripe.
 * Blurs, gradients, products, hypot, atan2, sqrt and rounding follow the numpy expressions
 * operation for operation (float32 where numpy uses float32, float64 where it promotes), so the
 * per-pixel values are bit-identical; np.quantile / np.median (linear interpolation, float32) are
 * reproduced exactly. Only sums over many values (block std, Laplacian energy) may differ from
 * numpy's pairwise summation in the last bits. field/fastbox.py checks the results against
 * focus_abs / sharp on load and on the 837-frame manifest (analysis-scripts/pyopt/check_fastbox.py).
 *
 * Build:
 *   Linux / macOS:  cc -O3 -shared -fPIC -ffp-contract=off -o field/native/libboxkern.so field/native/boxkern.c -lm
 *   Windows (MSVC): cl /O2 /fp:precise /LD field\native\boxkern.c /Fe:field\native\boxkern.dll
 *   or CMake (field/native/CMakeLists.txt builds both libraries).
 * -ffp-contract=off matters for the same reason as in focuskern.c.
 */
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#ifndef M_PI                /* not in ISO C; MSVC defines it only with _USE_MATH_DEFINES */
#define M_PI 3.14159265358979323846
#endif

#if defined(_WIN32)
#define KERN_API __declspec(dllexport)
#else
#define KERN_API __attribute__((visibility("default")))
#endif

#if defined(__clang__)
#pragma STDC FP_CONTRACT OFF
#endif

#define BOXKERN_VERSION 1

KERN_API int bk_version(void) { return BOXKERN_VERSION; }

static int clampi(int v, int lo, int hi) { return v < lo ? lo : (v > hi ? hi : v); }

#define XB 32

/* t[x] = sum_i k[i] * p[x + i] for x < n, added left to right from 0.0 (numpy's order) */
static void hconv(const double *p, int n, const double *k, int taps, double *t)
{
    int x = 0;
    for (; x + XB <= n; x += XB) {
        double acc[XB];
        for (int j = 0; j < XB; j++)
            acc[j] = 0.0;
        for (int i = 0; i < taps; i++) {
            double ki = k[i];
            const double *q = p + x + i;
            for (int j = 0; j < XB; j++)
                acc[j] += ki * q[j];
        }
        memcpy(t + x, acc, sizeof acc);
    }
    for (; x < n; x++) {
        double a = 0.0;
        for (int i = 0; i < taps; i++)
            a += k[i] * p[x + i];
        t[x] = a;
    }
}

/* o[x] = sum_i k[i] * rows[i][x], left to right from 0.0 */
static void vconv(const double **rows, int n, const double *k, int taps, double *o)
{
    int x = 0;
    for (; x + XB <= n; x += XB) {
        double acc[XB];
        for (int j = 0; j < XB; j++)
            acc[j] = 0.0;
        for (int i = 0; i < taps; i++) {
            double ki = k[i];
            const double *q = rows[i] + x;
            for (int j = 0; j < XB; j++)
                acc[j] += ki * q[j];
        }
        memcpy(o + x, acc, sizeof acc);
    }
    for (; x < n; x++) {
        double a = 0.0;
        for (int i = 0; i < taps; i++)
            a += k[i] * rows[i][x];
        o[x] = a;
    }
}

/* focus_abs._gblur (separable, edge padding) of an image given as a sampling function, output
 * only over the rectangle rows [r0, r1) x cols [c0, c1) of the H x W image -> dst (row-major,
 * (r1-r0) x (c1-c0)). Every output value is the one numpy computes over the whole image: the
 * clamping of indices at the image border is the same, only the rows/columns not needed are
 * skipped. src_row(ctx, y, x0, n, out) writes the n float64 samples of row y from column x0
 * (x0 may be negative / n may run past W: the callee clamps). */
typedef void (*rowfn)(const void *ctx, int y, int x0, int n, double *out);

static int blur_rect(rowfn src_row, const void *ctx, int H, int W, const double *k, int r, int r0, int r1, int c0,
                     int c1, double *dst)
{
    int taps = 2 * r + 1, bw = c1 - c0;
    if (r1 <= r0 || bw <= 0)
        return 0;
    int s0 = clampi(r0 - r, 0, H - 1), s1 = clampi(r1 - 1 + r, 0, H - 1);   /* source rows needed */
    int ns = s1 - s0 + 1;
    double *t = (double *)malloc(sizeof(double) * ((size_t)ns * bw + bw + 2 * r));
    const double **rows = (const double **)malloc(sizeof(double *) * (size_t)taps);
    if (!t || !rows) {
        free(t);
        free((void *)rows);
        return -2;
    }
    double *p = t + (size_t)ns * bw;
    (void)W;
    for (int y = s0; y <= s1; y++) {
        src_row(ctx, y, c0 - r, bw + 2 * r, p);
        hconv(p, bw, k, taps, t + (size_t)(y - s0) * bw);
    }
    for (int y = r0; y < r1; y++) {
        for (int i = 0; i < taps; i++)
            rows[i] = t + (size_t)(clampi(y + i - r, 0, H - 1) - s0) * bw;
        vconv(rows, bw, k, taps, dst + (size_t)(y - r0) * bw);
    }
    free(t);
    free((void *)rows);
    return 0;
}

/* ---- sources for blur_rect ------------------------------------------------------------ */

typedef struct {
    const float *y;
    int H, W, stride;
} img32;

static void row_img32(const void *c, int y, int x0, int n, double *out)
{
    const img32 *m = (const img32 *)c;
    const float *s = m->y + (size_t)y * m->stride;
    int i = 0, W = m->W;
    for (; i < n && x0 + i < 0; i++)
        out[i] = (double)s[0];
    int e = W - x0 < n ? W - x0 : n;
    for (; i < e; i++)
        out[i] = (double)s[x0 + i];
    for (; i < n; i++)
        out[i] = (double)s[W - 1];
}

/* a float64 image known over the rectangle rows [oy, oy+h) x cols [ox, ox+w) of the H x W image.
 * Clamping a column into the rectangle equals clamping it into the image for every index the blur
 * reads, as long as the rectangle holds the output range grown by the radius (clipped to the image). */
typedef struct {
    const double *b;
    int oy, ox, h, w;
} rectd;

static void row_rectd(const void *c, int y, int x0, int n, double *out)
{
    const rectd *R = (const rectd *)c;
    const double *s = R->b + (size_t)(y - R->oy) * R->w;
    int i = 0, lo = R->ox, hi = R->ox + R->w;
    for (; i < n && x0 + i < lo; i++)
        out[i] = s[0];
    int e = hi - x0 < n ? hi - x0 : n;
    if (e > i) {
        memcpy(out + i, s + (x0 + i - lo), sizeof(double) * (size_t)(e - i));
        i = e;
    }
    for (; i < n; i++)
        out[i] = s[R->w - 1];
}

/* focus_abs._grads on float32 y: gx = 0.5 * (y[x+1] - y[x-1]) (float32), 0 at the first/last
 * column; gy likewise over rows */
static float gx32(const img32 *m, int y, int x)
{
    if (x <= 0 || x >= m->W - 1)
        return 0.0f;
    const float *s = m->y + (size_t)y * m->stride;
    return 0.5f * (s[x + 1] - s[x - 1]);
}

static float gy32(const img32 *m, int y, int x)
{
    if (y <= 0 || y >= m->H - 1)
        return 0.0f;
    return 0.5f * (m->y[(size_t)(y + 1) * m->stride + x] - m->y[(size_t)(y - 1) * m->stride + x]);
}

/* float64 gradients of a float64 image stored over a rectangle (origin oy, ox, size h x w, within
 * an H x W image): gx = 0.5 * (b[x+1] - b[x-1]), 0 at the image's first/last column */
typedef struct {
    const double *b;
    int oy, ox, h, w, H, W;
} rect64;

static double rgx(const rect64 *R, int y, int x)
{
    if (x <= 0 || x >= R->W - 1)
        return 0.0;
    const double *s = R->b + (size_t)(y - R->oy) * R->w - R->ox;
    return 0.5 * (s[x + 1] - s[x - 1]);
}

static double rgy(const rect64 *R, int y, int x)
{
    if (y <= 0 || y >= R->H - 1)
        return 0.0;
    return 0.5 *
           (R->b[(size_t)(y + 1 - R->oy) * R->w + (x - R->ox)] - R->b[(size_t)(y - 1 - R->oy) * R->w + (x - R->ox)]);
}

/* ---- np.quantile(v, q) and np.median(v) of float32 data, exactly ---------------------- */

/* float32 quickselect: v[k] = k-th smallest, v[..k] <= v[k] <= v[k..] */
static void select_k(float *v, int n, int k)
{
    int lo = 0, hi = n - 1;
    while (hi > lo) {
        float piv = v[lo + (hi - lo) / 2];
        int i = lo, j = hi;
        while (i <= j) {
            while (v[i] < piv)
                i++;
            while (v[j] > piv)
                j--;
            if (i <= j) {
                float t = v[i];
                v[i] = v[j];
                v[j] = t;
                i++;
                j--;
            }
        }
        if (k <= j)
            hi = j;
        else if (k >= i)
            lo = i;
        else
            return;
    }
}

static float min_from(const float *v, int a, int n)
{
    float m = v[a];
    for (int i = a + 1; i < n; i++)
        if (v[i] < m)
            m = v[i];
    return m;
}

/* np.quantile(v, q) with a Python float q (weak scalar): linear method, float32 result */
static float quantile32(float *v, int n, double q)
{
    double vi = (double)(n - 1) * q;
    double pf = floor(vi);
    int p = (int)pf, nx = p + 1;
    if (p < 0)
        p = 0;
    if (p > n - 1)
        p = n - 1;
    if (nx > n - 1)
        nx = n - 1;
    double g = vi - pf;
    select_k(v, n, p);
    float a = v[p];
    float b = nx == p ? a : min_from(v, p + 1, n);
    float d = b - a;
    if (g >= 0.5)
        return b - d * (float)(1.0 - g);
    return a + d * (float)g;
}

/* np.median of float32 data: middle value, or float32 mean of the two middle values */
static float median32(float *v, int n)
{
    int h = n / 2;
    select_k(v, n, h);
    if (n % 2)
        return v[h];
    float lo = v[0];
    for (int i = 1; i < h; i++)
        if (v[i] > lo)
            lo = v[i];
    float s = lo + v[h];
    return s / 2.0f;
}

/* ---- focus_abs._tile_values -------------------------------------------------------------- */

/* y: float32 window (H x W, row stride `stride`), box (x0, y0, x1, y1) inside it (x0, y0 >= 0),
 * k / r: the sigma-1.5 Gaussian taps, lr: sharp.local_range(y) (H x W, contiguous), sel: optional
 * mask (H x W, contiguous, 0/1) or NULL. out: 3 doubles per tile (tx, ty, value), at most maxout
 * tiles. -> number of tiles written, < 0 on error. */
KERN_API int bk_tile_values(const float *y, int H, int W, int stride, int x0, int y0, int x1, int y1, const double *k,
                            int r, const float *lr, const unsigned char *sel, int tile, double coh, float floor_,
                            int minpx, int min_edge, double *out, int maxout)
{
    if (x0 < 0 || y0 < 0 || x1 > W || y1 > H || x1 <= x0 || y1 <= y0)
        return -1;
    img32 m = { y, H, W, stride };
    int bh = y1 - y0, bw = x1 - x0;
    size_t nb = (size_t)bh * bw;
    double *J = (double *)malloc(sizeof(double) * nb * 3);
    float *mag = (float *)malloc(sizeof(float) * nb);
    unsigned char *keep = (unsigned char *)malloc(nb);
    float *buf = (float *)malloc(sizeof(float) * (size_t)tile * tile * 2);
    int rc = 0, nout = 0;
    if (!J || !mag || !keep || !buf) {
        rc = -2;
        goto done;
    }
    {
        /* gradient products (float32, as numpy) over the rows / columns the blur reads */
        int s0 = clampi(y0 - r, 0, H - 1), s1 = clampi(y1 - 1 + r, 0, H - 1);
        int cs0 = clampi(x0 - r, 0, W - 1), cs1 = clampi(x1 - 1 + r, 0, W - 1);
        int ph = s1 - s0 + 1, pw_ = cs1 - cs0 + 1;
        size_t pn = (size_t)ph * pw_;
        double *PR = (double *)malloc(sizeof(double) * pn * 3);
        float *gxr = (float *)malloc(sizeof(float) * (size_t)pw_ * 2);
        if (!PR || !gxr) {
            free(PR);
            free(gxr);
            rc = -2;
            goto done;
        }
        float *gyr = gxr + pw_;
        for (int yy = s0; yy <= s1; yy++) {
            const float *row = y + (size_t)yy * stride;
            for (int xx = cs0; xx <= cs1; xx++)
                gxr[xx - cs0] = (xx <= 0 || xx >= W - 1) ? 0.0f : 0.5f * (row[xx + 1] - row[xx - 1]);
            if (yy <= 0 || yy >= H - 1) {
                for (int i = 0; i < pw_; i++)
                    gyr[i] = 0.0f;
            } else {
                const float *up = row - stride, *dn = row + stride;
                for (int xx = cs0; xx <= cs1; xx++)
                    gyr[xx - cs0] = 0.5f * (dn[xx] - up[xx]);
            }
            double *a = PR + (size_t)(yy - s0) * pw_, *b = a + pn, *c = b + pn;
            for (int i = 0; i < pw_; i++) {
                float gx = gxr[i], gy = gyr[i];
                float xx_ = gx * gx, yy_ = gy * gy, xy_ = gx * gy;
                a[i] = (double)xx_;
                b[i] = (double)yy_;
                c[i] = (double)xy_;
            }
        }
        for (int w = 0; w < 3 && !rc; w++) {
            rectd R = { PR + (size_t)w * pn, s0, cs0, ph, pw_ };
            rc = blur_rect(row_rectd, &R, H, W, k, r, y0, y1, x0, x1, J + (size_t)w * nb);
        }
        free(PR);
        free(gxr);
        if (rc)
            goto done;
    }
    for (int yy = 0; yy < bh; yy++) {
        for (int xx = 0; xx < bw; xx++) {
            size_t i = (size_t)yy * bw + xx;
            double a = J[i], b = J[nb + i], c = J[2 * nb + i];
            double d = a - b;
            double num = sqrt(d * d + 4.0 * (c * c));
            size_t g = (size_t)(y0 + yy) * W + (x0 + xx);
            /* keep folds in the local-range floor and the mask; |grad| only where it is used */
            keep[i] = num / (a + b + 1e-6) >= coh && lr[g] >= floor_ && (!sel || sel[g]);
            if (keep[i])
                mag[i] = hypotf(gx32(&m, y0 + yy, x0 + xx), gy32(&m, y0 + yy, x0 + xx));
        }
    }
    int tstop_y = y1 - tile / 2 > y0 + 1 ? y1 - tile / 2 : y0 + 1;
    int tstop_x = x1 - tile / 2 > x0 + 1 ? x1 - tile / 2 : x0 + 1;
    float *v = buf, *rat = buf + (size_t)tile * tile;
    for (int ty = y0; ty < tstop_y; ty += tile) {
        for (int tx = x0; tx < tstop_x; tx += tile) {
            int ey = ty + tile < y1 ? ty + tile : y1, ex = tx + tile < x1 ? tx + tile : x1;
            int n = 0;
            for (int yy = ty; yy < ey; yy++) {
                for (int xx = tx; xx < ex; xx++) {
                    size_t i = (size_t)(yy - y0) * bw + (xx - x0);
                    size_t g = (size_t)yy * W + xx;
                    (void)g;
                    if (keep[i])
                        v[n++] = mag[i];
                }
            }
            if (n < minpx)
                continue;
            float thr = quantile32(v, n, 0.9);
            int ns = 0;
            for (int yy = ty; yy < ey; yy++) {
                for (int xx = tx; xx < ex; xx++) {
                    size_t i = (size_t)(yy - y0) * bw + (xx - x0);
                    size_t g = (size_t)yy * W + xx;
                    if (keep[i] && mag[i] >= thr)
                        rat[ns++] = mag[i] / lr[g];
                }
            }
            if (ns >= min_edge) {
                if (nout >= maxout) {
                    rc = -3;
                    goto done;
                }
                out[3 * nout] = tx;
                out[3 * nout + 1] = ty;
                out[3 * nout + 2] = (double)median32(rat, ns);
                nout++;
            }
        }
    }
done:
    free(J);
    free(mag);
    free(keep);
    free(buf);
    return rc ? rc : nout;
}

static double fmag(double *FM, const rect64 *RF, int fr0, int fc0, int fw, int y, int x)
{
    double *v = FM + (size_t)(y - fr0) * fw + (x - fc0);
    if (*v < 0)
        *v = hypot(rgx(RF, y, x), rgy(RF, y, x));
    return *v;
}

/* hypot(cx, cy) at P index o, computed once (P < 0: not yet) */
static double pmag(double *P, const int *PI, const double *CX, const double *CY, size_t o)
{
    if (P[o] < 0)
        P[o] = hypot(CX[PI[o]], CY[PI[o]]);
    return P[o];
}

/* hypot at o >= hypot at o1, exactly: decided by the squared magnitudes when they differ clearly */
static int ge_mag(const double *S, double *P, const int *PI, const double *CX, const double *CY, size_t o, size_t o1)
{
    double a = S[o], b = S[o1];
    if (a > b * (1 + 1e-12))
        return 1;
    if (a < b * (1 - 1e-12))
        return 0;
    return pmag(P, PI, CX, CY, o) >= pmag(P, PI, CX, CY, o1);
}

/* ---- focus_abs._outline_points ------------------------------------------------------------ */

/* y: float32 window (H x W, stride), box (x0, y0, x1, y1) as slicing y gives it (already clipped),
 * kf/rf, kc/rc, kt/rt: Gaussian taps for OB_SF, OB_SC and the tensor sigma 3; noise_c = 2 sn^2 /
 * (4 pi OB_SF^4) and amp_thr = max(OB_AMIN, 8 sn) (computed in Python, same expressions);
 * sf2 = OB_SF ** 2, sc2 = OB_SC ** 2, rstep = OB_RSTEP. Outputs per point (row-major order, after
 * the coherence gate): ey, ex, nx, ny, sb, w, k. -> number of points (may exceed maxn: then only
 * the count is valid and nothing past the gate is computed), < 0 on error. */
KERN_API int bk_outline(const float *y, int H, int W, int stride, int x0, int y0, int x1, int y1, const double *kf,
                        int rf, const double *kc, int rc_, const double *kt, int rt, double noise_c, double amp_thr,
                        double sf2, double sc2, double rstep, int *ey_o, int *ex_o, double *nx_o, double *ny_o,
                        double *sb_o, double *w_o, unsigned char *k_o, int maxn)
{
    if (x1 <= x0 || y1 <= y0 || x0 < 0 || y0 < 0 || x1 > W || y1 > H)
        return 0;
    img32 m = { y, H, W, stride };
    int rc = 0, np_ = 0;
    /* coarse-gradient rectangle G: the box grown by rt (tensor blur) and 1 (NMS), in the image */
    int g = rt > 1 ? rt : 1;
    int gr0 = clampi(y0 - g, 0, H), gr1 = clampi(y1 + g, 0, H), gc0 = clampi(x0 - g, 0, W), gc1 = clampi(x1 + g, 0, W);
    /* coarse blur over G grown by 1 (gradients) */
    int br0 = clampi(gr0 - 1, 0, H), br1 = clampi(gr1 + 1, 0, H), bc0 = clampi(gc0 - 1, 0, W),
        bc1 = clampi(gc1 + 1, 0, W);
    /* fine gradients: box grown by 3 (points +- 3 px along the normal, clipped), fine blur by 1 more */
    int fr0 = clampi(y0 - 3, 0, H), fr1 = clampi(y1 + 3, 0, H), fc0 = clampi(x0 - 3, 0, W), fc1 = clampi(x1 + 3, 0, W);
    int hr0 = clampi(fr0 - 1, 0, H), hr1 = clampi(fr1 + 1, 0, H), hc0 = clampi(fc0 - 1, 0, W),
        hc1 = clampi(fc1 + 1, 0, W);
    int gh = gr1 - gr0, gw = gc1 - gc0, bh = y1 - y0, bw = x1 - x0;
    int fh = fr1 - fr0, fw = fc1 - fc0;
    double *B = (double *)malloc(sizeof(double) * (size_t)(br1 - br0) * (bc1 - bc0));
    double *F = (double *)malloc(sizeof(double) * (size_t)(hr1 - hr0) * (hc1 - hc0));
    double *CX = (double *)malloc(sizeof(double) * (size_t)gh * gw * 2);
    double *FM = (double *)malloc(sizeof(double) * (size_t)fh * fw);   /* fine |grad| */
    double *P = (double *)malloc(sizeof(double) * (size_t)(bh + 2) * (bw + 2));
    double *S = (double *)malloc(sizeof(double) * (size_t)(bh + 2) * (bw + 2));
    int *PI = (int *)malloc(sizeof(int) * (size_t)(bh + 2) * (bw + 2));
    int *pts = (int *)malloc(sizeof(int) * (size_t)bh * bw);
    double *T = NULL;
    if (!B || !F || !CX || !FM || !P || !S || !PI || !pts) {
        rc = -2;
        goto done;
    }
    double *CY = CX + (size_t)gh * gw;
    if ((rc = blur_rect(row_img32, &m, H, W, kc, rc_, br0, br1, bc0, bc1, B)) != 0)
        goto done;
    {
        int bwid = bc1 - bc0;
        for (int yy = gr0; yy < gr1; yy++) {
            const double *row = B + (size_t)(yy - br0) * bwid - bc0;     /* row[x]: column x */
            double *cx = CX + (size_t)(yy - gr0) * gw - gc0, *cy = CY + (size_t)(yy - gr0) * gw - gc0;
            for (int xx = gc0; xx < gc1; xx++)
                cx[xx] = (xx <= 0 || xx >= W - 1) ? 0.0 : 0.5 * (row[xx + 1] - row[xx - 1]);
            if (yy <= 0 || yy >= H - 1) {
                for (int xx = gc0; xx < gc1; xx++)
                    cy[xx] = 0.0;
            } else {
                const double *up = row - bwid, *dn = row + bwid;
                for (int xx = gc0; xx < gc1; xx++)
                    cy[xx] = 0.5 * (dn[xx] - up[xx]);
            }
        }
    }
    if ((rc = blur_rect(row_img32, &m, H, W, kf, rf, hr0, hr1, hc0, hc1, F)) != 0)
        goto done;
    rect64 RF = { F, hr0, hc0, hr1 - hr0, hc1 - hc0, H, W };
    for (size_t i = 0; i < (size_t)fh * fw; i++)
        FM[i] = -1.0;                      /* fine |grad|: computed on first use (fmag) */
    /* p = hypot(cx, cy) over the box + 1 px, edge-replicated where that leaves the image. hypot
     * is computed only where a comparison needs it: S = cx^2 + cy^2 decides a comparison when the
     * two sides differ by more than 1e-12 relative (hypot and S are both accurate to ~2e-16), and
     * only closer pairs compare the exact hypot values, so the outcome is numpy's. */
    int pw = bw + 2;
    for (int yy = -1; yy <= bh; yy++)
        for (int xx = -1; xx <= bw; xx++) {
            int sy = clampi(y0 + yy, 0, H - 1), sx = clampi(x0 + xx, 0, W - 1);
            size_t i = (size_t)(sy - gr0) * gw + (sx - gc0);
            size_t o = (size_t)(yy + 1) * pw + (xx + 1);
            S[o] = CX[i] * CX[i] + CY[i] * CY[i];
            P[o] = -1.0;
            PI[o] = (int)i;
        }
    static const int DY[4] = { 0, 1, 1, 1 }, DX[4] = { 1, 1, 0, -1 };
    const double q = M_PI / 4, T1 = 0.41421356237309503, T3 = 2.414213562373095;
    int npts = 0;
    for (int yy = 0; yy < bh; yy++)
        for (int xx = 0; xx < bw; xx++) {
            size_t i = (size_t)(y0 + yy - gr0) * gw + (x0 + xx - gc0);
            double cx = CX[i], cy = CY[i], ax = fabs(cx), ay = fabs(cy);
            int an;
            /* numpy: round(atan2(cy, cx) / (pi / 4)) % 4; decided by the slope away from the bin
             * edges (tan(pi/8), tan(3pi/8)), by atan2 itself within 1e-9 of an edge */
            if (ay < T1 * ax * (1 - 1e-9))
                an = 0;
            else if (ay > T1 * ax * (1 + 1e-9) && ay < T3 * ax * (1 - 1e-9))
                an = (cx > 0) == (cy > 0) ? 1 : 3;
            else if (ay > T3 * ax * (1 + 1e-9))
                an = 2;
            else {
                double a = nearbyint(atan2(cy, cx) / q);
                double md = fmod(a, 4.0);
                if (md < 0)
                    md += 4.0;
                an = (int)md;
            }
            size_t o = (size_t)(yy + 1) * pw + (xx + 1);
            int dy = DY[an], dx = DX[an];
            size_t o1 = (size_t)(yy + 1 + dy) * pw + (xx + 1 + dx), o2 = (size_t)(yy + 1 - dy) * pw + (xx + 1 - dx);
            if (ge_mag(S, P, PI, CX, CY, o, o1) && ge_mag(S, P, PI, CX, CY, o, o2))
                pts[npts++] = yy * bw + xx;
        }
    /* structure tensor (sigma 3) of the coarse gradient at the NMS points: blurred over the box
     * rows that hold points, all box columns; products of cx, cy sampled from CX / CY (G covers
     * every clamped index the blur reads) */
    if (npts) {
        int pr0 = pts[0] / bw, pr1 = pts[npts - 1] / bw + 1;
        /* horizontal pass of the three products over the rows the points need, then the
         * vertical sum only at the points (same terms, same order as the full blur) */
        int taps = 2 * rt + 1;
        int s0 = clampi(y0 + pr0 - rt, 0, H - 1), s1 = clampi(y0 + pr1 - 1 + rt, 0, H - 1);
        int ns = s1 - s0 + 1;
        size_t n = (size_t)ns * bw;
        free(T);
        T = (double *)malloc(sizeof(double) * (n * 3 + (size_t)bw + 2 * rt + (size_t)gw));
        if (!T) {
            rc = -2;
            goto done;
        }
        double *p = T + n * 3, *prow = p + bw + 2 * rt;
        for (int w = 0; w < 3; w++) {
            for (int sy = s0; sy <= s1; sy++) {
                const double *cx = CX + (size_t)(sy - gr0) * gw, *cy = CY + (size_t)(sy - gr0) * gw;
                if (w == 0)
                    for (int i = 0; i < gw; i++)
                        prow[i] = cx[i] * cx[i];
                else if (w == 1)
                    for (int i = 0; i < gw; i++)
                        prow[i] = cy[i] * cy[i];
                else
                    for (int i = 0; i < gw; i++)
                        prow[i] = cx[i] * cy[i];
                rectd R = { prow - (size_t)(sy - gr0) * 0, sy, gc0, 1, gw };
                row_rectd(&R, sy, x0 - rt, bw + 2 * rt, p);
                hconv(p, bw, kt, taps, T + (size_t)w * n + (size_t)(sy - s0) * bw);
            }
        }
        for (int j = 0; j < npts; j++) {
            int yy = pts[j] / bw, xx = pts[j] % bw;
            double v[3];
            for (int w = 0; w < 3; w++) {
                const double *t = T + (size_t)w * n + xx;
                double acc = 0.0;
                for (int i = 0; i < taps; i++)
                    acc += kt[i] * t[(size_t)(clampi(y0 + yy + i - rt, 0, H - 1) - s0) * bw];
                v[w] = acc;
            }
            double d = v[0] - v[1];
            if (sqrt(d * d + 4.0 * (v[2] * v[2])) / (v[0] + v[1] + 1e-9) >= 0.5)
                pts[np_++] = pts[j];
        }
    }
    if (np_ > maxn)
        goto done;
    for (int j = 0; j < np_; j++) {
        int yy = pts[j] / bw, xx = pts[j] % bw;
        int ey = y0 + yy, ex = x0 + xx;
        double w = pmag(P, PI, CX, CY, (size_t)(yy + 1) * pw + (xx + 1));
        size_t i = (size_t)(ey - gr0) * gw + (ex - gc0);
        double nx = CX[i] / (w + 1e-9), ny = CY[i] / (w + 1e-9);
        double gfm = fmag(FM, &RF, fr0, fc0, fw, ey, ex);
        for (int t = -3; t <= 3; t++) {
            if (!t)
                continue;
            int py = clampi((int)nearbyint((double)ey + (double)t * ny), 0, H - 1);
            int px = clampi((int)nearbyint((double)ex + (double)t * nx), 0, W - 1);
            double v = fmag(FM, &RF, fr0, fc0, fw, clampi(py, fr0, fr1 - 1), clampi(px, fc0, fc1 - 1));
            gfm = v > gfm ? v : gfm;
        }
        double gg = gfm * gfm - noise_c;
        double gfc = sqrt(gg > 0 ? gg : 0.0);
        double r = gfc / (w + 1e-9);
        if (r < 1.0005)
            r = 1.0005;
        double r2 = r * r;
        double s = (sc2 - r2 * sf2) / (r2 - 1);
        s = s < 0.25 ? 0.25 : (s > 100 ? 100 : s);
        double sb = sqrt(s);
        ey_o[j] = ey;
        ex_o[j] = ex;
        nx_o[j] = nx;
        ny_o[j] = ny;
        sb_o[j] = sb;
        w_o[j] = w;
        k_o[j] = (w * sqrt(2.0 * M_PI * (sb * sb + sc2)) >= amp_thr) && (r <= rstep);
    }
done:
    free(B);
    free(F);
    free(CX);
    free(FM);
    free(P);
    free(S);
    free(PI);
    free(pts);
    free(T);
    return rc ? rc : np_;
}

/* ---- focus_abs.noise_sigma: residual std of the chosen 16 px blocks ----------------------- */

/* y: float32 region (H x W, stride); k1 / r1: sigma-1 taps; pick: (H/16) x (W/16) bytes, 1 = the
 * block is used; hb: (H/16) x (W/16) doubles, the std of h = y - gblur(y, 1) over each picked
 * block (others untouched). 0 = ok. */
KERN_API int bk_noise_hb(const float *y, int H, int W, int stride, const double *k1, int r1, const unsigned char *pick,
                         double *hb)
{
    int nby = H / 16, nbx = W / 16;
    img32 m = { y, H, W, stride };
    double *d = (double *)malloc(sizeof(double) * 256);
    if (!d)
        return -2;
    for (int by = 0; by < nby; by++) {
        for (int bx = 0; bx < nbx; bx++) {
            if (!pick[(size_t)by * nbx + bx])
                continue;
            int rc = blur_rect(row_img32, &m, H, W, k1, r1, by * 16, by * 16 + 16, bx * 16, bx * 16 + 16, d);
            if (rc) {
                free(d);
                return rc;
            }
            double s = 0.0;
            for (int i = 0; i < 256; i++) {
                int yy = by * 16 + i / 16, xx = bx * 16 + i % 16;
                d[i] = (double)y[(size_t)yy * stride + xx] - d[i];
                s += d[i];
            }
            double mean = s / 256.0, v = 0.0;
            for (int i = 0; i < 256; i++) {
                double e = d[i] - mean;
                v += e * e;
            }
            hb[(size_t)by * nbx + bx] = sqrt(v / 256.0);
        }
    }
    free(d);
    return 0;
}

/* ---- sharp.local_range (same result as focuskern.c's fk_local_range_f32, faster) ------------- */

/* running max (mx) / min over a centred window of k samples, edges clamped, along a line of n
 * samples read with stride st: van Herk / Gil-Werman, 3 comparisons per sample. max and min are
 * exact, so the result equals the direct form. */
static void vh_line(const float *a, int n, int st, int k, int mx, float *o, int ost, float *pad, float *g, float *h)
{
    int r = k / 2, P = n + k - 1, nb = (P + k - 1) / k, L = nb * k;
    for (int i = 0; i < L; i++)
        pad[i] = a[(size_t)clampi(i - r, 0, n - 1) * st];
    for (int s = 0; s < L; s += k) {
        g[s] = pad[s];
        for (int i = s + 1; i < s + k; i++)
            g[i] = mx ? (pad[i] > g[i - 1] ? pad[i] : g[i - 1]) : (pad[i] < g[i - 1] ? pad[i] : g[i - 1]);
        h[s + k - 1] = pad[s + k - 1];
        for (int i = s + k - 2; i >= s; i--)
            h[i] = mx ? (pad[i] > h[i + 1] ? pad[i] : h[i + 1]) : (pad[i] < h[i + 1] ? pad[i] : h[i + 1]);
    }
    for (int x = 0; x < n; x++) {
        float u = h[x], v = g[x + k - 1];
        o[(size_t)x * ost] = mx ? (u > v ? u : v) : (u < v ? u : v);
    }
}

KERN_API int bk_local_range_f32(const float *y, int H, int W, int stride, int k, float *out)
{
    int h = H / 2, w = W / 2;
    if (h <= 0 || w <= 0)
        return -1;
    int kb = (k / 2) | 1;
    if (kb < 3)
        kb = 3;
    size_t n = (size_t)h * w;
    int L = (h > w ? h : w) + 2 * kb + kb;
    float *b = (float *)malloc(sizeof(float) * (n * 3 + (size_t)L * 3));
    if (!b)
        return -2;
    float *t = b + n, *u = b + 2 * n, *pad = b + 3 * n, *g = pad + L, *hh = g + L;
    for (int i = 0; i < h; i++) {
        const float *r0 = y + (size_t)(2 * i) * stride, *r1 = r0 + stride;
        float *o = b + (size_t)i * w;
        for (int j = 0; j < w; j++) {
            float s = r0[2 * j] + r1[2 * j];
            s = s + r0[2 * j + 1];
            s = s + r1[2 * j + 1];
            o[j] = 0.25f * s;
        }
    }
    /* max: rows (axis 0) then columns (axis 1), as sharp._local_range_np */
    for (int j = 0; j < w; j++)
        vh_line(b + j, h, w, kb, 1, t + j, w, pad, g, hh);
    for (int i = 0; i < h; i++)
        vh_line(t + (size_t)i * w, w, 1, kb, 1, u + (size_t)i * w, 1, pad, g, hh);
    for (int j = 0; j < w; j++)
        vh_line(b + j, h, w, kb, 0, t + j, w, pad, g, hh);
    for (int i = 0; i < h; i++)
        vh_line(t + (size_t)i * w, w, 1, kb, 0, b + (size_t)i * w, 1, pad, g, hh);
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

/* ---- sharp.measures: the per-pixel pass over the stripes ---------------------------------- */

/* y: float32 region (H x W, stride); stripes: ns pairs [a, b) of rows (sharp._stripes); box
 * (x0, y0, x1, y1) already clipped as sharp.measures does; ctx = K_RANGE // 2 + 3; floor0 =
 * FLOORS[0]; krange = K_RANGE. For each stripe the same work as sharp.measures' loop: local range
 * of the stripe with its context rows (own binning origin and edge clamping), gradients, the
 * candidates (range >= floor0, rows lo..hi, columns 2..W-3) -> m2 = gx*gx + gy*gy, r, inbox, gx,
 * gy (float32, in numpy's order), and the Laplacian energy of box / ring pixels: lap[0..3] = box
 * sum, box count, ring sum, ring count (sums in float64: numpy sums float32 pairwise, so these
 * agree to float32 rounding, ~1e-7 relative). -> number of candidates, < 0 on error. */
KERN_API int bk_sharp_pass(const float *y, int H, int W, int stride, const int *stripes, int ns, int x0, int y0, int x1,
                           int y1, int ctx, float floor0, int krange, float *m2, float *rr, unsigned char *inb,
                           float *gxo, float *gyo, int cap, double *lap)
{
    int n = 0;
    float *lr = NULL;
    lap[0] = lap[1] = lap[2] = lap[3] = 0.0;
    for (int si = 0; si < ns; si++) {
        int a = stripes[2 * si], b = stripes[2 * si + 1];
        int a0 = a - ctx > 0 ? a - ctx : 0, b0 = b + ctx < H ? b + ctx : H;
        int sh = b0 - a0;
        int lo = a - a0 > 2 ? a - a0 : 2;
        int hi = b - a0;
        if (b0 - a0 - 2 < hi)
            hi = b0 - a0 - 2;
        if (H - 2 - a0 < hi)
            hi = H - 2 - a0;
        if (hi <= lo)
            continue;
        free(lr);
        lr = (float *)malloc(sizeof(float) * (size_t)sh * W);
        if (!lr)
            return -2;
        if (bk_local_range_f32(y + (size_t)a0 * stride, sh, W, stride, krange, lr)) {
            free(lr);
            return -1;
        }
        for (int yy = lo; yy < hi; yy++) {
            const float *row = y + (size_t)(yy + a0) * stride, *up = row - stride, *dn = row + stride;
            const float *lrow = lr + (size_t)yy * W;
            int Y = yy + a0, rin = Y >= y0 && Y < y1;
            for (int xx = 2; xx < W - 2; xx++) {
                float r = lrow[xx];
                if (!(r >= floor0))
                    continue;
                if (n >= cap) {
                    free(lr);
                    return -3;
                }
                float gx = 0.5f * (row[xx + 1] - row[xx - 1]);
                float gy = 0.5f * (dn[xx] - up[xx]);
                float p = gx * gx, q = gy * gy;
                m2[n] = p + q;
                rr[n] = r;
                inb[n] = rin && xx >= x0 && xx < x1;
                gxo[n] = gx;
                gyo[n] = gy;
                n++;
            }
            /* Laplacian over columns 1..W-2 of the rows lo..hi */
            double sb = 0.0, sr = 0.0;
            long nbx = 0;
            for (int xx = 1; xx < W - 1; xx++) {
                float l = 4.0f * row[xx];
                l = l - up[xx];
                l = l - dn[xx];
                l = l - row[xx - 1];
                l = l - row[xx + 1];
                float l2 = l * l;
                if (rin && xx >= x0 && xx < x1) {
                    sb += (double)l2;
                    nbx++;
                } else
                    sr += (double)l2;
            }
            lap[0] += sb;
            lap[1] += (double)nbx;
            lap[2] += sr;
            lap[3] += (double)(W - 2 - nbx);
        }
    }
    free(lr);
    return n;
}

/* sharp._top_ratio for the three floors, box and ring, on the candidates of bk_sharp_pass:
 * sel = (r >= floor) & (inb == box); fewer than min_n -> NaN; k = int(topf * (n - 1)); thr = the
 * k-th smallest m2 (np.partition); es = float32 median of sqrt(m2) / r over sel & (m2 >= thr).
 * es: 6 doubles (box f0, ring f0, box f1, ring f1, box f2, ring f2). For the box at floors[dirf]
 * the candidate indexes of that selection go to idx (count in *nidx) for the direction bins,
 * which Python computes with numpy's arctan2 as sharp._top_ratio does. 0 = ok. */
static int top_ratios_qs(const float *m2, const float *r, const unsigned char *inb, int n, const float *floors, int nf,
                         int dirf, double min_n, double topf, double *es, int *idx, int *nidx)
{
    float *v = (float *)malloc(sizeof(float) * (size_t)(n > 0 ? n : 1));
    if (!v)
        return -2;
    *nidx = 0;
    for (int f = 0; f < nf; f++) {
        for (int box = 1; box >= 0; box--) {
            int m = 0;
            for (int i = 0; i < n; i++)
                if (r[i] >= floors[f] && (inb[i] != 0) == box)
                    v[m++] = m2[i];
            double *o = es + 2 * f + (box ? 0 : 1);
            if ((double)m < min_n) {
                *o = NAN;
                continue;
            }
            int k = (int)(topf * (double)(m - 1));
            select_k(v, m, k);
            float thr = v[k];
            int c = 0;
            for (int i = 0; i < n; i++)
                if (r[i] >= floors[f] && (inb[i] != 0) == box && m2[i] >= thr) {
                    v[c++] = sqrtf(m2[i]) / r[i];
                    if (box && f == dirf)
                        idx[(*nidx)++] = i;
                }
            *o = (double)median32(v, c);
        }
    }
    free(v);
    return 0;
}

static uint32_t fbits(float f)
{
    uint32_t u;
    memcpy(&u, &f, sizeof u);
    return u;
}

/* The same as top_ratios_qs, faster: the k-th smallest m2 of every selection (floor, box) comes
 * from a three-pass radix select on the float bits (11, 12 and 8 bits; for floats >= +0 the bit
 * patterns order as the values), all selections at once. Only the first pass reads every
 * candidate; the later passes and the gathering of the ratios run on the candidates at or above
 * the lowest first-pass bucket of any selection, in candidate order. The thresholds, the multisets
 * of ratios and the order of idx are those of top_ratios_qs, so the results are identical. Inputs
 * it does not cover (floors not strictly ascending, more than 4 floors, an m2 that is negative,
 * -0 or NaN) go to top_ratios_qs. */
#define TR_MAXF 4
KERN_API int bk_top_ratios(const float *m2, const float *r, const unsigned char *inb, int n, const float *floors,
                           int nf, int dirf, double min_n, double topf, double *es, int *idx, int *nidx)
{
    if (nf < 1 || nf > TR_MAXF)
        return top_ratios_qs(m2, r, inb, n, floors, nf, dirf, min_n, topf, es, idx, nidx);
    for (int f = 1; f < nf; f++)
        if (!(floors[f] > floors[f - 1]))
            return top_ratios_qs(m2, r, inb, n, floors, nf, dirf, min_n, topf, es, idx, nidx);
    const int ns = 2 * nf; /* selection s = 2 * f + (box ? 0 : 1), the order of es */
    float fl[TR_MAXF];     /* the floors, padded with NaN (r >= NaN is false) */
    for (int f = 0; f < TR_MAXF; f++)
        fl[f] = f < nf ? floors[f] : NAN;
    /* code of a candidate: 2 * level + box, level = the number of floors it reaches (floors
     * ascending: it is in the selections of floors 0 .. level - 1 with its own box flag) */
    uint32_t *h1 = (uint32_t *)calloc((size_t)(nf + 1) * 2 * 2048, sizeof(uint32_t));
    uint32_t *h2 = (uint32_t *)calloc((size_t)ns * 4096, sizeof(uint32_t));
    uint32_t *h3 = (uint32_t *)calloc((size_t)ns * 256, sizeof(uint32_t));
    unsigned char *code = (unsigned char *)malloc((size_t)(n > 0 ? n : 1));
    int *cand = (int *)malloc(sizeof(int) * (size_t)(n > 0 ? n : 1));
    float *v = NULL;
    int rc = 0;
    *nidx = 0;
    if (!h1 || !h2 || !h3 || !code || !cand) {
        rc = -2;
        goto done;
    }
    /* pass 1: top 11 bits (sign 0, exponent, 3 mantissa bits) per code */
    uint32_t umax = 0;
    for (int i = 0; i < n; i++) {
        const uint32_t u = fbits(m2[i]);
        umax = u > umax ? u : umax;
        const float ri = r[i];
        const int lv = (ri >= fl[0]) + (ri >= fl[1]) + (ri >= fl[2]) + (ri >= fl[3]);
        const int c = 2 * lv + (inb[i] != 0);
        code[i] = (unsigned char)c;
        h1[(size_t)c * 2048 + ((u >> 20) & 0x7ff)]++;
    }
    if (umax > 0x7f800000u) { /* an m2 that is negative, -0 or NaN */
        rc = 1;
        goto done;
    }
    long cnt[2 * TR_MAXF], kk[2 * TR_MAXF], below[2 * TR_MAXF];
    uint32_t pre[2 * TR_MAXF], thr[2 * TR_MAXF], lo1 = 0xffffffffu;
    int act[2 * TR_MAXF];
    for (int s = 0; s < ns; s++) {
        const int f = s / 2, box = !(s & 1);
        long m = 0;
        for (int l = f + 1; l <= nf; l++)
            for (int b = 0; b < 2048; b++)
                m += h1[((size_t)l * 2 + box) * 2048 + b];
        cnt[s] = m;
        act[s] = m > 0 && !((double)m < min_n);
        if (!act[s]) {
            es[s] = NAN;
            continue;
        }
        const long k = (long)(int)(topf * (double)(m - 1));
        long c = 0;
        int b = 0;
        for (;; b++) {
            long hb = 0;
            for (int l = f + 1; l <= nf; l++)
                hb += h1[((size_t)l * 2 + box) * 2048 + b];
            if (c + hb > k)
                break;
            c += hb;
        }
        pre[s] = (uint32_t)b;
        kk[s] = k - c;
        below[s] = c;
        if ((uint32_t)b < lo1)
            lo1 = (uint32_t)b;
    }
    if (lo1 == 0xffffffffu)
        goto done; /* no selection has enough candidates */
    /* the candidates at or above the lowest bucket, in order (every later pass needs only these) */
    int nc = 0;
    const uint32_t lob = lo1 << 20;
    for (int i = 0; i < n; i++) {
        cand[nc] = i;
        nc += (fbits(m2[i]) >= lob) & (code[i] >= 2);
    }
    /* pass 2: the next 12 bits of the candidates in a selection's bucket */
    for (int j = 0; j < nc; j++) {
        const int i = cand[j], c = code[i], lv = c >> 1, box = c & 1;
        const uint32_t u = fbits(m2[i]);
        for (int f = 0; f < lv; f++) {
            const int s = 2 * f + !box;
            if (act[s] && (u >> 20) == pre[s])
                h2[(size_t)s * 4096 + ((u >> 8) & 0xfff)]++;
        }
    }
    for (int s = 0; s < ns; s++) {
        if (!act[s])
            continue;
        long c = 0;
        int b = 0;
        while (c + (long)h2[(size_t)s * 4096 + b] <= kk[s])
            c += h2[(size_t)s * 4096 + b++];
        pre[s] = (pre[s] << 12) | (uint32_t)b;
        kk[s] -= c;
        below[s] += c;
    }
    /* pass 3: the last 8 bits */
    for (int j = 0; j < nc; j++) {
        const int i = cand[j], c = code[i], lv = c >> 1, box = c & 1;
        const uint32_t u = fbits(m2[i]);
        for (int f = 0; f < lv; f++) {
            const int s = 2 * f + !box;
            if (act[s] && (u >> 8) == pre[s])
                h3[(size_t)s * 256 + (u & 0xff)]++;
        }
    }
    long off[2 * TR_MAXF], fill[2 * TR_MAXF], tot = 0;
    for (int s = 0; s < ns; s++) {
        off[s] = fill[s] = tot;
        thr[s] = 0xffffffffu; /* above every candidate: an inactive selection takes none */
        if (!act[s])
            continue;
        long c = 0;
        int b = 0;
        while (c + (long)h3[(size_t)s * 256 + b] <= kk[s])
            c += h3[(size_t)s * 256 + b++];
        thr[s] = (pre[s] << 8) | (uint32_t)b;
        below[s] += c;
        tot += cnt[s] - below[s]; /* the candidates with m2 >= thr */
        fill[s] = off[s];
    }
    v = (float *)malloc(sizeof(float) * (size_t)(tot > 0 ? tot : 1));
    if (!v) {
        rc = -2;
        goto done;
    }
    /* the ratios of every selection and the box indexes at floor dirf, in candidate order */
    for (int j = 0; j < nc; j++) {
        const int i = cand[j], c = code[i], lv = c >> 1, box = c & 1;
        const uint32_t u = fbits(m2[i]);
        float ratio = 0.0f;
        int have = 0;
        for (int f = 0; f < lv; f++) {
            const int s = 2 * f + !box;
            if (u >= thr[s]) {
                if (!have) {
                    ratio = sqrtf(m2[i]) / r[i];
                    have = 1;
                }
                v[fill[s]++] = ratio;
                if (box && f == dirf)
                    idx[(*nidx)++] = i;
            }
        }
    }
    for (int s = 0; s < ns; s++)
        if (act[s])
            es[s] = (double)median32(v + off[s], (int)(fill[s] - off[s]));
done:
    free(v), free(h1), free(h2), free(h3), free(code), free(cand);
    if (rc == 1)
        return top_ratios_qs(m2, r, inb, n, floors, nf, dirf, min_n, topf, es, idx, nidx);
    return rc;
}

/* sum and sum of squares of n floats in float64, in 8 interleaved lanes the compiler can vectorise
 * (no reassociation is needed; the order differs from a serial loop, which is exact for the
 * integer grey levels bk_sums is for) */
static void sums8(const float *p, int n, double *sa, double *sb)
{
    double a[8] = { 0 }, b[8] = { 0 };
    int i = 0;
    for (; i + 8 <= n; i += 8)
        for (int j = 0; j < 8; j++) {
            const double v = (double)p[i + j];
            a[j] += v;
            b[j] += v * v;
        }
    for (; i < n; i++) {
        const double v = (double)p[i];
        a[0] += v;
        b[0] += v * v;
    }
    *sa += ((a[0] + a[1]) + (a[2] + a[3])) + ((a[4] + a[5]) + (a[6] + a[7]));
    *sb += ((b[0] + b[1]) + (b[2] + b[3])) + ((b[4] + b[5]) + (b[6] + b[7]));
}

/* sums of y and y^2 over the region and over the box, float64 (exact for integer grey levels, so
 * equal to numpy's sums in any order): s[0..3] = region sum, region sum of squares, box sum, box
 * sum of squares */
KERN_API void bk_sums(const float *y, int H, int W, int stride, int x0, int y0, int x1, int y1, double *s)
{
    double a = 0, b = 0, c = 0, d = 0;
    for (int yy = 0; yy < H; yy++) {
        const float *row = y + (size_t)yy * stride;
        sums8(row, W, &a, &b);
        if (yy >= y0 && yy < y1 && x1 > x0)
            sums8(row + x0, x1 - x0, &c, &d);
    }
    s[0] = a;
    s[1] = b;
    s[2] = c;
    s[3] = d;
}

/* ---- blurmeter.rate: noise floor and increment variances of the stacked tiles ------------- */

/* numpy's float32 add.reduce of a contiguous run (pairwise_sum in umath's loops_utils: below 8
 * values a serial loop, up to 128 eight accumulators combined as a tree, above that split in two
 * halves at a multiple of 8). It reproduces ndarray.sum bit for bit; the 8-lane loop vectorises
 * without reassociation */
static float np_pairwise32(const float *a, ptrdiff_t n)
{
    if (n < 8) {
        float res = -0.0f;
        for (ptrdiff_t i = 0; i < n; i++)
            res += a[i];
        return res;
    }
    if (n <= 128) {
        float r[8];
        for (int j = 0; j < 8; j++)
            r[j] = a[j];
        ptrdiff_t i;
        for (i = 8; i < n - (n % 8); i += 8)
            for (int j = 0; j < 8; j++)
                r[j] += a[i + j];
        float res = ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]));
        for (; i < n; i++)
            res += a[i];
        return res;
    }
    ptrdiff_t n2 = n / 2;
    n2 -= n2 % 8;
    return np_pairwise32(a, n2) + np_pairwise32(a + n2, n - n2);
}

/* Python's a // 2 */
static int floordiv2(int a) { return a >= 0 ? a / 2 : -((1 - a) / 2); }

/* integral image of a t x t tile in float64: I[(y)(t+1) + x] = sum of w over rows < y, columns < x
 * (exact for the 0/1 weights blurmeter passes, so equal to numpy's float32 sum in any order) */
static void integral(const float *w, int t, double *I)
{
    for (int x = 0; x <= t; x++)
        I[x] = 0;
    for (int y = 0; y < t; y++) {
        double s = 0;
        I[(size_t)(y + 1) * (t + 1)] = 0;
        for (int x = 0; x < t; x++) {
            s += w[(size_t)y * t + x];
            I[(size_t)(y + 1) * (t + 1) + x + 1] = I[(size_t)y * (t + 1) + x + 1] + s;
        }
    }
}

/* blurmeter._incr for one tile: (S(x + o) - S(x))^2 * W(x) summed over the pixels whose both ends
 * lie in the t x t tile, over the sum of W there (at least 1e-6), all in float32 as numpy does it:
 * d = a - b, p = d * d * w into a contiguous buffer, 0 + pairwise sum */
static float incr_mean(const float *S, const float *W, const double *I, int t, int ox, int oy, float *buf)
{
    const int xa = ox < 0 ? -ox : 0, xb = t - (ox > 0 ? ox : 0);
    const int ya = oy < 0 ? -oy : 0, yb = t - (oy > 0 ? oy : 0);
    const int w = xb - xa, h = yb - ya;
    if (w <= 0 || h <= 0)
        return 0.0f; /* numpy: an empty sum 0 over 1e-6 */
    float *q = buf;
    for (int y = ya; y < yb; y++, q += w) {
        const float *a = S + (size_t)(y + oy) * t + xa + ox, *b = S + (size_t)y * t + xa, *m = W + (size_t)y * t + xa;
        for (int x = 0; x < w; x++) {
            const float d = a[x] - b[x];
            q[x] = d * d * m[x];
        }
    }
    const float num = 0.0f + np_pairwise32(buf, (ptrdiff_t)w * h);
    const size_t r0 = (size_t)ya * (t + 1), r1 = (size_t)yb * (t + 1);
    float den = (float)(I[r1 + xb] - I[r1 + xa] - I[r0 + xb] + I[r0 + xa]);
    if (den < 1e-6f)
        den = 1e-6f;
    return num / den;
}

/* blurmeter.rate's per-tile arrays from the n stacked t x t tiles S (grey, float32) and Wt (the
 * region, 0/1), t even, contiguous:
 *   nz[i]: np.nan_to_num(np.nanpercentile(dx2, 25) / 0.1015) of the squared x-differences dx2 whose
 *          left pixel lies in the region (0 when none does)
 *   D[i][a][l] (n x ns x nk): _incr at offset ks[l] * steps[a] on the tile for ks[l] <= lag_full, else
 *          on the 2x2-binned tile (Sb = _bin2(S), Wb = _bin2(Wt) > 0.5) at offset ks[l] * steps[a] // 2
 * steps holds ns (dx, dy) pairs. Bit-identical to the numpy code. -> 0, -1 on bad arguments or no
 * memory (the caller then runs the numpy code) */
KERN_API int bk_blur_incr(const float *S, const float *Wt, int n, int t, const int *steps, int ns, const int *ks,
                          int nk, int lag_full, float *nz, float *D)
{
    if (n < 0 || t < 2 || t % 2 || ns < 0 || nk < 0)
        return -1;
    const int tb = t / 2;
    const size_t tt = (size_t)t * t, bb = (size_t)tb * tb;
    float *buf = (float *)malloc(sizeof(float) * (tt + 2 * bb));
    double *I = (double *)malloc(sizeof(double) * ((size_t)(t + 1) * (t + 1) + (size_t)(tb + 1) * (tb + 1)));
    if (!buf || !I) {
        free(buf);
        free(I);
        return -1;
    }
    float *Sb = buf + tt, *Wb = Sb + bb;
    double *Ib = I + (size_t)(t + 1) * (t + 1);
    for (int i = 0; i < n; i++) {
        const float *s = S + (size_t)i * tt, *w = Wt + (size_t)i * tt;
        /* noise floor: the region's squared lag-1 x-differences */
        int m = 0;
        for (int y = 0; y < t; y++) {
            const float *sr = s + (size_t)y * t, *wr = w + (size_t)y * t;
            for (int x = 0; x + 1 < t; x++)
                if (wr[x] > 0) {
                    const float d = sr[x + 1] - sr[x];
                    buf[m++] = d * d;
                }
        }
        nz[i] = m ? quantile32(buf, m, 0.25) / 0.1015f : 0.0f;
        /* 2x2-binned tile, as _bin2: ((a00 + a10) + a01) + a11, times 0.25 */
        for (int y = 0; y < tb; y++)
            for (int x = 0; x < tb; x++) {
                const size_t o = (size_t)(2 * y) * t + 2 * x;
                Sb[(size_t)y * tb + x] = 0.25f * (((s[o] + s[o + t]) + s[o + 1]) + s[o + t + 1]);
                Wb[(size_t)y * tb + x] = 0.25f * (((w[o] + w[o + t]) + w[o + 1]) + w[o + t + 1]) > 0.5f ? 1.0f : 0.0f;
            }
        integral(w, t, I);
        integral(Wb, tb, Ib);
        for (int a = 0; a < ns; a++) {
            const int sx = steps[2 * a], sy = steps[2 * a + 1];
            for (int l = 0; l < nk; l++) {
                const int k = ks[l];
                float v;
                if (k <= lag_full)
                    v = incr_mean(s, w, I, t, sx * k, sy * k, buf);
                else
                    v = incr_mean(Sb, Wb, Ib, tb, floordiv2(sx * k), floordiv2(sy * k), buf);
                D[((size_t)i * ns + a) * nk + l] = v;
            }
        }
    }
    free(buf);
    free(I);
    return 0;
}

/* ---- the direction bins of fastsharp.measures ------------------------------------------- */

/* The selected box edges idx[0..n) (indices into m2 / r / gx / gy): ratio = sqrt(m2) / r in float32, the gradient
 * direction in float32 as numpy (degrees(arctan2(gy, gx)) mod 180, shifted 22.5, floor-divided by 45, mod 4), and per
 * direction bin 0..3 (0, 45, 90, 135 degrees) the median ratio. per[j] = NaN when the bin holds fewer than minn edges.
 * -> 0, < 0 on error. */
KERN_API int bk_dir_medians(const float *m2, const float *r, const float *gx, const float *gy, const int *idx, int n,
                            int minn, double *per)
{
    if (n < 0 || !m2 || !r || !gx || !gy || !idx || !per)
        return -1;
    float *buf = (float *)malloc((size_t)(n > 0 ? n : 1) * sizeof(float));
    unsigned char *bin = (unsigned char *)malloc((size_t)(n > 0 ? n : 1));
    if (!buf || !bin) {
        free(buf);
        free(bin);
        return -2;
    }
    int cnt[4] = { 0, 0, 0, 0 };
    const float deg = (float)(180.0 / 3.14159265358979323846);
    for (int i = 0; i < n; i++) {
        float a = atan2f(gy[idx[i]], gx[idx[i]]) * deg;
        float m = fmodf(a, 180.0f);
        if (m < 0.0f)
            m += 180.0f;
        int b = (int)floorf((m + 22.5f) / 45.0f) % 4;
        bin[i] = (unsigned char)b;
        cnt[b]++;
    }
    for (int j = 0; j < 4; j++) {
        if (cnt[j] < minn || cnt[j] < 1) {
            per[j] = NAN;
            continue;
        }
        int k = 0;
        for (int i = 0; i < n; i++)
            if (bin[i] == j)
                buf[k++] = sqrtf(m2[idx[i]]) / r[idx[i]];
        per[j] = (double)median32(buf, k);
    }
    free(buf);
    free(bin);
    return 0;
}
