# SPDX-License-Identifier: GPL-3.0-or-later
"""Pan Vectors: the motion between two frames of a burst, split into the background and what moves against it.

View-only. Nothing here feeds a focus value, a band or the tracker; the Motion view of the page (GET /api/motion)
draws the result so a person can compare the two methods on a burst of panned frames. Both methods return the
same record (see pair()), measured on the 1/4-scale grey decode of the two embedded full-size JPEGs.

The two methods:
- dis ("Flow Vectors"): OpenCV's dense inverse search optical flow (medium preset) on the 1/4 grey frames reduced a
  further 2x (1/8 of the full size, INTER_AREA), sampled every DIS_CELL px of the 1/4 frame. The vectors are split by
  split(): a RANSAC affine background model, then the outlier cells are grouped by clusters(). OpenCV is an optional
  dependency (opencv-python-headless, Apache-2.0); without it the method reports itself unavailable.
- mh ("Block Vectors"): the multi-hypothesis block matcher in sharplib (sharp_motion_mh): the top 3 global phase
  correlation peaks plus the zero shift are the hypotheses, and every 24 px block (of the 1/8 frame, 12 px stride)
  keeps the hypothesis whose normalised cross-correlation is best. The dominant hypothesis is the background; blocks
  that a different hypothesis explains clearly better are the foreground. The library is the one cppbox loads
  (MAGPIE_SHARPLIB); a library without sharp_motion_mh reports the method unavailable.

Vectors are in full-size pixels of the unrotated frame (the page rotates the picture by the EXIF orientation and
turns the overlay with it). The code is the numpy port of analysis-scripts/motion/motionlib.py (the research
record) for the split and the clusters; the numpy block matcher of that record is superseded by sharplib.
"""

import ctypes, hashlib, json, math, os, threading, time
from collections import OrderedDict

import numpy as np

MOTION_V = 1  # bump when a vector, the background model or a cluster can change (cache key of the stored pairs)
METHODS = ('dis', 'mh')
QS = 4  # grey decode scale: 1/4 of the full size (2048 x 1366 px for 8192 px)
DIS_REDUCE = 2  # DIS runs on the 1/4 grey frames reduced this many times more (INTER_AREA)
DIS_CELL = 32  # DIS flow is sampled on a lattice of this pitch, px of the 1/4 frame
TAU = 2.5  # background inlier distance, px of the 1/4 frame (10 full-size px), before the speed term
TAU_REL = 0.05  # the inlier distance grows by this share of the median vector length (flow error is relative)
RANSAC_ITERS = 200  # affine background: random 3-cell samples
MIN_CELLS = {'dis': 4, 'mh': 6}  # smallest foreground cluster, grid cells
MAX_CLUSTER = 0.4  # a cluster whose box covers more than this share of the frame is not an object: dropped
MAX_CLUSTERS = 8  # clusters returned per pair (largest first)
GREYS = 8  # decoded 1/4 grey frames kept in memory (a burst walk reuses each frame for two pairs)
SOFT_CAP = 1000  # entries of the stored-pair folder that trigger a trim of the oldest files

_lock = threading.Lock()
_grey = OrderedDict()
_mh = [None, '']  # the sharplib handle with sharp_motion_mh bound (None when unavailable), the reason
_cvmod = [None, '']  # the cv2 module (None when unavailable), the reason

_i, _f = ctypes.c_int, ctypes.c_float


class _MhParams(ctypes.Structure):
    _fields_ = [('block', _i), ('step', _i), ('hyps', _i), ('jitter', _i), ('ncc_min', _f), ('margin', _f)]


class _MhInfo(ctypes.Structure):
    _fields_ = [
        ('nx', _i),
        ('ny', _i),
        ('grid_x0', _f),
        ('grid_y0', _f),
        ('grid_step', _f),
        ('block', _i),
        ('nh', _i),
        ('dom', _i),
        ('hyp_dx', _i * 8),
        ('hyp_dy', _i * 8),
        ('votes', _i * 8),
        ('fg', _i),
        ('ok', _i),
        ('ms', _f),
    ]


def _cv():
    """-> cv2 (single thread) or None; the reason is kept in _cvmod[1]"""
    with _lock:
        if _cvmod[0] is None and not _cvmod[1]:
            try:
                import cv2

                cv2.setNumThreads(1)
                if not hasattr(cv2, 'DISOpticalFlow_create'):
                    raise ImportError('this OpenCV build has no DISOpticalFlow')
                _cvmod[0] = cv2
            except Exception as e:  # missing, or a broken install: the method is off, nothing else is
                _cvmod[1] = f'OpenCV is not installed (pip install opencv-python-headless): {e}'
        return _cvmod[0]


def _sharp():
    """-> the sharplib handle with sharp_motion_mh bound, or None; the reason is kept in _mh[1]"""
    with _lock:
        if _mh[0] is None:
            from field import cppbox

            lib = cppbox.load()
            if lib is None:
                _mh[1] = f'sharplib is not available: {cppbox.error or "not found"}'
            elif not hasattr(lib, 'sharp_motion_mh'):
                _mh[1] = f'{cppbox.path} has no sharp_motion_mh; rebuild sharplib (branch motion-mh)'
            else:
                vp, st, i = ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_int
                lib.sharp_motion_mh.restype = i
                lib.sharp_motion_mh.argtypes = [
                    vp,
                    vp,
                    i,
                    i,
                    st,
                    ctypes.POINTER(_MhParams),
                    vp,
                    vp,
                    vp,
                    vp,
                    ctypes.POINTER(_MhInfo),
                ]
                lib.sharp_mh_params_default.restype = None
                lib.sharp_mh_params_default.argtypes = [ctypes.POINTER(_MhParams)]
                _mh[0], _mh[1] = lib, ''
        return _mh[0]


def available():
    """-> {method: {ok, why}} for every method: whether it can run here and, when not, the reason (shown by the page
    as the tooltip of the greyed-out button)"""
    out = {}
    out['dis'] = dict(ok=_cv() is not None, why=_cvmod[1])
    out['mh'] = dict(ok=_sharp() is not None, why=_mh[1])
    return out


def file_key(p):
    """-> a string naming the file's content for the caches (path, size, modified second)"""
    return f'{os.path.abspath(p)}:{os.path.getsize(p)}:{int(os.path.getmtime(p))}'


def grey_of(key, jpg_of):
    """-> (grey uint8 at 1/QS, full width, full height) of one frame; jpg_of() returns its full-size JPEG bytes. The
    last GREYS frames stay in memory."""
    with _lock:
        if key in _grey:
            _grey.move_to_end(key)
            return _grey[key]
    from field import tjdec

    jpg = jpg_of()
    w, h, _ = tjdec.header(jpg)
    v = (np.ascontiguousarray(tjdec.decode_gray(jpg, None, scale=QS)), int(w), int(h))
    with _lock:
        _grey[key] = v
        while len(_grey) > GREYS:
            _grey.popitem(last=False)
    return v


# ---- the estimators --------------------------------------------------------------------------------------


def flow_dis(a, b):
    """OpenCV DIS flow from frame a to frame b (1/QS grey), both reduced DIS_REDUCE times first. -> (X, Y, vx, vy, ms):
    the lattice of DIS_CELL px (1/QS px, cell centres) and the flow there in px of the 1/QS frame, ms the time of the
    flow including the reduction"""
    cv2 = _cv()
    t = time.perf_counter()
    s = DIS_REDUCE
    A = cv2.resize(a, (a.shape[1] // s, a.shape[0] // s), interpolation=cv2.INTER_AREA)
    B = cv2.resize(b, (b.shape[1] // s, b.shape[0] // s), interpolation=cv2.INTER_AREA)
    d = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    f = d.calc(A, B, None)
    ms = 1e3 * (time.perf_counter() - t)
    g = DIS_CELL // s
    h, w = f.shape[:2]
    ys, xs = np.arange(g // 2, h - g // 2 + 1, g), np.arange(g // 2, w - g // 2 + 1, g)
    X, Y = np.meshgrid(xs, ys)
    return (X * s).astype(np.float32), (Y * s).astype(np.float32), f[Y, X, 0] * s, f[Y, X, 1] * s, ms


def block_mh(a, b):
    """sharplib multi-hypothesis block matching from frame a to frame b (1/QS grey, same shape). -> (X, Y, vx, vy, fg,
    ok, bg, ms): block centres and shifts in px of the 1/QS frame (a block without a test keeps the background
    shift), fg and ok boolean grids, bg the dominant hypothesis (background) shift, ms the library's own time"""
    lib = _sharp()
    h, w = a.shape
    par, info = _MhParams(), _MhInfo()
    lib.sharp_mh_params_default(ctypes.byref(par))
    rc = lib.sharp_motion_mh(
        a.ctypes.data, b.ctypes.data, w, h, a.strides[0], ctypes.byref(par), None, None, None, None, ctypes.byref(info)
    )
    if rc:
        raise ValueError(f'sharp_motion_mh failed ({rc})')
    ny, nx = info.ny, info.nx
    vx, vy = np.zeros((ny, nx), np.float32), np.zeros((ny, nx), np.float32)
    hyp = np.zeros((ny, nx), np.int8)
    rc = lib.sharp_motion_mh(
        a.ctypes.data,
        b.ctypes.data,
        w,
        h,
        a.strides[0],
        ctypes.byref(par),
        vx.ctypes.data,
        vy.ctypes.data,
        None,
        hyp.ctypes.data,
        ctypes.byref(info),
    )
    if rc:
        raise ValueError(f'sharp_motion_mh failed ({rc})')
    xs = info.grid_x0 + info.grid_step * np.arange(nx, dtype=np.float32)
    ys = info.grid_y0 + info.grid_step * np.arange(ny, dtype=np.float32)
    X, Y = np.meshgrid(xs, ys)
    ok = hyp >= 0
    fg = ok & (hyp != info.dom)
    bg = (float(info.hyp_dx[info.dom]), float(info.hyp_dy[info.dom]))
    return X, Y, vx, vy, fg, ok, bg, float(info.ms)


# ---- the split -------------------------------------------------------------------------------------------


def _affine_fit(x, y, vx, vy):
    M = np.stack([np.ones_like(x), x, y], 1)
    return np.linalg.lstsq(M, vx, rcond=None)[0], np.linalg.lstsq(M, vy, rcond=None)[0]


def _affine_pred(p, x, y):
    return p[0][0] + p[0][1] * x + p[0][2] * y, p[1][0] + p[1][1] * x + p[1][2] * y


def split(X, Y, vx, vy, fw, fh, seed=0):
    """robust split of a flow lattice into the background and the rest: RANSAC affine model (RANSAC_ITERS samples of 3
    cells, an inlier lies within tau of the model, then three refits on the inliers). tau = TAU + TAU_REL x the median
    vector length, in px of the 1/QS frame. Cells whose content would leave the frame (position plus the median
    vector outside fw x fh, the 1/QS frame size) are not valid. A fixed seed makes a pair repeatable. -> None when
    fewer than 6 cells are valid, else dict(bg the model's vector at the frame centre, inl and ok boolean grids, rx
    and ry the residual vectors, share of inliers among the valid cells)"""
    x, y, ux, uy = X.ravel(), Y.ravel(), vx.ravel(), vy.ravel()
    ok = np.isfinite(ux) & np.isfinite(uy)
    if ok.sum() < 6:
        return None
    m0 = (np.median(ux[ok]), np.median(uy[ok]))
    tau = TAU + TAU_REL * math.hypot(*m0)
    ok &= (x + m0[0] > 0) & (x + m0[0] < fw) & (y + m0[1] > 0) & (y + m0[1] < fh)
    if ok.sum() < 6:
        return None
    rng = np.random.default_rng(seed)
    idx = np.flatnonzero(ok)
    best, bn = None, -1
    for _ in range(RANSAC_ITERS):
        s = rng.choice(idx, 3, replace=False)
        try:
            p = _affine_fit(x[s], y[s], ux[s], uy[s])
        except np.linalg.LinAlgError:
            continue
        ex, ey = _affine_pred(p, x, y)
        n = int((ok & (np.hypot(ux - ex, uy - ey) < tau)).sum())
        if n > bn:
            best, bn = p, n
    p = best
    for _ in range(3):
        ex, ey = _affine_pred(p, x, y)
        inl = ok & (np.hypot(ux - ex, uy - ey) < tau)
        if inl.sum() < 4:
            break
        p = _affine_fit(x[inl], y[inl], ux[inl], uy[inl])
    ex, ey = _affine_pred(p, x, y)
    rx, ry = ux - ex, uy - ey
    inl = ok & (np.hypot(rx, ry) < tau)
    bg = tuple(float(v) for v in _affine_pred(p, np.array(fw / 2.0), np.array(fh / 2.0)))
    return dict(
        bg=bg,
        inl=inl.reshape(X.shape),
        ok=ok.reshape(X.shape),
        rx=rx.reshape(X.shape),
        ry=ry.reshape(X.shape),
        share=float(inl.sum() / ok.sum()),
    )


def clusters(X, Y, sp, min_cells, step, fw, fh):
    """groups of 8-neighbour outlier cells (valid, not background) of a split. A group needs min_cells cells, and its
    box (cell centres +- step/2, px of the 1/QS frame) may cover at most MAX_CLUSTER of the fw x fh frame. -> (list
    of dict(cells, box (x0, y0, x1, y1), v the mean residual vector, res the mean residual length) largest first,
    label grid: 0 for no cluster, k for the k-th cluster of that list)"""
    out_ = sp['ok'] & ~sp['inl']
    h, w = out_.shape
    seen = np.zeros_like(out_)
    found = []
    for sy in range(h):
        for sx in range(w):
            if not out_[sy, sx] or seen[sy, sx]:
                continue
            st, cells = [(sy, sx)], []
            seen[sy, sx] = True
            while st:
                cy, cx = st.pop()
                cells.append((cy, cx))
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < h and 0 <= nx < w and out_[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            st.append((ny, nx))
            if len(cells) >= min_cells:
                found.append(np.array(cells))
    found.sort(key=lambda c: -len(c))
    res, lab = [], np.zeros(out_.shape, np.int16)
    for c in found:
        xs, ys = X[c[:, 0], c[:, 1]], Y[c[:, 0], c[:, 1]]
        box = (
            float(xs.min() - step / 2),
            float(ys.min() - step / 2),
            float(xs.max() + step / 2),
            float(ys.max() + step / 2),
        )
        if (box[2] - box[0]) * (box[3] - box[1]) >= MAX_CLUSTER * fw * fh:
            continue
        rx, ry = sp['rx'][c[:, 0], c[:, 1]], sp['ry'][c[:, 0], c[:, 1]]
        res.append(
            dict(cells=len(c), box=box, v=(float(rx.mean()), float(ry.mean())), res=float(np.hypot(rx, ry).mean()))
        )
        lab[c[:, 0], c[:, 1]] = len(res)
        if len(res) == MAX_CLUSTERS:
            break
    return res, lab


# ---- one pair --------------------------------------------------------------------------------------------


def _r(v, n=1):
    return np.round(np.asarray(v, np.float64) * QS, n).tolist()


def pair(method, ga, gb):
    """the Pan Vectors of one frame pair. method: 'dis' or 'mh'; ga, gb: (grey at 1/QS, full width, full height) of the
    first and the second frame (same size). -> dict(method, v MOTION_V, w, h full size px, nx, ny, x0, y0, step the
    lattice (full-size px, cell centres), vx, vy flat row-major vectors in full-size px, cls flat labels (-1 not valid,
    0 background, k the k-th cluster), bg [dx, dy] full-size px, share of valid cells on the background, clusters [{box
    [x0, y0, x1, y1], v [dx, dy], res, cells}], ms the estimator's time, split_ms the split and cluster time); or
    dict(error=...) when the method cannot run or the frames differ in size"""
    a, W, H = ga
    b, W2, H2 = gb
    if method not in METHODS:
        return dict(error=f'unknown method {method}')
    av = available()[method]
    if not av['ok']:
        return dict(error=av['why'])
    if a.shape != b.shape or (W, H) != (W2, H2):
        return dict(error='the two frames differ in size')
    fh, fw = a.shape
    if method == 'dis':
        X, Y, vx, vy, ms = flow_dis(a, b)
        t = time.perf_counter()
        sp = split(X, Y, vx, vy, fw, fh)
        if sp is None:
            return dict(error='too few valid vectors for a background model')
        step = float(X[0, 1] - X[0, 0]) if X.shape[1] > 1 else float(DIS_CELL)
    else:
        X, Y, vx, vy, fg, ok, bg, ms = block_mh(a, b)
        t = time.perf_counter()
        bx, by = bg
        sp = dict(bg=bg, inl=ok & ~fg, ok=ok, rx=vx - bx, ry=vy - by, share=float((ok & ~fg).sum() / max(1, ok.sum())))
        step = float(X[0, 1] - X[0, 0]) if X.shape[1] > 1 else 24.0
    cl, lab = clusters(X, Y, sp, MIN_CELLS[method], step, fw, fh)
    cls = np.where(sp['ok'], np.where(lab > 0, lab, 0), -1)
    split_ms = 1e3 * (time.perf_counter() - t)
    return dict(
        method=method,
        v=MOTION_V,
        w=W,
        h=H,
        nx=int(X.shape[1]),
        ny=int(X.shape[0]),
        x0=float(X[0, 0]) * QS,
        y0=float(Y[0, 0]) * QS,
        step=step * QS,
        vx=_r(np.where(sp['ok'], vx, 0).ravel()),
        vy=_r(np.where(sp['ok'], vy, 0).ravel()),
        cls=cls.ravel().astype(int).tolist(),
        bg=_r(sp['bg']),
        share=round(sp['share'], 3),
        clusters=[dict(box=_r(c['box']), v=_r(c['v']), res=round(c['res'] * QS, 1), cells=c['cells']) for c in cl],
        ms=round(ms, 1),
        split_ms=round(split_ms, 1),
    )


# ---- the stored pairs ------------------------------------------------------------------------------------


def _path(cache_dir, method, ka, kb):
    h = hashlib.sha1(f'{MOTION_V}|{method}|{ka}|{kb}'.encode()).hexdigest()[:24]
    return os.path.join(cache_dir, 'motion', f'{h}.json')


def stored(cache_dir, method, ka, kb):
    """-> the stored result of the pair, or None (also when the file is unreadable)"""
    try:
        with open(_path(cache_dir, method, ka, kb), encoding='utf-8') as f:
            r = json.load(f)
        return r if r.get('v') == MOTION_V else None
    except (OSError, ValueError):
        return None


def store(cache_dir, method, ka, kb, r):
    """keep a successful result in the state folder (atomic write); an error result is never stored. The folder keeps
    about SOFT_CAP files: the oldest are removed when it grows past that."""
    if 'error' in r:
        return
    p = _path(cache_dir, method, ka, kb)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = f'{p}.{os.getpid()}.{threading.get_ident()}.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(r, f, separators=(',', ':'))
        os.replace(tmp, p)
        fs = [e for e in os.scandir(os.path.dirname(p)) if e.name.endswith('.json')]
        if len(fs) > SOFT_CAP + 100:
            for e in sorted(fs, key=lambda e: e.stat().st_mtime)[: len(fs) - SOFT_CAP]:
                os.remove(e.path)
    except OSError:
        pass  # a full disk or a read-only folder loses the cache, not the result


def cache_files(cache_dir):
    """-> the stored pair files (paths), for the Caches section"""
    d = os.path.join(cache_dir, 'motion')
    try:
        return [os.path.join(d, n) for n in os.listdir(d) if n.endswith('.json')]
    except OSError:
        return []
