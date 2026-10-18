# SPDX-License-Identifier: GPL-3.0-or-later
"""What the C++ sharpness library sees in a frame (the viewer's library view, GET /api/libview).

For the frame's AF box this runs the library's debug call (sharp_measure_debug_u8, field/cppbox.py) on the same
pixels the cpp box backend measured, and turns what the library returns into JSON plus image layers:

  crop      the grey levels the library analysed (the box plus its 32 px margin, clipped, origin even)
  grain     the expected high-pass grain sigma at each grey level (noise_ref * sqrt(nlf)), half resolution
  edges_c   gated candidate pixels of the fine-detail steepness es_c and the ones selected into the top 10 %
            of their tile (at one or more grid offsets)
  edges_n   the same for the outline steepness es_n (coarse coherence gate)
  points    the outline-blur points: passing points coloured by their blur sigma, the others grey

The noise blocks and the steepness tiles go into the JSON (the page draws them), with the per-offset medians,
the model terms and the stored row's values for comparison.

Headline. The view's headline score is the merged model's P(sharp) (field/merged.py, merged_view): the RAW Box
features of the AF box (the library's features of the RAW grey image, stored as rb_*), the RAW Detail and Edge Width
readings (raw_features, one crxfast window decode plus field/rawfeat_cpp.py), with the noise interaction (the
reference-exposure noise sn_ref). It does not depend on the decode (a CR3 is measured on its RAW). Without the RAW readings (not a CR3, no RAW
decoder, a box under 32 px) it is the JPEG-only model J5, and the reply says why. The library p of the
current decode stays as a secondary value.

Region. fastframe.analyse (the cpp backend) decodes a region with an even origin that holds the AF box plus
32 px, and gives the library the box in that region's pixels; the library then analyses the box plus 32 px
(capped to 1200 px, origin rounded down to even), clipped. This module decodes exactly that library region:
the luma decode of the embedded JPEG does not depend on the decoded region, and the region's origin is even, so
the library sees the same pixels and returns the same features as for the stored row (checked by
analysis-scripts/viewer/libview_equiv.py).
"""

import hashlib, io, math, threading, time
from collections import OrderedDict

import numpy as np
from PIL import Image

from field import aliasmap, cppbox, cppmodel, diffraction, merged, rawcrop, rawfeat_cpp, rawgate, tjdec

MARGIN = 32  # the library's margin around the box (boxbackend.cpp_box_measure.margin)
CACHE_N = 6  # results kept (a few frames around the current one)
RAW_THREADS = 0  # rawfeat_cpp threads of the on-demand RAW features (0: up to 4, large boxes only)
AFSUB_PAD = 160
CENTRE_SIDE = 1024  # side (px) of the centre square the view falls back to when nothing else can be shown
ATLAS_COLS = 4  # columns of the atlas grid (the layers of one frame in one image)
ATLAS_MAX_SIDE = 16384  # an atlas wider or taller than this (px) is not made
ATLAS_MAX_PX = 24_000_000  # nor one of more pixels (RGBA: 4 bytes each in the browser)
ATLAS_N = 12  # rendered atlases kept by the viewer (frames)
ATLAS_BYTES = 48 << 20  # and the most bytes of PNG they may hold together
ALIAS_OUTLINE_PX = 2  # thickness of the Alias Map outline of the measured area, crop px
LAYERS = ('crop', 'grain', 'edges_c', 'edges_n', 'points', 'band', 'tex2', 'tex3', 'raw_mask', 'alias')
ALIAS_MAX_SIDE = (
    2048  # the Alias Map reads at most this many sensor px of the region per side (centred), for a large subject crop
)


def layers_for(res):
    """layers available for this result: all standard layers, plus raw_mask when the frame is a RAW (dec='raw' or a CR3)
    and the Edge Gated Cross switch is on (rawgate.GATED_CROSS): the mask is the gated feature's own area, so with the
    switch off there is nothing it explains; alias (the Alias Map) is offered on every RAW frame"""
    is_raw = res.get('dec') == 'raw' or bool(res.get('is_cr3'))
    return [
        name for name in LAYERS if name != 'raw_mask' or (is_raw and rawgate.GATED_CROSS) if name != 'alias' or is_raw
    ]


SIGMA_STOPS = (
    (0.5, (63, 185, 80)),
    (1.0, (163, 214, 92)),
    (1.5, (227, 195, 65)),
    (2.5, (229, 83, 75)),
    (4.0, (255, 111, 181)),
)  # blur sigma (px) -> colour of a passing outline point


class Unavailable(Exception):
    """the view cannot be made for this frame; str() says why (shown on the page)"""


def library_status():
    """(ok, message) of the library's debug API in this process"""
    if cppbox.load() is None:
        return False, f'the C++ library is not available ({cppbox.error})'
    if not cppbox.has_debug():
        return False, (
            f'the C++ library at {cppbox.path} has no debug API (sharp_debug_version '
            f'{cppbox.DEBUG_VERSION}); rebuild sharplib'
        )
    return True, f'{cppbox.path} ({cppbox.isa()})'


def points_box(row):
    """the bounding box (ints, image pixels) of a multi-point frame's in-focus AF points, or None"""
    bs = []
    for v in str(row.get('focus_pts') or '').split(';'):
        try:
            b = [int(float(x)) for x in v.split(',')]
        except ValueError:
            continue
        if len(b) == 4:
            bs.append(b)
    if not bs:
        return None
    return (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))


def af_box(row, points=False):
    """the AF box (ints, image pixels) the cpp backend measured for this row, or raise Unavailable. points: a
    multi-point frame gives the bounding box of its in-focus points instead (the library view's AF-point view;
    the stored level does not come from it)"""
    mode = row.get('af_mode')
    if mode == 'multi' and points:
        b = points_box(row)
        if b:
            return b
    if mode != 'single':
        what = {'multi': 'in-focus points, no subject box', 'none': 'no AF data'}.get(mode, 'no AF box')
        raise Unavailable(f'the library measures the AF box of single-box frames; this frame has {what}')
    try:
        b = [int(v) for v in str(row.get('af_boxes') or '').split(';')[0].split(',')]
    except ValueError:
        b = []
    if len(b) != 4:
        raise Unavailable('the row has no AF box')
    if b[2] <= b[0] or b[3] <= b[1]:  # Canon writes a 0 x 0 area when it had no AF area on the frame
        raise Unavailable('the camera recorded no AF area on this frame (its AF box is 0 x 0 px)')
    return tuple(b)


def region(box, W, H):
    """decode region (x0, y0, x1, y1) that holds the library's region for box in a W x H image: box +- MARGIN,
    clipped, origin rounded down to even"""
    return (
        (max(0, box[0] - MARGIN)) & ~1,
        (max(0, box[1] - MARGIN)) & ~1,
        min(W, box[2] + MARGIN),
        min(H, box[3] + MARGIN),
    )


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def clean(o):
    """JSON-safe copy: NaN / inf -> None, numpy scalars -> Python numbers, tuples -> lists"""
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (bool, np.bool_)):
        return bool(o)
    if isinstance(o, (int, np.integer)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return _f(o)
    return o


def _same32(a, b):
    a, b = _f(a), _f(b)
    if a is None or b is None:
        return a is None and b is None
    return np.float32(a) == np.float32(b)


def _stored(row, feat):
    """the stored row next to the library's result: its level, and whether its library features match"""
    out = dict(backend=row.get('box_backend') or 'numpy', level=row.get('fa_level'), p=_f(row.get('fa_p')))
    if cppmodel.has_features(row):
        p, b = cppmodel.lib_level(row)
        out.update(box_p=_f(p), box_level=b)
        diff = [k for k in cppmodel.LIB_COLS if k != 'ms' and not _same32(row.get(cppmodel.PREFIX + k), feat.get(k))]
        out.update(compared=len(cppmodel.LIB_COLS) - 1, differ=diff)
        out['detector_changed'] = b != row.get('fa_level')
    return out


def _score(d, feat):
    """the model's decision with its terms, for the page's "why this score" block"""
    m = d['model']
    level = cppbox.LEVELS[feat['level']] if 0 <= feat['level'] < len(cppbox.LEVELS) else '?'
    if level == 'wrongpart' and not cppmodel.WRONGPART:  # the library's own wrong-part rule is off: the level of its p
        level = cppmodel._level(np.float32(feat.get('p_sharp')), m)
    p, z = _f(feat.get('p_sharp')), _f(d['z'])
    terms = [dict(name='intercept', term=_f(d['t_b0']))]
    if m['b_es']:
        terms.append(
            dict(
                name='es_c50', label='fine-detail steepness', value=_f(d['es']), coef=_f(m['b_es']), term=_f(d['t_es'])
            )
        )
    if m['b_es2']:
        terms.append(
            dict(name='es_n50', label='outline steepness', value=_f(d['es2']), coef=_f(m['b_es2']), term=_f(d['t_es2']))
        )
    if m['b_ob']:
        terms.append(
            dict(
                name='ob_q25',
                label='outline blur sigma, 25th percentile (px)',
                value=_f(feat.get('ob_q25')),
                coef=_f(m['b_ob']),
                term=_f(d['t_ob']),
                imputed=bool(d['ob_imputed']),
            )
        )
    for k, lab, fv in (
        ('b_hf', 'band-pass detail over grain', 'hf'),
        ('b_hp', 'high-pass detail over grain', 'hp'),
        ('b_iso', 'ISO', None),
    ):
        if m[k]:
            terms.append(
                dict(
                    name=k[2:],
                    label=lab,
                    value=_f(d[fv]) if fv else _f(d['iso']),
                    coef=_f(m[k]),
                    term=_f(d['t_' + k[2:]]),
                )
            )
    lg = lambda t: math.log(t / (1 - t))
    thr = dict(sharp=_f(m['t_sharp']), likely=_f(m['t_likely']))
    zthr = {k: lg(v) for k, v in thr.items() if v is not None and 0 < v < 1}
    out = dict(
        kind=m['kind'],
        level=level,
        p=p,
        z=z,
        terms=terms,
        tex_fallback=bool(d['tex_fallback']),
        tx=_f(feat.get('tx')),
        p_tex=_f(feat.get('p_tex')),
        thresholds=thr,
        z_thresholds=zthr,
        wrongpart_rule=dict(
            on=cppmodel.WRONGPART,
            ob_min_n=m['ob_min_n'],
            ob_soft=_f(m['ob_soft']),
            ob_n=feat.get('ob_n'),
            ob_med=_f(feat.get('ob_med')),
        ),
    )
    # the pass line (p >= t_likely) in fine-detail steepness, the other terms fixed
    if z is not None and m['b_es'] and d['es'] == d['es'] and 'likely' in zthr:
        rest = z - d['t_es']
        out['pass_es_c50'] = _f((zthr['likely'] - rest) / m['b_es'])
    return out


def _png(im, level=1):
    buf = io.BytesIO()
    im.save(buf, 'PNG', compress_level=level)
    return buf.getvalue()


def _palette_png(idx, pal):
    """P-mode PNG of index array idx with palette pal (list of RGBA; index 0 transparent)"""
    im = Image.fromarray(idx.astype(np.uint8), 'P')
    flat = []
    for c in pal:
        flat += list(c[:3])
    im.putpalette(flat + [0, 0, 0] * (256 - len(pal)))
    im.info['transparency'] = bytes(c[3] for c in pal)
    buf = io.BytesIO()
    im.save(buf, 'PNG', compress_level=1, transparency=bytes(c[3] for c in pal))
    return buf.getvalue()


def _sigma_rgb(s):
    st = SIGMA_STOPS
    if s <= st[0][0]:
        return st[0][1]
    for (a, ca), (b, cb) in zip(st, st[1:]):
        if s <= b:
            t = (s - a) / (b - a)
            return tuple(int(round(ca[i] + t * (cb[i] - ca[i]))) for i in range(3))
    return st[-1][1]


SIGMA_BINS = np.linspace(0.5, 4.0, 36)  # palette entries 2.. for passing points


# --- display-only detail maps (band detail, texture): the viewer's own per-block computation, numpy only ---------
# The library gives the box one number per band (hf_n: band energy minus the grain's energy, floored, ln; tx: the
# texture bands minus 1.1 x expected grain). These maps show the same quantities block by block over the analysed
# crop, from the debug crop and grain map. They change no score.
BAND_BLOCK = 16  # band detail: block side (px), the blocks tile the AF box from its corner
TEX_BLOCK = 32  # texture: block side (px); the wide bands need bigger blocks to be steady
HF_FLOOR = 0.05  # the library's floor of hf_n (grey levels^2)
TEX_MARGIN = 1.1  # the library's grain margin of the texture bands (1 + tx_m)
# a block reads "grain dominates" when its excess energy is under K x the expected grain energy; K comes from the
# block-to-block scatter of grain-only images (98th percentile of white grain: about 0.21 / 0.19 / 0.39 at these
# block sizes), roughly doubled for the correlated grain of real images
GRAIN_K = dict(band=0.4, tex2=0.5, tex3=1.0)
MAP_LN = (math.log(HF_FLOOR), math.log(2000.0))  # colour ramp span of ln(excess)
MAP_STEPS = 32


def _gauss_kernel(sigma):
    """the library's Gaussian: radius ceil(3 sigma), normalised"""
    r = int(math.ceil(3.0 * sigma))
    x = np.arange(-r, r + 1, dtype=np.float64)
    k = np.exp(-x * x / (2.0 * sigma * sigma))
    return (k / k.sum()).astype(np.float32), r


def gauss_blur(a, sigma):
    """separable Gaussian blur of a 2-D array (reflected borders), float32"""
    k, r = _gauss_kernel(sigma)
    a = np.asarray(a, np.float32)
    for ax in (0, 1):
        n = a.shape[ax]
        if n <= r:
            return a
        p = np.pad(a, [(r, r) if i == ax else (0, 0) for i in (0, 1)], mode='reflect')
        o = np.zeros_like(a)
        for i, kv in enumerate(k):
            o += kv * (p[i : i + n] if ax == 0 else p[:, i : i + n])
        a = o
    return a


def bin2(a):
    """2 x 2 mean binning (an odd last row / column is dropped)"""
    h, w = a.shape[0] // 2 * 2, a.shape[1] // 2 * 2
    return a[:h, :w].reshape(h // 2, 2, w // 2, 2).mean((1, 3))


def block_mean(a, x0, y0, b):
    """mean of a over the b x b blocks that tile it from (x0, y0); partial blocks at the far edges are dropped ->
    (blocks_y, blocks_x) array (empty when nothing fits)"""
    a = a[y0:, x0:]
    ny, nx = a.shape[0] // b, a.shape[1] // b
    if ny < 1 or nx < 1:
        return np.zeros((0, 0), np.float32)
    return a[: ny * b, : nx * b].reshape(ny, b, nx, b).mean((1, 3))


def _nlf2(dbg):
    """relative grain variance (grain_sigma / noise_ref)^2 at half res and upsampled 2 x 2 to the crop; (None, None)
    when the grain map is not measured"""
    g, ref = dbg['grain_sigma'], dbg['noise_ref']
    h, w = dbg['crop'].shape
    if not (ref == ref and ref > 0) or g.size == 0 or not np.isfinite(g).any():
        return None, None
    n = (g / ref) ** 2
    n = np.where(np.isfinite(n), n, np.nanmean(n[np.isfinite(n)]))
    f = np.repeat(np.repeat(n, 2, 0), 2, 1)
    if f.shape[0] < h or f.shape[1] < w:
        f = np.pad(f, ((0, max(0, h - f.shape[0])), (0, max(0, w - f.shape[1]))), mode='edge')
    return n.astype(np.float32), f[:h, :w].astype(np.float32)


def _crop_box(dbg):
    """the AF box in crop pixels (x0, y0, x1, y1), clipped to the crop (dbg['box'] is in the decode region's pixels)"""
    h, w = dbg['crop'].shape
    b = dbg['box']
    x0, y0 = max(0, b[0] - dbg['x0']), max(0, b[1] - dbg['y0'])
    return (x0 // 2 * 2, y0 // 2 * 2, min(w, b[2] - dbg['x0']), min(h, b[3] - dbg['y0']))


def band_detail_map(dbg, block=BAND_BLOCK):
    """per-block band-pass (G0.5 - G1) energy minus the grain's expected energy over the AF box: the quantity of the
    library's hf_n, block by block -> dict(excess, expected, energy, x0, y0, block) or None (grain not measured);
    excess = energy - expected (grey levels^2, may be negative), expected = the grain energy of the block"""
    ge = dbg['grain_energy'][1]
    n, nf = _nlf2(dbg)
    if nf is None or not math.isfinite(ge):
        return None
    y = np.asarray(dbg['crop'], np.float32)
    d = gauss_blur(y, 0.5) - gauss_blur(y, 1.0)
    bx0, by0, _, _ = _crop_box(dbg)
    e = block_mean(d * d, bx0, by0, block)
    ex = block_mean(nf, bx0, by0, block) * float(ge)
    return dict(excess=e - ex, expected=ex, energy=e, x0=bx0, y0=by0, block=block)


def texture_map(dbg, s=1.0, block=TEX_BLOCK):
    """per-block texture bands b2 = G1 - G2 of Y (full res) and b3 = G1 - G2 of the 2 x 2 binned image (sigma 1 and 2
    at half res), each minus 1.1 x s x the band's expected grain energy (the box mean from tex_grain, scaled to the
    block's grey level by the block's mean grain variance over the box's mean) -> dict(tex2=map, tex3=map), each a
    map as band_detail_map, or None when the box's texture grain is not measured"""
    tg = dbg['tex_grain']
    n, nf = _nlf2(dbg)
    if nf is None or not (math.isfinite(tg[0]) and math.isfinite(tg[1])):
        return None
    s = float(s) if s is not None and math.isfinite(s) and s > 0 else 1.0
    y = np.asarray(dbg['crop'], np.float32)
    b2 = gauss_blur(y, 1.0) - gauss_blur(y, 2.0)
    yb = bin2(y)
    b3 = gauss_blur(yb, 1.0) - gauss_blur(yb, 2.0)
    x0, y0, x1, y1 = _crop_box(dbg)
    hb = n[y0 // 2 : y1 // 2, x0 // 2 : x1 // 2]
    ref = float(hb.mean()) if hb.size else float(n.mean())
    if not ref > 0:
        return None
    out = {}
    for name, e, k, src, org, b in (
        ('tex2', b2 * b2, tg[0], nf, (x0, y0), block),
        ('tex3', b3 * b3, tg[1], n, (x0 // 2, y0 // 2), block // 2),
    ):
        eb = block_mean(e, org[0], org[1], b)
        nb = block_mean(src, org[0], org[1], b)
        ny, nx = min(eb.shape[0], nb.shape[0]), min(eb.shape[1], nb.shape[1])
        eb, nb = eb[:ny, :nx], nb[:ny, :nx]
        exp = TEX_MARGIN * s * float(k) * nb / ref
        out[name] = dict(excess=eb - exp, expected=exp, energy=eb, x0=x0, y0=y0, block=block)
    return out


def detail_index(m, k):
    """palette indices of a block map: 1 = grain dominates (excess under k x expected), 2.. = the ramp of
    ln(excess) from ln(HF_FLOOR) to ln(2000) in MAP_STEPS steps -> (blocks_y, blocks_x) uint8"""
    ex = m['excess']
    t = np.clip((np.log(np.maximum(ex, HF_FLOOR)) - MAP_LN[0]) / (MAP_LN[1] - MAP_LN[0]), 0, 1)
    idx = 2 + np.round(t * (MAP_STEPS - 1))
    return np.where(ex < k * m['expected'], 1, idx).astype(np.uint8)


def _detail_pal():
    ramp = [
        (int(70 + 185 * t), int(30 + 40 * t + 185 * t**3), int(150 + 80 * t - 110 * t**2))
        for t in np.linspace(0, 1, MAP_STEPS)
    ]
    return [(0, 0, 0, 0), (150, 150, 150, 120)] + [c + (190,) for c in ramp]


def _detail_src(m, k, shape):
    """(index array, palette) of a block map over a crop of shape (h, w): each block is a flat square, the rest is
    clear"""
    h, w = shape
    idx = np.zeros((h, w), np.uint8)
    if m is not None and m['excess'].size:
        b = m['block']
        bi = np.repeat(np.repeat(detail_index(m, k), b, 0), b, 1)
        y1, x1 = min(h, m['y0'] + bi.shape[0]), min(w, m['x0'] + bi.shape[1])
        idx[m['y0'] : y1, m['x0'] : x1] = bi[: y1 - m['y0'], : x1 - m['x0']]
    return idx, _detail_pal()


def _tex_maps(res):
    """the texture maps of a result (computed once; caller holds res['lock'])"""
    if 'tex_maps' not in res:
        s = res['feat'].get('tx_s')
        res['tex_maps'] = texture_map(res['dbg'], s)
    return res['tex_maps']


def _alias_tiles(res):
    """the Alias Map of a result (computed once; caller holds res['lock']): dict(mask, side, x0, y0, share, ms) of
    field/aliasmap.py over the mosaic of region R (decoded here, up to ALIAS_MAX_SIDE sensor px a side, centred), x0, y0
    in sensor px, or None when the frame has no usable RAW reading (no Dark Strip, no Frame Noise, no single AF box)"""
    if 'alias' in res:
        return res['alias']
    res['alias'] = None
    p_raw = res.get('raw') or res.get('path') or (res['row'].get('path') if res.get('row') else None)
    if not p_raw:
        return None
    t0 = time.perf_counter()
    try:
        r_row = res.get('row') or {}
        ab = res.get('af_box')
        if not r_row.get('af_boxes') and ab:
            r_row = dict(r_row, af_mode='single', af_boxes=f'{ab[0]},{ab[1]},{ab[2]},{ab[3]}')
        a, _ = rawgate.noise_of(r_row)  # the Frame Noise chain, never the raw own estimate
        if not (math.isfinite(a) and a > 0):
            res['alias'] = None
            return None
        rd = rawgate._noise_read(p_raw, r_row)
        inf = rd['inf']
        W, H = inf['sensor']
        cx, cy = inf['crop'][0], inf['crop'][1]
        x0, y0, x1, y1 = res['R']
        x0, y0, x1, y1 = x0 + cx, y0 + cy, x1 + cx, y1 + cy
        if x1 - x0 > ALIAS_MAX_SIDE:
            x0 = (x0 + x1 - ALIAS_MAX_SIDE) // 2
            x1 = x0 + ALIAS_MAX_SIDE
        if y1 - y0 > ALIAS_MAX_SIDE:
            y0 = (y0 + y1 - ALIAS_MAX_SIDE) // 2
            y1 = y0 + ALIAS_MAX_SIDE
        x0, y0 = max(0, x0) & ~1, max(0, y0) & ~1
        x1, y1 = min(W, x1), min(H, y1)
        mosaic = rawcrop.sensor(p_raw, x0, y0, x1, y1)
        out = aliasmap.tiles(mosaic, inf['ph'], (x0, y0), inf['black'], a, rd['obv'], inf['white'])
    except (rawgate.Unavailable, rawcrop.Unavailable):
        return None
    if out is not None:
        out['crop'] = (cx, cy)
        out['ms'] = 1e3 * (time.perf_counter() - t0)
    res['alias'] = out
    return out


def _layer_src(res, name):
    """the pixels of one layer as (index array, palette) for an overlay (palette entries RGBA, index 0 clear) or
    (grey array, None) for the crop; caller holds res['lock']. Intermediates shared between layers (the texture
    maps, the RAW edge levels) are made once and kept with the result."""
    d = res['dbg']
    if name == 'crop':
        src = (np.clip(d['crop'], 0, 255).astype(np.uint8), None)
    elif name == 'grain':
        g, ref = d['grain_sigma'], d['noise_ref']
        if not (ref == ref and ref > 0) or g.size == 0:
            idx = np.zeros(g.shape if g.size else (1, 1), np.uint8)
        else:
            r = np.clip((g / ref - 0.4) / 1.2, 0, 1)  # 0.4 .. 1.6 x noise_ref
            idx = np.where(np.isfinite(g), 1 + np.round(r * 31), 0).astype(np.uint8)
        pal = [(0, 0, 0, 0)] + [
            (int(40 + 215 * t), int(90 + 140 * t), int(230 - 200 * t), 140) for t in np.linspace(0, 1, 32)
        ]
        src = (idx, pal)
    elif name in ('edges_c', 'edges_n'):
        e = d['edge_' + name[-1]]
        ng = max(1, d['n_grid'])
        idx = np.minimum(e, 1 + ng).astype(np.uint8)
        col = (0, 229, 255) if name == 'edges_c' else (255, 160, 40)
        pal = [(0, 0, 0, 0), (90, 110, 200, 110)] + [col + (int(170 + 85 * k / ng),) for k in range(1, ng + 1)]
        src = (idx, pal)
    elif name == 'points':
        h, w = d['crop'].shape
        idx = np.zeros((h, w), np.uint8)
        pts = d['points']
        if len(pts):
            x0 = pts[:, 0].astype(np.int64) - 1  # the 2 x 2 pixels of the half-resolution sample
            y0 = pts[:, 1].astype(np.int64) - 1
            ok = pts[:, 6] > 0
            v = np.where(ok, 2 + np.clip(np.searchsorted(SIGMA_BINS, pts[:, 2]), 0, len(SIGMA_BINS) - 1), 1)
            order = np.argsort(ok, kind='stable')  # passing points drawn last (on top)
            for dy in (0, 1):
                for dx in (0, 1):
                    yy, xx = np.clip(y0 + dy, 0, h - 1), np.clip(x0 + dx, 0, w - 1)
                    idx[yy[order], xx[order]] = v[order]
        pal = [(0, 0, 0, 0), (150, 150, 150, 150)] + [_sigma_rgb(s) + (255,) for s in SIGMA_BINS]
        src = (idx, pal)
    elif name == 'band':
        src = _detail_src(band_detail_map(d), GRAIN_K['band'], d['crop'].shape)
    elif name in ('tex2', 'tex3'):
        tm = _tex_maps(res)
        src = _detail_src(tm[name] if tm else None, GRAIN_K[name], d['crop'].shape)
    elif name == 'raw_mask':
        h, w = d['crop'].shape
        idx = np.zeros((h, w), np.uint8)
        levels = res.get('raw_mask')
        if levels is None:
            p_raw = (
                res.get('raw')
                or res.get('path')
                or (res['row'].get('path') if res.get('row') else None)
                or (res['row'].get('file') if res.get('row') else None)
            )
            if p_raw:
                try:
                    r_row = res.get('row') or {}
                    ab = res.get('af_box')
                    if not r_row.get('af_boxes') and ab:
                        r_row = dict(r_row, af_mode='single', af_boxes=f'{ab[0]},{ab[1]},{ab[2]},{ab[3]}')
                    a, _ = rawgate.noise_of(r_row)  # the Frame Noise chain; no slope, no layer
                    if math.isfinite(a) and a > 0:
                        rd = rawgate._noise_read(p_raw, r_row)
                        inf, obv, win = rd['inf'], rd['obv'], rd['win']
                        sx0, sy0, sx1, sy1 = rd['window']
                        levels = rawgate.detect_edge_mask(
                            win, inf['ph'], (sx0, sy0), a, obv, inf['black'], return_levels=True
                        )
                        res['raw_mask'] = levels
                        res['raw_mask_geom'] = (sx0, sy0, sx1, sy1, inf['crop'][0], inf['crop'][1])
                except Exception:
                    levels = None
        if levels is not None:
            sx0, sy0, sx1, sy1, crop_x, crop_y = res['raw_mask_geom']
            wx0 = sx0 - crop_x
            wy0 = sy0 - crop_y
            rx0, ry0 = res['R'][0], res['R'][1]
            cx0 = wx0 - rx0
            cy0 = wy0 - ry0
            levels_full = np.repeat(np.repeat(levels, 2, axis=0), 2, axis=1)
            y0_dst = max(0, cy0)
            x0_dst = max(0, cx0)
            y1_dst = min(h, cy0 + levels_full.shape[0])
            x1_dst = min(w, cx0 + levels_full.shape[1])
            y0_src = y0_dst - cy0
            x0_src = x0_dst - cx0
            y1_src = y0_src + (y1_dst - y0_dst)
            x1_src = x0_src + (x1_dst - x0_dst)
            if y1_dst > y0_dst and x1_dst > x0_dst:
                idx[y0_dst:y1_dst, x0_dst:x1_dst] = levels_full[y0_src:y1_src, x0_src:x1_src]
        pal = [(0, 0, 0, 0), (0, 230, 118, 90), (0, 230, 118, 210)]
        src = (idx, pal)
    elif name == 'alias':
        h, w = d['crop'].shape
        idx = np.zeros((h, w), np.uint8)
        at = _alias_tiles(res)
        if at is not None:
            k = at['side']
            ny, nx = at['mask'].shape
            m = np.repeat(np.repeat(at['mask'], k, 0), k, 1).astype(np.uint8)  # each tile a flat square
            cx0 = at['x0'] - at['crop'][0] - res['R'][0]  # tile grid origin in crop px
            cy0 = at['y0'] - at['crop'][1] - res['R'][1]
            y0d, x0d = max(0, cy0), max(0, cx0)
            y1d, x1d = min(h, cy0 + m.shape[0]), min(w, cx0 + m.shape[1])
            if y1d > y0d and x1d > x0d:
                idx[y0d:y1d, x0d:x1d] = m[y0d - cy0 : y1d - cy0, x0d - cx0 : x1d - cx0]
            # thin outline of the measured area (the rectangle the tile grid covers), drawn even with no certain tile
            t = ALIAS_OUTLINE_PX
            ex0, ey0, ex1, ey1 = cx0, cy0, cx0 + nx * k, cy0 + ny * k
            for ya, yb, xa, xb in (
                (ey0, ey0 + t, ex0, ex1),  # top
                (ey1 - t, ey1, ex0, ex1),  # bottom
                (ey0, ey1, ex0, ex0 + t),  # left
                (ey0, ey1, ex1 - t, ex1),  # right
            ):
                idx[max(0, ya) : max(0, min(h, yb)), max(0, xa) : max(0, min(w, xb))] = 2
        src = (idx, [(0, 0, 0, 0), (255, 64, 255, 150), (255, 64, 255, 235)])
    else:
        raise KeyError(name)
    return src


def render_layer(res, name):
    """PNG bytes of one layer of a result (made on first request, then kept with the result)"""
    with res['lock']:
        png = res['png'].get(name)
        if png is not None:
            return png
        idx, pal = _layer_src(res, name)
        png = _png(Image.fromarray(idx, 'L')) if pal is None else _palette_png(idx, pal)
        res['png'][name] = png
        return png


def atlas_layout(res):
    """where each layer sits in the atlas of a result: -> dict(w, h, rects={layer: [x, y, w, h]}), or None when the
    atlas would be too large (a subject crop of many megapixels: the page then fetches the layers one by one).
    The layers fill a grid of ATLAS_COLS columns in LAYERS order (then 'denoise' when the result is a RAW decode),
    each cell as large as the crop; the grain map, at half resolution, sits at the top left of its cell."""
    h, w = res['dbg']['crop'].shape
    names = layers_for(res) + (['denoise'] if res.get('dec') == 'raw' else [])
    rects = {}
    for i, n in enumerate(names):
        cw, ch = w, h
        if n == 'grain':
            g = res['dbg']['grain_sigma']
            cw, ch = (g.shape[1], g.shape[0]) if g.size else (1, 1)
        rects[n] = [(i % ATLAS_COLS) * w, (i // ATLAS_COLS) * h, cw, ch]
    aw, ah = min(len(names), ATLAS_COLS) * w, -(-len(names) // ATLAS_COLS) * h
    if max(aw, ah) > ATLAS_MAX_SIDE or aw * ah > ATLAS_MAX_PX:
        return None
    return dict(w=aw, h=ah, rects=rects)


def render_atlas(res, lay, denoised=None):
    """PNG bytes of the atlas of a result (layout lay, atlas_layout): every layer of render_layer in one RGBA image,
    each in its own cell, made in one pass over the result (the texture maps and the RAW edge levels once). The
    crop is opaque grey; an overlay keeps its palette colours and alpha, so a layer drawn from the atlas has the
    pixels of the same layer from render_layer. denoised: the uint8 grey of the denoised RAW panel, or None (its
    cell stays clear)."""
    atl = np.zeros((lay['h'], lay['w'], 4), np.uint8)
    with res['lock']:
        for n, (x, y, w, h) in lay['rects'].items():
            if n == 'denoise':
                if denoised is None:
                    continue
                idx, pal = denoised, None
            else:
                idx, pal = _layer_src(res, n)
            if pal is None:
                atl[y : y + h, x : x + w, :3] = idx[:h, :w, None]
                atl[y : y + h, x : x + w, 3] = 255
            else:
                lut = np.zeros((256, 4), np.uint8)
                lut[: len(pal)] = pal
                atl[y : y + h, x : x + w] = lut[idx[:h, :w]]
    return _png(Image.fromarray(atl, 'RGBA'))


def centre_box(W, H):
    """the square at the centre of a W x H image that the library view falls back to when a frame has neither
    a usable AF box nor a subject"""
    a = min(CENTRE_SIDE, W, H) // 2
    return (W // 2 - a, H // 2 - a, W // 2 + a, H // 2 + a)


def _grey(jpg, R, raw):
    """the grey crop the library analyses over region R: the embedded JPEG's luma, or with raw (the CR3 path) the
    RAW's own grey, the one the RAW Box scores (the Scoring Tone, field/rawcrop.py box_grey; no JPEG pixel)"""
    if raw:
        try:
            return rawcrop.box_grey(raw, R)
        except rawcrop.Unavailable as e:
            raise Unavailable(f'RAW decode: {e}')
    return tjdec.decode_gray(jpg, R)


def analyse(row, jpg, centre=False, raw=None, path=None):
    """the library view of a frame: row is the viewer's stored row (img_w, img_h, af_mode, af_boxes, iso, and
    the lib_* features of a cpp row), jpg the embedded full-size JPEG. A multi-point frame is measured on the
    bounding box of its in-focus points ('points' in the result). centre: measure the square at the image centre
    instead (the last fallback; 'centre' in the result). raw: the CR3 path, to measure the RAW's grey crop instead
    of the JPEG's ('dec' in the result). -> result dict (see info())"""
    ok, why = library_status()
    if not ok:
        raise Unavailable(why)
    box = None if centre else af_box(row, points=True)
    t0 = time.perf_counter()
    W, H, _ = tjdec.header(jpg)
    if centre:
        box = centre_box(W, H)
    if (row.get('img_w') and int(row['img_w']) != W) or (row.get('img_h') and int(row['img_h']) != H):
        raise Unavailable(f'the JPEG is {W} x {H}, the row says {row.get("img_w")} x {row.get("img_h")}: re-analyse')
    R = region(box, W, H)
    if R[2] - R[0] < 2 or R[3] - R[1] < 2:
        raise Unavailable('the AF box lies outside the image')
    crop = _grey(jpg, R, raw)
    t1 = time.perf_counter()
    lb = (box[0] - R[0], box[1] - R[1], box[2] - R[0], box[3] - R[1])
    rc, f, d = cppbox.measure_debug_u8(crop, lb, row.get('iso'))
    t2 = time.perf_counter()
    if rc != 0:
        raise Unavailable(
            'the box is too small for the library (under 32 px a side after clipping)'
            if rc == cppbox.E_SMALL
            else f'library error: {cppbox.ERRORS.get(rc, rc)}'
        )
    feat = f.as_dict()
    feat.pop('ms', None)
    fb = feat['box']  # measured box: decode-region pixels -> image pixels
    feat['box'] = (fb[0] + R[0], fb[1] + R[1], fb[2] + R[0], fb[3] + R[1])
    is_cr3 = (
        (raw is not None)
        or bool(path and str(path).lower().endswith('.cr3'))
        or bool(row.get('file') and str(row.get('file')).lower().endswith('.cr3'))
        or bool(row.get('path') and str(row.get('path')).lower().endswith('.cr3'))
    )
    return dict(
        dbg=d,
        feat=feat,
        af_box=box,
        R=R,
        img=(W, H),
        lock=threading.Lock(),
        png={},
        ms=dict(decode=1e3 * (t1 - t0), measure=1e3 * (t2 - t1)),
        row=row,
        points=not centre and row.get('af_mode') == 'multi',
        centre=centre,
        dec='raw' if raw else 'jpeg',
        raw=raw,
        path=path,
        is_cr3=is_cr3,
    )


def raw_features(path, row):
    """the merged model's two RAW features of the frame's AF box (field/rawgate.py features, on the Bayer mosaic
    that field/rawcrop.py decodes): dict(lum_r2post, lum_z2_log10, edge (the RAW Edge Width reading), backend, decoder,
    window, ms); raise
    Unavailable(why) when the frame has no single AF box, is not a CR3 or no RAW decoder loads. The analysis
    pass stores them in the row (rawgate.add_to_row); this computes them on demand for a row without them."""
    af_box(row)
    try:
        return rawgate.features(path, row, threads=RAW_THREADS)
    except rawgate.Unavailable as e:
        raise Unavailable(str(e))


def raw_for_view(path, row):
    """(RAW features or None, why not) for merged_view: the ones the analysis pass stored in the row, or, for a
    row the pass did not read (another backend, an older row), computed now (every CR3 frame is read from its RAW:
    rawgate.gate has no threshold since GATE_V g8)"""
    rawf, why = rawgate.stored(row)
    if rawf or why:
        return rawf, why
    on, why = rawgate.gate(row)
    if not on:
        return None, why
    try:
        return raw_features(path, row), None
    except Unavailable as e:
        return None, f'no RAW features: {e}'


def merged_view(fr, row, rawf, why_raw=None, uw=None, ex=None):
    """the library view's headline score: the merged12 model's P(sharp) of the frame's AF box (field/merged.py), the same
    whichever decode the view measures. fr: the frame's scored row (iso; af_mode; mg_gd and bl_rel of the registration); row: its
    stored row (the lib_* features of the JPEG box and the rb_* features of the RAW Box, cppmodel.scoring_box says which box the
    score reads); rawf: raw_features() or rawgate.stored() or None, with why_raw saying why not; a rawf computed now carries the
    RAW Box under 'rb', which stands in for the row's rb_* columns; uw: the user's fusion balance per noise band (merged.explain)
    or None; ex: the frame's merged.burst_explain dict from its burst's scoring (None: the frame is explained alone, a burst of one).
    -> dict(model 'main' / 'J5', p, logit, bias, terms, noise (the noise term of the main model), uhat, px, c, du, level, capped,
    airy, iso, rb_sn (display), sn_ref (the Ln input), fa_sn (the JPEG box noise, display), why (J5 only), raw (the RAW features and their timings, or None),
    version, mine (the user's fusion weights were applied)); None when the frame has no single AF box or no box reading at all"""
    if not fr or (fr.get('af_mode') != 'single' and not fr.get('zone_box')):
        return None
    r = {**fr, **row}
    if rawf and isinstance(rawf.get('rb'), dict):
        r.update(rawf['rb'])
    r['mg_gd'], r['bl_rel'] = fr.get('mg_gd'), fr.get('bl_rel')
    feats, _, _ = rawgate.merged_inputs(r, rawf)
    raw_box = cppmodel.has_raw_box(r)
    if _f(feats['fa_p']) is None and _f(feats['fa_tile75']) is None and _f(feats['es_n50']) is None:
        return None
    out = dict(ex) if ex else merged.explain(feats, uw)
    out.update(
        iso=_f(fr.get('iso')),
        rb_sn=_f(r.get('rb_noise_sigma')),
        sn_ref=_f(feats.get('sn_ref')),
        fa_sn=_f(row.get('fa_sn', fr.get('fa_sn'))),
        version=merged.MODEL_V,
        mine=uw is not None and out['model'] == 'main',
        raw=rawf or None,
        raw_gated=bool(rawf.get('raw_gated', False)) if rawf else False,
        raw_gamma=float(rawf.get('raw_gamma', 1.0)) if rawf else 1.0,
        raw_mask_px=int(rawf.get('raw_mask_px', 0)) if rawf else 0,
    )
    if out['model'] == 'J5':
        out['why'] = merged.why_j5(feats, rawf, why_raw if why_raw else None if raw_box else rawgate.raw_box_why(r))
    return out


def clip_mask(u, box, pad=AFSUB_PAD):
    """the part of the unpacked mask u (x0, y0, x1, y1, bool array) within pad px of box, as a mask tuple over
    that part's box; None when the subject does not reach the box"""
    x0, y0, x1, y1, M = u
    X0, Y0 = max(x0, box[0] - pad), max(y0, box[1] - pad)
    X1, Y1 = min(x1, box[2] + pad), min(y1, box[3] + pad)
    if X1 - X0 < 2 or Y1 - Y0 < 2:
        return None
    S = M[Y0 - y0 : Y1 - y0, X0 - x0 : X1 - x0]
    return (X0, Y0, X1, Y1, S) if S.any() else None


def analyse_subject(row, jpg, src, afsub=False, raw=None, path=None):
    """the library view of a frame in the Subject mode: the mask debug call (sharp_measure_mask_debug_u8) on the
    subject mask of source src (the packed journal mask, unpacked) over the same crop the Subject-mode features
    were measured on (field/subject_cpu.sm_region), so the tiles and the heat map are the subject's, not the AF
    box's. afsub (the AF+Subject mode, a prototype): only the part of the mask within AFSUB_PAD px of the AF box,
    so the score reads the subject where the camera aimed and not the background inside the box. raw: as analyse().
    -> result dict as analyse(), with 'subject' (source, zone, outline, the Subject-mode features)"""
    from field import focus_abs, subject_cpu

    ok, why = library_status()
    if not ok:
        raise Unavailable(why)
    if not subject_cpu.available():
        raise Unavailable('libsharp has no Subject-mode calls: ' + (subject_cpu.library_status() or 'not found'))
    pm = (row.get('masks') or {}).get(src)
    if not pm:
        c = row.get(focus_abs.src_cols(src)['fa_s_conf'])
        raise Unavailable(
            'this source found no subject in the frame'
            if c is not None and c == c and float(c) == 0
            else 'this source has not run on the frame yet'
        )
    t0 = time.perf_counter()
    W, H, _ = tjdec.header(jpg)
    u0 = u = subject_cpu.unpack_mask(pm)
    ab = None
    if afsub:
        ab = af_box(row)
        u = clip_mask(u0, ab)
        if u is None:
            raise Unavailable('the subject does not reach the AF box')
    R = subject_cpu.sm_region(u, W, H)
    crop = _grey(jpg, R, raw)
    t1 = time.perf_counter()
    sm, d = subject_cpu.mask_features(crop, R[:2], u, row.get('iso'), debug=True)
    t2 = time.perf_counter()
    if d is None:
        raise Unavailable('the subject is too small for the library (no qualifying tile)')
    if afsub and not sm['sm_tiles_q'] > 0:
        raise Unavailable('the part of the subject at the AF box is too small for the library (no qualifying tile)')
    feat = dict(
        es_c50=sm['sm_es_c50_all'],
        es_n50=sm['sm_es_n50_all'],
        ob_q25=sm['sm_ob_q25_all'],
        ob_med=None,
        ob_n=int((d['points'][:, 6] > 0).sum()) if len(d['points']) else 0,
        tiles_c=sm['sm_tiles_q'],
        tiles_n=sm['sm_tiles_total'],
        es_c50_best=sm['sm_es_c50_best'],
        es_n50_best=sm['sm_es_n50_best'],
        ob_q25_best=sm['sm_ob_q25_best'],
        zone=sm['sm_zone'],
        tiles_rej=sm['sm_tiles_rej'],
        tiles_meas=sm['sm_tiles_meas'],
        es_c50_raw=sm['sm_es_c50_raw'],
        es_n50_raw=sm['sm_es_n50_raw'],
        ob_q25_raw=sm['sm_ob_q25_raw'],
        box=(u[0], u[1], u[2], u[3]),
    )
    return dict(
        dbg=d,
        feat=feat,
        af_box=(u[0], u[1], u[2], u[3]),
        R=R,
        img=(W, H),
        lock=threading.Lock(),
        png={},
        ms=dict(decode=1e3 * (t1 - t0), measure=1e3 * (t2 - t1)),
        row=row,
        mask_u=u,  # the mask the measurement used (clipped to the AF box for afsub): subject_numbers() reads the maps inside it
        dec='raw' if raw else 'jpeg',
        raw=raw,
        path=path,
        is_cr3=(
            (raw is not None)
            or bool(path and str(path).lower().endswith('.cr3'))
            or bool(row.get('file') and str(row.get('file')).lower().endswith('.cr3'))
            or bool(row.get('path') and str(row.get('path')).lower().endswith('.cr3'))
        ),
        subject=dict(
            source=src,
            zone=[int(v) for v in sm['sm_zone'].split(',')] if sm['sm_zone'] else None,
            outline=subject_cpu.mask_outline(pm),
            tiles_rej=sm['sm_tiles_rej'],
            tiles_meas=sm['sm_tiles_meas'],
            afsub=list(ab) if ab else None,
            clip=list(u[:4]) if ab else None,
        ),
    )


def subject_numbers(res):
    """the display-map numbers the mask measurement of a Subject-mode result does not return (the mask call of the library gives
    es_c50, es_n50 and ob_q25 but no hf_n, tx or ob_med) -> dict(hf_n, tx, ob_med), a key left out when it cannot be made. The
    viewer's own estimate over the mask, display only: the band-detail and texture block maps of the layers (band_detail_map,
    texture_map) averaged over the blocks at least half inside the mask, then the library's formulas, hf_n = ln(max(mean excess,
    0.05)) and tx = max(T2, 0) / T3 (T3 > 0), and ob_med = the median blur sigma of the passing outline points. On the AF box
    result the same arithmetic lands within about 0.05 of hf_n and tx and 0.2 px of ob_med (the library's own values are used
    there). Made once per result"""
    with res['lock']:
        if 'smap' in res:
            return res['smap']
        out = {}
        d, u = res['dbg'], res.get('mask_u')
        if u is not None:
            h, w = d['crop'].shape
            mc = np.zeros((h, w), np.float32)  # the mask in crop px
            ox, oy = u[0] - res['R'][0], u[1] - res['R'][1]
            ys, xs = max(0, oy), max(0, ox)
            ye, xe = min(h, oy + u[4].shape[0]), min(w, ox + u[4].shape[1])
            if ye > ys and xe > xs:
                mc[ys:ye, xs:xe] = u[4][ys - oy : ye - oy, xs - ox : xe - ox]

            def mean_in(m, b):  # mean excess over the blocks at least half inside the mask (None: no block)
                ex = m['excess']
                fr = block_mean(mc, m['x0'], m['y0'], b)
                ny, nx = min(ex.shape[0], fr.shape[0]), min(ex.shape[1], fr.shape[1])
                wt = np.where(fr[:ny, :nx] >= 0.5, fr[:ny, :nx], 0.0)
                v = ex[:ny, :nx]
                ok = wt > 0
                return float((v[ok] * wt[ok]).sum() / wt[ok].sum()) if ok.any() else None

            bm = band_detail_map(d)
            m = mean_in(bm, bm['block']) if bm else None
            if m is not None and math.isfinite(m):
                out['hf_n'] = math.log(max(m, HF_FLOOR))
            tm = texture_map(d, res['feat'].get('tx_s'))
            if tm:
                t2, t3 = mean_in(tm['tex2'], TEX_BLOCK), mean_in(tm['tex3'], TEX_BLOCK)
                if t2 is not None and t3 is not None and t3 > 0:
                    out['tx'] = max(t2, 0.0) / t3
        pts = d['points']
        ok = pts[:, 6] > 0 if len(pts) else np.zeros(0, bool)
        if ok.any():
            out['ob_med'] = float(np.median(pts[ok, 2]))
        res['smap'] = out
        return out


def _score_subject(res):
    """the Subject mode's decision with its terms (field/cppmodel.classify_subject) for the "why this score"
    block"""
    src, f = res['subject']['source'], res['feat']
    k = cppmodel.SUBJECT_COEF.get(src)
    if not k:
        return None
    v = '' if cppmodel.SUBJECT_VARIANT == 'all' else '_' + cppmodel.SUBJECT_VARIANT  # feat: es_c50 = *_all
    row = {
        cppmodel._PREFIX[src][3] + n + '_' + cppmodel.SUBJECT_VARIANT: f[n + v] for n in ('es_c50', 'es_n50', 'ob_q25')
    }
    row.update(
        {
            cppmodel._PREFIX[src][0] + 'conf': 1.0,
            cppmodel._PREFIX[src][2]: 'x',
            cppmodel._PREFIX[src][3] + 'tiles_q': f['tiles_c'],
        }
    )
    row.update({q: res['row'].get(q) for q in diffraction.INPUTS})  # the frame's aperture: Diffraction Correction
    p, level = cppmodel.classify_subject(row, src)
    cr = diffraction.subj_row(row, cppmodel._PREFIX[src][3])  # the corrected widths the Subject Score used
    c, n, ob = (
        _f(cr[cppmodel._PREFIX[src][3] + x + '_' + cppmodel.SUBJECT_VARIANT]) for x in ('es_c50', 'es_n50', 'ob_q25')
    )
    of = 'of the sharpest zone' if cppmodel.SUBJECT_VARIANT == 'best' else 'of the subject\'s kept tiles'
    terms = [
        dict(name='intercept', term=_f(k['b0'])),
        dict(
            name='es_c50',
            label=f'fine-detail steepness {of}',
            value=c,
            coef=_f(k['b_c']),
            term=_f(k['b_c'] * c) if c is not None else None,
        ),
        dict(
            name='es_n50',
            label=f'outline steepness {of}',
            value=n,
            coef=_f(k['b_n']),
            term=_f(k['b_n'] * n) if n is not None else None,
        ),
        dict(
            name='ob_q25',
            label=f'outline blur sigma {of}, 25th percentile (px)',
            value=ob,
            coef=_f(k['b_ob']),
            term=_f(k['b_ob'] * ob) if ob is not None else _f(k['b_miss']),
            imputed=ob is None,
        ),
    ]
    z = sum(t['term'] for t in terms if t['term'] is not None) if c is not None and n is not None else None
    lg = lambda t: math.log(t / (1 - t))
    thr = dict(sharp=cppmodel.T_SHARP, likely=cppmodel.T_LIKELY)
    out = dict(
        kind='subject',
        level=level,
        p=_f(p),
        z=_f(z),
        terms=terms,
        tex_fallback=False,
        thresholds=thr,
        z_thresholds={x: lg(v) for x, v in thr.items()},
        provisional=bool(cppmodel.SUBJECT_COEF_PROVISIONAL),
        diff=diffraction.terms(row)['diff'],  # the Diffraction Correction flag of the frame (field/diffraction.py)
    )
    if z is not None and k['b_c']:
        out['pass_es_c50'] = _f((lg(cppmodel.T_LIKELY) - (z - k['b_c'] * c)) / k['b_c'])
    return out


def info(res, blind=False):
    """JSON body of a result (without the image layers); blind drops the decision and the stored level"""
    d, feat, R = res['dbg'], res['feat'], res['R']
    x0, y0 = R[0] + d['x0'], R[1] + d['y0']  # analysed region in image pixels
    used = np.argwhere(d['block_used'] > 0)
    blocks = [
        [int(bx), int(by), round(float(d['block_sigma'][by, bx]), 3), round(float(d['block_grey'][by, bx]), 1)]
        for by, bx in used
    ]
    tiles = [
        [
            t['offset'],
            t['x0'],
            t['y0'],
            t['x1'],
            t['y1'],
            t['cand_c'],
            t['cand_n'],
            _f(round(t['es_c'], 5)) if t['es_c'] == t['es_c'] else None,
            _f(round(t['es_n'], 5)) if t['es_n'] == t['es_n'] else None,
        ]
        for t in d['tiles']
    ]
    if 'mask_tiles' in d:  # Subject mode: 10th field 1 = rejected (something else crosses the subject)
        rj = {tuple(m['box']) for m in d['mask_tiles'] if m['rejected']}
        for t in tiles:
            t.append(int((t[1] + x0, t[2] + y0, t[3] + x0, t[4] + y0) in rj))
    pts = d['points']
    npass = int((pts[:, 6] > 0).sum()) if len(pts) else 0
    out = dict(
        isa=cppbox.isa(),
        library=cppbox.path,
        img=list(res['img']),
        af_box=list(res['af_box']),
        region=dict(x0=x0, y0=y0, w=d['w'], h=d['h']),
        box=list(d['box']),
        noise=dict(
            noise_ref=d['noise_ref'],
            noise_sigma=d['noise_sigma'],
            grain_energy=d['grain_energy'],
            block=d['block'] or 16,
            blocks_x=d['blocks_x'],
            blocks_y=d['blocks_y'],
            range_thr=d['block_range_thr'],
            used=blocks,
            n_used=len(blocks),
            grain_w=d['grain_w'],
            grain_h=d['grain_h'],
            grain_measured=d['grain_measured'],
            grain_limit=d['grain_limit'],
            tex_grain=d['tex_grain'],
            tex_energy=d['tex_energy'],
            tex_fallback=d['tex_fallback'],
        ),
        steep=dict(
            tile=d['tile'],
            cell=d['cell'],
            n_off=d['n_off'],
            offsets=d['offsets'],
            es_c50_off=d['es_c50_off'],
            es_n50_off=d['es_n50_off'],
            tiles_c_off=d['tiles_c_off'],
            tiles_n_off=d['tiles_n_off'],
            tiles=tiles,
            n_grid=d['n_grid'],
            grids=[
                [
                    d['grid_x'][g],
                    d['grid_y'][g],
                    d['grid_es_c50'][g],
                    d['grid_es_n50'][g],
                    d['grid_tiles_c'][g],
                    d['grid_tiles_n'][g],
                ]
                for g in range(d['n_grid'])
            ],
            selected_c=int(np.maximum(d['edge_c'].astype(np.int32) - 1, 0).sum()),
            selected_n=int(np.maximum(d['edge_n'].astype(np.int32) - 1, 0).sum()),
            cand_c=int((d['edge_c'] > 0).sum()),
            cand_n=int((d['edge_n'] > 0).sum()),
        ),
        ob=dict(
            n_points=len(pts),
            n_pass=npass,
            amin=d['ob_amin'],
            rstep=d['ob_rstep'],
            sigma_stops=[s for s, _ in SIGMA_STOPS],
            sigma_colours=['#%02x%02x%02x' % c for _, c in SIGMA_STOPS],
        ),
        features=feat,
        ms=res['ms'],
        layers=layers_for(res),
        dec=res.get('dec', 'jpeg'),
    )
    # per grid 75th percentile of the tile values (the Median / 75th switch of the steepness table; the
    # library's headline es_c75 / es_n75 is its own pooled value)
    for g, row in enumerate(out['steep']['grids']):  # a tile's 'offset' is the index of its grid
        tc = [t['es_c'] for t in d['tiles'] if t['offset'] == g and t['es_c'] == t['es_c']]
        tn = [t['es_n'] for t in d['tiles'] if t['offset'] == g and t['es_n'] == t['es_n']]
        row += [float(np.quantile(tc, 0.75)) if tc else None, float(np.quantile(tn, 0.75)) if tn else None]
    if 'mask_tiles' in d:
        # Subject mode: each grid's medians over its kept tiles (the rejected ones left out, as the features)
        for g, row in enumerate(out['steep']['grids']):
            kc = [m['es_c'] for m in d['mask_tiles'] if m['grid'] == g and not m['rejected'] and m['es_c'] == m['es_c']]
            kn = [m['es_n'] for m in d['mask_tiles'] if m['grid'] == g and not m['rejected'] and m['es_n'] == m['es_n']]
            row[2] = float(np.median(kc)) if kc else None
            row[3] = float(np.median(kn)) if kn else None
            row[4], row[5] = len(kc), len(kn)
            row[6] = float(np.quantile(kc, 0.75)) if kc else None
            row[7] = float(np.quantile(kn, 0.75)) if kn else None
    tgo = d['tex_grain']
    out['maps'] = dict(
        band=dict(
            block=BAND_BLOCK,
            k=GRAIN_K['band'],
            ok=math.isfinite(d['grain_energy'][1]) and d['noise_ref'] == d['noise_ref'],
            floor=HF_FLOOR,
            ln_lo=MAP_LN[0],
            ln_hi=MAP_LN[1],
        ),
        tex=dict(
            block=TEX_BLOCK,
            k2=GRAIN_K['tex2'],
            k3=GRAIN_K['tex3'],
            margin=TEX_MARGIN,
            ok=bool(math.isfinite(tgo[0]) and math.isfinite(tgo[1]) and d['noise_ref'] == d['noise_ref']),
            ln_lo=MAP_LN[0],
            ln_hi=MAP_LN[1],
        ),
    )
    if res.get('subject'):
        sj = res['subject']
        out['subject'] = dict(sj, zone=list(sj['zone']) if sj['zone'] else None)
        src = sj['source']
        _, sb = cppmodel.classify_subject(res['row'], src)
        st = dict(backend='cpp', level=None if sj.get('afsub') else sb)  # no stored AF+Subject level yet
        if blind:
            out['blind'] = True
            out['stored'] = dict(backend='cpp')
        else:
            out['score'] = _score_subject(res)
            out['stored'] = st
        return clean(out)
    st = _stored(res['row'], feat)
    if res.get('points'):
        out['points'] = True  # multi-point frame: measured on its in-focus points' bounding box
    if res.get('centre'):
        out['centre'] = True  # the image centre, not the AF box: the stored level is not about it
        st = dict(backend='cpp', level=None)
    if blind:
        out['blind'] = True
        out['stored'] = {k: v for k, v in st.items() if k in ('backend', 'compared', 'differ')}
    else:
        out['score'] = _score(d, feat)
        out['stored'] = st
    return clean(out)


class Cache:
    """the last CACHE_N results by frame signature; concurrent requests for one frame compute it once. max_bytes
    (> 0, with size(entry) -> bytes): also drop the oldest entries while the kept ones hold more than that (the
    newest entry stays, however large)."""

    def __init__(self, n=CACHE_N, max_bytes=0, size=len):
        self.n, self.d, self.lock, self.busy = n, OrderedDict(), threading.Lock(), {}
        self.max_bytes, self.size = max_bytes, size

    def get(self, key, make):
        """-> (result, cached)"""
        with self.lock:
            if key in self.d:
                self.d.move_to_end(key)
                return self.d[key], True
            ev = self.busy.get(key)
            if ev is None:
                self.busy[key] = threading.Event()
        if ev is not None:  # another request computes it: wait, then take its result
            ev.wait(30)
            with self.lock:
                if key in self.d:
                    return self.d[key], True
            return self.get(key, make)
        try:
            res = make()
            with self.lock:
                self.d[key] = res
                while len(self.d) > self.n or (
                    self.max_bytes and len(self.d) > 1 and sum(self.size(v) for v in self.d.values()) > self.max_bytes
                ):
                    self.d.popitem(last=False)
            return res, False
        finally:
            with self.lock:
                self.busy.pop(key).set()


def key_of(sig):
    """short stable key of a frame signature (the image URLs carry it, so a changed file gets new URLs)"""
    return hashlib.sha1(sig.encode()).hexdigest()[:16]
