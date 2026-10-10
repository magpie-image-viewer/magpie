# THROWAWAY spike code (Fusion calibration, 2026-10-10). Not runtime. numpy only.
"""Shared pieces of the Fusion calibration spike: the 835 rows of the 854 set (levdata.npz of analysis-scripts/rawnoise/levels,
merged8 inputs as refit_fusion.py builds them), the HUMAN four-grade labels, the merged8 form refit leave one burst out with
variants (ridge lambda, fit rows, nested recalibration), level cuts (fixed, refitted, noise-dependent) and the burst bootstrap
by burst weights. Labels: the user's own grades (verysoft / soft / slight / sharp); target a = sharp. No agent labels."""

import numpy as np

import dlib as DL
import levdata as LD
import levmodels as M
import t4_fusion as T4
import v3lib as L
from field import merged

NB = 2000
SEED = 20261006
SHIPPED_CUTS = merged.LEVELS  # 0.78 / 0.31 / 0.14 (sharp, likely, unsure)
S0, LO, HI = merged.MAIN['s0'], merged.MAIN['lo'], merged.MAIN['hi']
BANDS = [
    ('ISO <1600', lambda i: i < 1600),
    ('ISO 1600-5000', lambda i: (i >= 1600) & (i <= 5000)),
    ('ISO >=6400', lambda i: i >= 6400),
]


def ln_of(sn):
    """the merged Ln of a noise sigma"""
    return np.clip(np.log2(np.maximum(sn, 1e-6) / S0), LO, HI)


def logit(p):
    return M.logit_of(p)


def sig(z):
    return DL.sigmoid(z)


def load():
    """-> dict: X, sn, iso, grp, gi (grade 0..3, -1 none), gf (fresh-copy grade index), y (sharp), lab, ln, lnraw, path"""
    d = LD.load()
    out = dict(X=d['X'], sn=d['sn'], iso=d['iso'], grp=d['group'], path=d['path'])
    out['gi'] = LD.grade_index(d['grade854'])
    out['gf'] = LD.grade_index(d['gradefresh'])
    out['lab'] = out['gi'] >= 0
    out['y'] = (out['gi'] == 3).astype(float)
    out['ln'] = ln_of(d['sn'])
    out['lnraw'] = np.log2(d['sn'] / S0)
    return out


def fit_form(d, tr, lam=5.0, X=None):
    """one fit of the merged8 form on the rows tr (lambda lam) -> Fus"""
    old = T4.LAM_R
    T4.LAM_R = lam
    try:
        return T4.fit_fus(d['X'] if X is None else X, np.zeros((len(d['y']), 0)), d['sn'], d['iso'], d['y'], tr)
    finally:
        T4.LAM_R = old


def lobo_logit(d, fitrows, lam=5.0, Xfit=None):
    """out-of-fold logit of the form (held-out burst excluded from the fit; Xfit = inputs the fit sees, d['X'] scores)"""
    oof = np.full(len(d['y']), np.nan)
    Xs = d['X']
    Xf = Xs if Xfit is None else Xfit
    for g in np.unique(d['grp']):
        te = d['grp'] == g
        f = fit_form(d, fitrows & d['lab'] & ~te, lam, Xf)
        oof[te] = f.logit(Xs[te], d['sn'][te]) if Xfit is None else _score(f, Xs[te], d['sn'][te])
    return oof


def _score(f, X, sn):
    return f.logit(X, sn)


def platt_fit(z, ln, y, lam=0.1, use_ln=True):
    """recalibration logit' = a + b z (+ c Ln) -> weights (a, b[, c])"""
    A = np.stack([z, ln], 1) if use_ln else z[:, None]
    return L.fit(A, y, lam)


def platt_apply(w, z, ln, use_ln=True):
    return w[0] + w[1] * z + (w[2] * ln if use_ln else 0.0)


def platt_nested(d, fitrows, lam=5.0, use_ln=True):
    """leave-one-burst-out recalibration: for each held-out burst the form is fitted on the other bursts, its inner
    leave-one-burst-out logits on those bursts give the recalibration, which is applied to the held-out logits"""
    out = np.full(len(d['y']), np.nan)
    grp, lab = d['grp'], d['lab']
    ub = np.unique(grp)
    Xs, sn = d['X'], d['sn']
    for g in ub:
        te = grp == g
        tr = ~te
        inner = np.full(len(grp), np.nan)
        for h in ub:
            if h == g:
                continue
            th = grp == h
            f = fit_form(d, fitrows & lab & tr & ~th, lam)
            inner[th] = f.logit(Xs[th], sn[th])
        m = tr & lab
        w = platt_fit(inner[m], d['ln'][m], d['y'][m], use_ln=use_ln)
        f = fit_form(d, fitrows & lab & tr, lam)
        out[te] = platt_apply(w, f.logit(Xs[te], sn[te]), d['ln'][te], use_ln)
    return out


# ---- levels ---------------------------------------------------------------------------------------------------------------
def level(p, cuts):
    """0 soft, 1 unsure, 2 likely, 3 sharp by cuts (sharp, likely, unsure) of the shipped order"""
    return (p >= cuts[2]).astype(int) + (p >= cuts[1]) + (p >= cuts[0])


def ba_of(lv, gi):
    ok = gi >= 0
    rec = [(lv[ok & (gi == k)] == k).mean() for k in range(4) if (ok & (gi == k)).any()]
    return float(np.mean(rec))


def cuts_lobo(s, d, kind='ba'):
    """cuts refitted leave one burst out on the scores s (logit or p; ascending t1 < t2 < t3) -> (n, 3) array"""
    out = np.zeros((len(s), 3))
    for g in np.unique(d['grp']):
        te = d['grp'] == g
        tr = ~te & d['lab']
        gi = np.where(tr, d['gi'], -1)
        out[te] = M.fit_cuts(s, gi, kind)
    return out


def levels_cuts(s, cuts):
    """level 0..3 of the scores s by per-row ascending cuts (n, 3)"""
    return (s >= cuts[:, 0]).astype(int) + (s >= cuts[:, 1]) + (s >= cuts[:, 2])


def noise_cuts_lobo(z, d, slopes, kind='ba'):
    """noise-dependent cuts: cut_k(Ln) = a_k + b Ln on the logit scale z; per held-out burst b is chosen on a grid
    (the same b for the three cuts) and a_k are fitted by fit_cuts on s = z - b Ln of the other bursts -> (levels, chosen b)"""
    lv = np.zeros(len(z), int)
    bs = np.zeros(len(z))
    ln = d['ln']
    for g in np.unique(d['grp']):
        te = d['grp'] == g
        tr = ~te & d['lab']
        gi = np.where(tr, d['gi'], -1)
        best = None
        for b in slopes:
            s = z - b * ln
            c = M.fit_cuts(s, gi, kind)
            v = ba_of(M.apply_cuts(s[tr], c), d['gi'][tr])
            if best is None or v > best[0]:
                best = (v, b, c)
        _, b, c = best
        lv[te] = M.apply_cuts(z[te] - b * ln[te], c)
        bs[te] = b
    return lv, bs


# ---- bootstrap by burst weights ------------------------------------------------------------------------------------------
class Boot:
    """burst bootstrap: row-mean statistics through burst sums; draws shared by every statistic (paired differences)"""

    def __init__(self, grp, nb=NB, seed=SEED):
        self.ub, self.inv = np.unique(grp, return_inverse=True)
        rng = np.random.default_rng(seed)
        nbur = len(self.ub)
        self.W = np.stack([np.bincount(rng.integers(0, nbur, nbur), minlength=nbur) for _ in range(nb)]).astype(float)

    def mean(self, v, m):
        """(estimate, draws) of the mean of v over rows m"""
        v = np.where(m, v, 0.0)
        Sb = np.bincount(self.inv, v)
        Nb = np.bincount(self.inv, m.astype(float))
        with np.errstate(invalid='ignore', divide='ignore'):
            return Sb.sum() / Nb.sum(), (self.W @ Sb) / (self.W @ Nb)


def ci(est, dr):
    lo, hi = np.nanpercentile(dr, [2.5, 97.5])
    return est, lo, hi


def f3(t, sign=False):
    e, lo, hi = t
    s = '%+.3f [%+.3f, %+.3f]' if sign else '%.3f [%.3f, %.3f]'
    return s % (e, lo, hi)


# ---- offset recalibration and exact-agreement cuts (step 3 extras) --------------------------------------------------------
def off_fit(z, A, y, lam=0.1):
    """logit' = z + w0 + A w (b fixed 1): ridge logistic by Newton on the offset z, intercept unpenalised -> w (1 + A.shape[1])"""
    B = np.hstack([np.ones((len(z), 1)), A])
    w = np.zeros(B.shape[1])
    R = np.eye(B.shape[1]) * lam
    R[0, 0] = 0.0
    for _ in range(80):
        p = 1.0 / (1.0 + np.exp(-np.clip(z + B @ w, -30, 30)))
        g = B.T @ (p - y) + R @ w
        H = (B * (p * (1 - p))[:, None]).T @ B + R + 1e-9 * np.eye(len(w))
        st = np.linalg.solve(H, g)
        w -= st
        if np.abs(st).max() < 1e-9:
            break
    return w


def off_design(ln, kind):
    """design columns of the offset: 'ln' = [Ln], 'hinge' = [max(Ln - 0.475, 0)] (0.475 = tertile 3 edge of the 854 set), 'const' = []"""
    if kind == 'ln':
        return ln[:, None]
    if kind == 'hinge':
        return np.maximum(ln - 0.475, 0.0)[:, None]
    return np.zeros((len(ln), 0))


def offset_nested(d, fitrows, kind, lam=5.0):
    """nested leave one burst out offset recalibration (fit on inner out-of-fold logits of ISO >= 1600 rows of the other bursts)"""
    out = np.full(len(d['y']), np.nan)
    grp, lab = d['grp'], d['lab']
    ub = np.unique(grp)
    Xs, sn = d['X'], d['sn']
    for g in ub:
        te = grp == g
        inner = np.full(len(grp), np.nan)
        for h in ub:
            if h == g:
                continue
            th = grp == h
            inner[th] = fit_form(d, fitrows & lab & ~te & ~th, lam).logit(Xs[th], sn[th])
        m = ~te & lab & fitrows
        w = off_fit(inner[m], off_design(d['ln'][m], kind), d['y'][m])
        f = fit_form(d, fitrows & lab & ~te, lam)
        out[te] = f.logit(Xs[te], sn[te]) + w[0] + off_design(d['ln'][te], kind) @ w[1:]
    return out


def fit_cuts_exact(s, gi):
    """as levmodels.fit_cuts with the objective exact agreement (level equals grade)"""
    ok = (gi >= 0) & np.isfinite(s)
    s, g = s[ok], gi[ok]
    grid = np.unique(np.quantile(s, M.CUT_GRID))
    G = len(grid)
    cnt = np.zeros((4, G))
    for k in range(4):
        cnt[k] = np.searchsorted(np.sort(s[g == k]), grid, 'left')
    tot = np.array([(g == k).sum() for k in range(4)])
    i, j, k = np.meshgrid(np.arange(G), np.arange(G), np.arange(G), indexing='ij')
    sel = (i < j) & (j < k)
    i, j, k = i[sel], j[sel], k[sel]
    hit = cnt[0, i] + (cnt[1, j] - cnt[1, i]) + (cnt[2, k] - cnt[2, j]) + (tot[3] - cnt[3, k])
    b = int(np.argmax(hit))
    return grid[i[b]], grid[j[b]], grid[k[b]]


def cuts_lobo_exact(s, d):
    out = np.zeros((len(s), 3))
    for g in np.unique(d['grp']):
        te = d['grp'] == g
        out[te] = fit_cuts_exact(s, np.where(~te & d['lab'], d['gi'], -1))
    return out
