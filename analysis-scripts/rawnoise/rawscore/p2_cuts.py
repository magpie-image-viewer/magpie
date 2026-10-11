# THROWAWAY (raw-scoring, 2026-10-11). Not runtime. Level cuts: shipped cuts vs cuts refitted by the shipped procedure
# (levels/levmodels.fit_cuts, objective ba, leave one burst out) on the out-of-fold logits of p1_fit.py (HUMAN grades of the 854 set).
import os
import numpy as np
import common as C
import levmodels as LM
import m1_models as M1
import v3lib as L

OUT = os.environ['FUSCAL_OUT']
S, X, _ = M1.load()
Z = np.load(os.path.join(OUT, 'p1_fit.npz'))
gi, grp = S['ord'], S['grp']
RS = L.resamples(grp, 1000)
for name in ('M9', 'RN_PDM', 'SHIP'):
    z = Z[name]
    shipped = tuple(LM.logit_of(np.array((0.78, 0.31, 0.14)))[::-1])
    lv0 = LM.apply_cuts(z, shipped)
    lvb, _ = LM.cand_B(z, gi, grp, 'ba')
    ok = gi >= 0
    ba = lambda lv, idx=None: np.mean([(lv[ok & (gi == k)] == k).mean() for k in range(4)])
    # paired bootstrap of the BA difference (refit minus shipped)
    d = []
    for idx in RS:
        a, b, g = lv0[idx], lvb[idx], gi[idx]
        m = g >= 0
        ra = np.mean([(a[m & (g == k)] == k).mean() for k in range(4) if (m & (g == k)).any()])
        rb = np.mean([(b[m & (g == k)] == k).mean() for k in range(4) if (m & (g == k)).any()])
        d.append(rb - ra)
    lo, hi = L.pct(np.array(d))
    cf = LM.fit_cuts(z, gi, 'ba')
    print(
        f'{name:7s} BA shipped cuts {ba(lv0):.3f}  LOBO-refit cuts {ba(lvb):.3f}  diff {ba(lvb) - ba(lv0):+.3f} [{lo:+.3f}, {hi:+.3f}]; cuts fitted on all OOF scores (p): '
        + ' '.join('%.3f' % (1 / (1 + np.exp(-t))) for t in cf[::-1])
    )
