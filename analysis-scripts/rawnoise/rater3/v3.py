# THROWAWAY research code (RAW noise spike, round-3 phone rater, 2026-10-06). Not runtime code. Raw files read only.
"""RAW v3n readings (analysis-scripts/rawnoise/v3n/v3n.py) of one 256 px zone, for the rater: variants n1 and n4.

Both variants are computed from ONE prepared window of the zone (decoded once, the frame's bundle comes from the
Measurer's per-frame cache, as the v1 and v2 readings do). The module's CHOSEN default is not touched: the variants are
passed explicitly.

  scores(M, rel, box)  -> {variant: posterior r2 of the zone, or None}
  cells(M, rel, box)   -> {variant: (scores, strength)}, 4 x 4 arrays over the zone: the cell (i, j) of the zone is the
                          64 px tile of v3n.cellmap_bundle (hop 32 of the window) that starts closest to the cell's
                          top-left corner (the window starts MARGIN px before the zone, so it is an exact tile)
  cell_zr(M, rel, box) -> 4 x 4 array: the reference-band z (zr) of the same 64 px tiles, read with the n4 settings
                          (pattern-corrected window, K_FLOOR); the card maps' no-detail test uses it (viz.py header)
  n4_subtiles(M, rel, box) -> the 128 px subtiles of n4 (hop 64) with their box in zone px, zr, r2, posterior, whether they
                          pass zr >= SUB_Z and whether they decide the 0.75 quantile; the n4 card draws them (viz.n4_map)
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
    sb['box'] = tuple(box)  # the zone: n4's subtiles tile it (v3n.zone_starts); the cached bundle's box is the AF box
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


def _n4_reads(sb, top, size, hop):
    """tile_reads of the n4 settings (pattern-corrected window, the frame's measured gain and nf, K_FLOOR) at the given
    tile size and hop -> the tile_reads dict"""
    import rawdetail_v2 as R

    mos, _ = v3n.pattern_correct(sb, top)
    offs = R.plane_offsets(sb['ph'], sb['origin'])
    a, nf, _ = v3n.noise_params(sb, 'n4')
    return v3n.tile_reads(mos, offs, sb['black'], list(sb['obv']), a, size, hop, True, nf, v3n.K_FLOOR)


def cell_zr(M, rel, box, n=CELLS):
    """(n, n) array of the reference z (zr) of the zone's cells, from the 64 px tiles of the n4 map (same tile choice as
    cells); nan where no tile covers the cell"""
    sb, top = window_bundle(M, rel, box)
    s = (box[2] - box[0]) // n
    ox, oy = sb['origin']
    cx, cy = sb['crop'][0], sb['crop'][1]
    hop = v3n.MAP_TILE // 2
    rd = _n4_reads(sb, top, v3n.MAP_TILE, hop)
    m = rd['zr'].reshape(rd['ni'], rd['nj'])
    a = np.full((n, n), np.nan)
    for i in range(n):
        for j in range(n):
            ki = int(round((box[1] + cy + i * s - oy) / hop))
            kj = int(round((box[0] + cx + j * s - ox) / hop))
            if 0 <= ki < m.shape[0] and 0 <= kj < m.shape[1]:
                a[i, j] = m[ki, kj]
    return a


def n4_subtiles(M, rel, box):
    """the subtiles n4 reads (v3n.SUB px, hop SUB / 2, tiling the zone: v3n.zone_starts) -> dict: boxes (k, 4) in zone
    px (x0, y0, x1, y1, may reach outside the zone), zr, r2, post (each subtile's own posterior), passing (zr >= SUB_Z) and
    deciding (the one or two passing subtiles whose r2 the 0.75 quantile interpolates between), all arrays of k"""
    import math

    sb, top = window_bundle(M, rel, box)
    ox, oy = sb['origin']
    cx, cy = sb['crop'][0], sb['crop'][1]
    import rawdetail_v2 as R

    mos, _ = v3n.pattern_correct(sb, top)
    a, nf, _ = v3n.noise_params(sb, 'n4')
    rd = v3n.n4_reads(sb, mos, R.plane_offsets(sb['ph'], sb['origin']), a, nf)
    k = len(rd['r2'])
    x0 = ox + rd['tj'] - cx - box[0]
    y0 = oy + rd['ti'] - cy - box[1]
    boxes = np.stack([x0, y0, x0 + rd['size'], y0 + rd['size']], 1)
    passing = rd['zr'] >= v3n.SUB_Z
    deciding = np.zeros(k, bool)
    idx = np.where(passing)[0]
    if len(idx):
        order = idx[np.argsort(rd['r2'][idx])]
        pos = v3n.SUB_Q * (len(order) - 1)
        deciding[[order[int(math.floor(pos))], order[int(math.ceil(pos))]]] = True
    return dict(boxes=boxes, zr=rd['zr'], r2=rd['r2'], post=rd['post'], passing=passing, deciding=deciding)
