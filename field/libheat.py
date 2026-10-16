"""Library View heat: the measurement maps behind the rows of the page's algorithm panel (GET /api/libview/heat).

Display only: nothing here changes a score, a cache or a version constant. Every map comes from the merged sharplib exports
(field/heatlib_box.py: edge_map, detail_map, noise_map; field/heatlib_eg.py: heat_edge, heat_green) run on the same pixels as
the row's own scored reading (the RAW read of rawgate._noise_read, the Box Shrink plan of the RAW Box, the registered
Green Detail crop and the burst reference of field/regdetail.py). There is no Python fallback: a missing export gives
dict(ok=False, why='export missing') and the page paints nothing.

Maps by row id (all coordinates in image px of the embedded JPEG, unrotated, the frame of af_boxes and of the page's row
areas; the crop origin is taken off the sensor px):
  afbox        kind 'tiles'   the tile grid of Box Edges: rects [x, y, w, h, value or None] (value = the tile's edge strength,
                              None when the tile did not qualify), the scale lo..hi, scored es_q75
  rawdetail    kind 'smooth'  the RAW Detail tile grid: x, y, step, nx, ny and v (0..1 detail density of the fine band per tile)
  edgewidth    kind 'dots'    the Edge Width dots (px, py, pb: block of each dot) and the 32 px blocks (bx, by, bs status, bv log2 width)
  rawnoise     kind 'flat'    the 16 px blocks that enter the noise sigma: [x, y] with size
  greendetail  kind 'delta'   the signed gain / loss tiles against the burst reference: x, y, step, nx, ny, v (None = not counted), vmax
  bandladder   kind 'outline' no heat, the outline only
  resfilm      kind 'outline' no heat, the outline only
Each reply also carries info (one sentence of numbers) and ms."""

import collections
import math
import threading
import time

import numpy as np

from field import framenoise, heatlib_box, heatlib_eg, rawcrop, rawgate, regdetail

ROWS = (
    'afbox',
    'rawdetail',
    'edgewidth',
    'rawnoise',
    'greendetail',
    'bandladder',
    'resfilm',
)  # the rows that have a heat
MAX_HEAT = 24  # entries of the heat cache (one per frame and row)
MAX_READ = 2  # frames whose RAW read is kept for the next row of the same frame
DETAIL_TILE_PX = 32  # sensor px of a RAW Detail tile
MAX_DOTS = 9000  # Edge Width dots sent at most (every k-th when the core has more)
EDGE_LO, EDGE_HI = -1.0, 3.0  # log2 of the block width the dot colours span (plane px: 0.5 to 8)
ES_HI = 1.0  # edge strength of the top of the Box Edges scale (the scored value lies in 0..1)

_lock = threading.Lock()
_heat = collections.OrderedDict()  # (key, row id) -> reply
_reads = collections.OrderedDict()  # key -> dict(rd, grey)


class Off(Exception):
    """a row that has no heat for this frame (the why goes to the page)"""


def available():
    """(True, '') when the heat exports of both wrappers are in the loaded sharplib, else (False, why)"""
    for mod in (heatlib_box, heatlib_eg):
        if not mod.available():
            return False, 'export missing'
    return True, ''


def _r(v, k=3):
    """v rounded to k decimals as a float, None when missing or not finite"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return round(v, k) if math.isfinite(v) else None


def _read(key, path, row):
    """the frame's RAW read for the heat (rawgate._noise_read with the RAW Box widening) kept for MAX_READ frames:
    dict(rd, grey (the RAW Box grey or None), reg (box_region)); raises Off"""
    with _lock:
        got = _reads.get(key)
        if got:
            _reads.move_to_end(key)
            return got
    try:
        rd = rawgate._noise_read(path, row, box_read=True)
    except rawgate.Unavailable as e:
        raise Off(str(e))
    got = dict(rd=rd, grey=None, reg=None)
    with _lock:
        _reads[key] = got
        while len(_reads) > MAX_READ:
            _reads.popitem(last=False)
    return got


def _grey(got, path, row):
    """(grey image, Rd origin (x, y) in image px, box in grey px, iso) of the RAW Box of the frame, made as
    rawgate.box_features makes it (Box Shrink plan and shared read of the scored reading); raises Off"""
    rd = got['rd']
    inf = rd['inf']
    box = rawgate._box(row)
    reg = rawgate.box_region(box, inf['crop'][2], inf['crop'][3])
    if reg is None:
        raise Off('the AF box is under 32 px a side after clipping')
    Rd, _ib, bx = reg
    if got['grey'] is None:
        try:
            plan = rawgate.shrink_plan(rd['est'], rd['obv'], rd['box_read'])
            got['grey'] = rawcrop.box_grey(path, Rd, black=inf['black'], shrink=plan)
        except (rawgate.Unavailable, rawcrop.Unavailable) as e:
            raise Off(str(e))
    return got['grey'], (Rd[0], Rd[1]), bx, rawgate._f(row.get('iso'))


def _afbox(got, path, row):
    img, (ox, oy), bx, iso = _grey(got, path, row)
    m = heatlib_box.edge_map(img, bx, iso)
    t = m['tiles']
    rects = [
        [
            int(a['x0']) + ox,
            int(a['y0']) + oy,
            int(a['x1'] - a['x0']),
            int(a['y1'] - a['y0']),
            _r(a['value']) if a['qualified'] else None,
        ]
        for a in t
    ]
    return dict(
        kind='tiles',
        rects=rects,
        lo=0.0,
        hi=ES_HI,
        scored=_r(m['scored']['es_q75'], 4),
        info=f'{m["n_qualified"]} of {len(t)} tiles qualified; es_q75 {m["es_q75"]:.3f} (the scored value is their 75th percentile)',
        ms=m['ms'],
    )


def _rawnoise(got, path, row):
    img, (ox, oy), bx, iso = _grey(got, path, row)
    m = heatlib_box.noise_map(img, bx, iso)
    b = m['blocks']
    use = b[b['used'] != 0]
    return dict(
        kind='flat',
        size=heatlib_box.BLOCK,
        blocks=[[int(a['x0']) + ox, int(a['y0']) + oy] for a in use],
        info=f'{m["n_used"]} of {len(b)} blocks are flat and enter the noise sigma {m["noise_sigma"]:.3f}',
        scored=_r(m['scored'], 4),
        ms=m['ms'],
    )


def _origin(got):
    """(sensor x of the window, sensor y of the window, image px offset x, y) of the RAW read"""
    rd = got['rd']
    sx0, sy0 = rd['window'][:2]
    return sx0, sy0, sx0 - rd['inf']['crop'][0], sy0 - rd['inf']['crop'][1]


def _a_of(got, row):
    """the noise slope the row's scored RAW Detail uses (the Frame Noise chain); NaN if none. No fallback to the frame's
    raw own estimate, which may have failed the own_ok check"""
    a, _ = rawgate.noise_of(row)
    return a


def _rawdetail(got, path, row):
    rd = got['rd']
    inf = rd['inf']
    sx0, sy0, ix, iy = _origin(got)
    a = _a_of(got, row)
    if not (math.isfinite(a) and a > 0):
        raise Off('the frame has no usable noise slope')
    m = heatlib_box.detail_map(
        rd['win'], inf['ph'], (sx0, sy0), inf['black'], rd['obv'], a, tile_px=DETAIL_TILE_PX
    )  # fmt: skip
    t = m['tiles']
    ny, nx = m['n_ty'], m['n_tx']
    # the fine band's density per unit of window energy: tiles of a clipped edge keep their weight
    dens = np.where(t['w2_share'] > 0, t['s_b2'] / np.maximum(t['w2_share'], 1e-30), 0.0)
    dens = np.maximum(dens, 0.0)
    hi = float(np.percentile(dens, 99)) if dens.size else 0.0
    v = np.clip(dens / hi, 0, 1) if hi > 0 else np.zeros_like(dens)
    return dict(
        kind='smooth',
        x=ix + int(t['x0'][0]) if len(t) else ix,
        y=iy + int(t['y0'][0]) if len(t) else iy,
        step=DETAIL_TILE_PX,
        nx=int(nx),
        ny=int(ny),
        w=int(m['width']),
        h=int(m['height']),
        v=[_r(x) for x in v],
        info=f'fine-band detail per tile of {DETAIL_TILE_PX} px; z_B2 {m["z_b2"]:.2f}, z_REF {m["z_ref"]:.2f}',
        ms=m['ms'],
    )


def _edgewidth(got, path, row):
    rd = got['rd']
    inf = rd['inf']
    a, _ = rawgate.noise_of(row)
    if not (math.isfinite(a) and a > 0):
        raise Off('the frame has no usable noise slope')
    sx0, sy0, ix, iy = _origin(got)
    m = heatlib_eg.heat_edge(rd['win'], inf['ph'], (sx0, sy0), a, rd['obv'], inf['black'], inf['white'])
    pts, blk = m['points'], m['blocks']
    solved = blk['status'] == 0
    keep = solved[pts['block']] if len(pts) else np.zeros(0, bool)  # dots of unsolved blocks are not drawn
    pts = pts[keep]
    k = max(1, -(-len(pts) // MAX_DOTS))
    pts = pts[::k]
    bp = m['block_px']
    return dict(
        kind='dots',
        state=m['state'],
        px=(pts['x'] + ix).tolist(),
        py=(pts['y'] + iy).tolist(),
        pb=pts['block'].tolist(),
        bx=(blk['x0'] + ix).tolist(),
        by=(blk['y0'] + iy).tolist(),
        bs=blk['status'].tolist(),
        bv=[_r(v) if s == 0 else None for v, s in zip(blk['log2_s'], blk['status'])],
        size=int(bp),
        lo=EDGE_LO,
        hi=EDGE_HI,
        stride=k,
        info=f'edge state {m["state"]}, {m["core"]} edge px, {m["n_blocks"]} blocks'
        + (f', width s {m["s_hat"]:.2f} px' if m['s_hat'] is not None else ''),
        ms=m['ms'],
    )


def _greendetail(path, ab, reg, ref, geom):
    """the signed gain / loss tiles of the frame's registered Green Detail crop against the burst reference's: reg is the
    frame's regdetail entry (x0, y0 of the crop, sensor px), ab its noise line (a, b), ref dict(path, entry, ab) of the burst
    reference"""
    cl, ct = geom
    mine = _gd_tiles(path, reg, ab)
    base = mine if ref['path'] == path else _gd_tiles(ref['path'], ref['entry'], ref['ab'])
    if mine['state'] != 'ok' or base['state'] != 'ok':
        raise Off(
            'Green Detail has no reading on this frame or on the reference (%s / %s)' % (mine['state'], base['state'])
        )
    a, b = mine['tile'], base['tile']
    if a.shape != b.shape:
        raise Off('the frame and the reference crops differ in size')
    ok = (a['counted'] != 0) & (b['counted'] != 0) & (a['n'] > 128) & (b['n'] > 128)
    d = np.where(ok, a['gd'] - b['gd'], np.nan)
    fin = np.abs(d[np.isfinite(d)])
    vmax = float(np.percentile(fin, 95)) if fin.size else 0.0
    ny, nx = d.shape
    ox, oy = mine['origin']
    wx, wy = mine['window']
    return dict(
        kind='delta',
        x=int(wx + ox - cl),
        y=int(wy + oy - ct),
        step=int(heatlib_eg.TILE_PX * 2),
        nx=int(nx),
        ny=int(ny),
        v=[_r(x) for x in d.ravel()],
        vmax=_r(vmax, 4),
        gd_z=_r(mine['gd_z'], 4),
        ref_gd_z=_r(base['gd_z'], 4),
        info=f'{int(ok.sum())} of {d.size} tiles counted on both frames; gain minus loss against the burst reference, tile Green Detail',
        ms=mine['ms'] + (0 if base is mine else base['ms']),
    )


_gd = collections.OrderedDict()  # (path, x0, y0) -> tiles dict of heat_green (the reference's is shared by its burst)


def _gd_tiles(path, ent, ab):
    """heat_green of the registered crop of a regdetail entry (its x0, y0 sensor px) with the frame's noise line ab = (a, b), the window the
    scored reading decodes (regdetail.region_gd): dict(state, tile, origin, window (sensor x, y of the window), ms)"""
    key = (path, int(ent['x0']), int(ent['y0']), float(ab[0]), float(ab[1]))
    with _lock:
        if key in _gd:
            _gd.move_to_end(key)
            return _gd[key]
    inf = rawcrop.info(path, measure=True)
    x0, y0 = int(ent['x0']) & ~1, int(ent['y0']) & ~1
    wx, wy = x0 - regdetail.MARGIN, y0 - regdetail.MARGIN
    t0 = time.perf_counter()
    win = regdetail.window(path, wx, wy, regdetail.CROP + 2 * regdetail.MARGIN)
    g = heatlib_eg.heat_green(
        win, inf['ph'], (wx, wy), inf['black'], float(ab[0]), float(ab[1]), inf['white'], regdetail.MARGIN // 2
    )
    out = dict(
        state=g['state'],
        tile=g['tile'],
        origin=g['origin'],
        window=(wx, wy),
        gd_z=g['gd_z'],
        ms=1e3 * (time.perf_counter() - t0),
    )
    with _lock:
        _gd[key] = out
        while len(_gd) > 2 * MAX_READ:
            _gd.popitem(last=False)
    return out


def build(rid, key, path, row, ab=None, reg=None, ref=None):
    """the heat of row rid of the frame at path -> dict(ok True, id, kind, ...) (module docstring) or dict(ok False, why).
    key: the frame's cache key (file signature); row: the stored analysis row (af_boxes, iso, the RAW fields); fr: the
    ab: the frame's noise line (raw_a_used, raw_bg) or None; reg: the frame's regdetail entry or None; ref: dict(path,
    entry, ab) of the burst reference (the entry with ref 1) or None. Replies are kept in memory for MAX_HEAT (frame, row) pairs. A row without heat, a missing
    export or a frame the reading cannot read gives ok False with the reason; nothing is raised"""
    if rid not in ROWS:
        return dict(ok=False, why='this row has no heat')
    ck = (key, rid)
    with _lock:
        got = _heat.get(ck)
        if got is not None:
            _heat.move_to_end(ck)
            return got
    ok, why = available()
    if not ok:
        return dict(ok=False, why=why)
    t0 = time.perf_counter()
    try:
        if rid == 'bandladder':
            inf = 'outline only, no heat'
            if reg and reg.get('bl_e'):
                eb = reg['bl_e']
                inf = 'Octaves E0..E4: ' + ' · '.join(f'{float(v):.2e}' for v in eb)
            out = dict(kind='outline', info=inf, ms=0.0)
        elif rid == 'resfilm':
            inf = 'outline only, no heat'
            if reg and reg.get('rf_score') is not None:
                inf = f"ResFiLM-Nano: score {reg['rf_score']:.3f} · delta {reg['rf_delta']:+.3f} · rank #{reg['rf_rank'] + 1}"
            out = dict(kind='outline', info=inf, ms=0.0)
        elif rid == 'greendetail':
            if not (reg and reg.get('ok') and reg.get('x0') is not None):
                raise Off('the frame is not registered to its burst')
            if not (ref and ref.get('entry')):
                raise Off('the burst has no reference frame')
            inf = rawcrop.info(path, measure=False)
            iso_val = float(row.get('iso') or 1600.0)
            if not (math.isfinite(iso_val) and iso_val > 0):
                iso_val = 1600.0

            def _clean_ab(p_ab):
                if not p_ab:
                    a_v = iso_val * framenoise.DEFAULT_SLOPE_FACTOR
                    return (a_v, framenoise.fallback_read_variance(iso_val, a=a_v))
                a_v = (
                    p_ab[0]
                    if (p_ab[0] is not None and math.isfinite(p_ab[0]) and p_ab[0] > 0)
                    else iso_val * framenoise.DEFAULT_SLOPE_FACTOR
                )
                b_v = (
                    p_ab[1]
                    if (p_ab[1] is not None and math.isfinite(p_ab[1]) and p_ab[1] > 0)
                    else framenoise.fallback_read_variance(iso_val, a=a_v)
                )
                return (a_v, b_v)

            ab = _clean_ab(ab)
            ref_ab = _clean_ab(ref.get('ab'))
            ref['ab'] = ref_ab
            out = _greendetail(path, ab, reg, ref, (inf['crop'][0], inf['crop'][1]))
        else:
            if not str(path).lower().endswith('.cr3'):
                raise Off('the heat needs the RAW of a CR3')
            got = _read(key, path, row)
            cl, ct = got['rd']['inf']['crop'][:2]
            fn = dict(afbox=_afbox, rawdetail=_rawdetail, edgewidth=_edgewidth, rawnoise=_rawnoise)[rid]
            out = fn(got, path, row)
            out.update(crop_left=int(cl), crop_top=int(ct))
        out.update(ok=True, id=rid, total_ms=round(1e3 * (time.perf_counter() - t0), 1))
        out['ms'] = _r(out.get('ms'), 2)
    except Off as e:
        return dict(ok=False, why=str(e))
    except Exception as e:  # noqa: BLE001 - a display map: any failure is a reason on the page, never a server error
        return dict(ok=False, why=f'{type(e).__name__}: {e}')
    with _lock:
        _heat[ck] = out
        while len(_heat) > MAX_HEAT:
            _heat.popitem(last=False)
    return out
