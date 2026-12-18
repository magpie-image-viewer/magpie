# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_geom.py - the native geometry of the Library View rows (af_viewer.get_libview_rows: rawcrop.info's crop and
sensor) of CR3 files, for web/tests/page_check.mjs --geom (never imported at runtime). Prints one JSON object: file name ->
{img, crop, sensor}. Run from the repository root:
    python web/tests/ref_geom.py FILE.CR3 [...] > GEOM.json
"""

import json
import os
import sys

sys.path.insert(0, os.getcwd())
from field import rawcrop

out = {}
for p in sys.argv[1:]:
    inf = rawcrop.info(p, measure=False)
    c = inf['crop']
    out[os.path.basename(p)] = {
        'img': [int(c[2]), int(c[3])],
        'crop': [int(v) for v in c[:4]],
        'sensor': [int(v) for v in inf['sensor']],
    }
print(json.dumps(out))
