# SPDX-License-Identifier: GPL-3.0-or-later
"""The three Heat Box exports of sharplib (include/sharp/heatbox.h, struct ids 44, 45, 46): the tiles behind the scored
AF Box Edges (es_q75), RAW Detail (lum_r2post, lum_z2_log10) and RAW Noise (noise_sigma, stored as rb_sn) readings,
for a Library View heat map. Each call runs the scored arithmetic of the library on the same input and returns what the
scalar is made of: edge_map the tiles of the legacy offset-0 grid with their values, detail_map the tile sums of the
REF and B2 cross-spectrum (they add up to the scored band sums), noise_map the 16 px blocks of the noise reading.
There is no numpy fallback and no surrogate: a libsharp without the exports (or none) leaves `available()` False with
the reason in `reason`. The library is loaded through field/cppbox.py, like field/rgdlib.py."""

import ctypes
import math

import numpy as np

from field import cppbox, imgapi, rawfeat_cpp

_d = ctypes.c_double
EDGES_STRUCT_ID = 44  # SHARP_STRUCT_HEATBOX_EDGES of include/sharp/core.h
DETAIL_STRUCT_ID = 45  # SHARP_STRUCT_HEATBOX_DETAIL
NOISE_STRUCT_ID = 46  # SHARP_STRUCT_HEATBOX_NOISE
VERSION = 1  # SHARP_HEATBOX_VERSION
BLOCK = 16  # px side of a noise block

_lib = None
_tried = False
reason = ''  # why available() is False ('' when it is True)

# element layouts of the caller-owned tile buffers (include/sharp/heatbox.h), as numpy dtypes
EDGE_TILE = np.dtype(
    [
        ('x0', '<i4'),
        ('y0', '<i4'),
        ('x1', '<i4'),
        ('y1', '<i4'),
        ('ncand', '<i4'),
        ('nsel', '<i4'),
        ('qualified', '<i4'),
        ('value', '<f4'),
    ]
)
DETAIL_TILE = np.dtype(
    [('x0', '<i4'), ('y0', '<i4'), ('x1', '<i4'), ('y1', '<i4'), ('s_b2', '<f8'), ('s_ref', '<f8'), ('w2_share', '<f8')]
)
NOISE_BLOCK = np.dtype(
    [
        ('x0', '<i4'),
        ('y0', '<i4'),
        ('used', '<i4'),
        ('clipped', '<i4'),
        ('sigma', '<f4'),
        ('range', '<f4'),
        ('grey', '<f4'),
    ]
)


class _EdgeTile(ctypes.Structure):
    """sharp_heatbox_edge_tile of include/sharp/heatbox.h"""

    _fields_ = [(n, ctypes.c_int32) for n in ('x0', 'y0', 'x1', 'y1', 'ncand', 'nsel', 'qualified')] + [
        ('value', ctypes.c_float)
    ]


class _DetailTile(ctypes.Structure):
    """sharp_heatbox_detail_tile"""

    _fields_ = [(n, ctypes.c_int32) for n in ('x0', 'y0', 'x1', 'y1')] + [
        (n, _d) for n in ('s_b2', 's_ref', 'w2_share')
    ]


class _NoiseBlock(ctypes.Structure):
    """sharp_heatbox_noise_block"""

    _fields_ = [(n, ctypes.c_int32) for n in ('x0', 'y0', 'used', 'clipped')] + [
        (n, ctypes.c_float) for n in ('sigma', 'range', 'grey')
    ]


class HeatEdges(ctypes.Structure):
    """sharp_heatbox_edges (SHARP_HEATBOX_VERSION 1)"""

    _fields_ = (
        [('version', ctypes.c_int)]
        + [(n, ctypes.c_int32) for n in ('n_tiles', 'n_qualified', 'tile_px', 'min_cand', 'min_edge_px')]
        + [
            (n, ctypes.c_float)
            for n in ('es_q50', 'es_q75', 'es_max', 'es_q50_scored', 'es_q75_scored', 'es_max_scored')
        ]
        + [('total_ms', _d), ('reserved', _d * 4)]
    )


class HeatDetail(ctypes.Structure):
    """sharp_heatbox_detail"""

    _fields_ = (
        [('version', ctypes.c_int)]
        + [(n, ctypes.c_int32) for n in ('width', 'height', 'tile_px', 'n_tx', 'n_ty', 'n_tiles')]
        + [(n, _d) for n in ('s_b2', 's_ref', 'n_b2', 'n_ref')]
        + [('mean', _d * 4), ('noise', _d * 4)]
        + [(n, _d) for n in ('a', 'w2', 'z_b2', 'z_ref', 'lum_r2post', 'lum_z2_log10', 'total_ms')]
        + [('reserved', _d * 4)]
    )


class HeatNoise(ctypes.Structure):
    """sharp_heatbox_noise"""

    _fields_ = (
        [('version', ctypes.c_int)]
        + [(n, ctypes.c_int32) for n in ('blocks_x', 'blocks_y', 'n_blocks', 'n_used', 'origin_x', 'origin_y')]
        + [(n, ctypes.c_float) for n in ('range_thr', 'noise_sigma', 'noise_sigma_scored')]
        + [('total_ms', _d), ('reserved', _d * 4)]
    )


def _load():
    """the library with the three exports bound, or None (reason says why)"""
    global _lib, _tried, reason
    if _tried:
        return _lib
    _tried = True
    try:
        lib = cppbox.load()
    except Exception as e:  # noqa: BLE001 - any loader failure means: the heat maps are off
        reason = f'libsharp load failed: {e}'
        return None
    if lib is None:
        reason = f'libsharp not available: {cppbox.error}'
        return None
    for name in ('sharp_heatbox_edge_map', 'sharp_heatbox_detail_map', 'sharp_heatbox_noise_map'):
        if not hasattr(lib, name):
            reason = f'{cppbox.path} has no {name} (a library from before the Heat Box maps)'
            return None
    try:
        imgapi.check_struct(lib, 'sharp', EDGES_STRUCT_ID, HeatEdges)
        imgapi.check_struct(lib, 'sharp', DETAIL_STRUCT_ID, HeatDetail)
        imgapi.check_struct(lib, 'sharp', NOISE_STRUCT_ID, HeatNoise)
        for st, nm in ((_EdgeTile, 'edge'), (_DetailTile, 'detail'), (_NoiseBlock, 'noise')):
            want = {'edge': EDGE_TILE, 'detail': DETAIL_TILE, 'noise': NOISE_BLOCK}[nm].itemsize
            if ctypes.sizeof(st) != want:
                raise imgapi.ImgError(imgapi.IC_E_ARG, f'{nm} tile layout differs from its numpy dtype')
        P, i32 = ctypes.POINTER, ctypes.c_int32
        lib.sharp_heatbox_edge_map.restype = i32
        lib.sharp_heatbox_edge_map.argtypes = [
            P(imgapi.IcImage), P(imgapi.IcBox), ctypes.c_float, P(HeatEdges), P(_EdgeTile), i32,
        ]  # fmt: skip
        lib.sharp_heatbox_noise_map.restype = i32
        lib.sharp_heatbox_noise_map.argtypes = [
            P(imgapi.IcImage), P(imgapi.IcBox), ctypes.c_float, P(HeatNoise), P(_NoiseBlock), i32,
        ]  # fmt: skip
        lib.sharp_heatbox_detail_map.restype = i32
        lib.sharp_heatbox_detail_map.argtypes = [
            P(imgapi.IcImage), i32, _d * 4, _d * 4, _d, P(rawfeat_cpp._Noise), i32, P(HeatDetail), P(_DetailTile), i32,
        ]  # fmt: skip
    except (OSError, AttributeError, imgapi.ImgError) as e:
        reason = f'{cppbox.path}: {e}'
        return None
    _lib, reason = lib, ''
    return lib


def available():
    """libsharp loaded with the three Heat Box exports and struct sizes that match"""
    return _load() is not None


def _need():
    lib = _load()
    if lib is None:
        raise imgapi.ImgError(imgapi.IC_E_ARG, reason or 'no Heat Box exports')
    return lib


def _iso(iso):
    return float(iso) if iso is not None and math.isfinite(float(iso)) else 0.0


def _call_sized(fn, ptr_type, dtype, guess, rc_name):
    """run fn(buffer pointer, capacity) with a buffer of `guess` elements; when the library says the buffer was short
    (IC_E_ARG with the count it needs set), run once more with the exact size. fn returns (rc, count_needed). Returns
    (rc, buffer, count)"""
    cap = max(int(guess), 1)
    for _ in range(2):
        buf = np.zeros(cap, dtype)
        rc, n = fn(buf.ctypes.data_as(ptr_type), cap)
        if rc == imgapi.IC_E_ARG and n > cap:
            cap = n
            continue
        return rc, buf, n
    return rc, buf, n


def edge_map(img, box, iso):
    """AF Box Edges of the 2-D uint8 grey image img in box (x0, y0, x1, y1, img pixels; as cppbox.measure_u8: the library
    analyses the box plus 32 px, clipped to img). Returns dict(tiles (numpy EDGE_TILE array, one per tile of the
    offset-0 grid, rectangles in img pixels, value NaN unless qualified), es_q50, es_q75, es_max (recomputed from the
    tiles), scored (dict of the same three from the kernel call), n_qualified, tile_px, min_cand, min_edge_px, ms);
    raises ImgError (E_SMALL: box under 32 px a side)"""
    lib = _need()
    im, _keep = cppbox._grey_view(img, 'edge_map')
    bx = imgapi.box_of(box)
    out = HeatEdges()

    def run(p, cap):
        rc = lib.sharp_heatbox_edge_map(ctypes.byref(im), ctypes.byref(bx), _iso(iso), ctypes.byref(out), p, cap)
        return rc, out.n_tiles

    w, h = max(int(box[2]) - int(box[0]), 1) + 64, max(int(box[3]) - int(box[1]), 1) + 64
    rc, buf, n = _call_sized(run, ctypes.POINTER(_EdgeTile), EDGE_TILE, (w // 160 + 2) * (h // 160 + 2), 'edge_map')
    imgapi.check(lib, 'sharp', rc, 'sharp_heatbox_edge_map')
    return dict(
        tiles=buf[:n],
        es_q50=out.es_q50,
        es_q75=out.es_q75,
        es_max=out.es_max,
        scored=dict(es_q50=out.es_q50_scored, es_q75=out.es_q75_scored, es_max=out.es_max_scored),
        n_qualified=out.n_qualified,
        tile_px=out.tile_px,
        min_cand=out.min_cand,
        min_edge_px=out.min_edge_px,
        ms=out.total_ms,
    )


def noise_map(img, box, iso):
    """RAW Noise blocks of the 2-D uint8 grey image img in box (as edge_map). Returns dict(blocks (numpy NOISE_BLOCK
    array, row-major, x0 / y0 in img pixels, `used` = enters noise_sigma, `clipped`), blocks_x, blocks_y, n_used,
    range_thr, noise_sigma (recomputed from the used blocks), scored (the kernel call's noise_sigma, the stored
    rb_sn), origin (x, y of the analysed region in img pixels), ms)"""
    lib = _need()
    im, _keep = cppbox._grey_view(img, 'noise_map')
    bx = imgapi.box_of(box)
    out = HeatNoise()

    def run(p, cap):
        rc = lib.sharp_heatbox_noise_map(ctypes.byref(im), ctypes.byref(bx), _iso(iso), ctypes.byref(out), p, cap)
        return rc, out.n_blocks

    w, h = max(int(box[2]) - int(box[0]), 1) + 64, max(int(box[3]) - int(box[1]), 1) + 64
    rc, buf, n = _call_sized(
        run, ctypes.POINTER(_NoiseBlock), NOISE_BLOCK, (w // BLOCK + 2) * (h // BLOCK + 2), 'noise_map'
    )
    imgapi.check(lib, 'sharp', rc, 'sharp_heatbox_noise_map')
    return dict(
        blocks=buf[:n],
        blocks_x=out.blocks_x,
        blocks_y=out.blocks_y,
        n_used=out.n_used,
        range_thr=out.range_thr,
        noise_sigma=out.noise_sigma,
        scored=out.noise_sigma_scored,
        origin=(out.origin_x, out.origin_y),
        ms=out.total_ms,
    )


def detail_map(win, ph, origin, black, ob, a, iso=1.0, tile_px=64):
    """RAW Detail tile sums of a uint16 Bayer mosaic window. win, ph, origin, black, ob as field/rawfeat_cpp.lum_features
    (ob: the four read-noise variances), a: the frame's noise slope (a one-entry table at `iso` makes the library's
    a(ISO) equal a), tile_px: even tile side in sensor px (>= 8). Returns dict(tiles (numpy DETAIL_TILE array, row-major
    from the window's top-left, rectangles in window pixels), n_tx, n_ty, s_b2 / s_ref (the sums of all tiles = the
    scored band sums), n_b2, n_ref, mean, noise, w2, z_b2, z_ref, lum_r2post, lum_z2_log10 (the scored formulas on those
    sums, double precision, no Diffraction Correction), width, height, ms); raises ImgError (E_SMALL: window under 8 x 8)"""
    lib = _need()
    v = rawfeat_cpp._u16_view(win)
    if v is None:
        raise imgapi.ImgError(imgapi.IC_E_ARG, 'detail_map needs a 2-D uint16 mosaic')
    _mosaic, im = v
    tab, _keep = rawfeat_cpp.noise_table(a)
    blk = np.broadcast_to(np.asarray(black, float), (4,))
    obv = list(ob) if np.ndim(ob) == 1 and len(ob) == 4 else rawfeat_cpp.ob_variances(ob, ph, origin)
    H, W = _mosaic.shape
    cap = ((W & ~1) + tile_px - 1) // tile_px * (((H & ~1) + tile_px - 1) // tile_px)
    buf = np.zeros(max(cap, 1), DETAIL_TILE)
    out = HeatDetail()
    rc = lib.sharp_heatbox_detail_map(
        ctypes.byref(im),
        rawfeat_cpp._cfa(ph, origin),
        (_d * 4)(*blk),
        (_d * 4)(*(float(x) for x in obv)),
        float(iso),
        ctypes.byref(tab),
        int(tile_px),
        ctypes.byref(out),
        buf.ctypes.data_as(ctypes.POINTER(_DetailTile)),
        int(buf.size),
    )
    imgapi.check(lib, 'sharp', rc, 'sharp_heatbox_detail_map')
    return dict(
        tiles=buf[: out.n_tiles],
        n_tx=out.n_tx,
        n_ty=out.n_ty,
        s_b2=out.s_b2,
        s_ref=out.s_ref,
        n_b2=out.n_b2,
        n_ref=out.n_ref,
        mean=list(out.mean),
        noise=list(out.noise),
        w2=out.w2,
        z_b2=out.z_b2,
        z_ref=out.z_ref,
        lum_r2post=out.lum_r2post,
        lum_z2_log10=out.lum_z2_log10,
        width=out.width,
        height=out.height,
        ms=out.total_ms,
    )
