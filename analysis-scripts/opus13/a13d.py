"""batch13 robustness: +2 vs -2 lag metrics without the two block-1 dart outliers and without darts.
usage: python3 a13d.py"""

import pickle, numpy as np
from lib import *

X, S = pickle.load(open('xs13.pkl', 'rb'))
X = [d for d in X if d['b'] == 'batch13']
out_files = {'R52_3978.CR3', 'R52_4495.CR3'}


def fid(d):  # first flight file of the takeoff is not file0 (file0 = first still incl. perched); match by takeoff id
    return d['tk']


ids = {}
rows = load(['batch13'])
tk = group(rows)
for k, seq in tk.items():
    fs = {r['file'] for r in seq}
    if fs & out_files:
        ids[k[1]] = sorted(fs & out_files)
print('outlier takeoffs:', ids)
for lab, L in (
    ('all', X),
    ('minus 2 outlier darts', [d for d in X if d['tk'] not in ids]),
    ('no darts', [d for d in X if d['sc'] != 14]),
):
    A = [d for d in L if d['ad'] == -2]
    B = [d for d in L if d['ad'] == 2]
    line = f'{lab:24s}'
    for k in ('dlag_v2', 'dlag_v3', 'tau_h', 'tau_b', 'abserr', 'if15'):
        e, lo, hi, na, nb = strat_diff(A, B, k, lambda d: d['sc'], 2000)
        p = strat_perm(A, B, k, lambda d: d['sc'], 2000)
        line += f' | {k} {e:+.2f} [{lo:+.2f},{hi:+.2f}] p={p:.2f}'
    print(line)
