#!/usr/bin/env python3
"""Fit field/focus_abs.py: logistic p_sharp from tile75 + hf_snr + log2(ISO/1600) on the user's rated
frames (both rounds; sharp vs slight/soft/motion, no-bird / can't-tell left out),
then show out-of-fold band purity for candidate thresholds.

Features are recomputed with field/focus_abs.measure so the fit matches the code
that will run on every frame. Writes focus_abs_rated.csv (features + OOF p)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, PATHS.REPO)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from core import af_bird
from field import tjdec, sharp, focus_abs
from hiso_combo import fit
from anchor2_eval import auc

RAW = f'{PATHS.RAWS}/shoots/park1'


def meas(r):
    head, jpg = af_bird.read_cr3(os.path.join(RAW, r['dir'], r['file']))
    W, H, _ = tjdec.header(jpg)
    R, b = sharp.region((r['bx0'], r['by0'], r['bx1'], r['by1']), W, H)
    y = tjdec.decode_gray(jpg, R)
    return dict(key=r['key'], **focus_abs.measure(y, (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]), r['iso']))


def main():
    d = pd.read_csv(os.path.join(HERE, 'hiso_features.csv'))
    d = d[d.rating.isin(['sharp', 'slight', 'soft', 'motion'])].copy()
    with ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as ex:
        m = pd.DataFrame(list(ex.map(meas, d.to_dict('records'), chunksize=2)))
    d = d.merge(m, on='key')
    d = d.drop(columns=['fa_p', 'fa_band'])
    print(
        'check vs exploration: r(tile75, tile_p75_40) = %.3f, r(hf, log hf_snr) = %.3f'
        % (
            d[['fa_tile75', 'tile_p75_40']].corr().iloc[0, 1],
            np.corrcoef(d.fa_hf.dropna(), np.log(d.loc[d.fa_hf.notna(), 'p_hi'] / d.loc[d.fa_hf.notna(), 'sn'] ** 2))[
                0, 1
            ],
        )
    )
    d['y'] = (d.rating == 'sharp').astype(float)
    ok = d.fa_tile75.notna() & d.fa_hf.notna()
    print('usable %d of %d (nodata %d)' % (ok.sum(), len(d), (~ok).sum()), d[~ok].rating.value_counts().to_dict())
    d['liso'] = np.log2(d.iso / 1600)
    x = d[ok]
    X = x[['fa_tile75', 'fa_hf', 'liso']].values
    mu, sd = X.mean(0), X.std(0)
    w = fit((X - mu) / sd, x.y.values)
    b = w[1:] / sd
    b0 = w[0] - (b * mu).sum()
    print(f'B0, B_TILE, B_HF, B_ISO = {b0:.4f}, {b[0]:.4f}, {b[1]:.4f}, {b[2]:.4f}')
    # out-of-fold probabilities, 10 folds x 20 repeats averaged
    P = np.zeros(len(x))
    rng = np.random.default_rng(1)
    for rep in range(20):
        fold = rng.permutation(len(x)) % 10
        for k in range(10):
            tr, te = fold != k, fold == k
            mu_, sd_ = X[tr].mean(0), X[tr].std(0)
            ww = fit((X[tr] - mu_) / sd_, x.y.values[tr])
            P[te] += 1 / (1 + np.exp(-np.c_[np.ones(te.sum()), (X[te] - mu_) / sd_] @ ww)) / 20
    x = x.assign(p_oof=P)
    hi = x.iso > 3200
    print(
        'OOF AUC all %.3f  >3200 %.3f  <=3200 %.3f  round2 %.3f  round2>3200 %.3f'
        % (
            auc(P[x.y == 1], P[x.y == 0]),
            auc(P[hi & (x.y == 1)], P[hi & (x.y == 0)]),
            auc(P[~hi & (x.y == 1)], P[~hi & (x.y == 0)]),
            auc(P[(x['round'] == 2) & (x.y == 1)], P[(x['round'] == 2) & (x.y == 0)]),
            auc(P[(x['round'] == 2) & hi & (x.y == 1)], P[(x['round'] == 2) & hi & (x.y == 0)]),
        )
    )
    print(
        'plain es (viewer) AUC all %.3f  >3200 %.3f'
        % (auc(x.es_view[x.y == 1], x.es_view[x.y == 0]), auc(x.es_view[hi & (x.y == 1)], x.es_view[hi & (x.y == 0)]))
    )
    print('\nshare rated sharp per OOF p bin (n)')
    x['pbin'] = pd.cut(x.p_oof, [0, 0.2, 0.35, 0.5, 0.6, 0.7, 0.8, 0.9, 1])
    t = x.groupby(['pbin'], observed=True).agg(n=('y', 'size'), sharp=('y', 'mean'))
    t['n>3200'] = x[hi].groupby('pbin', observed=True).size()
    t['sharp>3200'] = x[hi].groupby('pbin', observed=True).y.mean()
    t['r2 sharp'] = x[x['round'] == 2].groupby('pbin', observed=True).y.mean()
    x['ib'] = pd.cut(x.iso, [0, 1600, 3200, 6399, 1e9], labels=['<=1600', '1601-3200', '3201-6399', '>=6400'])
    x['band'] = pd.cut(x.p_oof, [0, 0.2, 0.6, 0.8, 1], labels=['soft', 'unsure', 'likely', 'sharp'])
    print('share of user-sharp frames in the sharp band (recall) and share sharp within it (precision), by ISO')
    print(
        pd.DataFrame(
            dict(
                recall=x[x.y == 1].groupby('ib', observed=True).band.apply(lambda v: (v == 'sharp').mean()),
                precision=x[x.band == 'sharp'].groupby('ib', observed=True).y.mean(),
            )
        )
        .round(2)
        .to_string()
    )
    print(t.round(2).to_string())
    print('\nrating mix per bin')
    print(pd.crosstab(x.pbin, x.rating).to_string())
    d = d.merge(x[['key', 'p_oof']], on='key', how='left')
    d.to_csv(os.path.join(HERE, 'focus_abs_rated.csv'), index=False)


if __name__ == '__main__':
    main()
