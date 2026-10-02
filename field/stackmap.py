"""Stack Map (proposed): what a manual-focus stack covers, from the optics and from the images.

A focus stack is a burst of frames taken at stepped focus distances with no AF box. The AF-box measures have nothing
to look at there, so this module reads the whole-frame focus maps (field/focusmap.py) of every frame of the burst
and the optics of field/optics.py:

  shots        consecutive frames with the same focus distance (within SHOT_TOL_MM) are one shot; the shots of a
               stack, ordered by object distance, are numbered 0 .. n-1: the depth index
  step         object-distance step between neighbouring shots (mm, thin lens with the magnification of
               optics.magnification: thin lens, the focus distance tag) and the depth of field there; both unknown (NaN) where the file gives no magnification or sensor size
  coverage     depth of field / step of each neighbouring pair (>= 1: the sharp zones touch or overlap; < 1: a gap of
               step - depth of field). The fit line through step against depth index gives the mean step
  evidence     per chunk of the frame, the shot with the highest map p (the depth index at which that part of the
               scene is sharpest), and how much the sharp chunks (p >= focusmap.SHARP_P) of neighbouring shots
               overlap; the optics predict overlap when the coverage is >= 1

Display and analysis only: nothing here is stored in a row or changes a score. Standard library and numpy.
"""

import math
import statistics

import numpy as np

from . import fitutil, focusmap, optics

SHOT_TOL_MM = 0.5  # frames whose focus distances differ by less than this are one shot
MIN_CHUNK = 128  # smallest chunk (px)
REF_W = 8192  # width at which focusmap.CHUNK is defined


def chunk_for(w):
    """the chunk side (px) for an image of width w: focusmap.CHUNK at 8192 px, scaled with the width, in steps of 16"""
    try:
        w = float(w)
    except (TypeError, ValueError):
        return focusmap.CHUNK
    if not w > 0:
        return focusmap.CHUNK
    return max(MIN_CHUNK, int(round(focusmap.CHUNK * w / REF_W / 16.0)) * 16)


def _f(v):
    try:
        v = float(v)
        return v if math.isfinite(v) else math.nan
    except (TypeError, ValueError):
        return math.nan


def shots(rows):
    """-> list of dict(frames=[index in rows], fd, s_obj, dof, m, f_eff) in order of object distance; rows without a
    focus distance are left out. rows: frame dicts with fd_img or fd_mm, fl, fnum, Model, LensModel, sensor_diag"""
    out = []
    for i, r in enumerate(rows):
        d = _f(r.get('fd_img'))
        if not d > 0:
            d = _f(r.get('fd_mm'))
        if not d > 0:
            continue
        for s in out:
            if abs(s['fd'] - d) <= SHOT_TOL_MM:
                s['frames'].append(i)
                break
        else:
            out.append(dict(frames=[i], fd=d))
    out.sort(key=lambda s: s['fd'])
    for s in out:
        r = rows[s['frames'][0]]
        mo = optics.magnification(r)
        c = optics.coc_of(r)
        n = _f(r.get('fnum'))
        m = mo['m']
        dof = optics.dof_mm(n, c, m)
        s.update(
            m=math.nan if m is None else m,
            src=mo['src'],
            s_obj=mo['s_obj'],
            f_eff=mo['f_eff'],
            dof=math.nan if dof is None else dof,
        )
    return out


def steps(sh):
    """-> per neighbouring pair of shots: dict(a, b, step, dof, coverage, gap) with object-distance step (mm), the
    mean depth of field of the pair, dof / step (inf for a zero step) and the uncovered gap (mm, 0 when covered).
    Step, dof, coverage and gap are NaN where the file gives no magnification or sensor size (optics.py)"""
    out = []
    for a, b in zip(sh, sh[1:]):
        st = abs(b['s_obj'] - a['s_obj'])
        dof = statistics.fmean([a['dof'], b['dof']]) if math.isfinite(a['dof'] + b['dof']) else math.nan
        cov = math.inf if st == 0 else dof / st
        out.append(
            dict(
                a=sh.index(a),
                b=sh.index(b),
                step=st,
                dof=dof,
                coverage=cov,
                gap=math.nan if math.isnan(cov) else 0.0 if not math.isfinite(cov) or cov >= 1 else st - dof,
            )
        )
    return out


def fit_step(sh):
    """-> (mean step per depth index in mm from a least-squares line of object distance on depth index, mean dof of
    the stack, coverage ratio dof / step) or NaNs with fewer than 2 shots with an object distance"""
    pts = [(k, s['s_obj'], s['dof']) for k, s in enumerate(sh) if math.isfinite(s['s_obj'])]
    if len(pts) < 2:
        return math.nan, math.nan, math.nan
    k = np.array([p[0] for p in pts], float)
    s = np.array([p[1] for p in pts], float)
    slope = fitutil.slope(k, s)
    dof = float(np.nanmean([p[2] for p in pts]))
    return abs(slope), dof, (math.inf if slope == 0 else dof / abs(slope))


def shot_p(sh, maps):
    """-> array (shots, chunks) of the highest map p over the frames of each shot (frame to frame jitter is large, so the best frame counts) (NaN where a chunk has no p)"""
    out = []
    for s in sh:
        a = np.array(
            [[np.nan if v is None else v for v in maps[i]['p']] for i in s['frames'] if maps[i] is not None], float
        )
        out.append(
            np.nanmax(a, axis=0)
            if a.size and not np.all(np.isnan(a))
            else np.full(len(maps[s['frames'][0]]['p']), np.nan)
        )
    return np.array(out)


def evidence(P, thr=None):
    """-> dict(best, pmax, sharp, overlap, covered): best[c] = depth index of the highest p of chunk c (-1 when no
    shot reaches thr), pmax, sharp[k] = number of chunks with p >= thr in shot k, overlap[k] = share of the sharp
    chunks of the smaller of shots k and k+1 that both have sharp, covered = share of chunks sharp in any shot"""
    thr = focusmap.SHARP_P if thr is None else thr
    with np.errstate(all='ignore'):
        Pf = np.where(np.isnan(P), -1.0, P)
        best = np.argmax(Pf, axis=0)
        pmax = np.max(Pf, axis=0)
    best = np.where(pmax >= thr, best, -1)
    S = Pf >= thr
    ov = []
    for k in range(len(P) - 1):
        n = min(S[k].sum(), S[k + 1].sum())
        ov.append(float((S[k] & S[k + 1]).sum() / n) if n else math.nan)
    return dict(
        best=best.tolist(),
        pmax=[round(float(v), 3) for v in pmax],
        sharp=S.sum(axis=1).astype(int).tolist(),
        overlap=ov,
        covered=float(S.any(axis=0).mean()) if S.size else math.nan,
    )


def summary(rows, maps, thr=None):
    """the Stack Map of one burst. rows: frame dicts, maps: focusmap.compute results in the same order (a frame whose
    map failed is None). -> dict(shots, steps, fit, evidence, chunk, cols, rows, agree) or None with no shot"""
    sh = shots(rows)
    sh = [s for s in sh if any(maps[i] is not None for i in s['frames'])]
    if not sh:
        return None
    ref = next(maps[i] for s in sh for i in s['frames'] if maps[i] is not None)
    P = shot_p(sh, maps)
    ev = evidence(P, thr)
    st = steps(sh)
    step, dof, cov = fit_step(sh)
    ov = ev['overlap']
    # agreement: a pair the optics call covered (coverage >= 1) should show sharp chunks in common, and a pair with a
    # gap should show fewer; report both means, the caller judges
    ocov = [o for o, s in zip(ov, st) if math.isfinite(o) and s['coverage'] >= 1]
    ogap = [o for o, s in zip(ov, st) if math.isfinite(o) and s['coverage'] < 1]
    return dict(
        chunk=ref['chunk'],
        cols=ref['cols'],
        rows=ref['rows'],
        shots=[
            dict(k=k, fd=s['fd'], s_obj=s['s_obj'], m=s['m'], dof=s['dof'], frames=s['frames'], src=s['src'])
            for k, s in enumerate(sh)
        ],
        steps=st,
        fit=dict(step_mm=step, dof_mm=dof, coverage=cov),
        evidence=ev,
        agree=dict(
            overlap_covered=statistics.fmean(ocov) if ocov else math.nan,
            n_covered=len(ocov),
            overlap_gap=statistics.fmean(ogap) if ogap else math.nan,
            n_gap=len(ogap),
        ),
    )
