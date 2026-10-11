# THROWAWAY (merged10-fix, 2026-10-11). Not runtime. numpy only. HUMAN grades (the 854 set).
"""q1: level cuts for merged10. Cuts by the shipped procedure (levels/levmodels.fit_cuts, objective ba) on the out-of-fold
logits of p1_fit.npz (merged10 = RN_PDM; merged9n = SHIP). Per score and cut set: balanced accuracy of the 4 x 4, exact
4-class, 3-class M1, level shares, sharp-level purity / reach, level agreement with merged9n; 4 x 4 confusion.
Cut sets: shipped (0.78 / 0.31 / 0.14), refit on all OOF scores (in-sample, like the merged8 refit), refit leave one burst out.
Paired bootstrap over bursts (1000, seed 20261006).  Usage: q1_cuts.py  Output: stdout"""

import os
import numpy as np
import levmodels as LM
import m1_models as M1
import v3lib as L

OUT = os.environ['FUSCAL_OUT']
S, X, _ = M1.load()
Z = np.load(os.path.join(OUT, 'p1_fit.npz'))
gi, grp = S['ord'], S['grp']
SH = tuple(LM.logit_of(np.array((0.78, 0.31, 0.14)))[::-1])
RS = L.resamples(grp, 1000)


def metrics(lv, idx=None):
    g = gi if idx is None else gi[idx]
    l = lv if idx is None else lv[idx]
    ok = g >= 0
    rec = [(l[ok & (g == k)] == k).mean() for k in range(4) if (ok & (g == k)).any()]
    ba = float(np.mean(rec))
    ex = float((l[ok] == g[ok]).mean())
    m1 = lambda a: np.where(a == 3, 3, np.where(a == 0, 0, 1))
    g1 = np.where(g == 3, 3, np.where(g == 2, 1, 0))  # grades: sharp / slight / soft+verysoft
    l1 = np.where(l == 3, 3, np.where(l == 0, 0, 1))
    l1 = np.where(l1 == 3, 3, np.where(l1 == 1, 1, 0))
    m = float((l1[ok] == g1[ok]).mean())
    return ba, ex, m


def row(name, lv, ref):
    ba, ex, m1 = metrics(lv)
    d = []
    for idx in RS:
        d.append(metrics(lv, idx)[0] - metrics(ref, idx)[0])
    lo, hi = L.pct(np.array(d))
    sh = [(lv == k).mean() for k in (0, 1, 2, 3)]
    ok = gi >= 0
    pur = (gi[ok & (lv == 3)] == 3).mean()
    reach = (lv[ok & (gi == 3)] == 3).mean()
    print(
        f'  {name:34s} BA {ba:.3f}  exact {ex:.3f}  M1 {m1:.3f}  shares soft/unsure/likely/sharp {sh[0]:.2f}/{sh[1]:.2f}/{sh[2]:.2f}/{sh[3]:.2f}  '
        f'sharp purity {pur:.3f} reach {reach:.3f}  BA vs merged9n+shipped {ba - metrics(ref)[0]:+.3f} [{lo:+.3f}, {hi:+.3f}]'
    )


ref = LM.apply_cuts(Z['SHIP'], SH)
print(
    'grade shares (human, 835 graded): verysoft/soft/slight/sharp',
    *['%.3f' % (gi[gi >= 0] == k).mean() for k in range(4)],
)
for name, key in (('merged9n', 'SHIP'), ('merged10', 'RN_PDM')):
    z = Z[key]
    print(f'\n{name}')
    cf = LM.fit_cuts(z, gi, 'ba')
    cuts_p = [1 / (1 + np.exp(-t)) for t in cf[::-1]]
    row('shipped cuts 0.78/0.31/0.14', LM.apply_cuts(z, SH), ref)
    row('refit all %.3f/%.3f/%.3f (in-sample)' % tuple(cuts_p), LM.apply_cuts(z, cf), ref)
    lvb, _ = LM.cand_B(z, gi, grp, 'ba')
    row('refit LOBO', lvb, ref)
    lv = LM.apply_cuts(z, SH)
    print('  4x4 shipped cuts (rows level sharp/likely/unsure/soft, cols grade sharp/slight/soft/verysoft)')
    for lk in (3, 2, 1, 0):
        print('   ', [int(((lv == lk) & (gi == gk)).sum()) for gk in (3, 2, 1, 0)])
    lv = LM.apply_cuts(z, cf)
    print('  4x4 refit-all cuts')
    for lk in (3, 2, 1, 0):
        print('   ', [int(((lv == lk) & (gi == gk)).sum()) for gk in (3, 2, 1, 0)])
a = LM.apply_cuts(Z['RN_PDM'], SH)
print(
    '\nlevel agreement merged10(shipped cuts) vs merged9n(shipped cuts) on the 835:',
    float((a == ref).mean()),
    'below:',
    float((a < ref).mean()),
    'above:',
    float((a > ref).mean()),
)
