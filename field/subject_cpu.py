# SPDX-License-Identifier: GPL-3.0-or-later
"""Subject-mode features and the CPU subject finder from the C++ library (libsharp, repository sharplib).

Two things the viewer needs from the library, through the same library handle as the box backend
(field/cppbox.py, so a machine with only the binary works, Windows .dll or Linux .so):

- mask_features(): the Subject-mode features (sharp_mask_ex): the sharpness of the subject's
  tiles, wherever the AF box sits. The subject is the mask of the neural network's segmentation of the
  tracked subject (field/subject.py, field/frame.py subject_sources).
- finder(): the CPU subject finder (sharp_subject_rgb) seeded from a box. Only the Template Tracker uses it,
  as the mask that weights its template (field/track.py finder_mask). There is no Camera or Hybrid subject
  source any more.

Masks travel between the analysis and the viewer as short strings (pack_mask / unpack_mask): the mask's
full-res bounding box and a grid of at most MASK_CELLS cells on its long side, so the library view can
redo the Subject-mode run on exactly the mask the features came from.
"""

import base64, ctypes, math, os, warnings, zlib

import numpy as np

from field import imgapi, submeasure

LONG_MIN = 512  # the search region is decoded at the largest DCT scale keeping >= this long side
MASK_CELLS = 256  # packed masks: at most this many cells on the long side ...
MASK_CELL_MIN = 2  # ... each at least this many full-res px
SM_MARGIN = 40  # grey crop for the mask features: the mask's box + this (band 8 + margin 32), clipped to the image
SM_V = 'm6'  # bump when the Subject-mode features (packing, crop, library zone / coverage / rejection) change; m4: no 2048 px cap on the crop (the whole subject is measured); m5: Subject Fusion, the Fusion Score on the zone is the Subject-mode headline; m6: Anchor Zone, the zone of a frame with an anchor box is the sharpest one that overlaps it
# occluder tile rejection (SHARP_MASK_REJECT) in the Subject mode: experimental and off by default; the viewer
# sets it from its config (occluder_reject). Off: *_all / *_best are the features of every qualifying tile
# (they equal *_raw), sm_tiles_rej 0 and sm_rej ''. The Subject-mode version (sm_version) carries it, so rows
# measured with the other setting count as out of date
REJECT = False
# Defocus Cue (proposed; field/defocus.py) in the Crawl Tracker: off by default, MAGPIE_DEFOCUS_CUE=1 turns it on,
#
DEFOCUS_CUE = os.environ.get('MAGPIE_DEFOCUS_CUE', '0').strip().lower() in ('1', 'on', 'true', 'yes')
SM_KEYS = (
    'sm_es_c50_best',
    'sm_es_n50_best',
    'sm_ob_q25_best',
    'sm_es_c50_all',
    'sm_es_n50_all',
    'sm_ob_q25_all',
    'sm_tiles_q',
    'sm_tiles_total',
    'sm_zone',
    'sm_ms',
    'sm_es_c50_raw',
    'sm_es_n50_raw',
    'sm_ob_q25_raw',
    'sm_tiles_meas',
    'sm_tiles_rej',
    'sm_rej',
)
# the *_all / *_best features are measured after occluder rejection (sharp_mask_ex with
# SHARP_MASK_REJECT: tiles crossed by a sharp foreground object are dropped); *_raw: all tiles before it;
# sm_tiles_meas / sm_tiles_rej: qualifying tiles over all grids, and how many of them were rejected;
# sm_rej: where they were ('x0,y0,x1,y1;...' full-res px, rejected_cells), for the viewer's hatching
_i, _f = ctypes.c_int, ctypes.c_float


class Subject(ctypes.Structure):
    """sharp_subject (include/sharp/subject.h)"""

    _fields_ = [('box', _i * 4), ('conf', _f), ('area', _i), ('ms', _f)]


class SubjectFeatures(ctypes.Structure):
    """sharp_subject_features (include/sharp/mask.h)"""

    _fields_ = [
        ('es_c50_best', _f),
        ('es_n50_best', _f),
        ('ob_q25_best', _f),
        ('es_c50_all', _f),
        ('es_n50_all', _f),
        ('ob_q25_all', _f),
        ('tiles_q', _i),
        ('tiles_total', _i),
        ('zone', _i * 4),
        ('ms', _f),
    ]


class SubjectFeaturesEx(ctypes.Structure):
    """sharp_subject_features_ex (include/sharp/mask.h)"""

    _fields_ = [
        ('es_c50_all_raw', _f),
        ('es_n50_all_raw', _f),
        ('ob_q25_all_raw', _f),
        ('tiles_q_raw', _i),
        ('tiles_measured', _i),
        ('tiles_rejected', _i),
        ('n_tiles', _i),
        ('reject_ms', _f),
        ('reserved', _i * 8),
    ]


class MaskTile(ctypes.Structure):
    """sharp_mask_tile (include/sharp/mask.h)"""

    _fields_ = [
        ('grid', _i),
        ('box', _i * 4),
        ('es_c', _f),
        ('es_n', _f),
        ('cover', _f),
        ('occ_frac', _f),
        ('rejected', _i),
    ]


MASK_REJECT, MASK_KEEP_ALL = 1, 2  # sharp_mask_ex flags
SM_ZONE = 3  # the zone is a SM_ZONE x SM_ZONE block of tiles (the library's mask_zone); anchor_zone mirrors it
TILE_STEP = 160  # the tile lattice step of one grid, px (the library's mask tile)
TILES_CAP = 4096  # minimum size of the tile array; mask_features sizes it to the crop (16 grids of 160 px tiles)


def _tiles_cap(w, h):
    """tile array size for a w x h crop: room for every tile of the 16 grids (a whole-image subject has ~28000)"""
    return max(TILES_CAP, 16 * (w // 160 + 2) * (h // 160 + 2))


_lib = None
_state = None  # None: not probed; '' ok; else the reason the calls are missing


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
    if not all(
        hasattr(lib, n) for n in ('sharp_subject_rgb', 'sharp_measure_mask', 'sharp_mask_debug', 'sharp_mask_ex')
    ):
        _state = f'{cppbox.path} has no Subject-mode calls (sharp_mask_ex); rebuild sharplib'
        return None
    try:
        for sid, cls in ((3, SubjectFeaturesEx), (15, SubjectFeatures), (16, MaskTile), (17, Subject)):
            imgapi.check_struct(lib, 'sharp', sid, cls)  # MASK_EX, SUBJECT_FEATURES, MASK_TILE, SUBJECT
    except imgapi.ImgError as e:
        _state = f'{cppbox.path}: {e}; rebuild sharplib'
        return None
    P, vp, im, bx = ctypes.POINTER, ctypes.c_void_p, ctypes.POINTER(imgapi.IcImage), ctypes.POINTER(imgapi.IcBox)
    i32 = ctypes.c_int32
    lib.sharp_subject_rgb.restype = i32
    lib.sharp_subject_rgb.argtypes = [im, bx, P(Subject), vp]
    lib.sharp_measure_mask.restype = i32
    lib.sharp_measure_mask.argtypes = [im, vp, _f, P(SubjectFeatures)]
    lib.sharp_mask_debug.restype = i32
    lib.sharp_mask_debug.argtypes = [im, vp, _f, P(SubjectFeatures), P(cppbox.Debug)]
    lib.sharp_mask_ex.restype = i32
    lib.sharp_mask_ex.argtypes = [im, vp, vp, _f, i32, P(SubjectFeatures), P(SubjectFeaturesEx), vp, i32, vp]
    _lib, _state = lib, ''
    return lib


def available():
    """the library loads and has the Subject-mode calls (the mask features work)"""
    return _load() is not None


def library_status():
    """'' when available(), else why not (for the viewer's Subject-mode note)"""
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
    return (
        int(round((b[0] - R[0]) / sc)),
        int(round((b[1] - R[1]) / sc)),
        int(round((b[2] - R[0]) / sc)),
        int(round((b[3] - R[1]) / sc)),
    )


def _sub_from_region(mask, conf, R, sc):
    """find_subject-style dict (box full-res, conf, mask covering box) from a region-grid bool mask"""
    ys, xs = np.nonzero(mask.any(1))[0], np.nonzero(mask.any(0))[0]
    if not len(ys):
        return None
    bx0, by0, bx1, by1 = int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1
    box = (R[0] + bx0 * sc, R[1] + by0 * sc, R[0] + bx1 * sc, R[1] + by1 * sc)
    return dict(box=box, conf=float(conf), mask=mask[by0:by1, bx0:bx1].copy())


# ---- the CPU subject finder --------------------------------------------------------------------------------------


def _finder(rgb, rbox):
    """(rc, sharp_subject, region-grid bool mask): the library's plain finder seeded from the box rbox"""
    lib = _load()
    if lib is None:
        raise RuntimeError(f'libsharp Subject mode not available: {_state}')
    a = np.ascontiguousarray(rgb, np.uint8)
    if a.ndim != 3 or a.shape[2] != 3:
        raise ValueError('the subject finder needs an H x W x 3 uint8 array')
    h, w = a.shape[:2]
    out, mask = Subject(), np.zeros((h, w), np.uint8)
    im, _keep = imgapi.view(a)
    rc = lib.sharp_subject_rgb(ctypes.byref(im), ctypes.byref(imgapi.box_of(rbox)), ctypes.byref(out), mask.ctypes.data)
    return rc, out, mask > 0


def cue_live():
    """the Crawl Tracker uses the Defocus Cue: DEFOCUS_CUE on and the library has it (field/defocus.py)"""
    if not DEFOCUS_CUE:
        return False
    from field import defocus

    return defocus.available()


def finder(rgb, R, sc, box):
    """the CPU finder seeded from box. rgb: the region decode (region_grid), box: full-res px -> dict(conf, box
    (full-res), mask (region-grid bool), sub (find_subject-style dict), ms, rc); conf 0 (box, mask, sub None)
    when no subject separates"""
    rc, s, m = _finder(rgb, _to_region(box, R, sc))
    ms = float(s.ms)
    conf = float(s.conf) if rc == 0 else 0.0
    sub = _sub_from_region(m, conf, R, sc) if conf > 0 else None
    if sub is None:
        return dict(conf=0.0, box=None, mask=None, sub=None, ms=ms, rc=rc)
    return dict(conf=conf, box=sub['box'], mask=m, sub=sub, ms=ms, rc=rc)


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
    g = submeasure.mask_cells(m, gw, gh)  # the library's cell count: the same grid, without the GIL
    if g is None:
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
    g = np.unpackbits(np.frombuffer(zlib.decompress(base64.b64decode(p[6])), np.uint8))[: gw * gh]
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
    g = np.unpackbits(np.frombuffer(zlib.decompress(base64.b64decode(p[6])), np.uint8))[: gw * gh]
    g = np.pad(g.reshape(gh, gw).astype(bool), 1)
    xs = np.append(x0 + _cells(x1 - x0, gw), x1)  # pixel edge of each cell column (gw + 1 values)
    ys = np.append(y0 + _cells(y1 - y0, gh), y1)
    out = []

    def runs(v):
        d = np.diff(np.r_[0, v.astype(np.int8), 0])
        return zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0])

    for j in range(gh + 1):  # horizontal edges above cell row j
        for a, b in runs(g[j, 1:-1] != g[j + 1, 1:-1]):
            out.append([int(xs[a]), int(ys[j]), int(xs[b]), int(ys[j])])
    for i in range(gw + 1):  # vertical edges left of cell column i
        for a, b in runs(g[1:-1, i] != g[1:-1, i + 1]):
            out.append([int(xs[i]), int(ys[a]), int(xs[i]), int(ys[b])])
    return out


def sm_region(mask_full, W, H):
    """(x0, y0, x1, y1) full-res grey crop for mask_features: the mask's box + SM_MARGIN, clipped to the image
    (no size cap: the whole subject is measured; the library measures the same region)"""
    x0, y0, x1, y1, M = mask_full
    return max(0, x0 - SM_MARGIN), max(0, y0 - SM_MARGIN), min(W, x1 + SM_MARGIN), min(H, y1 + SM_MARGIN)


def _empty_sm():
    d = {k: float('nan') for k in SM_KEYS}
    d.update(sm_tiles_q=0, sm_tiles_total=0, sm_zone='', sm_ms=0.0, sm_tiles_meas=0, sm_tiles_rej=0, sm_rej='')
    return d


def rejected_cells(tiles):
    """the area of the rejected tiles as merged rectangles [[x0, y0, x1, y1], ...] (image px): the 16 grids
    overlap in 40 px cells; a cell counts when at least half of the qualifying tiles covering it (one per
    grid) were rejected. tiles: [(box, qualifying, rejected), ...]"""
    tiles = [t for t in tiles if t[1]]
    if not any(t[2] for t in tiles):
        return []
    xs = sorted({v for b, _, _ in tiles for v in (b[0], b[2])})
    ys = sorted({v for b, _, _ in tiles for v in (b[1], b[3])})
    B = np.array([b for b, _, _ in tiles], float)
    rj = np.array([r for _, _, r in tiles], bool)
    cx = (np.array(xs[:-1]) + np.array(xs[1:])) / 2
    cy = (np.array(ys[:-1]) + np.array(ys[1:])) / 2
    inx = (B[:, 0, None] <= cx[None]) & (cx[None] < B[:, 2, None])  # tiles x cells along x
    iny = (B[:, 1, None] <= cy[None]) & (cy[None] < B[:, 3, None])
    n = np.einsum('ty,tx->yx', iny.astype(np.int32), inx.astype(np.int32))
    k = np.einsum('ty,tx->yx', (iny & rj[:, None]).astype(np.int32), inx.astype(np.int32))
    on = (n > 0) & (2 * k >= n)
    out = []
    for j in range(on.shape[0]):
        i = 0
        while i < on.shape[1]:
            if on[j, i]:
                a = i
                while i < on.shape[1] and on[j, i]:
                    i += 1
                out.append([int(xs[a]), int(ys[j]), int(xs[i]), int(ys[j + 1])])
            else:
                i += 1
    return out


def _crop_mask(mask_full, R0, shape):
    h, w = shape
    m = np.zeros((h, w), np.uint8)
    if mask_full is not None:
        x0, y0, x1, y1, M = mask_full
        ax, ay = x0 - R0[0], y0 - R0[1]
        xa, xb, ya, yb = max(0, ax), min(w, ax + M.shape[1]), max(0, ay), min(h, ay + M.shape[0])
        if xa < xb and ya < yb:
            m[ya:yb, xa:xb] = M[ya - ay : yb - ay, xa - ax : xb - ax]
    return m


def sm_version():
    """version of the Subject-mode features: SM_V, with 'n' appended when occluder rejection is off (REJECT)"""
    return SM_V if REJECT else SM_V + 'n'


def anchor_zone(tiles, anchor, R0=(0, 0), z=SM_ZONE):
    """Anchor Zone: the sharpest z x z block of tiles whose rectangle overlaps the anchor box, else the library's
    sharpest block of all (the same search as src/sharp.cpp, which returns only that one). tiles: [(grid, (x0, y0, x1,
    y1) crop px, es_c, rejected), ...] (mask_features' tile list); anchor: (x0, y0, x1, y1) in full-res px or
    None; R0: the crop's top-left in full-res px. A block needs at least half of its tiles with a finite es_c and
    none rejected; its rectangle is the union of its tiles. Per grid the best block counts by the median es_c,
    and the best grid wins, as in the library. -> (zone 'x0,y0,x1,y1' full-res px or '', anchored: True when an
    overlapping block was found and used); anchor None gives the library's zone (anchored False)"""
    by = {}
    for g, b, es, rj in tiles:
        by.setdefault(g, []).append((b, es, rj))
    best = {True: (-math.inf, None), False: (-math.inf, None)}  # anchored candidates, all candidates
    for g in sorted(by):
        t = by[g]
        B = np.array([v[0] for v in t], np.int64)
        ix = np.rint((B[:, 0] - B[:, 0].min()) / TILE_STEP).astype(int)
        iy = np.rint((B[:, 1] - B[:, 1].min()) / TILE_STEP).astype(int)
        nx, ny = int(ix.max()) + 1, int(iy.max()) + 1
        zx, zy = min(z, nx), min(z, ny)
        need = (zx * zy + 1) // 2
        keep = np.array([not v[2] for v in t], bool)
        es = np.full((ny, nx), np.nan, np.float32)
        ok = np.isfinite(np.array([v[1] for v in t], np.float32)) & keep
        es[iy[ok], ix[ok]] = np.array([v[1] for v in t], np.float32)[ok]
        big = np.iinfo(np.int64).max
        rect = np.zeros((4, ny, nx), np.int64)
        rect[:2], rect[2:] = big, -big  # tiles that are absent or rejected do not extend the block
        for c in range(4):
            rect[c][iy[keep], ix[keep]] = B[keep, c]
        sw = np.lib.stride_tricks.sliding_window_view
        W = sw(es, (zy, zx)).reshape(ny - zy + 1, nx - zx + 1, -1)
        cnt = np.isfinite(W).sum(-1)
        with warnings.catch_warnings(), np.errstate(all='ignore'):  # blocks without a finite tile warn
            warnings.simplefilter('ignore', RuntimeWarning)
            med = np.where(cnt >= need, np.nanmedian(W, axis=-1), -np.inf)
        r = np.stack(
            [
                sw(rect[c], (zy, zx)).reshape(ny - zy + 1, nx - zx + 1, -1).min(-1)
                if c < 2
                else sw(rect[c], (zy, zx)).reshape(ny - zy + 1, nx - zx + 1, -1).max(-1)
                for c in range(4)
            ]
        )
        for key, sel in (
            (False, np.ones_like(med, bool)),
            (
                True,
                None
                if anchor is None
                else (np.minimum(r[2] + R0[0], anchor[2]) > np.maximum(r[0] + R0[0], anchor[0]))
                & (np.minimum(r[3] + R0[1], anchor[3]) > np.maximum(r[1] + R0[1], anchor[1])),
            ),
        ):
            if sel is None:
                continue
            m = np.where(sel, med, -np.inf)
            j = int(np.argmax(m))
            v = float(m.flat[j])
            if v > best[key][0]:
                yy, xx = divmod(j, m.shape[1])
                best[key] = (v, (int(r[0][yy, xx]), int(r[1][yy, xx]), int(r[2][yy, xx]), int(r[3][yy, xx])))
    for key in (True, False):
        if best[key][1] is not None:
            zr = best[key][1]
            return '%d,%d,%d,%d' % (
                zr[0] + R0[0],
                zr[1] + R0[1],
                zr[2] + R0[0],
                zr[3] + R0[1],
            ), key and anchor is not None
    return '', False


def mask_features(gray, R0, mask_full, iso, debug=False, reject=None, keep_all=False, anchor=None):
    """Subject-mode features (sharp_mask_ex) of the subject mask_full ((x0, y0, x1, y1, full-res
    bool array), as unpack_mask returns) on the grey full-res crop gray whose top-left is R0 (x, y) in
    full-res px -> dict of SM_KEYS: sm_es_c50_best, sm_es_n50_best, sm_ob_q25_best (the sharpest zone),
    sm_es_c50_all, sm_es_n50_all, sm_ob_q25_all (all tiles), sm_tiles_q, sm_tiles_total, sm_zone ('x0,y0,x1,y1'
    full-res px, '' when no zone), sm_ms, and sm_es_c50_raw, sm_es_n50_raw, sm_ob_q25_raw (all tiles before
    occluder rejection), sm_tiles_meas, sm_tiles_rej (qualifying tiles over the 16 grids, and how many were
    rejected). reject: occluder rejection (SHARP_MASK_REJECT; *_all / *_best after it; False = the features of
    sharp_measure_mask); None: the module setting REJECT. keep_all: when rejection drops every tile, keep them all (SHARP_MASK_KEEP_ALL)
    instead of NaN features. anchor: (x0, y0, x1, y1) full-res px or None; Anchor Zone: sm_zone (and
    sm_zone_anchored, True when it overlaps the anchor) comes from anchor_zone; the *_best features stay the library's
    (its sharpest zone). NaN features (tiles 0) when the mask is empty or too small. debug: returns
    (dict, dbg) with dbg the library's debug buffers (field/cppbox.debug_dict; None on an error), coordinates
    in crop px, plus dbg['mask_tiles']: every tile that met the coverage as dict(grid, box (full-res image
    px), es_c, es_n, occ_frac, rejected)."""
    lib = _load()
    if lib is None:
        raise RuntimeError(f'libsharp Subject mode not available: {_state}')
    g = np.asarray(gray)
    if g.dtype != np.uint8 or g.ndim != 2 or g.strides[1] != 1:
        g = np.ascontiguousarray(g, np.uint8)
    h, w = g.shape
    gim, _keep = imgapi.view(g)
    out = _empty_sm()
    dbg = None
    m = _crop_mask(mask_full, R0, (h, w))
    iso = float(iso) if iso is not None and math.isfinite(float(iso)) else 0.0
    f, fx = SubjectFeatures(), SubjectFeaturesEx()
    cap = _tiles_cap(w, h)
    tiles = (MaskTile * cap)()
    if reject is None:
        reject = REJECT
    flags = (MASK_REJECT | (MASK_KEEP_ALL if keep_all else 0)) if reject else 0
    xp = None
    if debug:
        from field import cppbox

        d = cppbox.Debug()
        rc = lib.sharp_mask_ex(
            ctypes.byref(gim),
            m.ctypes.data,
            xp,
            iso,
            flags,
            ctypes.byref(f),
            ctypes.byref(fx),
            ctypes.cast(tiles, ctypes.c_void_p),
            cap,
            ctypes.byref(d),
        )
        try:
            if rc == 0:
                dbg = cppbox.debug_dict(d)
                dbg['mask_tiles'] = [
                    dict(
                        grid=int(t.grid),
                        box=[
                            int(t.box[0]) + R0[0],
                            int(t.box[1]) + R0[1],
                            int(t.box[2]) + R0[0],
                            int(t.box[3]) + R0[1],
                        ],
                        es_c=float(t.es_c),
                        es_n=float(t.es_n),
                        occ_frac=float(t.occ_frac),
                        rejected=bool(t.rejected),
                    )
                    for t in tiles[: min(int(fx.n_tiles), cap)]
                ]
        finally:
            lib.sharp_free_debug(ctypes.byref(d))
    else:
        rc = lib.sharp_mask_ex(
            ctypes.byref(gim),
            m.ctypes.data,
            xp,
            iso,
            flags,
            ctypes.byref(f),
            ctypes.byref(fx),
            ctypes.cast(tiles, ctypes.c_void_p),
            cap,
            None,
        )
    out['sm_ms'] = float(f.ms)
    if rc == 0:
        for k in ('es_c50_best', 'es_n50_best', 'ob_q25_best', 'es_c50_all', 'es_n50_all', 'ob_q25_all'):
            out['sm_' + k] = float(getattr(f, k))
        for k in ('es_c50', 'es_n50', 'ob_q25'):
            out[f'sm_{k}_raw'] = float(getattr(fx, k + '_all_raw'))
        out['sm_tiles_q'], out['sm_tiles_total'] = int(f.tiles_q), int(f.tiles_total)
        out['sm_tiles_meas'], out['sm_tiles_rej'] = int(fx.tiles_measured), int(fx.tiles_rejected)
        if fx.tiles_rejected:
            tl = tiles[: min(int(fx.n_tiles), cap)]
            cells = rejected_cells(
                [
                    (
                        (t.box[0] + R0[0], t.box[1] + R0[1], t.box[2] + R0[0], t.box[3] + R0[1]),
                        math.isfinite(t.es_c),
                        bool(t.rejected),
                    )
                    for t in tl
                ]
            )
            out['sm_rej'] = ';'.join('%d,%d,%d,%d' % tuple(c) for c in cells)
        z = tuple(f.zone)
        if z[0] >= 0:
            out['sm_zone'] = '%d,%d,%d,%d' % (z[0] + R0[0], z[1] + R0[1], z[2] + R0[0], z[3] + R0[1])
        if anchor is not None and z[0] >= 0 and not keep_all:
            tl = tiles[: min(int(fx.n_tiles), cap)]
            out['sm_zone'], out['sm_zone_anchored'] = anchor_zone(
                [(int(t.grid), tuple(int(v) for v in t.box), float(t.es_c), bool(t.rejected)) for t in tl], anchor, R0
            )
    return (out, dbg) if debug else out
