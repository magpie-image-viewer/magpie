# THROWAWAY research code (level cuts spike, 2026-10-07). Not runtime. numpy only.
"""Level assignments of the level-cuts spike, every one fitted leave-one-burst-out (LOBO: cuts, weights, reader choice
without the held-out burst). A level is 0 soft, 1 unsure, 2 likely, 3 sharp; the user's grade is 0 verysoft, 1 soft, 2 slight,
3 sharp (levdata.GRADES). Each function takes the data dict d, the grade index gi (-1 = no grade), the burst column and
returns (level int array, score float array); a score is higher = sharper.

A  current levels on the merged7 Fusion p (LOBO refit), cuts LEVELS of field/merged.py
B  same score, three cuts fitted on the training bursts (objective 'ba' balanced accuracy of the 4 x 4, 'mae' mean absolute
   ordinal error)
C  ordinal logistic (cumulative logit, proportional odds, ridge) on the Fusion design; level = argmax class ('arg') or three
   cuts on the latent score ('cut')
D  two Fusion-form logistics (sharp vs rest = A, sharp+slight vs soft+verysoft); sharp if p_a >= t1, soft if p_b < t3,
   else likely if p_a >= t2 else unsure; t1 > t2 and t3 fitted on the training bursts
E  noise-tertile best reader (zone SNR m / sqrt(a m + b) with the frame's own a): the reader with the best training AUC
   (sharp vs rest) per tertile, a ridge-free Platt line per tertile, three cuts on the pooled calibrated logit"""

import numpy as np

import dlib as DL
import t4_fusion as T4
import v3lib as L

LEVELS = (0.90, 0.70, 0.40)  # field/merged.py
LAM = 5.0
NQ = 41  # candidate cut grid: quantiles of the training scores
CUT_GRID = np.linspace(0.02, 0.98, NQ)


def logit_of(p):
    p = np.clip(p, 1e-12, 1 - 1e-12)
    return np.log(p / (1 - p))


# ---- cuts ----------------------------------------------------------------------------------------------------------
def _objective(T, kind):
    """T (ncomb, 4 level, 4 grade) counts -> objective to maximise"""
    colsum = T.sum(1)  # per grade
    present = colsum > 0
    if kind == 'ba':
        rec = np.stack([T[:, g, g] for g in range(4)], 1) / np.maximum(colsum, 1)
        return (rec * present).sum(1) / present.sum()
    lv = np.arange(4)[:, None] - np.arange(4)[None, :]
    return -(T * np.abs(lv)[None]).sum((1, 2)) / T.sum((1, 2))


def fit_cuts(s, gi, kind='ba'):
    """three ascending thresholds (t1 < t2 < t3: level 0 below t1, 1 below t2, 2 below t3, else 3) on the scores s of the
    rows with a grade, maximising the objective over the quantile grid of s"""
    ok = (gi >= 0) & np.isfinite(s)
    s, g = s[ok], gi[ok]
    grid = np.unique(np.quantile(s, CUT_GRID))
    G = len(grid)
    cnt = np.zeros((4, G))
    for k in range(4):
        cnt[k] = np.searchsorted(np.sort(s[g == k]), grid, 'left')
    tot = np.array([(g == k).sum() for k in range(4)])
    i, j, k = np.meshgrid(np.arange(G), np.arange(G), np.arange(G), indexing='ij')
    sel = (i < j) & (j < k)
    i, j, k = i[sel], j[sel], k[sel]
    T = np.zeros((len(i), 4, 4))
    T[:, 0] = cnt[:, i].T
    T[:, 1] = (cnt[:, j] - cnt[:, i]).T
    T[:, 2] = (cnt[:, k] - cnt[:, j]).T
    T[:, 3] = (tot[:, None] - cnt[:, k]).T
    o = _objective(T, kind)
    b = int(np.argmax(o))
    return grid[i[b]], grid[j[b]], grid[k[b]]


def apply_cuts(s, cuts):
    """level 0..3 of the scores s by three ascending thresholds"""
    return (s >= cuts[0]).astype(int) + (s >= cuts[1]) + (s >= cuts[2])


# ---- Fusion form logistic (merged5 / merged7 form) -------------------------------------------------------------------
def fusion_lobo(d, y, lab, fitrows):
    """out-of-fold Fusion logit of target y (merged.py form: ridge 5, ISO >= 1600 fit rows, held-out burst excluded);
    rows without a grade (lab False) are never fitted on"""
    return T4.lobo_fus(d['X'], np.zeros((len(y), 0)), d['sn'], d['iso'], y, d['group'], fitrows & lab)


# ---- ordinal logistic ----------------------------------------------------------------------------------------------
def _sig(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def _ord_f(theta, A, g, lam):
    """negative log likelihood and gradient of the cumulative-logit model; theta = w, c1, log(c2 - c1), log(c3 - c2)"""
    p = A.shape[1]
    w = theta[:p]
    c1 = theta[p]
    e1, e2 = np.exp(theta[p + 1]), np.exp(theta[p + 2])
    c = np.array([c1, c1 + e1, c1 + e1 + e2])
    eta = A @ w
    s = np.zeros((len(g), 5))
    s[:, 0] = 1.0
    for k in range(3):
        s[:, k + 1] = _sig(eta - c[k])
    sp = s * (1 - s)
    sp[:, 0] = 0.0
    sp[:, 4] = 0.0
    r = np.arange(len(g))
    P = np.maximum(s[r, g] - s[r, g + 1], 1e-12)
    f = -np.log(P).sum() + 0.5 * lam * (w @ w)
    deta = (sp[r, g] - sp[r, g + 1]) / P
    gw = -(A.T @ deta) + lam * w
    gc = np.zeros(3)
    for k in range(1, 4):  # dP_g / dc_k = -sp_k [g == k] + sp_k [g + 1 == k]
        gc[k - 1] = -(((-sp[:, k] * (g == k)) + (sp[:, k] * (g + 1 == k))) / P).sum()
    gt = np.concatenate([gw, [gc.sum(), gc[1] * e1 + gc[2] * e1, gc[2] * e2]])
    return f, gt


def ord_fit(A, g, lam=LAM, iters=60):
    """Newton with a finite-difference Hessian of the analytic gradient and step halving -> theta"""
    p = A.shape[1]
    th = np.zeros(p + 3)
    th[p], th[p + 1], th[p + 2] = -1.5, np.log(1.5), np.log(1.5)
    f, gr = _ord_f(th, A, g, lam)
    for _ in range(iters):
        H = np.zeros((len(th), len(th)))
        for q in range(len(th)):
            t2 = th.copy()
            t2[q] += 1e-5
            H[:, q] = (_ord_f(t2, A, g, lam)[1] - gr) / 1e-5
        H = 0.5 * (H + H.T) + 1e-6 * np.eye(len(th))
        st = np.linalg.solve(H, gr)
        a = 1.0
        while a > 1e-4:
            f2, gr2 = _ord_f(th - a * st, A, g, lam)
            if f2 <= f + 1e-12:
                break
            a *= 0.5
        else:
            break
        th = th - a * st
        done = abs(f - f2) < 1e-9 and np.abs(gr2).max() < 1e-5
        f, gr = f2, gr2
        if done:
            break
    return th


def ord_probs(eta, theta):
    p = len(theta) - 3
    c1, e1, e2 = theta[p], np.exp(theta[p + 1]), np.exp(theta[p + 2])
    c = np.array([c1, c1 + e1, c1 + e1 + e2])
    s = np.concatenate([np.ones((len(eta), 1)), _sig(eta[:, None] - c[None, :]), np.zeros((len(eta), 1))], 1)
    return s[:, :4] - s[:, 1:]


class OrdFus:
    """the Fusion design (z of the four inputs, z x Ln, Ln; as t4_fusion.Fus) with an ordinal fit on the 4 grades"""

    def __init__(self, X, sn, iso, gi, tr):
        self.k = X.shape[1]
        self.s0 = float(np.median(sn[tr & (iso == 1600)]))
        ln = np.log2(np.maximum(sn[tr], 1e-6) / self.s0)
        self.lo, self.hi = np.percentile(ln, [2, 98])
        self.med = np.nanmedian(X[tr], 0)
        Xf = np.where(np.isfinite(X[tr]), X[tr], self.med)
        self.mu, self.sd = Xf.mean(0), Xf.std(0) + 1e-9
        self.theta = ord_fit(self.design(X[tr], sn[tr]), gi[tr])

    def design(self, X, sn):
        Xf = np.where(np.isfinite(X), X, self.med)
        Z = np.clip((Xf - self.mu) / self.sd, -6, 6)
        ln = np.clip(np.log2(np.maximum(sn, 1e-6) / self.s0), self.lo, self.hi)[:, None]
        return np.hstack([Z, Z * ln, ln])

    def eta(self, X, sn):
        return self.design(X, sn) @ self.theta[:-3]


# ---- candidates ----------------------------------------------------------------------------------------------------
def cand_A(la, gi):
    """merged7 p of the LOBO Fusion refit with LEVELS"""
    c = tuple(logit_of(np.array(LEVELS))[::-1])
    return apply_cuts(la, c), la


def cand_B(la, gi, grp, kind):
    lv = np.zeros(len(la), int)
    for g in np.unique(grp):
        te = grp == g
        c = fit_cuts(la[~te], gi[~te], kind)
        lv[te] = apply_cuts(la[te], c)
    return lv, la


def cand_C(d, gi, lab, fitrows, mode, kind='ba'):
    """ordinal logistic; mode 'arg' (argmax class) or 'cut' (cuts on eta). Returns (level, eta)"""
    grp, X, sn, iso = d['group'], d['X'], d['sn'], d['iso']
    n = len(gi)
    eta, lv = np.zeros(n), np.zeros(n, int)
    for g in np.unique(grp):
        te = grp == g
        tr = fitrows & lab & ~te
        f = OrdFus(X, sn, iso, gi, tr)
        eta[te] = f.eta(X[te], sn[te])
        if mode == 'arg':
            lv[te] = np.argmax(ord_probs(eta[te], f.theta), 1)
        else:
            trall = lab & ~te
            c = fit_cuts(f.eta(X[trall], sn[trall]), gi[trall], kind)
            lv[te] = apply_cuts(eta[te], c)
    return lv, eta


def _d_levels(la, lb, t1, t2, t3):
    return np.where(la >= t1, 3, np.where(lb < t3, 0, np.where(la >= t2, 2, 1)))


def fit_d(la, lb, gi):
    """(t1, t2, t3) maximising the balanced accuracy of the 4 x 4 over quantile grids of la and lb"""
    ok = gi >= 0
    la, lb, g = la[ok], lb[ok], gi[ok]
    ga = np.unique(np.quantile(la, CUT_GRID[::2]))
    gb = np.unique(np.quantile(lb, CUT_GRID[::2]))
    N = np.array([(g == k).sum() for k in range(4)])
    present = N > 0
    best, arg = -1.0, None
    for t1 in ga:
        s3 = la >= t1
        for t3 in gb:
            z = ~s3 & (lb < t3)
            rest = ~s3 & ~z
            rec3 = (s3 & (g == 3)).sum() / max(N[3], 1)
            rec0 = (z & (g == 0)).sum() / max(N[0], 1)
            # rows in rest: level 2 if la >= t2 else 1; counts of grade 2 above t2 and grade 1 below t2
            r2 = np.sort(la[rest & (g == 2)])
            r1 = np.sort(la[rest & (g == 1)])
            for t2 in ga[ga < t1]:
                a2 = len(r2) - np.searchsorted(r2, t2, 'left')
                a1 = np.searchsorted(r1, t2, 'left')
                rec = np.array([rec0, a1 / max(N[1], 1), a2 / max(N[2], 1), rec3])
                o = (rec * present).sum() / present.sum()
                if o > best:
                    best, arg = o, (t1, t2, t3)
    return arg


def cand_D(la, lb, gi, grp):
    lv = np.zeros(len(la), int)
    for g in np.unique(grp):
        te = grp == g
        t = fit_d(la[~te], lb[~te], gi[~te])
        lv[te] = _d_levels(la[te], lb[te], *t)
    return lv, 0.5 * (DL.sigmoid(la) + DL.sigmoid(lb))


def _tertile_models(R, snr, ya, tr, cols):
    """per noise tertile of the training rows: edges, best reader (column of R among cols) and its Platt line"""
    q = np.quantile(snr[tr], [1 / 3, 2 / 3])
    cls = np.digitize(snr, q)
    models = []
    for t in range(3):
        m = tr & (cls == t)
        if (ya[m] == 1).sum() < 8 or (ya[m] == 0).sum() < 8:
            m = tr  # too thin: all training rows
        best, bj = -1.0, cols[0]
        for j in cols:
            x = R[m, j]
            x = np.where(np.isfinite(x), x, np.nanmedian(x))
            a = L.auc(x, ya[m])
            if a > best:
                best, bj = a, j
        x = R[m, bj]
        med = np.nanmedian(x)
        x = np.where(np.isfinite(x), x, med)
        mu, sd = x.mean(), x.std() + 1e-9
        w = L.fit(((x - mu) / sd)[:, None], ya[m], 1.0)
        models.append((bj, med, mu, sd, w))
    return q, models


def _tertile_score(R, snr, q, models):
    cls = np.digitize(snr, q)
    s = np.zeros(len(snr))
    for t, (bj, med, mu, sd, w) in enumerate(models):
        m = cls == t
        x = np.where(np.isfinite(R[m, bj]), R[m, bj], med)
        s[m] = w[0] + w[1] * (x - mu) / sd
    return s


def cand_E(d, gi, lab, cols, kind='ba'):
    """noise-tertile best reader; returns (level, calibrated logit, chosen reader names per fold)"""
    R, snr, grp = d['R'], d['snr'], d['group']
    ya = (gi == 3).astype(float)
    n = len(gi)
    lv, sc, ch = np.zeros(n, int), np.zeros(n), []
    for g in np.unique(grp):
        te = grp == g
        tr = lab & ~te
        q, models = _tertile_models(R, snr, ya, tr, cols)
        s_tr = _tertile_score(R, snr, q, models)
        c = fit_cuts(s_tr[tr], gi[tr], kind)
        s = _tertile_score(R[te], snr[te], q, models)
        sc[te] = s
        lv[te] = apply_cuts(s, c)
        ch.append([d['readers'][m[0]] for m in models])
    return lv, sc, ch
