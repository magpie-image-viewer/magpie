# SPDX-License-Identifier: GPL-3.0-or-later
"""Fit of the merged3 coefficients of field/merged.py MAIN: the Fusion Score with the measured-noise term (form M2
of the noise-term spike, analysis-scripts/merged/fit_noise_term.py, notes/2026-09-30-noise-term-spike.md).

Ln = clip(log2(fa_sn / s0), lo, hi) replaces L = log2(ISO / 1600) in the main term and in every feature interaction.
Same L2 logistic (lambda 5 on the standardised weights, bias unpenalised), fitted on the main-model rows of the study
table (ISO >= 1600, both RAW features). fa_sn is the re-measured one of --ref (the current runtime library, the
measurement the Noise Gate and the viewer use); s0 = its median over the ISO 1600 rows; lo, hi = its p2, p98 of Ln
on the fitted rows. Prints the MAIN literal for field/merged.py, the in-sample AUC of the fit, the leave-one-burst-out
AUC of M2 and M0 with burst-bootstrap CIs and the paired difference. Labels: the user's ratings as stored in the
study table (a scratch copy); the live ratings file is never read.

Usage: fit_merged3.py --table merged_v2.csv --ref ref.csv [--out result.json]
"""

import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fit_noise_term as F


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--table', required=True)
    ap.add_argument('--ref', required=True)
    ap.add_argument('--out')
    args = ap.parse_args()
    args.measure = False
    rows, ref, col = F.load(args)
    iso_all, y_all = col('iso'), col('y').astype(int)
    lg = lambda v: np.log10(np.maximum(v, 0.3))
    Xall = np.stack(
        [
            col('fa_p'),
            col('es'),
            col('fa_tile75'),
            col('fa_hf'),
            col('fa_ob'),
            col('n_lum_r2post'),
            lg(col('n_lum_z2')),
        ],
        1,
    )
    sn_all = np.array(
        [
            float(ref[r['path']]['fa_sn'])
            if r['path'] in ref and ref[r['path']]['fa_sn'] not in ('', 'None')
            else np.nan
            for r in rows
        ]
    )
    keep = (iso_all >= 1600) & np.isfinite(Xall[:, 5]) & np.isfinite(Xall[:, 6]) & np.isfinite(sn_all)
    X, y, iso, sn = Xall[keep], y_all[keep], iso_all[keep], sn_all[keep]
    groups = np.array([r['group'] for r in rows])[keep]
    d = dict(iso=iso, fa_sn=sn, ref=sn)
    s0 = float(np.median(sn[iso == 1600]))
    consts = dict(M0=None, M1=s0, M2=s0, M3=s0, M4=s0)
    out = dict(rows=int(len(y)), sharp=int(y.sum()), bursts=int(len(np.unique(groups))), s0=s0)
    m = F.Model('M2', X, y, F.tdict(iso, sn, sn, 'M2'), s0)
    p = X.shape[1]
    w, st = m.w, m.st
    out.update(lo=float(m.lo), hi=float(m.hi), fa_sn_lo=float(s0 * 2**m.lo), fa_sn_hi=float(s0 * 2**m.hi))
    out['bias'], out['w_noise'] = float(w[0]), float(w[1 + 2 * p])
    out['terms'] = [
        (f, float(w[1 + i]), float(w[1 + p + i]), float(st.med[i]), float(st.mu[i]), float(st.sd[i]))
        for i, f in enumerate(F.FEATS)
    ]
    out['auc_in_sample'] = F.auc(m.logit(X, F.tdict(iso, sn, sn, 'M2')), y)
    oof = F.lobo(X, y, d, groups, consts)
    tab = F.auc_table({k: oof[k] for k in ('M0', 'M2')}, y, iso, F.boot_indices(groups, F.B_BOOT))
    out['lobo'] = tab
    print(
        'MAIN = dict(bias=%r, w_noise=%r, s0=%r, lo=%r, hi=%r, terms=('
        % (out['bias'], out['w_noise'], s0, out['lo'], out['hi'])
    )
    for t in out['terms']:
        print('    %r,' % (t,))
    print('))')
    print(json.dumps({k: v for k, v in out.items() if k != 'terms'}, indent=1))
    if args.out:
        json.dump(out, open(args.out, 'w'), indent=1)


if __name__ == '__main__':
    main()
