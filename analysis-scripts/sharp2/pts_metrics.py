#!/usr/bin/env python3
"""Screen metrics of the summary statistics (stats.py) of analysis-scripts/fieldlib/sharp2.focus per-point widths (evalpts.py output).

usage: python3 analysis-scripts/sharp2/pts_metrics.py PTS.pkl [--split dev|test] [--group cr3|jpg15] [--boot 300]
                                                      [--calib] [--csv OUT.csv] [--old EVAL.pkl]
Same metric definitions as metrics.py (AUC in vs out with NaN = least sharp, cluster bootstrap over takeoffs,
in-focus / out-of-focus width shift under injected noise, low-contrast stress, mixed-level AUC, within-takeoff AUC).
--old adds old_es40/60 from an evalset.py result for a paired reference.
"""

import argparse, os, pickle, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import metrics as M, stats  # noqa: E402

CACHE = M.CACHE


def table(paths):
    rows = []
    for r in (r for p in paths for r in pickle.load(open(p, 'rb'))):
        s = stats.summarise(r['w'].astype(np.float64), r['a'].astype(np.float64), r['per_fit'], r['side'])
        s = {f'pts:{k}': v for k, v in s.items()}
        s.update(id=r['id'], level=r['level'], **{'pts:cov': r['cov']})
        rows.append(s)
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pts', nargs='+')
    ap.add_argument('--split', default='dev')
    ap.add_argument('--group', default='cr3')
    ap.add_argument('--boot', type=int, default=300)
    ap.add_argument('--calib', action='store_true')
    ap.add_argument('--csv')
    ap.add_argument('--old', nargs='*')
    a = ap.parse_args()
    w = table(a.pts)
    if a.old:
        o = M.variants(pd.concat([pd.read_pickle(p) for p in a.old], ignore_index=True))
        w = w.merge(o[['id', 'level', 'old_es40', 'old_es60']], on=['id', 'level'], how='left')
    t = pd.read_pickle(f'{CACHE}/set.pkl')
    d = w.merge(t, on='id')
    if a.group != 'all':
        d = d[d.group == a.group]
    if a.split != 'all':
        d = d[d.split == a.split]
    cols = [c for c in d.columns if c.startswith('pts:') and c != 'pts:cov'] + [
        c for c in ('old_es40', 'old_es60') if c in d
    ]
    print(f'{d.id.nunique()} stills, {d.takeoff.nunique()} takeoffs, split {a.split}, group {a.group}')
    rows = []
    have = sorted(d.level.unique())
    d0 = d[d.level == 0]
    for c in cols:
        row = dict(var=c)
        for L in have:
            m = M.metr(d[d.level == L], c, a.boot if L in (0, 12800, 112800, 200000, 212800) else 0)
            row.update({f'{k}@{L}': v for k, v in m.items()})
        for L in [v for v in (3200, 6400, 12800) if v in have]:
            for out, nm in ((False, 'shift'), (True, 'shiftout')):
                e, lo, hi = M.shift_ci(d0, d[d.level == L], c, a.boot if L == 12800 else 0, out=out)
                row[f'{nm}@{L}'], row[f'{nm}_lo@{L}'], row[f'{nm}_hi@{L}'] = e, lo, hi
        if 112800 in have and 100000 in have:
            dc = d[d.level == 100000]
            for out, nm in ((False, 'shiftc'), (True, 'shiftcout')):
                e, lo, hi = M.shift_ci(dc, d[d.level == 112800], c, a.boot, out=out)
                row[f'{nm}@112800'], row[f'{nm}_lo@112800'], row[f'{nm}_hi@112800'] = e, lo, hi
        if 200000 in have:
            for L in [v for v in (200000, 212800) if v in have]:
                e, lo, hi = M.shift_ci(d0, d[d.level == L], c, a.boot if L == 212800 else 0)
                row[f'shiftk@{L}'], row[f'shiftk_lo@{L}'], row[f'shiftk_hi@{L}'] = e, lo, hi
        mm = M.mixed(d[d.level.isin(M.LEVELS)], c, a.boot)
        row.update(mix=mm['auc'], mix_lo=mm.get('auc_lo'), mix_hi=mm.get('auc_hi'))
        lv = [v for v in have if v < 200000]
        mm = M.mixed(d[d.level.isin(lv)], c, a.boot, levels=lv)
        row.update(mixc=mm['auc'], mixc_lo=mm.get('auc_lo'), mixc_hi=mm.get('auc_hi'))
        if 200000 in have:
            mm = M.mixed(d, c, a.boot, levels=have)
            row.update(mixk=mm['auc'], mixk_lo=mm.get('auc_lo'), mixk_hi=mm.get('auc_hi'))
        rows.append(row)
        g = lambda k, f='.3f': format(row.get(k, np.nan), f)
        print(
            f"{c:18s} AUC0 {g('auc@0')} [{g('auc_lo@0')},{g('auc_hi@0')}] AUC12800 {g('auc@12800')} [{g('auc_lo@12800')},{g('auc_hi@12800')}] "
            f"AUClc12800 {g('auc@112800')} mix {g('mix')} [{g('mix_lo')},{g('mix_hi')}] mixc {g('mixc')} [{g('mixc_lo')},{g('mixc_hi')}] | "
            f"w_in0 {g('w_in@0', '.2f')} w_out0 {g('w_out@0', '.2f')} shift_in12800 {g('shift@12800', '+.3f')} [{g('shift_lo@12800', '+.3f')},{g('shift_hi@12800', '+.3f')}] "
            f"shift_out12800 {g('shiftout@12800', '+.3f')} [{g('shiftout_lo@12800', '+.3f')},{g('shiftout_hi@12800', '+.3f')}] "
            f"lc in {g('shiftc@112800', '+.3f')} out {g('shiftcout@112800', '+.3f')} | nan_in {g('nan_in@0')}/{g('nan_in@12800')}/{g('nan_in@112800')} "
            f"wtk {g('wtk@0')}/{g('wtk@12800')}"
            + (
                f" | clutter AUC {g('auc@200000')} [{g('auc_lo@200000')},{g('auc_hi@200000')}] +12800 {g('auc@212800')} [{g('auc_lo@212800')},{g('auc_hi@212800')}] "
                f"mixk {g('mixk')} [{g('mixk_lo')},{g('mixk_hi')}] in-shift {g('shiftk@200000', '+.3f')} / {g('shiftk@212800', '+.3f')} nan_in {g('nan_in@200000')}/{g('nan_in@212800')}"
                if 200000 in have
                else ''
            ),
            flush=True,
        )
    if a.csv:
        pd.DataFrame(rows).to_csv(a.csv, index=False)
    if a.calib:
        d['bin'] = pd.cut(d.aerr, M.BINS, labels=M.BLAB, include_lowest=True)
        for c in cols:
            p = d.pivot_table(index='level', columns='bin', values=c, aggfunc='median', observed=True)
            nn = d.assign(isn=d[c].isna()).pivot_table(
                index='level', columns='bin', values='isn', aggfunc='mean', observed=True
            )
            print(f'\n{c}: median by |err| bin (rows = level)')
            print(p.round(2).to_string())
            print('NaN share')
            print(nn.round(3).to_string())


if __name__ == '__main__':
    main()
