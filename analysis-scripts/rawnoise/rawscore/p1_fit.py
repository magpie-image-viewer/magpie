# THROWAWAY (raw-scoring, 2026-10-11). Not runtime. numpy only. HUMAN labels (the 854 set, scratch copy via common.load_set).
"""p1: reproduce the spike's RN_PDM numbers from the runtime box features (rb_feat.csv of p0_parity.py), test the scaling of the
Diffraction Correction on the RAW box widths, refit the main model as merged10 on the full set (same procedure as
calib/c6_merged9_fit.py: lambda 5, ISO >= 1600 rows, Ln of the RAW noise sigma) and print the MAIN dict, with LOBO tables.
Usage: p1_fit.py   Output: stdout, $FUSCAL_OUT/p1_fit.txt"""

import csv
import math
import os

import numpy as np

import common as C
import dlib as DL
import m1_models as M1
import t4_fusion as T4
import v3lib as L
from field import cppmodel, diffraction

OUT = os.environ['FUSCAL_OUT']
NB = 1000
CUTS = (0.78, 0.31, 0.14)
NAMES = ['fa_p', 'fa_tile75', 'lum_r2post', 'lum_z2_log10', 'x_E']


def rb_rows():
    return {r['path']: r for r in csv.DictReader(open(os.path.join(OUT, 'rb_feat.csv')))}


def corrected(D, rows, scale=1.0):
    """fa_p, fa_tile75 and RAW sigma of the runtime RAW box rows with the Diffraction Correction of sa * scale, by the runtime
    functions (diffraction.es_fix / ob_fix, cppmodel.classify on the rb_ keys)"""
    n = len(D['path'])
    fap, t75, sg = (np.full(n, np.nan) for _ in range(3))
    for i, p in enumerate(D['path']):
        r = rows.get(p)
        if r is None or float(r['rc']) != 0:
            continue
        sa = float(D['s_airy_px'][i]) * scale
        g = {k: float(v) for k, v in r.items() if k not in ('path',)}
        row = {'rb_' + k: g[k] for k in cppmodel.KEYS + ('es_q75', 'noise_sigma')}
        if sa > 0:
            for k in ('es_c50', 'es_n50'):
                row['rb_' + k] = float(diffraction.es_fix(row['rb_' + k], sa))
            row['rb_ob_q25'] = float(diffraction.ob_fix(row['rb_ob_q25'], sa))
            t = row['rb_es_q75']
            t75[i] = float(diffraction.es_fix(t, sa)) if math.isfinite(t) else np.nan
        else:
            t75[i] = row['rb_es_q75']
        fap[i] = cppmodel.classify(row, prefix='rb_')[0]
        sg[i] = row['rb_noise_sigma']
    return fap, t75, sg


def main():
    S, X, _ = M1.load()
    n = len(X)
    D = S['D']
    y, gi, grp, iso, sn = S['y_a'], S['ord'], S['grp'], S['iso'], S['sn']
    rows = rb_rows()
    out = []
    say = lambda s='': (print(s, flush=True), out.append(s))
    say(f'rows {n}, bursts {len(np.unique(grp))}, graded sharp {int(y.sum())}; runtime RAW box rows {len(rows)}')

    def with_box(scale):
        fap, t75, sg = corrected(D, rows, scale)
        Xv = X.copy()
        Xv[:, 0], Xv[:, 1] = fap, t75
        S2 = dict(S, sn=np.where(np.isfinite(sg), sg, np.nanmedian(sg)))
        return Xv, S2, fap, t75, sg

    Xv, S2, fap, t75, sg = with_box(1.0)
    say(
        f'RAW box features (Diffraction-corrected): fa_p median {np.nanmedian(fap):.3f}, fa_tile75 median {np.nanmedian(t75):.3f}, '
        f'rows without a tile {int((~np.isfinite(t75)).sum())}, RAW noise sigma median {np.nanmedian(sg):.2f} max {np.nanmax(sg):.2f} (JPEG fa_sn median {np.median(sn):.2f})'
    )
    Z = {'M9': M1.lobo(S, X, M1.COLS['M9']), 'RN_PDM': M1.lobo(S2, Xv, M1.COLS['M9'])}
    for sc in (0.0, 0.5):
        Xs, Ss, *_ = with_box(sc)
        Z[f'RN_PDM_dc{sc:g}'] = M1.lobo(Ss, Xs, M1.COLS['M9'])
    names = list(Z)
    P = {k: 1 / (1 + np.exp(-np.clip(v, -30, 30))) for k, v in Z.items()}
    P['SHIP'] = np.where(sn >= 2.3, P['M9'], S['j5'])  # merged9n runtime: J5 below the gate threshold
    Z['SHIP'] = np.where(
        sn >= 2.3, Z['M9'], np.log(np.clip(S['j5'], 1e-9, 1 - 1e-9) / (1 - np.clip(S['j5'], 1e-9, 1 - 1e-9)))
    )
    names = list(Z)
    t1, t2 = np.percentile(sn, [100 / 3, 200 / 3])
    r1, r2 = np.nanpercentile(sg, [100 / 3, 200 / 3])
    bands = [
        ('all', np.ones(n, bool)),
        (f'JPEG-noise tertile 1 (fa_sn < {t1:.2f})', sn < t1),
        (f'tertile 2 ({t1:.2f}-{t2:.2f})', (sn >= t1) & (sn < t2)),
        (f'tertile 3 (fa_sn >= {t2:.2f})', sn >= t2),
        (f'RAW-noise tertile 1 (sigma < {r1:.2f})', sg < r1),
        (f'RAW-noise tertile 2 ({r1:.2f}-{r2:.2f})', (sg >= r1) & (sg < r2)),
        (f'RAW-noise tertile 3 (sigma >= {r2:.2f})', sg >= r2),
        ('fa_sn < 2.3 (merged9n J5 band)', sn < 2.3),
    ] + [(f'ISO band {b}', f(iso)) for b, f in L.BANDS]
    RS = L.resamples(grp, NB)
    lvM = (P['SHIP'] >= CUTS[2]).astype(int) + (P['SHIP'] >= CUTS[1]) + (P['SHIP'] >= CUTS[0])
    for bn, mk in bands:
        say(
            f'\n## {bn}: n {int(mk.sum())}, bursts {len(np.unique(grp[mk]))}, graded sharp {int(y[mk].sum())} ({y[mk].mean():.2f})'
        )
        if y[mk].sum() in (0, mk.sum()):
            say('  one class only')
            continue
        a0 = {k: L.auc(Z[k][mk], y[mk]) for k in names}
        A_ = {k: [] for k in names}
        for idx in RS:
            m = mk[idx]
            yy = y[idx][m]
            if m.sum() < 5 or yy.sum() in (0, len(yy)):
                continue
            for k in names:
                A_[k].append(L.auc(Z[k][idx][m], yy))
        ua = {k: np.array(A_[k]) for k in names}
        for k in names:
            lo, hi = L.pct(ua[k])
            dl = L.pct(ua[k] - ua['SHIP']) if k != 'SHIP' else (0, 0)
            lvk = (P[k] >= CUTS[2]).astype(int) + (P[k] >= CUTS[1]) + (P[k] >= CUTS[0])
            say(
                f'  {k:14s} AUC {a0[k]:.3f} [{lo:.3f}, {hi:.3f}] vs merged9n(SHIP) {a0[k] - a0["SHIP"]:+.3f} [{dl[0]:+.3f}, {dl[1]:+.3f}] '
                f'level agreement with SHIP {float((lvk[mk] == lvM[mk]).mean()):.2f}'
            )
    # the full fit: merged10 (RN_PDM form)
    fr = iso >= 1600
    f1 = T4.fit_fus(Xv, np.zeros((n, 0)), S2['sn'], iso, y, fr)
    say(
        f'\nmerged10 fit: rows {n}, fit rows {int(fr.sum())}; RAW sigma of the fit rows: max {S2["sn"][fr].max():.4f}, p98 {np.percentile(S2["sn"][fr], 98):.4f}'
    )
    say(f's0 {f1.s0!r} lo {f1.lo!r} hi {f1.hi!r}; s0*2^hi {f1.s0 * 2.0**f1.hi!r}')
    say(f'bias={f1.w[0]!r}\nw_noise={f1.w[-1]!r}\nterms=(')
    k = f1.k
    for j, nm in enumerate(NAMES):
        say(f'  ({nm!r}, {f1.w[1 + j]!r}, {f1.w[1 + k + j]!r}, {f1.med[j]!r}, {f1.mu[j]!r}, {f1.sd[j]!r}),')
    say(')')
    np.savez(os.path.join(OUT, 'p1_fit.npz'), fap=fap, t75=t75, sg=sg, **{k: Z[k] for k in names})
    open(os.path.join(OUT, 'p1_fit.txt'), 'w').write('\n'.join(out) + '\n')


if __name__ == '__main__':
    main()
