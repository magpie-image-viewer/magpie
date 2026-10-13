# PROTOTYPE, not runtime code.
# R2 (eagle 2026-10-14): does a 2-state hidden Markov model over a burst's cheap sharpness reading (es_dev) detect the
# departed frames better than es_dev frame by frame? Labels: flag_sig of 2026-10-13-r2-pulse.py (from the Pair Rating
# picks, HUMAN). Supervised: the emission (Gaussian es_dev per state) and the transition matrix are counted on the
# training bursts, leave-one-burst-out; the held-out burst gets the forward-backward posterior P(state = departed).
# Usage: $MAGPIE_PY notes/eagle/proto/2026-10-14-r2-hmm.py <r2-pulse out dir>/frames.csv [--no27]
import csv
import importlib.util
import os
import sys
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('r2', os.path.join(HERE, '2026-10-13-r2-pulse.py'))
r2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r2)


def load(path, no27):
    """per item: time-ordered (es_dev, label) of the fitted, non-motion frames of classified items"""
    seq = defaultdict(list)
    for r in csv.DictReader(open(path)):
        if r['status'] != 'ok' or r['fitted'] != '1' or r['motion'] == '1' or r['dep'] in ('', 'nan'):
            continue
        if no27 and r['item'] == '27':
            continue
        x = float(r['es_dev']) if r['es_dev'] not in ('', 'nan') else np.nan
        seq[int(r['item'])].append((float(r['t']), x, int(r['flag_sig'])))
    out = {}
    for k, v in seq.items():
        v.sort()
        x = np.array([a[1] for a in v])
        y = np.array([a[2] for a in v])
        m = np.isfinite(x)
        if m.sum() >= 3:
            out[k] = (x[m], y[m])
    return out


def train(bursts):
    """emission mean / sd per state, start and transition probabilities (add-one smoothing)"""
    xs = np.concatenate([b[0] for b in bursts])
    ys = np.concatenate([b[1] for b in bursts])
    mu = np.array([xs[ys == s].mean() for s in (0, 1)])
    sd = np.array([xs[ys == s].std() + 1e-3 for s in (0, 1)])
    T = np.ones((2, 2))
    st = np.ones(2)
    for x, y in bursts:
        st[y[0]] += 1
        for a, b in zip(y[:-1], y[1:]):
            T[a, b] += 1
    return mu, sd, st / st.sum(), T / T.sum(1, keepdims=True)


def posterior(x, mu, sd, pi, T):
    """forward-backward (scaled): P(state 1 | all frames of the burst)"""
    n = len(x)
    E = np.exp(-0.5 * ((x[:, None] - mu) / sd) ** 2) / sd
    a = np.zeros((n, 2))
    c = np.zeros(n)
    a[0] = pi * E[0]
    c[0] = a[0].sum()
    a[0] /= c[0]
    for i in range(1, n):
        a[i] = (a[i - 1] @ T) * E[i]
        c[i] = a[i].sum()
        a[i] /= c[i]
    b = np.ones((n, 2))
    for i in range(n - 2, -1, -1):
        b[i] = T @ (E[i + 1] * b[i + 1]) / c[i + 1]
    g = a * b
    return g[:, 1] / g.sum(1)


def main():
    no27 = '--no27' in sys.argv
    data = load(sys.argv[1], no27)
    keys = sorted(data)
    score_hmm, score_x, y_all, g_all = [], [], [], []
    for k in keys:
        mu, sd, pi, T = train([data[j] for j in keys if j != k])
        x, y = data[k]
        score_hmm.append(posterior(x, mu, sd, pi, T))
        score_x.append(x)
        y_all.append(y)
        g_all.append(np.full(len(y), k))
    sh, sx, y, g = (np.concatenate(v) for v in (score_hmm, score_x, y_all, g_all))
    runs = sum(len(r2.runs(list(data[k][1].astype(bool)))) for k in keys)
    print(
        f'items {len(keys)}, frames {len(y)}, positives {int(y.sum())}, departure runs {runs}'
        f' ({"without" if no27 else "with"} item 27)'
    )
    mu, sd, pi, T = train([data[j] for j in keys])
    print(
        f'all-data fit: emission mean {mu.round(3)}, sd {sd.round(3)}; P(stay off) {T[1, 1]:.2f}, P(go off) {T[0, 1]:.2f}'
    )
    for name, s in (('es_dev frame by frame', sx), ('HMM posterior (LOBO)', sh)):
        a0, lo, hi = r2.burst_boot_auc(s, y, g)
        print(f'   {name:24s} AUC {a0:.3f} [{lo:.3f}, {hi:.3f}]')
    # paired difference, burst bootstrap
    rng = np.random.default_rng(2)
    ug = np.unique(g)
    d = []
    for _ in range(2000):
        pick = rng.choice(ug, len(ug))
        m = np.concatenate([np.flatnonzero(g == k) for k in pick])
        if y[m].min() == y[m].max():
            continue
        d.append(r2.auc(sh[m][y[m] == 1], sh[m][y[m] == 0]) - r2.auc(sx[m][y[m] == 1], sx[m][y[m] == 0]))
    d0 = r2.auc(sh[y == 1], sh[y == 0]) - r2.auc(sx[y == 1], sx[y == 0])
    print(f'   paired HMM - es_dev: {d0:+.3f} [{np.percentile(d, 2.5):+.3f}, {np.percentile(d, 97.5):+.3f}]')


if __name__ == '__main__':
    main()
