// SPDX-License-Identifier: GPL-3.0-or-later
// THROWAWAY research code (motion spike, 2026-10-03): timing prototype of the multi-hypothesis block matcher ("mh")
// as a sharplib-style C++17 kernel. Not runtime, not maintained, not the numpy code's bit-exact twin.
// pocketfft (BSD-3-Clause, header-only, already bundled by sharplib) for the global phase correlation; integral-image
// zero-mean normalised cross-correlation for the blocks. Single thread, scalar C++ (no intrinsics).
// Build: g++ -O2 -std=c++17 -ffp-contract=off -I <sharplib>/src/third_party/pocketfft mh_bench.cpp -o mh_bench
// Input: a binary file per frame: int32 w, int32 h, then w*h uint8 (the 1/4 grey frame). Usage: mh_bench a.bin b.bin [runs]
#include <cstdio>
#include <cstdint>
#include <cstdlib>
#include <cmath>
#include <vector>
#include <algorithm>
#include <chrono>
#include "pocketfft_hdronly.h"
using namespace std;
using namespace pocketfft;

static vector<float> reduce2(const vector<uint8_t> &a, int w, int h, int &w2, int &h2)
{
    w2 = w / 2;
    h2 = h / 2;
    vector<float> o((size_t)w2 * h2);
    for (int y = 0; y < h2; y++)
        for (int x = 0; x < w2; x++)
            o[(size_t)y * w2 + x] =
                0.25f * (a[(size_t)2 * y * w + 2 * x] + a[(size_t)2 * y * w + 2 * x + 1] +
                         a[(size_t)(2 * y + 1) * w + 2 * x] + a[(size_t)(2 * y + 1) * w + 2 * x + 1]);
    return o;
}

struct Peak {
    int dx, dy;
    float s;
};

static vector<Peak> pc_peaks(const vector<float> &A, const vector<float> &B, int w, int h, int k)
{
    vector<float> a(A), b(B);
    double ma = 0, mb = 0;
    for (size_t i = 0; i < a.size(); i++) {
        ma += a[i];
        mb += b[i];
    }
    ma /= a.size();
    mb /= b.size();
    vector<float> hy(h), hx(w);
    for (int i = 0; i < h; i++)
        hy[i] = 0.5f - 0.5f * cosf(2 * 3.14159265f * i / (h - 1));
    for (int i = 0; i < w; i++)
        hx[i] = 0.5f - 0.5f * cosf(2 * 3.14159265f * i / (w - 1));
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            float wn = hy[y] * hx[x];
            a[(size_t)y * w + x] = (a[(size_t)y * w + x] - (float)ma) * wn;
            b[(size_t)y * w + x] = (b[(size_t)y * w + x] - (float)mb) * wn;
        }
    size_t wc = w / 2 + 1;
    vector<complex<float>> FA((size_t)h * wc), FB((size_t)h * wc);
    shape_t sh{ (size_t)h, (size_t)w };
    stride_t si{ (ptrdiff_t)(w * sizeof(float)), (ptrdiff_t)sizeof(float) };
    stride_t so{ (ptrdiff_t)(wc * sizeof(complex<float>)), (ptrdiff_t)sizeof(complex<float>) };
    shape_t ax{ 0, 1 };
    r2c(sh, si, so, ax, true, a.data(), FA.data(), 1.0f, 1);
    r2c(sh, si, so, ax, true, b.data(), FB.data(), 1.0f, 1);
    for (size_t i = 0; i < FA.size(); i++) {
        complex<float> r = FB[i] * conj(FA[i]);
        float m = abs(r) + 1e-6f;
        FA[i] = r / m;
    }
    vector<float> c((size_t)h * w);
    c2r(sh, so, si, ax, false, FA.data(), c.data(), 1.0f, 1);
    vector<Peak> out;
    for (int n = 0; n < k; n++) {
        size_t bi = 0;
        float bv = -1e30f;
        for (size_t i = 0; i < c.size(); i++)
            if (c[i] > bv) {
                bv = c[i];
                bi = i;
            }
        int y = (int)(bi / w), x = (int)(bi % w);
        out.push_back({ x > w / 2 ? x - w : x, y > h / 2 ? y - h : y, bv });
        for (int dy = -6; dy <= 6; dy++)
            for (int dx = -6; dx <= 6; dx++)
                c[(size_t)((y + dy + h) % h) * w + (x + dx + w) % w] = -1e30f;
    }
    return out;
}

// integral image of f(x, y) over w x h, (w+1) x (h+1), double
template <class F> static void integral(vector<double> &I, int w, int h, F f)
{
    I.assign((size_t)(w + 1) * (h + 1), 0.0);
    for (int y = 0; y < h; y++) {
        double row = 0;
        for (int x = 0; x < w; x++) {
            row += f(x, y);
            I[(size_t)(y + 1) * (w + 1) + x + 1] = I[(size_t)y * (w + 1) + x + 1] + row;
        }
    }
}
static inline double bsum(const vector<double> &I, int w, int x, int y, int bs)
{
    size_t W = w + 1;
    return I[(size_t)(y + bs) * W + x + bs] - I[(size_t)y * W + x + bs] - I[(size_t)(y + bs) * W + x] +
           I[(size_t)y * W + x];
}

struct Res {
    vector<Peak> hyps;
    int dom, fg, ok, ny, nx;
};

static Res mh(const vector<float> &A, const vector<float> &B, int w, int h, int bs, int step, int k, int jit,
              float ncc_min, float margin)
{
    Res r;
    r.hyps = pc_peaks(A, B, w, h, k);
    bool zero = false;
    for (auto &p : r.hyps)
        if (p.dx == 0 && p.dy == 0)
            zero = true;
    if (!zero)
        r.hyps.push_back({ 0, 0, 0 });
    int nh = (int)r.hyps.size();
    int ny = (h - bs) / step + 1, nx = (w - bs) / step + 1;
    r.ny = ny;
    r.nx = nx;
    vector<double> Ia, Iaa, Iab, Ib, Ibb;
    integral(Ia, w, h, [&](int x, int y) { return (double)A[(size_t)y * w + x]; });
    integral(Iaa, w, h, [&](int x, int y) {
        double v = A[(size_t)y * w + x];
        return v * v;
    });
    integral(Ib, w, h, [&](int x, int y) { return (double)B[(size_t)y * w + x]; });
    integral(Ibb, w, h, [&](int x, int y) {
        double v = B[(size_t)y * w + x];
        return v * v;
    });
    double n = (double)bs * bs;
    vector<float> best((size_t)nh * ny * nx, -1.f);
    static const int ox[5] = { 0, 1, -1, 0, 0 }, oy[5] = { 0, 0, 0, 1, -1 };
    for (int hi = 0; hi < nh; hi++) {
        for (int o = 0; o < 5; o++) {
            int sx = r.hyps[hi].dx + ox[o] * jit, sy = r.hyps[hi].dy + oy[o] * jit;
            // overlap region of A with B shifted: a(x, y) vs b(x + sx, y + sy)
            int xa0 = max(0, -sx), xa1 = min(w, w - sx), ya0 = max(0, -sy), ya1 = min(h, h - sy);
            if (xa1 - xa0 < bs || ya1 - ya0 < bs)
                continue;
            // only the cross-product integral depends on the shift (the B sums are read at the shifted block position)
            auto at = [&](int x, int y) { return (x >= xa0 && x < xa1 && y >= ya0 && y < ya1); };
            integral(Iab, w, h, [&](int x, int y) {
                return at(x, y) ? (double)A[(size_t)y * w + x] * B[(size_t)(y + sy) * w + x + sx] : 0.0;
            });
            for (int by = 0; by < ny; by++)
                for (int bx = 0; bx < nx; bx++) {
                    int x = bx * step, y = by * step;
                    if (x < xa0 || y < ya0 || x + bs > xa1 || y + bs > ya1)
                        continue;
                    double sa = bsum(Ia, w, x, y, bs), saa = bsum(Iaa, w, x, y, bs);
                    double sb = bsum(Ib, w, x + sx, y + sy, bs), sbb = bsum(Ibb, w, x + sx, y + sy, bs),
                           sab = bsum(Iab, w, x, y, bs);
                    double va = saa - sa * sa / n, vb = sbb - sb * sb / n;
                    if (va <= 4 * n || vb <= 4 * n)
                        continue;
                    float ncc = (float)((sab - sa * sb / n) / sqrt(va * vb));
                    float &dst = best[((size_t)hi * ny + by) * nx + bx];
                    if (ncc > dst)
                        dst = ncc;
                }
        }
    }
    vector<int> votes(nh, 0);
    for (int i = 0; i < ny * nx; i++) {
        int bi = 0;
        float bv = -1;
        for (int hi = 0; hi < nh; hi++)
            if (best[(size_t)hi * ny * nx + i] > bv) {
                bv = best[(size_t)hi * ny * nx + i];
                bi = hi;
            }
        if (bv >= ncc_min)
            votes[bi]++;
    }
    r.dom = (int)(max_element(votes.begin(), votes.end()) - votes.begin());
    r.fg = r.ok = 0;
    for (int i = 0; i < ny * nx; i++) {
        int bi = 0;
        float bv = -1;
        for (int hi = 0; hi < nh; hi++)
            if (best[(size_t)hi * ny * nx + i] > bv) {
                bv = best[(size_t)hi * ny * nx + i];
                bi = hi;
            }
        float nd = best[(size_t)r.dom * ny * nx + i];
        if (bv > 0)
            r.ok++;
        if (bi != r.dom && bv >= ncc_min && nd > -0.99f && bv - nd >= margin)
            r.fg++;
    }
    return r;
}

static bool load(const char *p, vector<uint8_t> &d, int &w, int &h)
{
    FILE *f = fopen(p, "rb");
    if (!f)
        return false;
    if (fread(&w, 4, 1, f) != 1 || fread(&h, 4, 1, f) != 1) {
        fclose(f);
        return false;
    }
    d.resize((size_t)w * h);
    size_t got = fread(d.data(), 1, d.size(), f);
    fclose(f);
    return got == d.size();
}

int main(int argc, char **argv)
{
    if (argc < 3)
        return 2;
    vector<uint8_t> a, b;
    int w, h, w2, h2;
    if (!load(argv[1], a, w, h) || !load(argv[2], b, w, h))
        return 3;
    int runs = argc > 3 ? atoi(argv[3]) : 10;
    vector<double> t;
    Res r;
    for (int i = 0; i < runs; i++) {
        auto t0 = chrono::steady_clock::now();
        auto A = reduce2(a, w, h, w2, h2), B = reduce2(b, w, h, w2, h2);
        auto t1 = chrono::steady_clock::now();
        r = mh(A, B, w2, h2, 24, 12, 3, 1, 0.5f, 0.15f);
        auto t2 = chrono::steady_clock::now();
        t.push_back(chrono::duration<double, milli>(t2 - t0).count());
        if (i == 0)
            fprintf(stderr, "reduce %.2f ms\n", chrono::duration<double, milli>(t1 - t0).count());
    }
    sort(t.begin(), t.end());
    printf("hyps:");
    for (auto &p : r.hyps)
        printf(" (%d,%d)", p.dx, p.dy);
    printf(" dom %d fg %d ok %d grid %dx%d  median %.1f ms min %.1f ms (%d runs)\n", r.dom, r.fg, r.ok, r.nx, r.ny,
           t[t.size() / 2], t[0], runs);
}
