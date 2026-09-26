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

from field import cppbox, cppmodel, tjdec

MARGIN = 32                     # the library's margin around the box (boxbackend.cpp_box_measure.margin)
CACHE_N = 6                     # results kept (a few frames around the current one)
LAYERS = ('crop', 'grain', 'edges_c', 'edges_n', 'points')
SIGMA_STOPS = ((0.5, (63, 185, 80)), (1.0, (163, 214, 92)), (1.5, (227, 195, 65)), (2.5, (229, 83, 75)),
               (4.0, (255, 111, 181)))      # blur sigma (px) -> colour of a passing outline point


class Unavailable(Exception):
    """the view cannot be made for this frame; str() says why (shown on the page)"""


def library_status():
    """(ok, message) of the library's debug API in this process"""
    if cppbox.load() is None:
        return False, f'the C++ library is not available ({cppbox.error})'
    if not cppbox.has_debug():
        return False, (f'the C++ library at {cppbox.path} has no debug API (sharp_debug_version '
                       f'{cppbox.DEBUG_VERSION}); rebuild r52-sharplib')
    return True, f'{cppbox.path} ({cppbox.isa()})'


def af_box(row):
    """the AF box (ints, image pixels) the cpp backend measured for this row, or raise Unavailable"""
    mode = row.get('af_mode')
    if mode != 'single':
        what = {'multi': 'in-focus points, no subject box', 'none': 'no AF data'}.get(mode, 'no AF box')
        raise Unavailable(f'the library measures the AF box of single-box frames; this frame has {what}')
    try:
        b = [int(v) for v in str(row.get('af_boxes') or '').split(';')[0].split(',')]
    except ValueError:
        b = []
    if len(b) != 4:
        raise Unavailable('the row has no AF box')
    return tuple(b)


def region(box, W, H):
    """decode region (x0, y0, x1, y1) that holds the library's region for box in a W x H image: box +- MARGIN,
    clipped, origin rounded down to even"""
    return ((max(0, box[0] - MARGIN)) & ~1, (max(0, box[1] - MARGIN)) & ~1,
            min(W, box[2] + MARGIN), min(H, box[3] + MARGIN))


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
    """the stored row next to the library's result: its band, and whether its library features match"""
    out = dict(backend=row.get('box_backend') or 'numpy', band=row.get('fa_band'), p=_f(row.get('fa_p')))
    if cppmodel.has_features(row):
        p, b = cppmodel.box_band(row)
        out.update(box_p=_f(p), box_band=b)
        diff = [k for k in cppmodel.LIB_COLS if k != 'ms' and not _same32(row.get(cppmodel.PREFIX + k), feat.get(k))]
        out.update(compared=len(cppmodel.LIB_COLS) - 1, differ=diff)
        out['detector_changed'] = b != row.get('fa_band')
    return out


def _score(d, feat):
    """the model's decision with its terms, for the page's "why this score" block"""
    m = d['model']
    band = cppbox.BANDS[feat['band']] if 0 <= feat['band'] < len(cppbox.BANDS) else '?'
    p, z = _f(feat.get('p_sharp')), _f(d['z'])
    terms = [dict(name='intercept', term=_f(d['t_b0']))]
    if m['b_es']:
        terms.append(dict(name='es_c50', label='fine-detail steepness', value=_f(d['es']), coef=_f(m['b_es']),
                          term=_f(d['t_es'])))
    if m['b_es2']:
        terms.append(dict(name='es_n50', label='outline steepness', value=_f(d['es2']), coef=_f(m['b_es2']),
                          term=_f(d['t_es2'])))
    if m['b_ob']:
        terms.append(dict(name='ob_q25', label='outline blur sigma, 25th percentile (px)', value=_f(feat.get('ob_q25')),
                          coef=_f(m['b_ob']), term=_f(d['t_ob']), imputed=bool(d['ob_imputed'])))
    for k, lab, fv in (('b_hf', 'band-pass detail over grain', 'hf'), ('b_hp', 'high-pass detail over grain', 'hp'),
                       ('b_iso', 'ISO', None)):
        if m[k]:
            terms.append(dict(name=k[2:], label=lab, value=_f(d[fv]) if fv else _f(d['iso']), coef=_f(m[k]),
                              term=_f(d['t_' + k[2:]])))
    lg = lambda t: math.log(t / (1 - t))
    thr = dict(sharp=_f(m['t_sharp']), likely=_f(m['t_likely']), unsure=_f(m['t_unsure']))
    zthr = {k: lg(v) for k, v in thr.items() if v is not None and 0 < v < 1}
    out = dict(kind=m['kind'], band=band, p=p, z=z, terms=terms, tex_fallback=bool(d['tex_fallback']),
               tx=_f(feat.get('tx')), p_tex=_f(feat.get('p_tex')), thresholds=thr, z_thresholds=zthr,
               wrongpart_rule=dict(ob_min_n=m['ob_min_n'], ob_soft=_f(m['ob_soft']), ob_n=feat.get('ob_n'),
                                   ob_med=_f(feat.get('ob_med'))))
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


SIGMA_BINS = np.linspace(0.5, 4.0, 36)          # palette entries 2.. for passing points


def render_layer(res, name):
    """PNG bytes of one layer of a result (made on first request, then kept with the result)"""
    with res['lock']:
        png = res['png'].get(name)
        if png is not None:
            return png
        d = res['dbg']
        if name == 'crop':
            png = _png(Image.fromarray(np.clip(d['crop'], 0, 255).astype(np.uint8), 'L'))
        elif name == 'grain':
            g, ref = d['grain_sigma'], d['noise_ref']
            if not (ref == ref and ref > 0) or g.size == 0:
                idx = np.zeros(g.shape if g.size else (1, 1), np.uint8)
            else:
                r = np.clip((g / ref - 0.4) / 1.2, 0, 1)            # 0.4 .. 1.6 x noise_ref
                idx = np.where(np.isfinite(g), 1 + np.round(r * 31), 0).astype(np.uint8)
            pal = [(0, 0, 0, 0)] + [(int(40 + 215 * t), int(90 + 140 * t), int(230 - 200 * t), 140)
                                    for t in np.linspace(0, 1, 32)]
            png = _palette_png(idx, pal)
        elif name in ('edges_c', 'edges_n'):
            e = d['edge_' + name[-1]]
            ng = max(1, d['n_grid'])
            idx = np.minimum(e, 1 + ng).astype(np.uint8)
            col = (0, 229, 255) if name == 'edges_c' else (255, 160, 40)
            pal = [(0, 0, 0, 0), (90, 110, 200, 110)] + [col + (int(170 + 85 * k / ng),) for k in range(1, ng + 1)]
            png = _palette_png(idx, pal)
        elif name == 'points':
            h, w = d['crop'].shape
            idx = np.zeros((h, w), np.uint8)
            pts = d['points']
            if len(pts):
                x0 = pts[:, 0].astype(np.int64) - 1        # the 2 x 2 pixels of the half-resolution sample
                y0 = pts[:, 1].astype(np.int64) - 1
                ok = pts[:, 6] > 0
                v = np.where(ok, 2 + np.clip(np.searchsorted(SIGMA_BINS, pts[:, 2]), 0, len(SIGMA_BINS) - 1), 1)
                order = np.argsort(ok, kind='stable')      # passing points drawn last (on top)
                for dy in (0, 1):
                    for dx in (0, 1):
                        yy, xx = np.clip(y0 + dy, 0, h - 1), np.clip(x0 + dx, 0, w - 1)
                        idx[yy[order], xx[order]] = v[order]
            pal = [(0, 0, 0, 0), (150, 150, 150, 150)] + [_sigma_rgb(s) + (255,) for s in SIGMA_BINS]
            png = _palette_png(idx, pal)
        else:
            raise KeyError(name)
        res['png'][name] = png
        return png


def analyse(row, jpg):
    """the library view of a frame: row is the viewer's stored row (img_w, img_h, af_mode, af_boxes, iso, and
    the lib_* features of a cpp row), jpg the embedded full-size JPEG. -> result dict (see info())"""
    ok, why = library_status()
    if not ok:
        raise Unavailable(why)
    box = af_box(row)
    t0 = time.perf_counter()
    W, H, _ = tjdec.header(jpg)
    if (row.get('img_w') and int(row['img_w']) != W) or (row.get('img_h') and int(row['img_h']) != H):
        raise Unavailable(f'the JPEG is {W} x {H}, the row says {row.get("img_w")} x {row.get("img_h")}: re-analyse')
    R = region(box, W, H)
    if R[2] - R[0] < 2 or R[3] - R[1] < 2:
        raise Unavailable('the AF box lies outside the image')
    crop = tjdec.decode_gray(jpg, R)
    t1 = time.perf_counter()
    lb = (box[0] - R[0], box[1] - R[1], box[2] - R[0], box[3] - R[1])
    rc, f, d = cppbox.measure_debug_u8(crop, lb, row.get('iso'))
    t2 = time.perf_counter()
    if rc != 0:
        raise Unavailable('the box is too small for the library (under 32 px a side after clipping)'
                          if rc == cppbox.E_SMALL else f'library error: {cppbox.ERRORS.get(rc, rc)}')
    feat = f.as_dict()
    feat.pop('ms', None)
    fb = feat['box']                                # measured box: decode-region pixels -> image pixels
    feat['box'] = (fb[0] + R[0], fb[1] + R[1], fb[2] + R[0], fb[3] + R[1])
    return dict(dbg=d, feat=feat, af_box=box, R=R, img=(W, H), lock=threading.Lock(), png={},
                ms=dict(decode=1e3 * (t1 - t0), measure=1e3 * (t2 - t1)), row=row)


def info(res, blind=False):
    """JSON body of a result (without the image layers); blind drops the decision and the stored band"""
    d, feat, R = res['dbg'], res['feat'], res['R']
    x0, y0 = R[0] + d['x0'], R[1] + d['y0']        # analysed region in image pixels
    used = np.argwhere(d['block_used'] > 0)
    blocks = [[int(bx), int(by), round(float(d['block_sigma'][by, bx]), 3), round(float(d['block_grey'][by, bx]), 1)]
              for by, bx in used]
    tiles = [[t['offset'], t['x0'], t['y0'], t['x1'], t['y1'], t['cand_c'], t['cand_n'],
              _f(round(t['es_c'], 5)) if t['es_c'] == t['es_c'] else None,
              _f(round(t['es_n'], 5)) if t['es_n'] == t['es_n'] else None] for t in d['tiles']]
    pts = d['points']
    npass = int((pts[:, 6] > 0).sum()) if len(pts) else 0
    out = dict(
        isa=cppbox.isa(), library=cppbox.path, img=list(res['img']), af_box=list(res['af_box']),
        region=dict(x0=x0, y0=y0, w=d['w'], h=d['h']), box=list(d['box']),
        noise=dict(noise_ref=d['noise_ref'], noise_sigma=d['noise_sigma'], grain_energy=d['grain_energy'],
                   block=d['block'] or 16, blocks_x=d['blocks_x'], blocks_y=d['blocks_y'],
                   range_thr=d['block_range_thr'], used=blocks, n_used=len(blocks),
                   grain_w=d['grain_w'], grain_h=d['grain_h']),
        steep=dict(tile=d['tile'], cell=d['cell'], n_off=d['n_off'], offsets=d['offsets'],
                   es_c50_off=d['es_c50_off'], es_n50_off=d['es_n50_off'], tiles_c_off=d['tiles_c_off'],
                   tiles_n_off=d['tiles_n_off'], tiles=tiles, n_grid=d['n_grid'],
                   grids=[[d['grid_x'][g], d['grid_y'][g], d['grid_es_c50'][g], d['grid_es_n50'][g],
                           d['grid_tiles_c'][g], d['grid_tiles_n'][g]] for g in range(d['n_grid'])],
                   selected_c=int(np.maximum(d['edge_c'].astype(np.int32) - 1, 0).sum()),
                   selected_n=int(np.maximum(d['edge_n'].astype(np.int32) - 1, 0).sum()),
                   cand_c=int((d['edge_c'] > 0).sum()), cand_n=int((d['edge_n'] > 0).sum())),
        ob=dict(n_points=len(pts), n_pass=npass, amin=d['ob_amin'], rstep=d['ob_rstep'],
                sigma_stops=[s for s, _ in SIGMA_STOPS], sigma_colours=['#%02x%02x%02x' % c for _, c in SIGMA_STOPS]),
        features=feat, ms=res['ms'], layers=list(LAYERS))
    st = _stored(res['row'], feat)
    if blind:
        out['blind'] = True
        out['stored'] = {k: v for k, v in st.items() if k in ('backend', 'compared', 'differ')}
    else:
        out['score'] = _score(d, feat)
        out['stored'] = st
    return clean(out)


class Cache:
    """the last CACHE_N results by frame signature; concurrent requests for one frame compute it once"""

    def __init__(self, n=CACHE_N):
        self.n, self.d, self.lock, self.busy = n, OrderedDict(), threading.Lock(), {}

    def get(self, key, make):
        """-> (result, cached)"""
        with self.lock:
            if key in self.d:
                self.d.move_to_end(key)
                return self.d[key], True
            ev = self.busy.get(key)
            if ev is None:
                self.busy[key] = threading.Event()
        if ev is not None:              # another request computes it: wait, then take its result
            ev.wait(30)
            with self.lock:
                if key in self.d:
                    return self.d[key], True
            return self.get(key, make)
        try:
            res = make()
            with self.lock:
                self.d[key] = res
                while len(self.d) > self.n:
                    self.d.popitem(last=False)
            return res, False
        finally:
            with self.lock:
                self.busy.pop(key).set()


def key_of(sig):
    """short stable key of a frame signature (the image URLs carry it, so a changed file gets new URLs)"""
    return hashlib.sha1(sig.encode()).hexdigest()[:16]
