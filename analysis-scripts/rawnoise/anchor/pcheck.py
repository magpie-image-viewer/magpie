# THROWAWAY: reproduces eagle's item-3 numbers (notes/eagle/2026-10-07-r5m2-constants.md): in-sample AUC of p_sharp with
# the ISO term (fa4d coefficients) against the fa_sn term (fa4e), median/q95 |dp|, frames crossing p = 0.5. The labels are the
# human grades of the study table (column y: 1 sharp, 0 not). Usage: pcheck.py <merged_v2.csv>
import csv, os, sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
from field import focus_abs as fa


def auc(s, y):
    s, y = np.asarray(s), np.asarray(y)
    order = np.argsort(s, kind='mergesort')
    r = np.empty(len(s))
    r[order] = np.arange(1, len(s) + 1)
    for v in np.unique(s):  # ties: mean rank
        m = s == v
        if m.sum() > 1:
            r[m] = r[m].mean()
    n1, n0 = y.sum(), len(y) - y.sum()
    return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


rows = list(csv.DictReader(open(sys.argv[1])))
f = lambda r, k: float(r[k]) if r[k] not in ('', 'nan') else float('nan')
T = np.array([[f(r, k) for k in ('fa_tile75', 'fa_hf', 'iso', 'fa_sn', 'y')] for r in rows])
ok = np.isfinite(T).all(axis=1)
t75, hf, iso, sn, y = T[ok].T
print('rows', len(rows), 'with all five columns', int(ok.sum()), 'sharp share %.3f' % y.mean())
p_old = 1 / (1 + np.exp(-(-6.2068 + 19.9578 * t75 + 0.6478 * hf + 0.2835 * np.log2(iso / 1600))))
p_new = np.array([fa.p_sharp(a, b, c) for a, b, c in zip(t75, hf, sn)])
d = np.abs(p_new - p_old)
print('AUC ISO form %.4f, fa_sn form %.4f' % (auc(p_old, y), auc(p_new, y)))
print('median |dp| %.3f, q95 %.3f, max %.3f' % (np.median(d), np.quantile(d, 0.95), d.max()))
print('frames crossing p = 0.5:', int(((p_old >= 0.5) != (p_new >= 0.5)).sum()), 'of', len(y))
for lo, hi in ((0, 2), (2, 3), (3, 99)):
    m = (sn >= lo) & (sn < hi)
    print('  fa_sn %g-%g: n %d, crossings %d' % (lo, hi, m.sum(), ((p_old[m] >= 0.5) != (p_new[m] >= 0.5)).sum()))
