# THROWAWAY research code (RAW noise spike, round-3 phone rater, 2026-10-06). Not runtime code. Raw files read only.
"""RAW v3n readings (analysis-scripts/rawnoise/v3n/v3n.py) of one 256 px zone, for the rater: variants n1 and n4.

Both variants are computed from ONE prepared window of the zone (decoded once, the frame's bundle comes from the
Measurer's per-frame cache, as the v1 and v2 readings do). The module's CHOSEN default is not touched: the variants are
passed explicitly.

  scores(M, rel, box)  -> {variant: posterior r2 of the zone, or None}
  cells(M, rel, box)   -> {variant: (scores, strength)}, 4 x 4 arrays over the zone: the cell (i, j) of the zone is the
                          64 px tile of v3n.cellmap_bundle (hop 32 of the window) that starts closest to the cell's
                          top-left corner (the window starts MARGIN px before the zone, so it is an exact tile)
"""

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v3n'))
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))
import v3n

VARIANTS = ('n1', 'n4')  # the two readings the user chose to compare
CELLS = 4  # cells per side of the zone map (as viz.CELLS)


def window_bundle(M, rel, box):
    """the frame's bundle (Measurer cache) with the window of box decoded -> (bundle, top rows or None). top: the masked
    top rows of the window columns, with the left and right parts cached per frame (they do not depend on the box)"""
    from field import rawcrop, rawfeat_cpp

    p = M.prep(rel)
    b = p['bundle']
    (sx0, sy0, sx1, sy1), (oy0, oy1) = rawfeat_cpp.box_window(
        box, b['crop'][0], b['crop'][1], b['sensor'][0], b['sensor'][1]
    )
    sb = dict(b)
    sb.update(win=np.ascontiguousarray(rawcrop.sensor(p['path'], sx0, sy0, sx1, sy1)), origin=(sx0, sy0))
    # the Dark Strip rows of THIS window (the bundle's strip belongs to the AF box rows): same columns, the window's rows
    o0, w = b['strip_origin'][0], b['strip'].shape[1]
    sb.update(strip=np.ascontiguousarray(rawcrop.sensor(p['path'], o0, oy0, o0 + w, oy1)), strip_origin=(o0, oy0))
    if 'v3top' not in p:
        p['v3top'] = v3n.read_top(p['path'], b)  # None on a body without top rows
    base = p['v3top']
    top = None
    if base is not None:
        y0 = v3n.TOP_ROW0
        y1 = y0 + base['cols'].shape[0]
        top = dict(cols=np.ascontiguousarray(rawcrop.sensor(p['path'], sx0, y0, sx1, y1)), left=base['left'],
                   right=base['right'])  # fmt: skip
    return sb, top


def scores(M, rel, box):
    """{variant: posterior r2 of the zone (float) or None} for VARIANTS"""
    sb, top = window_bundle(M, rel, box)
    out = v3n.compute_v3n(sb, VARIANTS, top)
    res = {}
    for v in VARIANTS:
        x = out[v]['post']
        res[v] = float(x) if x is not None and np.isfinite(x) else None
    return res


def cells(M, rel, box, n=CELLS):
    """{variant: (scores, strength)} 4 x 4 maps of the zone for VARIANTS (see the module docstring)"""
    sb, top = window_bundle(M, rel, box)
    s = (box[2] - box[0]) // n
    ox, oy = sb['origin']

    cx, cy = sb['crop'][0], sb['crop'][1]
    hop = v3n.MAP_TILE // 2
    out = {}
    for v in VARIANTS:
        m = v3n.cellmap_bundle(sb, v, top)
        a = np.full((n, n), np.nan)
        for i in range(n):
            for j in range(n):
                ki = int(round((box[1] + cy + i * s - oy) / hop))
                kj = int(round((box[0] + cx + j * s - ox) / hop))
                if 0 <= ki < m.shape[0] and 0 <= kj < m.shape[1]:
                    a[i, j] = m[ki, kj]
        out[v] = (a, np.ones((n, n)))
    return out
