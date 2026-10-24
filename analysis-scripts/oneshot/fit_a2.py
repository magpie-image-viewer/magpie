#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research tool 2026-10-25 (one-shot refit spike) -- the A2 fit: the one-shot blur u_fb of a frame on its own readings.

Rows and target are those of the shipped stage-B fit (merged14, "refitted on the 285 R frames"): the frames of
$MAGPIE_DATA/_scratch/r1-weights/frames_u.csv with se_log2 < 1, target u_log2 (the owner-rated R bursts' measured blur, log2 sensor px).
The frame's merged inputs are the ones the R collect (collect.py, set R) kept at this commit. Model:
  u = b0 + bN Ln + bC SA_own + bT z_fa_tile75 + bX z_x_E     SA_own = STAGE_A . phi(own readings), no burst centring
ridge (lam on every slope, intercept free), numpy only, leave one burst out. A missing les / tdf / tdm is filled with the training median.
One fit per A3 switch (arms.SWITCHES), the switch applied to both the regressors and the standardised inputs.

usage: fit_a2.py --collect DIR/collect.json --out coefs.json [--lam 1.0]
  needs MAGPIE_DATA (frames_u.csv, pair-sets/rate-2026-10.json); never reads a live ratings file."""

import argparse
import csv
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'pairval'))
sys.path.insert(0, HERE)
import arms  # noqa: E402
import spike_nogdbo  # noqa: E402

DATA = os.environ.get('MAGPIE_DATA', '')


def rows(cache):
    """the fit rows -> list of dict(burst, item, frame, u, feats) of frames_u.csv (se_log2 < 1) found in the R collect"""
    imap = spike_nogdbo.item_map(cache, os.path.join(DATA, 'pair-sets', 'rate-2026-10.json'))
    by_item = {}
    for ck, it in imap.items():
        by_item.setdefault(it, []).append(ck)
    out, miss = [], 0
    with open(os.path.join(DATA, '_scratch', 'r1-weights', 'frames_u.csv'), encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if float(r['se_log2']) >= 1:
                continue
            it = int(r['item'])
            hit = None
            for ck in by_item.get(it, []):
                names = cache[ck]['names']
                if r['frame'] in names:
                    hit = (ck, names.index(r['frame']))
                    break
            if hit is None or cache[hit[0]]['feats'][hit[1]] is None:
                miss += 1
                continue
            out.append(
                dict(
                    burst=hit[0], item=it, frame=r['frame'], u=float(r['u_log2']), feats=cache[hit[0]]['feats'][hit[1]]
                )
            )
    print(
        f'rows: {len(out)} in {len(set(x["burst"] for x in out))} bursts; {miss} frames_u rows (se<1) not found in the collect'
    )
    return out


def design(rs, sw, fill=None):
    """regressor matrix of the rows under switch sw; fill: (les, tdf, tdm) or None for the training medians of the rows"""
    ts = [arms.own_terms(r['feats'], sw) for r in rs]
    ok = np.array([t is not None for t in ts])
    if fill is None:
        fill = tuple(float(np.nanmedian([t[k] for t in ts if t is not None])) for k in ('les', 'tdf', 'tdm'))
    X = np.array([arms.a2_row(t, fill, sw) if t is not None else np.full(5, np.nan) for t in ts])
    return X, ok, fill


def lobo(X, y, bk, lam):
    """leave-one-burst-out prediction -> (pred, residual sd)"""
    p = np.zeros(len(y))
    for b in np.unique(bk):
        te = bk == b
        p[te] = X[te] @ arms.fit_ridge(X[~te], y[~te], lam)
    return p, float(np.sqrt(np.mean((p - y) ** 2)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--collect', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--lam', type=float, default=1.0)
    a = ap.parse_args()
    with open(a.collect, encoding='utf-8') as f:
        cache = json.load(f)
    rs = rows(cache)
    y0 = np.array([r['u'] for r in rs])
    bk0 = np.array([r['burst'] for r in rs])
    res = {}
    for sw in (None,) + arms.SWITCHES:
        X, ok, fill = design(rs, sw)
        y, bk = y0[ok], bk0[ok]
        X = X[ok]
        print(f'-- switch off: {sw}: {ok.sum()} rows with a noise term, {len(np.unique(bk))} bursts')
        for lam in (0.0, 0.3, 1.0, 3.0, 10.0):
            _, sd = lobo(X, y, bk, lam)
            print(f'   lam {lam}: LOBO residual sd {sd:.4f}')
        p, sd = lobo(X, y, bk, a.lam)
        coef = arms.fit_ridge(X, y, a.lam)
        # A1 (shipped stage-B weights, C = 0) on the same rows, for reference
        u1 = np.array([arms.u_fb(r['feats'], 'A1', sw=sw) for r, k in zip(rs, ok) if k])
        sd1 = float(np.sqrt(np.mean((u1 - y) ** 2)))
        print(
            f'   lam {a.lam} coef [1, Ln, SA_own, z_tile75, z_x_E] = {np.round(coef, 4).tolist()}  LOBO sd {sd:.4f}  (A1 no-fit sd {sd1:.4f})'
        )
        res['none' if sw is None else sw] = dict(
            coef=coef.tolist(),
            fill=list(fill),
            sd=sd,
            sd_a1=sd1,
            rows=int(ok.sum()),
            bursts=len(np.unique(bk)),
            lam=a.lam,
        )
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(res, f, indent=1)


if __name__ == '__main__':
    main()
