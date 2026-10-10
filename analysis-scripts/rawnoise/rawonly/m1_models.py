# THROWAWAY spike code (RAW-only at high noise, 2026-10-11). Not runtime. numpy only.
"""Step 3: merged9 form refit leave one burst out on the 835 usable rows of the 854 set (HUMAN four-grade labels, target
sharp), against RAW-only forms and merged9 with the JPEG inputs dropped above a noise threshold. Per band: AUC with burst
bootstrap CI, paired difference against merged9, balanced accuracy of the four levels (shipped cuts 0.78 / 0.31 / 0.14).
Models (all the merged form: logit = b + wN Ln + sum (w + w' Ln) z, lambda 5, ISO >= 1600 rows, Ln of fa_sn):
  M9    fa_p, fa_tile75, lum_r2post, lum_z2_log10, x_E            (merged9 form, refit per fold)
  R3    lum_r2post, lum_z2_log10, x_E                              (RAW only)
  R2    lum_r2post, lum_z2_log10                                   (RAW only, no x_E)
  H3_T  R3 where fa_sn >= T, else M9      H2_T  R2 where fa_sn >= T, else M9      (switch above a noise threshold)
  Z_T   M9 scored with the JPEG inputs missing (median) where fa_sn >= T       (weights not refit)
Usage: m1_models.py  Output: stdout; $FUSCAL_OUT/m1_models.npz (OOF logits), m1_models.txt"""

import os
import sys

import numpy as np

import common as C
import t4_fusion as T4
import v3lib as L

NB = 1000
CUTS = (0.78, 0.31, 0.14)
OUT = os.environ['FUSCAL_OUT']
TH = (5.0, 6.0, 7.0)  # fa_sn thresholds scanned


def load():
    S = C.load_set()
    rows = C.read_ew('854')
    E = C.join_ew(S, rows)
    mu0, tau0 = C.eb_prior(rows)
    xe = C.xe(E['y'], E['se'], mu0, tau0)
    X = np.hstack([S['Xn'], xe[:, None]])  # fa_p, fa_tile75, r2post, z2, x_E
    return S, X, (mu0, tau0)


COLS = dict(M9=[0, 1, 2, 3, 4], R3=[2, 3, 4], R2=[2, 3])


def fit(X, S, cols, tr):
    return T4.fit_fus(X[:, cols], np.zeros((len(X), 0)), S['sn'], S['iso'], S['y_a'], tr)


def lobo(S, X, cols, mask_fn=None):
    """out-of-fold logit; mask_fn(sn) -> bool rows whose JPEG columns (0, 1) are replaced by NaN at scoring (Z_T)"""
    n = len(X)
    out = np.full(n, np.nan)
    fr = S['iso'] >= 1600
    for g in np.unique(S['grp']):
        te = S['grp'] == g
        f = fit(X, S, cols, fr & ~te)
        Xt = X[te][:, cols].copy()
        if mask_fn is not None:
            mk = mask_fn(S['sn'][te])
            Xt[np.ix_(mk, [cols.index(0), cols.index(1)])] = np.nan
        out[te] = f.logit(Xt, S['sn'][te])
    return out


def p_of(z):
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def ba(p, gi, mk):
    lv = (p >= CUTS[2]).astype(int) + (p >= CUTS[1]) + (p >= CUTS[0])
    ok = mk & (gi >= 0)
    rec = [(lv[ok & (gi == k)] == k).mean() for k in range(4) if (ok & (gi == k)).any()]
    return float(np.mean(rec))


def ci(v):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return np.percentile(v, 2.5), np.percentile(v, 97.5)


def main():
    S, X, pri = load()
    n = len(X)
    y, gi, grp, iso, sn = S['y_a'], S['ord'], S['grp'], S['iso'], S['sn']
    Z = {}
    Z['M9'] = lobo(S, X, COLS['M9'])
    Z['R3'] = lobo(S, X, COLS['R3'])
    Z['R2'] = lobo(S, X, COLS['R2'])
    for t in TH:
        Z[f'H3_{t:g}'] = np.where(sn >= t, Z['R3'], Z['M9'])
        Z[f'H2_{t:g}'] = np.where(sn >= t, Z['R2'], Z['M9'])
        Z[f'Z_{t:g}'] = lobo(S, X, COLS['M9'], lambda s, t=t: s >= t)
    names = list(Z)
    P = {k: p_of(v) for k, v in Z.items()}
    t1, t2 = np.percentile(sn, [100 / 3, 200 / 3])
    bands = [
        ('all 835', np.ones(n, bool)),
        (f'Ln tertile 1 (fa_sn < {t1:.2f})', sn < t1),
        (f'Ln tertile 2 ({t1:.2f} - {t2:.2f})', (sn >= t1) & (sn < t2)),
        (f'Ln tertile 3 (fa_sn >= {t2:.2f})', sn >= t2),
        ('ISO >= 6400', iso >= 6400),
        ('ISO >= 12800', iso >= 12800),
        ('fa_sn >= 5', sn >= 5),
        ('fa_sn >= 6', sn >= 6),
        ('fa_sn >= 7', sn >= 7),
    ]
    RS = L.resamples(grp, NB)
    out = []
    say = lambda s='': (print(s, flush=True), out.append(s))
    say(
        f'rows {n}, graded sharp {int(y.sum())}, bursts {len(np.unique(grp))}; fa_sn tertile cuts {t1:.3f} {t2:.3f}; fa_sn max {sn.max():.2f}'
    )
    say('Ln clip hi of merged9 = fa_sn 6.64 (p98 of the fit rows): above it Ln is constant')
    for bn, mk in bands:
        say(
            f'\n## {bn}: n {int(mk.sum())}, bursts {len(np.unique(grp[mk]))}, graded sharp {int(y[mk].sum())} ({y[mk].mean():.2f})'
        )
        if y[mk].sum() == 0 or y[mk].sum() == mk.sum():
            say('  one class only: no AUC')
            continue
        a0 = {k: L.auc(Z[k][mk], y[mk]) for k in names}
        b0 = {k: ba(P[k], gi, mk) for k in names}
        # bootstrap
        A = {k: [] for k in names}
        B = {k: [] for k in names}
        for idx in RS:
            m = mk[idx]
            if m.sum() < 5:
                continue
            yy = y[idx][m]
            if yy.sum() == 0 or yy.sum() == len(yy):
                continue
            for k in names:
                A[k].append(L.auc(Z[k][idx][m], yy))
        ua = {k: np.array(A[k]) for k in names}
        for k in names:
            lo, hi = ci(ua[k])
            d = ua[k] - ua['M9']
            dl, dh = ci(d) if k != 'M9' else (0, 0)
            say(
                f'  {k:8s} AUC {a0[k]:.3f} [{lo:.3f}, {hi:.3f}]  vs M9 {a0[k] - a0["M9"]:+.3f} [{dl:+.3f}, {dh:+.3f}]  level BA (shipped cuts) {b0[k]:.3f}'
            )
    np.savez(os.path.join(OUT, 'm1_models.npz'), **Z)
    open(os.path.join(OUT, 'm1_models.txt'), 'w').write('\n'.join(out) + '\n')


if __name__ == '__main__':
    main()
