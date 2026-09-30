# SPDX-License-Identifier: GPL-3.0-or-later
# THROWAWAY spike (flat-detail, 2026-09-30): prototype code, not part of the runtime.
"""Shared code of fitcand.py and evalstacks.py: the data tables, the candidate models and their weighted L2 logistic.

Data
  rated  the 854 frames of the study table merged_v2.csv (labels: the user's ratings as stored in a scratch copy,
         positive = graded sharp), joined to the per-frame features of featpass.py on the path. The table has the
         J5 features of the time of that study (fa_p of an older library build, es), featpass.py has the current
         library's values. --src table (primary, as analysis-scripts/merged/fit_merged3.py) takes fa_p, fa_tile75,
         fa_hf, fa_ob from the table, --src current from featpass.py; es comes from the table either way (it is a
         burst feature) and fa_sn from featpass.py (the re-measured noise, as fit_merged3.py).
  stacks the model inputs of the focus stacks (stackfeat.py) and their area features (featpass.py).

Area features (from featpass.py, JPEG luma band-pass energy per 16 px cell inside the box, contrast-normalised and
noise-subtracted): a_lp25, a_lp50 = log10 of the 25th and 50th percentile over cells at DoG scale j1 (sigma 1, 2),
a_cov = share of cells above 3 noise variances, a_flat = log10 (p50 / p95), a_lp50b = log10 p50 at scale j2
(sigma 2, 4).

Models: a logistic on standardised features (median fill, z clipped to +-6, as field/merged.py). The main form has
the noise term Ln = clip(log2(fa_sn / s0), lo, hi) as main effect and in an interaction with every feature
(merged3); the J5 form has none. L2 penalty lambda 5 on the standardised weights (bias unpenalised), optionally
multiplied per feature, optional sample weights.
"""
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..', 'merged'))
import fit_noise_term as F   # noqa: E402
from field import merged     # noqa: E402

LAM = 5.0                    # L2 on the standardised weights
EPS = 1e-6                   # floor of the energy percentiles before the logarithm
JPEG = ('fa_p', 'es', 'fa_tile75', 'fa_hf', 'fa_ob')
RAW = ('lum_r2post', 'lum_z2_log10')
AREA = ('a_lp25', 'a_lp50', 'a_cov', 'a_flat', 'a_lp50b')
PEAKY = ('es', 'fa_hf', 'fa_ob')          # the peak-edge features candidate B drops
PEAKY4 = PEAKY + ('fa_tile75',)           # the ones candidate B2 penalises harder
PEN = 8.0                                 # B2 penalty multiplier on PEAKY4 (lambda 40)
S0 = merged.MAIN['s0']                    # noise reference of merged3

# candidate -> (main features or None, J5 features, penalty multipliers)
CANDS = {
    'A': (JPEG + RAW + AREA, JPEG + AREA, {}),
    'B': (tuple(f for f in JPEG + RAW + AREA if f not in PEAKY), tuple(f for f in JPEG + AREA if f not in PEAKY), {}),
    'B2': (JPEG + RAW + AREA, JPEG + AREA, {f: PEN for f in PEAKY4}),
    'C': (None, JPEG + AREA, {}),
    'C2': (None, tuple(f for f in JPEG + AREA if f not in PEAKY), {}),
}
BASE = {'M3': (JPEG + RAW, JPEG, {})}     # the merged3 form refitted in the same loop


def area_cols(d):
    """the AREA columns from the featpass columns j1_p25, j1_p50, j1_cov, j1_flat, j2_p50 of DataFrame d"""
    lg = lambda v: np.log10(np.maximum(v.astype(float), EPS))
    return pd.DataFrame(dict(a_lp25=lg(d['j1_p25']), a_lp50=lg(d['j1_p50']), a_cov=d['j1_cov'].astype(float),
                             a_flat=d['j1_flat'].astype(float), a_lp50b=lg(d['j2_p50'])), index=d.index)


def load_rated(table, feats, src='table'):
    """rated rows as a DataFrame: path, group, iso, y, the JPEG and RAW feature columns, fa_sn, the AREA columns"""
    t = pd.read_csv(table)
    f = pd.read_csv(feats)
    f = f[f['set'] == 'rated'].drop(columns=['set'])
    m = t.merge(f, on='path', suffixes=('', '_f'))
    assert len(m) == len(t), 'feature rows missing for %d frames' % (len(t) - len(m))
    if src == 'current':
        for c in ('fa_p', 'fa_tile75', 'fa_hf', 'fa_ob'):
            m[c] = m[c + '_f']
    m['fa_sn'] = m['fa_sn_f']
    m['lum_r2post'] = m['n_lum_r2post'].astype(float)
    m['lum_z2_log10'] = np.log10(np.maximum(m['n_lum_z2'].astype(float), 0.3))
    m['y'] = m['y'].astype(int)
    m = pd.concat([m, area_cols(m)], axis=1)
    return m[['path', 'group', 'iso', 'y'] + list(JPEG + RAW + AREA) + ['fa_sn']].reset_index(drop=True)


def main_ok(d):
    """rows the main model scores: ISO >= 1600 (its fitted range), both RAW features and the noise present"""
    return ((d['iso'] >= 1600) & np.isfinite(d['lum_r2post']) & np.isfinite(d['lum_z2_log10']) & np.isfinite(d['fa_sn'])).to_numpy()


def ln_term(sn, lo=None, hi=None):
    """log2(fa_sn / s0), clipped to [lo, hi] when given"""
    v = np.log2(np.maximum(np.asarray(sn, float), 1e-9) / S0)
    return v if lo is None else np.clip(v, lo, hi)


def fit_w(Xa, y, reg, sw=None, iters=60):
    """weighted L2 logistic by Newton steps; Xa includes the bias column first; reg = per-column penalty"""
    n, p = Xa.shape
    sw = np.ones(n) if sw is None else np.asarray(sw, float)
    w = np.zeros(p)
    for _ in range(iters):
        pr = 1 / (1 + np.exp(-np.clip(Xa @ w, -30, 30)))
        g = Xa.T @ (sw * (pr - y)) + reg * w
        H = (Xa * (sw * pr * (1 - pr))[:, None]).T @ Xa + np.diag(reg) + 1e-6 * np.eye(p)
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


class Cand:
    """one fitted model: features, standardiser, weights; main = with the noise term"""

    def __init__(self, feats, main, pen, d, y, sw=None):
        self.feats, self.main, self.pen = tuple(feats), main, dict(pen)
        X = d[list(self.feats)].to_numpy(float)
        self.st = F.Std(X)
        self.lo = self.hi = None
        t = None
        if main:
            ln = ln_term(d['fa_sn'])
            self.lo, self.hi = (float(v) for v in np.percentile(ln[np.isfinite(ln)], [2, 98]))
            t = np.clip(ln, self.lo, self.hi)[:, None]
        Z = self.st(X)
        D = F.design(Z, t)
        mult = np.array([self.pen.get(f, 1.0) for f in self.feats])
        reg = LAM * np.r_[0.0, np.tile(mult, 2 if main else 1), [1.0] if main else []]
        self.w = fit_w(np.c_[np.ones(len(D)), D], y, reg, sw)

    def logit(self, d):
        X = d[list(self.feats)].to_numpy(float)
        t = None
        if self.main:
            t = np.clip(ln_term(d['fa_sn']), self.lo, self.hi)[:, None]
        return np.c_[np.ones(len(X)), F.design(self.st(X), t)] @ self.w

    def coefs(self):
        """(names, weights) for the note: bias, then main effects, then (main) interactions and the noise term"""
        p = len(self.feats)
        names = ['bias'] + list(self.feats)
        w = list(self.w[:1 + p])
        if self.main:
            names += [f + '*Ln' for f in self.feats] + ['Ln']
            w += list(self.w[1 + p:])
        return names, [float(v) for v in w]


def fit_pair(spec, dr, y, sw=None, rows=None):
    """(main model or None, J5 model) of one candidate spec on the rated frame DataFrame dr; the main model is fitted
    on the main_ok rows only"""
    mf, jf, pen = spec
    mo = main_ok(dr)
    mm = None
    if mf is not None:
        mm = Cand(mf, True, pen, dr[mo], y[mo], None if sw is None else sw[mo])
    j5 = Cand(jf, False, pen, dr, y, sw)
    return mm, j5


def score_pair(pair, d, route_main):
    """logit of every row of d: the main model on route_main rows (when the candidate has one), else the J5 model"""
    mm, j5 = pair
    s = j5.logit(d)
    if mm is not None and route_main.any():
        s = np.where(route_main, mm.logit(d), s)
    return s


def published(d, route_main):
    """the runtime's merged3 / J5 logit (field/merged.py coefficients) on the rows of d, main where route_main"""
    out = np.zeros(len(d))
    recs = d.to_dict('records')
    for i, r in enumerate(recs):
        if route_main[i]:
            out[i] = merged.logit(r)
        else:
            out[i] = merged.J5['bias'] + sum(w * merged._z(r.get(k), med, mu, sd) for k, w, med, mu, sd in merged.J5['terms'])
    return out


def sig(s):
    return 1 / (1 + np.exp(-np.clip(s, -30, 30)))


STACK_W = 0.05               # weight of one stack frame in the with-stack variants
PAIR_W = 1.0                 # weight of each frame of the spider pair (the user's pairwise statement)
SPIDER = ('olympus', 1)      # (set, stack) of the spider stack; frame 14 is to rank above frame 25 (0-based frame numbers)
SPIDER_PAIR = (14, 25)
THR = 0.7                    # agent label: curve c >= THR (as analysis-scripts/stacks/eval_stacks.py)


def load_stacks(frames, feats, curves, frames_b, head):
    """the focus-stack frames: dict 'a' (camera box; every stack) and 'b' (the cats card with the head box injected).
    Each a DataFrame sorted by (set, stack, idx) with the JPEG / RAW / AREA columns, fa_sn, route_main (the runtime's
    merged model picked the main form), mg_p (the runtime's Fusion Score), cp (area curve) and ce (mean curve), both
    0..1 per stack and AGENT LABELS; the cats rows of both carry the head-region curves. excluded = canon_0929
    stack 1 (listed, in no pooled number and no training)"""
    fr = pd.read_csv(frames)
    ft = pd.read_csv(feats).drop_duplicates(['set', 'file'])
    cv = pd.read_csv(curves)
    cv['set'] = cv['set'].replace({'cats_head': 'cats'})
    cv = cv[cv['set'] != 'cats_box']
    cv = cv.drop_duplicates(['set', 'stack', 'file'])[['set', 'stack', 'file', 'cp', 'ce']]

    def build(fr, ft):
        d = fr.merge(ft[['set', 'file', 'j1_p25', 'j1_p50', 'j1_cov', 'j1_flat', 'j2_p50']], on=['set', 'file'], how='left')
        d = pd.concat([d, area_cols(d)], axis=1)
        d = d.merge(cv, on=['set', 'stack', 'file'], how='left')
        d['route_main'] = (d['mg_model'] == 'main').to_numpy()
        d['excluded'] = (d['set'] == 'canon_0929') & (d['stack'] == 1)
        return d.sort_values(['set', 'stack', 'idx']).reset_index(drop=True)
    a = build(fr, ft)
    hd = pd.read_csv(head)
    hd['set'] = 'cats'
    b = build(pd.read_csv(frames_b), hd.drop_duplicates(['set', 'file']))
    return dict(a=a, b=b)


def stack_train(stk, exclude=None, pair=True):
    """training rows of the with-stack variants: DataFrame with y (agent label of the area curve, c >= THR), sw and the
    feature columns, from the camera-box frames of every stack except the cats card, whose rows come from the head-box
    run (the region the labels belong to); excluded stacks and the (set, stack) in `exclude` left out; with the spider
    pair at PAIR_W (label 1 for frame 14, 0 for frame 25) when pair and the spider stack is not excluded. Only frames
    with a library p"""
    a, b = stk['a'], stk['b']
    d = pd.concat([a[a['set'] != 'cats'], b], ignore_index=True)
    d = d[~d['excluded'] & np.isfinite(d['fa_p'])]
    if exclude is not None:
        d = d[~((d['set'] == exclude[0]) & (d['stack'] == exclude[1]))]
    d = d.copy()
    d['y'] = (d['cp'] >= THR).astype(int)
    d['sw'] = STACK_W
    if pair and exclude != SPIDER:
        sp = d[(d['set'] == SPIDER[0]) & (d['stack'] == SPIDER[1])]
        for k, yy in zip(SPIDER_PAIR, (1, 0)):
            d.loc[sp[sp['idx'] == k].index, ['y', 'sw']] = [yy, PAIR_W]
    return d.reset_index(drop=True)
