# THROWAWAY spike code (RAW scorer v3, 2026-10-06). Not runtime. numpy only.
"""Shared pieces of the v3 analysis: statistics (AUC, burst bootstrap, paired differences, ridge logistic, LOBO; copied
from m854_analyze.py, whose module runs on import), the three data sets (854 study frames, round-2 tiles, base
reference rows) as dicts of numpy columns with one set of names, and the RAW candidate design matrices.

Data sets (all labels are the user's own HUMAN judgements, none are agent labels):
  load854()   the 854 study frames of merged_v2.csv, rows kept as in m854_analyze (fa_tile75, fa_sn, v1 and v2 finite),
              y_a = grade sharp, y_b = sharp or slight, group = burst
  loadtiles() the round-2 picks at the top-disagreement tile; y = 1 sharp / 0 soft by the chosen reading's tile rank
              (>= 0.67 / <= 0.33), mid = no label (y = nan); group = burst
  loadref()   the reference sample (role_v2 == ref) of the picker, the per-stratum distribution a rank is read against
"""

import csv
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', 'picker'))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))
RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')
V3 = os.environ.get('V3_OUT', os.path.join(RN, 'v3'))
SEED = 20261006
JPEG = ('fa_p', 'es', 'fa_tile75', 'fa_hf', 'fa_ob')
BANDS = [
    ('ISO <1600', lambda i: i < 1600),
    ('ISO 1600-5000', lambda i: (i >= 1600) & (i <= 5000)),
    ('ISO >=6400', lambda i: i >= 6400),
]


def fnum(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return float('nan')
    return v if math.isfinite(v) else float('nan')


def col(rows, k):
    return np.array([fnum(r.get(k)) for r in rows])


# ---- statistics ---------------------------------------------------------------------------------------------------
def auc(x, y):
    """Mann-Whitney AUC of x for y == 1, ties count half; nan when a class is empty"""
    pos = x[y == 1]
    neg = np.sort(x[y == 0])
    if len(pos) == 0 or len(neg) == 0:
        return float('nan')
    return float(
        ((np.searchsorted(neg, pos, 'left') + np.searchsorted(neg, pos, 'right')) * 0.5).sum() / (len(pos) * len(neg))
    )


def resamples(groups, nb):
    """nb index arrays: bursts resampled with replacement"""
    rng = np.random.default_rng(SEED)
    ub, inv = np.unique(groups, return_inverse=True)
    gi = [np.where(inv == i)[0] for i in range(len(ub))]
    return [np.concatenate([gi[i] for i in rng.integers(0, len(gi), len(gi))]) for _ in range(nb)]


def pct(v):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return (
        (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))) if len(v) >= 50 else (float('nan'), float('nan'))
    )


def f3(a, lo, hi):
    return 'n/a' if not np.isfinite(a) else f'{a:.3f} [{lo:.3f}, {hi:.3f}]'


def cond_stats(S, y, mask, RS, names, pairs):
    """AUC and burst-bootstrap CI of each score in names and paired differences (a, b) on the rows of mask (the same rows
    for all) -> (obs, cis, diffs (obs, lo, hi))"""
    obs = {n: auc(S[n][mask], y[mask]) for n in names}
    bs = {n: [] for n in names}
    for idx in RS:
        i = idx[mask[idx]]
        yi = y[i]
        for n in names:
            bs[n].append(auc(S[n][i], yi))
    cis = {n: pct(bs[n]) for n in names}
    diffs = {}
    for a, b in pairs:
        lo, hi = pct(np.array(bs[a]) - np.array(bs[b]))
        diffs[(a, b)] = (obs[a] - obs[b], lo, hi)
    return obs, cis, diffs


def fit(A, y, lam):
    """ridge logistic by Newton, intercept first and unpenalised"""
    n, p = A.shape
    A = np.hstack([np.ones((n, 1)), A])
    w = np.zeros(p + 1)
    R = np.eye(p + 1) * lam
    R[0, 0] = 0.0
    for _ in range(80):
        pr = 1.0 / (1.0 + np.exp(-np.clip(A @ w, -30, 30)))
        g = A.T @ (pr - y) + R @ w
        H = (A * (pr * (1 - pr))[:, None]).T @ A + R + 1e-9 * np.eye(p + 1)
        st = np.linalg.solve(H, g)
        w -= st
        if np.abs(st).max() < 1e-9:
            break
    return w


def zs(Xtr, Xte):
    """median fill of a missing x, standardise on the training rows, clip +-6 (as merged._z)"""
    med = np.nanmedian(Xtr, axis=0)
    med = np.where(np.isfinite(med), med, 0.0)
    Xtr = np.where(np.isfinite(Xtr), Xtr, med)
    Xte = np.where(np.isfinite(Xte), Xte, med)
    mu, sd = Xtr.mean(0), Xtr.std(0)
    sd = np.where(sd > 0, sd, 1.0)
    return np.clip((Xtr - mu) / sd, -6, 6), np.clip((Xte - mu) / sd, -6, 6)


def fit_score(Xtr, ytr, Xte, lam):
    """fit on the rows (Xtr, ytr), score Xte -> logit"""
    a, b = zs(Xtr, Xte)
    w = fit(a, ytr, lam)
    return w[0] + b @ w[1:]


def lobo(X, y, groups, lam, rows=None):
    """leave-one-burst-out out-of-fold logit; rows (bool) selects the labelled rows, the others get nan"""
    rows = np.ones(len(y), bool) if rows is None else rows
    oof = np.full(len(y), np.nan)
    for g in np.unique(groups[rows]):
        te = rows & (groups == g)
        tr = rows & ~te
        oof[te] = fit_score(X[tr], y[tr], X[te], lam)
    return oof


def rank_in(sample, x):
    """percentile rank of x among sample + x (average rank of ties), in [0, 1] (picker/measure.py pct_rank_in)"""
    s = np.sort(np.asarray(sample, float))
    s = s[np.isfinite(s)]
    if not np.isfinite(x) or len(s) == 0:
        return float('nan')
    lo, hi = np.searchsorted(s, x, 'left'), np.searchsorted(s, x, 'right')
    return float((lo + 0.5 * (hi - lo) + 0.5) / (len(s) + 1))


# ---- data ---------------------------------------------------------------------------------------------------------
def _by(rows, key):
    return {r[key]: r for r in rows}


NEW = ('sig_dn', 'sig_el', 'sig_log2_dn', 'sig_log2_el', 'flat_share', 'flatmid_share', 'flat_cells', 'ed_n_cand', 'ed_n_fit', 'ed_w_med', 'ed_w_q25', 'ed_cnr_med', 'ed_gmax', 'ed_noise_ratio', 'cls_edge', 'cls_texture', 'cls_bokeh', 'cls_featureless', 'v2m1_post', 'v2m1_z_REF', 'v2m1_z_B2', 'v2m1_r2_raw')  # fmt: skip


def load854():
    """the 854 study table rows kept as m854_analyze keeps them -> dict of arrays (see the module header)"""
    from field import merged
    import readings as RD

    mv = list(csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv'))))
    f2 = _by(csv.DictReader(open(os.path.join(RN, 'merged854', 'feat854.csv'))), 'key')
    f3_ = _by(csv.DictReader(open(os.path.join(V3, 'feat854_v3.csv'))), 'path')
    rows = [r for r in mv if r['path'] in f2 and r['path'] in f3_]
    D = {k: col(rows, k) for k in JPEG + ('fa_sn', 'iso')}
    D['group'] = np.array([r['group'] for r in rows])
    D['path'] = np.array([r['path'] for r in rows])
    D['grade'] = np.array([r['grade'] for r in rows])
    g2 = lambda k: np.array([fnum(f2[r['path']][k]) for r in rows])
    D['lum_r2post'], D['lum_z2_log10'] = g2('lum_r2post_v1'), g2('lum_z2_log10_v1')
    D['r2post_v2'], D['raw_tr2'], D['raw_tn'], D['z_B2_v2'], D['z_REF_v2'] = (
        g2('r2post_v2'),
        g2('raw_tr2'),
        g2('raw_tn'),
        g2('z_B2'),
        g2('z_REF'),
    )
    D['raw_sigma'], D['raw_z_hi'] = g2('raw_sigma'), g2('raw_z_hi')
    D['state'] = np.array([f2[r['path']]['state'] for r in rows])
    for k in NEW:
        D[k] = np.array([fnum(f3_[r['path']].get(k)) for r in rows])
    keep = (
        np.isfinite(D['fa_tile75'])
        & np.isfinite(D['fa_sn'])
        & np.isfinite(D['lum_r2post'])
        & np.isfinite(D['r2post_v2'])
    )
    D = {k: v[keep] for k, v in D.items()}
    D['y_a'] = (D['grade'] == 'sharp').astype(float)
    D['y_b'] = np.isin(D['grade'], ('sharp', 'slight')).astype(float)
    n = len(D['iso'])
    D['n'] = n
    j5 = [merged.logit({k: D[k][i] for k in JPEG}) for i in range(n)]
    D['j5_tot'] = np.array(j5)
    D['v1_tot'] = np.array(
        [
            RD.v1(dict(fa_sn=D['fa_sn'][i], lum_r2post=D['lum_r2post'][i], lum_z2_log10=D['lum_z2_log10'][i]))[0]
            for i in range(n)
        ]
    )
    return D


def loadtiles():
    """the round-2 tile table (feat_tiles.py tiles) -> dict of arrays; y nan for mid"""
    rows = list(csv.DictReader(open(os.path.join(V3, 'tiles_feat.csv'))))
    D = {k: col(rows, k) for k in JPEG + ('fa_sn', 'iso', 'j5_tot', 'v1_tot', 'lum_r2post', 'lum_z2_log10', 'r2post_v2', 'raw_tr2', 'raw_tn', 'tile_rank_j', 'tile_rank_v1', 'tile_rank_v2', 'pick', 'rel_p90', 'v2_z_B2', 'v2_z_REF', 'raw_sigma', 'raw_z_hi', 'tile_d', 'yolo_cov') + NEW}  # fmt: skip
    D['y'] = np.array([fnum(r['label']) for r in rows])
    D['group'] = np.array([r['burst'] for r in rows])
    D['rel'] = np.array([r['rel'] for r in rows])
    D['state'] = np.array([r['state'] for r in rows])
    D['stratum'] = np.array([r['stratum'] for r in rows])
    D['file'] = np.array([r['file'] for r in rows])
    D['n'] = len(rows)
    D['rows'] = rows
    return D


def loadref():
    """the picker's reference sample: v2.csv rows with role_v2 == ref, joined to frames.csv (v1 inputs) and refaf_feat.csv
    (the new columns) by rel -> dict of arrays"""
    v2 = [r for r in csv.DictReader(open(os.path.join(RN, 'pick', 'v2.csv'))) if r['role_v2'] == 'ref']
    fr = _by(csv.DictReader(open(os.path.join(RN, 'base', 'frames.csv'))), 'rel')
    nw = _by(csv.DictReader(open(os.path.join(V3, 'refaf_feat.csv'))), 'rel')
    rows = [r for r in v2 if r['rel'] in fr and r['rel'] in nw and r['state']]
    D = dict(
        stratum=np.array([r['stratum'] for r in rows]),
        state=np.array([r['state'] for r in rows]),
        rel=np.array([r['rel'] for r in rows]),
    )
    for k in ('r2post_v2', 'raw_tr2'):
        D[k] = col(rows, k)
    for k in ('lum_r2post', 'lum_z2_log10', 'iso'):
        D[k] = np.array([fnum(fr[r['rel']][k]) for r in rows])
    for k in NEW:
        D[k] = np.array([fnum(nw[r['rel']].get(k)) for r in rows])
    D['n'] = len(rows)
    return D


# ---- RAW candidate designs ----------------------------------------------------------------------------------------
LE0 = 9.0  # fixed centre of log2 electrons for the interaction terms (set from the 854 median in main of step2.py)


def design_v3(D, name, le0=None):
    """design matrix (n x p, raw values; zs standardises) and column names of a RAW-only candidate: v3a, v3b, v3c.
    a: v1 (lum_r2post, lum_z2_log10), v2 (r2post_v2, detail indicator), raw_tr2, log2 electrons (sig_log2_el) and the
       interactions of the three posteriors with the centred log electrons (the RAW stand-in of the merged Ln term)
    b: a + edge width median and q25, edge-measured indicator (>= 3 fitted edges), log1p fitted edges
    c: b + flat_share and flatmid_share (flatness)"""
    le0 = LE0 if le0 is None else le0
    le = D['sig_log2_el']
    lec = np.where(np.isfinite(le), le - le0, 0.0)
    det = (D['state'] == 'detail').astype(float)
    cols = dict(lum_r2post=D['lum_r2post'], lum_z2_log10=D['lum_z2_log10'], r2post_v2=D['r2post_v2'], detail=det, raw_tr2=D['raw_tr2'], log2_el=le)  # fmt: skip
    cols.update(inter_r2post=D['lum_r2post'] * lec, inter_z2=D['lum_z2_log10'] * lec, inter_v2=D['r2post_v2'] * lec)
    if name in ('v3b', 'v3c'):
        cols.update(
            ed_w_med=D['ed_w_med'],
            ed_w_q25=D['ed_w_q25'],
            ed_ok=(D['ed_n_fit'] >= 3).astype(float),
            ed_log_n=np.log1p(D['ed_n_fit']),
        )
    if name == 'v3c':
        cols.update(flat_share=D['flat_share'], flatmid_share=D['flatmid_share'])
    return np.stack(list(cols.values()), 1), list(cols)


def switch_v3s(D, ref_v1, ref_v2):
    """v3s: v2 where state == detail and ISO >= 6400, else v1, each as its percentile rank within the reference values
    given (ref_v1, ref_v2 arrays of the set being scored) -> scores"""
    v1 = np.array([rank_in(ref_v1, x) for x in D['lum_r2post']])
    v2 = np.array([rank_in(ref_v2, x) for x in D['r2post_v2']])
    use2 = (D['state'] == 'detail') & (D['iso'] >= 6400)
    return np.where(use2, v2, v1)
