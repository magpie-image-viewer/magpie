// SPDX-License-Identifier: GPL-3.0-or-later
// web/engine/score.cpp - the Fusion Score of a folder table in the browser engine (step 3 of
// notes/2026-12-07-browser-port-spike.md): rawgate.score_frames with what it calls (framenoise.resolve, row_sn_ref,
// emptytarget.decide / detail_snr, cutofflib.coarse_z, cppmodel.scoring_box with diffraction.lib_row / tile75,
// merged.burst_explain's main path and J5, levelv3.level_of with every part on: MAGPIE_LEVEL v3, the default). Plain
// C++17, no library: the caller (web/app/score.js, web/tests/score_check.py) gives one row of doubles a frame in the
// order of FIELDS (mw_score_fields), NaN for a missing value or Python's None, strings already coded, and gets one JSON
// object a frame (the scored columns, the why texts as codes). Float64 throughout as Python's scalars and numpy's
// float64 arrays, with numpy's sum order (pairwise), cumsum (in order) and interp; classify in float32 as cppmodel.
// libm (exp, log, log2, pow, hypot) may differ from numpy's SIMD loops and Python's math.hypot by an ulp.
#include "json.h"
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <map>
#include <climits>
#include <cmath>
#include <cstdlib>
#include <string>
#include <tuple>
#include <vector>

namespace {

const double NaN = NAN;
inline bool fin(double v) { return std::isfinite(v); }
inline bool has(double v) { return !std::isnan(v); } // not None (the caller writes None as NaN)

// ---- numpy ----
double pw_sum(const double *a, long n) // numpy's pairwise float64 add.reduce (without the identity)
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

double np_median(std::vector<double> v) // numpy.median of a finite list: the middle value, or the mean of the two
{
    std::sort(v.begin(), v.end());
    const size_t n = v.size();
    if (n % 2)
        return v[n / 2];
    return (v[n / 2 - 1] + v[n / 2]) / 2.0;
}

// numpy.interp of one x (compiled_base.c arr_interp, no precomputed slopes as len(x) < len(xp)): xp non-decreasing
double np_interp(double x, const double *xp, const double *fp, int n)
{
    if (std::isnan(x))
        return x;
    if (x > xp[n - 1])
        return fp[n - 1];
    if (x < xp[0])
        return fp[0];
    int j = (int)(std::upper_bound(xp, xp + n, x) - xp) - 1; // xp[j] <= x < xp[j + 1]
    if (j == n - 1 || xp[j] == x)
        return fp[j];
    const double slope = (fp[j + 1] - fp[j]) / (xp[j + 1] - xp[j]);
    double r = slope * (x - xp[j]) + fp[j];
    if (std::isnan(r)) {
        r = slope * (x - xp[j + 1]) + fp[j + 1];
        if (std::isnan(r) && fp[j] == fp[j + 1])
            r = fp[j];
    }
    return r;
}

// ---- constants (Python's values, hex for the bit pattern; web/tests/score_check.py compares mw_score_consts) ----
const double D_PIX = 0.9, BETA = 0.12, KD = 0.6, KD_LIM = 0.80 / 1.9;
const double BANDS[3] = { 74.0, 45.0, 28.0 };
const double S0 = 2.10038161277771;
const double SN_CLIP = 0x1.1e0dc724bd422p+3;
const double Z_F_MIN = 3.0, X_NYQ = 2.0, C_REF = 2.5;
const double EW_PIN = -0x1.5269e12f346e2p+0; // log2(0.40)
const double CUT_PIN = 0.0078125, CZC_PIN = 0.5, F_FINE = 0.08;
const double RD_Z = 0x1.87a3fc460f59bp-1, RD_X_FLOOR = 0x1.0bb6c34d81502p-1, RD_LN_MAX = 2.0, RD_CZC = 1.25;
const double CAP_S = 73.9;
// the model version the browser's Library View rows name (merged.MODEL_V with the default level v3 parts)
const char *const MODEL_V = "merged38+v3:split,content,ew,smear,unmeas,diffr,rd";
const int NG = 750; // U_GRID = numpy.arange(-0.5, 7.0, 0.01)

struct Line {
    double a, b, c0, c1, sg0, sg1, g, hi; // g: the content term (0 none); hi: Box Edges' ceiling (NaN none)
};
const Line BE = {
    1.995354544212438, 0.29642256825403074, -0.1982728679403048, 0.0, 0.32436398517133147, 0.05035188373333874, 0.0,
    3.4990682074917903
};
const Line CUT1 = { 1.4697853917434913,  0.48438870402318834, 0.0, 0.21842788413508704,
                    0.42541337696687614, 0.20519755110294405, 0.0, NAN };
const Line CUT2 = { 2.1842671950672043,  0.34715979833584454, 0.0, 0.0, 0.4098379109983509,
                    0.10459470308609604, -1.9132511340355833, NAN };
const Line RD = {
    -0.2888694650654835, 0.06879797989547626, 0.09391046608032859, 0.0, 0.7285670898857726, 0.0, 0.0, NAN
};
const Line EW = { 0.08759491878892721, 0.458163977485303, 0.0, 0.0, 0.6233578431992038, 0.06940540096546366, 0.0, NAN };

// merged
const double AIRY_UM = 0.958, SN_MAX = 13.1123, K_SLOPE = 2.5222947846108834;
const double MAIN_S0 = 2.10038161277771, MAIN_LO = -0.21091073250140494, MAIN_HI = 2.0894913287535988;
const double J5_BIAS = 0.6373714004698584, J5_CUT0 = 0.82, J5_CUT1 = 0.45;
const double J5_T[2][4] = { { 0.500094056499563, 0.6306270168165563, 0.555512697112649, 0.33875750185425996 },
                            { 1.122098881064105, 0.2510221004486084, 0.2491321812058849, 0.06118594969170665 } };
const double MB_MOTION_THRESH = 0.20;
// rawgate / framenoise / emptytarget / cutofflib / diffraction / cppmodel
const double SN_REF_FRAC = 0.08262460383978454, SN_REF_K = 30.328909648326253;
const double CONTAM_MIN = 0.97, SE_MAX = 0.05, LINE_SE_MAX = 0.25;
const int MIN_BINS = 3;
const double K_SD = 3.0, C_MIN = 0.010, Z_FLOOR = 0.3;
const double F_MAX = 0.25, F_COARSE = 0.03;
const int CUT_BINS = 40;
const double GAUSS_K = 0.42, LAMBDA_MID_UM = 0.55, PREFILTER_VAR = 0.25;
const double TWO_PI = 2 * M_PI;
const float M_B0 = -0.76648f, M_BES = 122.11794f, M_BES2 = -127.61960f, M_BOB = -0.81939f, M_OBMISS = -0.96942f;
const float M_TSHARP = 0.80f, M_TLIKELY = 0.50f;

double S0_PX() { return std::hypot(0.5, 0.29); }

std::vector<double> &grid()
{
    static std::vector<double> u;
    if (u.empty()) { // numpy's DOUBLE_fill: start + i * (x[1] - x[0])
        u.resize(NG);
        u[0] = -0.5;
        u[1] = -0.5 + 0.01;
        const double d = u[1] - u[0];
        for (int i = 2; i < NG; i++)
            u[i] = -0.5 + i * d;
    }
    return u;
}

// ---- levelv3 ----
double erf_as(double x) // _erf: Abramowitz-Stegun 7.1.26
{
    const double s = x > 0 ? 1.0 : x < 0 ? -1.0 : x; // numpy.sign (0 and NaN stay)
    const double a = std::fabs(x);
    const double t = 1.0 / (1.0 + 0.3275911 * a);
    const double y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) *
                             t * std::exp(-a * a);
    return s * y;
}
double norm_logcdf(double z) // _norm_logcdf of one value
{
    if (z < -5)
        return -0.5 * z * z - std::log(-z) - 0.5 * std::log(2 * M_PI);
    return std::log(std::max(0.5 * (1 + erf_as(z / std::sqrt(2.0))), 1e-300));
}
double drift(const Line &k, double ln)
{
    const double p = std::max(0.0, ln);
    return k.c0 * p + k.c1 * p * p;
}
double sigma(const Line &k, double ln)
{
    const double p = std::max(0.0, ln);
    return std::max(0.05, std::sqrt(k.sg0 * k.sg0 + (k.sg1 * p) * (k.sg1 * p)));
}
double lg(double v) { return (has(v) && v > 0) ? -std::log2(v) : NaN; } // _lg: None as NaN

struct LvIn { // level_of's dict f (box_src 'raw')
    double fa_tile75, raw_cut, sn_ref, airy, tdf, ew_s, c_zc, z2;
};
static_assert(sizeof(LvIn) == 64, "LvIn: eight doubles");
struct LvOut {
    int state; // 0 measured, 1 blur-evidenced, 2 noise-limited, 3 not-measurable
    double S, u, u1, u2, ue, u_lim, ln;
    bool capped;
};
const char *STATES[4] = { "measured", "blur-evidenced", "noise-limited", "not-measurable" };

double rd_x(const LvIn &f) // x of RAW Detail, NaN for None
{
    if (!has(f.z2))
        return NaN;
    if (has(lg(f.fa_tile75)))
        return NaN;
    if (has(f.c_zc) && f.c_zc >= RD_CZC)
        return NaN;
    return -f.z2;
}

// posterior median over U_GRID, NaN for None; floor: log2 u_floor or NaN
double posterior(const LvIn &f, const Line &cut, double ln, double floor)
{
    const std::vector<double> &U = grid();
    static double logp[NG], mu[NG];
    for (int i = 0; i < NG; i++)
        logp[i] = 0.0;
    bool used = false;
    for (int r = 0; r < 2; r++) {
        const bool is_cut = r == 1;
        const double x = is_cut ? lg(f.raw_cut) : lg(f.fa_tile75);
        if (!has(x))
            continue;
        const Line &k = is_cut ? cut : BE;
        const double dr = drift(k, ln);
        for (int i = 0; i < NG; i++)
            mu[i] = k.a + k.b * U[i] + dr;
        if (is_cut && k.g != 0) {
            if (!has(f.c_zc))
                continue;
            const double gc = k.g * (f.c_zc - C_REF);
            for (int i = 0; i < NG; i++)
                mu[i] = mu[i] + gc;
        }
        const double sd = sigma(k, ln);
        if (is_cut && x <= X_NYQ + 1e-9) {
            for (int i = 0; i < NG; i++)
                logp[i] = logp[i] + norm_logcdf((X_NYQ - mu[i]) / sd);
        } else if (!is_cut && x >= k.hi - 1e-9) {
            for (int i = 0; i < NG; i++)
                logp[i] = logp[i] + norm_logcdf((mu[i] - k.hi) / sd);
        } else {
            const double c = std::log(sd * std::sqrt(2 * M_PI));
            for (int i = 0; i < NG; i++) {
                const double t = (x - mu[i]) / sd;
                logp[i] = logp[i] + (-0.5 * (t * t) - c);
            }
        }
        used = true;
    }
    if (has(floor)) {
        const double sd = sigma(EW, ln);
        for (int i = 0; i < NG; i++)
            logp[i] = logp[i] + norm_logcdf(EW.b * (floor - U[i]) / sd);
    }
    const double xr = rd_x(f);
    if (has(xr) && used) {
        const double sd = sigma(RD, ln);
        const double dr = RD.c0 * std::max(0.0, std::min(ln, RD_LN_MAX)) +
                          RD.c1 * std::max(0.0, std::min(ln, RD_LN_MAX)) * std::max(0.0, std::min(ln, RD_LN_MAX));
        if (xr < RD_X_FLOOR - 1e-9) {
            const double c = std::log(sd * std::sqrt(2 * M_PI));
            for (int i = 0; i < NG; i++) {
                const double t = (xr - (RD.a + RD.b * U[i] + dr)) / sd;
                logp[i] = logp[i] + (-0.5 * (t * t) - c);
            }
        } else
            for (int i = 0; i < NG; i++)
                logp[i] = logp[i] + norm_logcdf(((RD.a + RD.b * U[i] + dr) - RD_X_FLOOR) / sd);
    }
    if (!used)
        return NaN;
    double mx = logp[0];
    for (int i = 1; i < NG; i++)
        mx = std::max(mx, logp[i]); // numpy max: NaN wins, none here
    static double p[NG], cs[NG];
    for (int i = 0; i < NG; i++)
        p[i] = std::exp(logp[i] - mx);
    const double s = np_sum(p, NG);
    double acc = 0;
    for (int i = 0; i < NG; i++) {
        p[i] /= s;
        acc = i ? acc + p[i] : p[i];
        cs[i] = acc;
    }
    return np_interp(0.5, cs, U.data(), NG);
}

double edge_width_u(const LvIn &f, double ln)
{
    const double ew = f.ew_s;
    if (!(has(ew) && ew != 0 && ew > 0 && has(f.tdf) && std::pow(10.0, f.tdf) >= Z_F_MIN))
        return NaN;
    return (std::max(std::log2(ew), EW_PIN) - EW.a - drift(EW, ln)) / EW.b;
}
double u_floor(double airy) { return std::log2(std::hypot(D_PIX, KD * airy)); }
double limit(double airy, double ln) { return std::log2(std::hypot(D_PIX, KD_LIM * airy)) + BETA * std::max(0.0, ln); }

LvIn gate(LvIn f) // the PIN guard and the Texture Width Gate (every part on)
{
    double cut = f.raw_cut;
    if (has(cut) && cut <= CUT_PIN * (1 + 1e-9)) {
        if (!has(f.c_zc) || f.c_zc < CZC_PIN) {
            f.raw_cut = NaN;
            cut = NaN;
        }
    }
    if (has(cut) && cut < F_FINE && !has(lg(f.fa_tile75)) && has(f.ew_s))
        f.ew_s = NaN;
    return f;
}

LvOut level_of(LvIn f0, bool smear)
{
    const LvIn f = gate(f0);
    LvOut o;
    o.ln = std::log2(f.sn_ref / S0);
    const double ln = o.ln;
    o.u1 = posterior(f, CUT1, ln, NaN);
    o.u2 = posterior(f, CUT2, ln, NaN);
    double ue = edge_width_u(f, ln);
    const double zf = has(f.tdf) ? std::pow(10.0, f.tdf) : 0.0;
    if (zf >= Z_F_MIN)
        o.state = 0;
    else if (!smear && !has(ue) && !has(f.raw_cut))
        o.state = 3;
    else
        o.state = f.sn_ref > SN_CLIP ? 2 : 1;
    const double airy = (has(f.airy) && f.airy != 0) ? f.airy : 0.0; // airy or 0.0
    double u = o.u2;
    if (has(ue)) {
        const double uf = u_floor(airy);
        ue = std::max(ue, uf);
        if (f.ew_s <= 0.40 + 1e-9)
            u = !has(o.u2) ? ue : std::min(posterior(f, CUT2, ln, uf), ue);
        else
            u = !has(o.u2) ? ue : std::min(o.u2, ue);
    }
    o.ue = ue;
    o.u = u;
    o.u_lim = limit(airy, ln);
    o.S = NaN;
    o.capped = false;
    if (has(u) && (o.state == 0 || o.state == 1)) {
        o.S = 100.0 * std::pow(2.0, -std::max(0.0, u - o.u_lim));
        o.capped = smear;
        if (o.capped)
            o.S = std::min(o.S, CAP_S);
        if (smear)
            o.S = std::max(o.S, BANDS[2]);
    }
    return o;
}

// ---- levelv3.breakdown: the composition of one frame's S (display only, the Library View's rows) ----
std::string fmt(const char *f, double v)
{
    char b[64];
    snprintf(b, sizeof b, f, v);
    return b;
}
// gate() with the reasons of what it left out (levelv3.gate's why: PIN_WHY, TWG_WHY)
LvIn gate_why(LvIn f, std::string &cut_why, std::string &ew_why)
{
    double cut = f.raw_cut;
    if (has(cut) && cut <= CUT_PIN * (1 + 1e-9) && (!has(f.c_zc) || f.c_zc < CZC_PIN)) {
        f.raw_cut = NaN, cut = NaN;
        cut_why =
            "left out: the cutoff sits at its lowest-bin floor (1/128 c/px) with too little coarse content (c_zc < "
            "0.5) for the content line";
    }
    // (merged_inputs gives ew_s as a float, NaN when missing, never None: Python's "is not None" holds for every frame)
    if (has(cut) && cut < F_FINE && !has(lg(f.fa_tile75))) {
        f.ew_s = NaN;
        ew_why =
            "left out: a texture-only target whose Spectral Cutoff lies below the fine band (0.08 c/px), where the "
            "edge width reads";
    }
    return f;
}
// levelv3.rd_x with its reason (every part on)
double rd_x_why(const LvIn &f, std::string &why)
{
    if (!has(f.z2)) {
        why = "no RAW Detail reading";
        return NaN;
    }
    if (has(lg(f.fa_tile75))) {
        why = "not used: the target has edges (Box Edges reads); RAW Detail runs on plain targets only";
        return NaN;
    }
    if (has(f.c_zc) && f.c_zc >= RD_CZC) {
        why = "not used: the target has coarse content (c_zc " + fmt("%.2f", f.c_zc) +
              " >= 1.25); RAW Detail runs on plain targets only";
        return NaN;
    }
    if (-f.z2 >= RD_X_FLOOR - 1e-9) {
        why = "at its floor (z2 <= 0.3): enters censored, P(z2 at or below the floor | u)";
        return -f.z2;
    }
    if (f.z2 < RD_Z) {
        why = "not detected (z2 " + fmt("%.1f", std::pow(10.0, f.z2)) + " below 3 null sd, " +
              fmt("%.2f", std::pow(10.0, RD_Z)) + "): its value still enters";
        return -f.z2;
    }
    why = "";
    return -f.z2;
}
// levelv3._line_ll at one u: kind 0 Box Edges, 1 cutoff, 2 RAW Detail, 3 the floor of the RAW Edge Width (x = log2 u_floor)
double line_ll(int kind, double x, double ln, const LvIn &f, double u)
{
    if (kind == 3)
        return norm_logcdf(EW.b * (x - u) / sigma(EW, ln));
    if (kind == 2) {
        const double l = std::max(0.0, std::min(ln, RD_LN_MAX));
        const double mu = RD.a + RD.b * u + (RD.c0 * l + RD.c1 * l * l), sd = sigma(RD, ln);
        if (x < RD_X_FLOOR - 1e-9)
            return -0.5 * ((x - mu) / sd) * ((x - mu) / sd) - std::log(sd * std::sqrt(2 * M_PI));
        return norm_logcdf((mu - RD_X_FLOOR) / sd);
    }
    const Line &k = kind == 0 ? BE : CUT2;
    double mu = k.a + k.b * u + drift(k, ln);
    if (kind == 1 && k.g != 0)
        mu = mu + k.g * (f.c_zc - C_REF);
    const double sd = sigma(k, ln);
    if (kind == 1 && x <= X_NYQ + 1e-9)
        return norm_logcdf((X_NYQ - mu) / sd);
    if (kind == 0 && x >= k.hi - 1e-9)
        return norm_logcdf((mu - k.hi) / sd);
    return -0.5 * ((x - mu) / sd) * ((x - mu) / sd) - std::log(sd * std::sqrt(2 * M_PI));
}
struct BdRow {
    double w = NaN, c = NaN, m = NaN, sd_u = NaN; // NaN: None
    bool censored = false, used = false;
    std::string why;
};
struct Bd {
    LvOut lv;
    double base, noise, cap = 0.0, rest = 0.0, total = NaN;
    std::string binding; // '' None
    BdRow r[4]; // be, cut, ew, rd (the dict order of the Python rows)
};
Bd breakdown(const LvIn &f0, bool smear)
{
    std::string cw, ew;
    const LvIn f = gate_why(f0, cw, ew);
    Bd o;
    o.lv = level_of(f, smear);
    const double ln = o.lv.ln, a = (has(f.airy) && f.airy != 0) ? f.airy : 0.0;
    o.base = std::log2(std::hypot(D_PIX, KD_LIM * a));
    o.noise = BETA * std::max(0.0, ln);
    BdRow &be = o.r[0], &cut = o.r[1], &ewr = o.r[2], &rd = o.r[3];
    const double xb = lg(f.fa_tile75);
    double xc = lg(f.raw_cut);
    if (has(xb))
        be.sd_u = sigma(BE, ln) / BE.b, be.censored = xb >= BE.hi - 1e-9;
    else
        be.why = "no Box Edges reading";
    if (has(xc) && has(f.c_zc))
        cut.sd_u = sigma(CUT2, ln) / CUT2.b, cut.censored = xc <= X_NYQ + 1e-9;
    else {
        cut.why = !cw.empty() ? cw
                  : !has(xc)  ? "no Spectral Cutoff reading"
                              : "no coarse band: the cutoff line needs it";
        xc = NaN;
    }
    std::string rwhy;
    const double xr = rd_x_why(f, rwhy);
    rd.why = rwhy;
    if (has(xr))
        rd.sd_u = sigma(RD, ln) / RD.b, rd.censored = xr >= RD_X_FLOOR - 1e-9;
    const double ue = o.lv.ue;
    if (!has(ue))
        ewr.why = !ew.empty() ? ew : "not used: no reading, or the fine band is not detected (z_f < 3)";
    if (!has(o.lv.S) || !has(o.lv.u))
        return o;
    const double u = o.lv.u;
    const bool at_floor = has(ue) && f.ew_s <= 0.40 + 1e-9;
    if (has(ue) && std::fabs(u - ue) <= 1e-12) {
        o.binding = "ew";
        ewr.w = 1.0, ewr.c = o.base - ue, ewr.m = ue, ewr.sd_u = sigma(EW, ln) / EW.b, ewr.censored = at_floor;
        ewr.used = true;
        for (int k : { 0, 1, 3 })
            if (has(o.r[k].sd_u))
                o.r[k].w = 0.0, o.r[k].c = 0.0,
                o.r[k].why = "not used: the RAW Edge Width reads sharper, u = min(u2, ue)";
    } else {
        o.binding = at_floor ? "ew-floor" : "post";
        if (has(ue) && !at_floor)
            ewr.w = 0.0, ewr.c = 0.0, ewr.m = ue, ewr.why = "not used: the posterior u2 reads sharper, u = min(u2, ue)";
        struct T {
            int key, kind;
            double x;
        };
        std::vector<T> terms;
        if (has(be.sd_u))
            terms.push_back({ 0, 0, xb });
        if (has(xc))
            terms.push_back({ 1, 1, xc });
        if (has(xr) && !terms.empty())
            terms.push_back({ 3, 2, xr });
        if (at_floor) {
            terms.push_back({ 2, 3, u_floor(a) });
            ewr.censored = true, ewr.sd_u = sigma(EW, ln) / EW.b;
        }
        const double h = 0.02;
        std::vector<double> i2s, ms;
        for (const T &t : terms) {
            const double l0 = line_ll(t.kind, t.x, ln, f, u - h), l1 = line_ll(t.kind, t.x, ln, f, u),
                         l2 = line_ll(t.kind, t.x, ln, f, u + h);
            const double s = (l2 - l0) / (2 * h), i2 = std::max(1e-6, -(l2 - 2 * l1 + l0) / (h * h));
            i2s.push_back(i2), ms.push_back(u + s / i2);
        }
        double tot = 0.0;
        for (double i2 : i2s)
            tot += i2;
        std::vector<double> ws;
        for (double i2 : i2s)
            ws.push_back(tot > 0 ? i2 / tot : 0.0);
        double ubar = 0.0;
        for (size_t j = 0; j < terms.size(); j++)
            ubar += ws[j] * ms[j];
        for (size_t j = 0; j < terms.size(); j++) {
            BdRow &q = o.r[terms[j].key];
            const bool cen = q.censored || terms[j].key == 2;
            q.w = ws[j], q.c = ws[j] * (o.base - u) + ws[j] * (ubar - ms[j]), q.m = cen ? NaN : ms[j], q.used = true;
        }
    }
    double cs = 0.0;
    for (const BdRow &q : o.r)
        if (has(q.c))
            cs += q.c;
    o.rest = (o.base - u) - cs;
    o.total = o.base + o.noise - u;
    const double s_pre = 100.0 * std::pow(2.0, -std::max(0.0, u - o.lv.u_lim));
    if (o.lv.S != s_pre && o.lv.S > 0)
        o.cap = std::log2(o.lv.S / s_pre);
    return o;
}
std::string bd_json(const Bd &o)
{
    mw::Json J;
    J.num("base", o.base), J.num("noise", o.noise), J.num("cap", o.cap), J.num("rest", o.rest), J.num("total", o.total);
    if (o.binding.empty())
        J.raw("binding", "null");
    else
        J.str("binding", o.binding);
    J.num("lv_u", o.lv.u), J.num("lv_ln", o.lv.ln), J.num("lv_S", o.lv.S);
    static const char *K[4] = { "be", "cut", "ew", "rd" };
    std::string rows = "{";
    for (int k = 0; k < 4; k++) {
        mw::Json R;
        const BdRow &q = o.r[k];
        R.num("w", q.w), R.num("c", q.c), R.num("m", q.m), R.num("sd_u", q.sd_u);
        R.boolean("censored", q.censored), R.boolean("used", q.used), R.str("why", q.why);
        char *t = R.done();
        rows += std::string(k ? "," : "") + "\"" + K[k] + "\":" + t;
        free(t);
    }
    J.raw("rows", rows + "}");
    char *t = J.done();
    std::string s(t);
    free(t);
    return s;
}

// ---- the row inputs ----
// clang-format off
#define SCORE_FIELDS(X) \
    X(burst) X(single) X(cpp) X(hold) X(gate) X(rb_rc) X(iso) X(model_id) X(shutter_id) X(raw_nbits) X(craw) X(fnum) \
    X(raw_a) X(raw_a_se) X(raw_bins) X(raw_mw) X(raw_bg) X(raw_contam) X(raw_full) X(fn_a) X(fn_step) \
    X(rb_es_c50) X(rb_es_n50) X(rb_ob_q25) X(rb_ob_med) X(rb_ob_n) X(rb_tiles_c) X(rb_hf_n) X(rb_tx_ok) X(rb_p_tex) \
    X(rb_es_q75_2p) X(lib_es_c50) X(lib_es_n50) X(lib_ob_q25) X(lib_ob_med) X(lib_ob_n) X(lib_tiles_c) X(lib_hf_n) \
    X(lib_tx_ok) X(lib_p_tex) X(lib_es_q75_2p) X(fl) X(fd_mm) X(sensor_diag) X(img_w) X(img_h) X(raw_ew_x) X(raw_ew_s) \
    X(ew_state) X(box_mb) X(dirs_min) X(blur_px) X(lum_z2_log10) X(raw_cut) X(td_n)
// clang-format on
#define X_ENUM(n) F_##n,
enum Field { SCORE_FIELDS(X_ENUM) F_TD0, F_CX_N = F_TD0 + 11, F_CX0, NFIELDS = F_CX0 + 2 * CUT_BINS };
#define X_NAME(n) #n,
const char *NAMES[] = { SCORE_FIELDS(X_NAME) };
// gate: 0 unset, 1 on, 2 off, 3 fail; ew_state: 0 other, 1 edge, 2 texture; craw / model_id / shutter_id: -1 None;
// td_n: 0 (None), 9 or 11 numbers of raw_td in td0..td10; cx_n: 0 (None) or 1 (raw_cx's S in cx0..cx39, V in cx40..cx79);
// dirs_min: Python's min of box_es_dirs (NaN: none or not parsed)

struct Row {
    const double *v;
    double operator[](int k) const { return v[k]; }
};

// ---- framenoise ----
double rel_se(double a, double a_se, double m_w, double b_g)
{
    const double den = a * m_w + b_g;
    return fin(den) && den > 0 ? a_se * m_w / den : INFINITY;
}
bool int_ge(double n, int k) { return fin(n) && (double)(long long)n >= k; } // int(n) >= k, a NaN or inf fails
bool own_ok(const Row &r)
{
    const double a = r[F_raw_a];
    return fin(a) && a > 0 && int_ge(r[F_raw_bins], MIN_BINS) && r[F_raw_contam] >= CONTAM_MIN &&
           rel_se(a, r[F_raw_a_se], r[F_raw_mw], r[F_raw_bg]) <= SE_MAX;
}
bool line_ok(const Row &r)
{
    const double a = r[F_raw_a];
    return fin(a) && a > 0 && int_ge(r[F_raw_bins], MIN_BINS) && r[F_raw_a_se] / a <= LINE_SE_MAX;
}
long third(double n) { return fin(n) && n > 0 ? (long)std::nearbyint(6 * std::log2(n)) : LONG_MIN; } // LONG_MIN: None
// keys: doubles compared by value (a NaN never equals: Python keeps distinct NaN objects apart)
typedef std::tuple<double, double, double, double, double> Base; // model, iso, shutter, nbits, craw
Base base_of(const Row &r) { return Base(r[F_model_id], r[F_iso], r[F_shutter_id], r[F_raw_nbits], r[F_craw]); }
bool key_eq(const Base &a, const Base &b) { return a == b; }

const int STEP_FRAME = 1, STEP_POOL = 2, STEP_SLOPE = 3, STEP_NONE = 4;

// framenoise.resolve over the rows with raw_gate on, in table order
void resolve(const std::vector<Row> &recs, std::vector<double> &a_used, std::vector<int> &step)
{
    const size_t n = recs.size();
    std::vector<bool> ok(n);
    struct Pool {
        Base b;
        long f;
        std::vector<double> a;
    };
    struct Scaled {
        Base b;
        std::vector<std::pair<long, std::vector<std::pair<double, double>>>> by_f; // insertion order
    };
    struct Slope {
        double model, nbits;
        std::vector<double> s;
    };
    std::vector<Pool> pools;
    std::vector<Scaled> scaled;
    std::vector<Slope> slopes;
    for (size_t i = 0; i < n; i++) {
        const Row &r = recs[i];
        ok[i] = own_ok(r);
        if (!ok[i])
            continue;
        const Base b = base_of(r);
        const long f = third(r[F_fnum]);
        const double a = r[F_raw_a];
        auto p = std::find_if(pools.begin(), pools.end(), [&](const Pool &q) { return key_eq(q.b, b) && q.f == f; });
        if (p == pools.end())
            pools.push_back({ b, f, { a } });
        else
            p->a.push_back(a);
        auto s = std::find_if(scaled.begin(), scaled.end(), [&](const Scaled &q) { return key_eq(q.b, b); });
        if (s == scaled.end()) {
            scaled.push_back({ b, {} });
            s = scaled.end() - 1;
        }
        auto g = std::find_if(s->by_f.begin(), s->by_f.end(), [&](const auto &q) { return q.first == f; });
        if (g == s->by_f.end())
            s->by_f.push_back({ f, { { a, r[F_raw_bg] } } });
        else
            g->second.push_back({ a, r[F_raw_bg] });
        if (r[F_iso] > 0) {
            auto l = std::find_if(slopes.begin(), slopes.end(), [&](const Slope &q) {
                return q.model == r[F_model_id] && q.nbits == r[F_raw_nbits];
            });
            if (l == slopes.end())
                slopes.push_back({ r[F_model_id], r[F_raw_nbits], { a / r[F_iso] } });
            else
                l->s.push_back(a / r[F_iso]);
        }
    }
    a_used.assign(n, NaN);
    step.assign(n, STEP_NONE);
    for (size_t i = 0; i < n; i++) {
        const Row &r = recs[i];
        if (ok[i]) {
            a_used[i] = r[F_raw_a], step[i] = STEP_FRAME;
            continue;
        }
        const Base b = base_of(r);
        const long f = third(r[F_fnum]);
        auto p = std::find_if(pools.begin(), pools.end(), [&](const Pool &q) { return key_eq(q.b, b) && q.f == f; });
        if (p != pools.end()) {
            a_used[i] = np_median(p->a), step[i] = STEP_POOL;
            continue;
        }
        double v = NaN; // _scaled
        auto s = std::find_if(scaled.begin(), scaled.end(), [&](const Scaled &q) { return key_eq(q.b, b); });
        const double bg = r[F_raw_bg];
        if (s != scaled.end() && fin(bg) && bg > 0 && !s->by_f.empty()) {
            const std::vector<std::pair<double, double>> *rows = nullptr;
            if (f == LONG_MIN) { // the largest pool, the first on a tie
                size_t best = 0;
                for (size_t k = 1; k < s->by_f.size(); k++)
                    if (s->by_f[k].second.size() > s->by_f[best].second.size())
                        best = k;
                rows = &s->by_f[best].second;
            } else { // the nearest f-number; the larger pool, then the smaller index, on a tie
                long bd = 0, bn = 0, bg3 = 0;
                for (const auto &q : s->by_f) {
                    if (q.first == LONG_MIN)
                        continue;
                    const long d = std::labs(q.first - f), ln = (long)q.second.size();
                    if (!rows || std::make_tuple(d, -ln, q.first) < std::make_tuple(bd, -bn, bg3))
                        rows = &q.second, bd = d, bn = ln, bg3 = q.first;
                }
            }
            if (rows) {
                std::vector<double> as, bs;
                for (const auto &x : *rows) {
                    as.push_back(x.first);
                    if (fin(x.second) && x.second > 0)
                        bs.push_back(x.second);
                }
                if (!bs.empty())
                    v = np_median(as) * std::sqrt(bg / np_median(bs));
            }
        }
        if (fin(v) && v > 0) {
            a_used[i] = v, step[i] = STEP_POOL;
            continue;
        }
        auto l = std::find_if(slopes.begin(), slopes.end(),
                              [&](const Slope &q) { return q.model == r[F_model_id] && q.nbits == r[F_raw_nbits]; });
        if (l != slopes.end())
            a_used[i] = np_median(l->s) * r[F_iso], step[i] = STEP_SLOPE;
    }
}

// rawgate.noise_of with raw_a_used / raw_step written
double noise_of(const Row &r, double a_used, int st)
{
    if (fin(a_used) && (st == STEP_FRAME || st == STEP_POOL || st == STEP_SLOPE))
        return a_used;
    return own_ok(r) ? r[F_raw_a] : NaN;
}
double sn_ref_of(double a, double b, double full)
{
    if (!(fin(a) && fin(b) && fin(full) && a > 0 && b >= 0 && full > 0))
        return NaN;
    const double m = SN_REF_FRAC * full;
    return SN_REF_K * std::sqrt(a * m + b) / m;
}
double row_sn_ref(const Row &r, double a_used, int st)
{
    double a = noise_of(r, a_used, st);
    if (!fin(a) && line_ok(r))
        a = r[F_raw_a];
    return sn_ref_of(a, r[F_raw_bg], r[F_raw_full]);
}

// ---- emptytarget ----
struct Td {
    bool ok = false;
    double S[3], nb[3], N, kappa, m, m4, s4;
    bool mom = false;
};
Td td_of(const Row &r)
{
    Td t;
    const int n = (int)r[F_td_n];
    if (n != 9 && n != 11)
        return t;
    const double *v = r.v + F_TD0;
    for (int i = 0; i < n; i++)
        if (!fin(v[i]))
            return t;
    t.ok = true;
    for (int k = 0; k < 3; k++)
        t.S[k] = v[k], t.nb[k] = (double)(long long)v[3 + k];
    t.N = v[6], t.kappa = v[7], t.m = v[8];
    if (n == 11)
        t.mom = true, t.m4 = v[9], t.s4 = v[10];
    return t;
}
double noise_var(const Td &t, double a, double b)
{
    double m4 = t.m4, s4 = t.s4;
    if (!t.mom)
        m4 = std::max(t.m, 0.0), s4 = m4 * m4;
    return std::sqrt(std::max(a * a * s4 + 2.0 * a * b * m4 + b * b, 0.0));
}
// decide: state 0 '', 1 empty, 2 noisy
int decide(const Td &t, double a, double b, double &L, double &U)
{
    L = U = NaN;
    if (!t.ok || !(fin(a) && fin(b)))
        return 0;
    const double s2 = noise_var(t, a, b);
    L = U = 0.0;
    if (t.m > 0)
        for (int k = 0; k < 3; k++) {
            if (t.nb[k] == 0 || !fin(t.S[k]))
                continue;
            const double sd = t.kappa * s2 * std::sqrt(t.nb[k]) / t.N;
            L = std::max(L, std::sqrt(std::max(t.S[k] - K_SD * sd, 0.0)) / t.m);
            U = std::max(U, std::sqrt(std::max(t.S[k] + K_SD * sd, 0.0)) / t.m);
        }
    return L >= C_MIN ? 0 : U < C_MIN ? 1 : 2;
}
void detail_snr(const Td &t, double a, double b, double &tdm, double &tdf)
{
    tdm = tdf = NaN;
    if (!t.ok || !(fin(a) && fin(b)))
        return;
    const double s2 = noise_var(t, a, b);
    double o[2];
    for (int k = 1; k < 3; k++) {
        const double sd = t.kappa * s2 * std::sqrt(std::max(t.nb[k], 1.0)) / t.N;
        o[k - 1] = sd > 0 && fin(t.S[k]) ? std::log10(std::max(t.S[k] / sd, Z_FLOOR)) : NaN;
    }
    tdm = o[0], tdf = o[1];
}

// ---- cutofflib.coarse_z ----
double coarse_z(const Row &r)
{
    if (r[F_CX_N] != 1)
        return NaN;
    const double *S = r.v + F_CX0, *V = S + CUT_BINS;
    for (int i = 0; i < 2 * CUT_BINS; i++)
        if (!fin(S[i]))
            return NaN;
    double s[CUT_BINS], v[CUT_BINS];
    int k = 0;
    for (int i = 0; i < CUT_BINS; i++)
        if (((double)i + 0.5) * (F_MAX / CUT_BINS) < F_COARSE)
            s[k] = S[i], v[k] = V[i], k++;
    const double z = np_sum(s, k) / std::sqrt(std::max(np_sum(v, k), 1e-30));
    return z > 0 ? std::log10(z) : NaN;
}

// ---- diffraction ----
double airy_sigma(const Row &r) // terms(r)['sa'], NaN for None
{
    const double n = r[F_fnum], diag = r[F_sensor_diag], w = r[F_img_w], h = r[F_img_h];
    const double pitch = diag > 0 && w > 0 && h > 0 ? 1000.0 * diag / std::hypot(w, h) : NaN;
    if (!(n > 0 && pitch > 0))
        return NaN;
    const double f = r[F_fl], d = r[F_fd_mm];
    double m = 0.0; // optics.magnification: None -> 0
    if (f > 0 && d > 0 && !(d < 4.0 * f))
        m = f / (d - f);
    const double ne = n * (1.0 + m);
    return GAUSS_K * LAMBDA_MID_UM * ne / pitch;
}
// diffraction.terms' flag and N_eff of a row: flag 0 none (no f-number or pitch), 1 abs, 2 abs-m0 (no magnification),
// 3 abs-mhigh (magnification above MHIGH)
int diff_terms(const Row &r, double &ne, double &pitch)
{
    const double n = r[F_fnum], diag = r[F_sensor_diag], w = r[F_img_w], h = r[F_img_h];
    pitch = diag > 0 && w > 0 && h > 0 ? 1000.0 * diag / std::hypot(w, h) : NaN;
    if (!(n > 0 && pitch > 0))
        return 0;
    const double f = r[F_fl], d = r[F_fd_mm];
    const bool known = f > 0 && d > 0 && !(d < 4.0 * f);
    const double m = known ? f / (d - f) : 0.0;
    ne = n * (1.0 + m);
    return !known ? 2 : m > 0.25 ? 3 : 1;
}
// numpy.linspace(lo, hi, n): arange * step + lo, the last value hi
void linspace(double lo, double hi, int n, double *y)
{
    const double step = (hi - lo) / (n - 1);
    for (int i = 0; i < n; i++)
        y[i] = (double)i * step + lo;
    y[n - 1] = hi;
}
// diffraction.band_mean_sq: the ring-weighted mean of the polychromatic MTF^2 over lo..hi
double band_mean_sq(double lo, double hi, double ne, double pitch)
{
    double lam[21], f[201], t[201], m[21];
    linspace(0.45, 0.65, 21, lam);
    linspace(lo, hi, 201, f);
    for (int i = 0; i < 201; i++) {
        for (int j = 0; j < 21; j++) {
            double nu = std::fabs((f[i] / pitch) * lam[j] * ne);
            nu = std::min(std::max(nu, 0.0), 1.0);
            m[j] = (2.0 / M_PI) * (std::acos(nu) - nu * std::sqrt(1.0 - nu * nu));
        }
        const double v = np_sum(m, 21) / 21.0;
        t[i] = v * v * f[i];
    }
    return np_sum(t, 201) / np_sum(f, 201);
}
double round_dec(double x, int d) // Python's round(x, d): the exact binary value rounded half to even, as printf does
{
    char b[64];
    snprintf(b, sizeof b, "%.*f", d, x);
    return strtod(b, nullptr);
}
// diffraction.delta_r2 (n_eff to 0.01, the pitch to 0.001 um)
double delta_r2(double ne, double pitch)
{
    const double n = round_dec(ne, 2), p = round_dec(pitch, 3);
    return std::log10(band_mean_sq(0.15, 0.25, n, p) / band_mean_sq(0.05, 0.10, n, p));
}

double width_fix(double s, double sa, double s_min)
{
    const double mn = std::min(s, s_min);
    return std::sqrt(std::max(s * s - sa * sa, mn * mn));
}
double es_fix(double es, double sa)
{
    if (!(es > 0))
        return es;
    const double w = std::sqrt(std::max(1.0 / (TWO_PI * es * es) - PREFILTER_VAR, 1e-6));
    const double s = width_fix(w, sa, S0_PX());
    return 1.0 / std::sqrt(TWO_PI * (s * s + PREFILTER_VAR));
}
double ob_fix(double ob, double sa) { return ob > 0 ? width_fix(ob, 0.5 * sa, 0.5 * S0_PX()) : ob; }
double tile75(const Row &r, int key)
{
    const double sa = airy_sigma(r), v = r[key];
    return !has(sa) || !fin(v) ? v : es_fix(v, sa);
}

// ---- cppmodel.classify on the corrected widths (prefix rb_ or lib_): p, and nodata ----
struct Cls {
    double p;
    bool nodata;
};
Cls classify(const Row &r, bool raw)
{
    const int o = raw ? 0 : F_lib_es_c50 - F_rb_es_c50; // rb_* and lib_* are in the same order
    const double sa = airy_sigma(r);
    double es_d = r[F_rb_es_c50 + o], es2_d = r[F_rb_es_n50 + o], obq_d = r[F_rb_ob_q25 + o];
    if (has(sa)) {
        es_d = es_fix(es_d, sa), es2_d = es_fix(es2_d, sa);
        obq_d = ob_fix(obq_d, sa);
    }
    const float es = (float)es_d, es2 = (float)es2_d, ob_q25 = (float)obq_d;
    const float hf = (float)r[F_rb_hf_n + o];
    const double tiles = r[F_rb_tiles_c + o];
    if (tiles == 0 && std::isfinite(hf)) {
        const float pt = (float)r[F_rb_p_tex + o];
        if (r[F_rb_tx_ok + o] == 1 && std::isfinite(pt))
            return { (double)pt, false };
        return { NaN, false }; // noedge
    }
    if (!std::isfinite(es) || !std::isfinite(es2))
        return { NaN, true };
    float z = M_B0 + M_BES * es;
    z = z + M_BES2 * es2;
    z = z + (std::isfinite(ob_q25) ? M_BOB * ob_q25 : M_OBMISS);
    const float e = -(double)z < 88.7 ? (float)std::exp(-(double)z) : INFINITY;
    const float p = 1.0f / (1.0f + e);
    return { (double)p, false };
}

// ---- merged ----
bool motion_smear(const Row &r)
{
    const double mb = r[F_box_mb];
    if (fin(mb) && mb >= MB_MOTION_THRESH && r[F_dirs_min] < 0.135)
        return true;
    return fin(r[F_blur_px]) && r[F_blur_px] >= 30.0;
}
double airy_px(const Row &r)
{
    const double n = r[F_fnum], diag = r[F_sensor_diag], w = r[F_img_w], h = r[F_img_h];
    if (!(fin(diag) && fin(w) && fin(h)) || diag <= 0 || w <= 0 || h <= 0)
        return 0.0;
    const double p = diag * 1000.0 / std::hypot(w, h);
    return fin(n) && n != 0 && n > 0 && p != 0 ? AIRY_UM * n / p : 0.0;
}

double num(double v) { return fin(v) ? v : NaN; } // merged._num: None for NaN / inf
double zst(double v, double med, double mu, double sd)
{
    return std::min(6.0, std::max(-6.0, ((fin(v) ? v : med) - mu) / sd));
}

} // namespace

extern "C" {

// the names of the input fields, in order, as a JSON array (td0..td10, cx_n, cx0..cx79 follow td_n)
char *mw_score_fields(void)
{
    std::string s = "[";
    for (const char *n : NAMES)
        s += std::string(s.size() > 1 ? "," : "") + "\"" + n + "\"";
    for (int i = 0; i < 11; i++)
        s += ",\"td" + std::to_string(i) + "\"";
    s += ",\"cx_n\"";
    for (int i = 0; i < 2 * CUT_BINS; i++)
        s += ",\"cx" + std::to_string(i) + "\"";
    s += "]";
    char *p = (char *)malloc(s.size() + 1);
    memcpy(p, s.c_str(), s.size() + 1);
    return p;
}

// level_of of one input f (fa_tile75, raw_cut, sn_ref, airy, tdf, ew_s, c_zc, lum_z2_log10; NaN = None) and smear ->
// out[9]: state (0 measured, 1 blur-evidenced, 2 noise-limited, 3 not-measurable), S, u, u1, u2, ue, u_lim, ln, capped
void mw_level_of(const double *f, int smear, double *out)
{
    const LvIn in = { f[0], f[1], f[2], f[3], f[4], f[5], f[6], f[7] };
    const LvOut o = level_of(in, smear != 0);
    const double v[9] = { (double)o.state, o.S, o.u, o.u1, o.u2, o.ue, o.u_lim, o.ln, o.capped ? 1.0 : 0.0 };
    memcpy(out, v, sizeof v);
}

// levelv3.breakdown of one input f (as mw_level_of) and smear -> JSON: base, noise, cap, rest, total, binding, lv_u, lv_ln,
// lv_S and rows {be, cut, ew, rd: {w, c, m, sd_u, censored, used, why}} (None as null). Display only: the Library View's
// rows (web/app/librows.js) ask for it for one frame at a time
char *mw_breakdown(const double *f, int smear)
{
    const LvIn in = { f[0], f[1], f[2], f[3], f[4], f[5], f[6], f[7] };
    const std::string s = bd_json(breakdown(in, smear != 0));
    char *p = (char *)malloc(s.size() + 1);
    memcpy(p, s.c_str(), s.size() + 1);
    return p;
}

// the grid and constants the check compares with Python's
char *mw_score_consts(void)
{
    mw::Json J;
    std::vector<float> none;
    J.num("D_PIX", D_PIX), J.num("KD_LIM", KD_LIM), J.num("SN_CLIP", SN_CLIP), J.num("EW_PIN", EW_PIN);
    J.num("RD_Z", RD_Z), J.num("RD_X_FLOOR", RD_X_FLOOR), J.num("S0_PX", S0_PX()), J.num("CUT_PIN", CUT_PIN);
    const std::vector<double> &U = grid();
    J.num("grid_sum", np_sum(U.data(), NG));
    J.num("grid_last", U[NG - 1]);
    J.num("grid_1", U[1]);
    // the constants web/app/librows.js shares with this file (it reads them from here)
    auto arr = [](const double *v, int n) {
        std::string s = "[";
        char b[40];
        for (int i = 0; i < n; i++) {
            snprintf(b, sizeof b, "%.17g", v[i]);
            s += (i ? "," : "") + std::string(b);
        }
        return s + "]";
    };
    J.num("BETA", BETA), J.num("CAP_S", CAP_S), J.num("SN_MAX", SN_MAX), J.num("Z_F_MIN", Z_F_MIN),
        J.num("K_SLOPE", K_SLOPE);
    J.raw("BANDS", arr(BANDS, 3));
    J.num("MAIN_S0", MAIN_S0), J.num("MAIN_LO", MAIN_LO), J.num("MAIN_HI", MAIN_HI);
    J.num("J5_BIAS", J5_BIAS);
    const double cuts[2] = { J5_CUT0, J5_CUT1 };
    J.raw("J5_CUTS", arr(cuts, 2));
    J.raw("J5_T", "[" + arr(J5_T[0], 4) + "," + arr(J5_T[1], 4) + "]");
    J.str("MODEL_V", MODEL_V);
    return J.done();
}

// rawgate.score_frames over n rows of NFIELDS doubles (mw_score_fields) -> a JSON array, one object a row: mg_p, mg_rank,
// mg_p_lvl, mg_e, mg_uabs, mg_airy, mg_tile75, tg_l, tg_u, raw_a_used, raw_step, rb_sn_ref, model ('' / main / J5),
// level, box_src, tg_state, why (a code: notarget, hold, notcpp, nodata, empty, noisy, notmeas, noiselim, noread,
// j5raw (rawgate.raw_box_why of the row), j5noise, motion, overnoise, noedge; '' none), cap (motion, overnoise,
// noedge or ''), v3_* (level_of's state, S, u, u1, u2, ue, u_lim, ln, for the check)
char *mw_score(const double *in, int n)
{
    std::vector<Row> rows(n);
    for (int i = 0; i < n; i++)
        rows[i].v = in + (size_t)i * NFIELDS;
    std::vector<int> on;
    std::vector<Row> recs;
    for (int i = 0; i < n; i++)
        if (rows[i][F_gate] == 1)
            on.push_back(i), recs.push_back(rows[i]);
    std::vector<double> au;
    std::vector<int> st;
    resolve(recs, au, st);
    std::vector<double> A(n, NaN), SNR(n, NaN);
    std::vector<int> STEP(n, 0);
    for (size_t k = 0; k < on.size(); k++) {
        const int i = on[k];
        A[i] = au[k], STEP[i] = fin(au[k]) ? st[k] : 0;
        const double fa = rows[i][F_fn_a], fs = rows[i][F_fn_step];
        if (fa != 0 && fin(fa) && fa > 0 && (fs == 1 || fs == 2 || fs == 3))
            A[i] = fa, STEP[i] = (int)fs;
    }
    for (int i : on)
        SNR[i] = row_sn_ref(rows[i], A[i], STEP[i]);
    struct Out {
        double p = NaN, rank = NaN, pl = NaN, e = NaN, ua = NaN, airy = NaN, t75 = NaN, tl = NaN, tu = NaN;
        std::string model, level, bs, tg, why, cap, diff;
        double neff = NaN, sa = NaN, dr2 = NaN;
        LvOut v3;
        bool has_v3 = false;
        // rawgate.merged_inputs of the row (the Library View's rows; display only): fa_p, fa_tile75, sn_ref, tdm, tdf,
        // c_zc, airy, the RAW Box flag and the smear detector
        double fx_p = NaN, fx_tile = NaN, fx_sn = NaN, fx_tdm = NaN, fx_tdf = NaN, fx_czc = NaN, fx_airy = NaN,
               fx_a = NaN;
        bool fx_raw = false, fx_smear = false;
    };
    std::vector<Out> O(n);
    std::vector<std::pair<double, std::vector<int>>> groups; // burst id -> rows, in first-seen order
    static const char *LEVELS[4] = { "sharp", "likely", "soft", "verysoft" };
    for (int i = 0; i < n; i++) {
        const Row &r = rows[i];
        Out &o = O[i];
        { // merged_inputs (the readings the rows of the Library View show, for every frame; nothing here is scored)
            const bool rb = r[F_rb_rc] == 0.0;
            o.fx_raw = rb, o.fx_p = classify(r, rb).p;
            o.fx_tile = tile75(r, rb ? F_rb_es_q75_2p : F_lib_es_q75_2p);
            o.fx_sn = rb ? row_sn_ref(r, A[i], STEP[i]) : NaN;
            detail_snr(td_of(r), noise_of(r, A[i], STEP[i]), r[F_raw_bg], o.fx_tdm, o.fx_tdf);
            o.fx_czc = coarse_z(r), o.fx_airy = airy_px(r), o.fx_smear = motion_smear(r);
            o.fx_a = noise_of(r, A[i], STEP[i]); // rawgate.noise_of: the slope stored() needs (NaN: none)
        }
        if (r[F_single] != 1) {
            o.why = "notarget";
            continue;
        }
        { // boxbackend.finish_box: the Diffraction Correction columns of a frame with a box (diffraction.row_cols)
            static const char *FLAG[4] = { "none", "abs", "abs-m0", "abs-mhigh" };
            double ne = NaN, pitch = NaN;
            const int fl = diff_terms(r, ne, pitch);
            o.diff = FLAG[fl];
            if (fl) {
                static std::map<std::pair<double, double>, double> dmemo;
                const std::pair<double, double> k(round_dec(ne, 2), round_dec(pitch, 3));
                auto h = dmemo.find(k);
                if (h == dmemo.end())
                    h = dmemo.emplace(k, delta_r2(ne, pitch)).first;
                o.neff = ne, o.sa = airy_sigma(r), o.dr2 = h->second;
            }
        }
        if (r[F_hold] == 1) {
            o.why = "hold", o.level = "unsure";
            continue;
        }
        if (r[F_cpp] != 1) {
            o.why = "notcpp";
            continue;
        }
        const bool raw_box = r[F_rb_rc] == 0.0;
        const Cls c = classify(r, raw_box);
        if (c.nodata) {
            o.why = "nodata", o.level = "unsure";
            continue;
        }
        const Td td = td_of(r);
        double a = A[i];
        if (!fin(a))
            a = noise_of(r, A[i], STEP[i]);
        const int ts = decide(td, a, num(r[F_raw_bg]), o.tl, o.tu);
        if (ts) {
            o.tg = ts == 1 ? "empty" : "noisy", o.why = o.tg;
            continue;
        }
        // merged_inputs
        const double tile = tile75(r, raw_box ? F_rb_es_q75_2p : F_lib_es_q75_2p);
        const double sn = raw_box ? row_sn_ref(r, A[i], STEP[i]) : NaN;
        double tdm, tdf;
        detail_snr(td, noise_of(r, A[i], STEP[i]), r[F_raw_bg], tdm, tdf);
        const double airy = airy_px(r);
        const bool smear = motion_smear(r);
        o.bs = "raw";
        o.t75 = tile;
        auto cap_why = [&](double sn_ref) -> std::string {
            if (smear)
                return "motion";
            if (fin(sn_ref) && sn_ref > SN_MAX)
                return "overnoise";
            const int es = (int)r[F_ew_state];
            if (es == 1 || es == 2) {
                const double s = r[F_raw_ew_s];
                if (fin(s) && s > 0)
                    return "";
                if (fin(r[F_raw_ew_x]))
                    return "";
            }
            return fin(tile) ? "" : "noedge";
        };
        const bool main = fin(sn) && sn > 0; // merged.which
        if (!main) { // J5
            double s = J5_BIAS;
            const double v[2] = { c.p, tile };
            for (int k = 0; k < 2; k++)
                s += J5_T[k][0] * zst(v[k], J5_T[k][1], J5_T[k][2], J5_T[k][3]);
            double p = s > -700 ? 1.0 / (1.0 + std::exp(-s)) : 0.0;
            const std::string cw = cap_why(sn);
            if (!cw.empty())
                p = std::min(p, J5_CUT0 - 0.001);
            o.model = "J5", o.p = p, o.cap = cw;
            o.level = p >= J5_CUT0 ? "sharp" : p >= J5_CUT1 ? "likely" : "soft";
            o.why = raw_box ? "j5noise" : "j5raw";
        } else {
            LvIn f;
            f.fa_tile75 = num(tile), f.raw_cut = num(r[F_raw_cut]), f.sn_ref = sn, f.airy = airy;
            f.tdf = num(tdf), f.ew_s = r[F_raw_ew_s], f.c_zc = coarse_z(r), f.z2 = num(r[F_lum_z2_log10]);
            // level_of is a pure function of its eight inputs and smear: a folder scored again during its first pass
            // (every new row) reads the frames it scored before from the memo
            static std::map<std::array<uint64_t, 9>, LvOut> memo;
            std::array<uint64_t, 9> key;
            memcpy(key.data(), &f, sizeof f);
            key[8] = smear;
            auto hit = memo.find(key);
            if (hit == memo.end()) {
                if (memo.size() > 200000)
                    memo.clear();
                hit = memo.emplace(key, level_of(f, smear)).first;
            }
            const LvOut v = hit->second;
            o.v3 = v, o.has_v3 = true, o.model = "main";
            if (!has(v.S)) { // unrated
                o.level = v.state == 3 ? "noedge" : "unsure";
                o.why = v.state == 3 ? "notmeas" : v.state == 2 ? "noiselim" : "noread";
                if (v.state == 3)
                    o.airy = airy;
            } else {
                o.p = v.S / 100.0;
                o.ua = v.u, o.e = v.u - v.u_lim, o.airy = airy;
                int lv = 0;
                for (double b : BANDS)
                    lv += v.S < b;
                if (v.capped)
                    lv = std::max(lv, 1);
                o.level = LEVELS[lv];
                const double room = std::log2(100.0 / BANDS[0]) - o.e;
                double pl = 1.0 / (1.0 + std::exp(-std::min(700.0, std::max(-700.0, K_SLOPE * room))));
                if (v.capped)
                    pl = std::min(pl, std::nextafter(0.5, 0.0));
                o.pl = pl;
                o.cap = v.capped ? cap_why(sn) : "";
                o.why = o.cap;
            }
        }
        const double b = r[F_burst];
        auto g = std::find_if(groups.begin(), groups.end(), [&](const auto &q) { return q.first == b; });
        if (g == groups.end())
            groups.push_back({ b, { i } });
        else
            g->second.push_back(i);
    }
    for (const auto &g : groups) { // competition rank of S in the burst (1 = highest), none without S
        std::vector<double> ps;
        for (int i : g.second)
            if (fin(O[i].p))
                ps.push_back(O[i].p);
        std::sort(ps.begin(), ps.end());
        for (int i : g.second)
            if (fin(O[i].p))
                O[i].rank = (double)(ps.size() - (std::upper_bound(ps.begin(), ps.end(), O[i].p) - ps.begin()) + 1);
    }
    std::string s = "[";
    for (int i = 0; i < n; i++) {
        const Out &o = O[i];
        mw::Json J;
        J.num("mg_p", o.p), J.num("mg_rank", o.rank), J.num("mg_p_lvl", o.pl), J.num("mg_e", o.e);
        J.num("mg_uabs", o.ua), J.num("mg_airy", o.airy), J.num("mg_tile75", o.t75), J.num("tg_l", o.tl);
        J.num("tg_u", o.tu), J.num("raw_a_used", A[i]), J.num("raw_step", STEP[i]), J.num("rb_sn_ref", SNR[i]);
        J.str("model", o.model), J.str("level", o.level), J.str("box_src", o.bs), J.str("tg_state", o.tg);
        J.str("why", o.why), J.str("cap", o.cap);
        if (!o.diff.empty())
            J.str("diff", o.diff), J.num("diff_neff", o.neff), J.num("diff_sa", o.sa), J.num("diff_dr2", o.dr2);
        J.num("fx_p", o.fx_p), J.num("fx_tile", o.fx_tile), J.num("fx_sn", o.fx_sn), J.num("fx_tdm", o.fx_tdm);
        J.num("fx_tdf", o.fx_tdf), J.num("fx_czc", o.fx_czc), J.num("fx_airy", o.fx_airy), J.num("fx_a", o.fx_a);
        J.boolean("fx_raw", o.fx_raw), J.boolean("fx_smear", o.fx_smear);
        if (o.has_v3) {
            J.str("v3_state", STATES[o.v3.state]), J.num("v3_S", o.v3.S), J.num("v3_u", o.v3.u);
            J.num("v3_u1", o.v3.u1), J.num("v3_u2", o.v3.u2), J.num("v3_ue", o.v3.ue), J.num("v3_u_lim", o.v3.u_lim);
            J.num("v3_ln", o.v3.ln);
        }
        char *t = J.done();
        s += (i ? "," : "") + std::string(t);
        free(t);
    }
    s += "]";
    char *p = (char *)malloc(s.size() + 1);
    memcpy(p, s.c_str(), s.size() + 1);
    return p;
}

int mw_score_nfields(void) { return NFIELDS; }
void mw_score_grid(double *out) { memcpy(out, grid().data(), NG * sizeof(double)); } // U_GRID, for the check
void mw_free(void *p) { free(p); }

} // extern "C"
