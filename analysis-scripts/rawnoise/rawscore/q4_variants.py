# THROWAWAY (merged10-fix, 2026-10-11). Not runtime. numpy only. HUMAN grades (the 854 set, 835 rows, 47 bursts).
"""q4: within-burst ranking variants of the merged10 form, every one leave-one-burst-out, paired against merged9n (SHIP, the
shipped model of main 5ba7c78's predecessor) and against merged10. Variants:
  m10    merged10 (pruned RAW box, RAW sigma Ln)                       a_full  the box features of the FULL decode instead of the pruned
  c_test the merged10 logit scored with the burst-median RAW sigma (fit unchanged)    c_both  fit and scored with it
  b_all  + burst-centred copies of all five inputs      b_r2 / b_xe / b_rx  centred lum_r2post / x_E / both
  b_raw  centred lum_r2post, lum_z2_log10, x_E (the RAW inputs)     c_b  c_both + b_rx
Usage: q4_variants.py [tag]   Output: stdout, $FUSCAL_OUT/q4_<tag>.npz (OOF logits)"""

import sys
import numpy as np
import qlib as Q

tag = sys.argv[1] if len(sys.argv) > 1 else 'a'
d = Q.data()
S, Xp, sgp = d['S'], d['Xp'], d['sgp']
Z = np.load(Q.OUT + '/p1_fit.npz')
M = {'merged9n': Z['SHIP'], 'm10': Q.lobo(S, Xp, sgp)}
print('check: m10 refit equals p1_fit RN_PDM, max |diff|', float(np.abs(M['m10'] - Z['RN_PDM']).max()))
if 'Xf' in d:
    M['a_full'] = Q.lobo(S, d['Xf'], d['sgf'])
    M['a_full+pruned_sigma'] = Q.lobo(S, d['Xf'], sgp)
M['c_test'] = Q.lobo(S, Xp, sgp, frozen_test=True)
M['c_both'] = Q.lobo(S, Xp, sgp, frozen_test=True, frozen_train=True)
M['b_r2'] = Q.lobo(S, Xp, sgp, cent=[2])
M['b_xe'] = Q.lobo(S, Xp, sgp, cent=[4])
M['b_rx'] = Q.lobo(S, Xp, sgp, cent=[2, 4])
M['b_raw'] = Q.lobo(S, Xp, sgp, cent=[2, 3, 4])
M['b_all'] = Q.lobo(S, Xp, sgp, cent=[0, 1, 2, 3, 4])
M['c_b_rx'] = Q.lobo(S, Xp, sgp, cent=[2, 4], frozen_test=True, frozen_train=True)
M['c_b_all'] = Q.lobo(S, Xp, sgp, cent=[0, 1, 2, 3, 4], frozen_test=True, frozen_train=True)
np.savez(f'{Q.OUT}/q4_{tag}.npz', **M)
res = Q.evaluate(M, S, ['merged9n'])
Q.show(res, ['merged9n', 'm10'], 'all 835 rows, 47 bursts')
