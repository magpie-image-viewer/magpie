#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). CPU cost of TabICL on the pair rows (and the numpy ridge for scale).
"""Context = the augmented fit-set pair rows (about 5200 rows x 28 columns, 3 classes), test = the V pairs and their swaps.
Times, on the cores the process is pinned to: fit (checkpoint load excluded, the column / row / ICL encoding of the context for
the kv-cache mode), predict of 200 rows (a pair costs two rows: the pair and its swap), per ne in {1, 4}, with and without kv_cache.

usage: bench.py --table T"""

import argparse
import importlib.util
import json
import os
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('tpairs', os.path.join(HERE, '2026-10-20-tabicl-pairs.py'))
PR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(PR)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--table', required=True)
    a = ap.parse_args()
    from tabicl import TabICLClassifier

    X, Y, meta = PR.build(json.load(open(a.table)))
    sets = np.array([m['set'] for m in meta])
    fit = np.isin(sets, ['H', 'C', 'P', 'R'])
    Xa, Ya = PR.augment(X[fit], Y[fit])
    Xt = X[~fit]
    Xt = np.vstack([Xt, np.array([PR.swap_row(x) for x in Xt])])[:200]
    ck = [
        os.path.join(r, f)
        for r, _, fs in os.walk(os.environ['HF_HOME'])
        for f in fs
        if f == 'tabicl-classifier-v2-20260212.ckpt'
    ][0]
    print(
        'context rows',
        len(Xa),
        'columns',
        Xa.shape[1],
        'test rows',
        len(Xt),
        'threads',
        os.environ.get('OMP_NUM_THREADS'),
    )
    t0 = time.time()
    m = PR.RidgeMultinomial(10.0).fit(Xa, Ya)
    t1 = time.time()
    m.predict_proba(Xt)
    print(f'numpy ridge: fit {t1 - t0:.2f} s, predict {1000 * (time.time() - t1) / len(Xt):.3f} ms/row')
    for ne in (1, 4):
        for kv in (False, True):
            clf = TabICLClassifier(
                model_path=ck, allow_auto_download=False, n_estimators=ne, device='cpu', random_state=0, kv_cache=kv
            )
            t0 = time.time()
            clf.fit(Xa, Ya)
            tf = time.time() - t0
            clf.predict_proba(Xt[:4])  # warm-up
            t0 = time.time()
            clf.predict_proba(Xt)
            tp = time.time() - t0
            print(
                f'ne={ne} kv_cache={kv}: fit {tf:.2f} s, predict {1000 * tp / len(Xt):.1f} ms/row ({2000 * tp / len(Xt):.1f} ms/pair incl. swap)',
                flush=True,
            )


if __name__ == '__main__':
    main()
