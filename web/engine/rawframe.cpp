// SPDX-License-Identifier: GPL-3.0-or-later
// web/engine/rawframe.cpp - the RAW half of the native first pass for the browser engine, part 1 (step 2b-1 of
// notes/2026-12-07-browser-port-spike.md section 13; notes/2026-12-08-browser-2b-handoff.md): the columns
// rawgate.add_to_row writes before the RAW Box, read from the CR3 with crxfast and measured with sharplib's RAW
// exports, linked unchanged. This file ports only the glue of field/rawgate.py (_box, _noise_read, features,
// add_to_row), field/rawfeat.py / rawfeat_cpp.py (box_window, band_rows, plane_offsets, measure_rows, ob_cols),
// field/framenoise.py (estimate, exclusion, own_ok, line_ok), field/cutofflib.py (square, read, cut_of, pack) and
// field/emptytarget.py (pack). The numpy fallbacks native runs when a library call refuses (the Dark Strip, the read
// variances, RAW Detail, Empty Target and RAW Edge Width in numpy) are not ported: such a frame reports why
// (raw_why "not ported: ...") instead of the native numbers. The RAW Box (rb_*) is part 2.
#include "crxfast/crxfast.h"
#include "json.h"
#include "nrfdraws.h"
#include "sharp/debug.h"
#include "sharp/heatbox.h"
#include "sharp/heatedge.h"
#include "sharp/jpeg.h"
#include "sharp/measure.h"
#include "sharp/rawcutoff.h"
#include "sharp/rawedge.h"
#include "sharp/rawfeat.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <complex>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#define POCKETFFT_NO_MULTITHREADING
#include "pocketfft/pocketfft_hdronly.h" // sharplib's copy (the Library View's Carrier Notch)

namespace {

using mw::Json;
const double NaN = std::nan("");

// field/rawfeat.py
const int MARGIN = 16, OB_ROW_PAD = 16, OB_BAND_ROWS = 512, OB_BAND_LEAD = 128, OB_BAND_TOP = 16, OB_SCAN_PAST = 8;
const int OB_INSET[2] = { 8, 10 }, OB_MIN_W = 46, OB_GUARD = 8, OB_REF[2] = { 64, 40 }, OB_BLACK_MIN_W = 32,
          OB_BLOCK = 16, OB_BAND_MIN = 128;
const double OB_SETTLE_K = 4.0, OB_STEP_MIN = 6.0;
// field/rawgate.py, field/rawcrop.py
const int RB_MARGIN = 32, PAD = 2, SHRINK_MARGIN = 16;
const long OB_BAND_MAX = 1024; // rawfeat.measure_frame
const char *GATE_V = "g27", *GATE_WHY = "every CR3 frame is read from its RAW";
// field/framenoise.py
const int EXCLUDE_PX = 64, MIN_BINS = 3;
const double CONTAM_MIN = 0.97, SE_MAX = 0.05, LINE_SE_MAX = 0.25;
// field/cutofflib.py
const int CUT_BINS = 40, MAX_SIDE = 480, MIN_SIDE_LO = 160, MIN_SIDE_HI = 240, K0 = 2;
const double ISO_SPLIT = 6400, Z_MIN = 3.0, F_MAX = 0.25;
// rawcrop._CRX_PH: colour index (0 R, 1 G, 2 B) of the 2 x 2 sensor phases per CRX cfa_layout
const int CRX_PH[4][2][2] = {
    { { 0, 1 }, { 1, 2 } }, { { 1, 0 }, { 2, 1 } }, { { 1, 2 }, { 0, 1 } }, { { 2, 1 }, { 1, 0 } }
};

struct Unavailable { // rawgate.Unavailable: the reason goes to raw_why after "no RAW reading: "
    std::string why;
};
struct LibFailed { // any other exception of features(): "no RAW reading: the RAW decode or the library failed (...)"
    std::string why;
};

long floordiv(long a, long b) { return a / b - ((a % b != 0) && ((a < 0) != (b < 0))); } // Python's //

// Python's repr(float): the shortest digits that read back as the same double, in fixed notation when the decimal
// exponent is in -4 .. 15 (with ".0" for an integer), else d.ddde+XX
std::string pyrepr(double v)
{
    if (std::isnan(v))
        return "nan";
    if (std::isinf(v))
        return v > 0 ? "inf" : "-inf";
    if (v == 0)
        return std::signbit(v) ? "-0.0" : "0.0";
    char b[64];
    int p = 1;
    for (; p <= 17; p++) {
        snprintf(b, sizeof b, "%.*e", p - 1, v);
        if (strtod(b, nullptr) == v)
            break;
    }
    // b: [-]d[.ddd]e[+-]XX; digits and decimal exponent
    std::string s(b), sign, digits;
    size_t i = 0;
    if (s[0] == '-')
        sign = "-", i = 1;
    size_t e = s.find('e');
    for (size_t j = i; j < e; j++)
        if (s[j] != '.')
            digits += s[j];
    int exp10 = atoi(s.c_str() + e + 1); // value = d.ddd x 10^exp10
    while (digits.size() > 1 && digits.back() == '0')
        digits.pop_back();
    const int n = (int)digits.size(), decpt = exp10 + 1; // value = 0.ddd x 10^decpt
    std::string out;
    if (decpt > -4 && decpt <= 16) {
        if (decpt <= 0)
            out = "0." + std::string(-decpt, '0') + digits;
        else if (decpt >= n)
            out = digits + std::string(decpt - n, '0') + ".0";
        else
            out = digits.substr(0, decpt) + "." + digits.substr(decpt);
    } else {
        out = digits.substr(0, 1);
        if (n > 1)
            out += "." + digits.substr(1);
        char x[16];
        snprintf(x, sizeof x, "e%c%02d", exp10 < 0 ? '-' : '+', std::abs(exp10));
        out += x;
    }
    return sign + out;
}

// rawfeat.plane_offsets: (row, col) of the R, G1, G2, B planes in a mosaic whose top-left pixel is sensor (x0, y0)
struct Phase {
    int ph[2][2];
    void offsets(long x0, long y0, int off[4][2]) const
    {
        int loc[2][2], rr = -1, rc = -1;
        for (int r = 0; r < 2; r++)
            for (int c = 0; c < 2; c++)
                loc[r][c] = ph[(r + y0) % 2][(c + x0) % 2];
        for (int r = 0; r < 2 && rr < 0; r++)
            for (int c = 0; c < 2; c++)
                if (loc[r][c] == 0) {
                    rr = r, rc = c;
                    break;
                }
        if (rr < 0 || loc[1 - rr][1 - rc] != 2)
            throw LibFailed{ "unsupported CFA phase" };
        const int o[4][2] = { { rr, rc }, { rr, 1 - rc }, { 1 - rr, rc }, { 1 - rr, 1 - rc } };
        memcpy(off, o, sizeof o);
    }
    int32_t cfa(long x0, long y0) const // rawfeat_cpp._cfa
    {
        int o[4][2];
        offsets(x0, y0, o);
        return (o[0][0] << 1) | o[0][1];
    }
};

// a view of rows y0..y1, columns x0..x1 of a uint16 mosaic whose first pixel is sensor (mx, my), row stride stride
ic_image view(const uint16_t *m, ptrdiff_t stride, long x0, long y0, long x1, long y1)
{
    ic_image im = {
        (void *)(m + y0 * stride + x0), (int32_t)(x1 - x0), (int32_t)(y1 - y0), stride, IC_U16, IC_CFA_RGGB
    };
    return im;
}

std::string pack(const std::vector<double> &v)
{
    std::string s;
    for (size_t i = 0; i < v.size(); i++)
        s += (i ? "," : "") + pyrepr(v[i]);
    return s;
}

bool finite_pos(double a) { return std::isfinite(a) && a > 0; }

// framenoise.rel_se / own_ok / line_ok
double rel_se(double a, double a_se, double m_w, double b_g)
{
    const double den = a * m_w + b_g;
    return std::isfinite(den) && den > 0 ? a_se * m_w / den : INFINITY;
}
bool own_ok(const sharp_noise_frame &e, double m_w)
{
    return std::isfinite(e.a) && e.a > 0 && e.n_bins >= MIN_BINS && e.contam >= CONTAM_MIN &&
           rel_se(e.a, e.a_se, m_w, e.b_g) <= SE_MAX;
}
bool line_ok(const sharp_noise_frame &e)
{
    return std::isfinite(e.a) && e.a > 0 && e.n_bins >= MIN_BINS && e.a_se / e.a <= LINE_SE_MAX;
}

// cutofflib.cut_of: the first run of z >= 3 from bin 2, interpolated to the crossing
double cut_of(const double *S, const double *V)
{
    double z[CUT_BINS];
    for (int i = 0; i < CUT_BINS; i++)
        z[i] = S[i] / std::sqrt(std::max(V[i], 1e-30));
    const double df = F_MAX / CUT_BINS;
    auto fc = [&](int i) { return ((double)i + 0.5) * df; };
    int j = K0;
    while (j < CUT_BINS && z[j] >= Z_MIN)
        j++;
    if (j == K0)
        return fc(K0) / 2;
    if (j == CUT_BINS)
        return F_MAX;
    const double t = (z[j - 1] - Z_MIN) / std::max(z[j - 1] - z[j], 1e-12);
    return fc(j - 1) + t * df;
}

struct Frame { // the open crxfast handle and its info (rawcrop._CrxFrame)
    crxfast_handle *h = nullptr;
    crxfast_info i;
    Phase ph;
    ~Frame()
    {
        if (h)
            crxfast_close(h);
    }
};

// ---- debug readings (mw_frame_debug): stage hashes and timings for the parity and speed checks, never stored ----
struct Dbg {
    bool on = false;
    std::vector<std::pair<std::string, std::string>> kv;
    std::vector<std::pair<std::string, double>> t;
    std::chrono::steady_clock::time_point last;
    void start() { kv.clear(), t.clear(), last = std::chrono::steady_clock::now(); }
    void tick(const char *name) // the time since the last tick, ms
    {
        const auto now = std::chrono::steady_clock::now();
        t.emplace_back(name, 1e3 * std::chrono::duration<double>(now - last).count());
        last = now;
    }
    void put(const char *k, const std::string &v)
    {
        if (on)
            kv.emplace_back(k, v);
    }
} g_dbg;

std::string fnv(const void *p, size_t n) // FNV-1a 64 of the bytes, 16 hex digits
{
    const uint8_t *b = (const uint8_t *)p;
    uint64_t h = 1469598103934665603ULL;
    for (size_t i = 0; i < n; i++)
        h ^= b[i], h *= 1099511628211ULL;
    char s[17];
    snprintf(s, sizeof s, "%016llx", (unsigned long long)h);
    return s;
}
std::string bits64(double v)
{
    uint64_t u;
    memcpy(&u, &v, 8);
    char s[17];
    snprintf(s, sizeof s, "%016llx", (unsigned long long)u);
    return s;
}

// ---- the RAW Box (rawgate.box_features): the library's box features of a grey image made from the RAW itself ----

extern "C" int fk_luma_mhc_u16(const unsigned short *win, long ws, int h, int w, const int *cw, const float *bk,
                               const float *gain, const float *wy, float *out); // field/native/focuskern.c

const double TONE_MID = 0.18, TONE_TOP = 0.98, TONE_TOP_Q = 99.9; // rawcrop.tone_m (cap off: the scoring grey)
const double NOTCH_SD = 0.04; // rawcrop.bayer_notch (the Library View's display grey)
const long NOTCH_PAD = 32;
const double NRF_K = 8.0;                                         // rawcrop.NRF_K, NRF_V, NRF_PATCH, NRF_EDGE
const double NRF_V[9] = { 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.8 };
const int NRF_PATCH = 128, NRF_EDGE = 24;
const int32_t TWO_PASS_TILES[2] = { 120, 240 }; // cppbox.TWO_PASS_TILES
const float BOX_SHRINK = 1.0f;                  // rawcrop.BOX_SHRINK, the strength k
const double XYZ_RGB_D[3][3] = { { 0.412453, 0.357580, 0.180423 },
                                 { 0.212671, 0.715160, 0.072169 },
                                 { 0.019334, 0.119193, 0.950227 } };

// numpy's float64 add.reduce of a contiguous run: the identity 0 plus the pairwise sum (8 accumulators up to 128
// values, halves on a multiple of 8 above)
double pw_sum(const double *a, long n)
{
    if (n < 8) {
        double r = 0.;
        for (long i = 0; i < n; i++)
            r += a[i];
        return r;
    }
    if (n <= 128) {
        double r[8];
        for (int j = 0; j < 8; j++)
            r[j] = a[j];
        long i = 8;
        for (; i < n - n % 8; i += 8)
            for (int j = 0; j < 8; j++)
                r[j] += a[i + j];
        double res = ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]));
        for (; i < n; i++)
            res += a[i];
        return res;
    }
    long n2 = n / 2;
    n2 -= n2 % 8;
    return pw_sum(a, n2) + pw_sum(a + n2, n - n2);
}
double np_sum(const double *a, long n) { return 0.0 + pw_sum(a, n); }

// rawcrop._rgb_cam: camera RGB (white balanced) -> linear sRGB, float32 row-major; numpy.linalg.inv's LU (LAPACK dgetf2
// with the reciprocal pivot, dgetrs on the identity), as web/engine/params.js inv3
void rgb_cam(const float cx[4][3], float out[9])
{
    double a[3][3], s[3];
    for (int i = 0; i < 3; i++) {
        for (int j = 0; j < 3; j++)
            a[i][j] = (double)cx[i][0] * XYZ_RGB_D[0][j] + (double)cx[i][1] * XYZ_RGB_D[1][j] +
                      (double)cx[i][2] * XYZ_RGB_D[2][j];
        s[i] = a[i][0] + a[i][1] + a[i][2];
    }
    if (!(std::fabs(s[0]) > 1e-6 && std::fabs(s[1]) > 1e-6 && std::fabs(s[2]) > 1e-6)) {
        const float e[9] = { 1, 0, 0, 0, 1, 0, 0, 0, 1 };
        memcpy(out, e, sizeof e);
        return;
    }
    for (int i = 0; i < 3; i++)
        for (int j = 0; j < 3; j++)
            a[i][j] /= s[i];
    int piv[3] = { 0, 1, 2 };
    for (int j = 0; j < 3; j++) {
        int p = j;
        for (int i = j + 1; i < 3; i++)
            if (std::fabs(a[i][j]) > std::fabs(a[p][j]))
                p = i;
        if (p != j) {
            for (int k = 0; k < 3; k++)
                std::swap(a[p][k], a[j][k]);
            std::swap(piv[p], piv[j]);
        }
        const double r = 1 / a[j][j];
        for (int i = j + 1; i < 3; i++)
            a[i][j] *= r;
        for (int i = j + 1; i < 3; i++)
            for (int k = j + 1; k < 3; k++)
                a[i][k] -= a[i][j] * a[j][k];
    }
    for (int c = 0; c < 3; c++) {
        double b[3];
        for (int i = 0; i < 3; i++)
            b[i] = piv[i] == c ? 1 : 0;
        for (int i = 1; i < 3; i++)
            for (int k = 0; k < i; k++)
                b[i] -= a[i][k] * b[k];
        for (int i = 2; i >= 0; i--) {
            for (int k = i + 1; k < 3; k++)
                b[i] -= a[i][k] * b[k];
            b[i] /= a[i][i];
        }
        for (int i = 0; i < 3; i++)
            out[3 * i + c] = (float)b[i];
    }
}

// the frame constants of rawcrop.luma: white balance (rawcrop._meta, float32 R, G, B over G) and the luma weights
// [0.299, 0.587, 0.114] @ rgb_cam in float32, summed in order (numpy's float32 vector-matrix product)
struct LumaConst {
    float wb[3], wy[3];
};
LumaConst luma_const(const crxfast_info &I)
{
    LumaConst L;
    float w[4];
    for (int i = 0; i < 4; i++)
        w[i] = I.cam_mul[i];
    if (!(w[0] > 0 && w[1] > 0 && w[2] > 0))
        w[0] = 2.0f, w[1] = 1.0f, w[2] = 1.5f, w[3] = 1.0f;
    for (int c = 0; c < 3; c++)
        L.wb[c] = w[c] / w[1];
    float rc[9];
    rgb_cam(I.cam_xyz, rc);
    const float k[3] = { 0.299f, 0.587f, 0.114f };
    for (int j = 0; j < 3; j++) {
        float t = k[0] * rc[j];
        t = t + k[1] * rc[3 + j];
        L.wy[j] = t + k[2] * rc[6 + j];
    }
    return L;
}

// the float32 luma of the h x w region whose window (h + 4) x (w + 4) starts at win (row stride ws), its pixel (0, 0)
// being sensor (wx, wy) (rawcrop.luma, the native kernel); black: R, G1, G2, B; gain: float32 per colour
std::vector<float> luma_of(const uint16_t *win, long ws, long h, long w, const Phase &ph, long wx, long wy,
                           const double black[4], const float gain[3], const float wyt[3])
{
    int cw[4];
    for (int r = 0; r < 2; r++)
        for (int c = 0; c < 2; c++)
            cw[2 * r + c] = ph.ph[(wy + r) % 2][(wx + c) % 2];
    const float bk[3] = { (float)black[0], (float)black[1], (float)black[3] }; // bl[:3] of (R, G1, B, G2)
    std::vector<float> y((size_t)h * w);
    if (fk_luma_mhc_u16(win, ws, (int)h, (int)w, cw, bk, gain, wyt, y.data()) != 0)
        throw LibFailed{ "the RAW decode or the library failed (fk_luma_mhc_u16 failed)" };
    return y;
}

ic_image grey_img(const void *d, long w, long h, ic_pixel px)
{
    return ic_image{ const_cast<void *>(d), (int32_t)w, (int32_t)h, (ptrdiff_t)w, px, IC_GREY };
}

// rawcrop.shrink_mosaic: crxfast_shrink_hf of a contiguous h x w mosaic whose pixel (0, 0) is sensor (ox, oy)
std::vector<uint16_t> shrink_of(const uint16_t *m, long w, long h, int cfa_layout, long ox, long oy,
                                const double black[4], const double obv[4], double a)
{
    std::vector<uint16_t> out((size_t)w * h);
    crxfast_shrink_params p;
    memset(&p, 0, sizeof p);
    p.version = CRXFAST_SHRINK_PARAMS_VERSION, p.cfa_layout = cfa_layout, p.origin_x = (int32_t)ox,
    p.origin_y = (int32_t)oy, p.threads = 1;
    for (int i = 0; i < 4; i++)
        p.black[i] = (float)black[i], p.read_var[i] = (float)obv[i];
    p.slope = (float)a, p.strength = BOX_SHRINK;
    ic_image in = { const_cast<uint16_t *>(m), (int32_t)w, (int32_t)h, (ptrdiff_t)w, IC_U16, IC_CFA_RGGB };
    ic_image o = { out.data(), (int32_t)w, (int32_t)h, (ptrdiff_t)w, IC_U16, IC_CFA_RGGB };
    if (crxfast_shrink_hf(&in, &p, &o) != IC_OK)
        throw LibFailed{ std::string("the RAW decode or the library failed (crxfast_shrink_hf: ") +
                         crxfast_last_error() + ")" };
    return out;
}

// rawcrop.noise_range_floor: float32[256] by binned grey level, NRF_K times the sd the frame's own noise line leaves
// in the 2 x 2 binned scoring grey (synthetic flat patches through the shrink, the luma and the Scoring Tone)
void noise_range_floor(const crxfast_info &I, const Phase &ph, const LumaConst &L, const double black[4],
                       const double obv[4], double a, double gain, float lut[256])
{
    static std::vector<float> Z; // numpy's draws are the same for every frame
    if (Z.empty()) {
        Z.resize((size_t)nrf::LEVELS * nrf::PLANES * nrf::SIDE * nrf::SIDE);
        nrf::draws(Z.data());
    }
    const int P = NRF_PATCH, E = NRF_EDGE, n = 9;
    const long MW = (long)P * n;
    const double bl[4] = { black[0], black[1], black[3], black[2] }; // luma order R, G, B, G2
    const double blm = np_sum(bl, 4) / 4;
    double wbg[3];
    for (int c = 0; c < 3; c++)
        wbg[c] = (double)L.wb[c] / ((double)I.maximum - blm);
    int off[4][2];
    ph.offsets(0, 0, off);
    const int colour[4] = { 0, 1, 1, 2 };
    std::vector<uint16_t> mos((size_t)P * MW);
    const float *z = Z.data();
    for (int i = 0; i < n; i++) {
        const double y = NRF_V[i] / std::max(gain, 1e-9);
        for (int p = 0; p < 4; p++) {
            const double d = y / wbg[colour[p]];
            const double sd = std::sqrt(std::max(a * d + obv[p], 0.0));
            // d and sd are numpy float64 scalars, so numpy computes black + d + draw * sd in float64 (NEP 50)
            const double base = black[p] + d;
            for (int r = 0; r < P / 2; r++)
                for (int c = 0; c < P / 2; c++) {
                    const double q = std::nearbyint(base + (double)*z++ * sd);
                    mos[(size_t)(2 * r + off[p][0]) * MW + (size_t)i * P + 2 * c + off[p][1]] =
                        (uint16_t)std::min(std::max(q, 0.0), 65535.0);
                }
        }
    }
    g_dbg.put("dbg_mos", fnv(mos.data(), mos.size() * 2));
    std::vector<uint16_t> sh = shrink_of(mos.data(), MW, P, I.cfa_layout, 0, 0, black, obv, a);
    float g32[3];
    for (int c = 0; c < 3; c++)
        g32[c] = (float)wbg[c];
    const long lh = P - 4, lw = MW - 4;
    std::vector<float> lum = luma_of(sh.data(), MW, lh, lw, ph, 0, 0, black, g32, L.wy);
    std::vector<double> g((size_t)lh * lw);
    for (size_t k = 0; k < g.size(); k++) {
        const double v = std::min(std::max((double)lum[k] * gain, 0.0), 1.0);
        const double t = v <= 0.0031308 ? v * 12.92 : 1.055 * std::pow(v, 1 / 2.4) - 0.055;
        g[k] = std::min(std::max(std::nearbyint(t * 255.0), 0.0), 255.0);
    }
    if (g_dbg.on) {
        g_dbg.put("dbg_lum", fnv(lum.data(), lum.size() * 4));
        std::vector<uint8_t> g8(g.size());
        for (size_t k = 0; k < g.size(); k++)
            g8[k] = (uint8_t)g[k];
        g_dbg.put("dbg_g", fnv(g8.data(), g8.size()));
    }
    struct Pt {
        double m, s;
    };
    std::vector<Pt> pts;
    const int side = (P - 2 * E) / 2; // 40 binned px a side
    std::vector<double> b((size_t)side * side);
    for (int i = 0; i < n; i++) {
        for (int r = 0; r < side; r++)
            for (int c = 0; c < side; c++) {
                const double *q = &g[(size_t)(E - 2 + 2 * r) * lw + (size_t)i * P + E - 2 + 2 * c];
                b[(size_t)r * side + c] = (q[0] + q[1] + q[lw] + q[lw + 1]) / 4; // integers: exact in any order
            }
        const long N = (long)b.size();
        const double m = np_sum(b.data(), N) / (double)N;
        std::vector<double> e2(b.size());
        for (size_t k = 0; k < b.size(); k++) {
            const double e = b[k] - m;
            e2[k] = e * e;
        }
        pts.push_back({ m, std::sqrt(np_sum(e2.data(), N) / (double)N) });
    }
    std::sort(pts.begin(), pts.end(), [](const Pt &u, const Pt &v) { return u.m < v.m || (u.m == v.m && u.s < v.s); });
    double gm[9], sd[9], acc = -INFINITY;
    for (int i = 0; i < n; i++) {
        acc = std::max(acc, pts[i].m);
        gm[i] = acc + (double)i * 1e-9;
        sd[i] = pts[i].s;
    }
    // numpy.interp (arr_interp): left / right hold the end values; a knot hit exactly gives its value
    double slope[8];
    for (int i = 0; i < n - 1; i++)
        slope[i] = (sd[i + 1] - sd[i]) / (gm[i + 1] - gm[i]);
    for (int k = 0; k < 256; k++) {
        const double x = k;
        double v;
        if (x < gm[0])
            v = sd[0];
        else if (x > gm[n - 1])
            v = sd[n - 1];
        else {
            int j = 0;
            while (j + 1 < n && gm[j + 1] <= x)
                j++;
            if (j == n - 1 || gm[j] == x)
                v = sd[j];
            else {
                v = slope[j] * (x - gm[j]) + sd[j];
                if (std::isnan(v)) {
                    v = slope[j] * (x - gm[j + 1]) + sd[j + 1];
                    if (std::isnan(v) && sd[j] == sd[j + 1])
                        v = sd[j];
                }
            }
        }
        lut[k] = (float)(NRF_K * v);
    }
}

// begate.lut_map: the half-grid map of the u8 grey img (w x h): lut at the rounded mean of each 2 x 2 cell (an odd
// last row or column repeats its neighbour)
std::vector<float> lut_map(const uint8_t *img, long w, long h, const float lut[256])
{
    const long hh = (h + 1) / 2, hw = (w + 1) / 2;
    std::vector<float> m((size_t)hh * hw);
    for (long r = 0; r < hh; r++)
        for (long c = 0; c < hw; c++) {
            const long y0 = 2 * r, y1 = std::min(2 * r + 1, h - 1), x0 = 2 * c, x1 = std::min(2 * c + 1, w - 1);
            const float s =
                (float)img[y0 * w + x0] + (float)img[y0 * w + x1] + (float)img[y1 * w + x0] + (float)img[y1 * w + x1];
            const float v = std::nearbyint(s / 4);
            m[(size_t)r * hw + c] = lut[(int)std::min(std::max(v, 0.0f), 255.0f)];
        }
    return m;
}

// cppbox._two_pass: the geometric mean of the finite positive es_q75 of the two passes
double two_pass(const float q[2])
{
    double s = 0;
    int n = 0;
    for (int i = 0; i < 2; i++)
        if (std::isfinite(q[i]) && q[i] > 0)
            s += std::log2((double)q[i]), n++;
    return n ? std::pow(2.0, s / n) : NaN;
}

const char *RB_KEYS[12] = { "es_c50", "es_n50", "ob_q25", "ob_med", "ob_n",        "tiles_c",
                            "hf_n",   "tx_ok",  "p_tex",  "es_q75", "noise_sigma", "tiles" };
struct RawBox {
    double rc = NaN, v[12], q2p = NaN, ms = 0;
    RawBox()
    {
        for (double &x : v)
            x = NaN;
    }
};

// the Library View's capture (mw_libview): with on set, raw_box keeps its scoring grey (rawcrop.box_grey, display False)
// and the linear luma it was toned from, and returns before the measurement; raw_columns returns right after raw_box
struct LvCapture {
    bool on = false, got = false;
    bool vb =
        false; // vbox: the view's box when it is not the AF box (the image centre): raw_columns' RAW Box reads it,
    long vbox[4]; // with the AF box's noise plan, from a decode of its own (libview._grey, box_grey with read None)
    std::vector<uint8_t> grey;
    std::vector<float> y;
    long w = 0, h = 0;
    long cl = 0, ct = 0; // the RAW crop's left and top on the sensor (libheat's crop_left, crop_top)
    long rx = 0, ry = 0; // the grey's origin (the RAW Box region, image px) and the box in its px (mw_heat)
    int32_t bx[4] = { 0, 0, 0, 0 };
    // mw_heat's RAW Edge Width: the window mosaic the scored reading used, its sensor origin, CFA and levels
    bool keepwin = false, gotwin = false;
    std::vector<uint16_t> win;
    long ww = 0, wh = 0, wsx = 0, wsy = 0;
    int32_t wcfa = 0;
    double blk[4] = { 0, 0, 0, 0 }, obv[4] = { 0, 0, 0, 0 }, white = 0;
} g_lv;

// rawgate.box_features with rawgate.shrink_plan of the frame's noise estimate. big: the shared full decode (row stride
// S), its pixel (0, 0) being sensor (0, by); it covers the shrink window (the read was widened for it)
RawBox raw_box(Frame &F, const long box[4], double iso, const double black[4], const double obv[4], double a,
               const uint16_t *big, ptrdiff_t S, long by, long bw, long bh)
{
    const crxfast_info &I = F.i;
    RawBox out;
    const long cw = I.cwidth, ch = I.cheight, cl = I.cleft, ct = I.ctop, W = I.raw_width, H = I.raw_height;
    const long ib[4] = { std::max(0L, box[0]), std::max(0L, box[1]), std::min(cw, box[2]), std::min(ch, box[3]) };
    if (ib[2] - ib[0] < 32 || ib[3] - ib[1] < 32) {
        out.rc = IC_E_SMALL;
        return out;
    }
    const auto t0 = std::chrono::steady_clock::now();
    const long R[4] = { std::max(0L, ib[0] - RB_MARGIN) & ~1L, std::max(0L, ib[1] - RB_MARGIN) & ~1L,
                        std::min(cw, ib[2] + RB_MARGIN), std::min(ch, ib[3] + RB_MARGIN) };
    const int32_t bx[4] = { (int32_t)(ib[0] - R[0]), (int32_t)(ib[1] - R[1]), (int32_t)(ib[2] - R[0]),
                            (int32_t)(ib[3] - R[1]) };
    bool shrink = std::isfinite(a) && a > 0;
    for (int p = 0; p < 4; p++)
        shrink = shrink && std::isfinite(obv[p]) && obv[p] >= 0;
    const LumaConst L = luma_const(I);
    // rawcrop.luma: the region inside the crop, its window with the demosaic pad inside the sensor
    if (!(0 <= R[0] && R[0] < R[2] && R[2] <= cw && 0 <= R[1] && R[1] < R[3] && R[3] <= ch))
        throw Unavailable{ "the region (" + std::to_string(R[0]) + ", " + std::to_string(R[1]) + ", " +
                           std::to_string(R[2]) + ", " + std::to_string(R[3]) + ") lies outside the RAW crop " +
                           std::to_string(cw) + " x " + std::to_string(ch) };
    const long sx0 = R[0] + cl - PAD, sy0 = R[1] + ct - PAD, sx1 = R[2] + cl + PAD, sy1 = R[3] + ct + PAD;
    if (sx0 < 0 || sy0 < 0 || sx1 > W || sy1 > H)
        throw Unavailable{ "the region reaches the edge of the sensor data" };
    const float bl[4] = { (float)black[0], (float)black[1], (float)black[3], (float)black[2] };
    const float blm = (((0.0f + bl[0]) + bl[1]) + bl[2]) + bl[3];
    const float den = (float)I.maximum - blm / 4.0f;
    float gain[3];
    for (int c = 0; c < 3; c++)
        gain[c] = L.wb[c] / den;
    const long h = R[3] - R[1], w = R[2] - R[0];
    std::vector<float> y;
    if (shrink) { // rawcrop.box_luma with the shrink: the finest wavelet level of the shared full decode shrunk
        const long m = PAD + SHRINK_MARGIN;
        const long X0 = std::max(0L, R[0] + cl - m) & ~3L, Y0 = std::max(0L, R[1] + ct - m) & ~3L;
        const long X1 = std::min(W & ~1L, (R[2] + cl + m + 1) & ~1L), Y1 = std::min(H & ~1L, (R[3] + ct + m + 1) & ~1L);
        std::vector<uint16_t> win((size_t)(X1 - X0) * (Y1 - Y0));
        if (!big) { // no shared read (the Library View's own box): rawcrop.sensor of the shrink window
            ic_image o = {
                win.data(), (int32_t)(X1 - X0), (int32_t)(Y1 - Y0), (ptrdiff_t)(X1 - X0), IC_U16, IC_CFA_RGGB
            };
            ic_box b = { (int32_t)X0, (int32_t)Y0, (int32_t)X1, (int32_t)Y1 };
            if (crxfast_decode_window(F.h, &b, 15, 1, 0, &o) != IC_OK)
                throw LibFailed{ std::string("the RAW decode or the library failed (") + crxfast_last_error() + ")" };
        } else {
            if (by > Y0 || X0 < 0 || bw < X1 || by + bh < Y1)
                throw Unavailable{ "the shared read does not cover the shrink window" };
            for (long r = 0; r < Y1 - Y0; r++)
                memcpy(&win[(size_t)r * (X1 - X0)], big + (Y0 - by + r) * S + X0, (size_t)(X1 - X0) * 2);
        }
        std::vector<uint16_t> sh = shrink_of(win.data(), X1 - X0, Y1 - Y0, I.cfa_layout, X0, Y0, black, obv, a);
        if (X0 > sx0 || Y0 > sy0 || X1 < sx1 || Y1 < sy1)
            throw Unavailable{ "the given mosaic does not cover the region" };
        y = luma_of(sh.data() + (sy0 - Y0) * (X1 - X0) + (sx0 - X0), X1 - X0, h, w, F.ph, sx0, sy0, black, gain, L.wy);
    } else { // the pruned decode of the window (rawcrop._CrxFrame.window with PRUNE_HF)
        const long ex0 = sx0 & ~1L, ey0 = sy0 & ~1L, ex1 = (sx1 + 1) & ~1L, ey1 = (sy1 + 1) & ~1L;
        std::vector<uint16_t> d((size_t)(ex1 - ex0) * (ey1 - ey0));
        ic_image o = {
            d.data(), (int32_t)(ex1 - ex0), (int32_t)(ey1 - ey0), (ptrdiff_t)(ex1 - ex0), IC_U16, IC_CFA_RGGB
        };
        ic_box b = { (int32_t)ex0, (int32_t)ey0, (int32_t)ex1, (int32_t)ey1 };
        if (crxfast_decode_window(F.h, &b, 15 | CRXFAST_PRUNE_HF, 1, 0, &o) != IC_OK)
            throw LibFailed{ std::string("the RAW decode or the library failed (") + crxfast_last_error() + ")" };
        y = luma_of(d.data() + (sy0 - ey0) * (ex1 - ex0) + (sx0 - ex0), ex1 - ex0, h, w, F.ph, sx0, sy0, black, gain,
                    L.wy);
    }
    g_dbg.tick("rb_luma");
    // rawcrop.tone_m: the Scoring Tone (median to TONE_MID, sRGB gamma, rounded)
    std::vector<uint8_t> img((size_t)h * w);
    double tg = NaN;
    {
        ic_image yi = grey_img(y.data(), w, h, IC_F32), oi = grey_img(img.data(), w, h, IC_U8);
        if (sharp_tone_m(&yi, TONE_MID, 0, TONE_TOP, TONE_TOP_Q, &oi, &tg) != IC_OK)
            throw LibFailed{ "not ported: sharp_tone_m refused the RAW Box luma (native tones it in numpy)" };
    }
    g_dbg.put("dbg_gain", bits64(tg));
    g_dbg.put("dbg_grey", fnv(img.data(), img.size()));
    g_dbg.tick("rb_tone");
    if (g_lv.on) { // the Library View (mw_libview): keep the grey and its luma, measure nothing
        g_lv.grey = std::move(img), g_lv.y = std::move(y), g_lv.w = w, g_lv.h = h, g_lv.got = true;
        g_lv.rx = R[0], g_lv.ry = R[1], g_lv.cl = cl, g_lv.ct = ct;
        for (int k = 0; k < 4; k++)
            g_lv.bx[k] = bx[k];
        out.rc = IC_OK;
        return out;
    }
    // the two-pass Box Edges with the Noise Range Floor (rawgate.box_floor_map, begate MODE 'nrf'), cppbox.measure_u8_2p
    sharp_features f;
    memset(&f, 0, sizeof f);
    float q75[2] = { NAN, NAN };
    ic_image gi = grey_img(img.data(), w, h, IC_U8);
    const ic_box b = { bx[0], bx[1], bx[2], bx[3] };
    const float fiso = std::isfinite(iso) ? (float)iso : 0.0f;
    ic_status rc;
    if (shrink) {
        float lut[256];
        noise_range_floor(I, F.ph, L, black, obv, a, tg, lut);
        if (g_dbg.on) {
            std::string s;
            char x[9];
            for (int k = 0; k < 256; k++) {
                uint32_t u;
                memcpy(&u, &lut[k], 4);
                snprintf(x, sizeof x, "%08x", u);
                s += x;
            }
            g_dbg.put("dbg_lut", s);
        }
        std::vector<float> fm = lut_map(img.data(), w, h, lut);
        g_dbg.tick("rb_nrf");
        ic_image fi = grey_img(fm.data(), (w + 1) / 2, (h + 1) / 2, IC_F32);
        rc = sharp_measure_tiles_nf(&gi, &b, fiso, TWO_PASS_TILES, 2, &f, q75, &fi);
    } else
        rc = sharp_measure_tiles(&gi, &b, fiso, TWO_PASS_TILES, 2, &f, q75);
    g_dbg.tick("rb_measure");
    out.rc = rc;
    if (rc == IC_OK) {
        const double v[12] = { f.es_c50, f.es_n50,        f.ob_q25, f.ob_med, (double)f.ob_n, (double)f.tiles_c,
                               f.hf_n,   (double)f.tx_ok, f.p_tex,  f.es_q75, f.noise_sigma,  (double)f.tiles };
        memcpy(out.v, v, sizeof v);
        out.q2p = two_pass(q75);
    }
    out.ms = 1e3 * std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    return out;
}

// the columns of rawgate.add_to_row for the frame's single AF box (embedded-JPEG px), part 1
void raw_columns(Json &J, const char *path, const long box[4], double iso)
{
    Frame F;
    if (crxfast_open(path, &F.h) != IC_OK || crxfast_get_info(F.h, &F.i) != IC_OK) {
        // a file cut short (crxfast's "short read"): rawpy fails on it too (LibRawIOError), so native reads no RAW and
        // the frame takes the J5 fallback; any other refusal may be a file rawpy reads (native has its RAW Box then)
        const std::string e = crxfast_last_error();
        if (e.find("short read") != std::string::npos)
            throw LibFailed{ "crxfast: " + e + "; the RAW could not be decoded (the file is cut short)" };
        throw LibFailed{ "not ported: crxfast cannot open this RAW (native reads it with rawpy): " + e };
    }
    const crxfast_info &I = F.i;
    if (I.nplanes != 4 || I.tiles_x * I.tiles_y != 1 || I.cfa_layout < 0 || I.cfa_layout > 3)
        throw LibFailed{ "not ported: a CRX layout crxfast does not decode (native reads it with rawpy)" };
    if (!I.cwidth || !I.cheight)
        throw Unavailable{ "the RAW has no sensor crop for the JPEG (not an R5 II CR3?)" };
    memcpy(F.ph.ph, CRX_PH[I.cfa_layout], sizeof F.ph.ph);
    const long W = I.raw_width, H = I.raw_height, cl = I.cleft, ct = I.ctop, tm = I.top_margin, lm = I.left_margin;
    const double white = (double)I.maximum;
    // rawfeat.box_window
    const long x0 = box[0], y0 = box[1], x1 = box[2], y1 = box[3];
    const long cy0 = std::max(0L, (y0 - MARGIN - OB_ROW_PAD + ct) & ~1L);
    const long cy1 = std::min(H, (y1 + MARGIN + OB_ROW_PAD + ct + 1) & ~1L);
    const long cx0 = std::max(0L, (x0 - MARGIN - OB_ROW_PAD + cl) & ~1L);
    const long cx1 = std::min(W, (x1 + MARGIN + OB_ROW_PAD + cl + 1) & ~1L);
    long sx0 = std::max(cx0, (x0 - MARGIN + cl) & ~1L), sy0 = std::max(cy0, (y0 - MARGIN + ct) & ~1L);
    const long sx1 = std::min(cx1, (x1 + MARGIN + cl + 1) & ~1L), sy1 = std::min(cy1, (y1 + MARGIN + ct + 1) & ~1L);
    long oy0 = cy0;
    const long oy1 = cy1;
    if (sx1 - sx0 < 2 || sy1 - sy0 < 2)
        throw Unavailable{ "the AF box lies outside the sensor crop" };
    const long ymin = (tm + OB_BAND_TOP + 1) & ~1L;
    oy0 = std::max(oy0, ymin), sy0 = std::max(sy0, ymin);
    if (sx1 - sx0 < 2 || sy1 - sy0 < 2)
        throw Unavailable{ "the AF box lies outside the sensor crop" };
    // rawfeat.band_rows
    const long need = OB_BAND_ROWS + OB_BAND_LEAD;
    const long by0 = std::max(ymin, std::min(oy0, oy1 - need)) & ~1L;
    const long by1 = std::max(oy1, std::min(by0 + need, H)) & ~1L;
    const long X1 = (std::max(sx1, lm + OB_SCAN_PAST + 1) + 1) & ~1L;
    long ey0 = by0, eX1 = X1, ey1 = by1;
    { // the read widened to the RAW Box window (rawgate.box_region, rawcrop.shrink_box): the same pixels serve it
        const long cw = I.cwidth, ch = I.cheight;
        const long ib[4] = { std::max(0L, box[0]), std::max(0L, box[1]), std::min(cw, box[2]), std::min(ch, box[3]) };
        if (!(ib[2] - ib[0] < 32 || ib[3] - ib[1] < 32)) {
            const long R[4] = { std::max(0L, ib[0] - RB_MARGIN) & ~1L, std::max(0L, ib[1] - RB_MARGIN) & ~1L,
                                std::min(cw, ib[2] + RB_MARGIN), std::min(ch, ib[3] + RB_MARGIN) };
            const long m = PAD + SHRINK_MARGIN;
            const long by0b = std::max(0L, R[1] + ct - m) & ~3L;
            const long bx1 = std::min(W & ~1L, (R[2] + cl + m + 1) & ~1L);
            const long bby1 = std::min(H & ~1L, (R[3] + ct + m + 1) & ~1L);
            ey0 = std::min(by0, by0b) & ~3L, eX1 = std::max(X1, bx1), ey1 = std::max(by1, bby1);
        }
    }
    // rawcrop.sensor(path, 0, ey0, eX1, ey1): a full decode of the even window
    if (!(0 <= ey0 && 0 < eX1 && eX1 <= W && ey0 < ey1 && ey1 <= H))
        throw Unavailable{ "the window (0, " + std::to_string(ey0) + ", " + std::to_string(eX1) + ", " +
                           std::to_string(ey1) + ") lies outside the sensor " + std::to_string(W) + " x " +
                           std::to_string(H) };
    const long dx1 = (eX1 + 1) & ~1L, dy0 = ey0 & ~1L, dy1 = (ey1 + 1) & ~1L;
    std::vector<uint16_t> big((size_t)dx1 * (dy1 - dy0));
    {
        ic_image out = { big.data(), (int32_t)dx1, (int32_t)(dy1 - dy0), (ptrdiff_t)dx1, IC_U16, IC_CFA_RGGB };
        ic_box b = { 0, (int32_t)dy0, (int32_t)dx1, (int32_t)dy1 };
        if (crxfast_decode_window(F.h, &b, 15, 1, 0, &out) != IC_OK)
            throw LibFailed{ std::string(
                                 "not ported: the crxfast window decode failed (native reads it with rawpy): ") +
                             crxfast_last_error() };
    }
    g_dbg.tick("decode");
    g_dbg.put("dbg_win", "0," + std::to_string(dy0) + "," + std::to_string(dx1) + "," + std::to_string(dy1));
    const ptrdiff_t S = dx1;
    const uint16_t *M = big.data() + (by0 - dy0) * S; // m: sensor rows by0 .. by1, columns 0 .. X1
    // rawfeat_cpp.measure_rows -> _band_native (sharp_raw_ob_measure), rawfeat._digest
    if (lm <= 0) // rawfeat.measure_rows: kind 'unmeasurable', then ob_cols(0) is None -> rawgate's Unavailable
        throw Unavailable{ "no optical-black strip: the file has no left margin to measure" };
    sharp_ob_params P = { OB_INSET[0], OB_INSET[1],    OB_MIN_W, OB_GUARD,    OB_SCAN_PAST, OB_REF[0],
                          OB_REF[1],   OB_BLACK_MIN_W, OB_BLOCK, OB_BAND_MIN, OB_SETTLE_K,  OB_STEP_MIN };
    sharp_ob_measure O;
    memset(&O, 0, sizeof O);
    {
        ic_image m = view(M, S, 0, 0, X1, by1 - by0);
        if (sharp_raw_ob_measure(&m, F.ph.cfa(0, by0), (int32_t)lm, &P, &O) != IC_OK)
            throw LibFailed{ "not ported: sharp_raw_ob_measure refused the band (native measures it in numpy)" };
    }
    const char *kinds[3] = { "", "narrow", "unmeasurable" };
    std::string note;
    double black[4]; // R, G1, G2, B (rawgate: inf['black'] = (blk[0], blk[1], blk[3], blk[2]))
    long o0 = 0, o1 = 0;
    bool have_ob = false;
    {
        char b[200];
        const long edge = O.edge;
        const long bc1 = O.has_black ? O.black_cols[1] : 0;
        switch (O.why) {
        case 0:
            b[0] = 0;
            break;
        case 1:
            snprintf(b, sizeof b, "the left margin (%ld columns) is too narrow for a %d-column dark strip", lm,
                     OB_MIN_W);
            break;
        case 2:
            snprintf(b, sizeof b, "the pixels read do not cover the left margin");
            break;
        case 3:
            snprintf(b, sizeof b, "the left margin does not hold a flat dark level near its inner edge");
            break;
        case 4:
            snprintf(b, sizeof b, "the dark area ends at column %s: too narrow for a black level",
                     edge >= 0 ? std::to_string(edge).c_str() : "None");
            break;
        default:
            snprintf(b, sizeof b,
                     "the dark area ends at column %s: %ld columns, too narrow for the %d-column read-noise strip",
                     edge >= 0 ? std::to_string(edge).c_str() : "None", bc1 - OB_INSET[0], OB_MIN_W);
        }
        note = b;
        if (!O.has_black) { // the decoder tags stand in (tag order R, G, B, G2, float32)
            black[0] = (float)I.canon_black[0], black[1] = (float)I.canon_black[1];
            black[2] = (float)I.canon_black[3], black[3] = (float)I.canon_black[2];
            const bool narrow = std::string(kinds[std::min(std::max(O.kind, 0), 2)]) == "narrow";
            const long c0 = OB_INSET[0], c1 = (lm - OB_INSET[1]) & ~1L; // rawfeat.ob_cols
            if (!narrow && c1 - c0 >= OB_MIN_W)
                o0 = c0, o1 = c1, have_ob = true;
        } else {
            for (int p = 0; p < 4; p++)
                black[p] = (float)O.black[p];
            if (O.has_cols)
                o0 = O.cols[0], o1 = O.cols[1], have_ob = true;
        }
    }
    if (!have_ob)
        throw Unavailable{ "no optical-black strip: " +
                           (note.empty() ? std::string("the RAW reports no usable left margin") : note) };
    // win: sensor rows sy0 .. sy1, columns sx0 .. sx1; ob: rows oy0 .. oy1, columns o0 .. o1
    ic_image win = view(M, S, sx0, sy0 - by0, sx1, sy1 - by0);
    ic_image ob = view(M, S, o0, oy0 - by0, o1, oy1 - by0);
    double obv[4];
    if (sharp_raw_ob_variance(&ob, F.ph.cfa(o0, oy0), obv) != IC_OK)
        throw LibFailed{ "not ported: sharp_raw_ob_variance refused the strip (native measures it in numpy)" };
    g_dbg.tick("dark");
    // Frame Noise
    const long xa = (lm + 2) & ~1L;
    ic_image band = view(M, S, xa, 0, X1, by1 - by0);
    const int32_t ex[4] = { (int32_t)floordiv(sx0 - EXCLUDE_PX - xa, 2), (int32_t)floordiv(sy0 - EXCLUDE_PX - by0, 2),
                            (int32_t)floordiv(sx1 + EXCLUDE_PX - xa, 2), (int32_t)floordiv(sy1 + EXCLUDE_PX - by0, 2) };
    sharp_noise_frame est;
    memset(&est, 0, sizeof est);
    {
        const ic_status rc = sharp_raw_noise_frame(&band, F.ph.cfa(xa, by0), black, white, obv, ex, &est);
        if (rc != IC_OK && rc != IC_E_SMALL)
            throw LibFailed{ "the RAW decode or the library failed (sharp_raw_noise_frame failed (" +
                             std::to_string((int)rc) + "))" };
    }
    g_dbg.tick("noise");
    if (g_lv.on && g_lv.keepwin) { // mw_heat: the window of the RAW Edge Width reading (libheat._edgewidth)
        g_lv.ww = sx1 - sx0, g_lv.wh = sy1 - sy0, g_lv.wsx = sx0, g_lv.wsy = sy0, g_lv.wcfa = F.ph.cfa(sx0, sy0);
        g_lv.win.resize((size_t)g_lv.ww * g_lv.wh);
        for (long r = 0; r < g_lv.wh; r++)
            memcpy(&g_lv.win[(size_t)r * g_lv.ww], M + (sy0 - by0 + r) * S + sx0, (size_t)g_lv.ww * 2);
        for (int p = 0; p < 4; p++)
            g_lv.blk[p] = black[p], g_lv.obv[p] = obv[p];
        g_lv.white = white, g_lv.gotwin = true, g_lv.cl = F.i.cleft, g_lv.ct = F.i.ctop;
        return;
    }
    // the RAW Box (rawgate.features calls box_features before the RAW Detail: its failure fails the row)
    const bool vown = g_lv.on && g_lv.vb;
    const RawBox rb =
        raw_box(F, vown ? g_lv.vbox : box, iso, black, obv, est.a, vown ? nullptr : big.data(), S, dy0, dx1, dy1 - dy0);
    if (g_lv.on)
        return; // the Library View needs the RAW Box grey only
    // RAW Detail (sharp_raw_lum_features) and the plane means
    const int32_t wcfa = F.ph.cfa(sx0, sy0);
    double lum_r2post = NaN, lum_z2 = NaN, mean[4];
    bool have_mean = false;
    {
        const double a = finite_pos(est.a) ? est.a : 1.0, iso1 = 1.0;
        sharp_raw_noise tab = { 1, &iso1, &a };
        sharp_rawfeat f;
        memset(&f, 0, sizeof f);
        const ic_status rc = sharp_raw_lum_features(&win, wcfa, black, obv, 1.0, &tab, 1, &f);
        if (rc == IC_OK) {
            memcpy(mean, f.mean, sizeof mean), have_mean = true;
            if (finite_pos(est.a))
                lum_r2post = f.lum_r2post, lum_z2 = f.lum_z2_log10;
        } else if (rc != IC_E_SMALL)
            throw LibFailed{ "not ported: sharp_raw_lum_features refused the window (native reads it in numpy)" };
    }
    if (!have_mean) { // rawgate.plane_means: exact integer plane sums over H2 x W2, less black
        const long H2 = (sy1 - sy0) / 2, W2 = (sx1 - sx0) / 2;
        if (std::min(H2, W2) < 4)
            throw Unavailable{ "the AF box window is too small for the RAW readings" };
        int off[4][2];
        F.ph.offsets(sx0, sy0, off);
        const double n = (double)H2 * (double)W2;
        for (int p = 0; p < 4; p++) {
            uint64_t s = 0;
            for (long r = 0; r < H2; r++)
                for (long c = 0; c < W2; c++)
                    s += M[(sy0 - by0 + 2 * r + off[p][0]) * S + sx0 + 2 * c + off[p][1]];
            mean[p] = (double)s / n - black[p];
        }
    }
    g_dbg.tick("lum");
    // Empty Target
    std::string td;
    {
        sharp_empty_target2 t;
        memset(&t, 0, sizeof t);
        const ic_status rc = sharp_raw_empty_target2(&win, wcfa, black, nullptr, &t);
        if (rc == IC_OK)
            td = pack({ t.s[0], t.s[1], t.s[2], (double)t.nb[0], (double)t.nb[1], (double)t.nb[2], (double)(long)t.n_px,
                        t.kappa, t.m, t.m4, t.s4 });
        else if (rc != IC_E_SMALL)
            throw LibFailed{ "not ported: sharp_raw_empty_target2 refused the window (native reads it in numpy)" };
    }
    g_dbg.tick("empty");
    // Spectral Cutoff (cutofflib.read; a failed call leaves no reading)
    std::string cx;
    double cut = NaN;
    {
        const long h = sy1 - sy0, w = sx1 - sx0;
        const bool lo = std::isfinite(iso) && iso <= ISO_SPLIT;
        const long side = std::min((long)MAX_SIDE, 2 * (std::min(h, w) / 2));
        if (side >= (lo ? MIN_SIDE_LO : MIN_SIDE_HI)) {
            const long oy = 2 * ((h - side) / 4), ox = 2 * ((w - side) / 4);
            ic_image sq = view(M, S, sx0 + ox, sy0 - by0 + oy, sx0 + ox + side, sy0 - by0 + oy + side);
            sharp_raw_cutoff_result r;
            memset(&r, 0, sizeof r);
            if (sharp_raw_cutoff(&sq, F.ph.cfa(sx0 + ox, sy0 + oy), black, NaN, NaN, nullptr, 0, &r) == IC_OK &&
                r.state != SHARP_CUT_TOO_SMALL) {
                std::vector<double> v = { (double)side, 0.0 };
                v.insert(v.end(), r.S, r.S + CUT_BINS);
                v.insert(v.end(), r.V, r.V + CUT_BINS);
                cx = pack(v);
                cut = cut_of(r.S, r.V);
            }
        }
    }
    g_dbg.tick("cutoff");
    const double m_w = 0.5 * (mean[1] + mean[2]);
    const bool own = own_ok(est, m_w);
    const bool edge_ok = own || (line_ok(est) && est.contam >= 0.85);
    // RAW Edge Width
    bool have_edge = false;
    sharp_raw_edge_width E;
    memset(&E, 0, sizeof E);
    if (edge_ok) {
        // IC_E_SMALL (a window under about 66 sensor px): the library has filled E as state NONE, NaN readings, core 0,
        // share 0, which is what native's numpy reference gives there (rawedge.read falls back to read_numpy)
        const ic_status erc = sharp_raw_mosaic_edge_width(&win, wcfa, black, obv, est.a, white, &E);
        if (erc != IC_OK && erc != IC_E_SMALL)
            throw LibFailed{ "not ported: sharp_raw_mosaic_edge_width refused the window (native reads it in numpy)" };
        have_edge = true;
    }
    g_dbg.tick("edge");
    // the row (add_to_row)
    J.num("lum_r2post", lum_r2post);
    J.num("lum_z2_log10", lum_z2);
    J.str("raw_dec", "crxfast");
    J.str("raw_gate", "on");
    J.str("raw_why", GATE_WHY);
    J.num("raw_a", est.a);
    J.num("raw_a_se", est.a_se);
    J.integer("raw_bins", est.n_bins);
    J.num("raw_mw", m_w);
    J.num("raw_bg", est.b_g);
    J.num("raw_full", white - black[1]);
    J.num("raw_contam", est.contam);
    J.integer("raw_nbits", I.nbits);
    J.str("raw_td", td);
    J.str("raw_cx", cx);
    J.num("raw_cut", cut);
    const char *states[4] = { "none", "texture", "edge", "lowsnr" };
    const bool num_ok = have_edge && (E.state == 1 || E.state == 2);
    J.num("raw_ew_x", num_ok ? E.x_e : NaN);
    J.num("raw_ew_s", num_ok ? E.s_hat : NaN);
    J.num("raw_ew_se", num_ok ? E.se : NaN);
    J.str("raw_ew_state", have_edge ? states[std::min(std::max(E.state, 0), 3)] : "");
    J.num("raw_ew_core", have_edge ? (double)E.core : NaN);
    J.num("raw_ew_share", have_edge ? E.share : NaN);
    J.num("rb_rc", rb.rc);
    for (int k = 0; k < 12; k++)
        J.num((std::string("rb_") + RB_KEYS[k]).c_str(), rb.v[k]);
    J.num("rb_es_q75_2p", rb.q2p);
    J.num("rb_ms", rb.ms);
    if (g_dbg.on) {
        for (auto &kv : g_dbg.kv)
            J.str(kv.first.c_str(), kv.second);
        std::string t;
        char x[48];
        for (auto &p : g_dbg.t) {
            snprintf(x, sizeof x, "%s%s:%.2f", t.empty() ? "" : ",", p.first.c_str(), p.second);
            t += x;
        }
        J.str("dbg_t", t);
    }
}

// the columns add_to_row writes whatever happens (the RAW Box ones come with part 2)
void fail_columns(Json &J, const std::string &why)
{
    J.num("lum_r2post", NaN);
    J.num("lum_z2_log10", NaN);
    J.str("raw_dec", "");
    J.str("raw_gate", "fail");
    J.str("raw_why", "no RAW reading: " + why);
    J.str("raw_td", "");
    J.str("raw_cx", "");
    J.num("raw_cut", NaN);
    J.num("raw_full", NaN);
    for (const char *k : { "raw_ew_x", "raw_ew_s", "raw_ew_se", "raw_ew_core", "raw_ew_share" })
        J.num(k, NaN);
    J.str("raw_ew_state", "");
}

// ---- the Library View (mw_libview): field/libview.py analyse() on the RAW's grey or the JPEG's luma ----

// rawcrop._notch_gain: the gain on the rfft2 grid of an h x w array (float64, then float32)
std::vector<float> notch_gain(long h, long w)
{
    const long wc = w / 2 + 1;
    std::vector<float> g((size_t)h * wc);
    const double sd2 = NOTCH_SD * NOTCH_SD;
    for (long r = 0; r < h; r++) {
        // numpy fftfreq: k / n for k < (n + 1) / 2, else (k - n) / n; its absolute value
        const long k = r < (h + 1) / 2 ? r : r - h;
        const double fy = std::fabs((double)k / (double)h);
        for (long c = 0; c < wc; c++) {
            const double fx = (double)c / (double)w; // rfftfreq
            double v = 1.0;
            const double cs[3][2] = { { 0.5, 0.0 }, { 0.0, 0.5 }, { 0.5, 0.5 } };
            for (auto &q : cs)
                v *= 1 - std::exp(-0.5 * ((fx - q[0]) * (fx - q[0]) + (fy - q[1]) * (fy - q[1])) / sd2);
            g[(size_t)r * wc + c] = (float)v;
        }
    }
    return g;
}

// numpy's pad mode 'reflect' index (the edge sample not repeated)
long reflect(long i, long n)
{
    while (i < 0 || i >= n)
        i = i < 0 ? -i : 2 * (n - 1) - i;
    return i;
}

// rawcrop.bayer_notch: the Carrier Notch of the linear luma y (h x w), float32 FFT as numpy 2's rfft2 / irfft2 of a
// float32 array (rfft on the rows, then the columns; back the other way, each pass scaled by 1 / its length)
std::vector<float> bayer_notch(const std::vector<float> &y, long h, long w)
{
    const long pad = std::min<long>({ NOTCH_PAD, h - 1, w - 1 });
    const long H = h + 2 * pad, W = w + 2 * pad, WC = W / 2 + 1;
    std::vector<float> a((size_t)H * W);
    for (long r = 0; r < H; r++)
        for (long c = 0; c < W; c++)
            a[(size_t)r * W + c] = y[(size_t)reflect(r - pad, h) * w + reflect(c - pad, w)];
    using cf = std::complex<float>;
    std::vector<cf> F((size_t)H * WC);
    const pocketfft::shape_t shr = { (size_t)H, (size_t)W }, shc = { (size_t)H, (size_t)WC };
    const pocketfft::stride_t sr = { (ptrdiff_t)(W * sizeof(float)), (ptrdiff_t)sizeof(float) };
    const pocketfft::stride_t sc = { (ptrdiff_t)(WC * sizeof(cf)), (ptrdiff_t)sizeof(cf) };
    pocketfft::r2c(shr, sr, sc, 1, pocketfft::FORWARD, a.data(), F.data(), 1.0f);
    pocketfft::c2c(shc, sc, sc, { 0 }, pocketfft::FORWARD, F.data(), F.data(), 1.0f);
    const std::vector<float> g = notch_gain(H, W);
    for (size_t i = 0; i < F.size(); i++)
        F[i] *= g[i];
    pocketfft::c2c(shc, sc, sc, { 0 }, pocketfft::BACKWARD, F.data(), F.data(), 1.0f / (float)H);
    pocketfft::c2r(shr, sc, sr, 1, pocketfft::BACKWARD, F.data(), a.data(), 1.0f / (float)W);
    std::vector<float> out((size_t)h * w);
    for (long r = 0; r < h; r++)
        memcpy(&out[(size_t)r * w], &a[(size_t)(r + pad) * W + pad], (size_t)w * sizeof(float));
    return out;
}

// rawfeat.measure_frame (rawcrop._measure, through rawcrop.info): the black level (R, G1, G2, B) of the frame from the
// first rows below its top margin, chunk by chunk until OB_BAND_ROWS settled rows (the Dark Strip in the library,
// sharp_raw_ob_measure, as rawfeat_cpp's band); the decoder tags when it cannot be measured
void measure_frame_black(Frame &F, double black[4])
{
    const crxfast_info &I = F.i;
    const long lm = I.left_margin, tm = I.top_margin;
    const long x1 = (lm + OB_SCAN_PAST + 1) & ~1L, y0 = (tm + OB_BAND_TOP) & ~1L;
    const long yend = std::min(I.raw_height & ~1L, y0 + OB_BAND_MAX);
    bool have = false;
    if (lm > 0 && yend - y0 >= 4) {
        sharp_ob_params P = { OB_INSET[0], OB_INSET[1],    OB_MIN_W, OB_GUARD,    OB_SCAN_PAST, OB_REF[0],
                              OB_REF[1],   OB_BLACK_MIN_W, OB_BLOCK, OB_BAND_MIN, OB_SETTLE_K,  OB_STEP_MIN };
        std::vector<uint16_t> m;
        long y = y0, rows = 0;
        sharp_ob_measure O;
        for (;;) {
            const long nxt = std::min(y + (rows == 0 ? OB_BAND_ROWS + OB_BAND_LEAD : OB_BAND_LEAD), yend);
            std::vector<uint16_t> c((size_t)x1 * (nxt - y));
            ic_image out = { c.data(), (int32_t)x1, (int32_t)(nxt - y), (ptrdiff_t)x1, IC_U16, IC_CFA_RGGB };
            ic_box b = { 0, (int32_t)y, (int32_t)x1, (int32_t)nxt };
            if (crxfast_decode_window(F.h, &b, 15, 1, 0, &out) != IC_OK)
                break; // a decoder failure on the margin rows: the tags stand in
            m.insert(m.end(), c.begin(), c.end());
            rows += nxt - y, y = nxt;
            memset(&O, 0, sizeof O);
            ic_image mi = view(m.data(), x1, 0, 0, x1, rows);
            if (sharp_raw_ob_measure(&mi, F.ph.cfa(0, y0), (int32_t)lm, &P, &O) != IC_OK)
                break;
            if (rows - O.skip >= OB_BAND_ROWS || y >= yend) {
                if (O.has_black) {
                    for (int p = 0; p < 4; p++)
                        black[p] = (float)O.black[p];
                    have = true;
                }
                break;
            }
        }
    }
    if (!have) // rawfeat._digest: the decoder tags (order R, G, B, G2) stand in
        black[0] = (float)I.canon_black[0], black[1] = (float)I.canon_black[1], black[2] = (float)I.canon_black[3],
        black[3] = (float)I.canon_black[2];
}

// libview._grey with no RAW reading of a single AF box (centre, a multi-point frame's points, a frame whose read
// failed): rawcrop.box_grey(path, R) with no shrink plan, the pruned decode and the frame's measured black; captured
// into g_lv by raw_box
void lv_pruned(const char *path, long bx0, long by0, long bx1, long by1, double iso)
{
    Frame F;
    if (crxfast_open(path, &F.h) != IC_OK || crxfast_get_info(F.h, &F.i) != IC_OK)
        throw LibFailed{ std::string("crxfast cannot open this RAW: ") + crxfast_last_error() };
    const crxfast_info &I = F.i;
    if (I.nplanes != 4 || I.tiles_x * I.tiles_y != 1 || I.cfa_layout < 0 || I.cfa_layout > 3)
        throw LibFailed{ "a CRX layout crxfast does not decode" };
    if (!I.cwidth || !I.cheight)
        throw LibFailed{ "the RAW has no sensor crop for the JPEG" };
    memcpy(F.ph.ph, CRX_PH[I.cfa_layout], sizeof F.ph.ph);
    double black[4];
    measure_frame_black(F, black);
    const double obv[4] = { NaN, NaN, NaN, NaN };
    const long box[4] = { bx0, by0, bx1, by1 };
    g_lv.on = true;
    try {
        raw_box(F, box, iso, black, obv, NaN, nullptr, 0, 0, 0, 0);
    } catch (...) {
        g_lv.on = false;
        throw;
    }
    g_lv.on = false;
}

// debugpack.target_crops: rawcrop.luma(path, R) of the region R (x0, y0, x1, y1 image px, already rounded and clipped by
// the caller) with the full decode (plane mask 15) and the frame's measured black, as 16-bit linear luma (luma * 65535,
// rounded half to even, clipped) and the 8-bit Scoring Tone (rawcrop.tone_m, sharp_tone_m without the cap)
void target_crop(const char *path, const long R[4], std::vector<uint16_t> &a16, std::vector<uint8_t> &g8, long &w,
                 long &h)
{
    Frame F;
    if (crxfast_open(path, &F.h) != IC_OK || crxfast_get_info(F.h, &F.i) != IC_OK)
        throw LibFailed{ std::string("crxfast cannot open this RAW: ") + crxfast_last_error() };
    const crxfast_info &I = F.i;
    if (I.nplanes != 4 || I.tiles_x * I.tiles_y != 1 || I.cfa_layout < 0 || I.cfa_layout > 3)
        throw LibFailed{ "not ported: a CRX layout crxfast does not decode (native reads it with rawpy)" };
    if (!I.cwidth || !I.cheight)
        throw LibFailed{ "the RAW has no sensor crop for the JPEG" };
    memcpy(F.ph.ph, CRX_PH[I.cfa_layout], sizeof F.ph.ph);
    double black[4];
    measure_frame_black(F, black);
    const long cw = I.cwidth, ch = I.cheight, cl = I.cleft, ct = I.ctop, W = I.raw_width, H = I.raw_height;
    if (!(0 <= R[0] && R[0] < R[2] && R[2] <= cw && 0 <= R[1] && R[1] < R[3] && R[3] <= ch))
        throw Unavailable{ "the region (" + std::to_string(R[0]) + ", " + std::to_string(R[1]) + ", " +
                           std::to_string(R[2]) + ", " + std::to_string(R[3]) + ") lies outside the RAW crop " +
                           std::to_string(cw) + " x " + std::to_string(ch) };
    const long sx0 = R[0] + cl - PAD, sy0 = R[1] + ct - PAD, sx1 = R[2] + cl + PAD, sy1 = R[3] + ct + PAD;
    if (sx0 < 0 || sy0 < 0 || sx1 > W || sy1 > H)
        throw Unavailable{ "the region reaches the edge of the sensor data" };
    const LumaConst L = luma_const(I);
    const float bl[4] = { (float)black[0], (float)black[1], (float)black[3], (float)black[2] };
    const float blm = (((0.0f + bl[0]) + bl[1]) + bl[2]) + bl[3];
    const float den = (float)I.maximum - blm / 4.0f;
    float gain[3];
    for (int c = 0; c < 3; c++)
        gain[c] = L.wb[c] / den;
    h = R[3] - R[1], w = R[2] - R[0];
    const long ex0 = sx0 & ~1L, ey0 = sy0 & ~1L, ex1 = (sx1 + 1) & ~1L, ey1 = (sy1 + 1) & ~1L;
    std::vector<uint16_t> d((size_t)(ex1 - ex0) * (ey1 - ey0));
    ic_image o = { d.data(), (int32_t)(ex1 - ex0), (int32_t)(ey1 - ey0), (ptrdiff_t)(ex1 - ex0), IC_U16, IC_CFA_RGGB };
    ic_box b = { (int32_t)ex0, (int32_t)ey0, (int32_t)ex1, (int32_t)ey1 };
    if (crxfast_decode_window(F.h, &b, 15, 1, 0, &o) != IC_OK)
        throw LibFailed{ std::string("the RAW decode or the library failed (") + crxfast_last_error() + ")" };
    std::vector<float> y =
        luma_of(d.data() + (sy0 - ey0) * (ex1 - ex0) + (sx0 - ex0), ex1 - ex0, h, w, F.ph, sx0, sy0, black, gain, L.wy);
    a16.resize((size_t)w * h);
    for (size_t i = 0; i < a16.size(); i++) { // np.rint(y * 65535) in float32, clipped to 0..65535
        const float v = std::nearbyint(y[i] * 65535.0f);
        a16[i] = (uint16_t)(v < 0.f ? 0.f : v > 65535.f ? 65535.f : v);
    }
    g8.resize((size_t)w * h);
    double tg = NaN;
    ic_image yi = grey_img(y.data(), w, h, IC_F32), oi = grey_img(g8.data(), w, h, IC_U8);
    if (sharp_tone_m(&yi, TONE_MID, 0, TONE_TOP, TONE_TOP_Q, &oi, &tg) != IC_OK)
        throw LibFailed{ "sharp_tone_m refused the target crop" };
}

// what the last mw_libview returned: its buffers stay until mw_libview_free (or the next call)
struct LvResult {
    std::vector<uint8_t> grey, disp, block_used, edge_c, edge_n;
    std::vector<float> crop, block_sigma, block_range, block_grey, grain_sigma, points;
    std::vector<int32_t> pass;
} g_lvres;

template <class T> void put_buf(Json &B, const char *k, const std::vector<T> &v)
{
    char b[64];
    snprintf(b, sizeof b, "[%lu,%lu]", (unsigned long)(uintptr_t)v.data(), (unsigned long)v.size());
    B.raw(k, b);
}

std::string farr(const float *v, int n)
{
    Json A;
    std::string s = "[";
    for (int i = 0; i < n; i++) {
        if (i)
            s += ',';
        A.s.clear();
        A.put(v[i]);
        s += A.s;
    }
    return s + "]";
}

std::string iarr(const int *v, int n)
{
    std::string s = "[";
    for (int i = 0; i < n; i++)
        s += (i ? "," : "") + std::to_string(v[i]);
    return s + "]";
}

// the features (cppbox.Features.as_dict without ms and level_name) and the debug scalars (cppbox.debug_dict) as JSON
void lv_json(Json &J, const sharp_features &f, const sharp_debug &d)
{
    Json F;
    F.integer("version", f.version), F.integer("crop_w", f.crop_w), F.integer("crop_h", f.crop_h);
    F.raw("box", iarr(&f.box.x0, 4));
    const std::pair<const char *, float> fs[] = {
        { "noise_sigma", f.noise_sigma },
        { "es_q50", f.es_q50 },
        { "es_q75", f.es_q75 },
        { "es_max", f.es_max },
        { "hf_snr", f.hf_snr },
        { "hp_snr", f.hp_snr },
        { "band_energy", f.band_energy },
        { "hp_energy", f.hp_energy },
        { "ob_med", f.ob_med },
        { "ob_q25", f.ob_q25 },
        { "ob_q75", f.ob_q75 },
        { "p_sharp", f.p_sharp },
        { "noise_ref", f.noise_ref },
        { "es_n50", f.es_n50 },
        { "es_n75", f.es_n75 },
        { "hf_n", f.hf_n },
        { "hp_n", f.hp_n },
        { "es_c50", f.es_c50 },
        { "es_c75", f.es_c75 },
        { "tx", f.tx },
        { "tx_s", f.tx_s },
        { "p_tex", f.p_tex },
    };
    for (auto &p : fs)
        F.num(p.first, p.second);
    const std::pair<const char *, int> is[] = { { "tiles", f.tiles },     { "tiles_total", f.tiles_total },
                                                { "edge_px", f.edge_px }, { "ob_n", f.ob_n },
                                                { "ob_cand", f.ob_cand }, { "level", f.level },
                                                { "tiles_n", f.tiles_n }, { "tiles_c", f.tiles_c },
                                                { "tx_ok", f.tx_ok } };
    for (auto &p : is)
        F.integer(p.first, p.second);
    J.raw("feat", F.done_str());
    Json D;
    const std::pair<const char *, int> di[] = {
        { "version", d.version },
        { "isa", d.isa },
        { "x0", d.x0 },
        { "y0", d.y0 },
        { "w", d.w },
        { "h", d.h },
        { "block", d.block },
        { "blocks_x", d.blocks_x },
        { "blocks_y", d.blocks_y },
        { "grain_w", d.grain_w },
        { "grain_h", d.grain_h },
        { "tile", d.tile },
        { "cell", d.cell },
        { "n_off", d.n_off },
        { "n_tiles", d.n_tiles },
        { "n_points", d.n_points },
        { "ob_imputed", d.ob_imputed },
        { "tex_fallback", d.tex_fallback },
    };
    for (auto &p : di)
        D.integer(p.first, p.second);
    const std::pair<const char *, float> dfl[] = {
        { "noise_ref", d.noise_ref },
        { "noise_sigma", d.noise_sigma },
        { "block_range_thr", d.block_range_thr },
        { "ob_amin", d.ob_amin },
        { "ob_rstep", d.ob_rstep },
        { "iso", d.iso },
        { "z", d.z },
        { "t_b0", d.t_b0 },
        { "t_es", d.t_es },
        { "t_es2", d.t_es2 },
        { "t_hf", d.t_hf },
        { "t_hp", d.t_hp },
        { "t_ob", d.t_ob },
        { "t_iso", d.t_iso },
        { "es", d.es },
        { "es2", d.es2 },
        { "hf", d.hf },
        { "hp", d.hp },
    };
    for (auto &p : dfl)
        D.num(p.first, p.second);
    D.raw("box", iarr(&d.box.x0, 4));
    D.raw("grain_energy", farr(d.grain_energy, 5));
    D.raw("grain_measured", farr(d.grain_measured, 5));
    D.raw("grain_limit", farr(d.grain_limit, 5));
    D.raw("tex_energy", farr(d.tex_energy, 3));
    D.raw("tex_grain", farr(d.tex_grain, 3));
    const int g = std::max(0, std::min(d.n_grid, SHARP_DEBUG_MAX_GRIDS)), n = std::max(0, std::min(d.n_off, 8));
    D.integer("n_grid", g);
    D.raw("grid_x", iarr(d.grid_x, g)), D.raw("grid_y", iarr(d.grid_y, g));
    D.raw("grid_es_c50", farr(d.grid_es_c50, g)), D.raw("grid_es_n50", farr(d.grid_es_n50, g));
    D.raw("grid_tiles_c", iarr(d.grid_tiles_c, g)), D.raw("grid_tiles_n", iarr(d.grid_tiles_n, g));
    D.raw("offsets", iarr(d.offsets, n));
    D.raw("es_c50_off", farr(d.es_c50_off, n)), D.raw("es_n50_off", farr(d.es_n50_off, n));
    D.raw("tiles_c_off", iarr(d.tiles_c_off, n)), D.raw("tiles_n_off", iarr(d.tiles_n_off, n));
    Json M;
    const sharp_model &m = d.model;
    const std::pair<const char *, float> mf[] = {
        { "b0", m.b0 },
        { "b_es", m.b_es },
        { "b_hf", m.b_hf },
        { "b_hp", m.b_hp },
        { "b_ob", m.b_ob },
        { "b_iso", m.b_iso },
        { "ob_missing", m.ob_missing },
        { "t_sharp", m.t_sharp },
        { "t_likely", m.t_likely },
        { "t_unsure", m.t_unsure },
        { "ob_soft", m.ob_soft },
        { "b_es2", m.b_es2 },
    };
    for (auto &p : mf)
        M.num(p.first, p.second);
    M.integer("ob_min_n", m.ob_min_n), M.integer("kind", m.kind);
    D.raw("model", M.done_str());
    std::string t = "[";
    for (int i = 0; i < d.n_tiles; i++) {
        const sharp_debug_tile &q = d.tiles[i];
        const int iv[7] = { q.offset, q.x0, q.y0, q.x1, q.y1, q.cand_c, q.cand_n };
        const float fv[2] = { q.es_c, q.es_n };
        std::string a = iarr(iv, 7), b = farr(fv, 2);
        t += (i ? "," : "") + a.substr(0, a.size() - 1) + "," + b.substr(1);
    }
    D.raw("tiles", t + "]");
    J.raw("dbg", D.done_str());
}

} // namespace

extern "C" {

// field/libview.py analyse() of one frame up to the library's debug call, as JSON (malloc'd; the caller frees it) with
// the buffers' [address, length] under "bufs" (valid until mw_libview_free), or null with *why set (the reason the
// page shows). path: the mounted CR3 (raw 1: the RAW's grey, as libview._grey); jpg: the full-size JPEG (W x H; raw 0:
// its luma, tjdec.decode_gray); box (bx0..by1, image px): the box the view measures; single, ax0..ay1: the frame's
// single AF box, whose RAW read gives the shrink plan (rawgate._noise_read; 0: none, the pruned decode); iso: the
// frame's ISO (NaN: 0).
char *mw_libview(const char *path, const uint8_t *jpg, size_t njpg, int W, int H, int raw, int single, int ax0, int ay0,
                 int ax1, int ay1, int bx0, int by0, int bx1, int by1, double iso, const char **why)
{
    *why = "";
    static std::string err;
    g_lvres = LvResult();
    try {
        // libview.region
        const long R[4] = { std::max(0, bx0 - 32) & ~1, std::max(0, by0 - 32) & ~1, std::min(W, bx1 + 32),
                            std::min(H, by1 + 32) };
        if (R[2] - R[0] < 2 || R[3] - R[1] < 2) {
            *why = "the AF box lies outside the image";
            return nullptr;
        }
        const long w = R[2] - R[0], h = R[3] - R[1];
        LvResult &o = g_lvres;
        if (raw) {
            g_lv = LvCapture();
            if (single) {
                g_lv.on = true;
                const long ab[4] = { ax0, ay0, ax1, ay1 };
                if (ax0 != bx0 || ay0 != by0 || ax1 != bx1 || ay1 != by1)
                    g_lv.vb = true, g_lv.vbox[0] = bx0, g_lv.vbox[1] = by0, g_lv.vbox[2] = bx1, g_lv.vbox[3] = by1;
                Json K;
                try {
                    raw_columns(K, path, ab, iso);
                } catch (const Unavailable &) {
                } catch (const LibFailed &) {
                }
                g_lv.on = false;
            }
            if (!g_lv.got) // no RAW reading of a single AF box: rawcrop.box_grey with no shrink plan and no black
                lv_pruned(path, bx0, by0, bx1, by1, iso);
            if (!g_lv.got) {
                *why = "the box is too small for the library (under 32 px a side after clipping)";
                return nullptr;
            }
            if (g_lv.w != w || g_lv.h != h) {
                *why = "the RAW Box region differs from the view's";
                return nullptr;
            }
            o.grey = std::move(g_lv.grey);
            std::vector<float> n = bayer_notch(g_lv.y, h, w);
            o.disp.assign((size_t)w * h, 0);
            double tg = NaN;
            ic_image yi = grey_img(n.data(), w, h, IC_F32), oi = grey_img(o.disp.data(), w, h, IC_U8);
            if (sharp_tone_m(&yi, TONE_MID, 1, TONE_TOP, TONE_TOP_Q, &oi, &tg) != IC_OK) {
                *why = "sharp_tone_m refused the display grey";
                return nullptr;
            }
            g_lv = LvCapture();
        } else {
            o.grey.assign((size_t)w * h, 0);
            const ic_box b = { (int32_t)R[0], (int32_t)R[1], (int32_t)R[2], (int32_t)R[3] };
            ic_image im = grey_img(o.grey.data(), w, h, IC_U8);
            if (sharp_jpeg_luma(jpg, njpg, &b, &im) != IC_OK) {
                *why = "the JPEG region does not decode";
                return nullptr;
            }
        }
        // cppbox.measure_debug_u8(crop, box in the region's px, iso)
        const ic_box lb = { (int32_t)(bx0 - R[0]), (int32_t)(by0 - R[1]), (int32_t)(bx1 - R[0]),
                            (int32_t)(by1 - R[1]) };
        ic_image gi = grey_img(o.grey.data(), w, h, IC_U8);
        sharp_features f;
        sharp_debug d;
        memset(&f, 0, sizeof f), memset(&d, 0, sizeof d);
        const float fiso = std::isfinite(iso) ? (float)iso : 0.0f;
        const ic_status rc = sharp_measure_debug(&gi, &lb, fiso, &f, &d);
        if (rc != IC_OK) {
            static const char *E[] = { "",          "bad argument", "out of memory", "box too small",
                                       "I/O error", "bad format",   "decode error",  "internal error" };
            err = rc == IC_E_SMALL ? "the box is too small for the library (under 32 px a side after clipping)"
                                   : std::string("library error: ") +
                                         (-rc >= 1 && -rc <= 7 ? E[-rc] : std::to_string((int)rc).c_str());
            *why = err.c_str();
            return nullptr;
        }
        Json J;
        J.raw("R", iarr(std::array<int, 4>{ (int)R[0], (int)R[1], (int)R[2], (int)R[3] }.data(), 4));
        lv_json(J, f, d);
        const size_t cw = (size_t)d.w * d.h, nb = (size_t)d.blocks_x * d.blocks_y, ng = (size_t)d.grain_w * d.grain_h;
        o.crop.assign(d.crop, d.crop + cw);
        o.block_sigma.assign(d.block_sigma, d.block_sigma + nb);
        o.block_range.assign(d.block_range, d.block_range + nb);
        o.block_grey.assign(d.block_grey, d.block_grey + nb);
        o.block_used.assign(d.block_used, d.block_used + nb);
        o.grain_sigma.assign(d.grain_sigma, d.grain_sigma + ng);
        o.edge_c.assign(d.edge_c, d.edge_c + cw);
        o.edge_n.assign(d.edge_n, d.edge_n + cw);
        o.points.resize((size_t)d.n_points * 6);
        o.pass.resize((size_t)d.n_points);
        for (int i = 0; i < d.n_points; i++) {
            const sharp_debug_point &p = d.points[i];
            const float v[6] = { p.x, p.y, p.sigma, p.weight, p.ratio, p.amp };
            memcpy(&o.points[(size_t)i * 6], v, sizeof v);
            o.pass[i] = p.pass;
        }
        sharp_free_debug(&d);
        Json B;
        put_buf(B, "grey", o.grey), put_buf(B, "disp", o.disp), put_buf(B, "crop", o.crop);
        put_buf(B, "block_sigma", o.block_sigma), put_buf(B, "block_range", o.block_range);
        put_buf(B, "block_grey", o.block_grey), put_buf(B, "block_used", o.block_used);
        put_buf(B, "grain_sigma", o.grain_sigma), put_buf(B, "edge_c", o.edge_c), put_buf(B, "edge_n", o.edge_n);
        put_buf(B, "points", o.points), put_buf(B, "pass", o.pass);
        J.raw("bufs", B.done_str());
        return J.done();
    } catch (const std::bad_alloc &) {
        *why = "out of memory";
    } catch (const Unavailable &u) {
        err = "RAW decode: " + u.why;
        *why = err.c_str();
    } catch (const LibFailed &u) {
        err = "RAW decode: " + u.why;
        *why = err.c_str();
    } catch (...) {
        *why = "the Library View failed";
    }
    g_lv = LvCapture();
    return nullptr;
}

// frees the buffers of the last mw_libview
void mw_libview_free(void) { g_lvres = LvResult(); }

// field/libheat.py of one row of the algorithm panel, the library part, as JSON (malloc'd; the caller frees it), or null
// with *why set (libheat's Off reason). rid 0 afbox (sharp_heatbox_edge_map on the RAW Box grey of the scored reading),
// 1 edgewidth (sharp_raw_mosaic_heat_edge on the window of the RAW Edge Width reading, with the slope a of the Frame
// Noise chain, rawgate.noise_of), 2 rawnoise (sharp_heatbox_noise_map on the RAW Box grey). ax0..ay1: the frame's
// single AF box (image px); iso: its ISO (NaN: 0). Numbers are the library's, unrounded (heat.js rounds as libheat);
// rects and blocks in the grey's or the window's own px with the origins to add (rx, ry; wsx, wsy less the crop).
char *mw_heat(const char *path, int rid, int ax0, int ay0, int ax1, int ay1, double iso, double a, const char **why)
{
    *why = "";
    static std::string err;
    g_lv = LvCapture();
    try {
        g_lv.on = true, g_lv.keepwin = rid == 1;
        const long ab[4] = { ax0, ay0, ax1, ay1 };
        Json K;
        raw_columns(K, path, ab, iso);
        g_lv.on = false;
        Json J;
        const float fiso = std::isfinite(iso) ? (float)iso : 0.0f;
        const bool got = rid == 1 ? g_lv.gotwin : g_lv.got;
        if (got)
            J.integer("crop_left", g_lv.cl), J.integer("crop_top", g_lv.ct);
        if (rid == 1) {
            if (!g_lv.gotwin)
                throw Unavailable{ "the RAW read gave no window" };
            if (!(std::isfinite(a) && a > 0)) {
                *why = "the frame has no usable noise slope";
                g_lv = LvCapture();
                return nullptr;
            }
            ic_image win = { g_lv.win.data(),    (int32_t)g_lv.ww, (int32_t)g_lv.wh,
                             (ptrdiff_t)g_lv.ww, IC_U16,           IC_CFA_RGGB };
            const long ph_ = (g_lv.wh & ~1L) / 2 - 1, pw_ = (g_lv.ww & ~1L) / 2 - 1; // heatlib_eg._plane_shape
            const long zone = std::max(ph_ - 16, 0L) * std::max(pw_ - 16, 0L),
                       nbk = ((ph_ + 15) / 16) * ((pw_ + 15) / 16);
            std::vector<sharp_heat_edge_point> pts((size_t)std::max(zone, 1L));
            std::vector<sharp_heat_edge_block> blk((size_t)std::max(nbk, 1L));
            sharp_heat_edge out;
            memset(&out, 0, sizeof out);
            const ic_status rc = sharp_raw_mosaic_heat_edge(&win, g_lv.wcfa, g_lv.blk, g_lv.obv, a, g_lv.white,
                                                            pts.data(), (int32_t)zone, blk.data(), (int32_t)nbk, &out);
            if (rc != IC_OK) {
                err = "ImgError: sharp_raw_mosaic_heat_edge failed (" + std::to_string((int)rc) + ")";
                *why = err.c_str();
                g_lv = LvCapture();
                return nullptr;
            }
            J.integer("state", out.state), J.integer("core", out.core), J.integer("n_blocks", out.blocks);
            J.num("s_hat", out.state == 1 || out.state == 2 ? out.s_hat : NaN), J.integer("block_px", out.block_px);
            J.num("ms", out.total_ms);
            J.integer("wsx", g_lv.wsx), J.integer("wsy", g_lv.wsy);
            std::string P = "[", B = "[";
            for (int i = 0; i < out.points_written; i++)
                P += (i ? "," : "") + std::to_string(pts[i].x) + "," + std::to_string(pts[i].y) + "," +
                     std::to_string(pts[i].block);
            Json V;
            for (int i = 0; i < out.blocks_written; i++) {
                const sharp_heat_edge_block &b = blk[i];
                B += (i ? "," : "") + std::to_string(b.x0) + "," + std::to_string(b.y0) + "," +
                     std::to_string(b.status) + ",";
                V.s.clear();
                V.put(b.log2_s);
                B += V.s;
            }
            J.raw("points", P + "]"), J.raw("blocks", B + "]");
        } else {
            if (!g_lv.got)
                throw Unavailable{ "the AF box is under 32 px a side after clipping" };
            ic_image gi = grey_img(g_lv.grey.data(), g_lv.w, g_lv.h, IC_U8);
            const ic_box b = { g_lv.bx[0], g_lv.bx[1], g_lv.bx[2], g_lv.bx[3] };
            J.integer("rx", g_lv.rx), J.integer("ry", g_lv.ry);
            Json V;
            std::string T = "[";
            if (rid == 0) {
                sharp_heatbox_edges out;
                memset(&out, 0, sizeof out);
                std::vector<sharp_heatbox_edge_tile> t;
                ic_status rc = sharp_heatbox_edge_map(&gi, &b, fiso, &out, nullptr, 0);
                if (rc == IC_OK || rc == IC_E_ARG) {
                    t.resize((size_t)std::max(out.n_tiles, 1));
                    rc = sharp_heatbox_edge_map(&gi, &b, fiso, &out, t.data(), out.n_tiles);
                }
                if (rc != IC_OK) {
                    err = "ImgError: sharp_heatbox_edge_map failed (" + std::to_string((int)rc) + ")";
                    *why = err.c_str();
                    g_lv = LvCapture();
                    return nullptr;
                }
                for (int i = 0; i < out.n_tiles; i++) {
                    const sharp_heatbox_edge_tile &a_ = t[i];
                    T += (i ? "," : "") + std::to_string(a_.x0) + "," + std::to_string(a_.y0) + "," +
                         std::to_string(a_.x1) + "," + std::to_string(a_.y1) + ",";
                    V.s.clear();
                    V.put(a_.qualified ? (double)a_.value : NaN);
                    T += V.s;
                }
                J.raw("tiles", T + "]");
                J.integer("n_qualified", out.n_qualified), J.num("es_q75", out.es_q75);
                J.num("es_q75_scored", out.es_q75_scored), J.num("ms", out.total_ms);
            } else {
                sharp_heatbox_noise out;
                memset(&out, 0, sizeof out);
                std::vector<sharp_heatbox_noise_block> nb;
                ic_status rc = sharp_heatbox_noise_map(&gi, &b, fiso, &out, nullptr, 0);
                if (rc == IC_OK || rc == IC_E_ARG) {
                    nb.resize((size_t)std::max(out.n_blocks, 1));
                    rc = sharp_heatbox_noise_map(&gi, &b, fiso, &out, nb.data(), out.n_blocks);
                }
                if (rc != IC_OK) {
                    err = "ImgError: sharp_heatbox_noise_map failed (" + std::to_string((int)rc) + ")";
                    *why = err.c_str();
                    g_lv = LvCapture();
                    return nullptr;
                }
                int k = 0;
                for (int i = 0; i < out.n_blocks; i++)
                    if (nb[i].used)
                        T += (k++ ? "," : "") + std::to_string(nb[i].x0) + "," + std::to_string(nb[i].y0);
                J.raw("used", T + "]");
                J.integer("n_blocks", out.n_blocks), J.num("noise_sigma", out.noise_sigma);
                J.num("scored", out.noise_sigma_scored), J.num("ms", out.total_ms);
            }
        }
        g_lv = LvCapture();
        return J.done();
    } catch (const std::bad_alloc &) {
        *why = "out of memory";
    } catch (const Unavailable &u) {
        err = u.why;
        *why = err.c_str();
    } catch (const LibFailed &u) {
        err = u.why;
        *why = err.c_str();
    } catch (...) {
        *why = "the heat failed";
    }
    g_lv = LvCapture();
    return nullptr;
}

// The RAW-half columns of the native first pass (rawgate.add_to_row), part 1, as JSON (malloc'd; the caller frees it),
// or null with *why set. path: the CR3 as the module's file system sees it; single: 1 when the frame has a single AF
// box (x0, y0, x1, y1 in embedded-JPEG px, rawgate._box), else 0 (no RAW columns: "{}"); iso: the frame's ISO (NaN when
// absent), for the cutoff's minimum side.
// the Debug package's target crops (target_crop): -> a malloc'd buffer (the caller frees it) of int32 w, int32 h, then
// w * h uint16 (16-bit linear luma), then w * h uint8 (the Scoring Tone); null with *why set
uint8_t *mw_target_crop(const char *path, int x0, int y0, int x1, int y1, const char **why)
{
    *why = "";
    try {
        const long R[4] = { x0, y0, x1, y1 };
        std::vector<uint16_t> a;
        std::vector<uint8_t> g;
        long w = 0, h = 0;
        target_crop(path, R, a, g, w, h);
        uint8_t *out = (uint8_t *)malloc(8 + a.size() * 3);
        if (!out)
            throw std::bad_alloc();
        const int32_t wh[2] = { (int32_t)w, (int32_t)h };
        memcpy(out, wh, 8);
        memcpy(out + 8, a.data(), a.size() * 2);
        memcpy(out + 8 + a.size() * 2, g.data(), g.size());
        return out;
    } catch (const Unavailable &e) { // as debugpack.target_crops: the exception's class name, then its text
        static std::string s;
        s = "Unavailable: " + e.why;
        *why = s.c_str();
    } catch (const LibFailed &e) {
        static std::string s;
        s = e.why;
        *why = s.c_str();
    } catch (...) {
        *why = "out of memory";
    }
    return nullptr;
}

char *mw_frame_raw(const char *path, int single, int x0, int y0, int x1, int y1, double iso, const char **why)
{
    *why = "";
    g_dbg.start();
    try {
        Json J;
        if (single) {
            const long box[4] = { x0, y0, x1, y1 };
            Json K;
            try {
                if (box[2] <= box[0] || box[3] <= box[1])
                    throw Unavailable{ "the camera recorded no AF area on this frame" };
                raw_columns(K, path, box, iso);
            } catch (const Unavailable &u) {
                K = Json();
                fail_columns(K, u.why);
            } catch (const LibFailed &u) {
                K = Json();
                fail_columns(K, u.why);
            }
            K.str("raw_gv", GATE_V);
            return K.done();
        }
        return J.done();
    } catch (const std::bad_alloc &) {
        *why = "out of memory";
    } catch (...) {
        *why = "the RAW step failed";
    }
    return nullptr;
}

// debug readings in the RAW columns (dbg_*: stage hashes and timings; web/tests and scratch scripts only)
void mw_frame_debug(int on) { g_dbg.on = on != 0; }

} // extern "C"
