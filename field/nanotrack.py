# SPDX-License-Identifier: GPL-3.0-or-later
"""NanoTrack: a small Siamese single-object tracker on onnxruntime (CPU), for the Nano Tracker in field/track.py.

NanoTrack (HonglinChu/SiamTrackers, NanoTrack/, Apache-2.0) is two small networks:

  backbone  a MobileNetV3 trunk: 127 x 127 template crop -> 96 x 8 x 8 features (zf, once per track),
            255 x 255 search crop -> 96 x 16 x 16 features (xf, every frame)
  head      (zf, xf) -> a 15 x 15 grid of object scores (2 classes) and of boxes (distances to the four sides)

The tracker crops the search area around the last position (CONTEXT_AMOUNT 0.5 around the box, the search crop is
255 / 127 times the template crop), takes the grid cell with the best score after a scale / aspect penalty and a
Hann window on the centre, and moves the box towards its box (learning rate LR). The Python here follows
nanotrack/tracker/nano_tracker.py of that repository. Two changes: the crop is decoded straight from the JPEG at
the reduced DCT scale that still gives it about 255 px (field/tjdec.py), and pixels are resampled with PIL.

Model files (models() = MAGPIE_MODELS): nanotrack_backbone.onnx and nanotrack_head.onnx, fetched by
tools/nanotrack_models.py. Weights are not tracked in git. Licence: code Apache-2.0; the weights carry no
separate licence text; the repository's training configuration lists GOT-10k, LaSOT, YouTube-BB, VID, DET
and COCO, whose terms are research / non-commercial in part, so treat them as not cleared for commercial use (docs/getting-started/DETECTOR.md).
"""

import math
import os
import threading
import time
from pathlib import Path

import numpy as np

from field import paths, tjdec

BACKBONE = os.environ.get('MAGPIE_NANO_BACKBONE') or 'nanotrack_backbone.onnx'
HEAD = os.environ.get('MAGPIE_NANO_HEAD') or 'nanotrack_head.onnx'
EXEMPLAR, INSTANCE = 127, 255
CONTEXT = 0.5  # template crop: box + this x (w + h) of context
STRIDE = 16
# the tracker's constants for NanoTrackV3 (configv3.yaml)
WINDOW_INFLUENCE, PENALTY_K, LR = 0.455, 0.138, 0.348
MIN_SIDE = 10.0  # smallest box side, full-res px
THREADS = int(os.environ.get('MAGPIE_NANO_THREADS') or 2)

_lock = threading.Lock()
_sess = None
_failed = ''


def variants():
    """the NanoTrack model pairs in the model folder -> {suffix: (backbone file name, head file name)}: a file
    nanotrack_backbone<suffix>.onnx with a nanotrack_head<suffix>.onnx beside it ('' is the default pair)"""
    d, out = Path(paths.models()), {}
    for b in sorted(d.glob('nanotrack_backbone*.onnx')) if d.is_dir() else []:
        suf = b.name[len('nanotrack_backbone') : -len('.onnx')]
        h = d / f'nanotrack_head{suf}.onnx'
        if h.is_file():
            out[suf] = (b.name, h.name)
    return out


def use(suffix):
    """switch to the model pair of variants() under suffix ('' the default names); the sessions are opened again
    on the next use. The MAGPIE_NANO_BACKBONE / MAGPIE_NANO_HEAD variables, when set, win (the caller checks)"""
    global BACKBONE, HEAD, _sess, _failed
    with _lock:
        BACKBONE, HEAD = f'nanotrack_backbone{suffix}.onnx', f'nanotrack_head{suffix}.onnx'
        _sess, _failed = None, ''


def model_files():
    d = paths.models()
    return Path(d) / BACKBONE, Path(d) / HEAD


def _open():
    """-> (backbone session, head session) or None; the reason is in status()"""
    global _sess, _failed
    with _lock:
        if _sess is not None:
            return _sess
        if _failed:
            return None
        if os.environ.get('MAGPIE_NANO', '1') == '0':
            _failed = 'MAGPIE_NANO=0'
            return None
        try:
            import onnxruntime as ort
        except ImportError:
            _failed = 'onnxruntime is not installed'
            return None
        bp, hp = model_files()
        miss = [p.name for p in (bp, hp) if not p.exists()]
        if miss:
            _failed = f'{" and ".join(miss)} not in {bp.parent}; run tools/nanotrack_models.py --out {bp.parent}'
            return None
        so = ort.SessionOptions()
        so.intra_op_num_threads = THREADS
        so.log_severity_level = 3
        try:
            _sess = tuple(
                ort.InferenceSession(str(p), sess_options=so, providers=['CPUExecutionProvider']) for p in (bp, hp)
            )
        except Exception as e:  # a broken model file
            _failed = f'{type(e).__name__}: {e}'
            return None
        return _sess


def available():
    return _open() is not None


def status():
    _open()
    return _failed


def _box_out(box):
    """(cx, cy, w, h) to (x0, y0, x1, y1)"""
    return (box[0] - box[2] / 2, box[1] - box[3] / 2, box[0] + box[2] / 2, box[1] + box[3] / 2)


def crop_scale(side, out=INSTANCE):
    """the DCT scale (1, 2, 4, 8) at which a crop of side px (full-res) still gives about out px: the largest
    reduction that keeps at least 0.8 x out"""
    for s in (8, 4, 2):
        if side / s >= 0.8 * out:
            return s
    return 1


def get_crop(jpg, W, H, cx, cy, side, out, mean=None):
    """the square crop of side px (full-res) centred on (cx, cy), decoded at a reduced DCT scale and resampled to
    out x out; outside the frame it is filled with mean (3 values, default the crop's own mean)
    -> (float32 1 x 3 x out x out in BGR order, 0..255; mean)"""
    from PIL import Image

    side = max(2.0, float(side))
    sc = crop_scale(side, out)
    x0, y0 = math.floor(cx - side / 2 + 0.5), math.floor(cy - side / 2 + 0.5)
    n = int(round(side / sc))
    sx0, sy0 = int(math.floor(x0 / sc)), int(math.floor(y0 / sc))
    sw, sh = -(-W // sc), -(-H // sc)
    ix0, iy0, ix1, iy1 = max(0, sx0), max(0, sy0), min(sw, sx0 + n), min(sh, sy0 + n)
    rgb = tjdec.decode(jpg, (ix0, iy0, ix1, iy1), scale=sc, gray=False) if ix1 > ix0 and iy1 > iy0 else None
    if mean is None:
        mean = rgb.reshape(-1, 3).mean(axis=0) if rgb is not None and rgb.size else np.array([114.0] * 3)
    mean = np.asarray(mean, np.float32)
    if rgb is not None and rgb.shape[0] == n and rgb.shape[1] == n:
        canvas = rgb
    else:
        canvas = np.empty((n, n, 3), np.float32)
        canvas[:] = mean
        if rgb is not None and rgb.size:
            canvas[iy0 - sy0 : iy0 - sy0 + rgb.shape[0], ix0 - sx0 : ix0 - sx0 + rgb.shape[1]] = rgb
        canvas = np.clip(canvas, 0, 255).astype(np.uint8)
    if n != out:
        canvas = np.asarray(Image.fromarray(canvas).resize((out, out), Image.BILINEAR))
    x = canvas[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32)  # RGB to BGR, HWC to NCHW
    return np.ascontiguousarray(x), mean


class Nano:
    """one track: init(jpg, W, H, box) then step(jpg, W, H) once per frame"""

    def __init__(self):
        s = _open()
        if s is None:
            raise RuntimeError(_failed)
        self.bb, self.hd = s
        self.bin = self.bb.get_inputs()[0].name
        self.hin = [i.name for i in self.hd.get_inputs()]
        self.zf = None
        self.ms = {}

    def _t(self, k, t0):
        self.ms[k] = self.ms.get(k, 0.0) + 1e3 * (time.perf_counter() - t0)

    def _grid(self, n):
        if getattr(self, '_n', 0) != n:
            h = np.hanning(n)
            self.window = np.outer(h, h).reshape(-1).astype(np.float32)
            ori = -(n // 2) * STRIDE
            g = ori + STRIDE * np.arange(n, dtype=np.float32)
            self.px, self.py = (a.reshape(-1) for a in np.meshgrid(g, g))
            self._n = n

    def init(self, jpg, W, H, box):
        """template from box (x0, y0, x1, y1 full-res px) on this frame"""
        w, h = float(box[2] - box[0]), float(box[3] - box[1])
        self.cx, self.cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
        self.w, self.h = max(MIN_SIDE, w), max(MIN_SIDE, h)
        self.W, self.H = W, H
        s_z = round(math.sqrt((self.w + CONTEXT * (self.w + self.h)) * (self.h + CONTEXT * (self.w + self.h))))
        t0 = time.perf_counter()
        z, self.mean = get_crop(jpg, W, H, self.cx, self.cy, s_z, EXEMPLAR)
        self._t('decode', t0)
        t0 = time.perf_counter()
        self.zf = self.bb.run(None, {self.bin: z})[0]
        self._t('model', t0)

    def move(self, cx=None, cy=None, w=None, h=None):
        """set the position / size the next step searches around"""
        self.cx = self.cx if cx is None else cx
        self.cy = self.cy if cy is None else cy
        self.w = self.w if w is None else max(MIN_SIDE, w)
        self.h = self.h if h is None else max(MIN_SIDE, h)

    def step(self, jpg, W, H, centre=None):
        """search the frame around the last position (or centre = (cx, cy) if given)
        -> dict(box (x0, y0, x1, y1) full-res, score (object probability of the best cell), cx, cy, w, h)"""
        w, h = self.w, self.h
        cx, cy = centre if centre is not None else (self.cx, self.cy)
        s_z = math.sqrt((w + CONTEXT * (w + h)) * (h + CONTEXT * (w + h)))
        scale_z = EXEMPLAR / s_z
        s_x = round(s_z * (INSTANCE / EXEMPLAR))
        t0 = time.perf_counter()
        x, _ = get_crop(jpg, W, H, cx, cy, s_x, INSTANCE, self.mean)
        self._t('decode', t0)
        t0 = time.perf_counter()
        xf = self.bb.run(None, {self.bin: x})[0]
        cls, loc = self.hd.run(None, {self.hin[0]: self.zf, self.hin[1]: xf})
        self._t('model', t0)
        t0 = time.perf_counter()
        n = cls.shape[-1]
        self._grid(n)
        c = cls.reshape(2, -1)
        e = np.exp(c - c.max(axis=0, keepdims=True))
        score = (e[1] / e.sum(axis=0)).astype(np.float32)
        d = loc.reshape(4, -1)
        x1, y1, x2, y2 = self.px - d[0], self.py - d[1], self.px + d[2], self.py + d[3]
        pw, ph, pcx, pcy = x2 - x1, y2 - y1, (x1 + x2) / 2, (y1 + y2) / 2
        pw, ph = np.maximum(pw, 1e-3), np.maximum(ph, 1e-3)

        def change(r):
            return np.maximum(r, 1.0 / r)

        def sz(a, b):
            pad = (a + b) * 0.5
            return np.sqrt((a + pad) * (b + pad))

        s_c = change(sz(pw, ph) / sz(w * scale_z, h * scale_z))
        r_c = change((w / h) / (pw / ph))
        penalty = np.exp(-(r_c * s_c - 1) * PENALTY_K)
        ps = penalty * score
        ps = ps * (1 - WINDOW_INFLUENCE) + self.window * WINDOW_INFLUENCE
        k = int(np.argmax(ps))
        lr = float(penalty[k] * score[k] * LR)
        ncx, ncy = cx + pcx[k] / scale_z, cy + pcy[k] / scale_z
        nw, nh = w * (1 - lr) + pw[k] / scale_z * lr, h * (1 - lr) + ph[k] / scale_z * lr
        nw, nh = max(MIN_SIDE, min(nw, W)), max(MIN_SIDE, min(nh, H))
        ncx, ncy = max(0.0, min(ncx, W)), max(0.0, min(ncy, H))
        self._t('post', t0)
        return dict(
            box=_box_out((ncx, ncy, nw, nh)),
            score=float(score[k]),
            cx=ncx,
            cy=ncy,
            w=nw,
            h=nh,
            raw=(float(cx + pcx[k] / scale_z), float(cy + pcy[k] / scale_z)),
        )

    def accept(self, r):
        """continue from step()'s result r"""
        self.cx, self.cy, self.w, self.h = r['cx'], r['cy'], r['w'], r['h']
