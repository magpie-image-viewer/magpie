"""The analyst's 9 'demonstrable strip artefacts' (EXIF bracket FLAT although a reversal was predicted): what does the
float tag do? Float over stills i0+2 .. i1+3 (lag 2-3), alternations >= 3 mm, range; strip over i0..i1."""

import sys

sys.path.insert(0, '.')
from vlib import *

S = pd.read_pickle('S_tag.pkl')
ART = [
    ('batch12', 'R52_2120.CR3', 'R52_2123.CR3'),
    ('batch12', 'R52_2941.CR3', 'R52_2944.CR3'),
    ('batch12', 'R52_3053.CR3', 'R52_3056.CR3'),
    ('batch14', 'R52_2666.CR3', 'R52_2669.CR3'),
    ('batch14', 'R52_2828.CR3', 'R52_2831.CR3'),
    ('batch14', 'R52_9810.CR3', 'R52_9814.CR3'),
    ('batch14', 'R52_2202.CR3', 'R52_2204.CR3'),
    ('batch14', 'R52_3129.CR3', 'R52_3131.CR3'),
    ('batch14', 'R52_3307.CR3', 'R52_3310.CR3'),
    ('batch11', 'R52_7181.CR3', 'R52_7186.CR3'),
]


def nalt(y, thr=3.0):
    d = np.diff(y)
    d = d[np.isfinite(d)]
    return sum((d[i] * d[i + 1] < 0) and abs(d[i]) >= thr and abs(d[i + 1]) >= thr for i in range(len(d) - 1))


for b, f0, f1 in ART:
    g = S[S.batch == b]
    tk = g[g.file == f0].tk.iloc[0]
    h = g[g.tk == tk].reset_index(drop=True)
    i0 = h.index[h.file == f0][0]
    i1 = h.index[h.file == f1][0]
    z = h.zf.values[i0 : i1 + 1]
    y = h.fdf.values[i0 + 2 : i1 + 4]
    print(
        f'{b} {f0}-{f1}: strip {np.round(z).astype("float").tolist()} | float(lag 2..3) {np.round(y, 1).tolist()} | float alternations {nalt(y)}, range {np.nanmax(y) - np.nanmin(y):.1f} mm; strip range {np.nanmax(z) - np.nanmin(z):.0f}'
    )
