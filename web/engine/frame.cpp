// SPDX-License-Identifier: GPL-3.0-or-later
// web/engine/frame.cpp - the JPEG half of the native first pass for the browser engine (step 2a of
// notes/2026-12-07-browser-port-spike.md section 13): the columns fastframe.analyse writes from the full-size camera JPEG
// and the PRVW preview, with the same kernels. sharplib (sharp_jpeg_luma, sharp_blur_region) and field/native's
// boxkern.c and focuskern.c are linked unchanged; this file ports only the glue of field/fastframe.py,
// field/fastsharp.py (measures), field/sharp.py (region, _stripes), field/blurmeter.py (rate_crop, row_cols,
// fast_cols, native_params) and field/frame.py (the descriptors), and writes the row as JSON.
// Rounding follows Python and numpy: round(x, n) is correctly rounded with ties to even (printf does the same), numpy's
// float32 .round(1) is rint(x * 10) / 10 in float32, and yb.mean() / yb.std() sum in float32 in numpy's order.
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
// field/blurmeter.py
const int KS[] = { 1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32, 40, 48, 64 };
const int TILE = 192, TILE_MIN = 48, LAG_FULL = 8, EDGE_MIN_FLOOR = 24, EDGE_MIN = 150, MIN_TILES = 3, MAX_TILES = 12;
const int WORK_MAX = 700, PAD = 8;
const double SLOPE_X = 1.5, GATE_G = 4.0, NOISE_K = 3.0, D_MIN = 8.0, MIN_FRAC = 0.2, FIT_TOL = 0.3, TOP_Q = 0.5;
const double CAL[3] = { 7.2, 5.5, 5.5 }, V_MAX = 30000, SMEAR_PX = 30;
const double MAX_PX[3][2] = { { 48, 55 }, { 96, 75 }, { 192, 85 } };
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

// numpy's pairwise sum of n contiguous float32 (loops_utils.h: blocks of 8 accumulators up to 128, halves above)
float pairwise(const float *a, long n)
{
    if (n < 8) {
        float res = 0.f;
        for (long i = 0; i < n; i++)
            res += a[i];
        return res;
    }
    if (n <= 128) {
        float r[8];
        for (int j = 0; j < 8; j++)
            r[j] = a[j];
        long i;
        for (i = 8; i < n - (n % 8); i += 8)
            for (int j = 0; j < 8; j++)
                r[j] += a[i + j];
        float res = ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]));
        for (; i < n; i++)
            res += a[i];
        return res;
    }
    long n2 = n / 2;
    n2 -= n2 % 8;
    return pairwise(a, n2) + pairwise(a + n2, n - n2);
}

// float(yb.mean()), float(yb.std()) of the float32 view yb = y[y0:y1, x0:x1] (rows not contiguous): numpy's buffered
// reduction sums blocks of max(1, 8192 // w) whole rows, each pairwise, into a float32 accumulator; the variance sums
// the squared deviations of the contiguous temporary pairwise in one run (checked on numpy 2.5)
void np_mean_std(const float *y, int stride, int x0, int y0, int x1, int y1, double *mean, double *sd)
{
    const int w = x1 - x0, h = y1 - y0;
    const long n = (long)w * h;
    std::vector<float> t((size_t)n);
    for (int r = 0; r < h; r++)
        memcpy(&t[(size_t)r * w], y + (size_t)(y0 + r) * stride + x0, sizeof(float) * w);
    const int k = std::max(1, 8192 / w);
    float acc = 0.f;
    for (int r = 0; r < h; r += k)
        acc += pairwise(&t[(size_t)r * w], (long)std::min(k, h - r) * w);
    const float m = acc / (float)n;
    for (long i = 0; i < n; i++) {
        float d = t[i] - m;
        t[i] = d * d;
    }
    const float var = pairwise(t.data(), n) / (float)n;
    *mean = m;
    *sd = std::sqrt(var);
}

struct Json {
    std::string s = "{";
    void key(const char *k)
    {
        if (s.size() > 1)
            s += ',';
        s += '"';
        s += k;
        s += "\":";
    }
    void num(const char *k, double v)
    {
        key(k);
        put(v);
    }
    void put(double v)
    {
        if (!std::isfinite(v)) {
            s += "null";
            return;
        }
        char b[40];
        snprintf(b, sizeof b, "%.17g", v);
        s += b;
    }
    void integer(const char *k, long v)
    {
        key(k);
        s += std::to_string(v);
    }
    void str(const char *k, const std::string &v)
    {
        key(k);
        s += '"';
        s += v; // plain ASCII values only
        s += '"';
    }
    void floats(const char *k, const std::vector<float> &v)
    {
        key(k);
        s += '[';
        for (size_t i = 0; i < v.size(); i++) {
            if (i)
                s += ',';
            put(v[i]);
        }
        s += ']';
    }
    char *done()
    {
        s += '}';
        char *p = (char *)malloc(s.size() + 1);
        memcpy(p, s.c_str(), s.size() + 1);
        return p;
    }
};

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
        np_mean_std(y.data(), W, x0, y0, x1, y1, &mean, &sd);
        double S[4];
        bk_sums(y.data(), H, W, W, x0, y0, x1, y1, S);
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

const char *level(double px)
{
    if (!std::isfinite(px))
        return "";
    return px < 15 ? "none" : px < 30 ? "slight" : px < 60 ? "visible" : "heavy";
}

// blurmeter.max_px: np.interp over MAX_PX
double max_px(double t)
{
    if (t <= MAX_PX[0][0])
        return MAX_PX[0][1];
    if (t >= MAX_PX[2][0])
        return MAX_PX[2][1];
    int i = t < MAX_PX[1][0] ? 0 : 1;
    double x0 = MAX_PX[i][0], x1 = MAX_PX[i + 1][0], y0 = MAX_PX[i][1], y1 = MAX_PX[i + 1][1];
    double s = (y1 - y0) / (x1 - x0);
    return s * (t - x0) + y0;
}

void blur_params(sharp_blur_params *p)
{
    memset(p, 0, sizeof *p);
    p->n_ks = (int)(sizeof KS / sizeof KS[0]);
    for (int i = 0; i < p->n_ks; i++)
        p->ks[i] = KS[i];
    p->lag_full = LAG_FULL, p->tile_min = TILE_MIN, p->tile_max = TILE, p->work_max = WORK_MAX, p->pad = PAD;
    p->edge_min_floor = EDGE_MIN_FLOOR, p->edge_min = EDGE_MIN, p->min_tiles = MIN_TILES, p->max_tiles = MAX_TILES;
    p->slope_x = SLOPE_X, p->gate_g = GATE_G, p->noise_k = NOISE_K, p->d_min = D_MIN, p->fit_tol = FIT_TOL,
    p->top_q = TOP_Q;
    for (int i = 0; i < 3; i++)
        p->cal[i] = CAL[i];
}

struct Rated {
    double px = NaN, dir = NaN, la = NaN, lc = NaN;
    int tiles = 0, tile = 0;
    std::string region;
};

// blurmeter.rate_region on a uint8 view (the library's sharp_blur_region); a failed call rates nothing
Rated rate_region(const uint8_t *g, int w, int h, int stride)
{
    Rated q;
    if (w < 1 || h < 1)
        return q;
    static sharp_blur_params P;
    static bool init = false;
    if (!init)
        blur_params(&P), init = true;
    ic_image im = { (void *)g, w, h, (ptrdiff_t)stride, IC_U8, IC_GREY };
    static sharp_blur_result R;
    // IC_E_SMALL: an empty region, which native's numpy fallback rates as no tiles too; any other failure (out of memory
    // under the wasm cap) is an error, not "not rated"
    const ic_status st = sharp_blur_region(&im, nullptr, MIN_FRAC, &P, &R);
    if (st == IC_E_SMALL)
        return q;
    if (st != IC_OK)
        throw "sharp_blur_region failed";
    q.px = R.blur_px, q.dir = R.blur_dir, q.la = R.blur_la, q.lc = R.blur_lc, q.tiles = R.tiles, q.tile = R.tile;
    return q;
}

// blurmeter.rate_crop then row_cols (or fast_cols), exp_s NaN when the frame has none
void blur_cols(Json &J, const uint8_t *crop, int cw, int ch, const double *box, double exp_s)
{
    double cap = exp_s * V_MAX; // NaN without an exposure
    if (cap > 0 && cap < SMEAR_PX) { // fast_cols
        J.num("blur_px", NaN), J.num("blur_dir", NaN), J.str("blur_lvl", ""), J.num("blur_la", NaN);
        J.num("blur_lc", NaN), J.integer("blur_tiles", 0), J.num("blur_max", NaN), J.str("blur_region", "");
        J.num("blur_meas", NaN), J.num("blur_cap", pyround(cap, 1));
        return;
    }
    long x0 = pyround_int(box[0]), y0 = pyround_int(box[1]), x1 = pyround_int(box[2]), y1 = pyround_int(box[3]);
    long a0 = std::max(0L, x0), b0 = std::max(0L, y0), a1 = std::min((long)cw, x1), b1 = std::min((long)ch, y1);
    Rated r = rate_region(crop + b0 * cw + a0, (int)std::max(0L, a1 - a0), (int)std::max(0L, b1 - b0), cw);
    r.region = "box";
    if (r.tiles < MIN_TILES && (long)cw * ch > (x1 - x0) * (y1 - y0)) {
        Rated r2 = rate_region(crop, cw, ch, cw);
        if (r2.tiles > r.tiles)
            r = r2, r.region = "ring";
    }
    double px = pyround(r.px, 1);
    std::string lvl = r.tiles >= MIN_TILES ? level(r.px) : "";
    if (!(cap > 0))
        cap = NaN;
    const double meas = px;
    if (std::isfinite(meas) && std::isfinite(cap) && meas > cap)
        px = pyround(cap, 1), lvl = level(cap);
    J.num("blur_px", px);
    J.num("blur_dir", pyround(r.dir, 1));
    J.str("blur_lvl", lvl);
    J.num("blur_la", pyround(r.la, 1));
    J.num("blur_lc", pyround(r.lc, 1));
    J.integer("blur_tiles", r.tiles);
    J.num("blur_max", r.tiles ? pyround(max_px(r.tile), 0) : NaN);
    J.str("blur_region", r.tiles ? r.region : "");
    J.num("blur_meas", meas);
    J.num("blur_cap", std::isfinite(cap) ? pyround(cap, 1) : cap);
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

} // namespace

extern "C" {

// The JPEG-half columns of fastframe.analyse as JSON (malloc'd; the caller frees it), or null with *why set (static
// text). jpg: the full-size camera JPEG (W x H); prv: the PRVW preview (pw x ph; null when the file has none: no
// descriptors);
// mode 0 none, 1 single, 2 multi; mbox (x0, y0, x1, y1) the measured box (fastframe._use_box), has_mbox 0 when the
// frame has none; exp_s the exposure time in s (NaN when absent); blur 0 leaves the Blur Meter out (blur_skip = 1).
char *mw_frame_jpeg(const uint8_t *jpg, size_t njpg, int W, int H, const uint8_t *prv, size_t nprv, int pw, int ph,
                    int mode, int has_mbox, double mx0, double my0, double mx1, double my1, double exp_s, int blur,
                    const char **why)
{
    *why = "";
    try {
        if (W < 1 || H < 1)
            throw "no JPEG size";
        Json J;
        const double mbox[4] = { mx0, my0, mx1, my1 };
        if (has_mbox) {
            // sharp.region: the central MAX_BOX px of a very large box plus the ring margin, clipped to the image
            double cx = (mx0 + mx1) / 2, cy = (my0 + my1) / 2;
            double bx0 = std::max(mx0, cx - MAX_BOX / 2), bx1 = std::min(mx1, cx + MAX_BOX / 2);
            double by0 = std::max(my0, cy - MAX_BOX / 2), by1 = std::min(my1, cy + MAX_BOX / 2);
            double m = std::min(RING * std::max(bx1 - bx0, by1 - by0), RING_PX) + 2;
            ic_box R = { (int32_t)std::max(0.0, bx0 - m), (int32_t)std::max(0.0, by0 - m),
                         (int32_t)std::ceil(std::min((double)W, bx1 + m)),
                         (int32_t)std::ceil(std::min((double)H, by1 + m)) };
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
            if (blur)
                blur_cols(J, crop.data(), cw, ch, lb, exp_s);
            else
                J.integer("blur_skip", 1);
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
}
