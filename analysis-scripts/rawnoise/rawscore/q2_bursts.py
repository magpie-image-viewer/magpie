# THROWAWAY (merged10-fix, 2026-10-11). Not runtime. numpy only. HUMAN grades (the 854 set).
"""q2: per-burst within-burst pair accuracy (binary: sharp vs not sharp; ordinal ties 0.5) of merged10 (RN_PDM) and merged9n (SHIP),
sorted by pairs lost (merged10 minus merged9n). Prints burst id, folder, frames, ISO median, JPEG fa_sn median, RAW sigma median,
grade counts, pairs, accuracy both models, delta in pair counts.  Usage: q2_bursts.py"""

import os
import numpy as np
import m1_models as M1

OUT = os.environ['FUSCAL_OUT']
S, X, _ = M1.load()
Z = np.load(os.path.join(OUT, 'p1_fit.npz'))
grp, g, iso, sn, path = S['grp'], S['ord'], S['iso'], S['sn'], S['path']
sg = Z['sg']


def acc(s, gg):
    c = p = 0.0
    for i in range(len(gg)):
        for j in range(len(gg)):
            if gg[i] > gg[j]:
                p += 1
                c += 1.0 if s[i] > s[j] else 0.5 if s[i] == s[j] else 0.0
    return c, p


rows = []
for b in np.unique(grp):
    m = (grp == b) & (g >= 0)
    if m.sum() < 2:
        continue
    c1, p1 = acc(Z['RN_PDM'][m], g[m])
    c0, p0 = acc(Z['SHIP'][m], g[m])
    # binary
    gb = (g[m] == 3).astype(int)
    b1, q1 = acc(Z['RN_PDM'][m], gb)
    b0, q0 = acc(Z['SHIP'][m], gb)
    rows.append(
        (
            b1 - b0,
            b,
            m.sum(),
            np.median(iso[m]),
            np.median(sn[m]),
            np.nanmedian(sg[m]),
            np.bincount(g[m], minlength=4)[::-1],
            q1,
            b1,
            b0,
            c1 - c0,
            p1,
            os.path.basename(os.path.dirname(path[m][0])),
        )
    )
rows.sort(key=lambda r: r[0])
print(
    'binary pairs lost (merged10 - merged9n, negative = merged10 loses); columns: burst, n, ISO, fa_sn, rawsigma, grades sharp/slight/soft/vsoft, binary pairs, correct m10, correct m9n, ordinal delta'
)
for r in rows:
    print(
        f'{r[0]:+6.1f} burst {r[1]} n {r[2]:3d} iso {r[3]:6.0f} sn {r[4]:.2f} sig {r[5]:.2f} g {list(r[6])} bpairs {int(r[7])} m10 {r[8]:.1f} m9n {r[9]:.1f} ord {r[10]:+.1f}/{int(r[11])} {r[12]}'
    )
tot = np.array([[r[0], r[7]] for r in rows])
print('sum delta', tot[:, 0].sum(), 'of binary pairs', tot[:, 1].sum())
