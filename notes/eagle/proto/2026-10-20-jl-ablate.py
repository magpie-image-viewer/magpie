#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). JPEG vs RAW box below ISO 1600: the ablation ladder and its pair test.
"""Pass 2 of the JPEG-vs-RAW low-ISO study (pass 1: 2026-10-20-jl-extract.py). Builds grey images of every pair crop by
different pipelines, measures them with the same C++ library call (cppbox.measure_u8 -> Detail Contrast p with the Diffraction
Correction, fa_tile75, es_n50), and scores the owner's pair picks (HUMAN) with each.

Pipelines (all uint8 greys of the same JPEG-pixel region; the library sees only the grey):
  J        the embedded JPEG's grey (what merged14 reads below ISO 1600)
  S        shipped RAW Box: shrunk full decode, MHC demosaic, camera-matrix luma, Scoring Tone (median -> 0.18, sRGB gamma)
  F        as S without the shrink (full decode)
  Bl       as F with a bilinear demosaic
  *_tJ     ORACLE tone: the RAW luma mapped onto the JPEG's own grey levels (rawcrop.tone_curve, per window; JPEG-dependent,
           ablation only: it isolates the tone curve)
  *_tC     the Canon tone without the JPEG: one global curve luma -> grey per Picture Style, fitted on the pooled crops (label-free)
  *_u      plus an unsharp mask whose (sigma, amount) best reproduce the JPEG grey (least squares over the pooled crops, label-free)
  *_K      plus a 7 x 7 linear kernel fitted (least squares, label-free) from the toned RAW grey to the JPEG grey: Canon's whole
           linear detail path (demosaic + sharpening) in one filter
  J_tS     the JPEG grey mapped onto the S grey's levels (the JPEG with the RAW tone: removes the tone difference from the JPEG)
Geometry: per crop, the phase-correlation shift (sub-pixel, JPEG px) between J and F_tJ, and its peak height.

Agreement: an algorithm agrees on a decided pair when the frame it scores sharper is the one the owner picked (HUMAN labels).
Bootstrap over bursts (2000 draws), paired on the pairs both arms order. The frozen merged14 model (field/merged.burst_explain,
shipped weights) is also run with each pipeline's box inputs (fa_p, fa_tile75, es_n50); x_E, sn_ref and the Detail SNR stay as
shipped (RAW). Its z-map: 'jpeg' (J5's mu / sd, as merged14 reads the JPEG box) or 'raw' (MAIN's), both reported.

usage: jl-ablate.py --x DIR (pass-1 output) --picks DIR --what features|eval|geometry [--out FILE]"""

import argparse
import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))
import validate as V  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


L = _load('m14lib', os.path.join(HERE, '2026-10-19-m14-lib.py'))  # boot, fmt


# ---------------------------------------------------------------------------------------------------------------------
# image operations (numpy only)
# ---------------------------------------------------------------------------------------------------------------------
def gauss_blur(img, sigma):
    """separable Gaussian blur, reflect padding, radius 3 sigma (px)"""
    r = max(1, int(math.ceil(3 * sigma)))
    x = np.arange(-r, r + 1, dtype=np.float64)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    k /= k.sum()
    a = np.pad(img.astype(np.float64), r, mode='reflect')
    t = sum(k[i] * a[:, i : i + img.shape[1]] for i in range(2 * r + 1))
    return sum(k[i] * t[i : i + img.shape[0], :] for i in range(2 * r + 1))


def usm(g, sigma, amount, thresh=0.0):
    """unsharp mask on a float grey (0..255): g + amount * d where d = g - blur(g), d set to 0 where |d| < thresh (DN)"""
    d = g - gauss_blur(g, sigma)
    if thresh > 0:
        d = np.where(np.abs(d) < thresh, 0.0, d)
    return g + amount * d


def conv2(img, K):
    """2-D correlation of img with the odd square kernel K, reflect padding"""
    r = K.shape[0] // 2
    a = np.pad(img.astype(np.float64), r, mode='reflect')
    out = np.zeros(img.shape, np.float64)
    for i in range(K.shape[0]):
        for j in range(K.shape[1]):
            out += K[i, j] * a[i : i + img.shape[0], j : j + img.shape[1]]
    return out


def u8(g):
    return np.clip(np.rint(g), 0, 255).astype(np.uint8)


def tone_m(y):
    from field import rawcrop

    return rawcrop.tone_m(np.asarray(y, np.float32)).astype(np.float64)


def oracle_tone(y, ref):
    """the RAW luma y mapped onto the grey levels of ref (rawcrop.tone_curve), float"""
    from field import rawcrop

    xp, fp = rawcrop.tone_curve(np.asarray(y, np.float32), ref)
    return np.interp(y, xp, fp)


def phase_shift(a, b):
    """(dy, dx, peak) shift of b against a by phase correlation (Hann window, parabolic sub-pixel peak). b(x) ~ a(x - d)"""
    h, w = a.shape
    win = np.outer(np.hanning(h), np.hanning(w))
    A = np.fft.fft2((a - a.mean()) * win)
    B = np.fft.fft2((b - b.mean()) * win)
    R = np.conj(A) * B
    R /= np.abs(R) + 1e-9
    r = np.real(np.fft.ifft2(R))
    iy, ix = np.unravel_index(np.argmax(r), r.shape)

    def sub(c, m, n):
        y0, y1, y2 = m(c - 1), m(c), m(c + 1)
        den = y0 - 2 * y1 + y2
        return 0.0 if den == 0 else 0.5 * (y0 - y2) / den

    dy = iy + sub(iy, lambda k: r[k % h, ix], h)
    dx = ix + sub(ix, lambda k: r[iy, k % w], w)
    dy = dy - h if dy > h / 2 else dy
    dx = dx - w if dx > w / 2 else dx
    return float(dy), float(dx), float(r[iy, ix])


# ---------------------------------------------------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------------------------------------------------
def frames_of(meta):
    for ck, e in meta.items():
        for k, fr in enumerate(e['frames']):
            if fr.get('npz'):
                yield ck, k, fr


def load(xdir, fr):
    z = np.load(os.path.join(xdir, 'npz', fr['npz']))
    return {k: z[k] for k in z.files}


def style_of(fr):
    t = fr.get('tags') or {}
    return str(t.get('PictureStyle'))


def srgb(v):
    """sRGB encoding of linear v (clipped to 0..1) -> grey 0..255, float"""
    v = np.clip(v, 0.0, 1.0)
    return 255.0 * np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.power(v, 1 / 2.4) - 0.055)


def rolloff(v, knee=0.6):
    """highlight shoulder: identity below knee, then an exponential approach to 1.0 with slope 1 at the knee (no hard clip)"""
    v = np.maximum(v, 0.0)
    over = v > knee
    out = v.copy()
    out[over] = knee + (1 - knee) * (1 - np.exp(-(v[over] - knee) / (1 - knee)))
    return out


def tone_soft(y, mid=0.18):
    """the Scoring Tone (median of the window -> mid, sRGB) with the highlight shoulder in place of the clip at 1.0"""
    return srgb(rolloff(y * (mid / max(float(np.median(y)), 1e-6))))


def nr_tone(y, n, c, top=255.0):
    """Naka-Rushton (log-logistic) tone: grey = top (y / c)^n / ((y / c)^n + 1); y the absolute linear luma (fraction of the
    white level after white balance), c the luma that lands at half scale, n the contrast (slope n ln2 / 4 x top per stop at c)"""
    v = np.power(np.maximum(y, 0.0) / c, n)
    return top * v / (v + 1.0)


def fit_nr(curve):
    """(n, c, top) of nr_tone that best matches a pooled Canon curve (xp log2 luma, fp grey), grid search, label-free"""
    xp, fp = np.asarray(curve[0]), np.asarray(curve[1])
    y = 2.0**xp
    best = None
    for n in np.arange(0.6, 2.01, 0.02):
        for lc in np.arange(-6.0, -1.0, 0.02):
            for top in (255.0, 265.0, 275.0):
                e = float(np.mean((nr_tone(y, n, 2.0**lc, top) - fp) ** 2))
                if best is None or e < best[3]:
                    best = (float(n), float(2.0**lc), top, e)
    return best


def fit_abs_gain(pairs):
    """the one global gain g0 (log2 grid, 1/8 stop) for which srgb(g0 y) best matches the JPEG grey (pooled rms)"""
    best = None
    for lg in np.arange(0, 8.01, 0.125):
        e = sum(float(np.mean((srgb(y * 2**lg) - J) ** 2)) for y, J in pairs)
        if best is None or e < best[1]:
            best = (float(2**lg), e)
    return best[0]


def fit_global_tone(xdir, meta, ykey='y_shr', only=None):
    """per Picture Style: the curve log2(luma) -> JPEG grey, as the median grey of 8 x 8 block means in 1/16-stop bins pooled
    over all crops (label-free). Returns {style: (xp log2 luma, fp grey)} and per-frame offsets (median grey residual)"""
    pools = {}
    for ck, _k, fr in frames_of(meta):
        if only is not None and not ck.startswith(only):
            continue
        d = load(xdir, fr)
        y, J = d[ykey], d['J'].astype(np.float64)
        h, w = (y.shape[0] // 8) * 8, (y.shape[1] // 8) * 8
        yb = y[:h, :w].reshape(h // 8, 8, w // 8, 8).mean((1, 3)).ravel()
        jb = J[:h, :w].reshape(h // 8, 8, w // 8, 8).mean((1, 3)).ravel()
        ok = (yb > 1e-5) & (jb > 2) & (jb < 253)
        pools.setdefault(style_of(fr), []).append((np.log2(yb[ok]), jb[ok]))
    curves = {}
    for st, lst in pools.items():
        lx = np.concatenate([a for a, _ in lst])
        jy = np.concatenate([b for _, b in lst])
        edges = np.arange(np.floor(lx.min() * 16) / 16, lx.max() + 1 / 16, 1 / 16)
        idx = np.digitize(lx, edges)
        xp, fp = [], []
        for i in np.unique(idx):
            m = idx == i
            if m.sum() >= 20:
                xp.append(float(np.median(lx[m])))
                fp.append(float(np.median(jy[m])))
        fp = np.maximum.accumulate(np.array(fp))
        curves[st] = (np.array(xp), fp)
    return curves


def canon_tone(y, curve):
    xp, fp = curve
    return np.interp(np.log2(np.maximum(y, 1e-6)), xp, fp, left=0.0, right=255.0)


def fit_kernel(pairs, r=3, per_frame=6000, seed=1):
    """least-squares (2r+1)^2 kernel plus offset mapping the toned RAW grey X onto the JPEG grey J (pooled sample of pixels)"""
    rng = np.random.default_rng(seed)
    n = 2 * r + 1
    AtA = np.zeros((n * n + 1, n * n + 1))
    Atb = np.zeros(n * n + 1)
    for X, J in pairs:
        h, w = X.shape
        ys = rng.integers(r, h - r, per_frame)
        xs = rng.integers(r, w - r, per_frame)
        A = np.empty((per_frame, n * n + 1))
        c = 0
        for i in range(-r, r + 1):
            for j in range(-r, r + 1):
                A[:, c] = X[ys + i, xs + j]
                c += 1
        A[:, -1] = 1.0
        b = J[ys, xs].astype(np.float64)
        AtA += A.T @ A
        Atb += A.T @ b
    sol = np.linalg.solve(AtA + 1e-6 * np.eye(n * n + 1), Atb)
    return sol[:-1].reshape(n, n), float(sol[-1])


def fit_usm(pairs, sigmas=(0.5, 0.7, 1.0, 1.4, 2.0)):
    """(sigma, amount, offset) of the unsharp mask that best reproduces J from the toned RAW grey X: for each sigma the amount is a
    least-squares coefficient on d = X - blur(X) (J - X ~ amount d + c); the sigma with the least residual wins"""
    best = None
    for s in sigmas:
        sdd = sdr = sd = sr = n = 0.0
        res = []
        for X, J in pairs:
            d = (X - gauss_blur(X, s))[8:-8, 8:-8].ravel()
            rr = (J.astype(np.float64) - X)[8:-8, 8:-8].ravel()
            res.append((d, rr))
            sdd += d @ d
            sdr += d @ rr
            sd += d.sum()
            sr += rr.sum()
            n += d.size
        M = np.array([[sdd, sd], [sd, n]])
        amt, c = np.linalg.solve(M, np.array([sdr, sr]))
        err = sum(float(np.sum((rr - amt * d - c) ** 2)) for d, rr in res) / n
        if best is None or err < best[3]:
            best = (s, float(amt), float(c), err)
    return best


# ---------------------------------------------------------------------------------------------------------------------
# features
# ---------------------------------------------------------------------------------------------------------------------
def box_feats(img, fr):
    """(fa_p, fa_tile75, es_n50) of a uint8 grey by the library, as the RAW Box is read (prefix rb_, Diffraction Correction)"""
    from field import cppbox, cppmodel, diffraction

    pre = 'rb_'
    rc, f = cppbox.measure_u8(np.ascontiguousarray(img), tuple(fr['bx']), fr['iso'])
    if rc != 0:
        return None
    r = dict(fr['row'])
    r.update({pre + k: v for k, v in f.as_dict().items()})
    r[pre + 'rc'] = 0.0
    p = cppmodel.classify(diffraction.lib_row(r, pre), prefix=pre)[0]
    v = (p, diffraction.tile75(r, pre + 'es_q75'), r.get(pre + 'es_n50'))
    return [None if x is None or not math.isfinite(float(x)) else float(x) for x in v]


def build_variants(d, fr, curves, usm_p, kern, kern_tj, extra=None):
    """dict name -> uint8 grey (and the float greys some need)"""
    st = style_of(fr)
    extra = extra or {}
    J = d['J']
    Jf = J.astype(np.float64)
    out = dict(J=J)
    out['S'] = u8(tone_m(d['y_shr']))
    out['F'] = u8(tone_m(d['y_full']))
    out['Bl'] = u8(tone_m(d['y_bil']))
    S_tJ = oracle_tone(d['y_shr'], J)
    F_tJ = oracle_tone(d['y_full'], J)
    out['S_tJ'], out['F_tJ'] = u8(S_tJ), u8(F_tJ)
    if st in curves:
        S_tC = canon_tone(d['y_shr'], curves[st])
        F_tC = canon_tone(d['y_full'], curves[st])
        out['S_tC'], out['F_tC'] = u8(S_tC), u8(F_tC)
        s, a, _c, _e = usm_p
        out['S_tC_u'] = u8(usm(S_tC, s, a))
        out['F_tC_u'] = u8(usm(F_tC, s, a))
        K, k0 = kern
        out['F_tC_K'] = u8(conv2(F_tC, K) + k0)
        out['S_tC_K'] = u8(conv2(S_tC, K) + k0)
        # median-normalised Canon tone: exposure-independent variant (the grey of tone_m's median, then the Canon curve)
    s, a, _c, _e = usm_p
    out['F_tJ_u'] = u8(usm(F_tJ, s, a))
    K2, k02 = kern_tj
    out['F_tJ_K'] = u8(conv2(F_tJ, K2) + k02)
    out['S_u'] = u8(usm(tone_m(d['y_shr']), s, a))  # shipped tone + the Canon-fitted USM
    out['F_u'] = u8(usm(tone_m(d['y_full']), s, a))
    out['J_tS'] = u8(oracle_tone(Jf, out['S'].astype(np.float64)))
    out['S_tR'] = u8(tone_soft(d['y_shr']))  # Scoring Tone, soft shoulder (per-window gain kept)
    out['F_tR'] = u8(tone_soft(d['y_full']))
    if (
        'burst_med' in extra
    ):  # the Scoring Tone with ONE gain per burst (median of the frames' window medians): no in-burst jitter
        out['S_tB'] = u8(srgb(d['y_shr'] * (0.18 / extra['burst_med'])))
        out['F_tB'] = u8(srgb(d['y_full'] * (0.18 / extra['burst_med'])))
    if 'nr' in extra:  # absolute exposure, 2-parameter Naka-Rushton curve fitted to the Canon curve (no table)
        n, c, top, _e = extra['nr']
        out['S_tN'] = u8(nr_tone(d['y_shr'], n, c, top))
        out['F_tN'] = u8(nr_tone(d['y_full'], n, c, top))
    if 'g0' in extra:
        out['S_tAs'] = u8(srgb(rolloff(d['y_shr'] * extra['g0'])))  # absolute exposure + shoulder
    if 'g0' in extra:  # absolute exposure, plain sRGB gamma (no median normalisation, no Canon curve shape)
        out['F_tA'] = u8(srgb(d['y_full'] * extra['g0']))
        out['S_tA'] = u8(srgb(d['y_shr'] * extra['g0']))
    if 'm0' in extra and st in curves:  # Canon curve shape, exposure normalised like the Scoring Tone (median -> m0)
        for key, nm in (('y_full', 'F_tCm'), ('y_shr', 'S_tCm')):
            y = d[key]
            out[nm] = u8(canon_tone(y * extra['m0'] / max(float(np.median(y)), 1e-6), curves[st]))
    if (
        'curves_c' in extra and st in extra['curves_c']
    ):  # Canon curve fitted on set C frames only (held out for P, R, V)
        out['F_tCc'] = u8(canon_tone(d['y_full'], extra['curves_c'][st]))
        out['S_tCc'] = u8(canon_tone(d['y_shr'], extra['curves_c'][st]))
    return out


def features_pass(a):
    meta = json.load(open(os.path.join(a.x, 'meta.json')))
    allfr = list(frames_of(meta))
    print(f'{len(allfr)} frames with greys', flush=True)
    curves = fit_global_tone(a.x, meta)
    print('tone curves per Picture Style:', {k: len(v[0]) for k, v in curves.items()}, flush=True)
    # calibration sample for the USM and the kernel: every 3rd frame (label-free fits)
    calF, calT = [], []
    for i, (_ck, _k, fr) in enumerate(allfr):
        if i % 3:
            continue
        d = load(a.x, fr)
        st = style_of(fr)
        if st not in curves:
            continue
        calF.append((canon_tone(d['y_full'], curves[st]), d['J']))
        calT.append((oracle_tone(d['y_full'], d['J']), d['J']))
    usm_p = fit_usm(calF)
    kern = fit_kernel(calF)
    kern_tj = fit_kernel(calT)
    usm_tj = fit_usm(calT)
    calY = []
    meds = []
    for i, (_ck, _k, fr) in enumerate(allfr):
        d = load(a.x, fr)
        meds.append(float(np.median(d['y_full'])))
        if i % 3 == 0:
            calY.append((d['y_full'], d['J'].astype(np.float64)))
    extra = dict(g0=fit_abs_gain(calY), m0=float(np.median(meds)), curves_c=fit_global_tone(a.x, meta, only='C|'))
    extra['nr'] = fit_nr(curves['136']) if '136' in curves else None
    print('Naka-Rushton (n, c, top, mse):', extra['nr'], flush=True)
    print('abs gain g0', extra['g0'], 'median luma m0', extra['m0'], flush=True)
    print('USM (Canon tone):', usm_p, ' USM (oracle tone):', usm_tj, flush=True)
    print(
        'kernel (Canon tone) centre row:', np.round(kern[0][3], 3), 'sum', kern[0].sum(), 'offset', kern[1], flush=True
    )
    print('kernel (oracle tone) centre row:', np.round(kern_tj[0][3], 3), 'sum', kern_tj[0].sum(), flush=True)
    res = dict(
        curves={k: [v[0].tolist(), v[1].tolist()] for k, v in curves.items()},
        usm=usm_p,
        usm_tj=usm_tj,
        g0=extra['g0'],
        nr=extra['nr'],
        m0=extra['m0'],
        curves_c={k: [v[0].tolist(), v[1].tolist()] for k, v in extra['curves_c'].items()},
        kern=[kern[0].tolist(), kern[1]],
        kern_tj=[kern_tj[0].tolist(), kern_tj[1]],
        frames={},
    )
    bmed = {}
    for ck, _k, fr in allfr:
        bmed.setdefault(ck, []).append(float(np.median(load(a.x, fr)['y_shr'])))
    for i, (ck, k, fr) in enumerate(allfr):
        d = load(a.x, fr)
        extra['burst_med'] = float(np.median(bmed[ck]))
        greys = build_variants(d, fr, curves, usm_p, kern, kern_tj, extra)
        J = d['J'].astype(np.float64)
        rec = {}
        for name, g in greys.items():
            f = box_feats(g, fr)
            rms = float(np.sqrt(np.mean((g.astype(np.float64) - J)[16:-16, 16:-16] ** 2)))
            rec[name] = dict(f=f, rms=rms)
        rec['_shift'] = phase_shift(oracle_tone(d['y_full'], d['J']), J)
        res['frames'][f'{ck}#{k}'] = rec
        if i % 50 == 0:
            print(i, ck, k, {n: rec[n]['f'] for n in ('J', 'S', 'F_tC_K')}, rec['_shift'], flush=True)
    with open(a.out, 'w') as f:
        json.dump(res, f)


# ---------------------------------------------------------------------------------------------------------------------
# evaluation
# ---------------------------------------------------------------------------------------------------------------------
SETS = ('C', 'P', 'R', 'V1', 'V2')


def pairs_of(picks_dir, meta):
    recs = []
    for s in SETS:
        p = os.path.join(picks_dir, f'{s}.csv')
        for (key, crop), g in V.read_picks(p, s).items():
            ck = f'{s}|{key}|{crop}'
            e = meta.get(ck)
            if not e:
                continue
            idx = {n: i for i, n in enumerate(e['names'])}
            for a_, b_, pick, _kind in g['rows'].values():
                if pick == 'T':
                    continue
                recs.append(dict(set=s, ck=ck, a=idx[a_], b=idx[b_], y=1 if pick == 'L' else 0, iso=e['iso']))
    return recs


def merged_feats(fr, box, src):
    """the merged14 input dict of a frame with the box inputs box = (fa_p, fa_tile75, es_n50) and the z-map src"""
    from field import emptytarget

    raw = fr['base']['raw']
    noise = fr['base'].get('noise')
    tdm = tdf = math.nan
    if raw.get('td') and noise:
        bg = raw.get('bg')
        tdm, tdf = emptytarget.detail_snr(
            emptytarget.unpack(raw['td']), float(noise[0]), float(bg if bg is not None else noise[1])
        )
    return dict(
        fa_p=box[0],
        fa_tile75=box[1],
        es_n50=box[2],
        x_E=raw.get('x_E'),
        sn_ref=raw.get('sn_ref'),
        airy=raw.get('airy') or 0.0,
        tdm=tdm,
        tdf=tdf,
        box_src='jpeg' if src == 'jpeg' else 'raw',
    )


def frozen_uhat(meta, F, name, src):
    """per burst: u_hat of every frame by the shipped merged14 with the box inputs of pipeline `name` (None where missing)"""
    from field import merged

    out = {}
    for ck, e in meta.items():
        u = [None] * len(e['frames'])
        feats, ids = [], []
        for k, fr in enumerate(e['frames']):
            r = F.get(f'{ck}#{k}')
            if not r or fr['base'].get('raw') is None or fr['base'].get('tg_state'):
                continue
            box = r[name]['f'] or [None, None, None]
            feats.append(merged_feats(fr, box, src))
            ids.append(k)
        if feats:
            for k, x in zip(ids, merged.burst_explain(feats)):
                if x.get('uhat') is not None:
                    u[k] = -float(x['uhat'])  # higher = sharper
        out[ck] = u
    return out


def verdict(recs, getv):
    v = np.full(len(recs), np.nan)
    for i, r in enumerate(recs):
        sa, sb = getv(r['ck'], r['a']), getv(r['ck'], r['b'])
        if sa is None or sb is None or sa == sb:
            continue
        v[i] = float((sa > sb) == bool(r['y']))
    return v


GROUPS = (
    ('fit sets C+P+R', lambda r: r['set'] in ('C', 'P', 'R')),
    ('fit sets + V', lambda r: True),
    ('C', lambda r: r['set'] == 'C'),
    ('P', lambda r: r['set'] == 'P'),
    ('R', lambda r: r['set'] == 'R'),
    ('V', lambda r: r['set'] in ('V1', 'V2')),
    ('field P+R+V', lambda r: r['set'] != 'C'),
)


def eval_pass(a):
    meta = json.load(open(os.path.join(a.x, 'meta.json')))
    res = json.load(open(a.feat))
    F = res['frames']
    recs = [r for r in pairs_of(a.picks, meta) if r['iso'] is not None and r['iso'] < 1600]
    units = np.array([r['ck'] for r in recs])
    names = [n for n in next(iter(F.values())) if not n.startswith('_')]
    lines = []

    def say(*x):
        t = ' '.join(str(y) for y in x)
        print(t, flush=True)
        lines.append(t)

    say(f'decided pairs below ISO 1600: {len(recs)} in {len(set(units))} bursts (owner picks, HUMAN)')
    arms = {}
    for n in names:
        for j, col in enumerate(('fa_p', 'tile75', 'es_n50')):

            def g(ck, k, n=n, j=j):
                r = F.get(f'{ck}#{k}')
                if not r or not r[n]['f']:
                    return None
                return r[n]['f'][j]

            arms[(n, col)] = verdict(recs, g)
        for src in ('jpeg', 'raw'):
            U = frozen_uhat(meta, F, n, src)
            arms[(n, f'm14/{src}')] = verdict(recs, lambda ck, k, U=U: U[ck][k])
    for col in ('fa_p', 'tile75', 'es_n50', 'm14/jpeg', 'm14/raw'):
        for gname, f in GROUPS:
            m = np.array([f(r) for r in recs])
            if not m.any():
                continue
            say(f'\n### {col}, {gname}: agreement, minus J, minus S (paired, burst bootstrap)')
            say('| pipeline | agreement | - J | - S | rms to J |')
            say('|---|---|---|---|---|')
            for n in names:
                v = arms[(n, col)][m]
                rms = np.median([F[k][n]['rms'] for k in F])
                say(
                    f'| {n} | {L.fmt(L.boot(units[m], v))} | {L.fmt(L.boot(units[m], v, arms[("J", col)][m]), True)} | '
                    f'{L.fmt(L.boot(units[m], v, arms[("S", col)][m]), True)} | {rms:.1f} |'
                )
    with open(a.out, 'w') as f:
        f.write('\n'.join(lines) + '\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--x', required=True)
    ap.add_argument('--picks')
    ap.add_argument('--feat')
    ap.add_argument('--what', default='features')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    if a.what == 'features':
        features_pass(a)
    else:
        eval_pass(a)


if __name__ == '__main__':
    main()
