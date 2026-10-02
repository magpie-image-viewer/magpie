import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, os
import numpy as np, pandas as pd


def auc(pos, neg):
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    pos, neg = pos[np.isfinite(pos)], neg[np.isfinite(neg)]
    if not len(pos) or not len(neg):
        return np.nan
    r = pd.Series(np.r_[pos, neg]).rank().values
    return (r[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def load(metric_csv, batches):
    m = pd.read_csv(metric_csv)
    gts = []
    for b in batches:
        fn = f'{PATHS.REPO}/cr3/{b}/bird_edgefix_frames.csv'
        if not os.path.exists(fn):
            fn = f'{PATHS.REPO}/cr3/{b}/bird_frames.csv'
        g = pd.read_csv(fn, low_memory=False)
        g['batch'] = b
        gts.append(g)
    g = pd.concat(gts)
    d = m.merge(g, on=['batch', 'file'], how='inner')
    from datetime import datetime

    d['ts'] = pd.to_datetime(d.time.str[:22], format='%Y:%m:%d %H:%M:%S.%f').astype('int64') / 1e9
    d = d.sort_values(['batch', 'ts'])
    gap = d.groupby('batch').ts.diff().fillna(99)
    d['burst'] = (gap > 0.25).cumsum()
    d['err_box_dof'] = (d.z_focus_mm - d.z_box_mm) / (d.dof_mm / 2)
    return d


if __name__ == '__main__':
    d = load(sys.argv[1], sys.argv[2:])
    sel = d[(d.status == 'ok') & (d.focus_state == 'ok') & (d.af_mode == 'single') & (d.af_overlap >= 0.25)].copy()
    print('frames', len(sel), 'bursts', sel.burst.nunique())
    feats = ['box_hf', 'box_mf', 'box_lapn', 'box_es', 'ring_hf', 'ring_mf', 'ring_lapn', 'ring_es']
    for f in feats:
        sel['log_' + f] = np.log(sel[f])
        g = sel.groupby('burst')['log_' + f]
        sel['rel_' + f] = sel['log_' + f] - g.transform(lambda v: v.quantile(0.9))
        sel['relmax_' + f] = sel['log_' + f] - g.transform('max')
    for gtcol in ('focus_err_dof', 'err_box_dof'):
        a = sel[gtcol].abs()
        pos, neg = a <= 1, a > 2
        print(f'\n== GT {gtcol}: in-focus {pos.sum()}  out(>2) {neg.sum()}  (1-2: {((a > 1) & (a <= 2)).sum()})')
        for f in feats:
            print(
                f'{f:10s} raw AUC {auc(sel["log_" + f][pos], sel["log_" + f][neg]):.3f}   rel(q90) {auc(sel["rel_" + f][pos], sel["rel_" + f][neg]):.3f}   rel(max) {auc(sel["relmax_" + f][pos], sel["relmax_" + f][neg]):.3f}'
            )
    sel.to_pickle(sys.argv[1].replace('.csv', '_joined.pkl'))
