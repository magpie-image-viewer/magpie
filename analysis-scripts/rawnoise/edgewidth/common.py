# THROWAWAY spike code (RAW Edge Width, proposed; 2026-10-10). Not runtime. numpy only.
"""Shared pieces of the Edge Width analyses: the 835 usable rows of the 854 set joined to the readings of extract.py, the
merged8 (M0) inputs as refit_fusion.py builds them (frame's own a, Diffraction Correction), the empirical-Bayes prior of the
reading, the Fusion forms M0 / F1 / F2, within-burst pair accuracy and its burst bootstrap, balanced accuracy at the level cuts.
Labels: the user's HUMAN grades (sharp / slight / soft / verysoft) of the scratch copy merged_v2.csv; target a = sharp."""

import csv
import os
import pickle

import numpy as np

import dlib as DL
import ew
import t4_fusion as T4
import v3lib as L

SC = os.environ.get('MAGPIE_SCRATCH', '.')
OUT = os.environ.get('EW_OUT', os.path.join(SC, 'edgewidth'))
NOISE_OUT = os.path.join(SC, 'rawnoise', 'noise', 'refit')
LAM = 5.0  # ridge lambda of merged8
LEVELS = (0.78, 0.31, 0.14)  # Fusion level cuts sharp / slight / soft (merged8)
ORD = {'sharp': 3, 'slight': 2, 'soft': 1, 'verysoft': 0}  # grade order
F2_D = (0.1, 0.25, 0.5)  # F2 blend widths
F2_NL0 = 7  # F2 blend centres: points over the Ln range of the fitted rows
F2_INNER = 4  # F2 inner folds (by burst) that pick (L0, D) inside each LOBO fold


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def read_ew(mode):
    """ew_<mode>.csv -> list of dicts with numbers parsed"""
    rows = list(csv.DictReader(open(os.path.join(OUT, f'ew_{mode}.csv'))))
    for r in rows:
        for k in r:
            if k not in ('path', 'rel', 'cell', 'state'):
                r[k] = num(r[k])
    return rows


def eb_prior(rows):
    """empirical-Bayes prior of the log2 s reading on the rows with a finite y: mu0 = median y, tau0^2 = var(y) - mean(se^2),
    floored at 0.05 -> (mu0, tau0)"""
    y = np.array([r['y'] for r in rows], float)
    se = np.array([r['se'] for r in rows], float)
    ok = np.isfinite(y) & np.isfinite(se)
    mu0 = float(np.median(y[ok]))
    t2 = float(np.var(y[ok]) - np.mean(se[ok] ** 2))
    return mu0, float(np.sqrt(max(t2, 0.05)))


def load_set():
    """the 835 usable rows -> dict: D (the study dict, filtered), Xn (fa_p, fa_tile75, lum_r2post, lum_z2_log10 of merged8
    inputs), nr (no chain a: J5 in the runtime), plus y_a, y_b, iso, grp, sn, ord (grade order)"""
    D = DL.load()
    fr = {o['path']: o for o in pickle.load(open(os.path.join(NOISE_OUT, 'refit_frames.pkl'), 'rb')) if 'err' not in o}
    have = np.array([p in fr for p in D['path']])
    n0 = len(D['iso'])
    D = {k: v[have] if isinstance(v, np.ndarray) and len(v) == n0 else v for k, v in D.items()}
    n = int(have.sum())
    iso, sn = D['iso'], D['fa_sn']
    from field import framenoise, rawfeat

    recs = []
    for i, p in enumerate(D['path']):
        f = fr[p]
        recs.append(dict(dict(f['noise']), iso=float(iso[i]), model=f['model'], shutter=f['shutter']))
        recs[-1].setdefault(
            'contam', 1.0
        )  # the pickle predates the contam field (step 1 then applies as in fusion.log)
    a_used, step = np.full(n, np.nan), np.zeros(n, int)
    folders = np.array([os.path.dirname(p) for p in D['path']])
    for fo in np.unique(folders):
        ix = np.where(folders == fo)[0]
        a_u, st = framenoise.resolve([recs[i] for i in ix])
        a_used[ix], step[ix] = a_u, st
    r2n, z2n = np.full(n, np.nan), np.full(n, np.nan)
    for i, p in enumerate(D['path']):
        if np.isfinite(a_used[i]):
            lum = rawfeat.lum_from_sums(fr[p]['sums'], a_used[i], float(D['delta_r2'][i]))
            r2n[i], z2n[i] = lum['lum_r2post'], lum['lum_z2_log10']
    A = T4.abs_inputs(D)
    Xn = np.stack([A['fa_p'], A['tile75'], r2n, z2n], 1)
    j5 = DL.sigmoid(DL.j5_logit(A['fa_p'], A['tile75']))
    S = dict(step=step, D=D, Xn=Xn, nr=~np.isfinite(a_used), j5=j5, n=n, iso=iso, sn=sn, grp=D['group'], path=D['path'])
    S['y_a'], S['y_b'] = D['y_a'], D['y_b']
    S['ord'] = np.array([ORD[g] for g in D['grade']])
    S['grade'] = D['grade']
    return S


def join_ew(S, rows):
    """per-row arrays of the readings of S's paths: state ('missing' without a reading), y, se, y_post (default prior),
    n_core, fdr, share, ang (n x 18)"""
    by = {r['path']: r for r in rows}
    st = np.array([by[p]['state'] if p in by else 'missing' for p in S['path']])
    g = lambda k: np.array([by[p][k] if p in by else np.nan for p in S['path']], float)
    out = dict(state=st, y=g('y'), se=g('se'), y_post0=g('y_post'), n_core=g('n_core'), fdr=g('fdr'), share=g('share'))
    out['ang'] = np.array([[by[p][f'ang{i}'] if p in by else np.nan for i in range(18)] for p in S['path']])
    return out


def xe(y, se, mu0, tau0):
    """the Fusion input x_E = -y_post: shrunk to the prior (value -mu0) where the reading is missing"""
    return -ew.shrink(y, se, mu0, tau0)


# ---- Fusion forms --------------------------------------------------------------------------------------------------
class F2:
    """one fit of F2: one edge slot z_edge = (1 - alpha(Ln)) z_tile75 + alpha(Ln) z_E, alpha = sigmoid((Ln - L0) / D); the
    other inputs and the Ln terms as the merged form. X columns: fa_p, fa_tile75, lum_r2post, lum_z2_log10, x_E"""

    def __init__(self, X, sn, iso, y, grp, tr, inner=True):
        self.s0 = float(np.median(sn[tr & (iso == 1600)]))
        ln = np.log2(np.maximum(sn[tr], 1e-6) / self.s0)
        self.lo, self.hi = np.percentile(ln, [2, 98])
        self.med = np.nanmedian(X[tr], 0)
        Xf = np.where(np.isfinite(X[tr]), X[tr], self.med)
        self.mu, self.sd = Xf.mean(0), Xf.std(0) + 1e-9
        l0s = np.linspace(self.lo, self.hi, F2_NL0)
        grid = [(a, d) for a in l0s for d in F2_D]
        if inner:
            best = self._pick(X, sn, y, grp, tr, grid)
        else:
            best = grid[0]
        self.L0, self.D = best
        self.w = L.fit(self._design(X[tr], sn[tr], self.L0, self.D), y[tr], LAM)

    def _z(self, X):
        Xf = np.where(np.isfinite(X), X, self.med)
        return np.clip((Xf - self.mu) / self.sd, -6, 6)

    def ln(self, sn):
        return np.clip(np.log2(np.maximum(sn, 1e-6) / self.s0), self.lo, self.hi)

    def _design(self, X, sn, L0, D):
        Z = self._z(X)
        ln = self.ln(sn)
        al = 1.0 / (1.0 + np.exp(-(ln - L0) / D))
        edge = (1 - al) * Z[:, 1] + al * Z[:, 4]
        Z4 = np.stack([Z[:, 0], edge, Z[:, 2], Z[:, 3]], 1)
        return np.hstack([Z4, Z4 * ln[:, None], ln[:, None]])

    def _pick(self, X, sn, y, grp, tr, grid):
        """(L0, D) with the least out-of-fold log loss on the fitted rows, folds by burst"""
        idx = np.where(tr)[0]
        ub = np.unique(grp[idx])
        fold = {b: i % F2_INNER for i, b in enumerate(ub)}
        fo = np.array([fold[b] for b in grp[idx]])
        best, bl = grid[0], np.inf
        for L0, D in grid:
            A = self._design(X[idx], sn[idx], L0, D)
            ll = 0.0
            for k in range(F2_INNER):
                w = L.fit(A[fo != k], y[idx][fo != k], LAM)
                z = np.clip(w[0] + A[fo == k] @ w[1:], -30, 30)
                p = 1 / (1 + np.exp(-z))
                yy = y[idx][fo == k]
                ll -= np.sum(yy * np.log(p + 1e-12) + (1 - yy) * np.log(1 - p + 1e-12))
            if ll < bl:
                bl, best = ll, (L0, D)
        return best

    def logit(self, X, sn):
        return self.w[0] + self._design(X, sn, self.L0, self.D) @ self.w[1:]


def eff_weights(f, k):
    """effective weights per interacting input at Ln = lo and hi of a T4.Fus f with k interacting inputs: (k, 2)"""
    w = f.w
    return np.array([[w[1 + i] + w[1 + k + i] * f.lo, w[1 + i] + w[1 + k + i] * f.hi] for i in range(k)])


def lobo_models(S, xe_col, fitrows):
    """LOBO out-of-fold logits of M0 (merged8 form, 4 inputs), F1 (+ x_E with its own Ln interaction) and F2 on all rows of S,
    fitted on fitrows; the weights of every fold -> (dict name -> logit, dict of fold weight arrays)"""
    Xn, sn, iso, y, grp = S['Xn'], S['sn'], S['iso'], S['y_a'], S['grp']
    none = np.zeros((S['n'], 0))
    X5 = np.hstack([Xn, xe_col[:, None]])
    out = {k: np.full(S['n'], np.nan) for k in ('M0', 'F1', 'F2')}
    W = dict(M0=[], F1=[], F2=[], F2_pick=[])
    for g in np.unique(grp):
        te = grp == g
        tr = fitrows & ~te
        f0 = T4.fit_fus(Xn, none, sn, iso, y, tr)
        out['M0'][te] = f0.logit(Xn[te], sn[te])
        W['M0'].append(eff_weights(f0, 4))
        f1 = T4.fit_fus(X5, none, sn, iso, y, tr)
        out['F1'][te] = f1.logit(X5[te], sn[te])
        W['F1'].append(eff_weights(f1, 5))
        f2 = F2(X5, sn, iso, y, grp, tr)
        out['F2'][te] = f2.logit(X5[te], sn[te])
        w = f2.w
        W['F2'].append(np.array([[w[1 + i] + w[5 + i] * f2.lo, w[1 + i] + w[5 + i] * f2.hi] for i in range(4)]))
        W['F2_pick'].append((f2.L0, f2.D, f2.lo, f2.hi))
    return out, {k: np.array(v) for k, v in W.items()}


def final_models(S, xe_col, fitrows):
    """M0, F1 and F2 fitted on all fitrows -> (f0, f1, f2) objects"""
    Xn, sn, iso, y, grp = S['Xn'], S['sn'], S['iso'], S['y_a'], S['grp']
    none = np.zeros((S['n'], 0))
    X5 = np.hstack([Xn, xe_col[:, None]])
    return (
        T4.fit_fus(Xn, none, sn, iso, y, fitrows),
        T4.fit_fus(X5, none, sn, iso, y, fitrows),
        F2(X5, sn, iso, y, grp, fitrows),
    )


def with_j5(S, logit):
    """probability of a model's logit, the frames without a chain a scored by J5 (as the runtime does)"""
    p = DL.sigmoid(logit)
    p[S['nr']] = S['j5'][S['nr']]
    return p


# ---- pair accuracy and balanced accuracy ---------------------------------------------------------------------------
class Pairs:
    """within-burst ordered pairs (grade differs) of the rows: pair i (higher grade) / j (lower grade) and the burst of each"""

    def __init__(self, ordv, grp):
        ub, inv = np.unique(grp, return_inverse=True)
        self.nb, self.inv = len(ub), inv
        pi, pj = [], []
        for b in range(len(ub)):
            ix = np.where(inv == b)[0]
            a, c = np.meshgrid(ix, ix, indexing='ij')
            m = ordv[a] > ordv[c]
            pi.append(a[m])
            pj.append(c[m])
        self.pi, self.pj = np.concatenate(pi), np.concatenate(pj)
        self.pb = inv[self.pi]

    def counts(self, score, mask):
        """per-burst (correct, pairs) of score on the pairs whose rows are both in mask"""
        m = mask[self.pi] & mask[self.pj]
        d = score[self.pi] - score[self.pj]
        c = np.where(d > 0, 1.0, np.where(d == 0, 0.5, 0.0))
        ok = m & np.isfinite(d)
        return (
            np.bincount(self.pb[ok], weights=c[ok], minlength=self.nb),
            np.bincount(self.pb[ok], minlength=self.nb).astype(float),
        )


def pair_stats(P, S, mask, RS, names, pairs):
    """pair accuracy of each score in names, burst-bootstrap CI and paired differences -> (obs, cis, diffs, n pairs)"""
    cn = {k: P.counts(S[k], mask) for k in names}
    n = cn[names[0]][1]
    W = np.array([np.bincount(P.inv[idx], minlength=P.nb) for idx in RS], float)
    den = W @ n
    ok = den > 0
    obs = {k: cn[k][0].sum() / n.sum() if n.sum() else float('nan') for k in names}
    bs = {k: np.where(ok, (W @ cn[k][0]) / np.where(ok, den, 1), np.nan) for k in names}
    cis = {k: L.pct(bs[k]) for k in names}
    diffs = {}
    for a, b in pairs:
        lo, hi = L.pct(bs[a] - bs[b])
        diffs[(a, b)] = (obs[a] - obs[b], lo, hi)
    return obs, cis, diffs, int(n.sum())


def level_of(p):
    """level index 3 (sharp) .. 0 (verysoft) of the probability p at the level cuts"""
    return (p >= LEVELS[0]) * 1 + (p >= LEVELS[1]) * 1 + (p >= LEVELS[2]) * 1


def balanced_acc(p, ordv, mask):
    """mean over the grades present of the share of the grade's rows that land on the grade's own level"""
    lv = level_of(p)
    r = [np.mean(lv[mask & (ordv == g)] == g) for g in range(4) if (mask & (ordv == g)).any()]
    return float(np.mean(r)) if r else float('nan')


def boot_stat(fn, RS, mask):
    """burst-bootstrap 95 % CI of fn(index array of the rows of mask in the resample)"""
    v = [fn(idx[mask[idx]]) for idx in RS]
    return L.pct(np.array(v))
