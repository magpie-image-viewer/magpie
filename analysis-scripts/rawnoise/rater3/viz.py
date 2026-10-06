# THROWAWAY research code (RAW noise spike, round-3 phone rater, 2026-10-06). Not runtime code: nothing under field/,
# the viewer or sharplib imports it. Raw files are opened read only.
"""Card images of the round-3 rater: what each card draws over the zone (one 256 px tile of a frame).

JPEG card   the real Library View layers of the zone (field/libview.py): the grey crop the library analysed, the
            'edges_c' layer (candidate edge pixels dim blue, the ones selected into their tile's top 10 % bright
            cyan; what the viewer's Edges chip draws, default on) and the 'points' layer (outline-blur points coloured
            by blur sigma, grey = failed; the Points chip, default on). The viewer's Tiles layer is drawn by the page
            from the feature data, not by the server, and is left out. The layers are made exactly as the viewer
            does: libview.analyse(row, jpg) with the zone as the AF box, libview.render_layer(res, name).
RAW cards   a per-cell map of the reading itself: the zone is cut into CELLS x CELLS sub-windows, the same reading
            (RAW v1 proxy, or RAW v2 r2post) is measured on each sub-window with the same function as the zone
            (measure.Measurer.measure_box with the sub-window as the box), and the cell is tinted by its rank
            against the common reference tiles of the ISO band, the same as the zone's verdict (red = low rank / soft ... green = high rank
            / sharp). A sub-window is a smaller window than the 256 px reference tiles: read a cell as "where this
            window would sit among the reference tiles", and the pattern as where the reading finds detail inside the zone.
            A cell with no value (reading not finite, or RAW v2 state 'nodetail': no signal in the reference band)
            is left untinted; a RAW v2 cell in state 'lowsnr' is tinted at half strength.
            The v1 and n1 maps (4 x 4 cells of 64 px) use ONE no-detail test with v2: a cell is left uncoloured when
            RAW v2 calls it 'nodetail' (cell_scores keeps the state) OR its reference z is below Z_DETAIL (3, the same
            number as v3n.K_FLOOR and SUB_Z; the zr of the n4-setting 64 px tile of the cell, v3.cell_zr). The rater
            builder combines the two into ctx['nodetail'] (a 4 x 4 bool array).
n4 card     n4's real subtiles: v3n.SUB = 128 px at hop 64 over the window (zone + 32 px margin on each side), so the
            outer subtiles reach outside the zone and are clipped to it. A subtile that passed zr >= v3n.SUB_Z is
            coloured by the rank of its own posterior against the common reference tiles; where passing subtiles
            overlap the colours are averaged. A subtile that failed is left uncoloured. The one or two passing
            subtiles whose r2 the 0.75 quantile interpolates between (the ones that decide the zone's n4 score) are
            outlined in white. The page shows only the colour: the score of the zone is the quantile, not the colours.
"""

import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'picker'))  # measure, readings
sys.path.insert(0, os.path.join(HERE, '..'))  # rawdetail_v2
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))  # field
import numpy as np
from PIL import Image

CELLS = 4  # cells per side of the RAW maps
OUT_PX = 512  # side of the saved card images and of the zone crop (the zone is 256 px: shown at 2x)
TINT_ALPHA = 0.55  # opacity of the cell tint over the dimmed crop
Z_DETAIL = 3.0  # a cell below this reference z has no detail above noise (v3n.K_FLOOR = SUB_Z = 3)
DIM = 0.6  # brightness of the crop under the tint
# rank -> colour ramp of the RAW maps (soft red, mid yellow, sharp green), the verdict colours of the page
RAMP = [(0.0, (229, 83, 75)), (0.5, (217, 164, 0)), (1.0, (76, 195, 138))]


def ramp(rank):
    """(r, g, b) of a rank in [0, 1] on RAMP"""
    r = min(1.0, max(0.0, rank))
    for (a, ca), (b, cb) in zip(RAMP[:-1], RAMP[1:]):
        if r <= b:
            u = (r - a) / (b - a)
            return tuple(ca[k] + u * (cb[k] - ca[k]) for k in range(3))
    return RAMP[-1][1]


def _resize(a, n=OUT_PX):
    return Image.fromarray(a).resize((n, n), Image.LANCZOS)


def zone_crop(jpg, box):
    """the zone as a colour crop of the embedded JPEG -> uint8 RGB array (the plain zone crop of the page)"""
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    return np.asarray(im.crop(tuple(box)))


def jpeg_card(jpg, box, iso, W, H):
    """the real Library View layers of the zone -> uint8 RGB array of the zone's size. libview.analyse on the zone as
    the AF box (decode region = box + 32 px), then crop + edges_c + points over each other, cut to the box."""
    from field import libview

    row = dict(af_mode='single', af_boxes=','.join(str(int(v)) for v in box), iso=iso, img_w=W, img_h=H)
    res = libview.analyse(row, jpg)
    R = res['R']

    def layer(name):
        return Image.open(io.BytesIO(libview.render_layer(res, name))).convert('RGBA')

    out = layer('crop')
    for name in ('edges_c', 'points'):
        out = Image.alpha_composite(out.convert('RGBA'), layer(name))
    a = np.asarray(out.convert('RGB'))
    return a[box[1] - R[1] : box[3] - R[1], box[0] - R[0] : box[2] - R[0]]


def cell_scores(M, rel, box, readings, cells=CELLS):
    """the readings measured on cells x cells sub-windows of the zone box (one measure_box per cell, all readings from
    it) -> {id: (scores, strength)}, both (cells, cells) arrays: the reading's raw score (nan where the cell has no
    value) and the tint strength (1, 0.5 for a weak cell, as the reading's cell() says)"""
    n = box[2] - box[0]
    s = n // cells
    readings = [r for r in readings if r['cell'] is not None]  # RAW v3 cells come from v3.cells
    out = {r['id']: (np.full((cells, cells), np.nan), np.ones((cells, cells))) for r in readings}
    out['_v2state'] = np.full((cells, cells), '', dtype=object)  # RAW v2's state of each cell (no-detail test)
    for i in range(cells):
        for j in range(cells):
            b = (box[0] + j * s, box[1] + i * s, box[0] + (j + 1) * s, box[1] + (i + 1) * s)
            res = M.measure_box(rel, b)
            out['_v2state'][i, j] = res['readings'][2].get('state', '')
            for r in readings:
                c = r['cell'](res)
                if c is not None:
                    out[r['id']][0][i, j], out[r['id']][1][i, j] = c
    return out


def tint_map(crop, ranks, strength=None):
    """crop (uint8 RGB, the zone) dimmed and tinted cell by cell with the ranks (cells x cells), strength scaling the
    tint per cell -> uint8 RGB array"""
    h, w = crop.shape[:2]
    cells = ranks.shape[0]
    out = crop.astype(np.float64) * DIM
    for i in range(cells):
        for j in range(cells):
            if not np.isfinite(ranks[i, j]):
                continue
            c = np.array(ramp(ranks[i, j]))
            ys, ye = i * h // cells, (i + 1) * h // cells
            xs, xe = j * w // cells, (j + 1) * w // cells
            al = TINT_ALPHA * (1.0 if strength is None else strength[i, j])
            out[ys:ye, xs:xe] = out[ys:ye, xs:xe] * (1 - al) + c * al
    # thin cell grid
    for k in range(1, cells):
        out[k * h // cells, :] = out[k * h // cells, :] * 0.5
        out[:, k * w // cells] = out[:, k * w // cells] * 0.5
    return np.clip(out, 0, 255).astype(np.uint8)


def nodetail_mask(v2state, zr):
    """the no-detail test of the v1 and n1 maps (see the header) -> (cells, cells) bool array, True = leave uncoloured:
    RAW v2 state 'nodetail', or a finite reference z below Z_DETAIL"""
    return (np.asarray(v2state) == 'nodetail') | (np.isfinite(zr) & (zr < Z_DETAIL))


def n4_map(crop, sub, ranks):
    """n4 card: the crop dimmed, the passing subtiles of v3.n4_subtiles tinted by ranks (one rank per subtile, nan = none),
    the deciding ones outlined in white -> uint8 RGB array of OUT_PX x OUT_PX"""
    h, w = crop.shape[:2]
    out = crop.astype(np.float64) * DIM
    acc = np.zeros((h, w, 3))
    cnt = np.zeros((h, w))
    for b, rk, ps in zip(sub['boxes'], ranks, sub['passing']):
        if not ps or not np.isfinite(rk):
            continue
        x0, y0, x1, y1 = (int(v) for v in b)
        x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, w), min(y1, h)
        if x1 <= x0 or y1 <= y0:
            continue
        acc[y0:y1, x0:x1] += np.array(ramp(rk))
        cnt[y0:y1, x0:x1] += 1
    m = cnt > 0
    c = acc[m] / cnt[m][:, None]
    out[m] = out[m] * (1 - TINT_ALPHA) + c * TINT_ALPHA
    im = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).resize((OUT_PX, OUT_PX), Image.NEAREST)
    from PIL import ImageDraw

    dr = ImageDraw.Draw(im)
    z = OUT_PX / w
    for b, dc in zip(sub['boxes'], sub['deciding']):
        if dc:  # clipped to the zone, a border that lies outside the zone is not drawn
            x0, y0, x1, y1 = (v * z for v in b)
            for (xa, ya, xb, yb), inside in (
                ((x0, y0, x1, y0), y0 >= 0),
                ((x0, y1, x1, y1), y1 <= OUT_PX),
                ((x0, y0, x0, y1), x0 >= 0),
                ((x1, y0, x1, y1), x1 <= OUT_PX),
            ):
                if inside:
                    dr.line(
                        [(max(xa, 0), max(ya, 0)), (min(xb, OUT_PX - 1), min(yb, OUT_PX - 1))],
                        fill=(255, 255, 255),
                        width=3,
                    )
    return np.asarray(im)


def save_jpg(a, path, q=88):
    _resize(a).save(path, quality=q)
