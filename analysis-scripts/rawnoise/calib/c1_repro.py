# THROWAWAY spike code (Fusion calibration, 2026-10-10). Not runtime. numpy only.
"""Step 1: why M0r (refit by build_rater7.fit_models) differs from the shipped merged8 MAIN weights."""

import numpy as np
import common as C
import dlib as DL
import t4_fusion as T4
from field import merged

S = C.load_set()
n, iso, sn, y = S['n'], S['iso'], S['sn'], S['y_a']
none = np.zeros((n, 0))
fr = iso >= 1600
f = T4.fit_fus(S['Xn'], none, sn, iso, y, fr)
M = merged.MAIN
print(
    'rows',
    n,
    'fit rows',
    int(fr.sum()),
    'nr (no chain) in fit',
    int((S['nr'] & fr).sum()),
    'main rows',
    int((fr & ~S['nr']).sum()),
)
print('M0r  bias %.4f wN %.4f s0 %.4f lo %.4f hi %.4f' % (f.w[0], f.w[9], f.s0, f.lo, f.hi))
print('MAIN bias %.4f wN %.4f s0 %.4f lo %.4f hi %.4f' % (M['bias'], M['w_noise'], M['s0'], M['lo'], M['hi']))
for i, t in enumerate(M['terms']):
    print(
        t[0],
        'M0r',
        '%.4f %.4f %.4f %.4f %.4f' % (f.w[1 + i], f.w[5 + i], f.med[i], f.mu[i], f.sd[i]),
        'MAIN %.4f %.4f %.4f %.4f %.4f' % t[1:],
    )
# fit on the main-model rows only (nr dropped)
tr2 = fr & ~S['nr']
f2 = T4.fit_fus(S['Xn'], none, sn, iso, y, tr2)
print('M0r no-nr rows bias %.4f wN %.4f s0 %.4f lo %.4f hi %.4f' % (f2.w[0], f2.w[9], f2.s0, f2.lo, f2.hi))
for i, t in enumerate(M['terms']):
    print(t[0], 'norows', '%.4f %.4f %.4f %.4f %.4f' % (f2.w[1 + i], f2.w[5 + i], f2.med[i], f2.mu[i], f2.sd[i]))
# scores of the shipped MAIN on the same Xn
pm = DL.sigmoid(DL.fusion_logit(S['Xn'][:, 0], S['Xn'][:, 1], S['Xn'][:, 2], S['Xn'][:, 3], sn))
for nm, ff in (('M0r', f), ('norows', f2)):
    p = DL.sigmoid(ff.logit(S['Xn'], sn))
    for lo, hi in ((1600, 5000), (6400, 20000)):
        m = (iso >= lo) & (iso <= hi) & ~S['nr']
        print(
            nm,
            'ISO',
            lo,
            hi,
            'n',
            int(m.sum()),
            'mean p MAIN %.3f refit %.3f obs sharp %.3f' % (pm[m].mean(), p[m].mean(), y[m].mean()),
        )
# --- build_rater7.fit_models overrides Xn with the STORED columns of the study table
Dd = S['D']
Xs = np.stack([Dd['fa_p'], Dd['fa_tile75'], Dd['lum_r2post'], Dd['lum_z2_log10']], 1)
print('\nstored vs corrected inputs (medians, ISO>=1600 rows): ')
for j, nm in enumerate(['fa_p', 'fa_tile75', 'lum_r2post', 'lum_z2_log10']):
    d = Xs[fr, j] - S['Xn'][fr, j]
    print(
        nm,
        'stored med %.4f corrected med %.4f  diff med %.4f p5 %.4f p95 %.4f'
        % (
            np.nanmedian(Xs[fr, j]),
            np.nanmedian(S['Xn'][fr, j]),
            np.nanmedian(d),
            np.nanpercentile(d, 5),
            np.nanpercentile(d, 95),
        ),
    )
fs = T4.fit_fus(Xs, none, sn, iso, y, fr)
print('M0r(stored) bias %.4f wN %.4f' % (fs.w[0], fs.w[9]))
for i, t in enumerate(M['terms']):
    print(t[0], 'M0r(stored)', '%.4f %.4f %.4f %.4f %.4f' % (fs.w[1 + i], fs.w[5 + i], fs.med[i], fs.mu[i], fs.sd[i]))
pS = DL.sigmoid(fs.logit(S['Xn'], sn))  # stored-fit weights on corrected inputs (what round 7 did)
pSS = DL.sigmoid(fs.logit(Xs, sn))  # stored-fit weights on stored inputs (self-consistent)
pC = DL.sigmoid(f.logit(S['Xn'], sn))
pSh = DL.sigmoid(DL.fusion_logit(Xs[:, 0], Xs[:, 1], Xs[:, 2], Xs[:, 3], sn))  # shipped weights on stored inputs
for lo, hi in ((1600, 5000), (6400, 20000)):
    m = (iso >= lo) & (iso <= hi) & ~S['nr']
    print(
        'ISO',
        lo,
        hi,
        'n',
        int(m.sum()),
        'mean p: merged8 on corrected %.3f | stored-fit on corrected (round 7 M0r) %.3f | stored-fit on stored %.3f | merged8 on stored %.3f | obs %.3f'
        % (pC[m].mean(), pS[m].mean(), pSS[m].mean(), pSh[m].mean(), y[m].mean()),
    )
