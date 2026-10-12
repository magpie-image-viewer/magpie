// PROTOTYPE, not runtime code.
// Timing model of the RAW-view pass (notes/eagle/proto/2026-10-12-viewpass.py) as a second band-parallel phase over a
// finished RGB8 frame: in -> out, row bands of BAND output rows, each band reads its halo rows from the input frame
// (already rendered, so nothing is recomputed). Same maths as the numpy prototype:
//   chroma: 2x2 mean to half resolution, guided filter of Cb, Cr with Y as guide (box radius RC half px, eps), bilinear
//           x2 upsample;
//   luma:   self-guided filter radius 1 blended by LW, then cored unsharp mask (Gaussian sigma 0.8, 5 taps).
// Written for clarity first; loops are plain so the compiler can vectorise them. Not tuned.
// Build: g++ -O3 -march=native -std=c++17 -pthread 2026-10-12-viewpass-bench.cpp -o vpbench
// Run:   ./vpbench [threads] [W] [H]   (prints ms per frame, median of 9 runs; checks numpy parity on a small image
//        when given "check <in.rgb> <out.rgb> W H s" is not implemented: timing only)
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <thread>
#include <vector>

struct Params {
    int rc = 3; // chroma guided-filter box radius: half-res px, or quarter-res px when fast
    bool fast = true; // fast guided filter: statistics on the quarter grid (2x2 means of the half-res planes)
    float eps_c = 0; // (3 s)^2
    float lw = 0.25f; // luma NR weight
    float eps_l = 0; // (1 s)^2
    float amount = 0.5f; // USM amount
    float core = 0; // (2 s)^2
};


// box mean of radius r over a (h x w) float plane, rows/cols clamped; out may not alias in.
static void box(const float *in, float *out, float *tmp, int h, int w, int r)
{
    const float k = 1.f / float((2 * r + 1) * (2 * r + 1));
    for (int y = 0; y < h; y++) { // vertical sums
        float *t = tmp + (size_t)y * w;
        for (int x = 0; x < w; x++)
            t[x] = 0.f;
        for (int d = -r; d <= r; d++) {
            const float *s = in + (size_t)std::min(std::max(y + d, 0), h - 1) * w;
            for (int x = 0; x < w; x++)
                t[x] += s[x];
        }
    }
    for (int y = 0; y < h; y++) { // horizontal: direct sum of 2r+1 taps (vectorises; r <= 3 here), edges clamped
        const float *t = tmp + (size_t)y * w;
        float *o = out + (size_t)y * w;
        for (int x = 0; x < std::min(r, w); x++) {
            float acc = 0.f;
            for (int d = -r; d <= r; d++)
                acc += t[std::min(std::max(x + d, 0), w - 1)];
            o[x] = acc * k;
        }
        for (int x = r; x < w - r; x++)
            o[x] = t[x - r]; // shifted-row adds: the x loop vectorises
        for (int d = -r + 1; d <= r; d++)
            for (int x = r; x < w - r; x++)
                o[x] += t[x + d];
        for (int x = r; x < w - r; x++)
            o[x] *= k;
        for (int x = std::max(r, w - r); x < w; x++) {
            float acc = 0.f;
            for (int d = -r; d <= r; d++)
                acc += t[std::min(std::max(x + d, 0), w - 1)];
            o[x] = acc * k;
        }
    }
}

// guided filter: q = box(a) I + box(b), a = cov(I,p)/(var I + eps), b = mean p - a mean I
static void guided(const float *I, const float *p, float *q, int h, int w, int r, float eps, std::vector<float> &ws)
{
    const size_t n = (size_t)h * w;
    ws.resize(7 * n);
    float *mI = ws.data(), *mp = mI + n, *mIp = mp + n, *mII = mIp + n, *tmp = mII + n, *a = tmp + n, *b = a + n;
    for (size_t i = 0; i < n; i++) {
        a[i] = I[i] * p[i];
        b[i] = I[i] * I[i];
    }
    box(I, mI, tmp, h, w, r);
    box(p, mp, tmp, h, w, r);
    box(a, mIp, tmp, h, w, r);
    box(b, mII, tmp, h, w, r);
    for (size_t i = 0; i < n; i++) {
        const float var = mII[i] - mI[i] * mI[i], cov = mIp[i] - mI[i] * mp[i];
        a[i] = cov / (var + eps);
        b[i] = mp[i] - a[i] * mI[i];
    }
    box(a, mI, tmp, h, w, r); // reuse mI, mp for box(a), box(b)
    box(b, mp, tmp, h, w, r);
    for (size_t i = 0; i < n; i++)
        q[i] = mI[i] * I[i] + mp[i];
}

// 2x2 mean of a (h x w) plane into (h/2 x w/2)
static void half2(const float *in, float *out, int h, int w)
{
    const int h2 = h / 2, w2 = w / 2;
    for (int y = 0; y < h2; y++) {
        const float *a = in + (size_t)(2 * y) * w, *b = a + w;
        float *o = out + (size_t)y * w2;
        for (int x = 0; x < w2; x++)
            o[x] = 0.25f * (a[2 * x] + a[2 * x + 1] + b[2 * x] + b[2 * x + 1]);
    }
}

// fast guided filter of two chroma planes with one guide (He and Sun 2015): statistics and coefficients on the
// 2x2-subsampled grid, shared guide mean / variance, coefficients upsampled bilinearly (3/4, 1/4 weights), applied on
// the input grid. h, w even.
static void guided2_fast(const float *I, const float *p1, const float *p2, float *q1, float *q2, int h, int w, int r,
                         float eps, std::vector<float> &ws)
{
    const int h2 = h / 2, w2 = w / 2;
    const size_t n = (size_t)h2 * w2;
    ws.resize(14 * n);
    float *Is = ws.data(), *s1 = Is + n, *s2 = s1 + n, *mI = s2 + n, *vI = mI + n, *m1 = vI + n, *m2 = m1 + n,
          *c1 = m2 + n, *c2 = c1 + n, *tmp = c2 + n, *a1 = tmp + n, *b1 = a1 + n, *a2 = b1 + n, *b2 = a2 + n;
    half2(I, Is, h, w);
    half2(p1, s1, h, w);
    half2(p2, s2, h, w);
    for (size_t i = 0; i < n; i++) {
        a1[i] = Is[i] * Is[i];
        b1[i] = Is[i] * s1[i];
        a2[i] = Is[i] * s2[i];
    }
    box(Is, mI, tmp, h2, w2, r);
    box(a1, vI, tmp, h2, w2, r);
    box(s1, m1, tmp, h2, w2, r);
    box(s2, m2, tmp, h2, w2, r);
    box(b1, c1, tmp, h2, w2, r);
    box(a2, c2, tmp, h2, w2, r);
    for (size_t i = 0; i < n; i++) {
        const float inv = 1.f / (vI[i] - mI[i] * mI[i] + eps);
        const float A1 = (c1[i] - mI[i] * m1[i]) * inv, A2 = (c2[i] - mI[i] * m2[i]) * inv;
        a1[i] = A1;
        b1[i] = m1[i] - A1 * mI[i];
        a2[i] = A2;
        b2[i] = m2[i] - A2 * mI[i];
    }
    box(a1, Is, tmp, h2, w2, r); // reuse buffers: box(a1) -> Is, box(b1) -> s1, box(a2) -> s2, box(b2) -> mI
    box(b1, s1, tmp, h2, w2, r);
    box(a2, s2, tmp, h2, w2, r);
    box(b2, mI, tmp, h2, w2, r);
    // apply: per output row, blend the two coefficient rows vertically (3/4, 1/4), then horizontally with the fixed
    // even / odd pattern of a x2 bilinear upsample (x = 2j: 3/4 [j] + 1/4 [j-1]; x = 2j+1: 3/4 [j] + 1/4 [j+1])
    std::vector<float> rA1(w2 + 2), rB1(w2 + 2), rA2(w2 + 2), rB2(w2 + 2);
    for (int y = 0; y < h; y++) {
        const int k = std::min(y / 2, h2 - 1), k2 = std::min(std::max((y & 1) ? k + 1 : k - 1, 0), h2 - 1);
        const size_t o0 = (size_t)k * w2, o1 = (size_t)k2 * w2;
        for (int j = 0; j < w2; j++) {
            rA1[j + 1] = 0.75f * Is[o0 + j] + 0.25f * Is[o1 + j];
            rB1[j + 1] = 0.75f * s1[o0 + j] + 0.25f * s1[o1 + j];
            rA2[j + 1] = 0.75f * s2[o0 + j] + 0.25f * s2[o1 + j];
            rB2[j + 1] = 0.75f * mI[o0 + j] + 0.25f * mI[o1 + j];
        }
        rA1[0] = rA1[1];
        rB1[0] = rB1[1];
        rA2[0] = rA2[1];
        rB2[0] = rB2[1]; // clamped ends
        rA1[w2 + 1] = rA1[w2];
        rB1[w2 + 1] = rB1[w2];
        rA2[w2 + 1] = rA2[w2];
        rB2[w2 + 1] = rB2[w2];
        const float *g = I + (size_t)y * w;
        float *q1r = q1 + (size_t)y * w, *q2r = q2 + (size_t)y * w;
        for (int j = 0; j < w2; j++) {
            const float ae1 = 0.75f * rA1[j + 1] + 0.25f * rA1[j], ao1 = 0.75f * rA1[j + 1] + 0.25f * rA1[j + 2];
            const float be1 = 0.75f * rB1[j + 1] + 0.25f * rB1[j], bo1 = 0.75f * rB1[j + 1] + 0.25f * rB1[j + 2];
            const float ae2 = 0.75f * rA2[j + 1] + 0.25f * rA2[j], ao2 = 0.75f * rA2[j + 1] + 0.25f * rA2[j + 2];
            const float be2 = 0.75f * rB2[j + 1] + 0.25f * rB2[j], bo2 = 0.75f * rB2[j + 1] + 0.25f * rB2[j + 2];
            q1r[2 * j] = ae1 * g[2 * j] + be1;
            q1r[2 * j + 1] = ao1 * g[2 * j + 1] + bo1;
            q2r[2 * j] = ae2 * g[2 * j] + be2;
            q2r[2 * j + 1] = ao2 * g[2 * j + 1] + bo2;
        }
    }
}

struct Ctx {
    const uint8_t *in;
    uint8_t *out;
    int W, H;
    Params P;
};

static int BAND = 64; // output rows per task (env VPBAND)
static int TILE = 512; // output columns per task (env VPTILE); tiles keep the working set in L2/L3

// One task: output rows [r0, r1) x columns [c0, c1). Every intermediate covers the task plus its halo; the input
// frame is clamped at its borders. r0, c0 even.
static void task(const Ctx &C, int r0, int r1, int c0, int c1)
{
    const int W = C.W, H = C.H;
    const int LH = 4; // luma halo: self-guided r 1 (2 box passes) + USM radius 2
    // chroma halo in half px: 2 box passes of radius rc (x2 on the quarter grid when fast) + the upsamples; even
    const int CH = C.P.fast ? 4 * C.P.rc + 4 : 2 * C.P.rc + 2;
    const int y0 = r0 - LH, x0 = c0 - LH, h = (r1 - r0) + 2 * LH, w = (c1 - c0) + 2 * LH;
    const int hy0 = r0 / 2 - CH, hx0 = c0 / 2 - CH;
    const int hh = ((r1 - r0 + 1) / 2 + 2 * CH + 1) & ~1, hw = ((c1 - c0 + 1) / 2 + 2 * CH + 1) & ~1;
    thread_local std::vector<float> Y, Yd, Yb, Yh, Cb, Cr, Cbq, Crq, ws, rowb, rowr;
    Y.resize((size_t)h * w);
    Yd.resize((size_t)h * w);
    Yb.resize((size_t)h * w);
    Yh.resize((size_t)hh * hw);
    Cb.resize((size_t)hh * hw);
    Cr.resize((size_t)hh * hw);
    Cbq.resize((size_t)hh * hw);
    Crq.resize((size_t)hh * hw);
    rowb.resize(hw);
    rowr.resize(hw);
    auto px = [&](int y, int x) { // clamped input pixel
        y = std::min(std::max(y, 0), H - 1);
        x = std::min(std::max(x, 0), W - 1);
        return C.in + ((size_t)y * W + x) * 3;
    };
    // 1. full-res luma of the task + halo
    for (int y = 0; y < h; y++) {
        float *o = &Y[(size_t)y * w];
        const int yy = std::min(std::max(y0 + y, 0), H - 1);
        const int xa = std::max(0, -x0), xb = std::min(w, W - x0); // unclamped span
        const uint8_t *s = C.in + ((size_t)yy * W + x0) * 3;
        for (int x = 0; x < xa; x++) {
            const uint8_t *p = px(yy, x0 + x);
            o[x] = 0.299f * p[0] + 0.587f * p[1] + 0.114f * p[2];
        }
        for (int x = xa; x < xb; x++)
            o[x] = 0.299f * s[3 * x] + 0.587f * s[3 * x + 1] + 0.114f * s[3 * x + 2];
        for (int x = xb; x < w; x++) {
            const uint8_t *p = px(yy, x0 + x);
            o[x] = 0.299f * p[0] + 0.587f * p[1] + 0.114f * p[2];
        }
    }
    // 2. half-res Y, Cb, Cr: 2x2 means (clamped at the frame border)
    for (int y = 0; y < hh; y++) {
        const int sy = 2 * (hy0 + y);
        const bool rows_in = sy >= 0 && sy + 1 < H;
        for (int x = 0; x < hw; x++) {
            const int sx = 2 * (hx0 + x);
            const uint8_t *a, *b, *c, *d;
            if (rows_in && sx >= 0 && sx + 1 < W) { // interior: no clamps
                a = C.in + ((size_t)sy * W + sx) * 3;
                b = a + 3;
                c = a + (size_t)W * 3;
                d = c + 3;
            } else {
                a = px(sy, sx);
                b = px(sy, sx + 1);
                c = px(sy + 1, sx);
                d = px(sy + 1, sx + 1);
            }
            const float r = 0.25f * (a[0] + b[0] + c[0] + d[0]), g = 0.25f * (a[1] + b[1] + c[1] + d[1]),
                        bl = 0.25f * (a[2] + b[2] + c[2] + d[2]);
            const size_t i = (size_t)y * hw + x;
            Yh[i] = 0.299f * r + 0.587f * g + 0.114f * bl;
            Cb[i] = -0.168736f * r - 0.331264f * g + 0.5f * bl;
            Cr[i] = 0.5f * r - 0.418688f * g - 0.081312f * bl;
        }
    }
    if (C.P.fast) {
        guided2_fast(Yh.data(), Cb.data(), Cr.data(), Cbq.data(), Crq.data(), hh, hw, C.P.rc, C.P.eps_c, ws);
    } else {
        guided(Yh.data(), Cb.data(), Cbq.data(), hh, hw, C.P.rc, C.P.eps_c, ws);
        guided(Yh.data(), Cr.data(), Crq.data(), hh, hw, C.P.rc, C.P.eps_c, ws);
    }
    // 3. luma NR (self-guided r 1), then the Gaussian blur for the USM
    if (C.P.lw > 0) {
        guided(Y.data(), Y.data(), Yd.data(), h, w, 1, C.P.eps_l, ws);
        for (size_t i = 0; i < Y.size(); i++)
            Y[i] += C.P.lw * (Yd[i] - Y[i]);
    }
    static const float g5[5] = { 0.0539f, 0.2442f, 0.4038f, 0.2442f, 0.0539f }; // sigma 0.8, normalised
    for (int y = 2; y < h - 2; y++) {
        float *o = &Yd[(size_t)y * w];
        const float *a = &Y[(size_t)(y - 2) * w], *b = a + w, *c = b + w, *d = c + w, *e = d + w;
        for (int x = 0; x < w; x++)
            o[x] = g5[0] * (a[x] + e[x]) + g5[1] * (b[x] + d[x]) + g5[2] * c[x];
    }
    for (int y = 2; y < h - 2; y++) {
        const float *s = &Yd[(size_t)y * w];
        float *o = &Yb[(size_t)y * w];
        for (int x = 2; x < w - 2; x++)
            o[x] = g5[0] * (s[x - 2] + s[x + 2]) + g5[1] * (s[x - 1] + s[x + 1]) + g5[2] * s[x];
    }
    // 4. output: cored USM; chroma upsampled x2 (bilinear, sample centres of the 2x2 means: weights 3/4, 1/4)
    for (int yy = r0; yy < r1; yy++) {
        // vertical interpolation of the chroma rows into rowb / rowr (half-res width)
        const int k = yy / 2 - hy0; // half row holding yy
        const int k2 = (yy & 1) ? k + 1 : k - 1;
        for (int x = 0; x < hw; x++) {
            rowb[x] = 0.75f * Cbq[(size_t)k * hw + x] + 0.25f * Cbq[(size_t)k2 * hw + x];
            rowr[x] = 0.75f * Crq[(size_t)k * hw + x] + 0.25f * Crq[(size_t)k2 * hw + x];
        }
        const float *yr = &Y[(size_t)(yy - y0) * w + LH], *br = &Yb[(size_t)(yy - y0) * w + LH];
        uint8_t *o = C.out + ((size_t)yy * W + c0) * 3;
        const int n = c1 - c0; // c0 even: output x = 2j + e sits on half column c0 / 2 + j - hx0
        thread_local std::vector<float> fcb, fcr;
        fcb.resize(n + 1);
        fcr.resize(n + 1);
        const int j0 = c0 / 2 - hx0;
        for (int j = 0; j < (n + 1) / 2; j++) {
            const int k = j0 + j;
            fcb[2 * j] = 0.75f * rowb[k] + 0.25f * rowb[k - 1];
            fcb[2 * j + 1] = 0.75f * rowb[k] + 0.25f * rowb[k + 1];
            fcr[2 * j] = 0.75f * rowr[k] + 0.25f * rowr[k - 1];
            fcr[2 * j + 1] = 0.75f * rowr[k] + 0.25f * rowr[k + 1];
        }
        for (int x = 0; x < n; x++) {
            const float cb = fcb[x], cr = fcr[x];
            float d = yr[x] - br[x];
            d = d * d * d / (d * d + C.P.core + 1e-12f);
            const float yv = yr[x] + C.P.amount * d;
            const float r = yv + 1.402f * cr, g = yv - 0.344136f * cb - 0.714136f * cr, b = yv + 1.772f * cb;
            o[3 * x] = (uint8_t)std::min(255.f, std::max(0.f, r + 0.5f));
            o[3 * x + 1] = (uint8_t)std::min(255.f, std::max(0.f, g + 0.5f));
            o[3 * x + 2] = (uint8_t)std::min(255.f, std::max(0.f, b + 0.5f));
        }
    }
}

int main(int argc, char **argv)
{
    const int threads = argc > 1 ? atoi(argv[1]) : 16;
    const int W = argc > 2 ? atoi(argv[2]) : 8192, H = argc > 3 ? atoi(argv[3]) : 5464;
    const float s = argc > 4 ? (float)atof(argv[4]) : 7.0f;
    if (getenv("VPBAND"))
        BAND = atoi(getenv("VPBAND"));
    if (getenv("VPTILE"))
        TILE = atoi(getenv("VPTILE"));
    std::vector<uint8_t> in((size_t)W * H * 3), out(in.size());
    uint32_t z = 12345;
    for (auto &v : in) {
        z = z * 1664525u + 1013904223u;
        v = (uint8_t)(96 + ((z >> 24) & 63));
    }
    Ctx C{ in.data(), out.data(), W, H, Params{} };
    C.P.eps_c = 9 * s * s;
    C.P.eps_l = s * s;
    C.P.core = 4 * s * s;
    // env VPMODE: "fast" (default: fast chroma, rc 1 / 2 by s, luma NR off), "fastl" (+ luma NR), "half" (half-res GF)
    const char *mode = getenv("VPMODE") ? getenv("VPMODE") : "fast";
    C.P.fast = mode[0] == 'f';
    C.P.lw = (std::string(mode) == "fast") ? 0.f : (s >= 3 ? 0.25f : 0.f);
    C.P.rc = C.P.fast ? (s >= 5 ? 2 : 1) : (s >= 2.5 ? 3 : 2);
    const int nb = (H + BAND - 1) / BAND, nt = (W + TILE - 1) / TILE, tasks = nb * nt;
    std::vector<double> ms;
    for (int rep = 0; rep < 11; rep++) {
        auto t0 = std::chrono::steady_clock::now();
        std::atomic<int> next{ 0 };
        std::vector<std::thread> pool;
        for (int t = 0; t < threads; t++)
            pool.emplace_back([&] {
                for (int i; (i = next++) < tasks;) {
                    const int b = i / nt, c = i % nt;
                    task(C, b * BAND, std::min(H, (b + 1) * BAND), c * TILE, std::min(W, (c + 1) * TILE));
                }
            });
        for (auto &t : pool)
            t.join();
        ms.push_back(std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count());
    }
    std::sort(ms.begin(), ms.end());
    printf("%s threads %d  %dx%d  band %d tile %d  s %.1f  lw %.2f rc %d: median %.1f ms (min %.1f, max %.1f)\n", mode,
           threads, W, H, BAND, TILE, s, C.P.lw, C.P.rc, ms[5], ms[0], ms[10]);
    unsigned long long cs = 0;
    for (auto v : out)
        cs += v;
    printf("checksum %llu\n", cs);
}
