# SPDX-License-Identifier: GPL-3.0-or-later
"""The two sharplib heat exports of the Library View heatmaps for RAW Edge Width and Green Detail:
sharp_raw_mosaic_heat_edge (include/sharp/heatedge.h: the core edge px and the 16 x 16 plane-px blocks behind the scalar)
and sharp_raw_mosaic_heat_green (include/sharp/heatgreen.h: the per-tile sums behind Green Detail). Both run the scored
sharplib code with a trace on, so the scalars they return equal the scored ones bit for bit. There is no numpy fallback
(the heat must show what the library measured): a libsharp without the exports, or none, leaves `available()` False with
the reason in `reason`, and the heat is unavailable. The library is loaded through field/cppbox.py, like field/rgdlib.py."""

import ctypes

import numpy as np

from field import imgapi, rawfeat_cpp

_d = ctypes.c_double
HE_STRUCT_ID = 47  # SHARP_STRUCT_HEAT_EDGE of include/sharp/core.h
HG_STRUCT_ID = 48  # SHARP_STRUCT_HEAT_GREEN
HE_VERSION = 1  # SHARP_HEATEDGE_VERSION
HG_VERSION = 1  # SHARP_HEATGREEN_VERSION
BLOCK_PX = 32  # side of an edge block in sensor px (16 plane px)
TILE_PX = 16  # side of a Green Detail tile in plane px (32 sensor px)
EDGE_STATES = ('none', 'texture', 'edge', 'lowsnr')  # SHARP_EDGE_* in order
GD_OK = 0  # SHARP_GD_OK: gd_z is valid
GD_STATES = ('ok', 'no_model', 'few_tiles')  # SHARP_GD_* in order

_lib = None
_tried = False
reason = ''  # why available() is False ('' when it is True)

# numpy mirrors of the output element structs (packed as the C structs: no padding is needed, every field aligns)
POINT_DTYPE = np.dtype([('x', '<i4'), ('y', '<i4'), ('block', '<i4')])  # sharp_heat_edge_point
BLOCK_DTYPE = np.dtype(  # sharp_heat_edge_block
    [('x0', '<i4'), ('y0', '<i4'), ('band_px', '<i4'), ('status', '<i4'), ('log2_s', '<f8'), ('p', '<f8'),
     ('energy', '<f8', (3,))]
)  # fmt: skip
TILE_DTYPE = np.dtype(  # sharp_heat_green_tile
    [('e', '<f8'), ('var', '<f8'), ('gd', '<f8'), ('n', '<i4'), ('counted', '<i4')]
)  # fmt: skip


class HeatEdgePoint(ctypes.Structure):
    """sharp_heat_edge_point of include/sharp/heatedge.h"""

    _fields_ = [('x', ctypes.c_int32), ('y', ctypes.c_int32), ('block', ctypes.c_int32)]


class HeatEdgeBlock(ctypes.Structure):
    """sharp_heat_edge_block of include/sharp/heatedge.h"""

    _fields_ = [
        ('x0', ctypes.c_int32),
        ('y0', ctypes.c_int32),
        ('band_px', ctypes.c_int32),
        ('status', ctypes.c_int32),
        ('log2_s', _d),
        ('p', _d),
        ('energy', _d * 3),
    ]


class HeatEdge(ctypes.Structure):
    """sharp_heat_edge of include/sharp/heatedge.h (SHARP_HEATEDGE_VERSION 1)"""

    _fields_ = [
        ('version', ctypes.c_int),
        ('state', ctypes.c_int),
        ('core', ctypes.c_int),
        ('zone_px', ctypes.c_int),
        ('sat_px', ctypes.c_int),
        ('blocks', ctypes.c_int),
        ('points_written', ctypes.c_int),
        ('blocks_written', ctypes.c_int),
        ('origin_x', ctypes.c_int),
        ('origin_y', ctypes.c_int),
        ('block_px', ctypes.c_int),
        ('pad', ctypes.c_int),
        ('share', _d),
        ('x_e', _d),
        ('s_hat', _d),
        ('se', _d),
        ('p', _d),
        ('t', _d),
        ('total_ms', _d),
        ('reserved', _d * 4),
    ]


class HeatGreenTile(ctypes.Structure):
    """sharp_heat_green_tile of include/sharp/heatgreen.h"""

    _fields_ = [('e', _d), ('var', _d), ('gd', _d), ('n', ctypes.c_int32), ('counted', ctypes.c_int32)]


class HeatGreen(ctypes.Structure):
    """sharp_heat_green of include/sharp/heatgreen.h (SHARP_HEATGREEN_VERSION 1)"""

    _fields_ = [
        ('version', ctypes.c_int),
        ('state', ctypes.c_int),
        ('tiles', ctypes.c_int),
        ('tiles_total', ctypes.c_int),
        ('ny', ctypes.c_int),
        ('nx', ctypes.c_int),
        ('tiles_written', ctypes.c_int),
        ('origin_x', ctypes.c_int),
        ('origin_y', ctypes.c_int),
        ('margin', ctypes.c_int),
        ('tile_px', ctypes.c_int),
        ('pad', ctypes.c_int),
        ('gd_z', _d),
        ('e_s', _d),
        ('var_hp', _d),
        ('ok_share', _d),
        ('total_ms', _d),
        ('reserved', _d * 4),
    ]


def _load():
    """libsharp with both heat exports and matching struct sizes, or None (reason says why)"""
    global _lib, _tried, reason
    if _tried:
        return _lib
    _tried = True
    try:
        from field import cppbox

        lib = cppbox.load()
    except Exception as e:  # noqa: BLE001 - any loader failure means: no heat
        reason = f'libsharp load failed: {e}'
        return None
    if lib is None:
        reason = f'libsharp not available: {cppbox.error}'
        return None
    for name in ('sharp_raw_mosaic_heat_edge', 'sharp_raw_mosaic_heat_green'):
        if not hasattr(lib, name):
            reason = f'{cppbox.path} has no {name} (a library from before the Edge Width and Green Detail heat)'
            return None
    try:
        imgapi.check_struct(lib, 'sharp', HE_STRUCT_ID, HeatEdge)
        imgapi.check_struct(lib, 'sharp', HG_STRUCT_ID, HeatGreen)
        for dt, cls in ((POINT_DTYPE, HeatEdgePoint), (BLOCK_DTYPE, HeatEdgeBlock), (TILE_DTYPE, HeatGreenTile)):
            if dt.itemsize != ctypes.sizeof(cls):
                raise imgapi.ImgError(
                    imgapi.IC_E_ARG, f'{cls.__name__}: numpy size {dt.itemsize}, ctypes {ctypes.sizeof(cls)}'
                )
        P, i32, d4 = ctypes.POINTER, ctypes.c_int32, _d * 4
        lib.sharp_raw_mosaic_heat_edge.restype = i32
        lib.sharp_raw_mosaic_heat_edge.argtypes = [
            P(imgapi.IcImage), i32, d4, d4, _d, _d, P(HeatEdgePoint), i32, P(HeatEdgeBlock), i32, P(HeatEdge),
        ]  # fmt: skip
        lib.sharp_raw_mosaic_heat_green.restype = i32
        lib.sharp_raw_mosaic_heat_green.argtypes = [
            P(imgapi.IcImage), i32, d4, _d, _d, _d, i32, P(HeatGreenTile), i32, P(HeatGreen),
        ]  # fmt: skip
    except (OSError, AttributeError, imgapi.ImgError) as e:
        reason = f'{cppbox.path}: {e}'
        return None
    _lib, reason = lib, ''
    return lib


def available():
    """libsharp loaded with both heat exports and struct sizes that match"""
    return _load() is not None


def _plane_shape(win):
    """(h, w) of a green plane of a mosaic window: (height / 2 - 1) x (width / 2 - 1) samples"""
    return (win.shape[0] & ~1) // 2 - 1, (win.shape[1] & ~1) // 2 - 1


def _mosaic(win):
    """win as a 2-D uint16 array with unit column stride (a copy only when it has to be)"""
    win = np.asarray(win)
    if win.strides[1] != win.itemsize:
        win = np.ascontiguousarray(win)
    return win


def heat_edge(win, ph, origin, a, obv, black, white):
    """RAW Edge Width heat of a uint16 Bayer mosaic window through sharp_raw_mosaic_heat_edge. win: 2-D uint16 (the
    sensor window the scored reading used); ph, origin: the CFA phase (rawcrop.info()['ph']) and the window's (x, y)
    on the sensor; a: the shot slope; obv: read variances in plane order R, G1, G2, B; black: levels in the same order;
    white: the white level. Returns dict(state ('none', 'texture', 'edge', 'lowsnr'), core, zone, sat, n_blocks, share, x_E,
    s_hat, se, p, t (None where the library gives NaN), points (structured array POINT_DTYPE: x, y sensor px in the
    window, block index), blocks (structured array BLOCK_DTYPE: x0, y0 sensor px in the window of the 32 px block,
    band_px, status 0 solved or 1 not, log2_s, p, energy[3]), origin (x, y of the G1 sample of plane px (0, 0)),
    block_px, ms); raises ImgError on a bad call or when the heat is unavailable. A block's value is the width of the
    block's mixed edges, not of one px"""
    lib = _load()
    if lib is None:
        raise imgapi.ImgError(imgapi.IC_E_ARG, reason)
    win = _mosaic(win)
    im = imgapi.view(win, imgapi.IC_CFA_RGGB)[0]
    ph_, pw_ = _plane_shape(win)
    zone = max(ph_ - 16, 0) * max(pw_ - 16, 0)  # the core lies in the zone (the window less 8 plane px every side)
    nbk = ((ph_ + 15) // 16) * ((pw_ + 15) // 16)  # blocks of the plane grid
    pts = np.empty(zone, POINT_DTYPE)
    blk = np.empty(nbk, BLOCK_DTYPE)
    out = HeatEdge()
    d4 = _d * 4
    rc = lib.sharp_raw_mosaic_heat_edge(
        ctypes.byref(im),
        rawfeat_cpp._cfa(ph, origin),
        d4(*(float(x) for x in black)),
        d4(*(float(x) for x in obv)),
        float(a),
        float(white),
        pts.ctypes.data_as(ctypes.POINTER(HeatEdgePoint)),
        int(zone),
        blk.ctypes.data_as(ctypes.POINTER(HeatEdgeBlock)),
        int(nbk),
        ctypes.byref(out),
    )
    imgapi.check(lib, 'sharp', rc, 'sharp_raw_mosaic_heat_edge')
    ok = out.state in (1, 2)
    return dict(
        state=EDGE_STATES[out.state], core=out.core, zone=out.zone_px, sat=out.sat_px, n_blocks=out.blocks,
        share=out.share, x_E=out.x_e if ok else None, s_hat=out.s_hat if ok else None, se=out.se if ok else None,
        p=out.p if ok else None, t=None if out.t != out.t else out.t, points=pts[: out.points_written].copy(),
        blocks=blk[: out.blocks_written].copy(), origin=(out.origin_x, out.origin_y), block_px=out.block_px,
        ms=out.total_ms,
    )  # fmt: skip


def heat_green(win, ph, origin, black, a, b, white, margin):
    """Green Detail heat of a uint16 Bayer mosaic window through sharp_raw_mosaic_heat_green: the scored reading's
    per-tile sums on the interior grid. Arguments as rgdlib.green_detail. Returns dict(state ('ok', 'no_model',
    'few_tiles'), gd_z, E_S, var_hp (None unless ok), ok_share, tiles (counted), ny, nx, tile (structured array TILE_DTYPE
    of shape (ny, nx): e, var, gd (signed, NaN for a tile without clean px), n, counted), origin (x, y of the G1 sample of
    plane px (0, 0)), margin, ms). Tile (r, c) has its top-left G1 sample at the window position (2 (margin + 16 c) +
    origin_x, 2 (margin + 16 r) + origin_y) and spans 32 sensor px; the grids of two windows of one size and margin
    have one shape. Raises ImgError on a bad call or when the heat is unavailable"""
    lib = _load()
    if lib is None:
        raise imgapi.ImgError(imgapi.IC_E_ARG, reason)
    win = _mosaic(win)
    im = imgapi.view(win, imgapi.IC_CFA_RGGB)[0]
    ph_, pw_ = _plane_shape(win)
    ny, nx = max(ph_ - 2 * int(margin), 0) // TILE_PX, max(pw_ - 2 * int(margin), 0) // TILE_PX
    tiles = np.empty(ny * nx, TILE_DTYPE)
    out = HeatGreen()
    rc = lib.sharp_raw_mosaic_heat_green(
        ctypes.byref(im),
        rawfeat_cpp._cfa(ph, origin),
        (_d * 4)(*(float(x) for x in black)),
        float(a),
        float(b),
        float(white),
        int(margin),
        tiles.ctypes.data_as(ctypes.POINTER(HeatGreenTile)),
        int(tiles.size),
        ctypes.byref(out),
    )
    imgapi.check(lib, 'sharp', rc, 'sharp_raw_mosaic_heat_green')
    ok = out.state == GD_OK
    return dict(
        state=GD_STATES[out.state], gd_z=out.gd_z if ok else None, E_S=out.e_s if ok else None,
        var_hp=out.var_hp if ok else None, ok_share=out.ok_share, tiles=out.tiles, ny=out.ny, nx=out.nx,
        tile=tiles[: out.tiles_written].reshape(out.ny, out.nx).copy(), origin=(out.origin_x, out.origin_y),
        margin=out.margin, ms=out.total_ms,
    )  # fmt: skip
