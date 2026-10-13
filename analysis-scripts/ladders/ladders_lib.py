# THROWAWAY spike code (physical defocus ladders, 2026-10-14). Not runtime. numpy and PIL only.
"""Shared helpers for the ladders spike: load the af_field frames.csv of the card-1014 shots, group frames into focus
stacks, group stacks into scenes, smooth the lens focus distance, find the best-focus distance of a scene and turn the
focus distance of every frame into a signed blur-disc diameter on the sensor.

Inputs: the af_field output folder (env LADDERS_IN, default $MAGPIE_DATA/_scratch/card-1014/field-out). Outputs go to
LADDERS_OUT (default $MAGPIE_DATA/_scratch/card-1014/ladders). MAGPIE_DATA must be exported explicitly.

Labels made here are PHYSICAL labels (lens focus distance and the best-focus distance found on the lowest-ISO twin of a
scene). They are not the user's ratings and no rating file is read.
"""

import csv
import os
from datetime import datetime

import numpy as np

DATA = os.environ.get("MAGPIE_DATA", "")
IN_DIR = os.environ.get("LADDERS_IN", os.path.join(DATA, "_scratch", "card-1014", "field-out"))
OUT_DIR = os.environ.get("LADDERS_OUT", os.path.join(DATA, "_scratch", "card-1014", "ladders"))
MIN_STACK = 14  # stacks with fewer frames are not ladders (single test frames, aborted brackets)
GAP_S = 8.0  # time gap in s that ends a stack
FD_DROP = 0.985  # a focus distance below this fraction of the previous frame starts a new stack (bracket restart)
SCENE_SIM = 0.7  # high-pass thumbnail correlation of consecutive stacks below this starts a new scene
PEAK_MIN = 1.0  # gd_z at the peak frame must reach this for a stack to count as having a peak
PEAK_ISO = 0.2  # ... and the median gd_z of the stack must stay below this fraction of the peak (isolated peak)
POLY_DEG = 4  # degree of the per-stack polynomial that smooths the lens focus distance against the frame index


def fnum_of(row, key):
    """Float of a CSV cell, NaN when the cell is empty or not a number."""
    try:
        return float(row[key])
    except (KeyError, ValueError, TypeError):
        return float("nan")


def shot_time(row):
    """Capture time of a frame in s since the epoch (EXIF time with fractional seconds)."""
    return datetime.strptime(row["time"][:22], "%Y:%m:%d %H:%M:%S.%f").timestamp()


def load_frames():
    """All rows of frames.csv sorted by file name; each row is a dict of strings."""
    with open(os.path.join(IN_DIR, "frames.csv"), newline="") as fh:
        rows = list(csv.DictReader(fh))
    rows.sort(key=lambda r: r["file"])
    return rows


def group_stacks(rows):
    """Split the sorted rows into stacks: consecutive frames with the same lens, f-number, ISO and exposure time, a time
    gap of at most GAP_S and a focus distance that does not restart (drop below FD_DROP of the previous frame). Returns a
    list of row lists."""
    stacks, cur, prev = [], [], None
    for r in rows:
        key = (r["LensModel"], r["fnum"], r["iso"], r["exp_s"])
        fd, tt = float(r["fd_mm"]), shot_time(r)
        if prev is not None and (key != prev[0] or fd < prev[1] * FD_DROP or tt - prev[2] > GAP_S) and cur:
            stacks.append(cur)
            cur = []
        cur.append(r)
        prev = (key, fd, tt)
    if cur:
        stacks.append(cur)
    return stacks


def thumb_vec(row, tiles_dir=None):
    """High-pass, unit-norm vector of the grey context thumbnail of a frame (for scene matching)."""
    from PIL import Image, ImageFilter

    tiles_dir = tiles_dir or os.path.join(IN_DIR, "tiles")
    p = os.path.join(tiles_dir, "%s_%s_ctx.jpg" % (row["dir"], row["file"][:-4]))
    im = Image.open(p).convert("L").crop((0, 0, 220, 147))
    a = np.asarray(im, float) - np.asarray(im.filter(ImageFilter.GaussianBlur(6)), float)
    a = a[8:-8, 8:-8]
    a = a - a.mean()
    return (a / np.linalg.norm(a)).ravel()


def group_scenes(stacks):
    """Scene id per stack. Stacks of MIN_STACK frames or more are chained in time order. A new scene starts when the
    thumbnail correlation of the middle frame with the previous ladder stack drops below SCENE_SIM, when the lens or the
    focal length changes, or when the ISO falls back to the lowest ISO of the running scene after higher ISOs were shot
    (a new ladder, which may sit at another focus distance). Shorter stacks get scene -1.
    Returns (scene ids, list of consecutive correlations)."""
    ids, sims, last, sid = [], [], None, -1
    isos, lens = [], None
    for s in stacks:
        if len(s) < MIN_STACK:
            ids.append(-1)
            sims.append(float("nan"))
            continue
        v = thumb_vec(s[len(s) // 2])
        iso = int(s[0]["iso"])
        sim = float(v @ last) if last is not None else 0.0
        key = (s[0]["LensModel"], s[0]["fl"])
        restart = bool(isos) and iso == min(isos) and max(isos) > iso
        if last is None or sim < SCENE_SIM or key != lens or restart:
            sid += 1
            isos = []
        isos.append(iso)
        lens = key
        ids.append(sid)
        sims.append(sim)
        last = v
    return ids, sims


def smooth_fd(fd):
    """Smoothed lens focus distance (mm) of one stack: polynomial of degree POLY_DEG against the frame index. The lens
    value jitters by a few mm and repeats values in the 0x4058 maker-note field. Returns (smoothed, rms residual mm)."""
    x = np.arange(len(fd), dtype=float)
    deg = min(POLY_DEG, len(fd) - 2)
    p = np.polyfit(x / len(fd), fd, deg)
    fs = np.polyval(p, x / len(fd))
    return fs, float(np.sqrt(np.mean((fs - fd) ** 2)))


def peak_focus(fds, score, min_peak=PEAK_MIN, iso_frac=PEAK_ISO):
    """Best-focus distance (mm) of one stack from a score that is large near focus. The peak frame is the argmax; the
    position comes from a parabola fitted to log(score) against the diopter 1000/fd over the peak frame and two
    neighbours each side (all five must be positive, else the plain argmax distance is returned).
    min_peak and iso_frac default to PEAK_MIN and PEAK_ISO.
    Returns (distance mm, peak frame index, peak score, isolated flag)."""
    sc = np.where(np.isfinite(score), score, -np.inf)
    k = int(np.argmax(sc))
    pk = float(sc[k])
    fin = score[np.isfinite(score)]
    iso = bool(pk >= min_peak and len(fin) > 3 and np.median(fin) < iso_frac * pk)
    lo, hi = max(0, k - 2), min(len(score), k + 3)
    xs, ys = 1000.0 / fds[lo:hi], score[lo:hi]
    if hi - lo >= 3 and np.all(np.isfinite(ys)) and np.all(ys > 0):
        a, b, _ = np.polyfit(xs, np.log(ys), 2)
        if a < 0:
            xp = -b / (2 * a)
            if xs.min() - 1e-9 <= xp <= xs.max() + 1e-9:
                return 1000.0 / xp, k, pk, iso
    return float(fds[k]), k, pk, iso


def blur_disc_px(d, z, f, n, pitch_mm):
    """Signed blur-disc diameter on the sensor, in px: c = f^2 / (N (d - f)) * |z - d| / z / pitch with d the lens focus
    distance, z the subject distance (both mm), f the focal length (mm, the effective value with an extender), N the
    effective f-number. Positive when the lens is focused in front of the subject (d < z), negative behind it."""
    c = f * f / (n * (d - f)) * np.abs(z - d) / z / pitch_mm
    return np.where(z > d, c, -c)
