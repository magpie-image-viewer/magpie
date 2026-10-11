# THROWAWAY research script (part-stage prototype): sweep of the bird eye detector settings of field/parts.py against the
# camera's Eye AF area. Usage: $PY analysis-scripts/partstage/ps_bird.py EV.pkl N
import pickle
import sys

import numpy as np

from field import cr3, parts, subject

res = [r for r in pickle.load(open(sys.argv[1], 'rb')) if (r.get('subj') or {}).get('cls') == 14][: int(sys.argv[2])]
data = []
for r in res:
    _, jpg = cr3.read_cr3(r['path'])
    s = subject.find_subject(jpg, r['box'], None, r['W'], r['H'])
    if s is not None and s['cls'] == 14:
        data.append((r, jpg, s))
print('frames', len(data))
for use_mask in (False,):
    for long_ in (192, 256, 320, 384):
        for rr in ((3, 10), (4, 16), (5, 20), (6, 24)):
            parts.BIRD_LONG, parts.BIRD_R = long_, rr
            d = []
            sc = []
            for r, jpg, s in data:
                p = parts.run(jpg, r['W'], r['H'], s['box'], 14, s['mask'] if use_mask else None, r['box'])
                e = p and p.get('eye')
                cx, cy, w, h = r['trk']
                sc.append(e['conf'] if e else 0)
                d.append(np.hypot(e['pt'][0] - cx, e['pt'][1] - cy) / max(1, (w + h) / 2) if e else 99)
            d = np.array(d)
            print(
                f'mask={use_mask} long={long_} r={rr} found={np.mean(d < 90):.2f} med={np.median(d):.2f} <0.5u={np.mean(d < 0.5):.2f} <1u={np.mean(d < 1):.2f} <2u={np.mean(d < 2):.2f}',
                flush=True,
            )
            if (long_, rr) == (384, (5, 20)):
                sc = np.array(sc)
                for q in (0.0, 0.25, 0.5, 0.75):
                    t = np.quantile(sc, q)
                    k = sc >= t
                    print('   score>=%.3g keep=%.2f hit<1u=%.2f' % (t, k.mean(), np.mean(d[k] < 1)))
