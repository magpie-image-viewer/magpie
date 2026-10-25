# PROTOTYPE, not runtime code (eagle 2026-10-25, signal gate)
"""Does a gated RAW Edge Width or RAW Detail add information beyond Box Edges + Spectral Cutoff on the 2026-10-25 card?

Rows: sharp (Burst Octaves peak frames) and soft (>= 4 frames after the last peak) of the 44 kept stacks (owner-endorsed BO
reference, not per-frame owner ratings). Scenes: falloff_card.scenes_of (copied in sg-eval). Leave-one-scene-out numpy
logistic (ridge 1e-2 on standardised features, Newton), held-out probabilities pooled; AUC and log-loss; paired difference
against the base arm with a scene bootstrap (400 draws) of the held-out rows.

Arms (missing value -> 0 after standardising, plus a missing indicator):
  base    Box Edges fa_tile75 (+ missing), Spectral Cutoff raw_cut
  +gate   base + the gate indicator (z_f >= 3) alone: what the gate itself carries
  +tdf    base + tdf (log10 fine-band SNR, continuous; already a Fusion Stage A term)
  +EWg    base + gated RAW Edge Width (-log2 ew_s, + missing)
  +RDg    base + gated RAW Detail (lum_z2_log10, + missing)
  +EWg+RDg
  +EWg|gate, +RDg|gate: the reading added on top of +gate (does the VALUE add beyond the gate's yes/no?)
Coverage block: frames where Box Edges has no reading; AUC there per reading (no reading = soft for gated readings).
usage: .venv/bin/python notes/eagle/proto/2026-10-25-sg-addinfo.py --scores DIR --labels labels.json --stacks stacks.csv"""

import argparse
import importlib.util
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location('sgeval', os.path.join(HERE, '2026-10-25-sg-eval.py'))
E = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(E)

N_BOOT = 400
RIDGE = 1e-2


def rows_of(stacks):
    out = []
    for s in stacks:
        for f in s['frames']:
            y = 1 if f['i'] in s['peak'] else (0 if f['i'] >= s['last'] + E.SOFT_AFTER else None)
            if y is None:
                continue
            out.append(
                dict(
                    f,
                    y=y,
                    scene=s['scene'],
                    st=s['st'],
                    iso=s['iso'],
                    tdf=math.log10(max(f['zf'], 0.3)) if f['zf'] is not None else None,
                )
            )
    return out


def design(rows, cols, train_idx):
    """feature matrix: each col standardised on the training rows; missing -> 0 and an indicator column when any is missing"""
    X = []
    for c in cols:
        v = np.array([np.nan if r[c] is None else r[c] for r in rows], float)
        if c == 'gate':
            X.append(v)
            continue
        miss = ~np.isfinite(v)
        tr = v[train_idx][np.isfinite(v[train_idx])]
        mu, sd = (tr.mean(), tr.std() + 1e-12) if len(tr) else (0.0, 1.0)
        z = np.where(miss, 0.0, (v - mu) / sd)
        X.append(z)
        if miss.any():
            X.append(miss.astype(float))
    X = np.column_stack(X)
    return np.column_stack([np.ones(len(rows)), X])


def fit(X, y, ridge=RIDGE):
    w = np.zeros(X.shape[1])
    R = ridge * np.eye(X.shape[1])
    R[0, 0] = 0
    for _ in range(50):
        p = 1 / (1 + np.exp(-X @ w))
        g = X.T @ (p - y) + R @ w
        H = X.T @ (X * (p * (1 - p))[:, None]) + R
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def loso(rows, cols):
    y = np.array([r['y'] for r in rows], float)
    sc = np.array([r['scene'] for r in rows])
    p = np.zeros(len(rows))
    for s in np.unique(sc):
        tr, te = np.where(sc != s)[0], np.where(sc == s)[0]
        X = design(rows, cols, tr)
        w = fit(X[tr], y[tr])
        p[te] = 1 / (1 + np.exp(-X[te] @ w))
    return p


def auc(p, y):
    return E.auc(p[y == 1], p[y == 0])


def logloss(p, y):
    q = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.mean(y * np.log(q) + (1 - y) * np.log(1 - q)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--stacks', required=True)
    ap.add_argument('--extra', default='')
    a = ap.parse_args()
    stacks = E.load(a)
    rows = rows_of(stacks)
    for r in rows:
        r['gate'] = 1.0 if r['gate'] else 0.0
    y = np.array([r['y'] for r in rows], float)
    sc = np.array([r['scene'] for r in rows])
    scenes = np.unique(sc)
    print(
        f'rows {len(rows)} (sharp {int(y.sum())}, soft {int((1 - y).sum())}), scenes {len(scenes)}, stacks {len(stacks)}'
    )
    arms = {
        'base': ['BE', 'CUT'],
        '+gate': ['BE', 'CUT', 'gate'],
        '+tdf': ['BE', 'CUT', 'tdf'],
        '+EWg': ['BE', 'CUT', 'EWg'],
        '+RDg': ['BE', 'CUT', 'RDg'],
        '+EWg+RDg': ['BE', 'CUT', 'EWg', 'RDg'],
        '+EWg|gate': ['BE', 'CUT', 'gate', 'EWg'],
        '+RDg|gate': ['BE', 'CUT', 'gate', 'RDg'],
        '+EW ungated': ['BE', 'CUT', 'EW'],
        '+RD ungated': ['BE', 'CUT', 'RD'],
    }
    if a.extra:
        arms.update(
            {
                '+EWx': ['BE', 'CUT', 'EWx'],
                '+EWx5': ['BE', 'CUT', 'EWx5'],
                '+EWx5g': ['BE', 'CUT', 'EWx5g'],
                '+EWx5+RDg': ['BE', 'CUT', 'EWx5', 'RDg'],
                '+tdf+EWx5': ['BE', 'CUT', 'tdf', 'EWx5'],
            }
        )
    P = {k: loso(rows, c) for k, c in arms.items()}
    rng = np.random.default_rng(5)
    idx_by_scene = {s: np.where(sc == s)[0] for s in scenes}
    draws = [np.concatenate([idx_by_scene[s] for s in rng.choice(scenes, len(scenes))]) for _ in range(N_BOOT)]
    print('\n| arm | LOSO AUC | diff vs base [95 % scene CI] | log-loss | diff vs base [95 % CI] (negative = better) |')
    print('|---|---|---|---|---|')
    for k, p in P.items():
        da = [auc(p[d], y[d]) - auc(P['base'][d], y[d]) for d in draws]
        dl = [logloss(p[d], y[d]) - logloss(P['base'][d], y[d]) for d in draws]
        da = [v for v in da if v == v]
        print(
            f'| {k} | {auc(p, y):.4f} | {auc(p, y) - auc(P["base"], y):+.4f} [{np.percentile(da, 2.5):+.4f}, {np.percentile(da, 97.5):+.4f}] | '
            f'{logloss(p, y):.4f} | {logloss(p, y) - logloss(P["base"], y):+.4f} [{np.percentile(dl, 2.5):+.4f}, {np.percentile(dl, 97.5):+.4f}] |'
        )
    # per ISO band, base vs best gated arms
    for name, f in E.BANDS:
        m = np.array([f(r['iso']) for r in rows])
        if m.sum() and len(np.unique(y[m])) == 2:
            print(
                f'ISO {name}: rows {int(m.sum())} sharp {int(y[m].sum())}: '
                + ', '.join(
                    f'{k} {auc(P[k][m], y[m]):.3f}'
                    for k in ('base', '+gate', '+tdf', '+EWg', '+RDg', '+EWg+RDg')
                    + (('+EWx', '+EWx5') if a.extra else ())
                )
            )
    # coverage where Box Edges is missing
    nob = [r for r in rows if r['BE'] is None]
    yb = np.array([r['y'] for r in nob], float)
    print(
        f'\nBox Edges missing on {len(nob)} of {len(rows)} labelled rows (sharp {int(yb.sum())}, soft {int((1 - yb).sum())}); all card frames: '
        f'{sum(f["BE"] is None for s in stacks for f in s["frames"])} of {sum(len(s["frames"]) for s in stacks)}'
    )
    for k in ('CUT', 'tdf', 'EW', 'EWg', 'RD', 'RDg') + (('EWx', 'EWx5', 'EWx5g') if a.extra else ()):
        v = np.array([-1e9 if r[k] is None else r[k] for r in nob], float)
        print(
            f'  AUC on Box-Edges-missing rows, {k}: {E.auc(v[yb == 1], v[yb == 0]):.3f} (missing = soft; with a reading: sharp {sum(r[k] is not None for r in nob if r["y"])}, soft {sum(r[k] is not None for r in nob if not r["y"])})'
        )


if __name__ == '__main__':
    main()
