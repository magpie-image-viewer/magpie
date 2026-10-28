# SPDX-License-Identifier: GPL-3.0-or-later
"""ctypes binding to the C++ sharpness library (libsharp, repository sharplib) for the cpp box backend.

Only what the backend needs: load the library once per process, and measure a box of a grey crop that
the caller already decoded (sharp_measure). The library's own ctypes wrapper (sharplib/python/
sharplib.py) is not imported, so a machine with only the binary (libsharp.so / sharp.dll) works.

The library is ABI 4 (include/sharp/core.h, imgcore types): load() refuses any other sharp_abi_version() and a
library whose sharp_struct_size() of a mirrored struct differs from the copy below (the other modules that
mirror structs check theirs with imgapi.check_struct). Every export returns an ic_status; images and boxes are
ic_image and ic_box (field/imgapi.py). The debug API ("what the library sees", sharp_measure_debug) is optional:
has_debug() is False when the export is missing. Search order: boxbackend.sharplib_candidates() (MAGPIE_SHARPLIB,
else ../sharplib/build and build/Release next to this repository).
"""

import ctypes, math, os

from field import imgapi

VERSION = 4  # sharp_abi_version() this binding is written for
# level_name of the library's integer level code; code 1 is the library's own 'soft', read as unsure (the soft level was dropped 2026-10-15)
LEVELS = ('nodata', 'unsure', 'unsure', 'likely', 'sharp', 'noedge', 'wrongpart')
ERRORS = {
    -1: 'bad argument',
    -2: 'out of memory',
    -3: 'box too small',
    -4: 'I/O error',
    -5: 'bad format',
    -6: 'decode error',
    -7: 'internal error',
}
E_SMALL = imgapi.IC_E_SMALL

_i, _f = ctypes.c_int, ctypes.c_float
_FIELDS = [
    ('version', _i),
    ('crop_w', _i),
    ('crop_h', _i),
    ('box', _i * 4),
    ('noise_sigma', _f),
    ('es_q50', _f),
    ('es_q75', _f),
    ('es_max', _f),
    ('tiles', _i),
    ('tiles_total', _i),
    ('edge_px', _i),
    ('hf_snr', _f),
    ('hp_snr', _f),
    ('band_energy', _f),
    ('hp_energy', _f),
    ('ob_med', _f),
    ('ob_q25', _f),
    ('ob_q75', _f),
    ('ob_n', _i),
    ('ob_cand', _i),
    ('p_sharp', _f),
    ('level', _i),
    ('ms', _f),
    ('noise_ref', _f),
    ('es_n50', _f),
    ('es_n75', _f),
    ('tiles_n', _i),
    ('hf_n', _f),
    ('hp_n', _f),
    ('es_c50', _f),
    ('es_c75', _f),
    ('tiles_c', _i),
    ('tx', _f),
    ('tx_ok', _i),
    ('tx_s', _f),
    ('p_tex', _f),
]


class Features(ctypes.Structure):
    _fields_ = _FIELDS

    def as_dict(self):
        d = {n: (tuple(getattr(self, n)) if n == 'box' else getattr(self, n)) for n, _ in _FIELDS}
        d['level_name'] = LEVELS[self.level] if 0 <= self.level < len(LEVELS) else '?'
        return d


class Model(ctypes.Structure):
    _fields_ = [
        ('b0', _f),
        ('b_es', _f),
        ('b_hf', _f),
        ('b_hp', _f),
        ('b_ob', _f),
        ('b_iso', _f),
        ('ob_missing', _f),
        ('t_sharp', _f),
        ('t_likely', _f),
        ('t_unsure', _f),
        ('ob_soft', _f),
        ('ob_min_n', _i),
        ('kind', _i),
        ('b_es2', _f),
    ]


class SharpEyeResult(ctypes.Structure):
    _fields_ = [
        ('x', _f),
        ('y', _f),
        ('radius', _f),
        ('score', _f),
        ('glint_x', _f),
        ('glint_y', _f),
        ('has_glint', _i),
        ('contrast', _f),
    ]

    def as_dict(self):
        return {n: getattr(self, n) for n, _ in self._fields_}


class SharpHeadStepResult(ctypes.Structure):
    _fields_ = [
        ('dx', _f),
        ('dy', _f),
        ('dtheta', _f),
        ('dscale', _f),
        ('eye_x', _f),
        ('eye_y', _f),
        ('lk_residual', _f),
        ('eye_score', _f),
        ('is_occluded', _i),
    ]

    def as_dict(self):
        return {n: getattr(self, n) for n, _ in self._fields_}


class SharpPatchSaliencyResult(ctypes.Structure):
    _fields_ = [
        ('min_eigenvalue', _f),
        ('trace', _f),
        ('rms_contrast', _f),
        ('is_trackable', _i),
    ]

    def as_dict(self):
        return {n: getattr(self, n) for n, _ in self._fields_}


BLUR_MAX_KS = 24  # sharp_blur_params.ks capacity
BLUR_MAX_TILES = 16  # sharp_blur_result.cand capacity
BLUR_MAX_CAPPED = 256  # sharp_blur_result.capped capacity


class SharpBlurParams(ctypes.Structure):
    _fields_ = [
        ('n_ks', ctypes.c_int32),
        ('ks', ctypes.c_int32 * BLUR_MAX_KS),
        ('lag_full', ctypes.c_int32),
        ('tile_min', ctypes.c_int32),
        ('tile_max', ctypes.c_int32),
        ('work_max', ctypes.c_int32),
        ('pad', ctypes.c_int32),
        ('edge_min_floor', ctypes.c_int32),
        ('edge_min', ctypes.c_int32),
        ('min_tiles', ctypes.c_int32),
        ('max_tiles', ctypes.c_int32),
        ('slope_x', ctypes.c_double),
        ('gate_g', ctypes.c_double),
        ('noise_k', ctypes.c_double),
        ('d_min', ctypes.c_double),
        ('fit_tol', ctypes.c_double),
        ('top_q', ctypes.c_double),
        ('cal', ctypes.c_double * 3),
    ]


class SharpBlurTile(ctypes.Structure):
    _fields_ = [
        ('ty', ctypes.c_int32),
        ('tx', ctypes.c_int32),
        ('status', ctypes.c_int32),
        ('la', ctypes.c_double),
        ('lc', ctypes.c_double),
        ('u', ctypes.c_double),
        ('c', ctypes.c_double * 4),
    ]


class SharpBlurResult(ctypes.Structure):
    _fields_ = [
        ('scale', ctypes.c_int32),
        ('tile', ctypes.c_int32),
        ('tiles', ctypes.c_int32),
        ('grid', ctypes.c_int32),
        ('edge_poor', ctypes.c_int32),
        ('ox0', ctypes.c_int32),
        ('oy0', ctypes.c_int32),
        ('n_cand', ctypes.c_int32),
        ('n_capped', ctypes.c_int32),
        ('median', ctypes.c_int32),
        ('blur_px', ctypes.c_double),
        ('blur_dir', ctypes.c_double),
        ('blur_la', ctypes.c_double),
        ('blur_lc', ctypes.c_double),
        ('cand', SharpBlurTile * BLUR_MAX_TILES),
        ('capped', (ctypes.c_int32 * 2) * BLUR_MAX_CAPPED),
    ]


class SharpPatchStepResult(ctypes.Structure):
    _fields_ = [
        ('dx', _f),
        ('dy', _f),
        ('ncc', _f),
        ('psr', _f),
        ('fb_error', _f),
        ('is_valid', _i),
    ]

    def as_dict(self):
        return {n: getattr(self, n) for n, _ in self._fields_}


DEBUG_VERSION = 3
MAX_GRIDS = 16


class DebugTile(ctypes.Structure):
    _fields_ = [
        ('offset', _i),
        ('x0', _i),
        ('y0', _i),
        ('x1', _i),
        ('y1', _i),
        ('cand_c', _i),
        ('cand_n', _i),
        ('es_c', _f),
        ('es_n', _f),
    ]


class DebugPoint(ctypes.Structure):
    _fields_ = [('x', _f), ('y', _f), ('sigma', _f), ('weight', _f), ('ratio', _f), ('amp', _f), ('pass_', _i)]


_P = ctypes.POINTER


class Debug(ctypes.Structure):
    """sharp_debug of the library (include/sharp/debug.h, debug version 3); the buffers belong to the library"""

    _fields_ = [
        ('version', _i),
        ('isa', _i),
        ('x0', _i),
        ('y0', _i),
        ('w', _i),
        ('h', _i),
        ('box', _i * 4),
        ('crop', _P(_f)),
        ('noise_ref', _f),
        ('noise_sigma', _f),
        ('grain_energy', _f * 5),
        ('grain_measured', _f * 5),
        ('grain_limit', _f * 5),
        ('block', _i),
        ('blocks_x', _i),
        ('blocks_y', _i),
        ('block_sigma', _P(_f)),
        ('block_range', _P(_f)),
        ('block_grey', _P(_f)),
        ('block_used', _P(ctypes.c_uint8)),
        ('block_range_thr', _f),
        ('grain_w', _i),
        ('grain_h', _i),
        ('grain_sigma', _P(_f)),
        ('tile', _i),
        ('cell', _i),
        ('n_off', _i),
        ('offsets', _i * 8),
        ('es_c50_off', _f * 8),
        ('es_n50_off', _f * 8),
        ('tiles_c_off', _i * 8),
        ('tiles_n_off', _i * 8),
        ('n_tiles', _i),
        ('tiles', _P(DebugTile)),
        ('edge_c', _P(ctypes.c_uint8)),
        ('edge_n', _P(ctypes.c_uint8)),
        ('n_points', _i),
        ('points', _P(DebugPoint)),
        ('ob_amin', _f),
        ('ob_rstep', _f),
        ('tex_energy', _f * 3),
        ('tex_grain', _f * 3),
        ('tex_fallback', _i),
        ('model', Model),
        ('iso', _f),
        ('z', _f),
        ('t_b0', _f),
        ('t_es', _f),
        ('t_es2', _f),
        ('t_hf', _f),
        ('t_hp', _f),
        ('t_ob', _f),
        ('t_iso', _f),
        ('ob_imputed', _i),
        ('es', _f),
        ('es2', _f),
        ('hf', _f),
        ('hp', _f),
        ('features', Features),
        ('n_grid', _i),
        ('grid_x', _i * MAX_GRIDS),
        ('grid_y', _i * MAX_GRIDS),
        ('grid_es_c50', _f * MAX_GRIDS),
        ('grid_es_n50', _f * MAX_GRIDS),
        ('grid_tiles_c', _i * MAX_GRIDS),
        ('grid_tiles_n', _i * MAX_GRIDS),
    ]


_lib = None
path = None
error = ''
debug = False  # the loaded library has the debug API
jpeg_luma = False  # the loaded library has sharp_jpeg_luma
has_tile = False  # the loaded library has sharp_measure_tile
has_tiles = False  # the loaded library has sharp_measure_tiles (measure and the two-pass Box Edges in one pass)
has_tiles_nf = (
    False  # the loaded library has sharp_measure_tiles_nf (the two-pass Box Edges with the Noise Range Floor)
)
has_tone_m = False  # the loaded library has sharp_tone_m
has_blur = False  # the loaded library has sharp_blur_region
REQUIRED_EXPORTS = (
    'sharp_measure_tile',
    'sharp_measure_tiles_nf',
)  # exports whose values reach a stored reading or the score (two-pass Box Edges, merged32; its Noise Range Floor, merged34): a build without one is refused at
# start (boxbackend.probe_sharplib), because a fallback would store other values under the same cache keys; exports that only
# speed a step up or add a debug view (sharp_jpeg_luma, sharp_jpeg_decode, sharp_measure_debug) stay optional, probed with hasattr


def missing_exports(lib=None):
    """the names in REQUIRED_EXPORTS that the library handle lib (default: the loaded one) lacks; empty when it has them all"""
    lib = lib if lib is not None else _lib
    return [n for n in REQUIRED_EXPORTS if lib is None or not hasattr(lib, n)]


jpeg_decode_ok = False  # the loaded library has sharp_jpeg_decode


def load(candidates=None):
    """the library handle, loaded on the first call in this process (None when it cannot be loaded; `error`
    says why). candidates: files to try, default boxbackend.sharplib_candidates()"""
    global _lib, path, error
    if _lib is not None:
        return _lib
    if candidates is None:
        from field import boxbackend

        candidates = boxbackend.sharplib_candidates()
    tried = []
    for p in candidates:
        if not os.path.isfile(p):
            tried.append(p)
            continue
        try:
            lib = ctypes.CDLL(p)
            if not hasattr(lib, 'sharp_abi_version'):
                error = f'{p} is an older libsharp (no sharp_abi_version); this viewer needs ABI {VERSION}'
                return None
            lib.sharp_abi_version.restype = ctypes.c_int32
            v = int(lib.sharp_abi_version())
            if v != VERSION:
                error = f'{p} is libsharp ABI {v}; this viewer needs ABI {VERSION}'
                return None
            for sid, cls in ((1, Features), (2, Debug), (12, Model), (13, DebugTile), (14, DebugPoint)):
                imgapi.check_struct(lib, 'sharp', sid, cls)
            i32, vp, P = ctypes.c_int32, ctypes.c_void_p, ctypes.POINTER
            lib.sharp_last_error.restype = ctypes.c_char_p
            lib.sharp_measure.restype = i32
            lib.sharp_measure.argtypes = [P(imgapi.IcImage), P(imgapi.IcBox), ctypes.c_float, P(Features)]
            lib.sharp_get_isa.restype = i32
            lib.sharp_get_isa.argtypes = [P(i32)]
            lib.sharp_isa_name.restype = ctypes.c_char_p
            lib.sharp_isa_name.argtypes = [i32]
            jl = hasattr(lib, 'sharp_jpeg_luma')  # the fast grey crop decode
            if jl:
                lib.sharp_jpeg_luma.restype = i32
                lib.sharp_jpeg_luma.argtypes = [vp, ctypes.c_size_t, P(imgapi.IcBox), P(imgapi.IcImage)]
            jd = hasattr(lib, 'sharp_jpeg_decode')  # the cropped, scaled grey or RGB decode
            if jd:
                lib.sharp_jpeg_decode.restype = i32
                lib.sharp_jpeg_decode.argtypes = [vp, ctypes.c_size_t, P(imgapi.IcBox), i32, P(imgapi.IcImage)]
            tl = hasattr(lib, 'sharp_measure_tile')  # measure with a chosen tile size (two-pass Box Edges)
            if tl:
                lib.sharp_measure_tile.restype = i32
                lib.sharp_measure_tile.argtypes = lib.sharp_measure.argtypes[:3] + [i32, P(Features)]
            tls = hasattr(lib, 'sharp_measure_tiles')  # measure plus es_q75 at several tile sizes in one pass
            if tls:
                lib.sharp_measure_tiles.restype = i32
                lib.sharp_measure_tiles.argtypes = lib.sharp_measure.argtypes[:3] + [
                    P(i32),
                    i32,
                    P(Features),
                    P(ctypes.c_float),
                ]
            tnf = hasattr(lib, 'sharp_measure_tiles_nf')  # sharp_measure_tiles with the Noise Range Floor (merged34)
            if tnf:
                lib.sharp_measure_tiles_nf.restype = i32
                lib.sharp_measure_tiles_nf.argtypes = lib.sharp_measure.argtypes[:3] + [
                    P(i32),
                    i32,
                    P(Features),
                    P(ctypes.c_float),
                    P(imgapi.IcImage),
                ]
            if hasattr(
                lib, 'sharp_measure_tiles_tp'
            ):  # the Border Taper (field/bordertaper.py, experimental, off by default)
                lib.sharp_measure_tiles_tp.restype = i32
                lib.sharp_measure_tiles_tp.argtypes = lib.sharp_measure.argtypes[:3] + [
                    P(i32),
                    i32,
                    P(Features),
                    P(ctypes.c_float),
                    P(imgapi.IcImage),
                    ctypes.c_float,
                    ctypes.c_float,
                ]
            tm = hasattr(lib, 'sharp_tone_m')  # the Scoring Tone (rawcrop.tone_m)
            if tm:
                lib.sharp_tone_m.restype = i32
                lib.sharp_tone_m.argtypes = [
                    P(imgapi.IcImage),
                    ctypes.c_double,
                    i32,
                    ctypes.c_double,
                    ctypes.c_double,
                    P(imgapi.IcImage),
                    P(ctypes.c_double),
                ]
            bl = hasattr(lib, 'sharp_blur_region')  # the Blur Meter (blurmeter.rate_region)
            if bl:
                lib.sharp_blur_region.restype = i32
                lib.sharp_blur_region.argtypes = [
                    P(imgapi.IcImage),
                    P(imgapi.IcImage),
                    ctypes.c_double,
                    P(SharpBlurParams),
                    P(SharpBlurResult),
                ]
            dbg = hasattr(lib, 'sharp_measure_debug')
            if dbg:
                lib.sharp_measure_debug.restype = i32
                lib.sharp_measure_debug.argtypes = lib.sharp_measure.argtypes + [P(Debug)]
                lib.sharp_free_debug.restype = None
                lib.sharp_free_debug.argtypes = [P(Debug)]
            if hasattr(lib, 'sharp_patch_saliency'):
                imgapi.check_struct(lib, 'sharp', 37, SharpPatchSaliencyResult)
                lib.sharp_patch_saliency.restype = i32
                lib.sharp_patch_saliency.argtypes = [P(imgapi.IcImage), P(SharpPatchSaliencyResult)]
            if hasattr(lib, 'sharp_patch_step'):
                imgapi.check_struct(lib, 'sharp', 38, SharpPatchStepResult)
                lib.sharp_patch_step.restype = i32
                lib.sharp_patch_step.argtypes = [
                    P(imgapi.IcImage),
                    P(imgapi.IcImage),
                    ctypes.c_float,
                    P(SharpPatchStepResult),
                ]
        except (OSError, AttributeError, imgapi.ImgError) as e:
            error = f'{p}: {e}'
            return None
        _lib, path, error = lib, p, ''
        globals()['debug'] = dbg
        globals()['jpeg_luma'] = jl
        globals()['has_tile'] = tl
        globals()['has_tiles'] = tls
        globals()['has_tiles_nf'] = tnf
        globals()['has_tone_m'] = tm
        globals()['has_blur'] = bl
        globals()['jpeg_decode_ok'] = jd
        if jl or jd:
            from field import tjdec

            if jl:
                tjdec.fast_gray = jpeg_luma_u8
            if jd:
                tjdec.lib_decode = jpeg_decode
        return lib
    error = 'not found (' + (', '.join(tried) if tried else 'no candidate path') + '; set MAGPIE_SHARPLIB)'
    return None


def isa():
    """name of the SIMD path the library uses in this process ('avx512', 'avx2', 'scalar'), '' when not loaded"""
    if _lib is None:
        return ''
    try:
        n = ctypes.c_int32()
        if _lib.sharp_get_isa(ctypes.byref(n)):
            return ''
        return _lib.sharp_isa_name(n.value).decode()
    except (OSError, AttributeError, UnicodeDecodeError):
        return ''


def _grey_view(img, what):
    """(IcImage, array) of the 2-D uint8 numpy array img (unit column stride, any row stride)"""
    if img.dtype != 'uint8' or img.ndim != 2:
        raise ValueError(f'{what} needs a 2-D uint8 array')
    if img.strides[1] != 1:
        raise ValueError(f'{what} needs unit column stride')
    return imgapi.view(img)


def measure_u8(img, box, iso):
    """(rc, Features) for box (x0, y0, x1, y1, ints, in img pixels; may exceed img, the library clips) of the
    2-D uint8 numpy array img (unit column stride, any row stride). The library analyses the box plus 32 px,
    clipped to img, so img should hold that margin. rc 0 = measured, else a negative ic_status (E_SMALL: box
    under 32 px a side after clipping)."""
    lib = _lib or load()
    if lib is None:
        raise RuntimeError(f'libsharp not available: {error}')
    im, _keep = _grey_view(img, 'measure_u8')
    f = Features()
    iso = float(iso) if iso is not None and math.isfinite(float(iso)) else 0.0
    rc = lib.sharp_measure(ctypes.byref(im), ctypes.byref(imgapi.box_of(box)), iso, ctypes.byref(f))
    return rc, f


TWO_PASS_TILES = (120, 240)  # the tile sizes (px) of the two-pass Box Edges


def measure_u8_tile(img, box, iso, tile_px):
    """(rc, Features) as measure_u8 with the tile size tile_px (a multiple of 4, 32..960) instead of 160 px: the
    qualifying-tile floors scale with (tile_px / 160) squared. Needs the sharp_measure_tile export (has_tile)."""
    lib = _lib or load()
    if lib is None:
        raise RuntimeError(f'libsharp not available: {error}')
    if not has_tile:
        raise RuntimeError('libsharp lacks sharp_measure_tile')
    im, _keep = _grey_view(img, 'measure_u8_tile')
    f = Features()
    iso = float(iso) if iso is not None and math.isfinite(float(iso)) else 0.0
    rc = lib.sharp_measure_tile(ctypes.byref(im), ctypes.byref(imgapi.box_of(box)), iso, int(tile_px), ctypes.byref(f))
    return rc, f


def _two_pass(q75s):
    """the two-pass Box Edges from the es_q75 of the two passes (NaN or non-positive drops out)"""
    v = []
    for q in q75s:
        if math.isfinite(q) and q > 0:
            v.append(math.log2(q))
    return 2.0 ** (sum(v) / len(v)) if v else math.nan


def measure_u8_2p(img, box, iso, range_floor=None):
    """(rc, Features, box_edges) : measure_u8 and box_edges_2p in one call, the same values as the two separate
    calls. With the sharp_measure_tiles export (has_tiles) the image conversion, blurs and gradients are computed
    once; a library without it runs the separate calls. box_edges is NaN when rc != 0. range_floor: None, or a 2-D
    float32 map on the half grid of img (field/begate.py: half_shape rows x cols, grey levels, finite and >= 0): the
    two-pass Box Edges then admits only pixels whose local range reaches the map at their binned sample
    (sharp_measure_tiles_nf; Features unchanged). Raises
    RuntimeError when range_floor is given and the library lacks the export (REQUIRED_EXPORTS refuses such a build)."""
    lib = _lib or load()
    if lib is None:
        raise RuntimeError(f'libsharp not available: {error}')
    from field import bordertaper

    if bordertaper.ON:  # the Border Taper (experimental): its rows carry '+tp' in their keys, so no silent fallback
        if not hasattr(lib, 'sharp_measure_tiles_tp'):
            raise RuntimeError('MAGPIE_BORDER_TAPER=on needs sharp_measure_tiles_tp: rebuild sharplib')
        import numpy as np

        fi = None
        if range_floor is not None:
            fm = np.ascontiguousarray(range_floor, np.float32)
            if fm.ndim != 2 or fm.shape[0] < (img.shape[0] + 1) // 2 or fm.shape[1] < (img.shape[1] + 1) // 2:
                raise ValueError('range_floor must be a 2-D map covering the half grid of img')
            fi, _fk = imgapi.view(fm)
        im, _keep = _grey_view(img, 'measure_u8_2p')
        f = Features()
        iso = float(iso) if iso is not None and math.isfinite(float(iso)) else 0.0
        tiles = (ctypes.c_int32 * len(TWO_PASS_TILES))(*TWO_PASS_TILES)
        q75 = (ctypes.c_float * len(TWO_PASS_TILES))()
        rc = lib.sharp_measure_tiles_tp(
            ctypes.byref(im),
            ctypes.byref(imgapi.box_of(box)),
            iso,
            tiles,
            len(TWO_PASS_TILES),
            ctypes.byref(f),
            q75,
            ctypes.byref(fi) if fi is not None else None,
            bordertaper.ALPHA,
            bordertaper.W_MIN,
        )
        return rc, f, (_two_pass(list(q75)) if rc == 0 else math.nan)
    if range_floor is not None:
        import numpy as np

        if not has_tiles_nf:
            raise RuntimeError('libsharp lacks sharp_measure_tiles_nf (the Noise Range Floor): rebuild sharplib')
        fm = np.ascontiguousarray(range_floor, np.float32)
        if fm.ndim != 2 or fm.shape[0] < (img.shape[0] + 1) // 2 or fm.shape[1] < (img.shape[1] + 1) // 2:
            raise ValueError('range_floor must be a 2-D map covering the half grid of img')
        fi, _fk = imgapi.view(fm)
        im, _keep = _grey_view(img, 'measure_u8_2p')
        f = Features()
        iso = float(iso) if iso is not None and math.isfinite(float(iso)) else 0.0
        tiles = (ctypes.c_int32 * len(TWO_PASS_TILES))(*TWO_PASS_TILES)
        q75 = (ctypes.c_float * len(TWO_PASS_TILES))()
        rc = lib.sharp_measure_tiles_nf(
            ctypes.byref(im),
            ctypes.byref(imgapi.box_of(box)),
            iso,
            tiles,
            len(TWO_PASS_TILES),
            ctypes.byref(f),
            q75,
            ctypes.byref(fi),
        )
        return rc, f, (_two_pass(list(q75)) if rc == 0 else math.nan)
    if not has_tiles:
        rc, f = measure_u8(img, box, iso)
        return rc, f, (box_edges_2p(img, box, iso) if rc == 0 else math.nan)
    im, _keep = _grey_view(img, 'measure_u8_2p')
    f = Features()
    iso = float(iso) if iso is not None and math.isfinite(float(iso)) else 0.0
    tiles = (ctypes.c_int32 * len(TWO_PASS_TILES))(*TWO_PASS_TILES)
    q75 = (ctypes.c_float * len(TWO_PASS_TILES))()
    rc = lib.sharp_measure_tiles(
        ctypes.byref(im), ctypes.byref(imgapi.box_of(box)), iso, tiles, len(TWO_PASS_TILES), ctypes.byref(f), q75
    )
    return rc, f, (_two_pass(list(q75)) if rc == 0 else math.nan)


def tone_m(y, mid, cap, top, top_q, with_gain=False):
    """u8 grey of the 2-D float32 linear luma y: the gain that puts its median at mid (cap: and its top_q percentile at top
    at most), then the sRGB gamma, rounded (rawcrop.tone_m). The median is exact, the gamma from a table: a pixel on a
    rounding boundary may differ by one level from numpy's float32 power. None when the library lacks the export or the
    window holds a NaN (the caller uses numpy). with_gain: (grey, gain) instead of the grey (None as before)"""
    import numpy as np

    lib = _lib or load()
    if lib is None or not has_tone_m or y.dtype != np.float32:
        return None
    yi, _k = imgapi.view(y)
    out = np.empty(y.shape, np.uint8)
    oi, _o = imgapi.view(out)
    g = ctypes.c_double(math.nan)
    rc = lib.sharp_tone_m(ctypes.byref(yi), mid, int(bool(cap)), top, top_q, ctypes.byref(oi), ctypes.byref(g))
    if rc != 0:
        return None
    return (out, g.value) if with_gain else out


def blur_region(g, mask, min_frac, params):
    """sharp_blur_region on the grey region g (2-D uint8 or float32, full resolution) and mask (bool or uint8 array of g's
    shape, or None): the SharpBlurResult of the rating, params a SharpBlurParams (blurmeter.native_params). None when the
    library lacks the export or the call fails (the caller uses numpy)"""
    import numpy as np

    lib = _lib or load()
    if lib is None or not has_blur or g.dtype not in (np.uint8, np.float32) or g.ndim != 2:
        return None
    gi, _g = imgapi.view(g)
    mi = None
    if mask is not None:
        m8 = np.ascontiguousarray(mask, dtype=np.uint8)
        if m8.shape != g.shape:
            return None
        mi, _m = imgapi.view(m8)
    out = SharpBlurResult()
    rc = lib.sharp_blur_region(
        ctypes.byref(gi),
        ctypes.byref(mi) if mi is not None else None,
        float(min_frac),
        ctypes.byref(params),
        ctypes.byref(out),
    )
    return out if rc == 0 else None


def box_edges_2p(img, box, iso):
    """the two-pass Box Edges of the owner's box (x0, y0, x1, y1, ints, in img pixels as measure_u8): the geometric
    mean 2^mean(log2 q75) of the 75th-percentile tile steepness es_q75 at the 120 px and the 240 px tile, as a linear
    steepness (the unit of es_q75, so the diffraction correction applies unchanged). A pass without a qualifying tile
    (NaN es_q75) drops out and the other stands alone; NaN when neither reads. Raises RuntimeError when the library
    or its sharp_measure_tile export is missing (no silent one-pass fallback; a start refuses such a build, REQUIRED_EXPORTS)."""
    q75s = []
    for t in TWO_PASS_TILES:
        rc, f = measure_u8_tile(img, box, iso, t)
        q75s.append(f.es_q75 if rc == 0 else math.nan)
    return _two_pass(q75s)


def jpeg_luma_u8(jpg, region):
    """the grey plane of region (x0, y0, x1, y1, ints inside the image) of the JPEG bytes jpg as a 2-D uint8
    array, the pixels of tjdec.decode_gray(jpg, region) exactly; None when the library lacks the export or
    cannot decode the stream (the caller decodes with tjdec)"""
    lib = _lib or load()
    if lib is None or not jpeg_luma:
        return None
    import numpy as np

    x0, y0, x1, y1 = region
    out = np.empty((y1 - y0, x1 - x0), np.uint8)
    im, _keep = imgapi.view(out)
    if lib.sharp_jpeg_luma(jpg, len(jpg), ctypes.byref(imgapi.box(x0, y0, x1, y1)), ctypes.byref(im)):
        return None
    return out


def jpeg_decode(jpg, region, scale, gray):
    """the cropped, DCT-scaled decode of the JPEG bytes jpg through sharp_jpeg_decode: region (x0, y0, x1, y1, ints) in
    full-resolution pixels inside the image (the whole image is (0, 0, width, height)); scale 1, 2, 4 or 8; gray: the luma plane as
    a 2-D uint8 array, else an H x W x 3 RGB array. The scaled region covers region (x0 // scale to ceil(x1 / scale)),
    the array is of that size and the pixels are those of tjdec's own turbojpeg path exactly. None when the library
    lacks the export or cannot decode the stream (the caller decodes with tjdec)"""
    lib = _lib or load()
    if lib is None or not jpeg_decode_ok:
        return None
    import numpy as np

    x0, y0, x1, y1 = region
    sw, sh = -(-x1 // scale) - x0 // scale, -(-y1 // scale) - y0 // scale
    out = np.empty((sh, sw) if gray else (sh, sw, 3), np.uint8)
    im, _keep = imgapi.view(out)
    if lib.sharp_jpeg_decode(jpg, len(jpg), ctypes.byref(imgapi.box(x0, y0, x1, y1)), scale, ctypes.byref(im)):
        return None
    return out


def has_debug():
    """the library loads and has the debug API of DEBUG_VERSION (sharp_measure_debug)"""
    return (_lib or load()) is not None and debug


def _arr(ptr, shape, dt):
    import numpy as np

    n = 1
    for v in shape:
        n *= int(v)
    if n <= 0 or not ptr:
        return np.zeros(shape, dt)
    return np.ctypeslib.as_array(ptr, shape=(n,)).astype(dt, copy=True).reshape(shape)


def measure_debug_u8(img, box, iso):
    """(rc, Features, dbg) for the same arguments as measure_u8: the library's debug call, which measures exactly
    like sharp_measure (Features bit-identical except ms) and returns what it looked at. dbg is None when rc
    != 0, else a dict with numpy copies of the library's buffers (freed before this returns): crop, block_sigma,
    block_range, block_grey, block_used, grain_sigma, edge_c, edge_n, points (n x 7: x, y, sigma, weight, ratio,
    amp, pass), tiles (list of dicts), and the scalar fields of sharp_debug (include/sharp/debug.h)."""
    lib = _lib or load()
    if lib is None:
        raise RuntimeError(f'libsharp not available: {error}')
    if not debug:
        raise RuntimeError(f'{path} has no debug API (sharp_measure_debug); rebuild sharplib')
    im, _keep = _grey_view(img, 'measure_debug_u8')
    f, d = Features(), Debug()
    iso = float(iso) if iso is not None and math.isfinite(float(iso)) else 0.0
    rc = lib.sharp_measure_debug(
        ctypes.byref(im), ctypes.byref(imgapi.box_of(box)), iso, ctypes.byref(f), ctypes.byref(d)
    )
    try:
        if rc != 0:
            return rc, f, None
        return rc, f, debug_dict(d)
    finally:
        lib.sharp_free_debug(ctypes.byref(d))


def debug_dict(d):
    """numpy / Python copies of a filled sharp_debug (Debug) of the library: crop, block_sigma, block_range,
    block_grey, block_used, grain_sigma, edge_c, edge_n, points (n x 7: x, y, sigma, weight, ratio, amp, pass),
    tiles (list of dicts), and the scalar fields of sharp_debug (include/sharp/debug.h). The caller frees d."""
    import numpy as np

    out = {
        k: getattr(d, k)
        for k in (
            'version',
            'isa',
            'x0',
            'y0',
            'w',
            'h',
            'noise_ref',
            'noise_sigma',
            'block',
            'blocks_x',
            'blocks_y',
            'block_range_thr',
            'grain_w',
            'grain_h',
            'tile',
            'cell',
            'n_off',
            'n_tiles',
            'n_points',
            'ob_amin',
            'ob_rstep',
            'iso',
            'z',
            't_b0',
            't_es',
            't_es2',
            't_hf',
            't_hp',
            't_ob',
            't_iso',
            'ob_imputed',
            'es',
            'es2',
            'hf',
            'hp',
        )
    }
    n = d.n_off
    out['box'] = tuple(d.box)
    for k in ('grain_energy', 'grain_measured', 'grain_limit', 'tex_energy', 'tex_grain'):
        out[k] = list(getattr(d, k))
    out['tex_fallback'] = d.tex_fallback
    out['n_grid'] = g = max(0, min(d.n_grid, MAX_GRIDS))
    for k in ('grid_x', 'grid_y', 'grid_es_c50', 'grid_es_n50', 'grid_tiles_c', 'grid_tiles_n'):
        out[k] = list(getattr(d, k))[:g]
    for k in ('offsets', 'es_c50_off', 'es_n50_off', 'tiles_c_off', 'tiles_n_off'):
        out[k] = list(getattr(d, k)[:n])
    out['model'] = {k: getattr(d.model, k) for k, _ in Model._fields_}
    out['crop'] = _arr(d.crop, (d.h, d.w), np.float32)
    bs = (d.blocks_y, d.blocks_x)
    for k in ('block_sigma', 'block_range', 'block_grey'):
        out[k] = _arr(getattr(d, k), bs, np.float32)
    out['block_used'] = _arr(d.block_used, bs, np.uint8)
    out['grain_sigma'] = _arr(d.grain_sigma, (d.grain_h, d.grain_w), np.float32)
    out['edge_c'] = _arr(d.edge_c, (d.h, d.w), np.uint8)
    out['edge_n'] = _arr(d.edge_n, (d.h, d.w), np.uint8)
    out['tiles'] = [{k: getattr(d.tiles[i], k) for k, _ in DebugTile._fields_} for i in range(d.n_tiles)]
    pts = np.zeros((d.n_points, 7), np.float32)
    if d.n_points:
        raw = np.ctypeslib.as_array(ctypes.cast(d.points, ctypes.POINTER(ctypes.c_float)), shape=(d.n_points * 7,))
        pts[:, :6] = raw.reshape(d.n_points, 7)[:, :6]
        ints = np.ctypeslib.as_array(ctypes.cast(d.points, ctypes.POINTER(ctypes.c_int32)), shape=(d.n_points * 7,))
        pts[:, 6] = ints.reshape(d.n_points, 7)[:, 6]
    out['points'] = pts
    return out


def _bind_lazy(lib, name, struct_id, cls, argtypes):
    """bind one optional library function the first time it is called: the struct size check and the ctypes
    signature. The eye and head functions are not used by the viewer, so a size mismatch of their result structs must
    not take the box backend down at load; it raises ImgError in the caller instead. Returns nothing."""
    fn = getattr(lib, name)
    if getattr(fn, '_magpie_bound', False):
        return
    imgapi.check_struct(lib, 'sharp', struct_id, cls)
    fn.restype = ctypes.c_int32
    fn.argtypes = argtypes
    fn._magpie_bound = True


def eye_detect(img, r_min=6.0, r_max=24.0):
    """Detect bird eye within a grayscale image crop using FRST (sharp_eye_detect).
    img: 2-D uint8 array.
    -> SharpEyeResult
    """
    lib = _lib or load()
    if lib is None or not hasattr(lib, 'sharp_eye_detect'):
        raise RuntimeError(f'libsharp has no sharp_eye_detect: {error}')
    P = ctypes.POINTER
    _bind_lazy(
        lib,
        'sharp_eye_detect',
        35,
        SharpEyeResult,
        [P(imgapi.IcImage), ctypes.c_float, ctypes.c_float, P(SharpEyeResult)],
    )
    im, _keep = imgapi.view(img, imgapi.IC_GREY)
    res = SharpEyeResult()
    rc = lib.sharp_eye_detect(ctypes.byref(im), float(r_min), float(r_max), ctypes.byref(res))
    imgapi.check(lib, 'sharp', rc, 'eye_detect')
    return res


def head_step(ref_head, cur_crop, ref_eye_x, ref_eye_y):
    """Track rigid head patch and refine eye landmark (sharp_head_step).
    ref_head, cur_crop: 2-D uint8 arrays.
    -> SharpHeadStepResult
    """
    lib = _lib or load()
    if lib is None or not hasattr(lib, 'sharp_head_step'):
        raise RuntimeError(f'libsharp has no sharp_head_step: {error}')
    P = ctypes.POINTER
    _bind_lazy(
        lib,
        'sharp_head_step',
        36,
        SharpHeadStepResult,
        [P(imgapi.IcImage), P(imgapi.IcImage), ctypes.c_float, ctypes.c_float, P(SharpHeadStepResult)],
    )
    im_ref, _k1 = imgapi.view(ref_head, imgapi.IC_GREY)
    im_cur, _k2 = imgapi.view(cur_crop, imgapi.IC_GREY)
    res = SharpHeadStepResult()
    rc = lib.sharp_head_step(
        ctypes.byref(im_ref),
        ctypes.byref(im_cur),
        float(ref_eye_x),
        float(ref_eye_y),
        ctypes.byref(res),
    )
    imgapi.check(lib, 'sharp', rc, 'head_step')
    return res


def patch_saliency(patch):
    """Evaluate texture saliency of a patch crop using structure tensor and RMS contrast (sharp_patch_saliency).
    patch: 2-D uint8 array.
    -> SharpPatchSaliencyResult
    """
    lib = _lib or load()
    if lib is None or not hasattr(lib, 'sharp_patch_saliency'):
        raise RuntimeError(f'libsharp has no sharp_patch_saliency: {error}')
    im, _keep = imgapi.view(patch, imgapi.IC_GREY)
    res = SharpPatchSaliencyResult()
    rc = lib.sharp_patch_saliency(ctypes.byref(im), ctypes.byref(res))
    imgapi.check(lib, 'sharp', rc, 'patch_saliency')
    return res


def patch_step(ref_patch, cur_crop, search_radius=16.0):
    """Track landmark patch with forward-backward drift gating (sharp_patch_step).
    ref_patch, cur_crop: 2-D uint8 arrays.
    search_radius: maximum search radius in pixels.
    -> SharpPatchStepResult
    """
    lib = _lib or load()
    if lib is None or not hasattr(lib, 'sharp_patch_step'):
        raise RuntimeError(f'libsharp has no sharp_patch_step: {error}')
    im_ref, _k1 = imgapi.view(ref_patch, imgapi.IC_GREY)
    im_cur, _k2 = imgapi.view(cur_crop, imgapi.IC_GREY)
    res = SharpPatchStepResult()
    rc = lib.sharp_patch_step(
        ctypes.byref(im_ref),
        ctypes.byref(im_cur),
        float(search_radius),
        ctypes.byref(res),
    )
    imgapi.check(lib, 'sharp', rc, 'patch_step')
    return res
