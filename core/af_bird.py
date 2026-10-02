#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Analyse R5 II stills of bird-sim.html: AF box vs. ground-truth bird per frame.

usage: python3 core/af_bird.py DIR_OR_FILE... [--out PREFIX] [--from R52_1400] [--to R52_1500] [--jpg]

Input: CR3 raws (the full-size JPEG embedded in each is analysed) or in-camera JPEGs of
any size (L/M/S1/S2); a folder is read for its CR3s, or its JPGs if it has no CR3s or
--jpg is given (RAW+JPEG folders).

Shoot freely: series are sorted by the AF settings recorded in each file
(Servo case and TS/A-D or Case Auto setting, AF area, subject, eye detection,
whole-area tracking, drive) and by the takeoff scenario on the screen barcode.
Per-file results are cached in PREFIX_cache.json, so re-runs only process new files.

Per still:
  - ground truth from the screen: corner markers -> homography, barcode ->
    takeoff rep, ms since takeoff, bird centre and size (see bird-sim.html)
  - AF data from the maker notes: AF area mode, number of valid AF areas,
    their boxes, focus distance, Servo case / TS / A/D settings
  - classification: 'single' (one box = subject tracked) or 'multi' (many
    small boxes = no subject), and whether the box is on the bird / the eye
  - sharpness of the barcode (screen plane) and of the bird's eye region
  - depth pages (monitor turned away from the camera, barcode sync 1100): the
    distance of every screen point from the homography, lens focal length and
    screen width (--screen-mm); where the lens focused from the sharpest part of
    the random-dot focus strip; and the focus error at the bird's head, in mm
    and in depth-of-field units (|err| <= 1 = within the depth of field)

Outputs PREFIX_frames.csv, PREFIX_summary.txt, PREFIX_timeline.png.
"""

import argparse, atexit, csv, glob, io, json, multiprocessing.util, os, shutil, struct, subprocess, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from PIL import Image

try:
    import simplejpeg  # optional, ~15 % faster than PIL here
except ImportError:
    simplejpeg = None

# numeric values
NUM_TAGS = [
    'ValidAFPoints',
    'NumAFPoints',
    'AFImageWidth',
    'AFImageHeight',
    'AFAreaWidths',
    'AFAreaHeights',
    'AFAreaXPositions',
    'AFAreaYPositions',
    'FocusDistanceLower',
    'FocusDistanceUpper',
    'ExposureTime',
    'ISO',
    'FocalLength',
    'FNumber',
]
# printed values; SETTING_TAGS define a series
SETTING_TAGS = [
    'ServoAFCharacteristics',
    'CaseAutoSetting',
    'AFTrackingSensitivity',
    'AFAccelDecelTracking',
    'AFAreaMode',
    'SubjectToDetect',
    'EyeDetection',
    'WholeAreaTracking',
    'ContinuousDrive',
]
TEXT_TAGS = ['SubSecDateTimeOriginal', 'LensModel'] + SETTING_TAGS
SCEN = {
    1: 'slow',
    2: 'medium',
    3: 'fast',
    4: 'looks away+medium',
    5: 'fast+turns away',
    # bird-sim2.html flight types (stored as 10 + type)
    11: 'wander',
    12: 'zigzag',
    13: 'stop-go',
    14: 'dart',
    15: 'hover',
    16: 'straight',
}
# bird-sim.html kinematics at speed 1: v0 (H/s), acceleration (H/s^2)
KIN = {1: (0.4, 8), 2: (0.8, 20), 3: (1.5, 45), 4: (0.8, 20), 5: (1.5, 45)}

# bird-sim.html layout, in canvas heights (H) unless noted
MARK = 0.05  # corner marker size
ROW_GAP = 0.005
# barcode geometries: (rows, row height, band height, sync patterns tried)
GEOMS = [
    (
        3,
        0.035,
        0.125,
        [
            (1, 1, 0, 0),
            (1, 0, 0, 1),  # depth layout (turned monitor, focus strip); 1001 = mirrored
            (1, 0, 1, 0),
            (1, 0, 0, 0),
        ],
    ),  # bird-sim2.html (erratic / hold); 1000 = mirrored
    (3, 0.035, 0.125, [(1, 1, 1, 0)]),  # flat layout: 3 rows, second bird + occlusion
    (2, 0.04, 0.10, [(1, 1, 0, 1), (1, 0, 1, 1)]),
]  # older 2-row pages (Gray / binary+checksum)
# drawn bird, relative to body centre, in body heights s (x forward, y down)
EYE = (0.60, -0.46)
HEAD = (0.50, -0.42)
HEAD_BOX = 0.8  # AF box smaller than this (body heights) = head/eye box, else body box
RULER = (0.01, 0.04)  # focus strip, y range (between the corner markers in x)
RULER_BINS = 64
SENSOR_MM = 36.0  # full-frame sensor width
COC_MM = 0.03  # circle of confusion for the depth of field
SCREEN_MM = 597.0  # visible screen width (27" 16:9); set with --screen-mm
BOX = (-1.2, 1.0, -1.4, 0.6)  # x0, x1, y0, y1: body, head, tail, raised wings


def exif(paths):
    out = subprocess.run(
        ['exiftool', '-j', '-q'] + ['-' + t + '#' for t in NUM_TAGS] + ['-' + t for t in TEXT_TAGS] + paths,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return {os.path.basename(d['SourceFile']): d for d in json.loads(out)}


def exif_args():
    return ['-j', '-q'] + ['-' + t + '#' for t in NUM_TAGS] + ['-' + t for t in TEXT_TAGS]


# ---- fast per-file input: CR3 header + embedded JPEG, read directly ----
WINDOWS = sys.platform == 'win32'


def _pread(fd, n, off):
    """os.pread where it exists (Linux, macOS); lseek + read on Windows, which has no pread"""
    if hasattr(os, 'pread'):
        return os.pread(fd, n, off)
    os.lseek(fd, off, os.SEEK_SET)
    out = b''
    while len(out) < n:
        chunk = os.read(fd, n - len(out))
        if not chunk:
            break
        out += chunk
    return out


def read_cr3(path):
    """-> (header bytes up to and including the mdat box header, full-size JPEG bytes).
    CR3 is ISO-BMFF; the first 'trak' of 'moov' holds the full-size JPEG (what
    exiftool calls JpgFromRaw) as a single sample: offset from co64/stco, size
    from stsz. All maker notes are in 'moov' / the uuid boxes before 'mdat', so
    exiftool on the header alone gives the same tags. POSIX_FADV_RANDOM stops the
    kernel reading ahead the whole 25 MB file (only ~4 MB are needed)."""
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_BINARY', 0))  # O_BINARY: Windows only
    try:
        if hasattr(os, 'posix_fadvise'):
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_RANDOM)
        head = _pread(fd, 512 * 1024, 0)
        pos, mdat, moov = 0, None, None
        while pos + 8 <= len(head):
            size, typ = struct.unpack_from('>I4s', head, pos)
            hl = 8
            if size == 1:
                size, hl = struct.unpack_from('>Q', head, pos + 8)[0], 16
            if typ == b'moov':
                moov = (pos + hl, pos + size)
            if typ == b'mdat':
                mdat = pos + hl
                break
            if size < 8:
                break
            pos += size
            if pos + 16 > len(head):
                head += _pread(fd, pos + 64 * 1024 - len(head), len(head))
        if mdat is None or moov is None:
            raise ValueError(f'{path}: no moov/mdat')
        head = head[:mdat]

        def kids(a, b):
            while a + 8 <= b:
                size, typ = struct.unpack_from('>I4s', head, a)
                hl = 8
                if size == 1:
                    size, hl = struct.unpack_from('>Q', head, a + 8)[0], 16
                yield typ, a + hl, a + size
                a += size

        def child(a, b, name):
            return next(((x, y) for t, x, y in kids(a, b) if t == name), None)

        trak = child(*moov, b'trak')
        stbl = child(*child(*child(*trak, b'mdia'), b'minf'), b'stbl')
        sz = child(*stbl, b'stsz')
        size = struct.unpack_from('>I', head, sz[0] + 4)[0] or struct.unpack_from('>I', head, sz[0] + 12)[0]
        co = child(*stbl, b'co64')
        if co:
            off = struct.unpack_from('>Q', head, co[0] + 8)[0]
        else:
            off = struct.unpack_from('>I', head, child(*stbl, b'stco')[0] + 8)[0]
        jpg = _pread(fd, size, off)
        if len(jpg) != size or jpg[:2] != b'\xff\xd8':
            raise ValueError(f'{path}: bad embedded JPEG')
        return head, jpg
    finally:
        os.close(fd)


class ExifTool:
    """One persistent exiftool (-stay_open) per worker process."""

    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix='af_bird_', dir='/dev/shm' if os.path.isdir('/dev/shm') else None)
        self.p = subprocess.Popen(
            ['exiftool', '-stay_open', 'True', '-@', '-'],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        atexit.register(self.close)  # main process
        multiprocessing.util.Finalize(self, self.close, exitpriority=10)  # pool workers skip atexit

    def meta(self, name, head):
        """exiftool -j on the CR3 header bytes, stored under the file's own name"""
        tmp = os.path.join(self.dir, name)
        with open(tmp, 'wb') as f:
            f.write(head)
        try:
            return self.meta_file(tmp)
        finally:
            os.unlink(tmp)

    def meta_file(self, path):
        """exiftool -j on a file as it is (in-camera JPEGs)"""
        # a numbered -execute: with -q, exiftool prints '{readyN}' but no plain '{ready}'
        # on Windows, file names reach exiftool as UTF-8 and its output lines end in CR LF
        args = exif_args() + (['-charset', 'filename=utf8'] if WINDOWS else [])
        self.p.stdin.write(('\n'.join(args + [path, '-execute1']) + '\n').encode('utf-8'))
        self.p.stdin.flush()
        out = b''
        while not out.endswith((b'{ready1}\n', b'{ready1}\r\n')):
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError('exiftool died')
            out += line
        return json.loads(out[: out.rindex(b'{ready1}')])[0]

    def close(self):
        if self.p.poll() is not None:
            return shutil.rmtree(self.dir, ignore_errors=True)
        try:
            self.p.stdin.write(b'-stay_open\nFalse\n')
            self.p.stdin.flush()
            self.p.wait(5)
        except Exception:
            pass
        shutil.rmtree(self.dir, ignore_errors=True)


_ET = None


def analyse_path(path):
    global _ET
    if _ET is None:
        _ET = ExifTool()
    name = os.path.basename(path)
    if path.lower().endswith(('.jpg', '.jpeg')):
        with open(path, 'rb') as f:
            jpg = f.read()
        e = _ET.meta_file(path)
    else:
        head, jpg = read_cr3(path)
        e = _ET.meta(name, head)
    if simplejpeg is not None and os.environ.get('AF_BIRD_DECODER') != 'pil':
        # same libjpeg-turbo decode as PIL (pixel-identical), straight into a numpy array
        full = simplejpeg.decode_jpeg(jpg, 'RGB')
    else:
        im = Image.open(io.BytesIO(jpg))
        full = Frame(im) if im.mode == 'RGB' else np.asarray(im.convert('RGB'))
    return analyse_image(full, e, name)


_SUB_OK = set()


class Frame:
    """The decoded RGB frame as far as analyse_image uses it (shape, full[::k, ::k],
    crops), taken straight from the PIL image: np.asarray() of the whole frame
    would copy all 134 MB. full[::k, ::k] = a nearest-neighbour affine transform
    that samples input pixel (k*x, k*y) for output pixel (x, y); checked once per
    frame size and k against an index image, else the numpy path is used."""

    def __init__(self, im):
        self.im = im
        self.shape = (im.size[1], im.size[0], 3)
        self._np = None

    def array(self):
        if self._np is None:
            self._np = np.asarray(self.im)
        return self._np

    def _sub(self, im, k):
        W, H = im.size
        return im.transform(
            ((W + k - 1) // k, (H + k - 1) // k), Image.AFFINE, (k, 0, 0.5 - k / 2, 0, k, 0.5 - k / 2), Image.NEAREST
        )

    def __getitem__(self, key):
        H, W = self.shape[:2]
        ys, xs = key
        (y0, y1, dy), (x0, x1, dx) = ys.indices(H), xs.indices(W)
        if dy == dx == 1:
            if y1 <= y0 or x1 <= x0:
                return np.zeros((max(0, y1 - y0), max(0, x1 - x0), 3), np.uint8)  # empty, same shape as numpy's
            return np.asarray(self.im.crop((x0, y0, x1, y1)))
        if dy == dx and y0 == x0 == 0 and y1 == H and x1 == W and dy > 1:
            if (W, H, dy) not in _SUB_OK:
                idx = np.arange(W * H, dtype=np.int32).reshape(H, W)
                got = np.asarray(self._sub(Image.fromarray(idx), dy))
                if not np.array_equal(got, idx[::dy, ::dy]):
                    return self.array()[key]
                _SUB_OK.add((W, H, dy))
            return np.asarray(self._sub(self.im, dy))
        return self.array()[key]


class Lum:
    """full.mean(2) computed only for the crops that are read. Same values as
    slicing the whole-frame luminance; a crop that would be a strided (non
    C-contiguous) view of the whole frame is returned as a strided view too, so
    that .mean() sums in the same order and gives bit-identical results."""

    def __init__(self, full):
        self.full, self.shape = full, full.shape[:2]

    def __getitem__(self, key):
        c = self.full[key].mean(2)
        h, w = c.shape
        if h > 1 and 0 < w < self.shape[1]:
            buf = np.empty((h, w + 1))
            buf[:, :w] = c
            return buf[:, :w]
        return c


def settings_key(e):
    g = lambda k: str(e.get(k, '?'))
    if 'auto' in g('ServoAFCharacteristics').lower():
        case = f"CaseAuto {g('CaseAutoSetting')}"
    else:
        case = f"{g('ServoAFCharacteristics')} TS {g('AFTrackingSensitivity')} AD {g('AFAccelDecelTracking')}"
    return (
        f"{case} | {g('AFAreaMode')} | subj {g('SubjectToDetect')} eye {g('EyeDetection')} "
        f"WAT {g('WholeAreaTracking')} | {g('ContinuousDrive')}"
    )


def af_boxes(e, img_w=None, img_h=None):
    """AF areas in image pixels (x0, y0, x1, y1). Canon stores centres
    relative to the image centre with +y up, in AFImageWidth x AFImageHeight
    pixels; they are scaled to the analysed image if that is smaller (M/S JPEGs)."""
    n = int(e.get('ValidAFPoints') or 0)
    if not n:
        return []
    arr = lambda k: [int(v) for v in str(e[k]).split()][:n]
    W, H = e['AFImageWidth'], e['AFImageHeight']
    out = []
    for w, h, x, y in zip(arr('AFAreaWidths'), arr('AFAreaHeights'), arr('AFAreaXPositions'), arr('AFAreaYPositions')):
        cx, cy = W / 2 + x, H / 2 - y
        out.append((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
    if img_w and img_h and (img_w, img_h) != (W, H):
        sx, sy = img_w / W, img_h / H
        out = [(x0 * sx, y0 * sy, x1 * sx, y1 * sy) for x0, y0, x1, y1 in out]
    return out


# ---- screen geometry ----
def components(mask):
    """4-connected components, largest first: [(size, array of (row, col))]."""
    pts = np.argwhere(mask)
    if not len(pts):
        return []
    w = mask.shape[1]
    lin = pts[:, 0] * w + pts[:, 1]
    parent = np.arange(len(pts))
    pos = {v: i for i, v in enumerate(lin)}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, v in enumerate(lin):
        for nb in (v - 1 if v % w else -1, v - w):
            j = pos.get(nb)
            if j is not None:
                a, b = find(i), find(j)
                if a != b:
                    parent[a] = b
    roots = np.array([find(i) for i in range(len(pts))])
    out = [(int((roots == r).sum()), pts[roots == r]) for r in np.unique(roots)]
    return sorted(out, key=lambda c: -c[0])


def components_fast(mask, top=5):
    """components() via row runs: [(size, array of (row, col))], largest first,
    each component's pixels in row-major order as np.argwhere gives them.
    components() breaks size ties by union-find root order, which this doesn't
    reproduce, so -> None when two of the `top` largest components (> 30 px,
    the only ones locate_screen uses) have the same size; the caller then falls
    back to components()."""
    h, w = mask.shape
    m = np.zeros((h, w + 2), np.int8)
    m[:, 1:-1] = mask
    d = np.diff(m, axis=1)
    nz = np.flatnonzero(d)  # run starts (+1) and ends (-1, exclusive), row-major
    up = d.ravel()[nz] > 0
    sr, sc = np.divmod(nz[up], w + 1)
    ec = nz[~up] % (w + 1)
    n = len(sr)
    if not n:
        return []
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    rows = sr.tolist()
    s0 = sc.tolist()
    e0 = ec.tolist()
    # runs of each row: index range
    first = np.searchsorted(sr, np.arange(h + 1)).tolist()
    ys = np.unique(sr)
    for y in ys[1:][np.diff(ys) == 1].tolist():  # rows with runs right below a row with runs
        a, a1 = first[y - 1], first[y]  # previous row's runs
        b, b1 = first[y], first[y + 1]
        while a < a1 and b < b1:  # 4-connected: column ranges overlap
            if e0[a] > s0[b] and e0[b] > s0[a]:
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[ra] = rb
            if e0[a] < e0[b]:
                a += 1
            else:
                b += 1
    lab = np.array([find(i) for i in range(n)])
    ln = ec - sc
    roots, inv = np.unique(lab, return_inverse=True)
    sizes = np.bincount(inv, weights=ln).astype(int)
    order = np.argsort(-sizes, kind='stable')
    big = [int(sizes[k]) for k in order[:top] if sizes[k] > 30]
    if len(set(big)) != len(big):
        return None
    out = []
    for k in order[:8]:
        idx = np.nonzero(inv == k)[0]
        ys = np.repeat(sr[idx], ln[idx])
        xs = np.concatenate([np.arange(sc[i], ec[i]) for i in idx])
        out.append((int(sizes[k]), np.c_[ys, xs]))
    return out


def homography(src, dst):
    A = []
    for (x, y), (u, v) in zip(src, dst):
        A += [[x, y, 1, 0, 0, 0, -u * x, -u * y, -u], [0, 0, 0, x, y, 1, -v * x, -v * y, -v]]
    h = np.linalg.svd(np.asarray(A, float))[2][-1]
    return (h / h[-1]).reshape(3, 3)


def apply(Hm, pts):
    p = np.c_[np.asarray(pts, float), np.ones(len(pts))] @ Hm.T
    return p[:, :2] / p[:, 2:]


def locate_screen(rgb):
    """-> (H canvas->image, aspect W/H) or None. Canvas coords: x in [0,1] of
    width, y in [0,1] of height."""
    r, g, b = (rgb[..., k].astype(np.int16) for k in range(3))  # int16: same values, less memory traffic
    # relative test: markers on the far side of a turned screen are small, soft and dim
    mask = (np.minimum(r, b) > 55) & (g < 0.6 * np.minimum(r, b)) & (np.abs(r - b) < 0.5 * np.maximum(r, b))
    cs = components_fast(mask)
    comps = [c for c in (components(mask) if cs is None else cs)[:8] if c[0] > 30]
    if len(comps) < 4:
        return None
    blobs = [c[1][:, ::-1].astype(float) for c in comps[:4]]  # (x, y)
    cen = np.array([bl.mean(0) for bl in blobs])
    mid = cen.mean(0)
    corners, order = {}, {}
    for bl, c in zip(blobs, cen):
        sx, sy = np.sign(c - mid)
        key = (int(sx > 0), int(sy > 0))
        corners[key] = bl[np.argmax(bl @ np.array([sx, sy]))]  # outer corner = screen corner
        order[key] = bl
    if len(corners) < 4:
        return None
    keys = [(0, 0), (1, 0), (0, 1), (1, 1)]
    Hm = homography([(k[0], k[1]) for k in keys], [corners[k] for k in keys])
    # aspect from the marker's canvas-normalised width (= MARK / aspect)
    inv = np.linalg.inv(Hm)
    widths = []
    for k in keys:
        q = apply(inv, order[k])
        widths.append(np.ptp(q[:, 0]) / max(np.ptp(q[:, 1]), 1e-6))
    aspect = 1 / float(np.median(widths))
    return Hm, aspect


def read_cells(lum, Hm, aspect, nrows, row_h, band, sync):
    """Barcode cells normalised with the sync cells to 0 (dark) .. 1 (lit)."""
    a = MARK / aspect
    x0, cw = 1.5 * a, (1 - 3 * a) / 32
    hi_i = [k for k in range(4) if sync[k]]
    lo_i = [k for k in range(4) if not sync[k]]
    rows = []
    for j in range(nrows):
        yc = 1 - band + ROW_GAP + j * (row_h + ROW_GAP) + row_h / 2
        pts = apply(Hm, [(x0 + (i + 0.5) * cw, yc) for i in range(32)])
        cell_w = np.hypot(*(pts[1] - pts[0]))
        cell_h = np.hypot(*(apply(Hm, [(x0, yc + row_h / 2)])[0] - apply(Hm, [(x0, yc - row_h / 2)])[0]))
        rad = max(1, int(0.25 * min(cell_w, cell_h)))
        v = []
        for x, y in pts:
            xi, yi = int(round(x)), int(round(y))
            v.append(lum[max(0, yi - rad) : yi + rad + 1, max(0, xi - rad) : xi + rad + 1].mean())
        v = np.array(v)
        hi, lo = v[hi_i].mean(), min(v[lo_i].mean(), v.min())
        rows.append((v - lo) / max(hi - lo, 1e-6))
    return rows


def num(b):
    return int(''.join(map(str, b)), 2) if len(b) else 0


def ungray(g):
    n = 0
    while g:
        n ^= g
        g >>= 1
    return n


GREY = (0.25, 0.75)  # normalised levels between these are cells caught mid-refresh


def decode(lum, Hm, aspect):
    """-> list of candidate decodes (usually one). The screen is often caught
    mid-refresh (e-shutter readout vs. 240 Hz panel), leaving changing cells
    grey. Current pages are Gray-coded, so a grey cell only means 'this
    refresh or the next'. The oldest page (sync 1011) is plain binary with a
    checksum: every assignment of the grey cells that passes the checksum is
    returned and the caller picks the one that fits the neighbouring frames."""
    for nrows, row_h, band, syncs in GEOMS:
        for sync in syncs:
            rows = read_cells(lum, Hm, aspect, nrows, row_h, band, sync)
            bits = [(r > 0.5).astype(int) for r in rows]
            if all(tuple(b[:4]) == sync for b in bits):
                return _decode(rows, bits, sync, band)
    return []


SIM2 = ((1, 0, 1, 0), (1, 0, 0, 0))


def _decode(rows, bits, sync, band):
    if sync in ((1, 1, 0, 0), (1, 0, 0, 1), (1, 1, 1, 0), (1, 1, 0, 1)) + SIM2:
        A, B = bits[0], bits[1]
        rep, sc, tq = num(A[4:9]), num(A[9:12]), ungray(num(A[12:24]))
        if num(1 - A[24:29]) != rep or num(1 - A[29:32]) != sc:
            return []
        xq, yq, sq, eye = ungray(num(B[4:14])), ungray(num(B[14:24])), ungray(num(B[24:31])), int(B[31])
        d = dict(
            rep=rep, scen=sc, t_ms=(tq - 2048) * 4, bx=xq / 1023, by=yq / 1023, bs=sq / 254, eye=eye, fmt=2, band=band
        )
        if sync in SIM2:
            Cb = bits[2]
            d.update(
                fmt=5,
                mirror=int(sync == SIM2[1]),
                face=1 if Cb[4] else -1,
                held=ungray(num(Cb[5:12])),
                hold_mode=int(Cb[12]),
                occ=ungray(num(Cb[13:16])) / 7,
                hover=int(Cb[16]),
                turning=int(Cb[17]),
            )
        elif len(bits) == 3:
            Cb = bits[2]
            d.update(
                fmt=4 if sync in ((1, 1, 0, 0), (1, 0, 0, 1)) else 3,
                mirror=int(sync == (1, 0, 0, 1)),
                x2=ungray(num(Cb[4:13])) / 511,
                y2=ungray(num(Cb[13:22])) / 511,
                occ=ungray(num(Cb[22:25])) / 7,
                vis2=int(Cb[25]),
                face2=1 if Cb[26] else -1,
                s2=ungray(num(Cb[27:32])) / 80,
            )
        return [d]
    cells = np.concatenate(rows)
    grey = [k for k in range(64) if GREY[0] < cells[k] < GREY[1] and k % 32 >= 4]
    if len(grey) > 14:
        return []
    base = np.concatenate(bits)
    out = []
    for m in range(1 << len(grey)):
        b = base.copy()
        for q, k in enumerate(grey):
            b[k] = (m >> q) & 1
        A, B = b[:32], b[32:]
        rep, sc, tq, chk = num(A[4:9]), num(A[9:12]), num(A[12:24]), num(A[24:32])
        xq, yq, sq, eye = num(B[4:14]), num(B[14:24]), num(B[24:31]), int(B[31])
        if (rep + sc + tq + xq + yq + sq + eye) & 255 == chk and 1 <= sc <= 5:
            out.append(
                dict(
                    rep=rep,
                    scen=sc,
                    t_ms=(tq - 2048) * 4,
                    bx=xq / 1023,
                    by=yq / 1023,
                    bs=sq / 254,
                    eye=eye,
                    fmt=1,
                    ngrey=len(grey),
                    band=band,
                )
            )
    return out


def sharp(lum, box):
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    h, w = lum.shape
    x0, x1, y0, y1 = max(0, x0), min(w, x1), max(0, y0), min(h, y1)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return float('nan')
    p = lum[y0:y1, x0:x1].astype(float)
    lap = p[1:-1, 1:-1] * 4 - p[:-2, 1:-1] - p[2:, 1:-1] - p[1:-1, :-2] - p[1:-1, 2:]
    return float(np.sqrt((lap**2).mean()) / max(p.std(), 1))


def ruler_profile(lum, Hm, aspect):
    """Sharpness along the focus strip: [(u, sharpness)] for RULER_BINS bins,
    u = bin centre as a fraction of the screen width. The strip's dots shrink
    with distance, which alone raises the Laplacian measure, so each bin is
    scaled by its size in the image."""
    a = MARK / aspect
    x0, x1 = 1.5 * a, 1 - 1.5 * a
    y0, y1 = RULER[0] + 0.004, RULER[1] - 0.004
    edges = np.linspace(x0, x1, RULER_BINS + 1)
    out = []
    for u0, u1 in zip(edges[:-1], edges[1:]):
        q = apply(Hm, [(u0, y0), (u1, y0), (u0, y1), (u1, y1)])
        box = (
            max(q[0, 0], q[2, 0]),
            max(q[0, 1], q[1, 1]),
            min(q[1, 0], q[3, 0]),
            min(q[2, 1], q[3, 1]),
        )  # inscribed box
        out.append(((u0 + u1) / 2, dot_sharp(lum, box) * (box[2] - box[0])))
    return out


def dot_sharp(lum, box):
    """Laplacian energy over mean level: the strip is half white at any blur,
    so the mean is a blur-free reference (unlike the local contrast)."""
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0 = max(0, x0), max(0, y0)
    p = lum[y0:y1, x0:x1].astype(float)
    if p.shape[0] < 8 or p.shape[1] < 8:
        return float('nan')
    lap = p[1:-1, 1:-1] * 4 - p[:-2, 1:-1] - p[2:, 1:-1] - p[1:-1, :-2] - p[1:-1, 2:]
    return float(np.sqrt((lap**2).mean()) / max(p.mean(), 1))


def screen_depth(Hm, img_w, img_h, fl, aspect, screen_mm):
    """-> (Z(u, v) in mm from the camera, screen turn in degrees: + = right side
    farther). The homography of a plane is K [r1 r2 t] diag(width, height, 1),
    so K^-1 H gives the screen pose once the physical width fixes the scale."""
    f = fl / SENSOR_MM * img_w
    Kinv = np.linalg.inv(np.array([[f, 0, img_w / 2], [0, f, img_h / 2], [0, 0, 1]]))
    Mm = Kinv @ Hm
    lam = np.linalg.norm(Mm[:, 0]) / screen_mm
    if Mm[2, 2] < 0:
        lam = -lam
    r1 = Mm[:, 0] / (lam * screen_mm)
    Z = lambda u, v: float((Mm @ np.array([u, v, 1.0]))[2] / lam)
    return Z, float(np.degrees(np.arcsin(np.clip(r1[2], -1, 1))))


def focus_on_ruler(prof):
    """-> (u of the sharpest point, 'ok' | 'edge' | 'flat')"""
    u = np.array([p[0] for p in prof])
    v = np.array([p[1] for p in prof], float)
    if not np.isfinite(v).all() or v.max() <= 0:
        return None, 'flat'
    v = np.convolve(v, np.ones(3) / 3, mode='same')
    v[0], v[-1] = v[1], v[-2]
    k = int(np.argmax(v))
    if v[k] < 1.4 * np.median(v):  # no clear peak: all sharp (monitor square on) or all soft
        return None, 'flat'
    # the end values were copied from their neighbours, and argmax takes the first of equal
    # values, so a peak at the near end lands on len - 2: flag both ends the same way
    if k == 0 or k >= len(v) - 2:
        return float(u[k]), 'edge'
    l0, l1, l2 = np.log(v[k - 1 : k + 2])
    den = l0 - 2 * l1 + l2
    off = 0.5 * (l0 - l2) / den if den < 0 else 0
    return float(u[k] + off * (u[1] - u[0])), 'ok'


def analyse_one(args):
    path, e = args
    raw = subprocess.run(['exiftool', '-b', '-JpgFromRaw', path], capture_output=True).stdout
    full = np.asarray(Image.open(io.BytesIO(raw)).convert('RGB'))
    return analyse_image(full, e, os.path.basename(path))


def analyse_image(full, e, name):
    k = max(1, round(full.shape[1] / 2048))  # screen search on a ~2000 px wide copy (4 for 8192 px)
    small = full[::k, ::k]
    row = dict(
        file=name,
        setting=settings_key(e),
        time=e.get('SubSecDateTimeOriginal'),
        n_af=int(e.get('ValidAFPoints') or 0),
        fd_lo=e.get('FocusDistanceLower'),
        fd_hi=e.get('FocusDistanceUpper'),
        fl=e.get('FocalLength'),
        fnum=e.get('FNumber'),
        img_w=full.shape[1],
        img_h=full.shape[0],
    )
    row.update({k: e.get(k) for k in SETTING_TAGS})
    boxes = af_boxes(e, full.shape[1], full.shape[0])
    row['af_boxes'] = ';'.join('%d,%d,%d,%d' % tuple(map(round, b)) for b in boxes)
    row['af_mode'] = 'none' if not boxes else ('single' if len(boxes) == 1 else 'multi')
    loc = locate_screen(small)
    if loc is None:
        row['status'] = 'no screen'
        return row
    Hm, aspect = loc
    Hm = np.diag([k, k, 1]) @ Hm
    lum = Lum(full)
    cands = decode(lum, Hm, aspect)
    bh = cands[0]['band'] if cands else 0.10
    q = apply(Hm, [(0.1, 1 - bh + 0.003), (0.9, 1 - bh + 0.003), (0.1, 0.997), (0.9, 0.997)])
    band = (max(q[0, 0], q[2, 0]), max(q[0, 1], q[1, 1]), min(q[1, 0], q[3, 0]), min(q[2, 1], q[3, 1]))
    row['sharp_screen'] = sharp(lum, band)  # barcode edges = focus on the screen plane
    row['_H'] = Hm.tolist()
    row['_aspect'] = aspect
    row['_boxes'] = boxes
    if not cands:
        row['status'] = 'no code'
        return row
    row['_cands'] = cands
    if cands[0]['fmt'] in (4, 5):
        row['_ruler'] = ruler_profile(lum, Hm, aspect)
    # a lone checksum match over many grey cells can be chance: confirm it against neighbours
    sure = len(cands) == 1 and cands[0].get('ngrey', 0) <= 3
    row['status'] = 'ok' if sure else 'ambiguous'
    if sure:
        finish(row, cands[0])
    return row


def face(d):
    """+1: main bird faces right on screen, -1: left (mirrored page; bird-sim2 encodes it per frame)"""
    if 'face' in d:
        return d['face']
    return -1 if d.get('mirror') else 1


def finish(row, d):
    """Fill in ground truth and AF-vs-bird fields from a chosen decode."""
    Hm, aspect, boxes = np.array(row['_H']), row['_aspect'], row['_boxes']
    row['_d'] = d
    row.update(
        status='ok',
        rep=d['rep'],
        scen=d['scen'],
        t_ms=d['t_ms'],
        eye_visible=d['eye'],
        aspect=round(aspect, 3),
        code_fmt=d['fmt'],
        occl=round(d.get('occ', 0), 2),
        bird2=d.get('vis2', 0),
        mirror=d.get('mirror', 0),
    )
    if d['fmt'] == 5:
        row.update(
            scen=10 + d['scen'],
            face=d['face'],
            held_s=d['held'],
            hold_mode=d['hold_mode'],
            hover=d['hover'],
            turning=d['turning'],
        )
    bb2 = None  # second bird
    if d.get('vis2'):
        s2x, s2y = d['s2'] / aspect, d['s2']
        xa, xb = (BOX[0], BOX[1]) if d['face2'] > 0 else (-BOX[1], -BOX[0])
        bb2 = apply(Hm, [(d['x2'] + xa * s2x, d['y2'] - 1.0 * s2y), (d['x2'] + xb * s2x, d['y2'] + BOX[3] * s2y)])
        row['bird2_box'] = '%d,%d,%d,%d' % (*map(round, bb2[0]), *map(round, bb2[1]))
    if boxes and bb2 is not None:
        row['af_overlap2'] = overlap(boxes[0], bb2)
    if d['bs'] <= 0:
        row['bird'] = 0
        return
    row['bird'] = 1
    s_x, s_y = d['bs'] / aspect, d['bs']  # body height in canvas-normalised x / y
    m = face(d)
    xa, xb = sorted((m * BOX[0], m * BOX[1]))
    c0 = (d['bx'] + xa * s_x, d['by'] + BOX[2] * s_y)
    c1 = (d['bx'] + xb * s_x, d['by'] + BOX[3] * s_y)
    row['bird_in'] = int(c0[0] >= 0 and c0[1] >= 0 and c1[0] <= 1 and c1[1] <= 1 - d.get('band', 0.1))
    eye = apply(Hm, [(d['bx'] + m * EYE[0] * s_x, d['by'] + EYE[1] * s_y)])[0]
    bb = apply(Hm, [c0, c1])
    s_px = np.hypot(*(apply(Hm, [(d['bx'], d['by'] + s_y)])[0] - apply(Hm, [(d['bx'], d['by'])])[0]))
    row.update(
        eye_x=round(eye[0]),
        eye_y=round(eye[1]),
        bird_px=round(s_px),
        bird_box='%d,%d,%d,%d' % (*map(round, bb[0]), *map(round, bb[1])),
    )
    if boxes:
        cs = np.array([((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in boxes])
        inb = (cs[:, 0] >= bb[0][0]) & (cs[:, 0] <= bb[1][0]) & (cs[:, 1] >= bb[0][1]) & (cs[:, 1] <= bb[1][1])
        row['af_on_bird'] = float(inb.mean())
        row['af_overlap'] = overlap(boxes[0], bb)  # share of the box on the bird
        near = min(np.hypot(*(c - eye)) for c in cs)
        row['af_eye_dist'] = round(near / s_px, 2)  # in body heights
        b0 = boxes[0]
        row['af_box_rel'] = round(max(b0[2] - b0[0], b0[3] - b0[1]) / s_px, 2)
    depth(row, d, Hm, aspect, boxes)


def depth(row, d, Hm, aspect, boxes):
    """Distances of the bird's head and the AF box from the screen pose, and the
    focus error at the head from the focus strip (depth pages only)."""
    if not row.get('fl') or not row.get('img_w'):
        return
    Z, turn = screen_depth(Hm, row['img_w'], row['img_h'], float(row['fl']), aspect, SCREEN_MM)
    row['screen_turn'] = round(turn, 1)
    s_x, s_y = d['bs'] / aspect, d['bs']
    zh = Z(d['bx'] + face(d) * HEAD[0] * s_x, d['by'] + HEAD[1] * s_y)
    row['z_head_mm'] = round(zh)
    if boxes and len(boxes) == 1:
        b = boxes[0]
        c = apply(np.linalg.inv(Hm), [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)])[0]
        row['z_box_mm'] = round(Z(*c))
    if not row.get('_ruler'):
        return
    u, state = focus_on_ruler(row['_ruler'])
    row['focus_state'] = state
    if u is None:
        return
    zf = Z(u, sum(RULER) / 2)
    fl, n = float(row['fl']), float(row.get('fnum') or 0)
    row.update(focus_u=round(u, 3), z_focus_mm=round(zf), focus_err_mm=round(zf - zh, 1))
    if n:
        dof = 2 * n * COC_MM * zh**2 / fl**2
        row['dof_mm'] = round(dof, 1)
        row['focus_err_dof'] = round((zf - zh) / (dof / 2), 2)


def overlap(b, bb):
    """share of AF box b (x0, y0, x1, y1) inside box bb ((x0, y0), (x1, y1))"""
    ix = max(0, min(b[2], bb[1][0]) - max(b[0], bb[0][0])) * max(0, min(b[3], bb[1][1]) - max(b[1], bb[0][1]))
    return round(ix / max((b[2] - b[0]) * (b[3] - b[1]), 1), 2)


def when(r):
    from datetime import datetime

    return datetime.strptime(r['time'][:22], '%Y:%m:%d %H:%M:%S.%f').timestamp() if r.get('time') else 0


def resolve(rows):
    """Pick among candidate decodes using neighbouring frames of the same burst:
    the camera timestamps give the expected screen time."""
    rows = sorted(rows, key=when)
    bursts, cur = [], []
    for r in rows:
        if cur and when(r) - when(cur[-1]) > 0.2:
            bursts.append(cur)
            cur = []
        cur.append(r)
    if cur:
        bursts.append(cur)
    for b in bursts:
        for _ in range(3):  # propagate outwards from resolved frames
            done = [r for r in b if r['status'] == 'ok']
            if not done:
                break
            for r in b:
                if r['status'] != 'ambiguous':
                    continue
                ref = min(done, key=lambda d: abs(when(d) - when(r)))
                pred = ref['t_ms'] + 1000 * (when(r) - when(ref))
                ok = [
                    c
                    for c in r['_cands']
                    if c['rep'] == ref['rep'] and c['scen'] == ref['scen'] and abs(c['t_ms'] - pred) <= 16
                ]
                if ok:
                    finish(r, min(ok, key=lambda c: abs(c['t_ms'] - pred)))
    for r in rows:
        if r['status'] == 'ambiguous':
            r['status'] = 'no code'


BINS = [(-10000, 0), (0, 100), (100, 200), (200, 300), (300, 500), (500, 10000)]
BIN_LAB = ['before', '0-100', '100-200', '200-300', '300-500', '500+']


def assign_takeoffs(rows):
    """Consecutive decoded stills with the same (rep, scenario) and < 3 s apart
    form one takeoff."""
    ts = when
    tk, prev, last_t = 0, None, None
    for r in sorted((r for r in rows if r.get('status') == 'ok'), key=lambda r: (r['setting'], ts(r))):
        key, t = (r['rep'], r['scen'], r['setting']), ts(r)
        if key != prev or t - last_t > 3:
            tk += 1
        r['takeoff'] = tk
        prev, last_t = key, t


def refine(rows, tol=0.01):
    """Within a takeoff the flight path is quadratic in t (after the 80 ms
    crouch). A frame caught mid-refresh can mix position bits of two refreshes,
    so positions that stray from the fitted path are replaced by the fit."""
    from collections import defaultdict

    by = defaultdict(list)
    for r in rows:
        if r.get('status') == 'ok' and r.get('bird') and r['t_ms'] > 90:
            by[r['takeoff']].append(r)
    for seq in by.values():
        if len(seq) < 4:
            continue
        if seq[0]['_d']['fmt'] == 5 and seq[0]['scen'] != 16:
            continue  # free flight: refine_free
        t = np.array([r['t_ms'] for r in seq], float)
        fits = {k: np.polyfit(t, [r['_d'][k] for r in seq], 2) for k in ('bx', 'by', 'bs')}
        # on-screen speed setting: distance flown vs. the page's path at speed k
        asp = seq[0]['_aspect']
        tt = np.linspace(max(90, t.min()), t.max(), 20)
        x0, y0 = np.polyval(fits['bx'], 80), np.polyval(fits['by'], 80)
        dist = np.hypot((np.polyval(fits['bx'], tt) - x0) * asp, np.polyval(fits['by'], tt) - y0)
        v0, acc = KIN.get(seq[0]['scen'], (0.8, 20))
        tf = (tt - 80) / 1000
        ks = np.arange(0.1, 5, 0.01)
        err = [((v0 * k * tf + 0.5 * acc * k * k * tf * tf - dist) ** 2).sum() for k in ks]
        for r in seq:
            r['speed'] = round(float(ks[int(np.argmin(err))]), 2)
        for r in seq:
            d = dict(r['_d'])
            fixed = False
            for k, f in fits.items():
                v = np.polyval(f, r['t_ms'])
                if abs(d[k] - v) > tol * (3 if k == 'bs' else 1):
                    d[k] = float(v)
                    fixed = True
            if fixed:
                finish(r, d)
                r['pos_fitted'] = 1
        # trailing lag: how long ago the bird's head was where the AF box is now
        for r in seq:
            if not r['_boxes'] or len(r['_boxes']) != 1:
                continue
            Hm, asp = np.array(r['_H']), r['_aspect']
            b = r['_boxes'][0]
            c = np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2])
            taus = np.arange(-60, 201, 2.0)
            tt = np.maximum(r['t_ms'] - taus, 90)
            bx, by, bs = (np.polyval(fits[k], tt) for k in ('bx', 'by', 'bs'))
            pts = apply(Hm, np.c_[bx + face(r['_d']) * HEAD[0] * bs / asp, by + HEAD[1] * bs])
            dist = np.hypot(*(pts - c).T)
            k = int(np.argmin(dist))
            if dist[k] < 0.5 * r.get('bird_px', 1e9) and 0 < k < len(taus) - 1:
                r['af_lag_ms'] = float(taus[k])
        # focus lag: how long ago the head was at the distance the lens is focused at
        for r in seq:
            if r.get('z_focus_mm') is None:
                continue
            Hm, asp = np.array(r['_H']), r['_aspect']
            Z = screen_depth(Hm, r['img_w'], r['img_h'], float(r['fl']), asp, SCREEN_MM)[0]
            taus = np.arange(-60, 301, 2.0)
            tt = np.maximum(r['t_ms'] - taus, 90)
            bx, by, bs = (np.polyval(fits[k], tt) for k in ('bx', 'by', 'bs'))
            z = np.array([Z(x + face(r['_d']) * HEAD[0] * s / asp, y + HEAD[1] * s) for x, y, s in zip(bx, by, bs)])
            dz = np.abs(z - r['z_focus_mm'])
            k = int(np.argmin(dz))
            if dz[k] < max(0.5 * r.get('dof_mm', 0), 5) and 0 < k < len(taus) - 1:
                r['focus_lag_ms'] = float(taus[k])


def refine_free(rows):
    """bird-sim2 free flights (not quadratic): the bird's path is taken from
    the decoded positions of all stills of the takeoff, linearly interpolated
    in time. Box lag = how long ago the head was where the box is now; focus lag
    = how long ago the head was at the focused distance (the smallest lag that
    fits, since the distance goes back and forth)."""
    from collections import defaultdict

    by = defaultdict(list)
    for r in rows:
        if r.get('status') == 'ok' and r.get('bird') and r.get('code_fmt') == 5 and r.get('scen') != 16:
            by[r['takeoff']].append(r)
    for seq in by.values():
        seq.sort(key=lambda r: r['t_ms'])
        if len(seq) < 4:
            continue
        t = np.array([r['t_ms'] for r in seq], float)
        P = {k: np.array([r['_d'][k] for r in seq], float) for k in ('bx', 'by', 'bs')}
        F = np.array([face(r['_d']) for r in seq], float)
        at = lambda tt: (
            [np.interp(tt, t, P[k]) for k in ('bx', 'by', 'bs')]
            + [F[np.clip(np.searchsorted(t, tt, side='right') - 1, 0, len(t) - 1)]]
        )
        for r in seq:
            if r['t_ms'] <= 90:
                continue
            Hm, asp = np.array(r['_H']), r['_aspect']
            if r['_boxes'] and len(r['_boxes']) == 1:
                b = r['_boxes'][0]
                c = np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2])
                taus = np.arange(-60, 401, 2.0)
                bx, by_, bs, fc = at(r['t_ms'] - taus)
                pts = apply(Hm, np.c_[bx + fc * HEAD[0] * bs / asp, by_ + HEAD[1] * bs])
                dist = np.hypot(*(pts - c).T)
                ok = dist < 0.5 * r.get('bird_px', 1e9)
                if ok.any():
                    k = int(np.argmin(np.where(ok, dist + 0.002 * r.get('bird_px', 0) * np.abs(taus), np.inf)))
                    if 0 < k < len(taus) - 1:
                        r['af_lag_ms'] = float(taus[k])
            if r.get('z_focus_mm') is not None:
                Z = screen_depth(Hm, r['img_w'], r['img_h'], float(r['fl']), asp, SCREEN_MM)[0]
                taus = np.arange(-60, 401, 2.0)
                bx, by_, bs, fc = at(r['t_ms'] - taus)
                z = np.array([Z(x + f * HEAD[0] * s / asp, y + HEAD[1] * s) for x, y, s, f in zip(bx, by_, bs, fc)])
                dz = np.abs(z - r['z_focus_mm'])
                ok = dz < max(0.5 * r.get('dof_mm', 0), 5)
                if ok.any():
                    k = int(np.argmax(ok))  # smallest lag that fits
                    if 0 < k < len(taus) - 1:
                        r['focus_lag_ms'] = float(taus[k])


def mark_frozen(rows):
    """Box frozen: after takeoff the single AF box stays pixel-identical for at
    least two stills in a row while the bird moves on by at least half a body
    length since the box last moved. The camera has lost the subject and left
    the box where it last had it (this looks like ever-growing lag). A box that
    is merely a frame late (the first stills of the flight) doesn't count."""
    from collections import defaultdict

    by = defaultdict(list)
    for r in rows:
        if r.get('status') == 'ok' and r.get('takeoff'):
            by[r['takeoff']].append(r)
    for seq in by.values():
        seq.sort(key=lambda r: r['t_ms'])
        run, anchor = [], None  # stills sharing the current box; bird position when it last moved
        for r in seq + [None]:
            same = r is not None and run and len(r['_boxes']) == 1 and r['_boxes'] == run[-1]['_boxes']
            if same:
                run.append(r)
                continue
            if len(run) >= 3 and anchor is not None:
                for q in run[1:]:
                    if (
                        q['t_ms'] > 90
                        and q.get('bird')
                        and np.hypot(q['_d']['bx'] - anchor['bx'], q['_d']['by'] - anchor['by']) > 0.5 * q['_d']['bs']
                    ):
                        q['af_frozen'] = 1
                        q.pop('af_lag_ms', None)
            if r is None:
                break
            run = [r]
            # the box moved here: reference is where the bird is now (or was while perched)
            anchor = r['_d'] if r.get('bird') else None


def on_bird(r):
    return r['af_mode'] == 'single' and r.get('af_overlap', 0) >= 0.25


def on_other(r):
    """box moved to the second bird"""
    return r['af_mode'] == 'single' and not on_bird(r) and r.get('af_overlap2', 0) >= 0.25


def outcome(r):
    """bird / other (second bird) / frozen (box left where the subject was lost) /
    trailing (box still following the flight path, just too far behind to
    overlap the bird) / off (anywhere else)"""
    if on_bird(r):
        return 'bird'
    if on_other(r):
        return 'other'
    if r.get('af_frozen'):
        return 'frozen'
    return 'trailing' if r.get('af_lag_ms') is not None else 'off'


def on_eye(r):
    """head/eye box (small) on the bird, as opposed to a body box"""
    return on_bird(r) and r.get('af_box_rel', 9) < HEAD_BOX


def pct(v):
    return '   -' if v is None else f'{v:4.0%}'


def summary(rows):
    out = []
    ok = [r for r in rows if r.get('status') == 'ok']
    out.append(f'{len(rows)} stills, {len(ok)} decoded, {len(rows) - len(ok)} without screen code')
    out.append(
        'cells: % of stills with the AF box on the bird (>= 25% of the box on it) / % of those with a '
        'head/eye-sized box / % with the box on the second bird'
    )
    out.append('only stills with the whole bird on screen count')
    out.append(
        'held: takeoffs where the box never left the bird. First departure: -> frozen = box stopped moving where '
        'the camera lost the bird; -> trailing = box still following the flight path but too far behind to '
        'overlap it; -> other = second bird; -> off = elsewhere'
    )
    out.append('lag: median ms by which the box trails the head along the flight path')
    for st in sorted({r['setting'] for r in ok}):
        rs = [r for r in ok if r['setting'] == st]
        out.append(f'\n== {st} ==  ({len(rs)} stills, {len({r["takeoff"] for r in rs})} takeoffs)')
        out.append(f"{'scenario':>18} {'n':>3} " + ' '.join(f'{b:>14}' for b in BIN_LAB))
        for sc in sorted({r['scen'] for r in rs}):
            rsc = [r for r in rs if r['scen'] == sc]
            cells = []
            for lo, hi in BINS:
                b = [r for r in rsc if lo <= r['t_ms'] < hi and r.get('bird_in')]
                ob = [r for r in b if on_bird(r)]
                f = lambda v: pct(np.mean(v) if len(v) else None)
                cells.append(
                    f"{f([on_bird(r) for r in b])}/{f([on_eye(r) for r in ob])}/{f([on_other(r) for r in b])}".rjust(14)
                )
            res = []
            for tk in sorted({r['takeoff'] for r in rsc}):
                seq = sorted((r for r in rsc if r['takeoff'] == tk), key=lambda r: r['t_ms'])
                lost = next((r for r in seq if r['t_ms'] >= 0 and r.get('bird_in') and not on_bird(r)), None)
                res.append(None if lost is None else (lost['t_ms'], outcome(lost)))
            ntk = len(res)
            sp = [r['speed'] for r in rsc if r.get('speed')]
            out.append(
                f"{SCEN.get(sc, sc):>18} {ntk:3d} " + ' '.join(cells) + (f"   speed {np.median(sp):.2f}" if sp else '')
            )
            held = sum(x is None for x in res)
            parts = [f'held {held}/{ntk}']
            for kind in ('frozen', 'trailing', 'other', 'off'):
                ts = sorted(x[0] for x in res if x and x[1] == kind)
                if ts:
                    parts.append(f'-> {kind} {len(ts)} (median {ts[len(ts) // 2]} ms)')
            lags = [
                r['af_lag_ms'] for r in rsc if r.get('af_lag_ms') is not None and r['t_ms'] >= 100 and r.get('bird_in')
            ]
            if lags:
                parts.append(f'lag {np.median(lags):.0f} ms')
            occ = [r for r in rsc if r.get('occl', 0) >= 0.4 and r.get('bird_in')]
            if occ:
                parts.append(
                    f'behind twigs {len(occ)} stills: bird {np.mean([on_bird(r) for r in occ]):.0%} '
                    f'other {np.mean([on_other(r) for r in occ]):.0%}'
                )
            out.append(' ' * 23 + ';  '.join(parts))
        fz = [r for r in rs if r.get('focus_err_dof') is not None and r.get('bird_in')]
        if fz:
            turns = [r['screen_turn'] for r in rs if r.get('screen_turn') is not None]
            cells = []
            for lo, hi in BINS:
                b = [r['focus_err_dof'] for r in fz if lo <= r['t_ms'] < hi]
                cells.append((f"{np.mean(np.abs(b) <= 1):4.0%} {np.median(b):+5.1f}" if b else '-').rjust(14))
            out.append(
                f"  focus (screen turned {np.median(turns):+.0f} deg, depth of field "
                f"{np.median([r['dof_mm'] for r in fz]):.0f} mm): % in focus / median error in DOF units "
                f"(+ = focused behind the bird)"
            )
            out.append(' ' * 23 + ' '.join(cells))
            fl = [r['focus_lag_ms'] for r in fz if r.get('focus_lag_ms') is not None and r['t_ms'] >= 100]
            nof = sum(r.get('focus_state') != 'ok' for r in rs if r.get('screen_turn') is not None)
            out.append(
                ' ' * 23
                + (f'focus lag {np.median(fl):.0f} ms (100 ms on)  ' if fl else '')
                + f'no focus point on the strip in {nof} stills'
            )
        base = np.nanmedian([r['sharp_screen'] for r in rs if r['t_ms'] < 0] or [np.nan])
        after = np.nanmedian([r['sharp_screen'] for r in rs if r['t_ms'] >= 0] or [np.nan])
        fda = sorted({r['fd_lo'] for r in rs if r.get('fd_lo') is not None})
        out.append(
            f'  screen sharpness after/before takeoff: {after / base:.2f}   focus distances seen (lower) {fda[:8]}'
        )
    return '\n'.join(out)


def plot(rows, path):
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    ok = [r for r in rows if r.get('status') == 'ok' and r.get('bird')]
    sets = sorted({r['setting'] for r in ok})
    if not sets:
        return
    heights = [len({r['takeoff'] for r in ok if r['setting'] == st}) for st in sets]
    fig, axs = plt.subplots(
        len(sets),
        1,
        figsize=(11, 1.2 + 0.25 * sum(heights) + 0.6 * len(sets)),
        sharex=True,
        squeeze=False,
        gridspec_kw=dict(height_ratios=[max(h, 2) for h in heights]),
    )
    for ax, st in zip(axs[:, 0], sets):
        rs = [r for r in ok if r['setting'] == st]
        tks = sorted({r['takeoff'] for r in rs}, key=lambda t: (next(r['scen'] for r in rs if r['takeoff'] == t), t))
        labels = []
        for i, tk in enumerate(tks):
            seq = [r for r in rs if r['takeoff'] == tk]
            labels.append(SCEN.get(seq[0]['scen'], '?'))
            for r in seq:
                c = (
                    'tab:green'
                    if on_eye(r)
                    else 'tab:blue'
                    if on_bird(r)
                    else 'tab:purple'
                    if on_other(r)
                    else 'tab:orange'
                    if r['af_mode'] == 'multi'
                    else 'tab:red'
                )
                if r.get('occl', 0) >= 0.4:
                    ax.plot(r['t_ms'], i, 'x', color='k', ms=9, mew=1)
                ax.plot(r['t_ms'], i, 's' if r.get('eye_visible') else 'o', color=c, ms=5)
        ax.axvline(0, color='k', lw=0.8)
        ax.set_yticks(range(len(tks)), labels, fontsize=7)
        ax.set_title(st, fontsize=8, loc='left')
        ax.invert_yaxis()
    axs[-1, 0].set_xlabel(
        'ms since takeoff   green: head/eye box on bird, blue: body box on bird, purple: on the second bird, '
        'orange: multi-point, red: single box elsewhere;  circle = eye hidden, x = behind twigs'
    )
    fig.tight_layout()
    fig.savefig(path, dpi=110)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('inputs', nargs='+')
    ap.add_argument('--out', default='af_bird')
    ap.add_argument('--from', dest='first')
    ap.add_argument('--to', dest='last')
    ap.add_argument('-j', type=int, default=os.cpu_count())
    ap.add_argument('--jpg', action='store_true', help='read the JPGs in a folder even if it has CR3s (RAW+JPEG)')
    ap.add_argument('--screen-mm', type=float, default=SCREEN_MM, help='visible screen width in mm (597 = 27" 16:9)')
    a = ap.parse_args()
    globals()['SCREEN_MM'] = a.screen_mm
    paths = []
    for p in a.inputs:
        if not os.path.isdir(p):
            paths.append(p)
            continue
        cr3 = [] if a.jpg else glob.glob(os.path.join(p, '*.CR3'))
        paths += sorted(cr3 or [q for q in glob.glob(os.path.join(p, '*')) if q.lower().endswith(('.jpg', '.jpeg'))])
    stem = lambda p: os.path.basename(p).split('.')[0]
    paths = [p for p in paths if (not a.first or stem(p) >= a.first) and (not a.last or stem(p) <= a.last)]
    if not paths:
        sys.exit('no CR3 or JPG files')
    cache_path = a.out + '_cache.json'
    try:
        with open(cache_path, encoding='utf-8') as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    sig = lambda p: f'v4:{os.path.basename(p)}:{os.path.getsize(p)}:{int(os.path.getmtime(p))}'
    todo = [p for p in paths if sig(p) not in cache]
    if todo:
        print(f'processing {len(todo)} new files ({len(paths) - len(todo)} cached)', file=sys.stderr)
        # Windows allows at most 61 worker processes per pool
        with ProcessPoolExecutor(min(a.j, 61) if WINDOWS else a.j) as pool:
            for p, r in zip(todo, pool.map(analyse_path, todo, chunksize=4)):
                cache[sig(p)] = r
        with open(cache_path, 'w', encoding='utf-8') as f:
            json.dump(cache, f)
    rows = [json.loads(json.dumps(cache[sig(p)])) for p in paths]
    for r in rows:  # geometry is cheap: always recompute from the cached decode
        if r.get('_d'):
            finish(r, r['_d'])
    resolve(rows)
    assign_takeoffs(rows)
    refine(rows)
    refine_free(rows)
    mark_frozen(rows)
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys and not k.startswith('_')]
    with open(a.out + '_frames.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, keys, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    s = summary(rows)
    with open(a.out + '_summary.txt', 'w', encoding='utf-8') as f:
        f.write(s + '\n')
    print(s)
    plot(rows, a.out + '_timeline.png')


if __name__ == '__main__':
    main()
