// SPDX-License-Identifier: GPL-3.0-or-later
// web/engine/frame.cpp - the JPEG half of the native first pass for the browser engine (step 2a of
// notes/2026-12-07-browser-port-spike.md section 13): the columns fastframe.analyse writes from the full-size camera JPEG
// and the PRVW preview, with the same kernels. sharplib (sharp_jpeg_luma) and field/native's boxkern.c and focuskern.c
// are linked unchanged; this file ports only the glue of field/fastframe.py, field/fastsharp.py (measures),
// field/sharp.py (region, _stripes, exact_mean_std) and field/frame.py (the descriptors), and writes the row as JSON.
// The Blur Meter (field/blurmeter.py, the Motion switch) is not ported (owner, 2026-12-08: "Motion blur - let's not
// bother with porting or exposing it at all at the moment. It needs more work on a fundamental level").
// Rounding follows Python and numpy: round(x, n) is correctly rounded with ties to even (printf does the same), and
// numpy's float32 .round(1) is rint(x * 10) / 10 in float32.
#include "json.h"
#include "sharp/jpeg.h"
#include "sharp/measure.h"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

extern "C" {
// field/native/boxkern.c and focuskern.c (no headers: the Python side declares them with ctypes)
int bk_sharp_pass(const float *y, int H, int W, int stride, const int *stripes, int ns, int x0, int y0, int x1, int y1,
                  int ctx, float floor0, int krange, float *m2, float *rr, unsigned char *inb, float *gxo, float *gyo,
                  int cap, double *lap);
int bk_top_ratios(const float *m2, const float *r, const unsigned char *inb, int n, const float *floors, int nf,
                  int dirf, double min_n, double topf, double *es, int *idx, int *nidx);
int bk_dir_medians(const float *m2, const float *r, const float *gx, const float *gy, const int *idx, int n, int minn,
                   double *per);
void bk_sums(const float *y, int H, int W, int stride, int x0, int y0, int x1, int y1, double *s);
int fk_box_resample_u8(const unsigned char *src, long ss, int H, int W, float b0, float b1, float b2, float b3, int ow,
                       int oh, float *out);
}

namespace {

const double NaN = std::nan("");

// field/sharp.py
const int FLOORS[3] = { 25, 40, 60 };
const int K_RANGE = 21, MIN_EDGES = 30;
const double TOP = 0.10, RING = 0.5, RING_PX = 400, MAX_BOX = 1200;
// field/frame.py
const int GDESC_W = 32, GDESC_H = 22, DESC = 12;

// Python's round(x, nd): correctly rounded, ties to even (CPython formats with the same rule and parses back)
double pyround(double x, int nd)
{
    if (!std::isfinite(x))
        return x;
    char b[64];
    snprintf(b, sizeof b, "%.*f", nd, x);
    return strtod(b, nullptr);
}
long pyround_int(double x) { return (long)std::nearbyint(x); } // round(x) to an int (ties to even)

// numpy's float32 a.round(1): multiply, rint and divide in float32
float np_round1(float v) { return std::nearbyintf(v * 10.0f) / 10.0f; }

// float(yb.mean()), float(yb.std()) of the box as field/sharp.exact_mean_std computes them: from the exact integer sums
// of the grey levels (b1, b2 from bk_sums, exact in double), mean = b1 / n, SD = sqrt(n * b2 - b1^2) / n with the
// numerator in 128-bit integers; Python's int / int, float(int) and math.sqrt round the same way. __int128 is fine
// for emcc only: a port to sharplib (MSVC) needs int64, which holds n * b2 for boxes up to ~1.2e7 px
void exact_mean_std(double b1, double b2, long n, double *mean, double *sd)
{
    const __int128 i1 = (__int128)(int64_t)b1, i2 = (__int128)(int64_t)b2, num = (__int128)n * i2 - i1 * i1;
    *mean = b1 / (double)n;
    *sd = std::sqrt(num > 0 ? (double)num : 0.0) / (double)n;
}

using mw::Json;

// sharp._stripes: row stripes [a, b) of 64 rows covering <= budget pixels, evenly spread
std::vector<int> stripes(int H, int W, long budget)
{
    long n = (H + 63) / 64;
    long keep = std::max(1L, std::min(n, budget / std::max((long)W * 64, 1L)));
    double step = (double)n / (double)keep;
    std::vector<int> st;
    for (long i = 0; i < keep; i++) {
        int a = (int)(long)(i * step) * 64;
        st.push_back(a);
        st.push_back(std::min(H, a + 64));
    }
    return st;
}

// fastsharp.measures(y, box) on a uint8 crop (cw x ch); box in crop pixels (floats); ring: false gives NaN ring values
// (a multi frame)
void measures(Json &J, const uint8_t *crop, int cw, int ch, const double *box, bool ring)
{
    const int H = ch, W = cw;
    int x0 = (int)pyround_int(box[0]), y0 = (int)pyround_int(box[1]), x1 = (int)pyround_int(box[2]),
        y1 = (int)pyround_int(box[3]);
    x0 = std::max(1, x0), y0 = std::max(1, y0), x1 = std::min(W - 1, x1), y1 = std::min(H - 1, y1);
    double es[6] = { NaN, NaN, NaN, NaN, NaN, NaN };
    double mb = NaN, mb_dir = NaN, lapn = NaN, rlapn = NaN, mean = NaN, sd = NaN;
    std::string dirs;
    long box_px = (long)std::max(0, x1 - x0) * std::max(0, y1 - y0);
    if (!(x1 - x0 < 16 || y1 - y0 < 16 || std::min(H, W) < 24)) {
        std::vector<float> y((size_t)W * H);
        for (size_t i = 0; i < y.size(); i++)
            y[i] = crop[i];
        std::vector<int> st = stripes(H, W, 600000);
        long cap = 0;
        for (size_t i = 0; i < st.size(); i += 2)
            cap += st[i + 1] - st[i];
        cap *= std::max(W - 4, 0);
        size_t c1 = (size_t)std::max(cap, 1L);
        std::vector<float> m2(c1), r(c1), gx(c1), gy(c1);
        std::vector<unsigned char> inb(c1);
        double lap[4] = { 0, 0, 0, 0 };
        int n = bk_sharp_pass(y.data(), H, W, W, st.data(), (int)st.size() / 2, x0, y0, x1, y1, K_RANGE / 2 + 3,
                              (float)FLOORS[0], K_RANGE, m2.data(), r.data(), inb.data(), gx.data(), gy.data(),
                              (int)cap, lap);
        if (n < 0)
            throw "bk_sharp_pass failed";
        float fl[3] = { 25.f, 40.f, 60.f };
        std::vector<int> idx((size_t)std::max(n, 1));
        int nidx = 0;
        if (bk_top_ratios(m2.data(), r.data(), inb.data(), n, fl, 3, 1, (double)MIN_EDGES / TOP, 1 - TOP, es,
                          idx.data(), &nidx))
            throw "bk_top_ratios failed";
        if (std::isfinite(es[2])) {
            double per[4];
            if (bk_dir_medians(m2.data(), r.data(), gx.data(), gy.data(), idx.data(), nidx, 15, per) != 0)
                throw "bk_dir_medians failed";
            int fin = 0, imin = -1;
            double lo = 0, hi = 0;
            for (int i = 0; i < 4; i++)
                if (std::isfinite(per[i])) {
                    if (!fin || per[i] < lo)
                        lo = per[i], imin = i;
                    if (!fin || per[i] > hi)
                        hi = per[i];
                    fin++;
                }
            if (fin >= 3) {
                const int deg[4] = { 0, 45, 90, 135 };
                mb = 1 - lo / hi;
                mb_dir = deg[imin];
                char b[32];
                for (int i = 0; i < 4; i++) {
                    if (std::isnan(
                            per[i])) // Python's f'{v:.3f}' writes "nan" whatever the sign bit; printf may write "-nan"
                        snprintf(b, sizeof b, "%snan", i ? " " : "");
                    else
                        snprintf(b, sizeof b, "%s%.3f", i ? " " : "", per[i]);
                    dirs += b;
                }
            }
        }
        double S[4];
        bk_sums(y.data(), H, W, W, x0, y0, x1, y1, S);
        exact_mean_std(S[2], S[3], (long)(x1 - x0) * (y1 - y0), &mean, &sd);
        double n_all = (double)W * H, n_b = (double)(x1 - x0) * (y1 - y0), no = std::max(n_all - n_b, 1.0);
        double a = (S[1] - S[3]) / no - ((S[0] - S[2]) / no) * ((S[0] - S[2]) / no);
        double rstd = std::sqrt(std::max(a, 0.0));
        if (lap[1] != 0)
            lapn = std::sqrt(lap[0] / lap[1]) / std::max(sd, 1.0);
        if (lap[3] > 256)
            rlapn = std::sqrt(lap[2] / lap[3]) / std::max(rstd, 1.0);
    }
    for (int j = 0; j < 3; j++) {
        char k[16];
        snprintf(k, sizeof k, "box_es%d", FLOORS[j]);
        J.num(k, es[2 * j]);
        snprintf(k, sizeof k, "ring_es%d", FLOORS[j]);
        J.num(k, ring ? es[2 * j + 1] : NaN);
    }
    J.num("box_mb", mb);
    J.num("box_mb_dir", mb_dir);
    J.str("box_es_dirs", dirs);
    J.num("box_lapn", lapn);
    J.num("ring_lapn", ring ? rlapn : NaN);
    J.num("box_mean", mean);
    J.num("box_std", sd);
    J.integer("box_px", box_px);
}

// the luma of a whole JPEG (the PRVW preview) or of a region of it; false when it does not decode
// (W x H: the JPEG's size; sharp_jpeg_size needs turbojpeg, which the wasm build leaves out)
bool luma(const uint8_t *jpg, size_t n, int W, int H, const ic_box *region, std::vector<uint8_t> &out, int *w, int *h)
{
    ic_box all = { 0, 0, W, H };
    const ic_box *b = region ? region : &all;
    *w = b->x1 - b->x0, *h = b->y1 - b->y0;
    out.assign((size_t)*w * *h, 0);
    ic_image im = { out.data(), *w, *h, (ptrdiff_t)*w, IC_U8, IC_GREY };
    return sharp_jpeg_luma(jpg, n, b, &im) == IC_OK;
}

// sharp.region: the central MAX_BOX px of a very large box m plus the ring margin, clipped to the image (W x H); the
// box it measures in *bx0..*by1 (image px)
ic_box region_of(const double m4[4], int W, int H, double *bx0, double *by0, double *bx1, double *by1)
{
    const double mx0 = m4[0], my0 = m4[1], mx1 = m4[2], my1 = m4[3];
    double cx = (mx0 + mx1) / 2, cy = (my0 + my1) / 2;
    *bx0 = std::max(mx0, cx - MAX_BOX / 2), *bx1 = std::min(mx1, cx + MAX_BOX / 2);
    *by0 = std::max(my0, cy - MAX_BOX / 2), *by1 = std::min(my1, cy + MAX_BOX / 2);
    double m = std::min(RING * std::max(*bx1 - *bx0, *by1 - *by0), RING_PX) + 2;
    return { (int32_t)std::max(0.0, *bx0 - m), (int32_t)std::max(0.0, *by0 - m),
             (int32_t)std::ceil(std::min((double)W, *bx1 + m)), (int32_t)std::ceil(std::min((double)H, *by1 + m)) };
}

// cppbox._two_pass: the geometric mean of the finite positive es_q75 of the two passes
double two_pass(const float q[2])
{
    double s = 0;
    int n = 0;
    for (int k = 0; k < 2; k++)
        if (std::isfinite(q[k]) && q[k] > 0)
            s += std::log2((double)q[k]), n++;
    return n ? std::pow(2.0, s / n) : NaN;
}

} // namespace

extern "C" {

// The JPEG-half columns of fastframe.analyse as JSON (malloc'd; the caller frees it), or null with *why set (static
// text). jpg: the full-size camera JPEG (W x H); prv: the PRVW preview (pw x ph; null when the file has none: no
// descriptors);
// mode 0 none, 1 single, 2 multi; mbox (x0, y0, x1, y1) the measured box (fastframe._use_box), has_mbox 0 when the
// frame has none.
char *mw_frame_jpeg(const uint8_t *jpg, size_t njpg, int W, int H, const uint8_t *prv, size_t nprv, int pw, int ph,
                    int mode, int has_mbox, double mx0, double my0, double mx1, double my1, const char **why)
{
    *why = "";
    try {
        if (W < 1 || H < 1)
            throw "no JPEG size";
        Json J;
        const double mbox[4] = { mx0, my0, mx1, my1 };
        if (has_mbox) {
            double bx0, by0, bx1, by1;
            const ic_box R = region_of(mbox, W, H, &bx0, &by0, &bx1, &by1);
            std::vector<uint8_t> crop;
            int cw = 0, ch = 0;
            if (!luma(jpg, njpg, W, H, &R, crop, &cw, &ch))
                throw "the box region of the full-size JPEG does not decode";
            const double lb[4] = { bx0 - R.x0, by0 - R.y0, bx1 - R.x0, by1 - R.y0 };
            measures(J, crop.data(), cw, ch, lb, mode != 2);
            char b[64];
            snprintf(b, sizeof b, "%ld,%ld,%ld,%ld", pyround_int(mx0), pyround_int(my0), pyround_int(mx1),
                     pyround_int(my1));
            J.str("mbox", b);
        }
        if (prv && nprv) {
            std::vector<uint8_t> g;
            if (!luma(prv, nprv, pw, ph, nullptr, g, &pw, &ph))
                throw "the PRVW preview does not decode";
            std::vector<float> d((size_t)GDESC_W * GDESC_H);
            if (fk_box_resample_u8(g.data(), pw, ph, pw, 0.f, 0.f, (float)pw, (float)ph, GDESC_W, GDESC_H, d.data()))
                throw "fk_box_resample_u8 failed";
            for (float &v : d)
                v = np_round1(v);
            J.floats("gdesc", d);
            if (has_mbox) {
                const double sx = (double)pw / W, sy = (double)ph / H;
                double x0 = std::max(0.0, mbox[0] * sx), y0 = std::max(0.0, mbox[1] * sy);
                double x1 = std::min((double)pw, mbox[2] * sx), y1 = std::min((double)ph, mbox[3] * sy);
                std::vector<float> e((size_t)DESC * DESC, std::nanf(""));
                if (!(x1 - x0 < 1 || y1 - y0 < 1)) {
                    if (fk_box_resample_u8(g.data(), pw, ph, pw, (float)x0, (float)y0, (float)x1, (float)y1, DESC, DESC,
                                           e.data()))
                        throw "fk_box_resample_u8 failed";
                    for (float &v : e)
                        v = np_round1(v);
                }
                J.floats("bdesc", e);
            }
        }
        return J.done();
    } catch (const char *e) {
        *why = e;
        return nullptr;
    } catch (...) {
        *why = "out of memory";
        return nullptr;
    }
}
// The JPEG box of a single-box frame with no RAW Box (the J5 fallback; boxbackend.finish_box's else branch, measured after
// the RAW step as native's LazyBox): cpp_box_measure on fastframe's crop, the region of the measured box mbox (sharp.region)
// joined with the AF box ib (ints, JPEG px) plus 32 px (cpp_box_measure.margin), its origin even, clipped to the image;
// cppbox.measure_u8_2p (sharp_measure_tiles at the 120 and 240 px tiles, no Noise Range Floor). -> JSON (malloc'd) of the
// row keys cppmodel.row_features gives (lib_* with lib_es_q75_2p, the fa_* columns of legacy_fa, lib_model, lib_skip 0), or
// null with *why set. A box the library refuses (rc != 0, a box under 32 px) answers *why "small": native raises
// KeyError there (cppmodel.legacy_fa on the empty features) and stores an error row.
char *mw_jpeg_box(const uint8_t *jpg, size_t njpg, int W, int H, double mx0, double my0, double mx1, double my1,
                  int ix0, int iy0, int ix1, int iy1, double iso, const char **why)
{
    *why = "";
    try {
        if (W < 1 || H < 1)
            throw "no JPEG size";
        const double mbox[4] = { mx0, my0, mx1, my1 };
        double bx0, by0, bx1, by1;
        const ic_box R = region_of(mbox, W, H, &bx0, &by0, &bx1, &by1);
        const int margin = 32;
        const ic_box Rd = { std::max(0, std::min(R.x0, ix0 - margin)) & ~1,
                            std::max(0, std::min(R.y0, iy0 - margin)) & ~1, std::min(W, std::max(R.x1, ix1 + margin)),
                            std::min(H, std::max(R.y1, iy1 + margin)) };
        std::vector<uint8_t> crop;
        int cw = 0, ch = 0;
        if (!luma(jpg, njpg, W, H, &Rd, crop, &cw, &ch))
            throw "the box region of the full-size JPEG does not decode";
        ic_image gi = { crop.data(), cw, ch, (ptrdiff_t)cw, IC_U8, IC_GREY };
        const ic_box b = { ix0 - Rd.x0, iy0 - Rd.y0, ix1 - Rd.x0, iy1 - Rd.y0 };
        const float fiso = std::isfinite(iso) ? (float)iso : 0.0f;
        static const int32_t TILES[2] = { 120, 240 }; // cppbox.TWO_PASS_TILES
        sharp_features f;
        float q75[2] = { NAN, NAN };
        const ic_status rc = sharp_measure_tiles(&gi, &b, fiso, TILES, 2, &f, q75);
        if (rc != IC_OK) {
            *why = "small";
            return nullptr;
        }
        Json J;
        const std::pair<const char *, double> fs[] = {
            { "noise_sigma", f.noise_sigma },
            { "es_q50", f.es_q50 },
            { "es_q75", f.es_q75 },
            { "es_q75_2p", two_pass(q75) },
            { "hf_snr", f.hf_snr },
            { "hp_snr", f.hp_snr },
            { "ob_med", f.ob_med },
            { "ob_q25", f.ob_q25 },
            { "ob_q75", f.ob_q75 },
            { "noise_ref", f.noise_ref },
            { "es_n50", f.es_n50 },
            { "es_n75", f.es_n75 },
            { "hf_n", f.hf_n },
            { "hp_n", f.hp_n },
            { "es_c50", f.es_c50 },
            { "es_c75", f.es_c75 },
            { "ms", f.ms },
            { "tx", f.tx },
            { "tx_s", f.tx_s },
            { "p_tex", f.p_tex },
        };
        for (auto &p : fs) // row_features: a non-finite value is NaN
            J.num((std::string("lib_") + p.first).c_str(), std::isfinite(p.second) ? p.second : NaN);
        const std::pair<const char *, int> is[] = { { "tiles", f.tiles },     { "tiles_total", f.tiles_total },
                                                    { "ob_n", f.ob_n },       { "tiles_n", f.tiles_n },
                                                    { "tiles_c", f.tiles_c }, { "tx_ok", f.tx_ok } };
        for (auto &p : is)
            J.integer((std::string("lib_") + p.first).c_str(), p.second);
        // cppmodel.legacy_fa
        J.num("fa_tile75", f.es_q75);
        J.integer("fa_tiles", f.tiles);
        J.num("fa_hf", 1.5 * (double)f.hf_snr + 0.75);
        J.num("fa_sn", f.noise_sigma);
        J.num("fa_ob", f.ob_med);
        J.integer("fa_obn", std::isfinite((double)f.ob_n) ? (int)pyround_int(f.ob_n / 0.45) : 0);
        J.str("lib_model", "lib3g16h"); // cppmodel.MODEL_V
        J.integer("lib_skip", 0);
        return J.done();
    } catch (const char *e) {
        *why = e;
        return nullptr;
    } catch (...) {
        *why = "out of memory";
        return nullptr;
    }
}

// GET /api/focusmap (field/focusmap.py compute, the cpp backend): the library measure (sharp_measure, cppbox.measure_u8)
// of every chunk in grid rows [r0, r1) of the full-size JPEG (W x H), chunk side 'chunk' px. Only the rows' band of the
// JPEG is decoded, with FM_MARGIN rows above and below: the library reads the box plus 32 px clipped to the image, and
// the band's luma is the full decode's (sharp_jpeg_luma decodes a region exactly), so a chunk measures as on the whole
// frame and the engine workers can share one frame by bands. -> JSON {W, H, cols, rows, r0, r1, p_raw, es_c, es_n,
// tiles} (malloc'd), one entry per chunk of the band in grid order; null with *why set.
static const int FM_MARGIN = 64;

static void fm_axis(int n, int chunk, std::vector<int> &s, std::vector<int> &e)
{
    s.clear();
    for (int v = 0; v < n; v += chunk)
        s.push_back(v);
    if (s.size() > 1 && n - s.back() < chunk / 2) // a thin remainder joins its neighbour (focusmap.grid)
        s.pop_back();
    e.assign(s.begin() + 1, s.end());
    e.push_back(n);
}

char *mw_focusmap(const uint8_t *jpg, size_t njpg, int W, int H, double iso, int chunk, int r0, int r1,
                  const char **why)
{
    *why = "";
    try {
        if (W < 1 || H < 1)
            throw "no JPEG size";
        if (chunk < 16)
            throw "chunk too small";
        std::vector<int> xs, xe, ys, ye;
        fm_axis(W, chunk, xs, xe);
        fm_axis(H, chunk, ys, ye);
        const int cols = (int)xs.size(), rows = (int)ys.size();
        r0 = std::max(0, r0), r1 = std::min(rows, r1);
        if (r1 <= r0)
            throw "no grid rows";
        const int by0 = std::max(0, ys[r0] - FM_MARGIN), by1 = std::min(H, ye[r1 - 1] + FM_MARGIN);
        const ic_box R = { 0, by0, W, by1 };
        std::vector<uint8_t> band;
        int bw = 0, bh = 0;
        if (!luma(jpg, njpg, W, H, &R, band, &bw, &bh))
            throw "the full-size JPEG does not decode";
        ic_image im = { band.data(), bw, bh, (ptrdiff_t)bw, IC_U8, IC_GREY };
        // focusmap.compute: a non-positive or non-finite ISO is 0; cppbox.measure_u8 passes it as a float
        const float fiso = std::isfinite(iso) && iso > 0 ? (float)iso : 0.f;
        std::vector<float> p, ec, en;
        std::vector<int> nt;
        for (int j = r0; j < r1; j++)
            for (int i = 0; i < cols; i++) {
                ic_box b = { xs[i], ys[j] - by0, xe[i], ye[j] - by0 };
                sharp_features f;
                std::memset(&f, 0, sizeof f);
                if (sharp_measure(&im, &b, fiso, &f) != IC_OK) {
                    p.push_back(NAN), ec.push_back(NAN), en.push_back(NAN), nt.push_back(0);
                    continue;
                }
                p.push_back(f.p_sharp), ec.push_back(f.es_c50), en.push_back(f.es_n50), nt.push_back(f.tiles_c);
            }
        Json J;
        J.integer("W", W);
        J.integer("H", H);
        J.integer("cols", cols);
        J.integer("rows", rows);
        J.integer("r0", r0);
        J.integer("r1", r1);
        J.floats("p_raw", p);
        J.floats("es_c", ec);
        J.floats("es_n", en);
        std::string t = "[";
        for (size_t k = 0; k < nt.size(); k++)
            t += (k ? "," : "") + std::to_string(nt[k]);
        J.raw("tiles", t + "]");
        return J.done();
    } catch (const char *e) {
        *why = e;
        return nullptr;
    } catch (...) {
        *why = "out of memory";
        return nullptr;
    }
}

// The RGB pixels of the half-open region [x0, x1) x [y0, y1) of a JPEG (the reference crop and the noise region of the
// Blur scale swatches, field/blurscale.py _region): sharp_jpeg_decode at scale 1, which is what field/tjdec.decode(jpg,
// region, 1, gray=False) calls natively, so the pixels are libjpeg-turbo's (accurate integer IDCT, fancy upsampling).
// out: (x1 - x0) * (y1 - y0) * 3 bytes. -> 0, or the library's ic_status.
int mw_jpeg_rgb(const uint8_t *jpg, size_t n, int x0, int y0, int x1, int y1, uint8_t *out)
{
    ic_box b = { x0, y0, x1, y1 };
    ic_image im = { out, x1 - x0, y1 - y0, (ptrdiff_t)(x1 - x0) * 3, IC_U8, IC_RGB8 };
    return (int)sharp_jpeg_decode(jpg, n, &b, 1, &im);
}
}
