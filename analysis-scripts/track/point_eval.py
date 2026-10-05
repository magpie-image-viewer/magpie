# SPDX-License-Identifier: GPL-3.0-or-later
"""Point carry spike (research, throwaway; not imported by the runtime): carry a manually placed point through a burst
by motion. See notes/2026-10-05-point-track-spike.md for the protocol and the numbers.

Reference: the user's own clicks on the labelling tool of analysis-scripts/track/label_points.py, placed blind (no
proposals): HUMAN ground truth. CSV columns burst,file,frame_idx,target,x,y,state,ts; x, y in full-resolution pixels
of the unrotated embedded JPEG; state vis or occl.

Methods, all from the same seed on the same frames (positions in full px of the unrotated frame):
  M0  pan only: the point moves with the global pan of the Pan Diff step (phase correlation of sharplib).
  M1  Pan Diff box carry: the label tool's dot method (DOT_BOX box centred on the seed, motion.anchor with that one
      user anchor; point = box centre + the offset the anchored box has at the seed frame).
  M2  KLT local vectors: sharplib sharp_klt_* tracks (1/4 grey); the point moves by the median displacement of the
      tracks within a radius of it that live in both frames, else (fewer than 3) by the pan.
  M3  numpy patch tracker: NCC template match of a patch around the point on the 1/2 grey, the search window centred
      on the pan prediction; template = the patch at the last position (updated every frame), with an optional
      drift correction by the seed template (modes u, d, g, k: see method_names).
  M4  forward-backward check on M2 and M3: carry one step on, carry back from the result, compare with the start.

Stages (python analysis-scripts/track/point_eval.py STAGE ...): prep (decode, Pan Diff, KLT, cached under --out),
run (all methods, long-run and short-horizon, results.pkl), report (tables with bootstrap CIs), timing, strips (images).
Environment: MAGPIE_SHARPLIB for the sharplib build. Raws and the labels are read only.
"""

import argparse
import csv
import ctypes
import json
import os
import pickle
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import cr3, imgapi, motion  # noqa: E402

DECODE_JOBS = 4  # threads decoding the grey frames
DOT_BOX = 96.0  # full px side of the Pan Diff box M1 carries a point with (the label tool's value)
HALF = 2  # scale of the grey the patch tracker (M3) works on (1/2)
QUART = 4  # scale of the grey the Pan Diff and the KLT tracker work on (1/4)

# ---- the data -----------------------------------------------------------------------------------------


def load_labels(path):
    """-> {(burst, target): [(frame_idx, x, y, vis)] sorted by frame}, and {burst: {frame_idx: file}}"""
    out, files = {}, {}
    with open(path, newline='') as f:
        for r in csv.DictReader(f):
            k = (r['burst'], int(r['target']))
            vis = r['state'] == 'vis'  # an occl row has no x, y
            x, y = (float(r['x']), float(r['y'])) if vis else (np.nan, np.nan)
            out.setdefault(k, []).append((int(r['frame_idx']), x, y, vis))
            files.setdefault(r['burst'], {})[int(r['frame_idx'])] = r['file']
    for v in out.values():
        v.sort()
    return out, files


def burst_paths(bursts_dir, burst):
    """-> the sorted CR3 paths of a burst (frame_idx = position in this list, as in the labelling tool)"""
    d = os.path.join(bursts_dir, burst)
    return [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.lower().endswith('.cr3')]


def _decode(path):
    """-> (grey 1/4, grey 1/2, W, H) of a frame (the embedded full-size JPEG)"""
    from field import tjdec

    jpg = cr3.read_cr3(path)[1]
    w, h, _ = tjdec.header(jpg)
    g4 = np.ascontiguousarray(tjdec.decode_gray(jpg, None, scale=QUART))
    g2 = np.ascontiguousarray(tjdec.decode_gray(jpg, None, scale=HALF))
    return g4, g2, int(w), int(h)


# ---- KLT (ctypes binding of sharp_klt_*, the layout of the old magpie branch motion-klt) --------------

_i, _f = ctypes.c_int, ctypes.c_float
KLT_SEEDS = 4  # SHARP_KLT_MAX_SEEDS


_KP = (
    'reduce:i cell:i win:i levels:i min_eig:f fb_max:f res_max:f seeds:i try_all:i ransac:i tau0:f tau_rel:f edge:i '
    'hwin:i min_steps:i vmin:f outfrac:f link:f link_dv:f min_pts:i max_area:f gap:i'
).split()


class KParams(ctypes.Structure):
    _fields_ = [(a.split(':')[0], _i if a.endswith(':i') else _f) for a in _KP]


class KInfo(ctypes.Structure):
    _fields_ = [('frames', _i), ('tracks', _i), ('blobs', _i), ('ms_track', _f), ('ms_blobs', _f)]


class KStep(ctypes.Structure):
    _fields_ = [
        ('a', _f * 6),
        ('bgx', _f),
        ('bgy', _f),
        ('ok', _i),
        ('npts', _i),
        ('ninl', _i),
        ('nseed', _i),
        ('seed_x', _f * KLT_SEEDS),
        ('seed_y', _f * KLT_SEEDS),
        ('ms', _f),
    ]


class KBlob(ctypes.Structure):
    _fields_ = [
        (a, _i if a in ('frame', 'id', 'npts', 'age', 'life', 'held') else _f)
        for a in 'frame id x0 y0 x1 y1 npts vx vy ax ay age life held'.split()
    ]


def klt_lib():
    """-> the sharplib handle with sharp_klt_* bound (raises when the build has no KLT export)"""
    from field import cppbox

    lib = cppbox.load()
    if lib is None or not hasattr(lib, 'sharp_klt_open'):
        raise SystemExit(f'sharplib without sharp_klt_open: {getattr(cppbox, "error", "")}')
    vp = ctypes.c_void_p
    P = ctypes.POINTER
    for sid, cls in ((6, KParams), (7, KBlob), (23, KInfo), (24, KStep)):  # SHARP_STRUCT_KLT_PARAMS .. _STEP
        imgapi.check_struct(lib, 'sharp', sid, cls)
    lib.sharp_klt_params_default.restype = None
    lib.sharp_klt_params_default.argtypes = [P(KParams)]
    lib.sharp_klt_open.restype = _i
    lib.sharp_klt_open.argtypes = [_i, _i, P(KParams), P(vp)]
    lib.sharp_klt_push.restype = _i
    lib.sharp_klt_push.argtypes = [vp, P(imgapi.IcImage)]
    lib.sharp_klt_finish.restype = _i
    lib.sharp_klt_finish.argtypes = [vp, P(KInfo)]
    lib.sharp_klt_get.restype = _i
    lib.sharp_klt_get.argtypes = [vp, vp, vp, vp, vp, vp, vp]
    lib.sharp_klt_close.restype = None
    lib.sharp_klt_close.argtypes = [vp]
    return lib


def klt_run(g4, extra=None, params=None):
    """-> (x, y, bg, ms) of the KLT tracker on the 1/4 greys g4 (n, h, w): x, y (tracks, n) in 1/4 grey px with NaN
    where a track is not alive, bg (n - 1, 2) the library's background shift per step in 1/4 grey px, ms per frame.
    extra (round 3 hook, default None = unchanged): a dict that receives the per-step RANSAC background affine 'a'
    (n - 1, 6) (x' = a0 x + a1 y + a2, y' = a3 x + a4 y + a5, 1/4 grey px, identity when not ok), 'ok', 'ninl', 'npts'
    (n - 1,). params (round 4 hook, default None = library defaults): a dict of KParams fields to override (a denser
    grid: cell, reduce, min_eig)"""
    lib = klt_lib()
    n, gh, gw = g4.shape
    p = KParams()
    lib.sharp_klt_params_default(ctypes.byref(p))
    for key, val in (params or {}).items():
        setattr(p, key, val)
    hd = ctypes.c_void_p()
    rc = lib.sharp_klt_open(gw, gh, ctypes.byref(p), ctypes.byref(hd))
    if rc:
        raise RuntimeError(f'sharp_klt_open failed ({rc})')
    try:
        for g in g4:
            im, g = imgapi.view(np.ascontiguousarray(g, dtype=np.uint8))
            rc = lib.sharp_klt_push(hd, ctypes.byref(im))
            if rc:
                raise RuntimeError(f'sharp_klt_push failed ({rc})')
        info = KInfo()
        rc = lib.sharp_klt_finish(hd, ctypes.byref(info))
        if rc:
            raise RuntimeError(f'sharp_klt_finish failed ({rc})')
        nt = info.tracks
        x, y = np.empty((nt, n), np.float32), np.empty((nt, n), np.float32)
        lab = np.empty((nt, n), np.int32)
        steps = (KStep * max(1, n - 1))()
        blobs = (KBlob * max(1, info.blobs))()
        rc = lib.sharp_klt_get(
            hd, x.ctypes.data, y.ctypes.data, None, lab.ctypes.data, ctypes.addressof(steps), ctypes.addressof(blobs)
        )
        if rc:
            raise RuntimeError(f'sharp_klt_get failed ({rc})')
    finally:
        lib.sharp_klt_close(hd)
    bg = np.array([[steps[k].bgx, steps[k].bgy] for k in range(n - 1)], np.float64).reshape(-1, 2)
    if extra is not None:
        extra['a'] = np.array([list(steps[k].a) for k in range(n - 1)], np.float64).reshape(-1, 6)
        for key in ('ok', 'ninl', 'npts'):
            extra[key] = np.array([getattr(steps[k], key) for k in range(n - 1)], np.int64)
    return x, y, bg, info.ms_track / n


# ---- prep -----------------------------------------------------------------------------------------------


def prep(a):
    """decode every burst's frames once (1/4 and 1/2 grey, .npy), run Pan Diff (no seed) and KLT on the whole burst
    and keep the results under --out/<burst>/"""
    labels, _ = load_labels(a.labels)
    bursts = sorted({b for b, _ in labels})
    for b in bursts:
        d = os.path.join(a.out, 'cache', b)
        if os.path.exists(os.path.join(d, 'meta.json')) and not a.force:
            print(b, 'cached', flush=True)
            continue
        os.makedirs(d, exist_ok=True)
        paths = burst_paths(a.bursts, b)
        t0 = time.perf_counter()
        with ThreadPoolExecutor(DECODE_JOBS) as ex:
            dec = list(ex.map(_decode, paths))
        g4 = np.stack([x[0] for x in dec])
        g2 = np.stack([x[1] for x in dec])
        w, h = dec[0][2], dec[0][3]
        np.save(os.path.join(d, 'g4.npy'), g4)
        np.save(os.path.join(d, 'g2.npy'), g2)
        t1 = time.perf_counter()
        r = motion.track(list(g4), w, h, None, params=dict(keep_maps=0))
        t2 = time.perf_counter()
        with open(os.path.join(d, 'pdiff.pkl'), 'wb') as f:
            pickle.dump(r, f)
        x, y, bg, kms = klt_run(g4)
        t3 = time.perf_counter()
        np.savez(os.path.join(d, 'klt.npz'), x=x, y=y, bg=bg, ms=kms)
        meta = dict(n=len(paths), w=w, h=h, ms_pdiff=r['ms']['frame'], ms_klt=kms)
        with open(os.path.join(d, 'meta.json'), 'w') as f:
            json.dump(meta, f)
        print(
            f'{b}: {len(paths)} frames {w}x{h} decode {t1 - t0:.1f}s pdiff {t2 - t1:.1f}s klt {t3 - t2:.1f}s '
            f'tracks {x.shape[0]} pdiff {r["ms"]["frame"]} ms/frame klt {kms:.1f} ms/frame',
            flush=True,
        )


# ---- the methods --------------------------------------------------------------------------------------

RADII = (0.01, 0.02, 0.04, 0.08)  # M2: search radius of the KLT tracks, share of the image width
PATCHES = (32, 64, 128)  # M3: template side, 1/2-scale px
SEARCH = 64  # M3: search radius around the pan prediction, 1/2-scale px (the patch-64 variants also run 32 and 128)
PRIOR_SIGMA = 24  # M3 mode g: Gaussian weight of the score by the distance from the pan prediction, 1/2-scale px
BACK_R = 16  # M3: search radius of the backward check, 1/2-scale px
SEED_NEAR = 8  # M3 drift correction: the seed template is looked for within this many 1/2 px of the update result
SEED_MIN = 0.6  # ... accepted when its score is at least this
SEED_GAP = 0.1  # ... and within this of the update template's score
MIN_TRACKS = 3  # M2: fewer tracks near the point fall back to the pan
SHORT = (1, 3, 5)  # short-horizon distances (frames)
FB_THR = (0.0025, 0.005, 0.01)  # forward-backward error limits reported for the lost flag, share of the image width


def method_names():
    """-> the names of every method run: M0, M1, M2_r<percent>, M3_p<patch>_s<search>_<mode>; mode u: template updated
    every frame; d: with the seed-template drift correction; g: d with the score weighted by a Gaussian of the distance
    from the pan prediction; k: d with the search window centred on the KLT (M2_r2) prediction instead of the pan"""
    names = ['M0', 'M1'] + [f'M2_r{int(round(100 * r))}' for r in RADII]
    for p in PATCHES:
        for d in 'ud':
            names.append(f'M3_p{p}_s{SEARCH}_{d}')
    names += ['M3_p64_s32_d', 'M3_p64_s128_d', 'M3_p128_s32_d', 'M3_p128_s96_d', 'M3_p256_s64_d']
    names += ['M3_p64_s64_g', 'M3_p128_s64_g', 'M3_p128_s32_k']
    return names


class Ctx:
    """one burst: pan per frame (Pan Diff), Pan Diff result, KLT tracks (full px), 1/2 grey (memory-mapped)"""

    def __init__(self, out, burst):
        d = os.path.join(out, 'cache', burst)
        with open(os.path.join(d, 'meta.json')) as f:
            self.meta = json.load(f)
        self.burst, self.n, self.w, self.h = burst, self.meta['n'], self.meta['w'], self.meta['h']
        with open(os.path.join(d, 'pdiff.pkl'), 'rb') as f:
            self.r = pickle.load(f)
        self.pan = np.array([s['pan'] for s in self.r['steps']], np.float64).reshape(-1, 2)  # pan[k]: k - 1 -> k
        kz = np.load(os.path.join(d, 'klt.npz'))
        g4 = np.load(os.path.join(d, 'g4.npy'), mmap_mode='r')
        s = self.w / g4.shape[2]
        self.kx, self.ky = kz['x'].astype(np.float64) * s, kz['y'].astype(np.float64) * s
        self.g2 = np.load(os.path.join(d, 'g2.npy'), mmap_mode='r')
        self.s2 = self.w / self.g2.shape[2]  # full px per 1/2 grey px
        self.anch = {}  # (k0, x, y) -> the M1 track

    def pan_step(self, k, dirn):
        """-> the shift of the background (full px) in the step from frame k to frame k + dirn"""
        return self.pan[k + 1] if dirn > 0 else -self.pan[k]


def m0_step(ctx, k, p, dirn):
    return p + ctx.pan_step(k, dirn), np.nan, np.nan


def _near(ctx, k, k1, p, rad):
    """-> (displacement array (m, 2) of the KLT tracks alive in frames k and k1 within rad full px of p at frame k)"""
    x0, y0, x1, y1 = ctx.kx[:, k], ctx.ky[:, k], ctx.kx[:, k1], ctx.ky[:, k1]
    ok = np.isfinite(x0) & np.isfinite(x1)
    ok &= (x0 - p[0]) ** 2 + (y0 - p[1]) ** 2 <= rad * rad
    return np.stack([x1[ok] - x0[ok], y1[ok] - y0[ok]], 1)


def m2_step(ctx, k, p, dirn, rad):
    """-> (new point, forward-backward error full px or NaN, tracks used). The point moves by the median displacement
    of the KLT tracks within rad of it; fewer than MIN_TRACKS: the pan (error NaN). The backward step uses the tracks
    near the new point in the frame k + dirn."""
    k1 = k + dirn
    d = _near(ctx, k, k1, p, rad)
    if len(d) < MIN_TRACKS:
        return p + ctx.pan_step(k, dirn), np.nan, len(d)
    p1 = p + np.median(d, 0)
    db = _near(ctx, k1, k, p1, rad)
    if len(db) < MIN_TRACKS:
        return p1, np.nan, len(d)
    return p1, float(np.hypot(*(p1 + np.median(db, 0) - p))), len(d)


def _crop(img, cx, cy, wid, hei):
    """-> float32 window of wid x hei with its top-left at (cx, cy), the edge pixels repeated outside the image"""
    H, W = img.shape
    rows = np.clip(np.arange(cy, cy + hei), 0, H - 1)
    cols = np.clip(np.arange(cx, cx + wid), 0, W - 1)
    return np.asarray(img[np.ix_(rows, cols)], np.float32)


def _maps(region, temps, s, R):
    """-> one normalised cross-correlation map ((2R + 1)^2) of the region against each template (s x s)"""
    n2 = s * s
    ii = np.zeros((region.shape[0] + 1, region.shape[1] + 1))
    ii[1:, 1:] = np.cumsum(np.cumsum(region.astype(np.float64), 0), 1)
    sq = np.zeros_like(ii)
    sq[1:, 1:] = np.cumsum(np.cumsum(region.astype(np.float64) ** 2, 0), 1)
    m = 2 * R + 1

    def box(a):
        return a[s : s + m, s : s + m] - a[0:m, s : s + m] - a[s : s + m, 0:m] + a[0:m, 0:m]

    var = box(sq) - box(ii) ** 2 / n2
    ok = var > n2  # a window with a grey level spread under 1 has no texture to match
    den = np.sqrt(np.maximum(var, 1e-9))
    RF = np.fft.rfft2(region)
    out = []
    for T in temps:
        Tz = T - T.mean()
        tn = float(np.sqrt((Tz**2).sum()))
        cross = np.fft.irfft2(RF * np.conj(np.fft.rfft2(Tz, s=region.shape)), s=region.shape)[:m, :m]
        out.append(np.where(ok & (tn > 1e-6), cross / (tn * den + 1e-9), 0.0))
    return out


def _peak(m, box=None):
    """-> (u, v, score): the maximum of a map (inside box = (u0, u1, v0, v1) when given) with a parabola sub-pixel fit"""
    if box is None:
        i = int(np.argmax(m))
        u, v = divmod(i, m.shape[1])
    else:
        u0, u1, v0, v1 = box
        sub = m[u0:u1, v0:v1]
        i = int(np.argmax(sub))
        u, v = divmod(i, sub.shape[1])
        u, v = u + u0, v + v0
    sc = float(m[u, v])
    du = dv = 0.0
    if 0 < u < m.shape[0] - 1:
        a, b, c = m[u - 1, v], m[u, v], m[u + 1, v]
        t = a - 2 * b + c
        du = float(np.clip(0.5 * (a - c) / t, -0.5, 0.5)) if t < -1e-9 else 0.0
    if 0 < v < m.shape[1] - 1:
        a, b, c = m[u, v - 1], m[u, v], m[u, v + 1]
        t = a - 2 * b + c
        dv = float(np.clip(0.5 * (a - c) / t, -0.5, 0.5)) if t < -1e-9 else 0.0
    return u + du, v + dv, sc


class M3:
    """NCC patch tracker on the 1/2 grey: the template is the s x s patch at the last position (cut from the frame the
    point is in), searched in the next frame in a window of radius R around the pan prediction. drift: also looks for
    the seed template near the result and takes it when it matches nearly as well (then the point cannot drift away
    from the seed's appearance)."""

    def __init__(self, s, R, mode):
        self.s, self.R, self.mode = s, R, mode
        self.drift = mode != 'u'

    def start(self, ctx, k0, p0):
        pc = p0 / ctx.s2
        c = (int(round(pc[0])), int(round(pc[1])))
        o = self.s // 2
        return dict(seed=_crop(ctx.g2[k0], c[0] - o, c[1] - o, self.s, self.s), seed_frac=pc - np.array(c))

    def predict(self, ctx, st, k, p, dirn):
        """-> the centre of the search window in 1/2 px: the KLT (M2_r2) prediction in mode k, else the pan prediction
        (round 2 subclasses override this)"""
        if self.mode == 'k':
            return m2_step(ctx, k, p, dirn, 0.02 * ctx.w)[0] / ctx.s2
        return p / ctx.s2 + ctx.pan_step(k, dirn) / ctx.s2

    def step(self, ctx, st, k, p, dirn):
        s, R, o = self.s, self.R, self.s // 2
        k1 = k + dirn
        pc = p / ctx.s2
        c = (int(round(pc[0])), int(round(pc[1])))
        T = _crop(ctx.g2[k], c[0] - o, c[1] - o, s, s)
        pred = self.predict(ctx, st, k, p, dirn)
        q = (int(round(pred[0])), int(round(pred[1])))
        region = _crop(ctx.g2[k1], q[0] - R - o, q[1] - R - o, s + 2 * R, s + 2 * R)
        temps = [T, st['seed']] if self.drift else [T]
        maps = _maps(region, temps, s, R)
        if self.mode == 'g':
            yy, xx = np.mgrid[-R : R + 1, -R : R + 1]
            wgt = np.exp(-(yy * yy + xx * xx) / (2.0 * PRIOR_SIGMA**2))
            maps = [m_ * wgt for m_ in maps]
        ry, rx, sc = _peak(maps[0])  # row = y offset, column = x offset in the region
        m_ = maps[0].copy()  # round 2: the peak ratio, the peak score over the best score outside 4 px of the peak
        iy, ix = int(round(ry)), int(round(rx))
        m_[max(0, iy - 4) : iy + 5, max(0, ix - 4) : ix + 5] = -1.0
        st['ratio'] = sc / max(float(m_.max()), 0.01)
        newc = np.array([q[0] - R + rx, q[1] - R + ry], float)
        pn = pc + (newc - np.array(c, float))
        score = sc
        if self.drift:
            row, col, sc2 = _peak(
                maps[1],
                (
                    max(0, int(round(ry - SEED_NEAR))),
                    min(2 * R + 1, int(round(ry + SEED_NEAR)) + 1),
                    max(0, int(round(rx - SEED_NEAR))),
                    min(2 * R + 1, int(round(rx + SEED_NEAR)) + 1),
                ),
            )
            if sc2 >= SEED_MIN and sc2 >= sc - SEED_GAP:
                pn = np.array([q[0] - R + col, q[1] - R + row], float) + st['seed_frac']
                score = sc2
        # forward-backward: cut the template at the new point in frame k1, look for it in frame k near the point's
        # back prediction
        cn = (int(round(pn[0])), int(round(pn[1])))
        Tb = _crop(ctx.g2[k1], cn[0] - o, cn[1] - o, s, s)
        predb = pn - (pred - pc)
        qb = (int(round(predb[0])), int(round(predb[1])))
        Rb = BACK_R
        regb = _crop(ctx.g2[k], qb[0] - Rb - o, qb[1] - Rb - o, s + 2 * Rb, s + 2 * Rb)
        mb = _maps(regb, [Tb], s, Rb)[0]
        rr, cc, _ = _peak(mb)
        pb = np.array([qb[0] - Rb + cc, qb[1] - Rb + rr], float) + (pn - np.array(cn, float))
        fb = float(np.hypot(*(pb - pc))) * ctx.s2
        return pn * ctx.s2, fb, score


def build(name):
    """-> (kind, parameters) of a method name"""
    if name == 'M0':
        return 'm0', None
    if name == 'M1':
        return 'm1', None
    if name.startswith('M2_r'):
        return 'm2', int(name[4:]) / 100.0
    p, s, d = name[4:].split('_')
    return 'm3', M3(int(p[1:]), int(s[1:]), d)


def m1_track(ctx, k0, p0):
    """-> (n, 2) points of the Pan Diff box carry of the label tool (NaN where the track is lost): a DOT_BOX box
    centred on the seed, motion.anchor with that one user anchor, point = box centre + the seed's offset in the box"""
    key = (k0, round(float(p0[0]), 1), round(float(p0[1]), 1))
    if key in ctx.anch:
        return ctx.anch[key]
    hb = DOT_BOX / 2
    a = motion.anchor(ctx.r, [], [(k0, [p0[0] - hb, p0[1] - hb, p0[0] + hb, p0[1] + hb])])
    tg = a['targets'][0]
    b = np.array(tg['b'], float)
    c = np.stack([(b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2], 1)
    off = p0 - c[k0]
    out = c + off
    out[[s == 'lost' for s in tg['st']]] = np.nan
    if tg['st'][k0] == 'lost':
        out[:] = np.nan
    ctx.anch[key] = out
    return out


def carry(ctx, name, k0, p0, dirn, nsteps):
    """-> (P (m, 2) points, FB (m,) forward-backward error full px, SC (m,) score or track count) of method `name`
    seeded at frame k0 with the point p0 (full px), for the m = nsteps + 1 frames k0, k0 + dirn, ... inside the burst
    (nsteps is cut at the burst's edge). Row 0 is the seed."""
    nsteps = min(nsteps, (ctx.n - 1 - k0) if dirn > 0 else k0)
    P = np.full((nsteps + 1, 2), np.nan)
    FB = np.full(nsteps + 1, np.nan)
    SC = np.full(nsteps + 1, np.nan)
    P[0] = p0
    kind, par = build(name)
    if kind == 'm1':
        tr = m1_track(ctx, k0, p0)
        P[:] = tr[[k0 + dirn * j for j in range(nsteps + 1)]]
        return P, FB, SC
    st = par.start(ctx, k0, p0) if kind == 'm3' else None
    p = np.array(p0, float)
    for j in range(nsteps):
        k = k0 + dirn * j
        if kind == 'm0':
            p, fb, sc = m0_step(ctx, k, p, dirn)
        elif kind == 'm2':
            p, fb, sc = m2_step(ctx, k, p, dirn, par * ctx.w)
        else:
            p, fb, sc = par.step(ctx, st, k, p, dirn)
        P[j + 1], FB[j + 1], SC[j + 1] = p, fb, sc
    return P, FB, SC


def tasks_of(labels, burst, ctx):
    """-> the carry jobs of a burst: long runs (first vis click forward to the last frame, last vis click backward to
    frame 0) and short-horizon seeds (every vis click, both directions, SHORT[-1] steps)"""
    jobs = []
    for (b, t), rows in sorted(labels.items()):
        if b != burst:
            continue
        vis = [(f, x, y) for f, x, y, v in rows if v]
        if not vis:
            continue
        jobs.append(('long', t, vis[0][0], 1, ctx.n, vis[0][1:]))
        jobs.append(('long', t, vis[-1][0], -1, ctx.n, vis[-1][1:]))
        for f, x, y in vis:
            for d in (1, -1):
                jobs.append(('short', t, f, d, SHORT[-1], (x, y)))
    return jobs


def run_burst(args):
    """-> the result records of one burst: one per job with the carried points of every method"""
    out, labels_path, burst = args
    labels, _ = load_labels(labels_path)
    ctx = Ctx(out, burst)
    truth = {}
    for (b, t), rows in labels.items():
        if b == burst:
            truth[t] = {f: (x, y, v) for f, x, y, v in rows}
    recs = []
    names = method_names()
    for kind, t, k0, d, ns, p0 in tasks_of(labels, burst, ctx):
        p0 = np.array(p0, float)
        r = dict(burst=burst, target=t, kind=kind, k0=k0, dirn=d, m={})
        for nm in names:
            r['m'][nm] = carry(ctx, nm, k0, p0, d, ns)
        m = len(r['m']['M0'][0])
        fr = [k0 + d * j for j in range(m)]
        r['frames'] = fr
        r['truth'] = np.array([truth[t].get(f, (np.nan, np.nan, False))[:2] for f in fr])
        r['vis'] = np.array([truth[t].get(f, (0, 0, False))[2] for f in fr])
        recs.append(r)
    print(f'{burst}: {len(recs)} jobs', flush=True)
    return recs


def run(a):
    """run every method on every burst (one process per burst) -> OUT/results.pkl"""
    from multiprocessing import Pool

    labels, _ = load_labels(a.labels)
    bursts = sorted({b for b, _ in labels})
    if a.only:
        bursts = [b for b in bursts if b in a.only.split(',')]
    t0 = time.perf_counter()
    with Pool(min(len(bursts), a.jobs)) as pool:
        res = pool.map(run_burst, [(a.out, a.labels, b) for b in bursts], chunksize=1)
    recs = [r for rr in res for r in rr]
    with open(os.path.join(a.out, a.result), 'wb') as f:
        pickle.dump(recs, f)
    print(f'{len(recs)} records in {time.perf_counter() - t0:.0f} s', flush=True)


# ---- the report ---------------------------------------------------------------------------------------

BOOT = 2000  # bootstrap resamples
HIT = (1.0, 3.0)  # hit limits, % of the image width
LOST_AT = 3.0  # an error above this (% width) ends a run (survival) and counts as "lost" for the flag recall
PAIRS = None  # filled by report(): (a, b) method pairs of the paired differences


def err_pct(r, nm, fill='M0'):
    """-> (frames j >= 1, error % width per frame, carried point missing (M1 lost) per frame) of one record and method.
    A missing point is replaced by the pan carry's point (M0): the tool shows no point there, a user would fall back
    on the pan."""
    P = r['m'][nm][0].copy()
    miss = np.isnan(P[:, 0])
    P[miss] = r['m'][fill][0][miss]
    e = np.hypot(*(P - r['truth']).T)
    return e, miss


def rows_of(recs, w):
    """-> dict with the evaluation rows. short: list of (burst, target, dir, h, seed frame, {method: error px}); long:
    (burst, target, dir, j, vis, occl-flag arrays); runs: per long record the survival frames per method"""
    names = list(recs[0]['m'])
    short, long_, runs = [], [], []
    for r in recs:
        b = r['burst']
        E = {nm: err_pct(r, nm) for nm in names}
        if r['kind'] == 'short':
            for h in SHORT:
                if h < len(r['frames']) and r['vis'][h]:
                    short.append(
                        (
                            b,
                            r['target'],
                            r['dirn'],
                            h,
                            r['k0'],
                            {nm: E[nm][0][h] for nm in names},
                            {nm: bool(E[nm][1][h]) for nm in names},
                        )
                    )
        else:
            m = len(r['frames'])
            vis = r['vis']
            for j in range(1, m):
                long_.append((b, r['target'], r['dirn'], j, bool(vis[j]), r, {nm: E[nm][0][j] for nm in names}))
            sv = {}
            lim = LOST_AT / 100.0 * w[b]
            for nm in names:
                e = E[nm][0]
                bad = [j for j in range(1, m) if vis[j] and e[j] > lim]
                sv[nm] = (bad[0] - 1) if bad else (m - 1)  # frames survived before the first failing vis frame
            runs.append((b, r['target'], r['dirn'], m - 1, sv, bool(vis[1:].any())))
    return dict(names=names, short=short, long=long_, runs=runs)


def _boot_idx(n_clusters, rng):
    return rng.integers(0, n_clusters, (BOOT, n_clusters))


def cluster_stats(rows, names, key, w, stat, rng_seed=1):
    """-> (point estimate (M,), bootstrap array (BOOT, M)) of stat(X) over the rows, where X (rows x methods) is the
    error matrix in % width and the resamples draw whole clusters (key(row) -> cluster id) with replacement"""
    if not rows:
        return None, None
    ids = sorted({key(r) for r in rows})
    per = {c: [] for c in ids}
    for r in rows:
        per[key(r)].append([r[5][nm] / w[r[0]] * 100.0 for nm in names])
    per = [np.array(per[c]) for c in ids]
    X = np.concatenate(per)
    est = stat(X)
    rng = np.random.default_rng(rng_seed)
    bs = np.empty((BOOT, len(names)))
    for i, idx in enumerate(_boot_idx(len(per), rng)):
        bs[i] = stat(np.concatenate([per[c] for c in idx]))
    return est, bs


def st_med(X):
    return np.median(X, 0)


def st_hit(t):
    return lambda X: (X < t).mean(0)


def ci(bs, j):
    return np.percentile(bs[:, j], [2.5, 97.5])


def fmt(est, bs, j, f='{:.1f}', scale=1.0):
    lo, hi = np.percentile(bs[:, j], [2.5, 97.5])
    return (f + ' [' + f + ', ' + f + ']').format(est[j] * scale, lo * scale, hi * scale)


def pair_ci(est, bs, ja, jb, f='{:+.1f}', scale=1.0):
    d = bs[:, ja] - bs[:, jb]
    lo, hi = np.percentile(d, [2.5, 97.5])
    return (f + ' [' + f + ', ' + f + ']').format((est[ja] - est[jb]) * scale, lo * scale, hi * scale)


def click_noise(a, labels, w):
    """-> a text block: the click jitter and the subject-motion share. For every pair of consecutive vis clicks of a
    target: dpan = the click difference minus the Pan Diff pan; share of pairs with |dpan| > 1 % width = the subject
    motion share. Jitter: pairs where an NCC patch (64 px at 1/2 scale) around the click matches the next frame at
    score >= 0.95 (the content is the same; the matched displacement d is the feature's motion) give |click difference
    - d| = the click difference's noise; the narrower set whose |d - pan| <= 3 full px is the pan-only case."""
    out = []
    dp, nc, nb = [], [], []
    for b in sorted({k[0] for k in labels}):
        ctx = Ctx(a.out, b)
        for (bb, t), rows in labels.items():
            if bb != b:
                continue
            d = {f: (x, y) for f, x, y, v in rows if v}
            for f in sorted(d):
                if f + 1 not in d:
                    continue
                c0, c1 = np.array(d[f]), np.array(d[f + 1])
                pan = ctx.pan[f + 1]
                dp.append((b, np.hypot(*(c1 - c0 - pan)) / w[b] * 100))
                s, R, o = 64, 24, 32
                pc = c0 / ctx.s2
                ci_ = (int(round(pc[0])), int(round(pc[1])))
                T = _crop(ctx.g2[f], ci_[0] - o, ci_[1] - o, s, s)
                pred = pc + pan / ctx.s2
                q = (int(round(pred[0])), int(round(pred[1])))
                reg = _crop(ctx.g2[f + 1], q[0] - R - o, q[1] - R - o, s + 2 * R, s + 2 * R)
                ry, rx, sc = _peak(_maps(reg, [T], s, R)[0])
                dd = (np.array([q[0] - R + rx, q[1] - R + ry]) - np.array(ci_, float)) * ctx.s2
                if sc >= 0.95:
                    nc.append(np.hypot(*(c1 - c0 - dd)))
                    if np.hypot(*(dd - pan)) <= 3.0:
                        nb.append(np.hypot(*(c1 - c0 - pan)))
    dpa = np.array([x[1] for x in dp])
    out.append(
        f'subject-motion share (|click step - pan| > 1 % width): {np.mean(dpa > 1.0) * 100:.1f} % of {len(dpa)} vis steps '
        f'(> 3 %: {np.mean(dpa > 3.0) * 100:.1f} %); per-burst share: '
        + ', '.join(
            f'{b} {np.mean([x[1] > 1.0 for x in dp if x[0] == b]) * 100:.0f} %' for b in sorted({x[0] for x in dp})
        )
    )
    for tag, v in (
        ('NCC >= 0.95 pairs, |click step - matched displacement|', nc),
        ('NCC >= 0.95 and |d - pan| <= 3 px, |click step - pan|', nb),
    ):
        v = np.array(v)
        out.append(
            f'click noise, {tag}: n={len(v)} median {np.median(v):.1f} px, p25 {np.percentile(v, 25):.1f}, p75 {np.percentile(v, 75):.1f} '
            f'(single-click scale ~ median / sqrt 2 = {np.median(v) / np.sqrt(2):.1f} px; 1 % width = {0.01 * w[next(iter(w))]:.0f} px)'
        )
    return '\n'.join(out)


def report(a):
    """print the tables from OUT/results.pkl (markdown-ish text; --text writes it to OUT/report.txt)"""
    global PAIRS
    labels, _ = load_labels(a.labels)
    with open(os.path.join(a.out, a.result), 'rb') as f:
        recs = pickle.load(f)
    w = {}
    for b in {r['burst'] for r in recs}:
        with open(os.path.join(a.out, 'cache', b, 'meta.json')) as f:
            w[b] = json.load(f)['w']
    R = rows_of(recs, w)
    names = R['names']
    J = {nm: i for i, nm in enumerate(names)}
    L = []
    L.append(f'records {len(recs)}; short rows {len(R["short"])}; long frames {len(R["long"])}; runs {len(R["runs"])}')
    L.append('')
    L.append(click_noise(a, labels, w))
    L.append('')
    unit = {'burst': lambda r: r[0], 'target': lambda r: (r[0], r[1])}
    # --- short horizon
    for uname, key in unit.items():
        L.append(f'## short horizon, bootstrap over {uname}s ({BOOT} resamples), seeds both directions pooled')
        for h in list(SHORT) + [0]:
            rows = [r for r in R['short'] if h == 0 or r[3] == h]
            tag = f'h={h}' if h else 'all h pooled'
            med, mb = cluster_stats(rows, names, key, w, st_med)
            h1, h1b = cluster_stats(rows, names, key, w, st_hit(HIT[0]))
            h3, h3b = cluster_stats(rows, names, key, w, st_hit(HIT[1]))
            L.append(f'### {tag}: {len(rows)} rows')
            L.append(
                'method | median err px [95 % CI] | hit@1 % [CI] | hit@3 % [CI] | d hit@1 vs M0 [CI] | d hit@1 vs M1 [CI] | d med px vs M0 [CI]'
            )
            for nm in names:
                j = J[nm]
                L.append(
                    f'{nm} | {fmt(med, mb, j, scale=w[next(iter(w))] / 100)} | {fmt(h1, h1b, j, scale=100)} | {fmt(h3, h3b, j, scale=100)} | '
                    f'{pair_ci(h1, h1b, j, J["M0"], scale=100) if nm != "M0" else "-"} | '
                    f'{pair_ci(h1, h1b, j, J["M1"], scale=100) if nm != "M1" else "-"} | '
                    f'{pair_ci(med, mb, j, J["M0"], scale=w[next(iter(w))] / 100) if nm != "M0" else "-"}'
                )
            L.append('')
    # --- long run
    for uname, key in unit.items():
        L.append(f'## long run, bootstrap over {uname}s, vis frames after the seed')
        for dirn, tag in ((0, 'both directions'), (1, 'forward'), (-1, 'backward')):
            rows = [(r[0], r[1], r[2], r[3], r[4], r[6]) for r in R['long'] if r[4] and (dirn == 0 or r[2] == dirn)]
            med, mb = cluster_stats(rows, names, key, w, st_med)
            h1, h1b = cluster_stats(rows, names, key, w, st_hit(HIT[0]))
            h3, h3b = cluster_stats(rows, names, key, w, st_hit(HIT[1]))
            L.append(f'### {tag}: {len(rows)} vis frames')
            L.append(
                'method | median err px [CI] | hit@1 % [CI] | hit@3 % [CI] | d hit@3 vs M0 [CI] | d med px vs M0 [CI]'
            )
            for nm in names:
                j = J[nm]
                L.append(
                    f'{nm} | {fmt(med, mb, j, scale=w[next(iter(w))] / 100)} | {fmt(h1, h1b, j, scale=100)} | {fmt(h3, h3b, j, scale=100)} | '
                    f'{pair_ci(h3, h3b, j, J["M0"], scale=100) if nm != "M0" else "-"} | '
                    f'{pair_ci(med, mb, j, J["M0"], scale=w[next(iter(w))] / 100) if nm != "M0" else "-"}'
                )
            L.append('')
        # survival
        L.append(
            f'### survival: frames before the first vis frame with error > {LOST_AT} % width (a run that never fails counts its length); runs {len(R["runs"])}'
        )
        L.append('method | median frames [CI over ' + uname + 's] | share of runs surviving to the end [CI]')
        rng = np.random.default_rng(3)
        ids = sorted({key(r) for r in R['runs']})
        for nm in names:
            by = {c: [] for c in ids}
            for r in R['runs']:
                by[key(r)].append((r[4][nm], r[3]))
            arr = [np.array(by[c]) for c in ids]
            allv = np.concatenate(arr)
            est = (np.median(allv[:, 0]), np.mean(allv[:, 0] >= allv[:, 1]))
            bs = np.empty((BOOT, 2))
            for i, idx in enumerate(rng.integers(0, len(arr), (BOOT, len(arr)))):
                v = np.concatenate([arr[c] for c in idx])
                bs[i] = (np.median(v[:, 0]), np.mean(v[:, 0] >= v[:, 1]))
            L.append(
                f'{nm} | {est[0]:.1f} [{np.percentile(bs[:, 0], 2.5):.1f}, {np.percentile(bs[:, 0], 97.5):.1f}] | '
                f'{est[1] * 100:.0f} % [{np.percentile(bs[:, 1], 2.5) * 100:.0f}, {np.percentile(bs[:, 1], 97.5) * 100:.0f}]'
            )
        L.append('')
    # --- per burst
    L.append('## per burst (short horizon all h pooled: hit@1 % and median err px; long-run survival median frames)')
    bursts = sorted(w)
    hdr = 'burst | rows | ' + ' | '.join(names)
    L.append(hdr)
    for b in bursts:
        rows = [r for r in R['short'] if r[0] == b]
        X = np.array([[r[5][nm] / w[b] * 100 for nm in names] for r in rows])
        sv = [[r[4][nm] for r in R['runs'] if r[0] == b] for nm in names]
        L.append(
            f'{b} | {len(rows)} | '
            + ' | '.join(
                f'{(X[:, j] < 1).mean() * 100:.0f} % / {np.median(X[:, j]) * w[b] / 100:.0f} / {np.median(sv[j]):.0f}'
                for j in range(len(names))
            )
        )
    L.append('')
    # --- lost flags
    L.append(
        '## lost flags on long runs (M4): share of flagged frames on occl frames vs vis frames; recall of err > 3 % and false alarms of err <= 1 % on vis frames'
    )
    L.extend(_lost(R, w, names))
    L.append('')
    L.extend(m1_lost_lines(recs))
    txt = '\n'.join(L)
    print(txt)
    with open(os.path.join(a.out, 'report.txt'), 'w') as f:
        f.write(txt + '\n')


def _lost(R, w, names):
    """-> lines: per method with a lost signal the flag rates at the forward-backward limits"""
    out = [
        'method | flag | occl frames flagged | vis frames flagged | recall (err > 3 %) | false alarm (err <= 1 %) | n occl | n vis'
    ]
    by = {}
    for r in R['long']:
        by.setdefault('rows', []).append(r)
    rows = by['rows']
    cand = [nm for nm in names if nm.startswith(('M1', 'M2', 'M3'))]
    for nm in cand:
        flags = {}
        for b, t, d, j, vis, rec, e in rows:
            P, FB, SC = rec['m'][nm]
            if nm == 'M1':
                fl = {'lost state': bool(np.isnan(P[j, 0]))}
            else:
                fl = {}
                for th in FB_THR:
                    lim = th * w[b]
                    if nm.startswith('M2'):
                        fl[f'fb > {th * 100:.2f} % or <3 tracks'] = bool(np.isnan(FB[j]) or FB[j] > lim)
                    else:
                        fl[f'fb > {th * 100:.2f} %'] = bool(FB[j] > lim)
                if nm.startswith('M3'):
                    fl['score < 0.5'] = bool(SC[j] < 0.5)
            for k, v in fl.items():
                flags.setdefault(k, []).append((vis, v, e[nm] / w[b] * 100))
        for k, v in flags.items():
            v = np.array(v, float)
            occl, vis = v[v[:, 0] == 0], v[v[:, 0] == 1]
            bad, good = vis[vis[:, 2] > LOST_AT], vis[vis[:, 2] <= 1.0]
            out.append(
                f'{nm} | {k} | {occl[:, 1].mean() * 100:.0f} % | {vis[:, 1].mean() * 100:.0f} % | '
                f'{(bad[:, 1].mean() * 100 if len(bad) else float("nan")):.0f} % (n {len(bad)}) | '
                f'{(good[:, 1].mean() * 100 if len(good) else float("nan")):.0f} % (n {len(good)}) | {len(occl)} | {len(vis)}'
            )
    return out


# ---- M1 lost share, timing, strips ----------------------------------------------------------------------


def m1_lost_lines(recs):
    """-> lines: how often the Pan Diff box carry (M1) has no point (lost), per row kind"""
    out = ['## M1 lost share (no carried point; the error rows above use the M0 point there)']
    sh = [
        bool(np.isnan(r['m']['M1'][0][h, 0]))
        for r in recs
        if r['kind'] == 'short'
        for h in SHORT
        if h < len(r['frames']) and r['vis'][h]
    ]
    lo = [
        bool(np.isnan(r['m']['M1'][0][j, 0]))
        for r in recs
        if r['kind'] == 'long'
        for j in range(1, len(r['frames']))
        if r['vis'][j]
    ]
    out.append(f'short-horizon rows: {np.mean(sh) * 100:.0f} % lost of {len(sh)}')
    out.append(f'long-run vis frames: {np.mean(lo) * 100:.0f} % lost of {len(lo)}')
    return out


def timing(a):
    """ms per frame step of every method: one process, warm cache (every job run once to warm the memory map, then
    timed with time.perf_counter), the first long forward run of every target; M1 is the whole anchor call spread over
    the run; plus the Pan Diff and KLT ms/frame the prep stage stored in meta.json"""
    labels, _ = load_labels(a.labels)
    names = method_names()
    tot = {nm: [0.0, 0] for nm in names}
    for b in sorted({b for b, _ in labels}):
        ctx = Ctx(a.out, b)
        jobs = [j for j in tasks_of(labels, b, ctx) if j[0] == 'long' and j[3] == 1]
        seen = set()
        for _, t, k0, d, ns, p0 in jobs:
            if t in seen:
                continue
            seen.add(t)
            p0 = np.array(p0, float)
            ns = min(ns, 40)
            for nm in names:
                carry(ctx, nm, k0, p0, d, ns)  # warm
                ctx.anch.clear()
                t0 = time.perf_counter()
                carry(ctx, nm, k0, p0, d, ns)
                tot[nm][0] += time.perf_counter() - t0
                tot[nm][1] += min(ns, ctx.n - 1 - k0)
    L = [
        '## timing, ms per frame step (warm cache, single process, first forward run of every target, at most 40 steps)'
    ]
    for nm in names:
        L.append(f'{nm}: {tot[nm][0] / max(tot[nm][1], 1) * 1000:.2f}')
    for key in ('ms_pdiff', 'ms_klt'):
        v = []
        for b in sorted({b for b, _ in labels}):
            with open(os.path.join(a.out, 'cache', b, 'meta.json')) as f:
                m = json.load(f)
            if key in m:
                v.append(m[key])
        L.append(
            f'{key} per frame (prep, from meta.json): ' + (', '.join(f'{x:.1f}' for x in v) if v else 'not stored')
        )
    txt = '\n'.join(L)
    print(txt)
    with open(os.path.join(a.out, 'timing.txt'), 'w') as f:
        f.write(txt + '\n')


STRIP_BURSTS = ('soccer-0613', 'reeds-two-birds-0705', 'wagtail-flight-0503')
STRIP_METHODS = (
    ('M0', (255, 255, 255)),
    ('M1', (255, 220, 0)),
    ('M2_r4', (0, 220, 255)),
    ('M3_p128_s64_d', (255, 0, 255)),
)
STRIP_STEP = 5  # every 5th frame of the long run
STRIP_HALF = 64  # crop half side, 1/2-scale px (shown at 2x)


def strips(a):
    """one PNG per burst in OUT/strips: the first forward long run of the target with most vis clicks, every 5th frame,
    a crop around the user's click (green circle), each method's point drawn as a cross; occl frames have no click"""
    from PIL import Image, ImageDraw

    os.makedirs(os.path.join(a.out, 'strips'), exist_ok=True)
    with open(os.path.join(a.out, a.result), 'rb') as f:
        recs = pickle.load(f)
    labels, _ = load_labels(a.labels)
    for b in STRIP_BURSTS:
        cand = [r for r in recs if r['burst'] == b and r['kind'] == 'long' and r['dirn'] == 1]
        if not cand:
            continue
        r = max(cand, key=lambda r: int(r['vis'].sum()))
        ctx = Ctx(a.out, b)
        cells = []
        last = np.array([np.nan, np.nan])
        for j in range(0, len(r['frames']), STRIP_STEP):
            k = r['frames'][j]
            tru = r['truth'][j]
            if np.isfinite(tru[0]):
                last = tru
            ctr = last / ctx.s2
            ci, cj = int(round(ctr[0])), int(round(ctr[1]))
            img = _crop(ctx.g2[k], ci - STRIP_HALF, cj - STRIP_HALF, 2 * STRIP_HALF, 2 * STRIP_HALF)
            im = (
                Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
                .convert('RGB')
                .resize((4 * STRIP_HALF, 4 * STRIP_HALF), Image.BILINEAR)
            )
            d = ImageDraw.Draw(im)

            def xy(p):
                return ((p[0] / ctx.s2 - (ci - STRIP_HALF)) * 2, (p[1] / ctx.s2 - (cj - STRIP_HALF)) * 2)

            for nm, col in STRIP_METHODS:
                p = r['m'][nm][0][j]
                if np.isfinite(p[0]):
                    x, y = xy(p)
                    d.line([(x - 6, y), (x + 6, y)], fill=col, width=2)
                    d.line([(x, y - 6), (x, y + 6)], fill=col, width=2)
            if np.isfinite(tru[0]):
                x, y = xy(tru)
                d.ellipse([x - 9, y - 9, x + 9, y + 9], outline=(0, 255, 0), width=2)
            d.text((4, 4), f'f{k} {"vis" if r["vis"][j] else "occl"}', fill=(255, 255, 255))
            cells.append(im)
        per_row = 6
        rows = [cells[i : i + per_row] for i in range(0, len(cells), per_row)]
        cw = 4 * STRIP_HALF
        sheet = Image.new('RGB', (cw * per_row, cw * len(rows) + 18), (0, 0, 0))
        for ri, row in enumerate(rows):
            for ci_, im in enumerate(row):
                sheet.paste(im, (ci_ * cw, 18 + ri * cw))
        d = ImageDraw.Draw(sheet)
        x = 4
        d.text((x, 3), f'{b} target {r["target"]}: green circle = user click, ', fill=(0, 255, 0))
        x = 330
        for nm, col in STRIP_METHODS:
            d.text((x, 3), nm, fill=col)
            x += 8 * len(nm) + 14
        out = os.path.join(a.out, 'strips', f'{b}.png')
        sheet.save(out)
        print(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('stage', choices=['prep', 'run', 'report', 'strips', 'timing'])
    ap.add_argument('--labels', required=True, help='scratch copy of the labels CSV')
    ap.add_argument('--bursts', help='folder of burst sub-folders (read only; prep only)')
    ap.add_argument('--out', required=True, help='scratch folder')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--only', help='comma list of bursts (run)')
    ap.add_argument('--jobs', type=int, default=8, help='processes (run)')
    ap.add_argument('--result', default='results.pkl')
    a = ap.parse_args()
    {'prep': prep, 'run': run, 'report': report, 'strips': strips, 'timing': timing}[a.stage](a)


if __name__ == '__main__':
    main()
