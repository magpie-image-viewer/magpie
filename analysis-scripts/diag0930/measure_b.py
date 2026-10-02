"""THROWAWAY measurement script (diag0930): no-regression check of the No-Edge Rule on the human-rated study table.

Usage: python measure_b.py <merged_v2.csv copy>
The table is the flat-detail spike's copy of the study ratings (human labels B: 854 rated frames in 47 bursts;
column y = rated sharp). Each row is scored by merged.score on its first-pass features (fa_p, es, fa_tile75, fa_hf,
fa_ob, fa_sn, and the RAW pair from n_lum_r2post and n_lum_z2), as merged3 did (a missing feature takes the median),
and again with the No-Edge Rule (merged4: a row with no fa_tile75 gets no p, ranked below every frame with one).
Prints pooled AUC before and after with a burst bootstrap 95 % CI (2000 draws, seed 0), the paired difference, and
the rows the rule touches with their ratings. Fixes 1 and 3 act on the tracked subject box only, so they do not touch
these rows (they are AF-box rows)."""

import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import merged  # noqa: E402


def auc(s, y):
    """Mann-Whitney AUC of score s for boolean labels y (ties count half); nan when a class is empty"""
    s, y = np.asarray(s, float), np.asarray(y, bool)
    if y.all() or (~y).all():
        return float('nan')
    r = pd.Series(s).rank(method='average').to_numpy()
    n1, n0 = y.sum(), (~y).sum()
    return float((r[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


t = pd.read_csv(sys.argv[1])
recs = t.to_dict('records')
p0 = np.zeros(len(t))
noedge = np.zeros(len(t), bool)
for i, r in enumerate(recs):
    f = dict(r)
    f['lum_r2post'] = r.get('n_lum_r2post')
    z2 = r.get('n_lum_z2')
    f['lum_z2_log10'] = math.log10(max(float(z2), 0.3)) if z2 == z2 and z2 is not None else float('nan')
    p0[i] = merged.score(f)
    noedge[i] = merged.no_edge(f)
p1 = np.where(noedge, -1.0, p0)
y = t['y'].to_numpy().astype(int) == 1
grp = (t['dir'].astype(str) + '/' + t['burst'].astype(str)).to_numpy()
bursts = sorted(set(grp))
idx = {b: np.where(grp == b)[0] for b in bursts}
rng = np.random.default_rng(0)
a0, a1 = auc(p0, y), auc(p1, y)
d = []
b0 = []
b1 = []
for _ in range(2000):
    pick = rng.choice(len(bursts), len(bursts))
    ii = np.concatenate([idx[bursts[j]] for j in pick])
    x0, x1 = auc(p0[ii], y[ii]), auc(p1[ii], y[ii])
    if x0 == x0 and x1 == x1:
        b0.append(x0)
        b1.append(x1)
        d.append(x1 - x0)
q = lambda v: '%.3f-%.3f' % (np.percentile(v, 2.5), np.percentile(v, 97.5))
print('rows %d, rated sharp %d, bursts %d' % (len(t), y.sum(), len(bursts)))
print('pooled AUC before (merged3 form) %.4f  CI %s' % (a0, q(b0)))
print('pooled AUC after  (No-Edge Rule) %.4f  CI %s' % (a1, q(b1)))
print('paired difference %.4f  burst bootstrap 95%% CI %s' % (a1 - a0, q(d)))
print(
    'rows touched (no fa_tile75): %d, of them rated sharp %d, not sharp %d'
    % (noedge.sum(), (noedge & y).sum(), (noedge & ~y).sum())
)
for i in np.where(noedge)[0]:
    print('  %s %s grade=%s iso=%s before p=%.3f' % (t['dir'][i], t['file'][i], t['grade'][i], t['iso'][i], p0[i]))
