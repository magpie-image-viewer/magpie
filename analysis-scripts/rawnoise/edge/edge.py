# THROWAWAY spike code (RAW edge width, 2026-10-07). Not runtime: nothing under field/, the viewer or sharplib imports it.
# Raw files are opened read only. Numpy only.
"""Edge-based RAW sharpness readings ("Edge Width", proposed name), four variants that share one decode.

All variants start from the Bayer window decoded by rawdetail_v2.prepare (box plus 16 px margin, black measured on the
Dark Strip, per-frame noise model var(G pixel) = a x mean + bgr, bgr = mean of the G1 and G2 read variances).

  e0  JPEG machinery on the RAW grey. Full-resolution grey = the 2x2 box mean (step 1) of the white-balanced, black-subtracted
      mosaic (1 R + 2 G + 1 B in every 2x2, so no colour pattern), gamma 1/2.2, scaled so the zone's 99th percentile is 230,
      then the C++ library box measure (sharp_measure, as the JPEG side) -> reading fa_tile75, second column lib p.
  e1  e0 on the Bayer Denoiser's grey (field/denoise.py, cross-channel Wiener) of the same region, same encoding.
  e2  own edge-width measurer on the half-resolution luminance L = (G1 + G2) / 2 (the G average: noise var (a m + bgr) / 2
      exactly, no white-balance weights; widths are reported in sensor px = 2 x half-resolution px, the JPEG scale).
  e3  the library's Defocus Map (field/defocus.py, sharp_defocus_map_u8, defaults except noise_sigma) on L after the generalised
      Anscombe transform with the frame's (a, b) so the noise is about 1, scaled linearly to uint8 so the noise sigma is
      E3_S DN (a known value, passed as noise_sigma). The transform bends edge shapes slightly; fine for ranking.
      Reading = minus the median cell sigma inside the zone (sensor px), second column the 25th percentile, count of cells.

Entry points: prepare_edge(path, box) -> bundle, measure(b, variants) -> dict, reading(path, box, variant) -> float and
points(path, box) -> array of the e2 points (x, y in JPEG px, sigma in sensor px, contrast in noise sd, kind 0 step / 1 line)."""

import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.join(HERE, '..'), os.path.join(HERE, '..', 'v3n'), os.path.join(HERE, '..', '..', '..')):
    sys.path.insert(0, p)

import rawdetail_v2 as R  # noqa: E402
from field import rawfeat as RF  # noqa: E402

E3_S = 1.25  # e3: noise sigma (uint8 DN) after the Anscombe scaling; lowered to 1.0 when the zone would clip
E3_OFF = 4.0  # e3: uint8 offset so the noise below the black level is not cut
E3_MIN_CELLS = 1  # e3: cells needed for a reading (0 cells = nodetail)
ENC_P99 = 230.0  # e0, e1: the grey level of the zone's 99th percentile
ENC_GAMMA = 1 / 2.2
SM = 1.0  # e2: Gaussian sigma of the light smoothing (half-res px)
KG = 3.0  # e2: candidate gate, gradient magnitude in noise sd of the gradient
TILE_H = 32  # e2: tile size in half-res px (= 64 sensor px, as the JPEG)
KEEP = 0.10  # e2: share of candidates kept per tile
PROF = 6  # e2: profile half length (half-res px)
K_DEFAULT = 6.0  # e2: contrast gate in noise sd of the profile samples
KS = (4.0, 6.0, 8.0)  # e2: gates reported
MODEL_FLOOR = 0.03  # e2: model error floor, share of the profile range added to the noise in the fit residual
CHI_MAX = 2.5  # e2: largest reduced chi2 of an accepted fit
LINE_DCHI = 9.0  # e2: chi2 gain that makes a blurred-line fit win over a step fit
SIG_STEP = np.arange(0.25, 5.0001, 0.05)  # fitted blur sigma grids (half-res px)
SIG_LINE = np.arange(0.25, 5.0001, 0.10)
LINE_D = np.array([0.5, 1.0, 1.5, 2.0, 3.0, 4.0])  # blurred-line widths (half-res px)
T0_STEP = np.arange(-2.0, 2.0001, 0.25)
T0_LINE = np.arange(-1.5, 1.5001, 0.25)
TT = np.arange(-PROF, PROF + 1.0)


# ---- decode and luminance ---------------------------------------------------------------------------------------------
def prepare_edge(path, box):
    """rawdetail_v2.prepare plus the half-resolution luminance L, its noise numbers and the zone in L coordinates"""
    t0 = time.perf_counter()
    b = R.prepare(path, box)
    offs = R.plane_offsets(b['ph'], b['origin'])
    pl, _ = R.split(b['win'], offs, b['black'])
    L = 0.5 * (pl[1] + pl[2])
    a = b.get('a_frame', float('nan'))
    if a is None or not np.isfinite(a):
        a = RF.noise_a(b['iso'])
    obv = list(b['obv'])
    b['L'] = L
    b['a'] = float(a)
    b['bgr'] = 0.5 * (obv[1] + obv[2])
    cl, ct = b['crop'][0], b['crop'][1]
    sx0, sy0 = b['origin']
    h, w = L.shape
    b['zone'] = (
        max(0.0, (box[0] + cl - sx0) / 2),
        max(0.0, (box[1] + ct - sy0) / 2),
        min(float(w), (box[2] + cl - sx0) / 2),
        min(float(h), (box[3] + ct - sy0) / 2),
    )
    b['ms_edge_prep'] = 1e3 * (time.perf_counter() - t0)
    return b


def noise_sd(Ls, a, bgr):
    """sd of one L pixel (average of two G pixels) at local mean Ls: sqrt((a max(Ls, 0) + bgr) / 2)"""
    return np.sqrt(0.5 * (a * np.maximum(Ls, 0.0) + bgr))


# ---- e3: Anscombe + Defocus Map ---------------------------------------------------------------------------------------
def anscombe_u8(L, a, bgr, s=E3_S):
    """generalised Anscombe transform of L (noise var = alpha x + beta, alpha = a / 2, beta = bgr / 2) -> (uint8 image whose
    noise sd is s DN, s used, share of clipped pixels)"""
    al, be = 0.5 * a, 0.5 * bgr
    f = (2.0 / al) * np.sqrt(np.maximum(al * L.astype(np.float64) + 0.375 * al * al + be, 1e-9))
    f0 = (2.0 / al) * math.sqrt(0.375 * al * al + be)
    f = f - f0
    fm = float(np.percentile(f, 99.9))
    if s * fm + E3_OFF > 254.0:
        s = max(1.0, (254.0 - E3_OFF) / max(fm, 1e-6))
    u = s * f + E3_OFF
    clip = float(np.mean((u < 0) | (u > 255)))
    return np.clip(np.rint(u), 0, 255).astype(np.uint8), s, clip


def e3_measure(b):
    """Defocus Map of the Anscombe-scaled L -> dict(med, q25, n, sigma (cell map, sensor px), clip, s, points, cells (origin))"""
    from field import defocus

    u, s, clip = anscombe_u8(b['L'], b['a'], b['bgr'])
    r = defocus.defocus_map(u, noise_sigma=float(s))
    out = dict(med=float('nan'), q25=float('nan'), n=0, clip=clip, s=s, points=0, sigma=None)
    if r is None:
        return out
    sig, info = r
    st = defocus.STEP
    x0, y0, x1, y1 = b['zone']
    ci = (np.arange(sig.shape[0]) * st + st / 2)[:, None]
    cj = (np.arange(sig.shape[1]) * st + st / 2)[None, :]
    inz = (ci >= y0) & (ci < y1) & (cj >= x0) & (cj < x1)
    v = sig[inz & np.isfinite(sig) & (sig > 0)] * 2.0  # half-res px -> sensor px
    out.update(sigma=sig * 2.0, n=int(v.size), points=int(info['points']))
    if v.size >= E3_MIN_CELLS:
        out.update(med=float(np.median(v)), q25=float(np.percentile(v, 25)))
    return out


# ---- e0, e1: the library box measure on a RAW grey --------------------------------------------------------------------
def encode_u8(y, zone_sl):
    """grey (float, linear) -> uint8 with gamma 1/2.2 so the 99th percentile of the zone is ENC_P99"""
    z = np.maximum(y[zone_sl], 0.0)
    p = max(float(np.percentile(z, 99)), 1e-6)
    return np.clip(np.rint(ENC_P99 * (np.maximum(y, 0.0) / p) ** ENC_GAMMA), 0, 255).astype(np.uint8)


def region_of(b, box, margin=32):
    """JPEG-px region box +- margin clipped to the RAW crop, and the box inside it"""
    cw, chh = b['crop'][2], b['crop'][3]
    r = (max(0, box[0] - margin), max(0, box[1] - margin), min(cw, box[2] + margin), min(chh, box[3] + margin))
    return r, (box[0] - r[0], box[1] - r[1], box[2] - r[0], box[3] - r[1])


def raw_grey_window(wd):
    """full-resolution grey of a denoise.window dict: 2x2 box mean (step 1, so no colour pattern) of the black-subtracted,
    white-balanced mosaic, edge padded back to the window size -> float32"""
    win = wd['win']
    H, W = win.shape
    cfa = wd['cfa']
    rr, rc = cfa >> 1, cfa & 1
    offs = ((rr, rc), (rr, 1 - rc), (1 - rr, rc), (1 - rr, 1 - rc))  # R, G1, G2, B
    m = np.zeros((H, W), np.float32)
    for k, (r, c) in enumerate(offs):
        m[r::2, c::2] = (win[r::2, c::2].astype(np.float32) - wd['black'][k]) * wd['gain'][k]
    g = 0.25 * (m[:-1, :-1] + m[1:, :-1] + m[:-1, 1:] + m[1:, 1:])
    return np.pad(g, ((0, 1), (0, 1)), mode='edge')


def lib_measure(grey, box_rel, iso):
    """(fa_tile75, lib p, rc) of the uint8 grey with the box (relative coordinates), as the JPEG side computes them"""
    from field import cppbox, cppmodel

    rc, f = cppbox.measure_u8(np.ascontiguousarray(grey), box_rel, iso)
    if rc != 0:
        return float('nan'), float('nan'), rc
    row = cppmodel.row_features(f.as_dict())
    p, _ = cppmodel.lib_level(row)
    return float(row['fa_tile75']), float(p), rc


def e01_measure(path, b, box, denoised, wd=None, threads=1):
    """e0 (denoised False) or e1 (True): -> dict(t75, p, ms parts). wd: a denoise.window dict to reuse"""
    from field import denoise

    t0 = time.perf_counter()
    reg, brel = region_of(b, box)
    wd = wd or denoise.window(path, reg)
    t1 = time.perf_counter()
    if denoised:
        y, _ = denoise.grey(wd, threads)
    else:
        y = raw_grey_window(wd)
    t2 = time.perf_counter()
    y = y[wd['sl']]
    zsl = (slice(max(0, brel[1]), brel[3]), slice(max(0, brel[0]), brel[2]))
    g = encode_u8(y, zsl)
    t75, p, rc = lib_measure(g, brel, b['iso'])
    t3 = time.perf_counter()
    return dict(t75=t75, p=p, ms_decode=1e3 * (t1 - t0), ms_grey=1e3 * (t2 - t1), ms_measure=1e3 * (t3 - t2), grey=g)


# ---- e2: own edge width -----------------------------------------------------------------------------------------------
def _gauss_k(s):
    r = int(math.ceil(3 * s))
    x = np.arange(-r, r + 1.0)
    k = np.exp(-0.5 * (x / s) ** 2)
    return k / k.sum()


def _smooth(a, s):
    k = _gauss_k(s)
    r = len(k) // 2
    p = np.pad(a, r, mode='reflect')
    h, w = a.shape
    t = sum(k[i] * p[:, i : i + w] for i in range(len(k)))  # (h + 2r, w)
    return sum(k[i] * t[i : i + h] for i in range(len(k)))


def _grad_noise_gain(s):
    """sd of the central-difference gradient of the Gaussian smoothed image over the pixel noise sd (white noise)"""
    k = _gauss_k(s)
    d = np.convolve(k, [0.5, 0.0, -0.5])
    return math.sqrt(float((d**2).sum() * (k**2).sum()))


def _bilin(L, y, x):
    """bilinear samples of L at float coordinates (arrays), clamped to the image"""
    h, w = L.shape
    y = np.clip(y, 0, h - 1.001)
    x = np.clip(x, 0, w - 1.001)
    y0, x0 = np.floor(y).astype(int), np.floor(x).astype(int)
    fy, fx = y - y0, x - x0
    return (
        L[y0, x0] * (1 - fy) * (1 - fx)
        + L[y0, x0 + 1] * (1 - fy) * fx
        + L[y0 + 1, x0] * fy * (1 - fx)
        + L[y0 + 1, x0 + 1] * fy * fx
    )


def _models():
    """basis matrices of the step and blurred-line models on the profile grid TT: (step basis, step params, line basis, line
    params); params rows (sigma, t0) and (sigma, t0, d)"""
    from math import erf

    verf = np.vectorize(erf)
    st, sp = [], []
    for s in SIG_STEP:
        for t0 in T0_STEP:
            st.append(0.5 * (1 + verf((TT - t0) / (math.sqrt(2) * s))))
            sp.append((s, t0))
    ln, lp = [], []
    for s in SIG_LINE:
        for d in LINE_D:
            for tc in T0_LINE:
                a1 = 0.5 * (1 + verf((TT - (tc - d / 2)) / (math.sqrt(2) * s)))
                a2 = 0.5 * (1 + verf((TT - (tc + d / 2)) / (math.sqrt(2) * s)))
                ln.append(a1 - a2)
                lp.append((s, tc, d))
    return np.array(st), np.array(sp), np.array(ln), np.array(lp)


_MOD = None


def models():
    global _MOD
    if _MOD is None:
        st, sp, ln, lp = _models()
        out = []
        for M, P in ((st, sp), (ln, lp)):
            Mc = M - M.mean(1, keepdims=True)
            out += [Mc, (Mc**2).sum(1), P, M.max(1) - M.min(1)]
        _MOD = out
    return _MOD


def fit_profiles(P, sp, sp_amp=None):
    """fit the step and the blurred-line model to the profiles P (n, 13) with noise sd sp (n,) per sample
    -> dict of arrays: chi (best reduced chi2), sigma, kind (0 step, 1 line), amp (contrast |h| x model range / sp), t0, chis, chil"""
    Mc_s, ss_s, P_s, rg_s, Mc_l, ss_l, P_l, rg_l = models()
    sp_amp = sp if sp_amp is None else sp_amp
    Pc = P - P.mean(1, keepdims=True)
    ssp = (Pc**2).sum(1)
    n = P.shape[1]
    out = {}
    res = []
    for Mc, ss, PP, rg, npar in ((Mc_s, ss_s, P_s, rg_s, 4), (Mc_l, ss_l, P_l, rg_l, 5)):
        C = Pc @ Mc.T  # (n, nmod)
        chi = (ssp[:, None] - C**2 / ss[None, :]) / (sp[:, None] ** 2)
        j = np.argmin(chi, 1)
        i = np.arange(len(P))
        h = C[i, j] / ss[j]
        res.append((chi[i, j] / (n - npar), PP[j], np.abs(h) * rg[j] / sp_amp, chi[i, j]))
    cs, cl = res[0], res[1]
    line = cs[3] - cl[3] >= LINE_DCHI
    out['kind'] = line.astype(int)
    out['chi'] = np.where(line, cl[0], cs[0])
    out['sigma'] = np.where(line, cl[1][:, 0], cs[1][:, 0])
    out['t0'] = np.where(line, cl[1][:, 1], cs[1][:, 1])
    out['amp'] = np.where(line, cl[2], cs[2])
    return out


def e2_points(b, ks=KS):
    """e2 candidates, fits and gates on the prepared bundle -> dict(pts (n, 7): y, x in L px, sigma half px, amp, chi, kind, ok by k...), counts"""
    L = b['L'].astype(np.float32)
    h, w = L.shape
    Ls = _smooth(L, SM)
    gy, gx = np.gradient(Ls)
    mag = np.hypot(gy, gx)
    sd = noise_sd(Ls, b['a'], b['bgr'])
    sdg = sd * _grad_noise_gain(SM)
    ok = mag >= KG * sdg
    # non-maximum suppression along the gradient direction (4 quantised directions)
    ang = (np.degrees(np.arctan2(gy, gx)) + 180.0) % 180.0
    q = np.where((ang < 22.5) | (ang >= 157.5), 0, np.where(ang < 67.5, 1, np.where(ang < 112.5, 2, 3)))
    pm = np.pad(mag, 1, mode='constant')
    nb = {0: ((0, 1), (0, -1)), 1: ((1, 1), (-1, -1)), 2: ((1, 0), (-1, 0)), 3: ((1, -1), (-1, 1))}
    nms = np.zeros((h, w), bool)
    for k, ((dy1, dx1), (dy2, dx2)) in nb.items():
        m1 = pm[1 + dy1 : 1 + dy1 + h, 1 + dx1 : 1 + dx1 + w]
        m2 = pm[1 + dy2 : 1 + dy2 + h, 1 + dx2 : 1 + dx2 + w]
        nms |= (q == k) & (mag >= m1) & (mag > m2)
    x0, y0, x1, y1 = b['zone']
    yy, xx = np.mgrid[0:h, 0:w]
    cand = ok & nms & (yy >= y0) & (yy < y1) & (xx >= x0) & (xx < x1)
    cy, cx = np.nonzero(cand)
    n_cand = len(cy)
    if n_cand == 0:
        return dict(pts=np.zeros((0, 8)), n_cand=0, n_kept=0, ks=ks)
    # top KEEP of the candidates per tile of TILE_H x TILE_H, tiles anchored at the zone corner
    tid = ((cy - y0) // TILE_H).astype(int) * 10007 + ((cx - x0) // TILE_H).astype(int)
    m = mag[cy, cx]
    order = np.lexsort((-m, tid))
    tid_s = tid[order]
    first = np.r_[0, np.nonzero(np.diff(tid_s))[0] + 1]
    cnt = np.diff(np.r_[first, len(tid_s)])
    rank = np.arange(len(tid_s)) - np.repeat(first, cnt)
    nkeep = np.maximum(1, np.ceil(KEEP * np.repeat(cnt, cnt))).astype(int)
    sel = order[rank < nkeep]
    cy, cx = cy[sel], cx[sel]
    n_kept = len(cy)
    nx, ny = gx[cy, cx] / mag[cy, cx], gy[cy, cx] / mag[cy, cx]  # unit gradient (x, y)
    # three parallel profile lines (perpendicular offsets -1, 0, 1), averaged
    prof = np.zeros((n_kept, len(TT)))
    for u in (-1.0, 0.0, 1.0):
        yy_ = cy[:, None] + TT[None, :] * ny[:, None] + u * nx[:, None]
        xx_ = cx[:, None] + TT[None, :] * nx[:, None] - u * ny[:, None]
        prof += _bilin(L, yy_, xx_)
    prof /= 3.0
    sp0 = sd[cy, cx] / math.sqrt(3.0)
    # residual scale: noise plus a model floor (a share MODEL_FLOOR of the profile range) so the fit test still works at
    # high SNR where the model shape error dominates the noise
    sp = np.sqrt(sp0**2 + (MODEL_FLOOR * (prof.max(1) - prof.min(1))) ** 2)
    f = fit_profiles(prof, sp, sp0)
    good = (f['chi'] <= CHI_MAX) & np.isfinite(f['sigma'])
    pts = np.stack(
        [cy, cx, f['sigma'], f['amp'], f['chi'], f['kind'], good.astype(float), mag[cy, cx] / sdg[cy, cx]], 1
    )
    return dict(pts=pts, n_cand=n_cand, n_kept=n_kept, ks=ks)


def e2_summary(o, ks=KS):
    """per gate k: (median sigma, q25 sigma, accepted count) in sensor px; NaN, NaN, 0 when none"""
    pts = o['pts']
    out = {}
    for k in ks:
        m = (pts[:, 6] > 0) & (pts[:, 3] >= k) if len(pts) else np.zeros(0, bool)
        v = pts[m, 2] * 2.0 if len(pts) else np.zeros(0)
        out[k] = (
            (float(np.median(v)), float(np.percentile(v, 25)), int(v.size))
            if v.size
            else (float('nan'), float('nan'), 0)
        )
    return out


# ---- entry points -----------------------------------------------------------------------------------------------------
def measure(b, path, box, variants=('e0', 'e1', 'e2', 'e3')):
    """all variants of a prepared bundle -> flat dict of columns (post = the score, higher = sharper)"""
    out = {}
    if 'e0' in variants or 'e1' in variants:
        from field import denoise

        reg, _ = region_of(b, box)
        wd = denoise.window(path, reg)
        for v in ('e0', 'e1'):
            if v in variants:
                r = e01_measure(path, b, box, v == 'e1', wd)
                out[v + '_t75'], out[v + '_p'] = r['t75'], r['p']
                out['ms_' + v] = r['ms_grey'] + r['ms_measure']
                out['ms_' + v + '_decode'] = r['ms_decode']
    if 'e2' in variants:
        t0 = time.perf_counter()
        o = e2_points(b)
        s = e2_summary(o)
        for k, (med, q25, n) in s.items():
            tag = 'e2k%d' % int(k)
            out[tag + '_med'], out[tag + '_q25'], out[tag + '_n'] = -med, -q25, n
        out['e2_ncand'], out['e2_nkept'] = o['n_cand'], o['n_kept']
        out['ms_e2'] = 1e3 * (time.perf_counter() - t0)
    if 'e3' in variants:
        t0 = time.perf_counter()
        r = e3_measure(b)
        out['e3_med'], out['e3_q25'], out['e3_n'] = -r['med'], -r['q25'], r['n']
        out['e3_clip'], out['e3_s'], out['e3_points'] = r['clip'], r['s'], r['points']
        out['ms_e3'] = 1e3 * (time.perf_counter() - t0)
    return out


def reading(path, box, variant):
    """score of a variant (higher = sharper, NaN = nodetail): e0 / e1: fa_tile75; e0p / e1p: lib p; e2: minus the median
    sigma (gate K_DEFAULT); e2q: minus the 25th percentile; e3: minus the median Defocus Map cell sigma; e3q: 25th percentile"""
    b = prepare_edge(path, box)
    vv = variant[:2]
    o = measure(b, path, box, (vv,))
    key = {
        'e0': 'e0_t75',
        'e0p': 'e0_p',
        'e1': 'e1_t75',
        'e1p': 'e1_p',
        'e2': 'e2k6_med',
        'e2q': 'e2k6_q25',
        'e3': 'e3_med',
        'e3q': 'e3_q25',
    }[variant]
    return o[key]


def points(path, box):
    """the e2 points of the zone: array (n, 5): x, y in JPEG px, sigma in sensor px, contrast (noise sd), kind (0 step, 1 line);
    only accepted points at the default gate"""
    b = prepare_edge(path, box)
    o = e2_points(b)
    p = o['pts']
    m = (p[:, 6] > 0) & (p[:, 3] >= K_DEFAULT) if len(p) else np.zeros(0, bool)
    p = p[m]
    cl, ct = b['crop'][0], b['crop'][1]
    sx0, sy0 = b['origin']
    x = sx0 + 2 * p[:, 1] + 1 - cl
    y = sy0 + 2 * p[:, 0] + 1 - ct
    return np.stack([x, y, p[:, 2] * 2.0, p[:, 3], p[:, 5]], 1)
