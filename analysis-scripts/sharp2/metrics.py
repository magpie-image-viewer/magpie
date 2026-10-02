#!/usr/bin/env python3
"""Metrics for the candidate focus measures (output of evalset.py) against the screen ground truth.

usage: python3 analysis-scripts/sharp2/metrics.py RESULT.pkl [--group cr3|jpg15|all] [--boot 400]
                                                  [--cands regex] [--csv OUT.csv] [--calib]

Score per candidate variant: width columns (w, w25, wamp) -> score = -width (narrower = sharper);
old es25/40/60 -> score = es, width equivalent 1/(es sqrt(2 pi)) * 2.563.
In focus = |err_box_dof| <= 1, out = > 2 (DOF/2 units at the box centre).
Per (variant, noise level):
  auc       pooled in-vs-out AUC, NaN = least sharp (a measure that says 'cannot tell' on an
            in-focus still loses); CI = cluster bootstrap over takeoffs (percentile, B reps)
  auc_fin   same over finite values only
  nan_in    share of in-focus stills with NaN (false 'cannot tell'); nan_out for out-of-focus
  w_in      median width of in-focus stills; shift = w_in(level) / w_in(level 0) - 1 with CI
  w_out     median width of out-of-focus stills
  wtk       median within-takeoff AUC (takeoffs with >= 2 in and >= 2 out stills)
Mixed-ISO AUC ('mix'): each still is assigned one level at random (fixed seed), in vs out pooled:
the absolute-scale test (a noisy soft still must not outrank a clean sharp one).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, re, sys
import numpy as np
import pandas as pd

CACHE = f'{PATHS.DATA}/_sharp2_cache'
K = 2.563
LEVELS = [0, 3200, 6400, 12800]
BINS = [0, 0.5, 1, 1.5, 2, 3, 5, 1e9]
BLAB = ['0-0.5', '0.5-1', '1-1.5', '1.5-2', '2-3', '3-5', '>5']


def auc(pos, neg):
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    if not len(pos) or not len(neg):
        return np.nan
    r = pd.Series(np.r_[pos, neg]).rank().values
    return (r[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def variants(r):
    """long result -> wide table: one column per variant (cand:stat) holding the width"""
    out = {}
    for cand, g in r.groupby('cand'):
        g = g.set_index(['id', 'level'])
        if cand == 'old':
            for f in (25, 40, 60):
                es = g[f'box_es{f}']
                out[f'old_es{f}'] = K / (es * np.sqrt(2 * np.pi))
            continue
        for st in ('w', 'w25', 'wamp'):
            if st in g and g[st].notna().any():
                out[f'{cand}:{st}'] = g[st]
        if 'cov' in g:
            out[f'{cand}:cov'] = g['cov']
    return pd.DataFrame(out).reset_index()


def load(paths):
    r = pd.concat([pd.read_pickle(p) for p in paths], ignore_index=True)
    w = variants(r)
    t = pd.read_pickle(f'{CACHE}/set.pkl')
    return w.merge(t, on='id', how='left')


def boot_ids(ids, B, seed=0):
    rng = np.random.default_rng(seed)
    return [rng.choice(ids, len(ids)) for _ in range(B)]


def metr(d, col, B=400, seed=0):
    """d: one level; returns dict of metrics with bootstrap CIs"""
    s = -d[col].fillna(np.inf).values  # NaN = least sharp
    fin = np.isfinite(d[col].values)
    pos = (d.aerr <= 1).values
    neg = (d.aerr > 2).values
    tk = d.takeoff.values
    res = dict(
        auc=auc(s[pos], s[neg]),
        auc_fin=auc(s[pos & fin], s[neg & fin]),
        nan_in=float((~fin[pos]).mean()),
        nan_out=float((~fin[neg]).mean()),
        w_in=float(np.nanmedian(d[col].values[pos])) if (pos & fin).any() else np.nan,
        w_out=float(np.nanmedian(d[col].values[neg])) if (neg & fin).any() else np.nan,
    )
    if B:
        ids = np.unique(tk)
        idx = {k: np.flatnonzero(tk == k) for k in ids}
        bs = []
        for smp in boot_ids(ids, B, seed):
            ii = np.concatenate([idx[k] for k in smp])
            bs.append(auc(s[ii][pos[ii]], s[ii][neg[ii]]))
        res['auc_lo'], res['auc_hi'] = np.nanpercentile(bs, [2.5, 97.5])
    # within-takeoff AUC
    wt = []
    for k, ii in pd.Series(np.arange(len(tk))).groupby(tk):
        ii = ii.values
        if pos[ii].sum() >= 2 and neg[ii].sum() >= 2:
            wt.append(auc(s[ii][pos[ii]], s[ii][neg[ii]]))
    res['wtk'] = float(np.median(wt)) if wt else np.nan
    res['n_tk_both'] = len(wt)
    return res


def shift_ci(d0, d1, col, B=400, seed=0, out=False):
    """ratio of median widths level1/level0 - 1 over the in-focus stills (out=True: the > 2 DOF stills),
    cluster bootstrap over takeoffs (paired stills)"""
    a = d0.set_index('id')
    b = d1.set_index('id')
    ids = a.index.intersection(b.index)
    a, b = a.loc[ids], b.loc[ids]
    pos = (a.aerr > 2).values if out else (a.aerr <= 1).values
    wa, wb, tk = a[col].values, b[col].values, a.takeoff.values
    f = lambda m: np.nanmedian(wb[m]) / np.nanmedian(wa[m]) - 1
    est = f(pos)
    u = np.unique(tk[pos])
    idx = {k: np.flatnonzero((tk == k) & pos) for k in u}
    bs = []
    for smp in boot_ids(u, B, seed):
        ii = np.concatenate([idx[k] for k in smp])
        bs.append(np.nanmedian(wb[ii]) / np.nanmedian(wa[ii]) - 1)
    if not bs:
        return est, np.nan, np.nan
    lo, hi = np.nanpercentile(bs, [2.5, 97.5])
    return est, lo, hi


def mixed(d, col, B=400, seed=7, levels=LEVELS):
    """each still at one random level"""
    rng = np.random.default_rng(seed)
    ids = d.id.unique()
    pick = pd.Series(rng.choice(levels, len(ids)), index=ids)
    m = d[d.level.values == pick.loc[d.id].values]
    return metr(m, col, B)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('res', nargs='+')
    ap.add_argument('--group', default='cr3')
    ap.add_argument('--boot', type=int, default=300)
    ap.add_argument('--cands', default='.')
    ap.add_argument('--csv')
    ap.add_argument('--calib', action='store_true')
    ap.add_argument('--split')
    a = ap.parse_args()
    d = load(a.res)
    if a.group != 'all':
        d = d[d.group == a.group]
    if a.split:
        d = d[d.split == a.split]
    cols = [
        c for c in d.columns if (c.startswith('old_es') or re.search(r':(w|w25|wamp)$', c)) and re.search(a.cands, c)
    ]
    print(
        f'{d.id.nunique()} stills, {d.takeoff.nunique()} takeoffs, in {int((d[d.level == 0].aerr <= 1).sum())}, '
        f'out {int((d[d.level == 0].aerr > 2).sum())}; group {a.group}'
    )
    rows = []
    have = sorted(d.level.unique())
    for c in cols:
        row = dict(var=c)
        for L in have:
            dl = d[d.level == L]
            m = metr(dl, c, a.boot if L in (0, 12800, 112800) else 0)
            row.update({f'{k}@{L}': v for k, v in m.items()})
        d0 = d[d.level == 0]
        for L in [v for v in (3200, 6400, 12800) if v in have]:
            e, lo, hi = shift_ci(d0, d[d.level == L], c, a.boot if L == 12800 else 0)
            row[f'shift@{L}'], row[f'shift_lo@{L}'], row[f'shift_hi@{L}'] = e, lo, hi
            e, lo, hi = shift_ci(d0, d[d.level == L], c, a.boot if L == 12800 else 0, out=True)
            row[f'shiftout@{L}'], row[f'shiftout_lo@{L}'], row[f'shiftout_hi@{L}'] = e, lo, hi
        if 112800 in have and 100000 in have:
            dc = d[d.level == 100000]
            e, lo, hi = shift_ci(dc, d[d.level == 112800], c, a.boot)
            row['shiftc@112800'], row['shiftc_lo@112800'], row['shiftc_hi@112800'] = e, lo, hi
            e, lo, hi = shift_ci(dc, d[d.level == 112800], c, a.boot, out=True)
            row['shiftcout@112800'], row['shiftcout_lo@112800'], row['shiftcout_hi@112800'] = e, lo, hi
            e, _, _ = shift_ci(d0, dc, c, 0)
            row['shift_contrast'] = e
        mm = mixed(d[d.level.isin(LEVELS)], c, a.boot)
        row.update(mix=mm['auc'], mix_lo=mm.get('auc_lo'), mix_hi=mm.get('auc_hi'))
        if 112800 in have:
            mm = mixed(d, c, a.boot, levels=have)
            row.update(mixc=mm['auc'], mixc_lo=mm.get('auc_lo'), mixc_hi=mm.get('auc_hi'))
        rows.append(row)
        g = lambda k, f='.3f': format(row.get(k, np.nan), f)
        print(
            f"{c:30s} AUC0 {g('auc@0')} [{g('auc_lo@0')},{g('auc_hi@0')}] AUC12800 {g('auc@12800')} AUClc12800 {g('auc@112800')} "
            f"mix {g('mix')} [{g('mix_lo')},{g('mix_hi')}] mixc {g('mixc')} | w_in0 {g('w_in@0', '.2f')} w_out0 {g('w_out@0', '.2f')} "
            f"shift_in 12800 {g('shift@12800', '+.3f')} [{g('shift_lo@12800', '+.3f')},{g('shift_hi@12800', '+.3f')}] "
            f"shift_out 12800 {g('shiftout@12800', '+.3f')} [{g('shiftout_lo@12800', '+.3f')},{g('shiftout_hi@12800', '+.3f')}] "
            f"lc: in {g('shiftc@112800', '+.3f')} out {g('shiftcout@112800', '+.3f')} | nan_in {g('nan_in@0')}/{g('nan_in@12800')}/{g('nan_in@112800')} "
            f"wtk {g('wtk@0')}/{g('wtk@12800')}",
            flush=True,
        )
    t = pd.DataFrame(rows)
    if a.csv:
        t.to_csv(a.csv, index=False)
    if a.calib:
        d['bin'] = pd.cut(d.aerr, BINS, labels=BLAB, include_lowest=True)
        for c in cols:
            p = d.pivot_table(index='level', columns='bin', values=c, aggfunc='median', observed=True)
            nn = d.assign(isn=d[c].isna()).pivot_table(
                index='level', columns='bin', values='isn', aggfunc='mean', observed=True
            )
            print(f'\n{c}: median width by |err| bin (rows = noise level); NaN share below')
            print(p.round(2).to_string())
            print(nn.round(2).to_string())


if __name__ == '__main__':
    main()
