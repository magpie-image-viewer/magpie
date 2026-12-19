# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_frame.py - the native reference rows for web/tests/frame_check.mjs (never imported at runtime).

For each CR3 given, prints one JSON line: the row the native viewer's first-pass worker makes for it
(field/cr3compat.work, the pool worker of af_viewer.py: fastframe.analyse with the RAW step and the Blur Meter), with
NaN written as null. The browser's per-frame pass must reproduce its columns (notes/2026-12-07-browser-port-spike.md
section 13, step 2). Needs the built sharplib (MAGPIE_SHARPLIB) and field/native. The files are only read.
Each line keeps the file's path (REF.jsonl stays outside the repository). Run from the repository root:
    python web/tests/ref_frame.py [--noraw] FILE.CR3 ... > REF.jsonl
"""

import json
import math
import os
import sys

sys.path.insert(0, os.getcwd())
from field import cr3compat, fastframe, frame, meta, tjdec


def clean(v):
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if hasattr(v, 'item'):  # numpy scalar
        return clean(v.item())
    return v


# --noraw: the RAW step left out (cr3compat.work raw=False), so every single-box frame measures its JPEG box (the J5
# fallback's columns, boxbackend.finish_box); the reference of web/tests/frame_check.mjs --jbox
noraw = '--noraw' in sys.argv[1:]
for p in [a for a in sys.argv[1:] if a != '--noraw']:
    row = cr3compat.work(os.path.abspath(p), raw=not noraw)
    row = {k: clean(v) for k, v in row.items()}
    # the measured box before rounding (fastframe._use_box), for the bit-exact check of rows.js measuredBox: the region
    # of the crop truncates it, so one ulp can move the crop by a pixel
    if 'error' not in row:
        e, head, jpg = fastframe._meta(p, os.path.basename(p), False)
        W, H, _ = tjdec.header(jpg)
        mbox = fastframe._use_box(meta.af_boxes(e, W, H), frame._in_focus_points(e), W, H)[2]
        row['ref_mbox_f'] = [float(v) for v in mbox] if mbox else None
    print(json.dumps(row, sort_keys=True))
