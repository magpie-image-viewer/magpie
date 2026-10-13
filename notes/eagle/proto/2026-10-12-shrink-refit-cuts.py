# PROTOTYPE, not runtime code. eagle, 2026-10-12. HUMAN grades (854 set). Level cuts on the LOBO logits of the shrink refit
# (z854.npz of 2026-10-12-shrink-refit-fit.py) by the shipped procedure (levels/levmodels.fit_cuts, objective ba): shipped
# cuts vs cuts refitted on all OOF scores, and the leave-one-burst-out cut refit (cand_B). Usage: py.sh this.py z854.npz
import sys
import numpy as np
import levmodels as LM
import m1_models as M1
import v3lib as L

S, X, _ = M1.load()
Z = np.load(sys.argv[1])
gi, grp, iso = S['ord'], S['grp'], S['iso']
RS = L.resamples(grp, 1000)
ok = gi >= 0
ship = tuple(LM.logit_of(np.array((0.10, 0.34, 0.67))))


def ba(lv, idx=None, mk=None):
    idx = np.arange(len(gi)) if idx is None else idx
    g, l = gi[idx], lv[idx]
    m = g >= 0
    if mk is not None:
        m = m & mk[idx]
    return np.mean([(l[m & (g == k)] == k).mean() for k in range(4) if (m & (g == k)).any()])


for name in ('old', 'new'):
    z = Z[name]
    lv0 = LM.apply_cuts(z, ship)
    lvb, _ = LM.cand_B(z, gi, grp, 'ba')
    cf = LM.fit_cuts(z, gi, 'ba')
    lvf = LM.apply_cuts(z, cf)
    print(
        f'{name}: BA shipped cuts {ba(lv0):.3f}; LOBO-refit cuts {ba(lvb):.3f}; all-OOF refit cuts {ba(lvf):.3f} at p '
        + ' / '.join('%.3f' % (1 / (1 + np.exp(-t))) for t in cf[::-1])
        + f'; exact shipped {(lv0[ok] == gi[ok]).mean():.3f}; sharp reach {(lv0[ok & (gi == 3)] == 3).mean():.3f} purity {(gi[ok & (lv0 == 3)] == 3).mean():.3f}'
    )
    for bn, f in L.BANDS:
        mk = f(iso)
        print(f'   {bn}: BA shipped cuts {ba(lv0, mk=mk):.3f}')
lo, ln = LM.apply_cuts(Z['old'], ship), LM.apply_cuts(Z['new'], ship)
d = np.array([ba(ln, i) - ba(lo, i) for i in RS])
print('BA new - old (shipped cuts, LOBO p): %+.3f [%+.3f, %+.3f]' % ((ba(ln) - ba(lo),) + tuple(L.pct(d))))
lo, ln = LM.apply_cuts(Z['ship'], ship), LM.apply_cuts(Z['new_ship'], ship)
d = np.array([ba(ln, i) - ba(lo, i) for i in RS])
print(
    'BA new_ship - ship (in-sample constants, shipped cuts): %+.3f [%+.3f, %+.3f]'
    % ((ba(ln) - ba(lo),) + tuple(L.pct(d)))
)
