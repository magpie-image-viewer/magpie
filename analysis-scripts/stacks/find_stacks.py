#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Research tool (eagle 2026-10-19, not runtime code): find through-focus stacks on a camera card.

A through-focus stack here is a run of consecutive frames of one release (burst), close in time, with the same focal
length and f-number, a static framing, during which the lens focus moves steadily in one direction. The owner shoots
them by pulling focus (AF or manual) on a static subject while the camera fires.

Focus signal (no image decode): the lens focus distance of Canon maker-note tag 0x4058, word 1 as float32 in mm
(field/meta.focus_mm; read through crxfast, field/fastmeta.py). It moves in steps of about 1 mm near 1 m and 1-20 mm
at 10 m, and updates about every second frame at 8 fps (two frames often carry the same value). The ExifTool tags
FocusDistanceUpper/Lower are bracket bins of about 20 % and do not show a stack. The tag lags the image by
FD_LAG = 2.5 stills (field/burst.py, measured at 30 fps on the screen raws), so the focus of image j is the tag of
frame j + 2.5 (interpolated); the last frames of a burst have no lag-corrected value.

Units: the focus position of a frame is written as a blur coordinate c = K / d in sensor px, with d the focus
distance (m) and K = f^2 / (N * pitch) (px * m), f the focal length, N the f-number and pitch the photosite pitch, all
from the frame's own EXIF (FocalPlaneXResolution). Two frames focused at d1 and d2 give a point at either distance a
blur-disc diameter of |c1 - c2| px (thin lens, d >> f). So a step of the signal is directly the change of defocus
blur on the sensor, comparable across lenses, apertures and distances.

Detection per burst (field/burst.group, as the viewer groups a folder):
  1. c_img = K / fd_img for the frames that have a lag-corrected focus distance.
  2. Monotone runs with hysteresis: a run follows one direction and ends where c falls back from the run's extreme
     by more than TOL_PX, or where it advances less than STALL_PX over STALL_N consecutive frames (the tag repeats a
     value on two frames, so a single zero step is allowed).
  3. A run is a candidate when it has >= MIN_FRAMES frames, a sweep |c_last - c_first| >= MIN_SWEEP_PX, one focal
     length and one f-number, and frame steps of at most MAX_DT s.
  4. Image checks on the candidates only, from the PRVW preview in the CR3 header (about 1620 x 1080, no RAW decode):
     framing shift between consecutive frames by phase correlation on a 4x box-averaged grey preview (preview px,
     converted to % of the frame width); scene change = fraction of 96 x 64 thumbnail pixels that differ from the
     run's median by > 20 grey levels after the shift (scan_pulses motion score); sharpness profile = top-2 % mean
     squared Laplacian on a 2x box average, in the AF box when the frame has one AF box, else the central 60 %.
  5. Kind: 'sweep' = >= SWEEP_N frames and >= SWEEP_PX px (a deliberate stack: in-camera focus bracketing or a
     focus pull), 'short' = >= SHORT_PX px otherwise (an AF hop through focus), 'minor' = less (AF trim, jitter).
     Framing: static = max step shift <= 1.5 % of the width and largest drift <= 3 %; jitter = <= 3 % and <= 8 %
     (hand-held or wind: the crops still register); moving = more (a pan, a zoom, a flying subject).
     Confidence: high = a sweep with static framing, scene change < 0.10 and a visible sharpness change (max / min of
     the profile >= 2); medium = a sweep or a short run with static or jitter framing and max / min >= 1.5;
     low = the rest (kept in runs.csv only).
Direction: 'away' when the focus distance grows over the run (c falls), 'toward' when it shrinks.

Status against the pair data (--known pair-set JSON, --picks picks.csv): 'fit' = an item of the run has >= FIT_PICKS
picks rows (the stacks of the 2026-10-18 geometric refit), 'rated' = fewer, 'in-set' = in a pair set without picks,
'new' = in none.

Outputs in --out: frames.csv (every frame's metadata, the cache of the metadata pass; reused when present unless
--fresh), runs.csv (every candidate run with the image checks), stacks.csv (runs of confidence medium or high, the
deliverable; kind sweep or short), bursts_<scope>.csv (burst numbers of each grouping scope, to match the viewer's burst numbers).

Usage: python analysis-scripts/stacks/find_stacks.py <card>/DCIM/101EOSR5 --out <data>/stacks-card [--jobs 2]
       [--known pair-set.json ...] [--picks picks.csv ... --alias COPYFOLDER=CARDFOLDER] [--scope A,B] [--fresh]
The card is read only: files are opened read only, nothing is written below a root.
"""

import argparse
import csv
import io
import json
import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from PIL import Image  # noqa: E402

from field import burst, cr3, fastmeta, frame, meta  # noqa: E402

FD_LAG = burst.FD_LAG['cr3']  # stills by which the focus-distance tag lags the image
TOL_PX, TOL_REL = 0.6, 0.35  # a fall-back from the run's extreme by more than max(TOL_PX, TOL_REL x the run's median
# step) ends the run: the tag jitters by up to about 1.2 px against 5 px steps on the in-camera brackets
STALL_N, STALL_PX = 3, 0.3  # a run ends after STALL_N frames that together advance less than STALL_PX px
MIN_FRAMES = 4  # shortest stack (frames)
MIN_SWEEP_PX = 3.0  # smallest blur sweep of a candidate run (px); the Sharp limit of the model is about 3 px
SWEEP_N, SWEEP_PX = 10, 30.0  # kind 'sweep': a deliberate through-focus stack (>= 10 frames, >= 30 px = 10 x Sharp)
SHORT_PX = 12.0  # kind 'short': >= 12 px (4 x Sharp) in fewer frames or less sweep; below: 'minor' (AF trim, jitter)
MAX_DT = 1.0  # s: longest step between two frames of a stack
SHIFT_STEP_PCT, SHIFT_DRIFT_PCT = 1.5, 3.0  # static framing: max step shift and largest drift, % of the width
JITTER_STEP_PCT, JITTER_DRIFT_PCT = 3.0, 8.0  # 'jitter' framing (hand-held or wind; registrable crops); above: moving
SCENE_MAX = 0.10  # scene change limit (fraction of thumbnail px off by > 20 grey levels; deep defocus adds to it)
ES_RATIO, ES_RATIO_MED = 2.0, 1.5  # visible sharpness change (max / min of the profile) for high / medium; at ISO
# 51200 the preview noise flattens the profile of a full bracket to about 1.9
FIT_PICKS = 30  # picks rows (anchors, repeats and skips included) of a fit stack: on the card this reproduces the 26
# stacks of the 2026-10-18 geometric refit exactly (fit items have 40-189 rows, the others 1-23); a label, not a rule
ISO_BANDS = ((400, '100-400'), (1600, '500-1600'), (6400, '2000-6400'), (1e9, '8000+'))  # by the run's lowest ISO
THUMB = (96, 64)
MOVE_PX_LEVEL = 20
SKIP_DIRS = ('$RECYCLE.BIN', 'System Volume Information', 'CANONMSC', 'MISC', 'XFVC', 'CRM')
META_COLS = (
    'path',
    'dir',
    'file',
    'time',
    'BurstShotNumber',
    'PowerOnTime',
    'setting',
    'fd_mm',
    'fd_src',
    'fd_w2',
    'fd_w3',
    'fl',
    'fnum',
    'iso',
    'exp',
    'pitch_um',
    'lens',
    'model',
    'focus_mode',
    'bracket',
    'quality',
    'af_box',
    'img_w',
    'img_h',
    'error',
)


# ---------------------------------------------------------------- metadata pass


def walk_cr3(root):
    """CR3 paths below root, sorted (folders in SKIP_DIRS left out)"""
    out = []
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
        out += [os.path.join(d, f) for f in sorted(files) if f.lower().endswith('.cr3')]
    return out


def pitch_um(e):
    """photosite pitch (um) from FocalPlaneXResolution and its unit (2 inch, 3 cm, 4 mm); None when missing"""
    try:
        x = float(e['FocalPlaneXResolution'])
        unit = {2: 25.4, 3: 10.0, 4: 1.0}[int(e['FocalPlaneResolutionUnit'])]
    except (KeyError, TypeError, ValueError):
        return None
    return unit / x * 1000.0 if x > 0 else None


def tag_words(e):
    """words 2 and 3 of 0x4058 (word 2 as float32, word 3 as int): kept for inspection, not used"""
    v = e.get('Canon_0x4058')
    if not isinstance(v, str) or len(v.split()) < 4:
        return None, None
    w = v.split()
    try:
        return round(meta.f32(w[2]), 4), int(w[3])
    except ValueError:
        return None, None


def read_one(path):
    """one frame row from the crxfast metadata reader (header only, no image decode)"""
    row = dict(path=path, dir=os.path.dirname(path), file=os.path.basename(path))
    try:
        e = fastmeta.meta(b'', extra=True, path=path)
    except Exception as x:  # unreadable or unsupported file: counted, not fatal
        row['error'] = str(x)[:80]
        return row
    fd, src = meta.focus_mm(e)
    w2, w3 = tag_words(e)
    boxes = []
    try:
        boxes = meta.af_boxes(e)
    except Exception:
        pass
    row.update(
        time=e.get('SubSecDateTimeOriginal') or e.get('DateTimeOriginal'),
        BurstShotNumber=e.get('BurstShotNumber'),
        PowerOnTime=e.get('PowerOnTime'),
        setting=meta.settings_key(e),
        fd_mm=fd,
        fd_src=src,
        fd_w2=w2,
        fd_w3=w3,
        fl=e.get('FocalLength'),
        fnum=e.get('FNumber'),
        iso=e.get('ISO'),
        exp=e.get('ExposureTime'),
        pitch_um=pitch_um(e),
        lens=e.get('RFLensType') or e.get('LensModel'),
        model=e.get('Model'),
        focus_mode=e.get('FocusMode'),
        bracket=e.get('FocusBracketing'),
        quality=e.get('Quality'),
        af_box=json.dumps([list(map(int, b)) for b in boxes]) if len(boxes) == 1 else '',
        img_w=e.get('AFImageWidth'),
        img_h=e.get('AFImageHeight'),
    )
    return row


def meta_pass(roots, out, jobs, fresh):
    """frames.csv in out (read back when present and not fresh): one row per CR3 below the roots"""
    fp = os.path.join(out, 'frames.csv')
    if os.path.exists(fp) and not fresh:
        return pd.read_csv(fp, dtype={'af_box': str, 'error': str}, keep_default_na=True)
    paths = [p for r in roots for p in walk_cr3(r)]
    t0 = time.time()
    with ThreadPoolExecutor(jobs) as ex:
        rows = list(ex.map(read_one, paths, chunksize=32))
    df = pd.DataFrame(rows, columns=list(META_COLS))
    df.to_csv(fp, index=False)
    print(f'metadata: {len(df)} files in {time.time() - t0:.1f} s, {df.error.notna().sum()} errors', flush=True)
    return df


# ---------------------------------------------------------------- focus runs


def blur_coord(g):
    """per frame of a burst (rows in capture order): fd_img (mm, the tag FD_LAG frames later, interpolated; NaN at
    the end) and c = K / d in sensor px, K = f^2 / (N pitch). Returns (fd_img, c, K) as arrays."""
    fd = g.fd_mm.to_numpy(float)
    n = len(fd)
    lo, fr = math.floor(FD_LAG), FD_LAG - math.floor(FD_LAG)
    fd_img = np.full(n, np.nan)
    for j in range(n):
        a, b = j + lo, j + lo + 1
        if b < n and fr > 0:
            fd_img[j] = (1 - fr) * fd[a] + fr * fd[b]
        elif fr == 0 and a < n:
            fd_img[j] = fd[a]
    f_m = g.fl.to_numpy(float) / 1000.0
    pitch_m = g.pitch_um.to_numpy(float) * 1e-6
    K = f_m**2 / (g.fnum.to_numpy(float) * pitch_m)  # px * m
    c = K / (fd_img / 1000.0)
    return fd_img, c, K


def monotone_runs(c):
    """[(i0, i1)] index ranges (inclusive) of monotone runs of c (NaN ends a run), with the hysteresis of the module
    docstring. A run is grown greedily: its direction is set by the first step larger than the jitter, it continues
    while c stays within max(TOL_PX, TOL_REL x median advancing step) of the run's extreme and advances by at least
    STALL_PX within every STALL_N + 1 frames."""
    n, runs, i = len(c), [], 0
    while i < n - 1:
        if not np.isfinite(c[i]):
            i += 1
            continue
        j, sgn, ext, last_adv, adv = i, 0, c[i], i, []
        while j + 1 < n and np.isfinite(c[j + 1]):
            d = c[j + 1] - ext
            if sgn == 0:
                if abs(d) >= STALL_PX:
                    sgn, ext, last_adv = (1 if d > 0 else -1), c[j + 1], j + 1
                    adv.append(abs(d))
                elif j + 1 - i > STALL_N:  # no movement: slide the start
                    break
                j += 1
                continue
            tol = max(TOL_PX, TOL_REL * np.median(adv)) if adv else TOL_PX
            if sgn * d < -tol:  # fell back: the direction reversed
                break
            if sgn * d > 0:
                if sgn * d >= STALL_PX:
                    adv.append(sgn * d)
                    last_adv = j + 1
                ext = c[j + 1]
            if j + 1 - last_adv > STALL_N:  # stalled
                break
            j += 1
        if sgn != 0:
            # trim the run to its first and last advancing frames: from the frame before the first move to last_adv
            k0 = i
            while k0 + 1 <= last_adv and abs(c[k0 + 1] - c[i]) < STALL_PX:
                k0 += 1
            runs.append((k0, last_adv))
            i = max(last_adv, i + 1)
        else:
            i = j + 1 if j > i else i + 1
    return runs


def find_runs(df):
    """candidate focus runs over the bursts of df (field/burst.group applied): one dict per run"""
    out = []
    for bn, g in df.groupby('burst', sort=True):
        g = g.sort_values('i')
        if len(g) < MIN_FRAMES:
            continue
        fd_img, c, K = blur_coord(g)
        ts = g.ts.to_numpy(float)
        for i0, i1 in monotone_runs(c):
            n = i1 - i0 + 1
            sweep = c[i1] - c[i0]
            if n < MIN_FRAMES or abs(sweep) < MIN_SWEEP_PX:
                continue
            s = g.iloc[i0 : i1 + 1]
            if s.fl.nunique() > 1 or s.fnum.nunique() > 1:
                continue
            dt = np.diff(ts[i0 : i1 + 1])
            if len(dt) and np.nanmax(dt) > MAX_DT:
                continue
            steps = np.diff(c[i0 : i1 + 1])
            back = float(np.clip(-np.sign(sweep) * steps, 0, None).sum())  # total fall-back (px)
            # frames after the run to the end of the burst that have no lag-corrected focus (the last ~3 of a
            # burst): when the run reaches them, the sweep most likely goes on through them (not measured)
            tail = int(np.isnan(c[i1 + 1 :]).all() and len(c) - 1 - i1) if i1 + 1 < len(c) else 0
            sw, nf = abs(float(sweep)), n
            kind = 'sweep' if (nf >= SWEEP_N and sw >= SWEEP_PX) else ('short' if sw >= SHORT_PX else 'minor')
            out.append(
                dict(
                    burst=int(bn),
                    n_burst=len(g),
                    i0=int(i0),
                    i1=int(i1),
                    first=s.file.iloc[0],
                    last=s.file.iloc[-1],
                    folder=os.path.basename(s.dir.iloc[0]),
                    n=n,
                    tail_nofd=tail,
                    burst_first=g.file.iloc[0],
                    burst_last=g.file.iloc[-1],
                    kind=kind,
                    iso_min=int(s.iso.min()),
                    iso_max=int(s.iso.max()),
                    fnum=float(s.fnum.iloc[0]),
                    fl=float(s.fl.iloc[0]),
                    lens=s.lens.iloc[0],
                    exp=s.exp.iloc[0],
                    time=str(s.time.iloc[0])[:22],
                    dur_s=round(float(ts[i1] - ts[i0]), 2),
                    fd_start_mm=round(float(fd_img[i0]), 1),
                    fd_end_mm=round(float(fd_img[i1]), 1),
                    c_start_px=round(float(c[i0]), 2),
                    c_end_px=round(float(c[i1]), 2),
                    sweep_px=round(float(abs(sweep)), 2),
                    step_px_median=round(float(np.median(np.abs(steps))), 2),
                    back_px=round(back, 2),
                    K_pxm=round(float(K[i0]), 1),
                    direction='away' if fd_img[i1] > fd_img[i0] else 'toward',
                    bracket=s.bracket.iloc[0],
                    focus_mode=s.focus_mode.iloc[0],
                    quality=s.quality.iloc[0],
                    paths=list(s.path),
                    boxes=list(s.af_box.fillna('')),
                )
            )
    return out


# ---------------------------------------------------------------- image checks (PRVW preview only)


def prvw_grey(path):
    """the PRVW preview of a CR3 (about 1620 x 1080) as a float32 grey array, or None"""
    try:
        jpg = frame._prvw(cr3.read_head(path))
        if jpg is None:
            return None
        return np.asarray(Image.open(io.BytesIO(jpg)).convert('L'), np.float32)
    except Exception:
        return None


def box_avg(a, k):
    """k x k box average (crops to a multiple of k)"""
    h, w = a.shape[0] // k * k, a.shape[1] // k * k
    return a[:h, :w].reshape(h // k, k, w // k, k).mean((1, 3))


def phase_shift(a, b):
    """integer shift (dy, dx) of b against a by phase correlation (both the same shape, mean removed, Hann window)"""
    win = np.outer(np.hanning(a.shape[0]), np.hanning(a.shape[1]))
    A = np.fft.rfft2((a - a.mean()) * win)
    B = np.fft.rfft2((b - b.mean()) * win)
    R = A * np.conj(B)
    r = np.fft.irfft2(R / (np.abs(R) + 1e-9), s=a.shape)
    dy, dx = np.unravel_index(np.argmax(r), r.shape)
    if dy > a.shape[0] // 2:
        dy -= a.shape[0]
    if dx > a.shape[1] // 2:
        dx -= a.shape[1]
    return -int(dy), -int(dx)


def sharpness(a, box, img_w, img_h):
    """top-2 % mean squared Laplacian of a 2x box average, in the AF box (scaled from AF image px to the preview)
    when one is given, else in the central 60 %"""
    H, W = a.shape
    x0, y0, x1, y1 = int(W * 0.2), int(H * 0.2), int(W * 0.8), int(H * 0.8)
    if box and img_w and img_h:
        try:
            b = json.loads(box)[0]
            sx, sy = W / float(img_w), H / float(img_h)
            bx0, by0, bx1, by1 = int(b[0] * sx), int(b[1] * sy), int(b[2] * sx), int(b[3] * sy)
            if bx1 - bx0 >= 24 and by1 - by0 >= 24 and bx0 >= 0 and by0 >= 0 and bx1 <= W and by1 <= H:
                x0, y0, x1, y1 = bx0, by0, bx1, by1
        except (ValueError, IndexError, TypeError):
            pass
    s = box_avg(a[y0:y1, x0:x1], 2)
    lap = s[1:-1, 1:-1] * 4 - s[:-2, 1:-1] - s[2:, 1:-1] - s[1:-1, :-2] - s[1:-1, 2:]
    v = (lap**2).ravel()
    k = max(1, int(len(v) * 0.02))
    return float(np.partition(v, len(v) - k)[len(v) - k :].mean())


def image_checks(run, img_w, img_h):
    """framing shift, scene change and sharpness profile of a run from its previews (adds keys to run)"""
    ims = [prvw_grey(p) for p in run['paths']]
    ok = [x for x in ims if x is not None and x.shape == ims[0].shape] if ims[0] is not None else []
    if len(ok) < MIN_FRAMES:
        run.update(shift_step_pct=np.nan, drift_pct=np.nan, scene=np.nan, es_ratio=np.nan, es_peak_k=-1, es='')
        return run
    W = ok[0].shape[1]
    small = [box_avg(x, 4) for x in ok]
    steps, pos = [], [(0, 0)]
    for a, b in zip(small[:-1], small[1:]):
        dy, dx = phase_shift(a, b)
        steps.append(math.hypot(dy, dx) * 4)
        pos.append((pos[-1][0] + dy, pos[-1][1] + dx))
    drift = max(math.hypot(p[0] - pos[0][0], p[1] - pos[0][1]) for p in pos) * 4
    # scene change on 96 x 64 thumbnails, each shifted back onto the first frame (integer preview px / 4 per small px)
    th = []
    for x, p in zip(ok, pos):
        y = np.roll(x, (-p[0] * 4, -p[1] * 4), (0, 1))
        th.append(np.asarray(Image.fromarray(y).resize(THUMB, Image.BOX), np.float32))
    t = np.stack(th)[:, 4:-4, 4:-4]  # drop the border the roll wrapped
    med = np.median(t, 0)
    d = t - med
    d = d - np.median(d.reshape(len(t), -1), 1)[:, None, None]
    scene = float(np.percentile((np.abs(d) > MOVE_PX_LEVEL).mean((1, 2)), 90))
    es = [sharpness(x, bx, img_w, img_h) for x, bx in zip(ok, run['boxes'])]
    es = np.array(es)
    run.update(
        shift_step_pct=round(100 * max(steps) / W, 2),
        drift_pct=round(100 * drift / W, 2),
        scene=round(scene, 4),
        es_ratio=round(float(es.max() / max(es.min(), 1e-6)), 2),
        es_peak_k=int(np.argmax(es)),
        es=' '.join(f'{v / es.max():.2f}' for v in es),
    )
    return run


def framing(r):
    """'static', 'jitter' (hand-held or wind, crops still registrable) or 'moving' from the preview shifts"""
    if not np.isfinite(r.get('shift_step_pct', np.nan)):
        return 'n/a'
    if r['shift_step_pct'] <= SHIFT_STEP_PCT and r['drift_pct'] <= SHIFT_DRIFT_PCT:
        return 'static'
    if r['shift_step_pct'] <= JITTER_STEP_PCT and r['drift_pct'] <= JITTER_DRIFT_PCT:
        return 'jitter'
    return 'moving'


def confidence(r):
    """high / medium / low from the image checks and the kind (module docstring, step 5)"""
    if not np.isfinite(r.get('shift_step_pct', np.nan)) or r['kind'] == 'minor':
        return 'low'
    static = framing(r) == 'static'
    calm = r['scene'] < SCENE_MAX
    vis = r['es_ratio'] >= ES_RATIO
    if static and calm and vis and r['kind'] == 'sweep':
        return 'high'
    if framing(r) in ('static', 'jitter') and r['es_ratio'] >= ES_RATIO_MED:
        return 'medium'
    return 'low'


def contact_sheet(path, r, cols=10, tile=192):
    """a PNG of up to `cols` frames of the run r, evenly spaced, each with its file number and its sharpness profile
    value (relative to the run's best); for a look by eye that the scene is static and the focus moves"""
    from PIL import ImageDraw

    paths = r['paths']
    idx = sorted(set(np.linspace(0, len(paths) - 1, min(cols, len(paths))).round().astype(int)))
    es = [float(x) for x in str(r.get('es', '')).split()] if r.get('es') else []
    tiles = []
    for k in idx:
        a = prvw_grey(paths[k])
        if a is None:
            continue
        im = Image.fromarray(a.clip(0, 255).astype(np.uint8)).resize((tile, int(tile * a.shape[0] / a.shape[1])))
        d = ImageDraw.Draw(im)
        lab = os.path.splitext(os.path.basename(paths[k]))[0][-4:] + (f' {es[k]:.2f}' if k < len(es) else '')
        d.rectangle((0, 0, 8 * len(lab), 12), fill=0)
        d.text((2, 0), lab, fill=255)
        tiles.append(im)
    if not tiles:
        return
    w, h = tiles[0].size
    sheet = Image.new('L', (w * len(tiles), h), 0)
    for i, t in enumerate(tiles):
        sheet.paste(t, (i * w, 0))
    sheet.save(path)


# ---------------------------------------------------------------- burst numbering of the viewer


def grouped(df, dirs=None):
    """field/burst.group over the frames of df whose folder name is in dirs (all when None), as the viewer groups the
    frames of an opened root"""
    d = df[df.error.isna()].copy()
    if dirs is not None:
        d = d[d.dir.map(os.path.basename).isin(dirs)]
    return burst.group(d.reset_index(drop=True))


def known_frames(paths):
    """{folder/file: pair-set item id} of the frames in the given pair-set JSON files (stacks already in a set)"""
    out = {}
    for p in paths:
        with open(p) as fh:
            items = json.load(fh)['bursts']
        for b in items:
            for f in b['frames']:
                q = f['path'].replace('\\', '/').split('/')
                out[f'{q[-2]}/{q[-1]}'] = b.get('id', '')
    return out


def picked_frames(paths, alias):
    """{folder/file: (picks item, number of owner picks)} from Pair Rating picks.csv files. An item is written
    '<folder>/R52_<first>.CR3+<n>'; alias maps a folder name of the picks (a copy on another drive) to the card
    folder that holds the same files. The counts are rows of the picks files (judgements, skips included)."""
    count = {}
    for p in paths:
        with open(p, newline='') as fh:
            for row in csv.DictReader(fh):
                b = row.get('burst') or ''
                if '+' in b and '/' in b:
                    count[b] = count.get(b, 0) + 1
    out = {}
    for b, k in count.items():
        head, n = b.rsplit('+', 1)
        folder, name = head.rsplit('/', 1)
        folder = alias.get(folder, folder)
        stem, ext = os.path.splitext(name)
        pre, num = stem[:-4], int(stem[-4:])
        for j in range(int(n)):
            out[f'{folder}/{pre}{(num + j) % 10000:04d}{ext}'] = (b, k)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('roots', nargs='+', help='folders with CR3 files (read only)')
    ap.add_argument('--out', required=True, help='output folder (scratch, never a raw folder)')
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--fresh', action='store_true', help='read the metadata again even when frames.csv exists')
    ap.add_argument('--known', action='append', default=[], help='pair-set JSON of stacks already in a set')
    ap.add_argument('--picks', action='append', default=[], help='Pair Rating picks.csv (owner picks per item)')
    ap.add_argument('--alias', action='append', default=[], help='FOLDER=CARDFOLDER for --picks items')
    ap.add_argument('--scope', action='append', default=[], help='extra grouping scope: comma list of folder names')
    ap.add_argument('--sheets', action='store_true', help='contact sheets of the stacks in <out>/sheets')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for r in a.roots:
        if os.path.realpath(a.out).startswith(os.path.realpath(r)):
            sys.exit('--out must not be below a root (the roots are read only)')
    df = meta_pass(a.roots, a.out, a.jobs, a.fresh)
    # burst numbering per scope: each root folder alone, plus the extra scopes
    folders = sorted({os.path.basename(x) for x in df.dir.dropna()})
    scopes = {f: [f] for f in folders}
    for s in a.scope:
        scopes['+'.join(s.split(','))] = s.split(',')
    main_scope = folders[0] if len(folders) == 1 else '+'.join(folders)
    scopes.setdefault(main_scope, folders)
    nums = {}
    for name, dirs in scopes.items():
        g = grouped(df, dirs)
        b = g.groupby('burst').agg(
            first=('file', 'first'),
            last=('file', 'last'),
            n=('file', 'size'),
            folder=('dir', lambda x: os.path.basename(x.iloc[0])),
            time=('time', 'first'),
            iso=('iso', 'first'),
            fl=('fl', 'first'),
            fnum=('fnum', 'first'),
        )
        b.to_csv(os.path.join(a.out, f'bursts_{name}.csv'))
        nums[name] = {(os.path.basename(d), f): int(n) for d, f, n in zip(g.dir, g.file, g.burst)}
    g = grouped(df, None if len(folders) == 1 else folders)
    t0 = time.time()
    runs = find_runs(g)
    print(f'{len(runs)} candidate runs from {g.burst.nunique()} bursts', flush=True)
    img_w = pd.to_numeric(df.img_w, errors='coerce').median()
    img_h = pd.to_numeric(df.img_h, errors='coerce').median()
    with ThreadPoolExecutor(a.jobs) as ex:
        runs = list(ex.map(lambda r: image_checks(r, img_w, img_h), runs))
    known = known_frames(a.known)
    picked = picked_frames(a.picks, dict(x.split('=', 1) for x in a.alias))
    for r in runs:
        r['confidence'] = confidence(r)
        r['framing'] = framing(r)
        keys = [f"{r['folder']}/{os.path.basename(p)}" for p in r['paths']]
        r['known'] = ' '.join(sorted({known[k] for k in keys if k in known}))
        pk = {picked[k] for k in keys if k in picked}
        r['picks'] = ' '.join(f'{b}:{k}' for b, k in sorted(pk))
        r['n_picked_frames'] = sum(k in picked for k in keys)
        top = max((k for _, k in pk), default=0)
        r['status'] = 'fit' if top >= FIT_PICKS else ('rated' if top else ('in-set' if r['known'] else 'new'))
        r['iso_band'] = next(b for lim, b in ISO_BANDS if r['iso_min'] <= lim)
        for name in scopes:
            key = (r['folder'], r['first'])
            r[f'b_{name}'] = nums[name].get(key, '')
    print(f'image checks: {time.time() - t0:.1f} s', flush=True)
    cols = [k for k in runs[0] if k not in ('paths', 'boxes')] if runs else []
    rd = pd.DataFrame([{k: r[k] for k in cols} for r in runs])
    rd.to_csv(os.path.join(a.out, 'runs.csv'), index=False)
    st = rd[rd.confidence.isin(['high', 'medium'])] if len(rd) else rd
    keep = [
        'first',
        'last',
        'n',
        'iso_min',
        'iso_max',
        'fnum',
        'fl',
        'time',
        'dur_s',
        'fd_start_mm',
        'fd_end_mm',
        'c_start_px',
        'c_end_px',
        'sweep_px',
        'step_px_median',
        'direction',
        'confidence',
        'kind',
        'framing',
        'tail_nofd',
        'burst_first',
        'burst_last',
        'folder',
        'burst',
        'shift_step_pct',
        'drift_pct',
        'scene',
        'es_ratio',
        'es_peak_k',
        'bracket',
        'focus_mode',
        'quality',
        'lens',
        'exp',
        'iso_band',
        'status',
        'known',
        'picks',
        'n_picked_frames',
    ]
    keep += [f'b_{n}' for n in scopes]
    st[[k for k in keep if k in st]].to_csv(os.path.join(a.out, 'stacks.csv'), index=False, quoting=csv.QUOTE_MINIMAL)
    if a.sheets:
        os.makedirs(os.path.join(a.out, 'sheets'), exist_ok=True)
        for r in runs:
            if r['confidence'] in ('high', 'medium'):
                nm = f"{r['folder']}_{os.path.splitext(r['first'])[0]}_{r['kind']}_{r['confidence']}.png"
                contact_sheet(os.path.join(a.out, 'sheets', nm), r)
    print(
        f'stacks: {len(st)} (high {int((rd.confidence == "high").sum())}, medium '
        f'{int((rd.confidence == "medium").sum())}, low {int((rd.confidence == "low").sum())})'
    )


if __name__ == '__main__':
    main()
