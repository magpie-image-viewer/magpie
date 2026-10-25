#!/usr/bin/env python3
"""THROWAWAY (sparrow-housekeeping, 2026-10-25): how often is Empty Target L equal to U on stored card scores?

usage: python tg_lu_stats.py SCORES_DIR OUT_FILE
Reads SCORES_DIR/NNN.json frames[].pair (tg_l, tg_u, tg_state) and writes a text summary: share with L == U exactly, the
distribution of U - L and of U / L by tg_state, and by ISO band."""

import glob
import json
import sys

import numpy as np

rows = []
for p in sorted(glob.glob(sys.argv[1] + '/*.json')):
    d = json.load(open(p))
    for f in d['frames']:
        q = f.get('pair') or {}
        rows.append((d.get('iso'), q.get('tg_state') or '', q.get('tg_l'), q.get('tg_u')))
out = []
n = len(rows)


def fin(v):
    return v is not None and np.isfinite(v)


ok = [r for r in rows if fin(r[2]) and fin(r[3])]
out.append(f'frames {n}, with no L/U (NaN or missing) {n - len(ok)}')
L = np.array([r[2] for r in ok])
U = np.array([r[3] for r in ok])
# the stack-card scores do not store tg_state (pair has no such key): derive it with emptytarget.decide's rule, C_MIN = 0.010
st = np.where(L >= 0.010, '', np.where(U < 0.010, 'empty', 'noisy'))
iso = np.array([float(r[0] or 0) for r in ok])
D = U - L
out.append(
    f'with L,U {len(ok)}; L == U exactly {int((D == 0).sum())} ({100 * (D == 0).mean():.2f} %); U < L {int((D < 0).sum())}'
)
q = [0, 1, 5, 25, 50, 75, 95, 99, 100]


def dist(name, m):
    if m.sum() == 0:
        return
    rel = D[m] / np.maximum(L[m], 1e-12)
    out.append(
        f'{name}: n={int(m.sum())} U-L pct {q}: '
        + ' '.join(f'{v:.3g}' for v in np.percentile(D[m], q))
        + f' | (U-L)/L median {np.median(rel):.3g} max {np.max(rel):.3g} | L median {np.median(L[m]):.3g}'
    )
    out.append(
        f'  share U-L < 1e-3 abs: {np.mean(D[m] < 1e-3):.3f}; < 1 % of U: {np.mean(D[m] < 0.01 * U[m]):.3f}; L == 0: {int((L[m] == 0).sum())}'
    )


dist('all', np.ones(len(ok), bool))
for s in sorted(set(st)):
    dist(f'state={s!r}', st == s)
dist('ISO >= 800 (the table)', iso >= 800)
for lo, hi in ((0, 800), (800, 1600), (1600, 5000), (5000, 1e9)):
    dist(f'ISO [{lo},{hi})', (iso >= lo) & (iso < hi))
r = D[st == '']
out.append(
    'rated frames with U - L > 1e-4: %d; > 1e-3: %d; > 1e-2: %d'
    % ((r > 1e-4).sum(), (r > 1e-3).sum(), (r > 1e-2).sum())
)
open(sys.argv[2], 'w').write('\n'.join(out) + '\n')
print('\n'.join(out))
