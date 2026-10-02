#!/usr/bin/env python3
"""Field ground-truth test of a per-frame sharpness score against the blind park1 head-sharpness ratings.

The ratings (stage-2 1:1 head crops S1-S4, perched pass A/B Q1-Q4, the perched validator's re-rating) were joined to
frames by $MAGPIE_RAWS/park1-work/sharp_audit/join.py, which is the only script that reads the blind keys. This
harness reads only the joined per-frame table (default $MAGPIE_RAWS/park1-work/sharp_audit/frames_rated.csv,
keyed by dir/file and burst B, no blind IDs) and, optionally, a CSV of scores to test. See FIELD-SHARPNESS-GT.md.

Label sets (columns label_<set>, share_<set>, n_<set> in frames_rated.csv):
  main       ratings whose crop head lies at the AF box that af_field measured, excluding stage-2 REF images (anchored)
             and raters who used a computed gradient/Laplacian measure (all Q3; S4 orders 11-15, 18, 20; S2 order 26)
  all        every non-REF rating (any crop position, instrument-assisted raters included)
  withinstr  as main, but instrument-assisted raters included
  label = sharp if the share of sharp among judged ratings > 0.5, soft if < 0.5; ties are dropped.

Output (stdout):
  1. overall AUC of each score for label sharp (Mann-Whitney, ties 0.5), 95 % percentile CI from a cluster bootstrap
     over bursts B;
  2. the same by ISO band (<= 1600, 1601-3200, 3201-6399, >= 6400; per-frame ISO), plus the >= 6400 minus <= 1600
     difference with a paired cluster-bootstrap CI;
  3. within-burst ranking AUC: over all (sharp, soft) frame pairs in the same burst, the share where the sharp frame
     scores higher (ties 0.5); pooled over bursts, cluster-bootstrap CI; overall and by the burst's median ISO band;
  4. optional --binary COL=VALUE: sensitivity / specificity / PPV / NPV / balanced accuracy of "COL == VALUE" as a sharp
     call, overall and by ISO band, with cluster-bootstrap CIs;
  5. optional --by COL: overall AUC split by another column of the frame table (e.g. phase, ext, floor).
AUC 0.5 = chance. A score where LOWER means sharper can be flipped with --flip COL (reported as such).

usage:
  python3 analysis-scripts/sharp2/field_ratings_eval.py --cols es,es_rel,box_es25,box_es40,box_es60,box_lapn \\
      --binary verdict=sharp [--set main] [--by phase] [--boot 2000] [--seed 20260925]
  python3 analysis-scripts/sharp2/field_ratings_eval.py --scores new_scores.csv --cols focus [--flip width]
      (scores CSV: column `file` (R52_xxxx.CR3) and optionally `dir`, plus one column per score)
  --out-csv PATH writes every table row (score, table, stratum, n, auc, lo, hi, ...) to a CSV.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, sys
import numpy as np
import pandas as pd

FRAMES = f'{PATHS.RAWS}/park1-work/sharp_audit/frames_rated.csv'
BANDS = ['<=1600', '1601-3200', '3201-6399', '>=6400']


def band_of(iso):
    return pd.cut(pd.Series(iso, dtype=float), [0, 1600, 3200, 6399, 1e6], labels=BANDS).astype(str).values


def auc(s, y):
    """Mann-Whitney AUC of score s for y == 1, ties counted 0.5"""
    n1, n0 = int(y.sum()), int(len(y) - y.sum())
    if n1 == 0 or n0 == 0:
        return np.nan
    r = pd.Series(s).rank(method='average').values
    return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def within_counts(s, y, b):
    """per burst: (concordant pairs incl. 0.5 ties, number of sharp x soft pairs)"""
    out = {}
    for k in np.unique(b):
        m = b == k
        sp, sn = s[m & (y == 1)], s[m & (y == 0)]
        if len(sp) and len(sn):
            d = sp[:, None] - sn[None, :]
            out[k] = ((d > 0).sum() + 0.5 * (d == 0).sum(), d.size)
    return out


class Boot:
    """cluster bootstrap over bursts: fixed resamples of burst labels, reused for every statistic"""

    def __init__(self, bursts, n, seed):
        self.u = np.unique(bursts)
        rng = np.random.default_rng(seed)
        self.idx = [rng.integers(0, len(self.u), len(self.u)) for _ in range(n)]

    def rows(self, bursts):
        pos = {k: np.flatnonzero(bursts == k) for k in self.u}
        for ix in self.idx:
            yield np.concatenate([pos[self.u[i]] for i in ix if len(pos[self.u[i]])] or [np.array([], int)])

    def ci(self, vals):
        v = np.asarray([x for x in vals if np.isfinite(x)])
        return (np.percentile(v, 2.5), np.percentile(v, 97.5)) if len(v) > 20 else (np.nan, np.nan)


def fmt(a, lo, hi):
    return f'{a:.3f} [{lo:.3f}, {hi:.3f}]' if np.isfinite(a) else '   -'


def overall(d, col, boot, strat=None):
    s, y, b = d[col].values.astype(float), d.y.values, d.B.values
    a = auc(s, y)
    bs = [auc(s[r], y[r]) for r in boot.rows(b)]
    lo, hi = boot.ci(bs)
    return dict(
        n=len(d), bursts=len(np.unique(b)), sharp=int(y.sum()), soft=int(len(y) - y.sum()), auc=a, lo=lo, hi=hi
    ), np.array(bs)


def within(d, col, boot):
    s, y, b = d[col].values.astype(float), d.y.values, d.B.values
    c = within_counts(s, y, b)
    if not c:
        return dict(bursts=0, pairs=0, auc=np.nan, lo=np.nan, hi=np.nan)
    keys = np.array(list(c))
    conc = np.array([c[k][0] for k in keys])
    npr = np.array([c[k][1] for k in keys])
    a = conc.sum() / npr.sum()
    pos = {k: i for i, k in enumerate(keys)}
    bs = []
    for ix in boot.idx:
        sel = [pos[boot.u[i]] for i in ix if boot.u[i] in pos]
        bs.append(conc[sel].sum() / npr[sel].sum() if sel and npr[sel].sum() else np.nan)
    lo, hi = boot.ci(bs)
    return dict(bursts=len(keys), pairs=int(npr.sum()), auc=a, lo=lo, hi=hi)


def binary(d, col, val, boot):
    call = (d[col].astype(str) == val).values.astype(int)
    y, b = d.y.values, d.B.values

    def st(c, yy):
        tp, fn = int(((c == 1) & (yy == 1)).sum()), int(((c == 0) & (yy == 1)).sum())
        tn, fp = int(((c == 0) & (yy == 0)).sum()), int(((c == 1) & (yy == 0)).sum())
        sens = tp / (tp + fn) if tp + fn else np.nan
        spec = tn / (tn + fp) if tn + fp else np.nan
        ppv = tp / (tp + fp) if tp + fp else np.nan
        npv = tn / (tn + fn) if tn + fn else np.nan
        return dict(sens=sens, spec=spec, ppv=ppv, npv=npv, bacc=(sens + spec) / 2, tp=tp, fn=fn, tn=tn, fp=fp)

    o = st(call, y)
    bs = [st(call[r], y[r]) for r in boot.rows(b)]
    for k in ('sens', 'spec', 'ppv', 'npv', 'bacc'):
        o[k + '_lo'], o[k + '_hi'] = boot.ci([x[k] for x in bs])
    return o


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--frames', default=FRAMES)
    ap.add_argument('--scores', help='CSV with file [, dir] and score columns; merged onto the rated frames')
    ap.add_argument('--cols', default='es,es_rel', help='comma-separated score columns (frame table or --scores CSV)')
    ap.add_argument('--flip', default='', help='comma-separated columns where lower = sharper (negated)')
    ap.add_argument('--set', default='main', choices=['main', 'all', 'withinstr'])
    ap.add_argument('--binary', action='append', default=[], help='COL=VALUE sharp call, e.g. verdict=sharp')
    ap.add_argument('--by', action='append', default=[], help='extra column to split the overall AUC by')
    ap.add_argument('--boot', type=int, default=2000)
    ap.add_argument('--seed', type=int, default=20260925)
    ap.add_argument('--common', action='store_true', help='restrict every score to frames where all --cols are finite')
    ap.add_argument('--out-csv')
    a = ap.parse_args()

    F = pd.read_csv(a.frames, low_memory=False)
    cols = [c for c in a.cols.split(',') if c]
    flip = {c for c in a.flip.split(',') if c}
    if a.scores:
        S = pd.read_csv(a.scores)
        on = ['dir', 'file'] if 'dir' in S.columns else ['file']
        S['file'] = S.file.astype(str).str.replace(r'^(?!.*\.CR3$)(.*)$', r'\1.CR3', regex=True)
        if 'dir' in S.columns:
            S['dir'] = S['dir'].astype(str)
            F['dir'] = F['dir'].astype(str)
        S = S[on + [c for c in cols if c in S.columns]].drop_duplicates(on)
        clash = [c for c in cols if c in S.columns and c in F.columns]
        F = F.drop(columns=clash).merge(S, on=on, how='left', validate='1:1')
        print(
            f'scores: {a.scores}: {len(S)} rows; matched to rated frames: '
            f'{int(F[[c for c in cols if c in F.columns]].notna().any(axis=1).sum())} of {len(F)}'
        )
    miss = [c for c in cols if c not in F.columns]
    if miss:
        sys.exit(f'missing score columns: {miss}')
    lab = f'label_{a.set}'
    D = F[F[lab].isin(['sharp', 'soft'])].copy()
    D['y'] = (D[lab] == 'sharp').astype(int)
    D['band'] = band_of(D.iso)
    D['bband'] = D.B.map(D.groupby('B').iso.median().pipe(lambda s: pd.Series(band_of(s.values), index=s.index)))
    for c in cols:
        D[c] = pd.to_numeric(D[c], errors='coerce') * (-1 if c in flip else 1)
    if a.common:
        D = D[np.isfinite(D[cols]).all(axis=1)]
    boot = Boot(D.B.values, a.boot, a.seed)
    rows = []
    print(
        f'label set: {a.set}; frames with a sharp/soft label: {len(D)} ({D.y.sum()} sharp, {len(D) - D.y.sum()} soft), '
        f'bursts {D.B.nunique()}; ties dropped: {int((F[lab] == "tie").sum())}; bootstrap {a.boot} over bursts, seed {a.seed}'
    )
    print('flipped (lower = sharper):', sorted(flip) or 'none')

    print('\n## 1. Overall AUC for rated sharp (cluster bootstrap over bursts)\n')
    print('| score | frames | bursts | sharp / soft | AUC [95 % CI] |\n|---|---|---|---|---|')
    for c in cols:
        d = D[np.isfinite(D[c])]
        o, _ = overall(d, c, boot)
        rows.append(dict(score=c, table='overall', stratum='all', **o))
        print(f'| {c} | {o["n"]} | {o["bursts"]} | {o["sharp"]} / {o["soft"]} | {fmt(o["auc"], o["lo"], o["hi"])} |')

    print('\n## 2. AUC by ISO band (frame ISO)\n')
    print('| score | ' + ' | '.join(BANDS) + ' | >=6400 minus <=1600 |\n|---|' + '---|' * (len(BANDS) + 1))
    for c in cols:
        d = D[np.isfinite(D[c])]
        cells, bsb = [], {}
        for bd in BANDS:
            q = d[d.band == bd]
            if len(q) < 10 or q.y.nunique() < 2:
                cells.append('-')
                continue
            o, _ = overall(q, c, boot)
            rows.append(dict(score=c, table='iso_band', stratum=bd, **o))
            cells.append(f'{fmt(o["auc"], o["lo"], o["hi"])} (n {o["n"]}, {o["sharp"]}/{o["soft"]}, {o["bursts"]} b)')
        # paired bootstrap of the band difference (same burst resamples)
        s, y, b, bd_ = d[c].values.astype(float), d.y.values, d.B.values, d.band.values
        hi_m, lo_m = bd_ == '>=6400', bd_ == '<=1600'
        dif = auc(s[hi_m], y[hi_m]) - auc(s[lo_m], y[lo_m])
        bs = []
        for r in boot.rows(b):
            h, l = r[hi_m[r]], r[lo_m[r]]
            bs.append(auc(s[h], y[h]) - auc(s[l], y[l]) if len(h) and len(l) else np.nan)
        lo, hi = boot.ci(bs)
        rows.append(dict(score=c, table='iso_diff', stratum='>=6400 - <=1600', auc=dif, lo=lo, hi=hi))
        print(f'| {c} | ' + ' | '.join(cells) + f' | {dif:+.3f} [{lo:+.3f}, {hi:+.3f}] |')

    print('\n## 3. Within-burst ranking AUC (sharp vs soft pairs in the same burst; burst median ISO band)\n')
    print('| score | all | ' + ' | '.join(BANDS) + ' |\n|---|---|' + '---|' * len(BANDS))
    for c in cols:
        d = D[np.isfinite(D[c])]
        cells = []
        for bd in ['all'] + BANDS:
            q = d if bd == 'all' else d[d.bband == bd]
            o = within(q, c, boot)
            rows.append(
                dict(
                    score=c,
                    table='within',
                    stratum=bd,
                    n=o['pairs'],
                    bursts=o['bursts'],
                    auc=o['auc'],
                    lo=o['lo'],
                    hi=o['hi'],
                )
            )
            cells.append(
                f'{fmt(o["auc"], o["lo"], o["hi"])} ({o["pairs"]} pairs, {o["bursts"]} b)' if o['bursts'] else '-'
            )
        print(f'| {c} | ' + ' | '.join(cells) + ' |')

    for spec in a.binary:
        col, val = spec.split('=', 1)
        print(f'\n## 4. Binary call "{col} == {val}" as sharp\n')
        print(
            '| stratum | frames | TP / FN / TN / FP | sensitivity | specificity | PPV | NPV | balanced acc. |\n|---|---|---|---|---|---|---|---|'
        )
        for bd in ['all'] + BANDS:
            q = D if bd == 'all' else D[D.band == bd]
            if len(q) < 10:
                continue
            o = binary(q, col, val, boot)
            rows.append(dict(score=spec, table='binary', stratum=bd, n=len(q), **o))
            f = lambda k: fmt(o[k], o[k + '_lo'], o[k + '_hi'])
            print(
                f'| {bd} | {len(q)} | {o["tp"]} / {o["fn"]} / {o["tn"]} / {o["fp"]} | {f("sens")} | {f("spec")} | {f("ppv")} | '
                f'{f("npv")} | {f("bacc")} |'
            )

    for by in a.by:
        print(f'\n## 5. Overall AUC by {by}\n')
        print('| score | ' + by + ' | frames | bursts | sharp / soft | AUC [95 % CI] |\n|---|---|---|---|---|---|')
        for c in cols:
            d = D[np.isfinite(D[c])]
            for v, q in d.groupby(by):
                if len(q) < 10 or q.y.nunique() < 2:
                    continue
                o, _ = overall(q, c, boot)
                rows.append(dict(score=c, table=f'by_{by}', stratum=str(v), **o))
                print(
                    f'| {c} | {v} | {o["n"]} | {o["bursts"]} | {o["sharp"]} / {o["soft"]} | {fmt(o["auc"], o["lo"], o["hi"])} |'
                )
    if a.out_csv:
        pd.DataFrame(rows).to_csv(a.out_csv, index=False)
        print(f'\ntable rows -> {a.out_csv}')


if __name__ == '__main__':
    main()
