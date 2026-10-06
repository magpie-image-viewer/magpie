# SPDX-License-Identifier: GPL-3.0-or-later
"""Refit of the slim JPEG scorer coefficients of field/merged.py (J5 and the Fusion Score MAIN) with two JPEG inputs,
fa_p and fa_tile75 (notes/2026-10-06-rawnoise-v3.md, step 3). Same data, target, ridge lambda and standardisation as
the shipped fits: MAIN as analysis-scripts/merged/fit_merged3.py (ISO >= 1600 rows of the study table with both RAW
features, fa_sn kept for Ln, s0 / lo / hi as there), J5 as the study's gating refit (all 854 rows, lambda 5). Run with
--full to refit the five-input forms too and print them (reproduction check against the shipped values).

Usage: refit_slim.py --table merged_v2.csv [--full] [--ref ref.csv]
Prints the MAIN / J5 literals for field/merged.py. Labels: the user's own grades as stored in the study table."""

import argparse
import csv
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'merged'))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
import fit_noise_term as F


def fit_j5(X, y):
    """J5 refit: median fill, standardise, L2 logistic lambda 5 -> (bias, [(w, med, mu, sd)])"""
    st = F.Std(X)
    w = F.fit_logit(st(X), y)
    return w[0], [(float(w[1 + i]), float(st.med[i]), float(st.mu[i]), float(st.sd[i])) for i in range(X.shape[1])]


def fit_main(X, y, iso, sn):
    """MAIN refit (form M2) -> dict like merged.MAIN, plus the in-sample AUC"""
    s0 = float(np.median(sn[iso == 1600]))
    m = F.Model('M2', X, y, F.tdict(iso, sn, sn, 'M2'), s0)
    p = X.shape[1]
    return dict(
        bias=float(m.w[0]),
        w_noise=float(m.w[1 + 2 * p]),
        s0=s0,
        lo=float(m.lo),
        hi=float(m.hi),
        w=[
            (float(m.w[1 + i]), float(m.w[1 + p + i]), float(m.st.med[i]), float(m.st.mu[i]), float(m.st.sd[i]))
            for i in range(p)
        ],
        auc=F.auc(m.logit(X, F.tdict(iso, sn, sn, 'M2')), y),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--table', required=True)
    ap.add_argument('--ref')
    ap.add_argument('--full', action='store_true')
    a = ap.parse_args()
    rows = list(csv.DictReader(open(a.table)))

    def col(k):
        o = []
        for r in rows:
            try:
                o.append(float(r[k]))
            except (KeyError, ValueError):
                o.append(np.nan)
        return np.array(o)

    iso, y = col('iso'), col('y').astype(int)
    lg = lambda v: np.log10(np.maximum(v, 0.3))
    ref = {r['path']: r for r in csv.DictReader(open(a.ref))} if a.ref else {}
    if ref:
        sn = np.array(
            [
                float(ref[r['path']]['fa_sn'])
                if r['path'] in ref and ref[r['path']]['fa_sn'] not in ('', 'None')
                else np.nan
                for r in rows
            ]
        )
    else:
        sn = col('fa_sn')
    names = ('fa_p', 'es', 'fa_tile75', 'fa_hf', 'fa_ob')
    J = np.stack([col(k) for k in names], 1)
    R = np.stack([col('n_lum_r2post'), lg(col('n_lum_z2'))], 1)
    keep = (iso >= 1600) & np.isfinite(R).all(1) & np.isfinite(sn)
    print('rows: table', len(rows), 'main', int(keep.sum()), 'sharp', int(y[keep].sum()))
    sets = [('slim', (0, 2))] + ([('full', (0, 1, 2, 3, 4))] if a.full else [])
    for tag, idx in sets:
        nm = [names[i] for i in idx]
        b, t = fit_j5(J[:, idx], y)
        print(f'\n## {tag} J5 (all {len(y)} rows) bias={b!r}')
        for k, v in zip(nm, t):
            print(f'    {k!r}, {v!r}')
        m = fit_main(np.hstack([J[keep][:, idx], R[keep]]), y[keep], iso[keep], sn[keep])
        print(
            f'## {tag} MAIN bias={m["bias"]!r} w_noise={m["w_noise"]!r} s0={m["s0"]!r} lo={m["lo"]!r} hi={m["hi"]!r} in-sample AUC {m["auc"]:.4f}'
        )
        for k, v in zip(nm + ['lum_r2post', 'lum_z2_log10'], m['w']):
            print(f'    {k!r}, {v!r}')


if __name__ == '__main__':
    main()
