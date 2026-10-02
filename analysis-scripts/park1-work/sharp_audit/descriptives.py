"""Descriptive checks for FIELD-SHARPNESS-GT.md (post hoc, not declared).
 1. es / es_rel medians of rated-sharp vs rated-soft frames by ISO band (main set): how noise shifts es.
 2. Rater agreement ceiling: frames judged by >= 2 non-instrument raters (main-quality sources S2f / PA / PBc / V,
    head_at_box = 1): pairwise agreement and Cohen kappa; balanced accuracy of one rater's call against the other
    raters' majority (leave-one-out) = the ceiling for any single binary call scored against these labels.
 3. Exact tests on the REF audit counts (ref_audit.csv): head missed by the REF crop, es_rel vs stage-1 REFs;
    REF not verified sharp, TS-2 vs TS+2 (two-sided Fisher exact, hypergeometric, no scipy).
 4. Where the verdict's false 'sharp' calls come from: soft-rated frames by the burst's own soft share (es_rel is
    relative to the burst's 75th percentile).
 5. Writes frames_rated_perched.csv / frames_rated_stage2.csv (subsets for field_ratings_eval.py --frames).
Usage: python3 descriptives.py > descriptives.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys
from itertools import combinations
from math import comb
import numpy as np, pandas as pd

A = f'{PATHS.RAWS}/park1-work/sharp_audit/'


def fisher(a, b, c, d):
    """two-sided Fisher exact p for [[a, b], [c, d]] (sum of tables with P <= P(observed))"""
    r1, r2, c1, n = a + b, c + d, a + c, a + b + c + d

    def p(x):
        return comb(r1, x) * comb(r2, c1 - x) / comb(n, c1)

    po = p(a)
    lo, hi = max(0, c1 - r2), min(r1, c1)
    return sum(p(x) for x in range(lo, hi + 1) if p(x) <= po * (1 + 1e-9))


def kappa(x, y):
    x, y = np.asarray(x), np.asarray(y)
    po = (x == y).mean()
    pe = x.mean() * y.mean() + (1 - x.mean()) * (1 - y.mean())
    return (po - pe) / (1 - pe) if pe < 1 else np.nan


def main():
    pd.set_option('display.width', 200)
    F = pd.read_csv(A + 'frames_rated.csv', low_memory=False)
    L = pd.read_csv(A + 'ratings_long.csv', low_memory=False)
    m = F[F.label_main.isin(['sharp', 'soft']) & np.isfinite(F.es)]
    print('## 1. median es / es_rel by label and ISO band (main set)')
    t = m.groupby(['iso_band', 'label_main'], observed=True).agg(
        n=('es', 'size'),
        es=('es', 'median'),
        es_rel=('es_rel', 'median'),
        verdict_sharp=('verdict', lambda s: (s == 'sharp').mean()),
    )
    print(t.round(3).to_string())
    print('\n## 2. rater agreement on shared images (main-quality rows, no instrument raters)')
    q = L[L.src.isin(['S2f', 'PA', 'PBc', 'V']) & (L.instr == 0) & (L.head_at_box == 1) & (L.judged == 1)]
    q = q.assign(key=q.dir.astype(str) + '/' + q.file + '/' + q.src.replace({'PBc': 'PA'}).replace({'V': 'PA'}))
    for grp, srcs in (('stage 2 (S2f)', ['S2f']), ('perched (PA, PBc, V)', ['PA', 'PBc', 'V'])):
        g = q[q.src.isin(srcs)]
        piv = g.pivot_table(index=['dir', 'file'], columns='rater', values='sharp', aggfunc='mean')
        piv = piv.round()
        pa, ks, ns = [], [], []
        for r1, r2 in combinations(piv.columns, 2):
            x = piv[[r1, r2]].dropna()
            if len(x) >= 10:
                pa.append((x[r1] == x[r2]).mean())
                ks.append(kappa(x[r1], x[r2]))
                ns.append(len(x))
                print(f'  {grp} {r1}-{r2}: n {len(x)}, agreement {pa[-1]:.3f}, kappa {ks[-1]:.3f}')
        if ns:
            w = np.array(ns) / sum(ns)
            print(
                f'  {grp}: pair-weighted agreement {np.dot(w, pa):.3f}, kappa {np.dot(w, ks):.3f} ({len(ns)} pairs, {sum(ns)} comparisons)'
            )
        # leave-one-out: one rater vs the majority of the others (frames with >= 2 other raters, or 1 other)
        tp = fn = tn = fp = 0
        for idx, row in piv.iterrows():
            v = row.dropna()
            if len(v) < 2:
                continue
            for r in v.index:
                o = v.drop(r).mean()
                if o == 0.5:
                    continue
                y, c = o > 0.5, v[r] == 1
                tp += y and c
                fn += y and not c
                tn += (not y) and (not c)
                fp += (not y) and c
        if tp + fn and tn + fp:
            se, sp = tp / (tp + fn), tn / (tn + fp)
            print(
                f'  {grp}: single rater vs others\' majority: sens {se:.3f} spec {sp:.3f} balanced acc {(se + sp) / 2:.3f} '
                f'(TP {tp} FN {fn} TN {tn} FP {fp})'
            )
    print('\n## 3. REF audit exact tests')
    R = pd.read_csv(A + 'ref_audit.csv')
    e, s = R[R.ref_how == 'max es_rel'], R[R.ref_how != 'max es_rel']
    a, b, c, d = (
        (e.head_in_ref == 'miss').sum(),
        (e.head_in_ref != 'miss').sum(),
        (s.head_in_ref == 'miss').sum(),
        (s.head_in_ref != 'miss').sum(),
    )
    print(f'  head missed: es_rel REFs {a}/{a + b}, stage-1 REFs {c}/{c + d}; Fisher p {fisher(a, b, c, d):.2e}')
    x, y = R[R.arm == 'TS-2'], R[R.arm == 'TS+2']
    a, b, c, d = (
        x.ref_unverified.sum(),
        (1 - x.ref_unverified).sum(),
        y.ref_unverified.sum(),
        (1 - y.ref_unverified).sum(),
    )
    print(
        f'  REF unverified: TS-2 {a}/{a + b} ({a / (a + b):.3f}), TS+2 {c}/{c + d} ({c / (c + d):.3f}); Fisher p {fisher(a, b, c, d):.3f}'
    )
    a, b, c, d = (
        (x.ref_how == 'max es_rel').sum(),
        (x.ref_how != 'max es_rel').sum(),
        (y.ref_how == 'max es_rel').sum(),
        (y.ref_how != 'max es_rel').sum(),
    )
    print(f'  REF from es_rel: TS-2 {a}/{a + b}, TS+2 {c}/{c + d}; Fisher p {fisher(a, b, c, d):.3f}')
    a, b, c, d = (
        (x.head_in_ref == 'miss').sum(),
        (x.head_in_ref != 'miss').sum(),
        (y.head_in_ref == 'miss').sum(),
        (y.head_in_ref != 'miss').sum(),
    )
    print(f'  REF missed the head: TS-2 {a}/{a + b}, TS+2 {c}/{c + d}; Fisher p {fisher(a, b, c, d):.3f}')
    hi, lo = R[R.iso >= 6400], R[R.iso < 6400]
    a, b, c, d = (
        (hi.ref_how == 'max es_rel').sum(),
        (hi.ref_how != 'max es_rel').sum(),
        (lo.ref_how == 'max es_rel').sum(),
        (lo.ref_how != 'max es_rel').sum(),
    )
    print(f'  REF from es_rel: ISO >= 6400 {a}/{a + b}, < 6400 {c}/{c + d}; Fisher p {fisher(a, b, c, d):.3f}')
    print('\n## 4. soft-rated frames (main set): verdict by the burst\'s soft share among its rated frames')
    bs = m.groupby('B').label_main.apply(lambda s: (s == 'soft').mean()).rename('burst_soft_share')
    mm = m.merge(bs, on='B')
    so = mm[mm.label_main == 'soft']
    so = so.assign(
        bshare=pd.cut(
            so.burst_soft_share, [0, 0.34, 0.67, 1.0], labels=['<=1/3', '1/3-2/3', '>2/3'], include_lowest=True
        )
    )
    print(
        so.groupby('bshare', observed=True)
        .agg(n=('es', 'size'), verdict_sharp=('verdict', lambda s: (s == 'sharp').mean()), es_rel=('es_rel', 'median'))
        .round(3)
        .to_string()
    )
    print('\n## 5. subsets for the harness')
    per = F[F.phase == 'perched']
    st = F[F.phase != 'perched']
    per.to_csv(A + 'frames_rated_perched.csv', index=False)
    st.to_csv(A + 'frames_rated_stage2.csv', index=False)
    print(f'  frames_rated_perched.csv {len(per)} rows, frames_rated_stage2.csv {len(st)} rows')


if __name__ == '__main__':
    main()
