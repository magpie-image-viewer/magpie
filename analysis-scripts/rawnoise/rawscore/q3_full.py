# THROWAWAY (merged10-fix, 2026-10-11). Not runtime. Box features of the FULL decode (no PRUNE_HF) for the 854 set rows, the
# runtime recipe otherwise (rawgate.box_features with rawcrop.box_grey on plane_mask 15). Writes $FUSCAL_OUT/rb_full.csv.
import csv, os
import numpy as np
import common as C
import v3lib as L
from field import cppbox, rawcrop, rawgate

S = C.load_set()
mv = {r['path']: r for r in csv.DictReader(open(os.path.join(L.RN, 'merged854', 'merged_v2.csv')))}
have = {r['path'] for r in csv.DictReader(open(os.path.join(os.environ['FUSCAL_OUT'], 'rb_feat.csv')))}


def box_grey_full(path, R, black=None):
    return rawcrop.tone_m(rawcrop.luma(path, R, plane_mask=15, black=black))


rawcrop.box_grey = box_grey_full
cppbox.load()
keys = rawgate.RB_KEYS
fh = open(os.path.join(os.environ['FUSCAL_OUT'], 'rb_full.csv'), 'w', newline='')
wr = csv.writer(fh)
wr.writerow(['path', 'rc', 'ms'] + list(keys))
for i, p in enumerate(S['path']):
    if p not in have:
        continue
    r = mv[p]
    box = tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))
    inf = rawcrop.info(p, measure=True)
    out = rawgate.box_features(p, box, float(S['iso'][i]), inf)
    wr.writerow([p, out['rb_rc'], '%.1f' % out['rb_ms']] + [out['rb_' + k] for k in keys])
print('done')
