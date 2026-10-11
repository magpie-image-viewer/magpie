# THROWAWAY (merged10-fix, 2026-10-11). Not runtime. HUMAN grades. q7: the pairwise burst-ranker (qlib.lobo_pair) against merged9n / merged10,
# on the OOF logits saved by q4_variants.py (q4_a.npz) plus the burst-gain RAW box variants (rb_prunedgain.csv, rb_fullgain.csv) if present.
import os, sys
import numpy as np
import qlib as Q
import p1_fit as P1

d = Q.data()
S, Xp, sgp = d['S'], d['Xp'], d['sgp']
M0 = dict(np.load(Q.OUT + '/q4_a.npz'))
M = {k: M0[k] for k in ('merged9n', 'm10', 'a_full', 'c_both', 'b_rx')}
an = M['m10']
M['pair_z'] = Q.lobo_pair(S, Xp, sgp, 'z', anchor=an)
M['pair_z_frozen'] = Q.lobo_pair(S, Xp, sgp, 'z', anchor=an, frozen=True)
M['pair_full'] = Q.lobo_pair(S, Xp, sgp, 'full', anchor=an)
if 'Xf' in d:
    M['pair_z_fullbox'] = Q.lobo_pair(S, d['Xf'], d['sgf'], 'z', anchor=M['a_full'])
for nm, fn in (('prunedgain', 'rb_prunedgain.csv'), ('fullgain', 'rb_fullgain.csv')):
    if os.path.exists(os.path.join(Q.OUT, fn)):
        rows = Q.load_rows(fn)
        fap, t75, sg = P1.corrected(S['D'], rows, 1.0)
        X2 = d['Xj'].copy()
        X2[:, 0], X2[:, 1] = fap, t75
        sg = np.where(np.isfinite(sg), sg, np.nanmedian(sg))
        M['m10_' + nm] = Q.lobo(S, X2, sg)
        M['pair_z_' + nm] = Q.lobo_pair(S, X2, sg, 'z', anchor=M['m10_' + nm])
np.savez(Q.OUT + '/q7.npz', **M)
res = Q.evaluate(M, S, ['merged9n'])
Q.show(res, ['merged9n', 'm10'], 'pairwise burst-ranker and burst-gain box variants')
