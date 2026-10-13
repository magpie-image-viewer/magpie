"""THROWAWAY research spike (branch spike-dpraw): loaders and small fits shared by dp_analyze.py and dp_figure.py.

Labels are the physical (agent-made) labels of the first ladder card: c_px_signed is the blur-disc diameter computed from
the smoothed lens focus distance and the scene distance z (gd_z peak of the scene's lowest-ISO stack). They are not
human ratings.
"""

import csv
import os

import numpy as np

AF_ZONE = 17  # centre tile of the 7 x 5 grid = the AF box


def load(scratch):
    """returns dict: stacks {id: dict(idx, files, iso, c, dfs, z, fl, fnum, rows(frame row index into disp arrays))},
    disp (npz), frames {path: csv row}, pitch (mm per px)"""
    lab = list(csv.DictReader(open(os.path.join(scratch, "card-1014/ladders/labels.csv"))))
    fr = {}
    for r in csv.DictReader(open(os.path.join(scratch, "card-1014/field-out/frames.csv"))):
        fr[r["dir"] + "/" + r["file"]] = r
    disp = np.load(os.path.join(scratch, "dpraw/out/disp.npz"))
    paths = list(disp["path"])
    pos = {p: i for i, p in enumerate(paths)}
    stacks = {}
    for r in lab:
        if r["path"] not in pos:
            continue
        s = stacks.setdefault(
            int(r["stack"]),
            dict(
                rows=[],
                files=[],
                c=[],
                dfs=[],
                iso=int(r["iso"]),
                scene=int(r["scene"]),
                z=float(r["z_mm"]),
                fl=float(r["fl_mm"]),
                fnum=float(r["fnum"]),
            ),
        )
        s["rows"].append(pos[r["path"]])
        s["files"].append(r["path"])
        s["c"].append(float(r["c_px_signed"]))
        s["dfs"].append(float(r["d_f_smooth_mm"]))
    for s in stacks.values():
        for k in ("c", "dfs"):
            s[k] = np.array(s[k])
        s["rows"] = np.array(s["rows"])
    r0 = next(iter(fr.values()))
    pitch = float(r0["sensor_diag"]) / np.hypot(float(r0["img_w"]), float(r0["img_h"]))
    return dict(stacks=stacks, disp=disp, frames=fr, pitch=pitch)


def reading(fr, files, col):
    """float array of a frames.csv column over files (nan when empty)"""
    out = []
    for f in files:
        v = fr[f][col]
        out.append(float(v) if v not in ("", None) else np.nan)
    return np.array(out)


def ols(x, y):
    """(slope, intercept, rms residual, residual standard error, n)"""
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    n = len(x)
    A = np.vstack([x, np.ones(n)]).T
    (a, b), *_ = np.linalg.lstsq(A, y, rcond=None)
    res = y - (a * x + b)
    rms = float(np.sqrt(np.mean(res**2)))
    se = float(np.sqrt(np.sum(res**2) / max(n - 2, 1)))
    return float(a), float(b), rms, se, n


def root_fit(x, y):
    """zero crossing of a line y(x) fitted to the points: (x0, standard error of x0 from the residuals, n)"""
    x, y = np.asarray(x, float), np.asarray(y, float)
    a, b, _, se, n = ols(x, y)
    if n < 3 or a == 0:
        return np.nan, np.nan, n
    x0 = -b / a
    sxx = np.sum((x - x.mean()) ** 2)
    sx0 = se / abs(a) * np.sqrt(1.0 / n + (x0 - x.mean()) ** 2 / sxx)
    return float(x0), float(sx0), n


def peak_focus(fds, score, min_peak=1.0, iso_frac=0.6):
    """copy of ladders_lib.peak_focus: best-focus distance (mm) from a score large near focus (parabola of log(score)
    against the diopter over the peak frame and two neighbours each side)"""
    sc = np.where(np.isfinite(score), score, -np.inf)
    k = int(np.argmax(sc))
    lo, hi = max(0, k - 2), min(len(score), k + 3)
    xs, ys = 1000.0 / fds[lo:hi], score[lo:hi]
    if hi - lo >= 3 and np.all(np.isfinite(ys)) and np.all(ys > 0):
        a, b, _ = np.polyfit(xs, np.log(ys), 2)
        if a < 0:
            xp = -b / (2 * a)
            if xs.min() - 1e-9 <= xp <= xs.max() + 1e-9:
                return 1000.0 / xp
    return float(fds[k])


def blur_disc_px(d, z, f, n, pitch_mm):
    """same formula as ladders_lib.blur_disc_px: signed blur-disc diameter in px, positive when d < z"""
    c = f * f / (n * (d - f)) * np.abs(z - d) / z / pitch_mm
    return np.where(z > d, c, -c)
