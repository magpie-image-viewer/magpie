#!/usr/bin/env python3
"""Screen check of the proposed verdict rule (analysis-scripts/fieldlib/sharp2.rate): es (sharp.py box_es60) >= ES_CUT is
sharp; where es is NaN (box has too little local contrast for sharp.py's floor of 60 grey levels) the
sharp2 width w_at25 <= W_CUT decides. Compared with es alone (NaN = not sharp). In focus = |err| <= 1 DOF/2,
out = |err| > 2. Balanced accuracy per stress level, paired difference with a takeoff cluster bootstrap.

usage: python3 analysis-scripts/sharp2/rule_eval.py --split dev|test [--group cr3|jpg15] [--boot 500]
"""
import os as _os, sys as _sys
_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, pickle, sys
import numpy as np
import pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, PATHS.REPO)
sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/fieldlib')   # research modules (sharp2, validate_screen)
import stats                                  # noqa: E402
import sharp2 as S2                # noqa: E402

C = f'{PATHS.DATA}/_sharp2_cache'
FILES = {'dev': (('pts_all_v1.pkl', 'pts_dev_clut.pkl'), ('ev_dev3.pkl', 'ev_dev_clut_old.pkl')),
         'test': (('pts_all_v1.pkl', 'pts_test_clut.pkl'), ('ev_test_old.pkl',))}


def load(split, group):
    pf, of = FILES[split]
    t = pd.read_pickle(f'{C}/set.pkl')
    t = t[(t.split == split) & (t.group == group) & ((t.aerr <= 1) | (t.aerr > 2))]
    keep = set(t.id)
    rows = []
    for p in pf:
        for r in pickle.load(open(f'{C}/{p}', 'rb')):
            if r['id'] in keep:
                s = stats.summarise(r['w'].astype(np.float64), r['a'].astype(np.float64), r['per_fit'], r['side'])
                rows.append(dict(id=r['id'], level=r['level'], at25=s['at0.25'], n=r['n']))
    o = pd.concat([pd.read_pickle(f'{C}/{p}') for p in of], ignore_index=True)
    o = o[o.cand == 'old'][['id', 'level', 'box_es60']].rename(columns={'box_es60': 'es'})
    d = pd.DataFrame(rows).merge(o, on=['id', 'level']).merge(t[['id', 'takeoff', 'aerr']], on='id')
    d['y'] = (d.aerr <= 1).astype(int)
    return d


def bal(pred, y):
    return 0.5 * (pred[y == 1].mean() + (~pred[y == 0]).mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--split', default='dev')
    ap.add_argument('--group', default='cr3')
    ap.add_argument('--boot', type=int, default=500)
    a = ap.parse_args()
    d = load(a.split, a.group)
    es_cut, w_cut = S2.ES_CUT, S2.W_CUT
    d['pa'] = d.es.values >= es_cut                                   # NaN compares False
    d['pb'] = np.where(np.isfinite(d.es), d.es >= es_cut, d.at25 <= w_cut)
    d['ct'] = ~np.isfinite(d.es) & ~np.isfinite(d.at25)                # 'cannot tell' under the rule
    rng = np.random.default_rng(5)
    print(f'split {a.split} group {a.group}: {d.id.nunique()} stills, {d.takeoff.nunique()} takeoffs; ES_CUT {es_cut} W_CUT {w_cut}')
    for L, g in d.groupby('level'):
        y = g.y.values
        A, B = bal(g.pa.values, y), bal(g.pb.values, y)
        tk = g.takeoff.unique()
        idx = {k: np.flatnonzero(g.takeoff.values == k) for k in tk}
        bs = []
        for _ in range(a.boot):
            i = np.concatenate([idx[k] for k in rng.choice(tk, len(tk))])
            bs.append(bal(g.pb.values[i], y[i]) - bal(g.pa.values[i], y[i]))
        lo, hi = np.percentile(bs, [2.5, 97.5])
        print(f'level {L:6d}: es alone bal.acc {A:.3f}  rule {B:.3f}  diff {B - A:+.3f} [{lo:+.3f},{hi:+.3f}]  '
              f'es NaN in-focus {np.mean(~np.isfinite(g.es.values[y == 1])):.3f}  cannot-tell {g.ct.mean():.3f}')


if __name__ == '__main__':
    main()
