# THROWAWAY: summary of ps_eval.py output. Usage: ps_sum.py EV.pkl
import collections
import pickle
import sys

import numpy as np

res = pickle.load(open(sys.argv[1], 'rb'))
g = collections.defaultdict(list)
for r in res:
    cls = (r.get('subj') or {}).get('cls')
    g[cls].append(r)
for cls, rs in sorted(g.items(), key=lambda t: str(t[0])):
    n = len(rs)
    det, d_px, d_u, ms = 0, [], [], []
    for r in rs:
        p = r.get('pp')
        if not p:
            continue
        ms.append(p['ms'])
        e = p.get('eye')
        if not e:
            continue
        det += 1
        cx, cy, w, h = r['trk']
        d = float(np.hypot(e['pt'][0] - cx, e['pt'][1] - cy))
        d_px.append(d)
        d_u.append(d / max(1.0, (w + h) / 2))
    d_px, d_u = np.array(d_px), np.array(d_u)
    print(f'cls={cls} n={n} eye_found={det}', end=' ')
    if det:
        print(
            f'med_px={np.median(d_px):.1f} med_units={np.median(d_u):.2f} hit<0.5u={np.mean(d_u < 0.5):.2f} hit<1u={np.mean(d_u < 1):.2f} hit<2u={np.mean(d_u < 2):.2f}',
            end=' ',
        )
    print(f'ms_med={np.median(ms) if ms else 0:.1f}')
