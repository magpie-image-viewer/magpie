# THROWAWAY research code (regime vote spike, 2026-10-07). Not runtime. numpy only.
"""Regime assignment and the vote forms of the regime-vote spike. Every function takes the training rows (bool mask) and fits
only on them; the leave-one-burst-out loop in run_vote.py calls them once per held-out burst.

Regime = noise class x content class, both from MEASURED columns:
  noise   snr_zone (m / sqrt(a m + b)); classes by training quantiles (3: tertiles, 2: median, 1: none); class 0 = noisiest
  content flat-heavy = non-edge share of the window cells (1 - cls_edge) above the training 2/3 quantile; the other rows are
          split at the training median of the edge-candidate density (e2_ncand / box_px) into sparse-edge and dense-edge
Forms (readers are columns of R, higher = sharper; a regime with too few training rows or one class falls back to all
training rows):
  best   per-regime best single reader by training AUC, calibrated to a logit by a 1-D ridge logistic on the regime rows
  maj    top-k readers by training AUC, each cut at its training balanced-accuracy optimum, vote count (k = 3, 5); the
         ordering inside a count is the calibrated logit of the best reader (ties go to the best reader)
  wvote  sum of w * ECDF-rank (training set) / sum of w, w = max(training AUC - 0.5, 0) per reader per regime
  rglm   EXTRA, not in the brief: one ridge logistic (lambda 5) over all readers fitted per regime
"""

import numpy as np

import votelib as V
import v3lib as L

LAM = 5.0  # ridge lambda, as the rank spike
MINN = 40  # rows a regime needs in training
MINC = 8  # rows of each class a regime needs in training


def regimes(D, tr, noise_k, content_k, nvar='snr_zone'):
    """regime id (n,) for all rows, cuts fitted on the training rows tr -> (id, number of regimes); nvar names the noise
    column (snr_zone, or a / fa_sn for the sensitivity runs)"""
    n = D['n']
    nc = np.zeros(n, int)
    if noise_k > 1:
        qs = np.percentile(D[nvar][tr], np.linspace(0, 100, noise_k + 1)[1:-1])
        nc = np.digitize(D[nvar], qs)
    cc = np.zeros(n, int)
    if content_k > 1:
        nonedge = 1.0 - D['cls_edge']
        flat = nonedge > np.percentile(nonedge[tr], 200.0 / 3)
        cc = np.where(flat, 0, 1)
        if content_k == 3:
            dens = D['e2_ncand'] / D['box_px']
            med = np.median(dens[tr & ~flat])
            cc = np.where(flat, 0, np.where(dens < med, 1, 2))
    return nc * content_k + cc, noise_k * content_k


def best_cut(x, y):
    """cut c (sharp when x >= c) maximising the balanced accuracy on (x, y)"""
    c = np.unique(np.percentile(x, np.linspace(1, 99, 99)))
    xp, xn = np.sort(x[y == 1]), np.sort(x[y == 0])
    tpr = 1.0 - np.searchsorted(xp, c, 'left') / len(xp)
    tnr = np.searchsorted(xn, c, 'left') / len(xn)
    return float(c[np.argmax(tpr + tnr)])


def ecdf_rank(sorted_tr, x):
    """average-tie ECDF rank of x in the sorted training sample, in [0, 1]"""
    return 0.5 * (np.searchsorted(sorted_tr, x, 'left') + np.searchsorted(sorted_tr, x, 'right')) / len(sorted_tr)


def regime_stats(R, y, use):
    """training statistics on the rows `use`: AUC per reader, ranking, cuts"""
    P = R.shape[1]
    auc = np.array([L.auc(R[use, j], y[use]) for j in range(P)])
    auc = np.where(np.isfinite(auc), auc, 0.5)
    order = np.argsort(-auc, kind='stable')
    return dict(auc=auc, order=order, use=use)


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def vote_fold(R, y, tr, te, reg, nreg, forms_k=(3, 5)):
    """scores of the rows te under the vote forms, regimes reg fitted on tr -> dict form -> array over te rows (indices of te)"""
    ti = np.where(te)[0]
    out = {k: np.full(len(ti), np.nan) for k in ('best',) + tuple(f'maj{k}' for k in forms_k) + ('wvote', 'rglm')}
    srt = [np.sort(R[tr, j]) for j in range(R.shape[1])]
    rk = np.stack([ecdf_rank(srt[j], R[te, j]) for j in range(R.shape[1])], 1)
    for r in np.unique(reg[te]):
        trr = tr & (reg == r)
        ok = trr.sum() >= MINN and (y[trr] == 1).sum() >= MINC and (y[trr] == 0).sum() >= MINC
        use = trr if ok else tr
        st = regime_stats(R, y, use)
        sel = reg[te] == r
        Xte = R[te][sel]
        b = st['order'][0]
        lg = L.fit_score(R[use][:, [b]], y[use], Xte[:, [b]], LAM)
        out['best'][sel] = lg
        for k in forms_k:
            top = st['order'][:k]
            votes = np.zeros(len(Xte))
            for j in top:
                votes += Xte[:, j] >= best_cut(R[use, j], y[use])
            out[f'maj{k}'][sel] = votes + sigmoid(lg)
        w = np.maximum(st['auc'] - 0.5, 0.0)
        if w.sum() <= 0:
            w = np.ones_like(w)
        out['wvote'][sel] = rk[sel] @ w / w.sum()
        out['rglm'][sel] = L.fit_score(R[use], y[use], Xte, LAM)
    return out


def lobo_votes(D, R, y, noise_k, content_k, nvar='snr_zone'):
    """leave-one-burst-out scores of the vote forms -> dict form -> (n,) array"""
    n = D['n']
    G = D['group']
    res = None
    for g in np.unique(G):
        te = G == g
        tr = ~te
        reg, nreg = regimes(D, tr, noise_k, content_k, nvar)
        o = vote_fold(R, y, tr, te, reg, nreg)
        if res is None:
            res = {k: np.full(n, np.nan) for k in o}
        for k, v in o.items():
            res[k][te] = v
    return res


def lobo_m4(X, Ln, y, groups, lam=LAM):
    """Fusion Score form, as eval_v3n.lobo_m4: terms, term x Ln interactions and Ln, ridge logistic, LOBO"""
    oof = np.full(len(y), np.nan)
    for g in np.unique(groups):
        te = groups == g
        tr = ~te
        a, b = L.zs(X[tr], X[te])
        A = np.hstack([a, a * Ln[tr][:, None], Ln[tr][:, None]])
        B = np.hstack([b, b * Ln[te][:, None], Ln[te][:, None]])
        w = L.fit(A, y[tr], lam)
        oof[te] = w[0] + B @ w[1:]
    return oof
