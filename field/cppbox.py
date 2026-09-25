"""ctypes binding to the C++ sharpness library (libsharp, repository r52-sharplib) for the cpp box backend.

Only what the backend needs: load the library once per process, and measure a box of a grey crop that
the caller already decoded (sharp_measure_u8). The library's own ctypes wrapper (r52-sharplib/python/
sharplib.py) is not imported, so a machine with only the binary (libsharp.so / sharp.dll) works.

The Features layout below is the library's version 2 (include/sharp.h); load() refuses any other
version. Search order: boxbackend.sharplib_candidates() (R52_SHARPLIB, else ../r52-sharplib/build and
build/Release next to this repository).
"""
import ctypes, math, os

VERSION = 2
BANDS = ('nodata', 'soft', 'unsure', 'likely', 'sharp', 'noedge', 'wrongpart')
ERRORS = {-1: 'bad argument', -2: 'out of memory', -3: 'box too small', -4: 'jpeg decode failed',
          -5: 'file read failed', -6: 'not a CR3 with an embedded JPEG'}
E_SMALL = -3

_i, _f = ctypes.c_int, ctypes.c_float
_FIELDS = [
    ('version', _i), ('crop_w', _i), ('crop_h', _i), ('box', _i * 4),
    ('noise_sigma', _f), ('es_q50', _f), ('es_q75', _f), ('es_max', _f),
    ('tiles', _i), ('tiles_total', _i), ('edge_px', _i),
    ('hf_snr', _f), ('hp_snr', _f), ('band_energy', _f), ('hp_energy', _f),
    ('ob_med', _f), ('ob_q25', _f), ('ob_q75', _f), ('ob_n', _i), ('ob_cand', _i),
    ('p_sharp', _f), ('band', _i), ('ms', _f),
    ('noise_ref', _f), ('es_n50', _f), ('es_n75', _f), ('tiles_n', _i), ('hf_n', _f), ('hp_n', _f),
    ('es_c50', _f), ('es_c75', _f), ('tiles_c', _i),
]


class Features(ctypes.Structure):
    _fields_ = _FIELDS

    def as_dict(self):
        d = {n: (tuple(getattr(self, n)) if n == 'box' else getattr(self, n)) for n, _ in _FIELDS}
        d['band_name'] = BANDS[self.band] if 0 <= self.band < len(BANDS) else '?'
        return d


_lib = None
path = None
error = ''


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
            lib.sharp_version.restype = ctypes.c_int
            v = int(lib.sharp_version())
            if v != VERSION:
                error = f'{p} is libsharp version {v}; this viewer needs version {VERSION}'
                return None
            lib.sharp_measure_u8.restype = ctypes.c_int
            lib.sharp_measure_u8.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_ssize_t,
                                             ctypes.c_int * 4, ctypes.c_float, ctypes.POINTER(Features)]
            lib.sharp_get_isa.restype = ctypes.c_int
            lib.sharp_isa_name.restype = ctypes.c_char_p
            lib.sharp_isa_name.argtypes = [ctypes.c_int]
        except (OSError, AttributeError) as e:
            error = f'{p}: {e}'
            return None
        _lib, path, error = lib, p, ''
        return lib
    error = 'not found (' + (', '.join(tried) if tried else 'no candidate path') + '; set R52_SHARPLIB)'
    return None


def isa():
    """name of the SIMD path the library uses in this process ('avx512', 'avx2', 'scalar'), '' when not loaded"""
    if _lib is None:
        return ''
    try:
        return _lib.sharp_isa_name(_lib.sharp_get_isa()).decode()
    except (OSError, AttributeError, UnicodeDecodeError):
        return ''


def measure_u8(img, box, iso):
    """(rc, Features) for box (x0, y0, x1, y1, ints, in img pixels; may exceed img, the library clips) of the
    2-D uint8 numpy array img (unit column stride, any row stride). The library analyses the box plus 32 px,
    clipped to img, so img should hold that margin. rc 0 = measured, else a negative SHARP_E_* code."""
    lib = _lib or load()
    if lib is None:
        raise RuntimeError(f'libsharp not available: {error}')
    ai = img.__array_interface__
    if ai['typestr'] != '|u1' or len(ai['shape']) != 2:
        raise ValueError('measure_u8 needs a 2-D uint8 array')
    h, w = ai['shape']
    st = ai.get('strides')
    if st is not None and st[1] != 1:
        raise ValueError('measure_u8 needs unit column stride')
    f = Features()
    b = (ctypes.c_int * 4)(*(int(v) for v in box))
    iso = float(iso) if iso is not None and math.isfinite(float(iso)) else 0.0
    rc = lib.sharp_measure_u8(ai['data'][0], w, h, w if st is None else st[0], b, iso, ctypes.byref(f))
    return rc, f
