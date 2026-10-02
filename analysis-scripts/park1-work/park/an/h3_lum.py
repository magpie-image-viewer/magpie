"""H3: per-frame whole-frame luminance from af_field's cache (gdesc = 32 x 22 grey grid of the preview), so a
relative box darkness can be formed: box_rel = box_mean (full-res grey mean in the AF box) / frame mean grey.
Output park/h3/frame_lum.csv (dir, file, frame_mean, frame_median). Usage: python3 h3_lum.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import json, numpy as np, pandas as pd
from load import P

c = json.load(open(f'{PATHS.REPO}/field/park1/cache.json'))
rows = []
for k, r in c.items():
    g = r.get('gdesc')
    if g is None:
        continue
    g = np.asarray(g, float)
    rows.append(dict(dir=r['dir'], file=r['file'], frame_mean=g.mean(), frame_median=np.median(g)))
pd.DataFrame(rows).to_csv(P + 'h3/frame_lum.csv', index=False)
print(len(rows))
