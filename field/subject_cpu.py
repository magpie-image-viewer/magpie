"""CPU subject sources and Subject-mode features from the C++ library (libsharp, repository r52-sharplib).

Three things the viewer's Subject mode needs from the library, through the same library handle as the box
backend (field/cppbox.py, so a machine with only the binary works, Windows .dll or Linux .so):

- camera(): the CPU subject finder (sharp_subject_rgb) seeded from the camera's AF box, on the colour
  search region of field/subject.search_region. No neural network; any CPU.
- hybrid(): the same finder seeded with the YOLO mask (sharp_subject_rgb_seeded): YOLO decides whether
  there is a subject and where, the finder removes occluders from the YOLO mask. Falls back to the YOLO
  mask when the finder separates nothing.
- mask_features(): the Subject-mode features (sharp_measure_mask_u8): the sharpness of the subject's
  sharpest zone, wherever the AF box sits.

Masks travel between the analysis and the viewer as short strings (pack_mask / unpack_mask): the mask's
full-res bounding box and a grid of at most MASK_CELLS cells on its long side, so the library view can
redo the Subject-mode run on exactly the mask the features came from.
"""
import base64, ctypes, math, zlib

import numpy as np

LONG_MIN = 512          # the search region is decoded at the largest DCT scale keeping >= this long side
MASK_CELLS = 256        # packed masks: at most this many cells on the long side ...
MASK_CELL_MIN = 2       # ... each at least this many full-res px
SM_MARGIN = 40          # grey crop for the mask features: the mask's box + this (band 8 + margin 32) ...
SM_MAX = 2048           # ... its long side capped at this around the mask's centroid (the library's cap)
CAMERA_V = 'c1'         # bump when the Camera source's search or finder use changes
HYBRID_V = 'h2'         # bump when the Hybrid source's combination changes (h2: thin parts outside the Camera mask removed)
SM_V = 'm2'             # bump when the Subject-mode features (packing, crop, library zone / coverage) change
SM_KEYS = ('sm_es_c50_best', 'sm_es_n50_best', 'sm_ob_q25_best', 'sm_es_c50_all', 'sm_es_n50_all',
           'sm_ob_q25_all', 'sm_tiles_q', 'sm_tiles_total', 'sm_zone', 'sm_ms')

_i, _f = ctypes.c_int, ctypes.c_float


class Subject(ctypes.Structure):
    """sharp_subject (include/sharp.h)"""
    _fields_ = [('box', _i * 4), ('conf', _f), ('area', _i), ('ms', _f)]


class SubjectFeatures(ctypes.Structure):
    """sharp_subject_features (include/sharp.h)"""
    _fields_ = [('es_c50_best', _f), ('es_n50_best', _f), ('ob_q25_best', _f),
                ('es_c50_all', _f), ('es_n50_all', _f), ('ob_q25_all', _f),
                ('tiles_q', _i), ('tiles_total', _i), ('zone', _i * 4), ('ms', _f)]


_lib = None
_state = None           # None: not probed; '' ok; else the reason the calls are missing


def _load():
    """the library with the Subject-mode argtypes set, or None (library_status() says why)"""
    global _lib, _state
    if _state is not None:
        return _lib
    from field import cppbox
    lib = cppbox.load()
    if lib is None:
        _state = cppbox.error or 'libsharp not found'
        return None
    if not all(hasattr(lib, n) for n in ('sharp_subject_rgb', 'sharp_subject_rgb_seeded', 'sharp_subject_rgb_hybrid',
                                         'sharp_measure_mask_u8', 'sharp_measure_mask_debug_u8')):
        _state = (f'{cppbox.path} has no Subject-mode calls (sharp_measure_mask_u8, sharp_subject_rgb_hybrid); '
                  'rebuild r52-sharplib')
        return None
    P, vp, st = ctypes.POINTER, ctypes.c_void_p, ctypes.c_ssize_t
    lib.sharp_subject_rgb.restype = _i
    lib.sharp_subject_rgb.argtypes = [vp, _i, _i, st, _i * 4, P(Subject), vp]
    lib.sharp_subject_rgb_seeded.restype = _i
    lib.sharp_subject_rgb_seeded.argtypes = [vp, _i, _i, st, _i * 4, vp, P(Subject), vp]
    lib.sharp_subject_rgb_hybrid.restype = _i
    lib.sharp_subject_rgb_hybrid.argtypes = [vp, _i, _i, st, _i * 4, vp, vp, P(Subject), vp, P(_i)]
    lib.sharp_measure_mask_u8.restype = _i
    lib.sharp_measure_mask_u8.argtypes = [vp, _i, _i, st, vp, _f, P(SubjectFeatures)]
    lib.sharp_measure_mask_debug_u8.restype = _i
    lib.sharp_measure_mask_debug_u8.argtypes = [vp, _i, _i, st, vp, _f, P(SubjectFeatures), P(cppbox.Debug)]
    _lib, _state = lib, ''
    return lib


def available():
    """the library loads and has the Subject-mode calls (Camera source and mask features work)"""
    return _load() is not None


def library_status():
    """'' when available(), else why not (for the viewer's greyed Camera source)"""
    _load()
    return _state or ''


# ---- geometry ---------------------------------------------------------------------------------------------

def region_grid(box, prev, W, H, frozen=False):
    """(R, sc, Rs): the detector's search region (field/subject.search_region, full-res px), the DCT scale
    sc (8, 4, 2 or 1) that keeps its long side >= LONG_MIN, and the region on that scale's grid (Rs, for
    tjdec.decode(jpg, Rs, scale=sc, gray=False)). R is returned snapped to the grid: R = Rs * sc, clipped to
    the image, so region px (x, y) is full-res (R[0] + x * sc, R[1] + y * sc)."""
    from field import subject
    R = subject.search_region(box, prev, W, H, frozen)
    long_ = max(R[2] - R[0], R[3] - R[1])
    sc = 1
    for s in (8, 4, 2):
        if long_ / s >= LONG_MIN:
            sc = s
            break
    Rs = (R[0] // sc, R[1] // sc, -(-R[2] // sc), -(-R[3] // sc))
    Rs = (Rs[0], Rs[1], min(Rs[2], -(-W // sc)), min(Rs[3], -(-H // sc)))
    R = (Rs[0] * sc, Rs[1] * sc, min(W, Rs[2] * sc), min(H, Rs[3] * sc))
    return R, sc, Rs


def _to_region(b, R, sc):
    return (int(round((b[0] - R[0]) / sc)), int(round((b[1] - R[1]) / sc)),
            int(round((b[2] - R[0]) / sc)), int(round((b[3] - R[1]) / sc)))


def _sub_from_region(mask, conf, R, sc):
    """find_subject-style dict (box full-res, conf, mask covering box) from a region-grid bool mask"""
    ys, xs = np.nonzero(mask.any(1))[0], np.nonzero(mask.any(0))[0]
    if not len(ys):
        return None
    bx0, by0, bx1, by1 = int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1
    box = (R[0] + bx0 * sc, R[1] + by0 * sc, R[0] + bx1 * sc, R[1] + by1 * sc)
    return dict(box=box, conf=float(conf), mask=mask[by0:by1, bx0:bx1].copy())


def yolo_region_mask(sub, R, sc, shape):
    """the YOLO subject (subject.find_subject: box full-res, mask covering it) rasterised to the region grid
    of shape (h, w): bool array (as tools/subject/prep.py writes <id>.yolo.png). A detection without a mask
    gives its box."""
    from PIL import Image
    m = np.zeros(shape[:2], bool)
    b = sub['box']
    x0, y0 = (b[0] - R[0]) / sc, (b[1] - R[1]) / sc
    w, h = max(1, round((b[2] - b[0]) / sc)), max(1, round((b[3] - b[1]) / sc))
    if sub.get('mask') is None:
        mm = np.ones((h, w), bool)
    else:
        mm = np.asarray(Image.fromarray(sub['mask'].astype(np.uint8) * 255).resize((w, h), Image.BILINEAR)) >= 128
    xa, ya = int(round(x0)), int(round(y0))
    xs, ys = slice(max(0, xa), min(m.shape[1], xa + w)), slice(max(0, ya), min(m.shape[0], ya + h))
    if xs.start < xs.stop and ys.start < ys.stop:
        m[ys, xs] = mm[ys.start - ya:ys.stop - ya, xs.start - xa:xs.stop - xa]
    return m


# ---- subject sources --------------------------------------------------------------------------------------

def _finder(rgb, rbox, seed, cam=None):
    """(rc, sharp_subject, region-grid bool mask, how): the library's finder, plain (seed None), seeded, or hybrid
    (seed and cam, the Camera mask on the same grid; how 1 when the library used the Camera mask, else 0)"""
    lib = _load()
    if lib is None:
        raise RuntimeError(f'libsharp Subject mode not available: {_state}')
    a = np.ascontiguousarray(rgb, np.uint8)
    if a.ndim != 3 or a.shape[2] != 3:
        raise ValueError('the subject finder needs an H x W x 3 uint8 array')
    h, w = a.shape[:2]
    out, mask = Subject(), np.zeros((h, w), np.uint8)
    b = (_i * 4)(*rbox)
    how = _i(0)
    if seed is None:
        rc = lib.sharp_subject_rgb(a.ctypes.data, w, h, a.strides[0], b, ctypes.byref(out), mask.ctypes.data)
    elif cam is None:
        s = np.ascontiguousarray(seed, np.uint8)
        rc = lib.sharp_subject_rgb_seeded(a.ctypes.data, w, h, a.strides[0], b, s.ctypes.data, ctypes.byref(out),
                                          mask.ctypes.data)
    else:
        s = np.ascontiguousarray(seed, np.uint8)
        c = np.ascontiguousarray(cam, np.uint8)
        if s.shape != (h, w) or c.shape != (h, w):
            raise ValueError('seed and camera masks must match the image grid')
        rc = lib.sharp_subject_rgb_hybrid(a.ctypes.data, w, h, a.strides[0], b, s.ctypes.data, c.ctypes.data,
                                          ctypes.byref(out), mask.ctypes.data, ctypes.byref(how))
    return rc, out, mask > 0, int(how.value)


def camera(rgb, R, sc, box):
    """the Camera source: the CPU finder seeded from the AF box. rgb: the region decode (region_grid), box:
    the AF box in full-res px -> dict(conf, box (full-res), mask (region-grid bool), sub (find_subject-style
    dict for focus_abs.measure_subject), ms); conf 0 (box, mask, sub None) when no subject separates."""
    rc, s, m, _ = _finder(rgb, _to_region(box, R, sc), None)
    conf = float(s.conf) if rc == 0 else 0.0
    sub = _sub_from_region(m, conf, R, sc) if conf > 0 else None
    if sub is None:
        return dict(conf=0.0, box=None, mask=None, sub=None, ms=float(s.ms), rc=rc)
    return dict(conf=conf, box=sub['box'], mask=m, sub=sub, ms=float(s.ms), rc=rc)


def hybrid(rgb, R, sc, ybox, ymask_region, yconf=1.0, cmask_region=None):
    """the Hybrid source: the finder seeded with the YOLO mask on the region grid (yolo_region_mask), ybox the
    YOLO box in full-res px, yconf its confidence, cmask_region the Camera source's mask on the same grid
    (camera()['mask']; None when the Camera finder found no subject, conf 0) -> dict(conf (YOLO's: YOLO decides
    whether there is a subject), fconf (the finder's), box (full-res), mask (region-grid bool), sub, ms,
    fallback, how). With a Camera mask that agrees with the seed (half of it inside the YOLO mask, covering 30 %
    of the seed core's weight), the library removes the thin parts of the Hybrid mask that lie outside the
    Camera mask, so a thin occluder the Camera finder separated (a grass blade across the bird) leaves the
    Hybrid mask while thick parts the Camera finder missed stay (how 1; sharp_subject_rgb_hybrid in
    include/sharp.h). No Camera mask, or one that disagrees: the seeded finder's mask as in h1 (how 0).
    fallback True: the finder separated nothing, the YOLO mask is used as it is (how 0)."""
    seed = ymask_region.astype(np.uint8) * 255
    cam = None
    if cmask_region is not None and np.any(cmask_region):
        cam = np.asarray(cmask_region).astype(np.uint8) * 255
    rc, s, m, how = _finder(rgb, _to_region(ybox, R, sc), seed, cam)
    fconf = float(s.conf) if rc == 0 else 0.0
    fallback = not (fconf > 0 and m.any())
    if fallback:
        m, how = ymask_region.astype(bool), 0
    sub = _sub_from_region(m, yconf, R, sc)
    if sub is None:
        return dict(conf=0.0, fconf=fconf, box=None, mask=None, sub=None, ms=float(s.ms), fallback=fallback, rc=rc,
                    how=how)
    return dict(conf=float(yconf), fconf=fconf, box=sub['box'], mask=m, sub=sub, ms=float(s.ms), fallback=fallback,
                rc=rc, how=how)


# ---- packed masks -----------------------------------------------------------------------------------------

def full_mask(sub):
    """(x0, y0, x1, y1, bool array (y1-y0, x1-x0)) the subject's mask at full res over its box (the mask of a
    find_subject-style dict resized as focus_abs.subject_mask does), or None"""
    from field import focus_abs
    x0, y0, x1, y1 = (int(v) for v in sub['box'])
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    if sub.get('mask') is None:
        return x0, y0, x1, y1, np.ones((y1 - y0, x1 - x0), bool)
    M = focus_abs.subject_mask(sub, (y1 - y0, x1 - x0), (x0, y0))
    return None if M is None else (x0, y0, x1, y1, M)


def _cells(n, g):
    """start of each of g cells over n px: pixel x lies in cell (x * g) // n"""
    return -(-np.arange(g) * n // g)


def pack_mask(mask, x0, y0):
    """'x0,y0,x1,y1,gw,gh,<base64 of zlib-compressed packbits>' for a full-res bool mask whose top-left pixel
    is (x0, y0): a grid of gw x gh cells, at most MASK_CELLS on the long side and each at least MASK_CELL_MIN
    px; full-res pixel x lies in cell (x - x0) * gw // (x1 - x0); a cell is set when at least half its pixels
    are. '' for an empty mask."""
    m = np.asarray(mask, bool)
    h, w = m.shape
    if not h or not w or not m.any():
        return ''
    c = max(MASK_CELL_MIN, -(-max(w, h) // MASK_CELLS))
    gw, gh = -(-w // c), -(-h // c)
    cx, cy = _cells(w, gw), _cells(h, gh)
    s = np.add.reduceat(np.add.reduceat(m.astype(np.int32), cy, axis=0), cx, axis=1)
    n = np.diff(np.append(cy, h))[:, None] * np.diff(np.append(cx, w))[None, :]
    g = 2 * s >= n
    b = base64.b64encode(zlib.compress(np.packbits(g.ravel()).tobytes(), 9)).decode('ascii')
    return f'{int(x0)},{int(y0)},{int(x0) + w},{int(y0) + h},{gw},{gh},{b}'


def unpack_mask(s):
    """(x0, y0, x1, y1, full-res bool array) of pack_mask's string, None for ''"""
    if not s:
        return None
    p = s.split(',', 6)
    x0, y0, x1, y1, gw, gh = (int(v) for v in p[:6])
    g = np.unpackbits(np.frombuffer(zlib.decompress(base64.b64decode(p[6])), np.uint8))[:gw * gh]
    g = g.reshape(gh, gw).astype(bool)
    w, h = x1 - x0, y1 - y0
    ix, iy = (np.arange(w) * gw) // w, (np.arange(h) * gh) // h
    return x0, y0, x1, y1, g[iy][:, ix]


def mask_outline(s):
    """outline of pack_mask's string as axis-parallel segments [x0, y0, x1, y1] in full-res pixels, along the
    cell edges between set and unset cells (runs merged); [] for ''. The viewer draws it over the image."""
    if not s:
        return []
    p = s.split(',', 6)
    x0, y0, x1, y1, gw, gh = (int(v) for v in p[:6])
    g = np.unpackbits(np.frombuffer(zlib.decompress(base64.b64decode(p[6])), np.uint8))[:gw * gh]
    g = np.pad(g.reshape(gh, gw).astype(bool), 1)
    xs = np.append(x0 + _cells(x1 - x0, gw), x1)          # pixel edge of each cell column (gw + 1 values)
    ys = np.append(y0 + _cells(y1 - y0, gh), y1)
    out = []

    def runs(v):
        d = np.diff(np.r_[0, v.astype(np.int8), 0])
        return zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0])
    for j in range(gh + 1):                                 # horizontal edges above cell row j
        for a, b in runs(g[j, 1:-1] != g[j + 1, 1:-1]):
            out.append([int(xs[a]), int(ys[j]), int(xs[b]), int(ys[j])])
    for i in range(gw + 1):                                 # vertical edges left of cell column i
        for a, b in runs(g[1:-1, i] != g[1:-1, i + 1]):
            out.append([int(xs[i]), int(ys[a]), int(xs[i]), int(ys[b])])
    return out


def sm_region(mask_full, W, H):
    """(x0, y0, x1, y1) full-res grey crop for mask_features: the mask's box + SM_MARGIN, clipped to the image,
    its long side capped at SM_MAX around the mask's centroid"""
    x0, y0, x1, y1, M = mask_full
    r = [x0 - SM_MARGIN, y0 - SM_MARGIN, x1 + SM_MARGIN, y1 + SM_MARGIN]
    if r[2] - r[0] > SM_MAX or r[3] - r[1] > SM_MAX:
        n = max(1, int(M.sum()))
        cx = x0 + float((M.sum(0) * np.arange(M.shape[1])).sum()) / n
        cy = y0 + float((M.sum(1) * np.arange(M.shape[0])).sum()) / n
        if r[2] - r[0] > SM_MAX:
            r[0] = int(round(cx)) - SM_MAX // 2
            r[2] = r[0] + SM_MAX
        if r[3] - r[1] > SM_MAX:
            r[1] = int(round(cy)) - SM_MAX // 2
            r[3] = r[1] + SM_MAX
    return max(0, r[0]), max(0, r[1]), min(W, r[2]), min(H, r[3])


def _empty_sm():
    d = {k: float('nan') for k in SM_KEYS}
    d.update(sm_tiles_q=0, sm_tiles_total=0, sm_zone='', sm_ms=0.0)
    return d


def mask_features(gray, R0, mask_full, iso, debug=False):
    """Subject-mode features (sharp_measure_mask_u8) of the subject mask_full ((x0, y0, x1, y1, full-res bool
    array), as unpack_mask returns) on the grey full-res crop gray whose top-left is R0 (x, y) in full-res px
    -> dict of SM_KEYS: sm_es_c50_best, sm_es_n50_best, sm_ob_q25_best (the sharpest zone), sm_es_c50_all,
    sm_es_n50_all, sm_ob_q25_all, sm_tiles_q, sm_tiles_total, sm_zone ('x0,y0,x1,y1' full-res px, '' when no
    zone), sm_ms. NaN features (tiles 0) when the mask is empty or too small. debug: returns (dict, dbg) with
    dbg the library's debug buffers (field/cppbox.debug_dict; None on an error), coordinates in crop px."""
    lib = _load()
    if lib is None:
        raise RuntimeError(f'libsharp Subject mode not available: {_state}')
    g = np.asarray(gray)
    if g.dtype != np.uint8 or g.ndim != 2 or g.strides[1] != 1:
        g = np.ascontiguousarray(g, np.uint8)
    h, w = g.shape
    out = _empty_sm()
    dbg = None
    m = np.zeros((h, w), np.uint8)
    if mask_full is not None:
        x0, y0, x1, y1, M = mask_full
        ax, ay = x0 - R0[0], y0 - R0[1]
        xa, xb, ya, yb = max(0, ax), min(w, ax + M.shape[1]), max(0, ay), min(h, ay + M.shape[0])
        if xa < xb and ya < yb:
            m[ya:yb, xa:xb] = M[ya - ay:yb - ay, xa - ax:xb - ax]
    iso = float(iso) if iso is not None and math.isfinite(float(iso)) else 0.0
    f = SubjectFeatures()
    if debug:
        from field import cppbox
        d = cppbox.Debug()
        rc = lib.sharp_measure_mask_debug_u8(g.ctypes.data, w, h, g.strides[0], m.ctypes.data, iso, ctypes.byref(f),
                                             ctypes.byref(d))
        try:
            if rc == 0:
                dbg = cppbox.debug_dict(d)
        finally:
            lib.sharp_debug_free(ctypes.byref(d))
    else:
        rc = lib.sharp_measure_mask_u8(g.ctypes.data, w, h, g.strides[0], m.ctypes.data, iso, ctypes.byref(f))
    out['sm_ms'] = float(f.ms)
    if rc == 0:
        for k in ('es_c50_best', 'es_n50_best', 'ob_q25_best', 'es_c50_all', 'es_n50_all', 'ob_q25_all'):
            out['sm_' + k] = float(getattr(f, k))
        out['sm_tiles_q'], out['sm_tiles_total'] = int(f.tiles_q), int(f.tiles_total)
        z = tuple(f.zone)
        if z[0] >= 0:
            out['sm_zone'] = '%d,%d,%d,%d' % (z[0] + R0[0], z[1] + R0[1], z[2] + R0[0], z[3] + R0[1])
    return (out, dbg) if debug else out
