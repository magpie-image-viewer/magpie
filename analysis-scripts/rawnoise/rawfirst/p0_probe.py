# THROWAWAY spike code (raw-first, 2026-10-11). Not runtime. numpy only.
"""probe: the 854 rows' paths, boxes, crop offsets, RAW availability"""

import csv, os, collections
import numpy as np
import v3lib as L
from field import rawcrop

rows = list(csv.DictReader(open(os.path.join(L.RN, 'merged854', 'merged_v2.csv'))))
print(len(rows), rows[0]['path'], rows[0]['x0'], rows[0]['y0'], rows[0]['x1'], rows[0]['y1'], rows[0]['box_px'])
print(sum(os.path.exists(r['path']) for r in rows))
print(rawcrop.available())
inf = rawcrop.info(rows[0]['path'])
print({k: inf[k] for k in ('iso', 'black', 'white', 'nbits', 'ph', 'crop', 'ob', 'wb', 'sensor', 'backend')})
cnt = collections.Counter(os.path.dirname(r['path']) for r in rows)
print(cnt)
