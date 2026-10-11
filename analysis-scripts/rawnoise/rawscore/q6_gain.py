# THROWAWAY (merged10-fix, 2026-10-11). Not runtime. RAW box features with a burst-constant tone gain: the Scoring Tone gain
# (TONE_MID / median of the window luma) is taken from the burst median of the per-frame window medians, so a frame's tone does not
# follow its own box content. Usage: q6_gain.py pruned|full  -> $FUSCAL_OUT/rb_<mode>gain.csv
import csv, os, sys
import numpy as np
import common as C
import v3lib as L
from field import cppbox, rawcrop, rawgate

mode = sys.argv[1]
pm = 15 | rawcrop.PRUNE_HF if mode == 'pruned' else 15
S = C.load_set()
mv = {r['path']: r for r in csv.DictReader(open(os.path.join(L.RN, 'merged854', 'merged_v2.csv')))}
have = {r['path'] for r in csv.DictReader(open(os.path.join(os.environ['FUSCAL_OUT'], 'rb_feat.csv')))}
cppbox.load()
keys = rawgate.RB_KEYS
Y = {}
for i, p in enumerate(S['path']):
    if p not in have:
        continue
    r = mv[p]
    box = tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))
    inf = rawcrop.info(p, measure=True)
    cw, ch = inf['crop'][2], inf['crop'][3]
    reg = rawgate.box_region(box, cw, ch)
    if reg is None:
        continue
    Rd, ib, bx = reg
    y = rawcrop.luma(p, Rd, plane_mask=pm, black=inf['black'])
    Y[p] = (i, y, bx, float(np.median(y)))
grp = S['grp']
bm = {}
for g in np.unique(grp):
    ms = [v[3] for p, v in Y.items() if grp[v[0]] == g]
    if ms:
        bm[g] = float(np.median(ms))
fh = open(os.path.join(os.environ['FUSCAL_OUT'], f'rb_{mode}gain.csv'), 'w', newline='')
wr = csv.writer(fh)
wr.writerow(['path', 'rc', 'ms'] + list(keys))
for p, (i, y, bx, m) in Y.items():
    v = np.clip(y * (rawcrop.TONE_MID / max(bm[grp[i]], 1e-6)), 0.0, 1.0)
    v = np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.power(v, 1 / 2.4) - 0.055)
    img = np.clip(np.rint(255 * v), 0, 255).astype(np.uint8)
    rc, f = cppbox.measure_u8(img, bx, float(S['iso'][i]))
    out = {f'rb_{k}': float('nan') for k in keys}
    if rc == 0:
        dd = f.as_dict()
        out.update({f'rb_{k}': rawgate._f(dd.get(k)) for k in keys})
    wr.writerow([p, float(rc), '0'] + [out['rb_' + k] for k in keys])
print('done', mode, len(Y))
