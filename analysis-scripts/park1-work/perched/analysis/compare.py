"""Perched baseline §6.7: comparisons C2-C5 with Holm, rater-stratified and rater-centred variants, E2 by clutter.
Usage: python3 compare.py > compare.txt
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys
import numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.RAWS}/park1-work/perched/analysis')
import common as C
import ctests as T

pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 40)
L, kb = C.load()
b = T.centre(C.burst_p(L[L.e1], kb))
print(f'E1-main per-burst shares: {len(b)} bursts, {b.run.nunique()} runs (FIELD-PARK1-PERCHED.md §1.5 C2-C5)\n')
R = T.tests(b, full=True)
print('\n' + '=' * 100)
print('Rater variants of the four main tests')
print('=' * 100)
mu = b[b.cal == 0].groupby('lrater').p.mean()
print('rater means over own non-calibration bursts:', mu.round(3).to_dict())
Rc = T.tests(b, col='pc')
print(f'{"test":6s} {"declared p":>11s} {"rater-strat p":>14s} {"centred est":>12s} {"centred p":>10s}')
for k in ('C2', 'C3', 'C4', 'C5'):
    e = Rc[k]['est'] if k != 'C5' else Rc[k]['run_diff']
    print(f'{k:6s} {R[k]["p"]:11.4f} {R[k]["p_rater"]:14.4f} {e:+12.3f} {Rc[k]["p"]:10.4f}')
print(
    '(C5 rater-stratified = burst-level permutation within list rater, plain difference; the run-level test has no'
    ' rater stratum)'
)

print('\n' + '=' * 100)
print('E2 by clutter level (E1-main images; descriptive, §1.5 C3)')
print('=' * 100)
S = C.image_s(L[L.e1]).merge(kb[['id', 'clutter']], on='id', suffixes=('_x', ''))
for lev in ['clear', 'some', 'dense']:
    s = S[S.clutter == lev]
    num, den, _ = C.pooled_by_burst(s, 'cs')
    g = s.groupby('B').agg(cs=('cs', 'sum'), soft=('soft', 'sum'))
    print(
        f'  {lev:6s}: images {len(s):4d} bursts {s.B.nunique():3d}  sharp {s.s.mean():.3f}  soft&clutter-sharp '
        f'{s.cs.mean():.3f} {C.ci0(C.boot_ratio(num, den))}  clutter-sharp among soft {s.cs.sum() / s.soft.sum():.3f} '
        f'{C.ci0(C.boot_ratio(g.cs.values, g.soft.values))}'
    )
bc = C.burst_p(L[L.e1], kb, val='cs')
r, p = T.fast_spearman_perm(bc.clut, bc.p, seed=71)
print(f'  per-burst soft&clutter-sharp share vs clutter rank: Spearman {r:+.3f}, permutation p {p:.4f} (descriptive)')
