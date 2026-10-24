# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY script (branch sparrow-boxgrey-display): side-by-side PNG of the scoring grey (before) and the Library View
display grey (after) of a CR3's AF box, through libview._grey as the Library View calls it.
usage: python analysis-scripts/boxgrey/display_png.py OUT_DIR FRAME.CR3 [FRAME.CR3 ...]   (needs agent-env.sh variables)"""

import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from field import cr3, fastmeta, libview, meta  # noqa: E402

out = sys.argv[1]
for p in sys.argv[2:]:
    head, _ = cr3.read_cr3(p)
    e, _ = fastmeta.get(None, os.path.basename(p), head, extra=True, path=p)
    box = tuple(int(round(v)) for v in meta.af_boxes(e, e.get('AFImageWidth'), e.get('AFImageHeight'))[0])
    row = dict(af_mode='single', af_boxes='%d,%d,%d,%d' % box, iso=e.get('ISO'))
    W, H = int(e.get('AFImageWidth')), int(e.get('AFImageHeight'))
    R = libview.region(box, W, H)
    crop, disp = libview._grey(None, R, p, row)
    gap = np.full((crop.shape[0], 8), 255, np.uint8)
    img = Image.fromarray(np.hstack([crop, gap, disp]))
    img = img.resize((img.width * 2, img.height * 2), Image.NEAREST)
    name = os.path.join(out, os.path.basename(p)[:-4] + '_before_after.png')
    img.save(name)
    print(
        name,
        'clipped px before %.2f%% after %.2f%%' % (100 * (crop == 255).mean(), 100 * (disp == 255).mean()),
        'median',
        np.median(crop),
        np.median(disp),
    )
