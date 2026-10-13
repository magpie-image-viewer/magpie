# PROTOTYPE, not runtime code.
# R2 (eagle 2026-10-14): (1) a noise check made for drift, (2) class counts and the departure detector with items left
# out (for example the semi-unreliable item 2). Input: frames.csv and bursts.csv of 2026-10-13-r2-pulse.py (Pair Rating
# picks, HUMAN).
#
# Drift check, per classified item (fitted, non-motion frames, time order; u = log2 D, se = within-burst se_rel):
#   1. weighted line u = a + b t (weights 1 / se^2); departures = frames above the line by more than
#      max(step, z se) (the same rule as the classifier);
#   2. refit the line without the departed frames (needs >= 4 frames left): change C = b (t_max - t_min), log2;
#      overdispersion s2 = max(1, chi2 / (n - 2)) of the residuals around this line;
#   3. null: no drift, u_sim = c + N(0, se^2 s2) on the same frames and times (s2 keeps scatter the se does not explain,
#      so the check is conservative); p = P(|C_sim| >= |C_obs|) over 4000 draws.
#   Drift is confirmed when p < 0.05 and |C| >= 2 step (0.28 log2).
# Usage: $MAGPIE_PY notes/eagle/proto/2026-10-14-r2-drift-null.py <r2-pulse out dir> [--drop 2,27]
import csv
import importlib.util
import os
import sys
from collections import Counter, defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('r2', os.path.join(HERE, '2026-10-13-r2-pulse.py'))
r2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r2)
STEP, Z = 0.14, 1.645


def wline(t, u, w):
    A = np.stack([np.ones_like(t), t - t.mean()], 1)
    M = A.T @ (A * w[:, None])
    c = np.linalg.solve(M, A.T @ (w * u))
    return c, A


def drift_check(t, u, se, rng, nsim=4000):
    w = 1 / np.maximum(se, 0.05) ** 2
    c, A = wline(t, u, w)
    d = u - A @ c
    keep = ~((d > STEP) & (d > Z * se))
    if keep.sum() < 4:
        return None
    t, u, se, w = t[keep], u[keep], se[keep], w[keep]
    c, A = wline(t, u, w)
    span = t.max() - t.min()
    C = c[1] * span
    s2 = max(1.0, float(np.sum(w * (u - A @ c) ** 2) / (len(u) - 2)))
    sims = np.empty(nsim)
    for k in range(nsim):
        us = rng.normal(0, se * np.sqrt(s2))
        cs, _ = wline(t, us, w)
        sims[k] = cs[1] * span
    p = float(np.mean(np.abs(sims) >= abs(C)))
    return dict(C=C, s2=s2, p=p, n=int(keep.sum()), confirmed=p < 0.05 and abs(C) >= 2 * STEP)


def main():
    out = sys.argv[1]
    drop = set()
    if '--drop' in sys.argv:
        drop = {int(x) for x in sys.argv[sys.argv.index('--drop') + 1].split(',')}
    F = [r for r in csv.DictReader(open(os.path.join(out, 'frames.csv')))]
    B = {int(r['item']): r for r in csv.DictReader(open(os.path.join(out, 'bursts.csv')))}
    cls_items = [k for k, r in B.items() if r['status'] == 'ok' and r['cls_confirmed'] not in ('-', '')]
    seq = defaultdict(list)
    for r in F:
        if r['status'] == 'ok' and r['fitted'] == '1' and r['motion'] == '0' and r['dep'] not in ('', 'nan'):
            seq[int(r['item'])].append((float(r['t']), float(r['u']), float(r['se_rel'])))
    rng = np.random.default_rng(7)
    print('== drift check (refit without departures, conservative null)')
    final = {}
    for k in sorted(cls_items):
        v = sorted(seq[k])
        t, u, se = (np.array(x) for x in zip(*v))
        dc = drift_check(t, u, se, rng)
        c0 = B[k]['cls_confirmed']
        lab = c0
        if dc and dc['confirmed']:
            # a confirmed drift: keep its pulses only when the pulse null passed too
            lab = (
                'drift+pulse'
                if c0 in ('drift+pulse', 'pulse', 'pulse-large')
                else ('drift' if c0 in ('stable', 'stable (not above null)', 'drift') else c0)
            )
        elif c0 == 'drift':
            lab = 'stable (drift not above null)'
        final[k] = lab
        if dc and (dc['confirmed'] or 'drift' in B[k]['cls_sig'] or 'drift' in c0):
            print(
                f"   #{k:2d} {B[k]['id']:20s} rule {B[k]['cls_sig']:12s} before {c0:24s} C {dc['C']:+.2f} log2"
                f" s2 {dc['s2']:.2f} p {dc['p']:.4f} n {dc['n']} -> {lab}"
            )
    for label, excl in (('all', set()), ('without ' + ','.join(map(str, sorted(drop))), drop)):
        if label != 'all' and not drop:
            continue
        sel = [k for k in cls_items if k not in excl]
        cnt = Counter(final[k] for k in sel)
        ns = sum(1 for k in sel if not final[k].startswith('stable'))
        print(f'\n== counts after the drift check, {label}: n {len(sel)}, non-stable {ns}: {dict(cnt)}')
        R = [
            r for r in F if int(r['item']) in sel and r['fitted'] == '1' and r['motion'] == '0' and r['status'] == 'ok'
        ]
        y = np.array([int(r['flag_sig']) for r in R])
        g = np.array([int(r['item']) for r in R])
        x = np.array([float(r['es_dev']) if r['es_dev'] not in ('', 'nan') else np.nan for r in R])
        m = np.isfinite(x)
        a0, lo, hi = r2.burst_boot_auc(x[m], y[m], g[m])
        pr = r2.lobo_logistic(x[m][:, None], y[m], g[m])
        mm = np.isfinite(pr)
        b0, blo, bhi = r2.burst_boot_auc(pr[mm], y[m][mm], g[m][mm])
        print(
            f'   detector ({label}): frames {int(m.sum())}, positives {int(y[m].sum())}; es_dev AUC {a0:.3f}'
            f' [{lo:.3f}, {hi:.3f}]; LOBO logistic {b0:.3f} [{blo:.3f}, {bhi:.3f}]'
        )


if __name__ == '__main__':
    main()
