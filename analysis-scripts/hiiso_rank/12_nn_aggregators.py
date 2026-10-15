# THROWAWAY analysis code (model-improve spike, 2026-10-15). Not runtime. numpy only (+ onnxruntime through nn/eval.py).
"""Does a different reading of the NN output cell maps rank the user's high-ISO picks better than the shipped frame score?

The shipped frame score is -(inverse-variance mean of mu over the cells). Diagnosis (11_nn_diagnose.py): far from the peak mu sits
at a flat floor (about 3.0 = log2 8 px), so the mean cannot order frames on the shoulders. This script runs the ONNX models on
the 480 px square the user rated (origin from burst.npz reg, as 01_features.py), keeps the whole cell maps (mu, log sd s, motion
logit) and scores several readings on the same pairs: mean mu (shipped), q25 / q10 of mu, mean s, mean exp(s), mean of 1 - sigmoid
of the motion head, fraction of cells with mu below 2.5 and below 2.0, the mean of min(mu, 3.2), and the mean of mu over the
cells weighted by exp(-s) instead of exp(-2 s). Labels are the user's HUMAN picks (picks_util), no agent label. Series 0-11
(the ones with cached features). Pairwise accuracy with series bootstrap CI, all pairs and the top-round pairs.
Usage (after sourcing agent-env.sh): python 12_nn_aggregators.py <picks.csv> <local5 dir> <cr3link dir> <nn-design dir> <out dir> [--jobs 8]
"""

import argparse
import json
import math
import os
import sys
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'nn'))
sys.path.insert(0, HERE)
import eval as E  # noqa: E402
import picks_util as P  # noqa: E402

SIDE = 480


def maps(t):
    """cell maps (3 x cells x cells) of one frame for one onnx; t has onnx, path, x0, y0"""
    from field import framenoise, rawcrop, rawedge

    try:
        inf = rawcrop.info(t['path'])
        nz = framenoise.measure_file(t['path'], inf)
        ab = (float(nz['a']), float(nz['b_g']))
        x0, y0 = int(t['x0']) & ~1, int(t['y0']) & ~1
        wx, wy, S = x0 - E.MARGIN, y0 - E.MARGIN, SIDE + 2 * E.MARGIN
        win = rawcrop.sensor(t['path'], wx, wy, wx + S, wy + S)
        pl, off = rawedge.planes_of(win, inf['ph'], (wx, wy), inf['black'])
        y = E.session(t['onnx']).run(None, {'x': E.network_input(pl['G1'], pl['G2'], ab[0], ab[1])})[0][0]
        c0 = math.ceil((E.MARGIN // 2) / E.CELL)
        c1 = (pl['G1'].shape[0] - E.MARGIN // 2) // E.CELL
        return y[:, c0:c1, c0:c1].astype(np.float32)
    except Exception as e:  # noqa: BLE001
        return str(e)


def readings(y):
    mu, s, m = y[0], np.clip(y[1], -4.0, 3.0), y[2]
    w1, w2 = np.exp(-2 * s), np.exp(-s)
    return {
        'mean_mu': -(mu * w1).sum() / w1.sum(),
        'q25_mu': -np.percentile(mu, 25),
        'q10_mu': -np.percentile(mu, 10),
        'mean_s': float(s.mean()),
        'mean_exps': float(np.exp(s).mean()),
        'static': float(np.mean(1 / (1 + np.exp(m)))),
        'frac_mu_lt2.5': float(np.mean(mu < 2.5)),
        'frac_mu_lt2.0': float(np.mean(mu < 2.0)),
        'clip_mu3.2': -float(np.minimum(mu, 3.2).mean()),
        'w1_mu': -(mu * w2).sum() / w2.sum(),
        'sharpest_cell_sd': -float(np.sort(s.ravel())[: max(1, s.size // 20)].mean()),
    }


def main():
    ap = argparse.ArgumentParser()
    for n in ('picks', 'local', 'cr3link', 'nn', 'out'):
        ap.add_argument(n)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--nets', default='run2,run2s')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    rows = [r for r in P.pick_rows(a.picks) if r['a'] < 30 and r['b'] < 30 and r['series'] <= 11 and r['pick'] != 't']
    tasks, keys = [], []
    for s in range(12):
        z = np.load(os.path.join(a.local, f's{s:02d}', 'burst.npz'), allow_pickle=True)
        info = json.loads(str(z['info']))
        cx, cy = [int(v) for v in info['crop'].split(',')[:2]]
        for k, nm in enumerate(info['names']):
            if not z['ok'][k]:
                continue
            for net in a.nets.split(','):
                tasks.append(
                    dict(
                        onnx=os.path.join(a.nn, net, 'model.onnx'),
                        path=os.path.join(a.cr3link, nm),
                        x0=cx + 2 * int(z['reg'][k][1]),
                        y0=cy + 2 * int(z['reg'][k][0]),
                    )
                )
                keys.append((net, s, k))
    with Pool(a.jobs) as p:
        res = list(p.imap(maps, tasks, chunksize=2))
    bad = [r for r in res if isinstance(r, str)]
    print(f'frames x nets {len(res)}, errors {len(bad)} {bad[:2]}')
    R = {}
    for key, y in zip(keys, res):
        if not isinstance(y, str):
            R[key] = readings(y)
    np.savez_compressed(
        os.path.join(a.out, 'maps_run2.npz'),
        **{f'{n}_{s}_{k}': y for (n, s, k), y in zip(keys, res) if not isinstance(y, str) and n == 'run2'},
    )
    names = list(next(iter(R.values())))
    print('\npairwise accuracy of the user pick (winner reads higher), series bootstrap 95 % CI; top = top-round pairs')
    for net in a.nets.split(','):
        for scope in ('all', 'top'):
            sel = [r for r in rows if scope == 'all' or r['top']]
            print(f'-- {net}, {scope} pairs')
            for nm in names:
                by = {}
                for r in sel:
                    w, l = (r['a'], r['b']) if r['pick'] == 'a' else (r['b'], r['a'])
                    x, y = R.get((net, r['series'], w)), R.get((net, r['series'], l))
                    if x is None or y is None:
                        continue
                    d = x[nm] - y[nm]
                    v = 0.5 if d == 0 else float(d > 0)
                    t = by.setdefault(r['series'], [0.0, 0])
                    t[0] += v
                    t[1] += 1
                ks = sorted(by)
                nu = np.array([by[k][0] for k in ks])
                de = np.array([by[k][1] for k in ks])
                ix = np.random.default_rng(5).integers(0, len(ks), (4000, len(ks)))
                b = nu[ix].sum(1) / de[ix].sum(1)
                lo, hi = np.percentile(b, [2.5, 97.5])
                print(f'   {nm:18s} {nu.sum() / de.sum():.3f} [{lo:.3f}, {hi:.3f}]  n {int(de.sum())}')


if __name__ == '__main__':
    main()
