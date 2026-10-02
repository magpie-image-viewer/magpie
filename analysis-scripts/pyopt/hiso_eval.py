#!/usr/bin/env python3
"""Out-of-fold accuracy per ISO bin and ISO-ladder invariance of the Python box features and their
noise-corrected variants (hiso_feats.py output).

usage: hiso_eval.py --feat feat_manifest.csv --ladder-feat feat_ladder.csv [--frames frames.csv]

Ground truth: the user's ratings only (frames.csv rating column; 'sharp' = pass, every other rating
= fail). Models: ridge logistic regressions on the named columns, fitted out of fold only, with the
sharplib evaluation code (tools/evaluate.py of the library's main checkout, imported read-only):
leave-one-burst-out (LOBO), 10-fold x 20 repeats grouped by burst (kf20), cluster-bootstrap 95 % CIs
over bursts. Per ISO bin: accuracy, AUC and balanced accuracy of the LOBO predictions (p >= 0.5).
References from frames.csv (fixed production coefficients, fitted in Magpie on these ratings, so not
out of fold): the fa2 box band (fa_band_box) and fa4 (fa4_band), pass = sharp or likely.

Ladder: every spec is fitted on all rated manifest frames and applied to the ladder crops (ISO term
from the rung's ISO equivalent); per rung the pass agreement with the clean rung and the pass-rate
change. Per feature: median shift against the clean crop and the spread of the shift, both in units
of the feature's between-frame standard deviation on the clean rung.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, sys
import numpy as np, pandas as pd

SL = os.environ.get('SHARPLIB_TOOLS') or os.path.join(PATHS.SHARPLIB, 'tools')
sys.path.insert(0, SL)
import evaluate as ev  # noqa: E402

W = f'{PATHS.DATA}/sharplib_work'
BINS = ((0, 1600), (1600, 6400), (6400, 12800), (12800, 1e9))
FEATS = ['fa_tile75', 'fa_hf', 'fa_ob', 't75_nc', 't75_nm', 't75_nmr', 'hf_sub', 'hf_meas', 'ob_nlf', 'fa_sn']
SPECS = [
    ('fa2 (tile75, hf, iso)', ['p_fa_tile75', 'p_fa_hf', 'iso_l2']),
    ('fa2 no iso', ['p_fa_tile75', 'p_fa_hf']),
    ('fa2 + ob', ['p_fa_tile75', 'p_fa_hf', 'p_fa_ob', 'iso_l2']),
    ('fa2 + ob no iso', ['p_fa_tile75', 'p_fa_hf', 'p_fa_ob']),
    ('t75_nc, hf, iso', ['p_t75_nc', 'p_fa_hf', 'iso_l2']),
    ('t75_nm, hf, iso', ['p_t75_nm', 'p_fa_hf', 'iso_l2']),
    ('t75_nmr, hf, iso', ['p_t75_nmr', 'p_fa_hf', 'iso_l2']),
    ('tile75, hf_sub, iso', ['p_fa_tile75', 'p_hf_sub', 'iso_l2']),
    ('tile75, hf_meas, iso', ['p_fa_tile75', 'p_hf_meas', 'iso_l2']),
    ('fa2 + ob_nlf', ['p_fa_tile75', 'p_fa_hf', 'p_ob_nlf', 'iso_l2']),
    ('t75_nm, hf_sub, ob_nlf, iso', ['p_t75_nm', 'p_hf_sub', 'p_ob_nlf', 'iso_l2']),
    ('t75_nm, hf_sub, ob_nlf no iso', ['p_t75_nm', 'p_hf_sub', 'p_ob_nlf']),
    ('t75_nc, hf_sub, ob no iso', ['p_t75_nc', 'p_hf_sub', 'p_fa_ob']),
    ('tile75, ob, iso (no hf)', ['p_fa_tile75', 'p_fa_ob', 'iso_l2']),
    ('tile75, ob no iso (no hf)', ['p_fa_tile75', 'p_fa_ob']),
    ('t75_nc, ob, iso (no hf)', ['p_t75_nc', 'p_fa_ob', 'iso_l2']),
    ('t75_nc, ob no iso (no hf)', ['p_t75_nc', 'p_fa_ob']),
    ('t75_nc, hf, ob, sn', ['p_t75_nc', 'p_fa_hf', 'p_fa_ob', 'p_fa_sn']),
    # post hoc, after the library's contrast model (raw vs noise-corrected steepness, opposite weights)
    ('post hoc: tile75, t75_nm, ob', ['p_fa_tile75', 'p_t75_nm', 'p_fa_ob']),
    ('post hoc: tile75, t75_nm, hf, ob', ['p_fa_tile75', 'p_t75_nm', 'p_fa_hf', 'p_fa_ob']),
]


def bins_of(iso):
    return [((iso >= a) & (iso < b)) for a, b in BINS]


def per_bin(pred, p, y, iso):
    acc, auc, ba = [], [], []
    for k in bins_of(iso):
        acc.append((pred[k] == y[k]).mean() if k.any() else np.nan)
        f = k & np.isfinite(p)
        auc.append(ev.auc(p[f], y[f]) if f.any() else np.nan)
        tp = ((pred == 1) & (y == 1) & k).sum() / max(1, (y[k] == 1).sum())
        tn = ((pred == 0) & (y == 0) & k).sum() / max(1, (y[k] == 0).sum())
        ba.append(0.5 * (tp + tn))
    return acc, auc, ba


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', default=f'{W}/frames.csv')
    ap.add_argument('--feat', required=True)
    ap.add_argument('--ladder-feat', required=True)
    ap.add_argument('--repeats', type=int, default=20)
    a = ap.parse_args()
    m = pd.read_csv(a.frames, dtype={'rating': str})
    f = pd.read_csv(a.feat)
    f = f.rename(columns={c: 'p_' + c for c in f.columns if c not in ('path', 'rc', 'err')})
    d = m.merge(f, on='path', how='left', validate='1:1')
    d['iso_l2'] = np.log2(d.iso / 1600.0)
    d['grp'] = d.dir.astype(str) + '/' + d.burst.astype(str)
    r = d[d.rating.notna() & (d.rc == 0)].reset_index(drop=True)
    y = (r.rating == 'sharp').to_numpy(int)
    iso = r.iso.to_numpy(float)
    groups = r.grp.to_numpy()
    hi = iso >= 6400
    print(f'{len(r)} rated frames (user ratings), {len(np.unique(groups))} bursts')
    print(
        'per bin: n / share sharp (= accuracy of calling everything a fail):  '
        + '  '.join(
            f'[{lo},{hi_ if hi_ < 1e8 else "inf"}) {k.sum()} / {y[k].mean():.3f}'
            for (lo, hi_), k in zip(BINS, bins_of(iso))
        )
    )
    hdr = ' '.join(f'{f"[{lo},{int(b) if b < 1e8 else "inf"})":>17s}' for lo, b in BINS)
    print(
        f'\n{"model":34s} {"LOBO acc [CI]":22s} {"kf20":5s} {"AUC":5s}  per-bin acc / AUC / bal.acc: {hdr}   ISO>=6400 acc [CI]'
    )
    for name, col in (('ref: fa2 band (fixed coef.)', 'fa_band_box'), ('ref: fa4 band (fixed coef.)', 'fa4_band')):
        pred = r[col].isin(ev.PASS).to_numpy(int)
        pp = pred.astype(float)
        acc, auc, ba = per_bin(pred, pp, y, iso)
        ci = ev.boot_ci(ev.acc_of(pred, y), groups, 1000)
        cih = ev.boot_ci(ev.acc_of(pred[hi], y[hi]), groups[hi], 1000)
        print(
            f'{name:34s} {ev.fmt_ci((pred == y).mean(), ci):22s} {"":5s} {"":5s}  '
            + ' '.join(f'{u:5.3f}/  -  /{w:5.3f}' for u, w in zip(acc, ba))
            + f'   {ev.fmt_ci((pred[hi] == y[hi]).mean(), cih)}'
        )
    fitted = {}
    for name, cols in SPECS:
        sp = ev.Spec(name, cols)
        p = ev.oof_predict(sp, r, y, groups, None)
        pred = (np.where(np.isfinite(p), p, 0) >= 0.5).astype(int)
        kf = []
        for rep in range(a.repeats):
            pk = ev.oof_predict(sp, r, y, groups, ev.kfold_groups(groups, 10, rep))
            kf.append(((np.where(np.isfinite(pk), pk, 0) >= 0.5).astype(int) == y).mean())
        ci = ev.boot_ci(ev.acc_of(pred, y), groups, 1000)
        cih = ev.boot_ci(ev.acc_of(pred[hi], y[hi]), groups[hi], 1000)
        fin = np.isfinite(p)
        acc, auc, ba = per_bin(pred, p, y, iso)
        print(
            f'{name:34s} {ev.fmt_ci((pred == y).mean(), ci):22s} {np.mean(kf):.3f} {ev.auc(p[fin], y[fin]):.3f}  '
            + ' '.join(f'{u:5.3f}/{v:5.3f}/{w:5.3f}' for u, v, w in zip(acc, auc, ba))
            + f'   {ev.fmt_ci((pred[hi] == y[hi]).mean(), cih)}'
        )
        # full fit for the ladder (rows with every column finite)
        X = r[cols].to_numpy(float)
        ok = np.isfinite(X).all(1)
        mu, sd = ev.standardise_fit(X[ok])
        fitted[name] = (cols, mu, sd, ev.fit_logistic((X[ok] - mu) / sd, y[ok]))

    # ---- ladder invariance
    L = pd.read_csv(a.ladder_feat)
    L = L.rename(
        columns={
            c: 'p_' + c for c in L.columns if c in FEATS or c.startswith(('fa_', 't75_', 'hf_', 'ob', 'n_', 'tiles'))
        }
    )
    L['iso_l2'] = np.log2(L.iso_equiv / 1600.0)
    rungs = ['clean', '3200', '6400', '12800', '25600']
    L['rung'] = L.rung.astype(str)
    P = L.pivot(index='idx', columns='rung')
    print(f'\nISO ladder: {L.idx.nunique()} low-ISO crops x {len(rungs)} rungs (synthetic Canon-like grain)')
    print(
        'feature shift against the clean crop, in SDs of the feature across clean crops: median shift / spread (IQR/1.35)'
    )
    print(f'{"feature":12s} ' + ' '.join(f'{x:>15s}' for x in rungs[1:]))
    for c in FEATS:
        cc = 'p_' + c
        if cc not in L:
            continue
        base = P[cc]['clean']
        s = np.nanstd(base)
        cells = []
        for g in rungs[1:]:
            dlt = (P[cc][g] - base) / s
            q1, q2, q3 = np.nanpercentile(dlt, [25, 50, 75])
            cells.append(f'{q2:+6.2f} / {(q3 - q1) / 1.35:5.2f}')
        print(f'{c:12s} ' + ' '.join(f'{x:>15s}' for x in cells))
    print('\nmodel pass (p >= 0.5) on the ladder: agreement with the clean rung / pass rate (clean pass rate first)')
    print(f'{"model":34s} {"clean":>6s} ' + ' '.join(f'{x:>13s}' for x in rungs[1:]))
    for name, (cols, mu, sd, w) in fitted.items():
        X = L[cols].to_numpy(float)
        p = np.full(len(L), np.nan)
        ok = np.isfinite(X).all(1)
        p[ok] = ev.predict(w, (X[ok] - mu) / sd)
        L['_pass'] = np.where(np.isfinite(p), p >= 0.5, False).astype(int)
        Q = L.pivot(index='idx', columns='rung', values='_pass')
        cells = [f'{(Q[g] == Q["clean"]).mean():.3f} / {Q[g].mean():.2f}' for g in rungs[1:]]
        print(f'{name:34s} {Q["clean"].mean():6.2f} ' + ' '.join(f'{x:>13s}' for x in cells))


if __name__ == '__main__':
    main()
