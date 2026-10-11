# THROWAWAY (raw-scoring, 2026-10-11). Not runtime. Parity of rawgate.box_features (runtime code) with the spike's PDM rows of
# p1_feat.csv on every row of the 854 set; writes the runtime rows to $FUSCAL_OUT/rb_feat.csv. Usage: p0_parity.py
import csv, os
import numpy as np
import common as C
import v3lib as L
from field import cppbox, rawcrop, rawgate

S = C.load_set()
mv = {r['path']: r for r in csv.DictReader(open(os.path.join(L.RN, 'merged854', 'merged_v2.csv')))}
sp = {
    r['path']: r
    for r in csv.DictReader(open(os.path.join(os.environ['MAGPIE_SCRATCH'], 'rawfirst', 'p1_feat.csv')))
    if r['variant'] == 'PDM'
}
cppbox.load()
keys = rawgate.RB_KEYS
mx = {k: 0.0 for k in keys}
nbad = 0
fh = open(os.path.join(os.environ['FUSCAL_OUT'], 'rb_feat.csv'), 'w', newline='')
wr = csv.writer(fh)
wr.writerow(['path', 'rc', 'ms'] + list(keys))
for i, p in enumerate(S['path']):
    if p not in sp:
        continue
    r = mv[p]
    box = tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))
    inf = rawcrop.info(p, measure=True)
    out = rawgate.box_features(p, box, float(S['iso'][i]), inf)
    wr.writerow([p, out['rb_rc'], '%.1f' % out['rb_ms']] + [out['rb_' + k] for k in keys])
    for k in keys:
        a, b = out['rb_' + k], float(sp[p][k])
        if np.isnan(a) != np.isnan(b):
            nbad += 1
        elif not np.isnan(a):
            mx[k] = max(mx[k], abs(a - b))
print('rows', len(sp), 'nan-mismatch', nbad, 'max |diff|', mx)
