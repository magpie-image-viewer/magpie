#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-19). merged14 design: the model, the fits and the metrics on the cached crops.
"""Library of the merged14 evaluation (imported by 2026-10-19-m14-eval.py). It re-implements the merged12/13 two-stage model
(field/merged.py burst_explain) over an arbitrary named term list so that term sets can be compared, and checks itself against
the runtime on the shipped weights (arm A must reproduce merged.burst_explain to rounding).

Model (log2 sensor px):
  stage A  C = sum_j w_j (phi_j - burst median of phi_j)     missing reading -> 0 (it stands at the burst median)
  stage B  u_hat = b0 + b_Ln Ln + b_C C + b_zt med z_fa_tile75 + b_zx med z_x_E
  anchor   u_abs = u_one + (u_hat - u_hat(best)), u_one = u_hat of the best frame scored alone (C = 0)
  score    e = u_abs - (log2 hypot(D_PIX, airy) + BETA Ln), S = 100 2^-max(0, e), bands 74 / 45 / 28, likely cap
Inside a burst only C (and Ln, nearly flat) moves u_hat, so the in-burst order is the stage-A order.

Labels used by callers: the owner's pair picks (HUMAN); u_geo and the pair-fit u (HUMAN-derived). Never agent labels."""

import math
import os
import sys

import numpy as np

REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
from field import merged, rawfeat  # noqa: E402

LN = lambda sn: merged.noise_term(dict(sn_ref=sn))  # noqa: E731  (Ln, clipped, or None)


# ---------------------------------------------------------------------------------------------------------------------
# per-frame readings
# ---------------------------------------------------------------------------------------------------------------------
def lum_of(fr, a=None):
    """(lum_r2post, lum_z2_log10, r2 raw ratio) of a cached frame from its a-independent sums, with the frame's noise line a
    (the folder-chain analogue; the crop's own slope fails at low ISO, KNOWLEDGE 5am). NaN when missing"""
    s = fr.get('lum')
    if not s or 'error' in s:
        return math.nan, math.nan, math.nan
    a = a if a is not None else (fr['noise'][0] if fr.get('noise') else math.nan)
    d = rawfeat.lum_from_sums(s, float(a) if a is not None else math.nan, 0.0)
    return d['lum_r2post'], d['lum_z2_log10'], d['r2']


def xs_bands(fr):
    """band sums of the radial G1 x G2 cross spectrum (cycles per sensor px): coarse [0.0125, 0.0375), mid [0.0375, 0.0875),
    fine [0.0875, 0.25]; each (signal S = sum Re, noise sd = sqrt(sum Im^2)). None when missing"""
    x = fr.get('xs')
    if not x or 'error' in x:
        return None
    re, im2 = np.array(x['re']), np.array(x['im2'])
    edges = dict(coarse=(1, 3), mid=(3, 7), fine=(7, 20))  # bin k covers [k, k+1) x 0.0125
    return {b: (float(re[i:j].sum()), float(math.sqrt(im2[i:j].sum()))) for b, (i, j) in edges.items()}


def xs_profile(fr):
    """(z per bin, S per bin normalised by the coarse band) of the cross spectrum, or None"""
    x = fr.get('xs')
    if not x or 'error' in x:
        return None
    re, im = np.array(x['re']), np.sqrt(np.maximum(np.array(x['im2']), 1e-30))
    return re / im, re


def inputs(fr, src='raw'):
    """the merged input dict of a cached frame for the box-input source src: 'raw' (the RAW Box of this cache) or 'jpg' (the
    embedded JPEG box readings in place of fa_p, fa_tile75, es_n50); None when the frame has no RAW reading on the crop"""
    r = fr.get('raw')
    if r is None:
        return None
    d = dict(fa_p=r['fa_p'], fa_tile75=r['fa_tile75'], sn_ref=r['sn_ref'], es_n50=r['es_n50'], x_E=r['x_E'])
    d['airy'] = r.get('airy') or 0.0
    if (
        src == 'jpg'
    ):  # the JPEG box readings, moved onto the RAW Box scale of merged.MAIN (z of J5's own mu, sd -> RAW mu, sd)
        j = fr.get('jpg') or {}
        raw_z = {k: (mu, sd) for k, _m, mu, sd in merged.MAIN['z']}
        for k, _w, _med, mu, sd in merged.J5['terms']:
            v = _f(j.get(k))
            d[k] = None if not math.isfinite(v) else raw_z[k][0] + raw_z[k][1] * (v - mu) / sd
        d['es_n50'] = j.get('es_n50')
    d['gd_z'], d['bl_rel'] = fr.get('gd_z'), fr.get('bl_rel')
    return d


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v if math.isfinite(v) else math.nan


def phi(d, fr, names, extra=None):
    """the values of the named stage-A terms of one frame (NaN where a burst-relative reading is missing). d: inputs();
    fr: the cached frame (for lum / xs terms); extra: a dict of further per-frame readings by name"""
    L = merged.noise_term(d)
    z = [merged._z(d.get(k), med, mu, sd) for k, med, mu, sd in merged.MAIN['z']]
    g, b, e = _f(d.get('gd_z')), _f(d.get('bl_rel')), _f(d.get('es_n50'))
    base = dict(
        z_fa_p=z[0],
        z_fa_tile75=z[1],
        z_x_E=z[2],
        xrel=math.log(max(g, 0.0) + 0.1) if math.isfinite(g) else math.nan,
        bl=b / 5.0 if math.isfinite(b) else math.nan,
        les=math.log(e) if math.isfinite(e) and e > 0 else math.nan,
    )
    if extra:
        base.update(extra)
    out = []
    for n in names:
        if n.startswith('Lx_'):
            out.append(L * base[n[3:]])
        else:
            out.append(base[n])
    return np.array(out, float), L, z


# ---------------------------------------------------------------------------------------------------------------------
# the model over one burst
# ---------------------------------------------------------------------------------------------------------------------
def centre(P):
    ok = np.isfinite(P)
    med = np.zeros(P.shape[1])
    for j in range(P.shape[1]):
        if ok[:, j].any():
            med[j] = np.median(P[ok[:, j], j])
    return np.where(ok, P - med, 0.0)


class Burst:
    """the frames of one burst with a main-model reading (the scored ones: a RAW reading on the crop, no Empty Target state),
    their term matrix and stage-B inputs. idx: positions in the cached burst"""

    def __init__(self, frames, names, src='raw', extra_of=None, keep=None):
        self.idx, rows, Ls, Zs, ds = [], [], [], [], []
        for k, fr in enumerate(frames):
            if keep is not None and not keep(k, fr):
                continue
            d = inputs(fr, src) if fr.get('raw') else None
            if d is None or fr.get('tg_state') or merged.which(d) != 'main':
                continue
            p, L, z = phi(d, fr, names, extra_of(k, fr) if extra_of else None)
            self.idx.append(k)
            rows.append(p)
            Ls.append(L)
            Zs.append(z)
            ds.append(d)
        self.n = len(self.idx)
        self.P = np.array(rows).reshape(self.n, len(names))
        clip = float(os.environ.get('M14_CLIP_TD', '0') or 0)
        if (
            clip > 0 and self.n
        ):  # the Detail SNR terms: each frame within +-clip (log10 units) of the burst median, then Lx again
            L_ = np.array(Ls, float)
            for i, nm in enumerate(names):
                if nm.startswith('td') and np.isfinite(self.P[:, i]).any():
                    med = np.nanmedian(self.P[:, i])
                    self.P[:, i] = np.clip(self.P[:, i], med - clip, med + clip)
                    if 'Lx_' + nm in names:
                        self.P[:, names.index('Lx_' + nm)] = L_ * self.P[:, i]
        self.D = centre(self.P) if self.n else self.P
        self.L = np.array(Ls, float)
        self.Z = np.array(Zs, float).reshape(self.n, 3)
        self.d = ds

    def uhat(self, w, b):
        """u_hat per scored frame for stage-A weights w and stage B b = (b0, b_Ln, b_C, b_zt, b_zx)"""
        if not self.n:
            return np.zeros(0), np.zeros(0)
        C = self.D @ w
        med = np.median(self.Z, axis=0)
        return b[0] + b[1] * self.L + b[2] * C + b[3] * med[1] + b[4] * med[2], C

    def levels(self, w, b, bands=merged.BANDS):
        """(u_hat, u_abs, e, S, level index, capped) per scored frame, as merged.burst_explain"""
        uh, _C = self.uhat(w, b)
        if not self.n:
            return (np.zeros(0),) * 6
        j = int(np.argmin(uh))
        u_one = b[0] + b[1] * self.L[j] + b[3] * self.Z[j, 1] + b[4] * self.Z[j, 2]  # the best frame alone: C 0, own z
        gamma = float(
            os.environ.get('M14_GAMMA', '1') or 1
        )  # level-stage spread factor (1: as fitted; ranking unchanged)
        u_abs = u_one + gamma * (uh - uh[j])
        airy = np.array([d.get('airy') or 0.0 for d in self.d])
        e = u_abs - merged.u_limit(airy, self.L)
        S = merged.score_of(e)
        capped = np.array([bool(merged.cap_why(d)) for d in self.d])
        return uh, u_abs, e, S, merged.level_index(S, capped, bands), capped


SHIP_NAMES = list(merged.PHI)
SHIP_W = np.array(merged.STAGE_A, float)
SHIP_B = np.array([merged.STAGE_B[i] for i in (0, 1, 2, 4, 5)], float)


def check_runtime(frames_list):
    """max |u_hat - merged.burst_explain u_hat| and the level mismatch count over the bursts, shipped model"""
    dmax, mism = 0.0, 0
    for frames in frames_list:
        B = Burst(frames, SHIP_NAMES)
        if not B.n:
            continue
        uh, _ua, _e, S, lv, _c = B.levels(SHIP_W, SHIP_B)
        ref = merged.burst_explain(B.d)
        dmax = max(dmax, float(np.max(np.abs(uh - np.array([r['uhat'] for r in ref])))))
        dmax = max(dmax, float(np.max(np.abs(S - np.array([r['score'] for r in ref])))))
        mism += sum(merged.LEVELS[int(a)] != r['level'] for a, r in zip(lv, ref))
    return dmax, mism


# ---------------------------------------------------------------------------------------------------------------------
# fits
# ---------------------------------------------------------------------------------------------------------------------
def fit_pairwise(X, y, lam, iters=80, sw=None):
    """ridge pairwise logistic, Newton with step halving: maximise sum y log s + (1 - y) log (1 - s) - lam |w|^2,
    s = sigmoid(X w) (X standardised by the caller)"""
    n, dd = X.shape
    w = np.zeros(dd)
    sw = np.ones(n) if sw is None else np.asarray(sw, float) * n / np.sum(sw)  # row weights, mean 1

    def obj(w):
        t = np.clip(X @ w, -30, 30)
        return float(np.sum(sw * (y * t - np.logaddexp(0, t))) - lam * w @ w)

    f0 = obj(w)
    for _ in range(iters):
        s = 1 / (1 + np.exp(-np.clip(X @ w, -30, 30)))
        g = X.T @ (sw * (y - s)) - 2 * lam * w
        H = (X * (sw * s * (1 - s))[:, None]).T @ X + 2 * lam * np.eye(dd)
        step = np.linalg.solve(H, g)
        t = 1.0
        while t > 1e-4:
            f1 = obj(w + t * step)
            if f1 >= f0 - 1e-12:
                break
            t /= 2
        w = w + t * step
        if abs(f1 - f0) < 1e-10:
            break
        f0 = f1
    return w


def fit_stage_a(X, y, lam=1.0, sw=None):
    """raw-unit weights from pair differences X (a minus b, of the centred terms) and y (1: a sharper). Sharper = larger C.
    sw: optional row weights (for example 1 / pairs of the row's burst)"""
    sd = X.std(0) + 1e-9
    return fit_pairwise(X / sd, y, lam, sw=sw) / sd


def fit_stage_b(rows):
    """least squares of u on [1, Ln, C, med z_tile75, med z_x_E] -> b (5,)"""
    X = np.array([r[1] for r in rows])
    u = np.array([r[2] for r in rows])
    return np.linalg.lstsq(X, u, rcond=None)[0]


def k_of(rows, b):
    X = np.array([r[1] for r in rows])
    u = np.array([r[2] for r in rows])
    s = float(np.sqrt(np.mean((X @ b - u) ** 2)))
    return math.pi / (math.sqrt(3) * s), s


# ---------------------------------------------------------------------------------------------------------------------
# bootstrap
# ---------------------------------------------------------------------------------------------------------------------
def boot(units, v, ref=None, draws=2000, seed=1):
    """cluster bootstrap of the mean of v (or of v - ref on rows where both are defined): (pt, lo, hi, n, clusters) or None"""
    v = np.asarray(v, float)
    m = ~np.isnan(v) if ref is None else (~np.isnan(v) & ~np.isnan(np.asarray(ref, float)))
    if m.sum() == 0:
        return None
    x = v[m] if ref is None else v[m] - np.asarray(ref, float)[m]
    u, inv = np.unique(np.asarray(units)[m], return_inverse=True)
    k = np.bincount(inv, weights=x, minlength=len(u))
    n = np.bincount(inv, minlength=len(u)).astype(float)
    ix = np.random.default_rng(seed).integers(0, len(u), size=(draws, len(u)))
    q = np.percentile(k[ix].sum(1) / np.maximum(n[ix].sum(1), 1), [2.5, 97.5])
    return float(x.mean()), float(q[0]), float(q[1]), int(m.sum()), len(u)


def fmt(c, sign=False):
    if c is None:
        return '-'
    f = (lambda x: f'{100 * x:+.1f}') if sign else (lambda x: f'{100 * x:.1f}')
    return f'{f(c[0])} [{f(c[1])}, {f(c[2])}] ({c[3]}/{c[4]})'
