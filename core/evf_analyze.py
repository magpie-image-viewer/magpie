#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Analyse a phone slow-motion clip of the EVF looking at evf-clock.html.

Per phone frame: position of the lit run's leading edge (in laptop refreshes,
unwrapped), integrated brightness of the fine row (in "full squares", i.e.
preview integration time in laptop refreshes plus the IPS smear constant),
reference level, laptop drop marker, and an overlay-activity signal from a
user-chosen ROI (e.g. the focus distance scale that appears during AF).

From the leading edge staircase: EVF content steps (a new sensor frame shown),
their spacing in phone frames and their size in laptop refreshes.

usage: core/evf_analyze.py CLIP [--n 48] [--fps 240] [--laptop-hz 240]
                           [--af-roi x0,y0,x1,y1]... [--af-icon x0,y0,x1,y1]...
                           [--out PREFIX] [--reuse]

--af-roi:  region that lights up while AF runs (e.g. focus distance scale;
           it lingers a few s after release).
--af-icon: region holding an icon that disappears while AF-ON is held (IS
           icon etc.); preferred for segmentation. Both repeatable, in
           first-frame pixel coords (portrait); they follow the image drift.
"""

import argparse, subprocess, sys, json
import numpy as np

W, H = 1080, 1920  # after ffmpeg autorotate (portrait phone footage)


def frames(path, crop=None, fmt='gray', limit=None):
    """Yield frames as uint8 arrays. crop = (x, y, w, h)."""
    vf = []
    if crop:
        # yuv420: ffmpeg silently rounds odd crops to even, which would
        # desynchronise the raw frame size; callers must pass even values
        x, y, w, h = crop
        assert x % 2 == 0 and y % 2 == 0 and w % 2 == 0 and h % 2 == 0, crop
        vf = ['-vf', f'crop={w}:{h}:{x}:{y}']
    else:
        w, h = W, H
    ch = 3 if fmt == 'rgb24' else 1
    cmd = ['ffmpeg', '-v', 'error', '-i', path, *vf]
    if limit:
        cmd += ['-frames:v', str(limit)]
    cmd += ['-f', 'rawvideo', '-pix_fmt', fmt, '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=1 << 24)
    sz = w * h * ch
    while True:
        b = p.stdout.read(sz)
        if len(b) < sz:
            break
        a = np.frombuffer(b, np.uint8)
        yield a.reshape(h, w, ch) if ch > 1 else a.reshape(h, w)
    p.wait()


def runs(mask):
    """[(start, end_exclusive)] of True runs in a 1-D bool array."""
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def find_geometry(path, n, sample=480):
    """Locate the fine row, its N square centres, the two references and the
    coarse row from the first `sample` frames (default 2 s, >> one 0.2 s cycle).

    Uses duty cycle (fraction of frames a pixel is lit): fine squares are lit
    a few % of the time, references ~100 %. The fine row is the thickest band
    of rows with many low-duty pixels (EVF border lines are 1-3 px thin).
    Square centres are interpolated between the two references (page layout:
    ref at slot 0, squares at slots 2..N+1, ref at slot N+3)."""
    acc = None
    cnt = 0
    for f in frames(path, limit=sample):
        if acc is None:
            acc = np.zeros(f.shape, np.float32)
            mx = np.zeros(f.shape, np.uint8)
        # lit relative to this frame: the preview background need not be
        # black (exposure simulation off) and bursts can wash it out
        sub = f[::8, ::8]
        med, top = float(np.median(sub)), float(np.percentile(sub, 99.9))
        if top - med < 60:
            continue  # washed out / blacked out
        np.maximum(mx, f, out=mx)
        acc += f > med + 0.5 * (top - med)
        cnt += 1
    duty = acc / cnt
    low = (duty > 0.02) & (duty < 0.35)
    rc = low.sum(1).astype(float)
    cand = np.flatnonzero(rc > 0.4 * rc.max())
    bands = np.split(cand, np.flatnonzero(np.diff(cand) > 1) + 1)
    bands.sort(key=lambda b: -rc[b].sum())

    def has_refs(b):
        # the fine row has an always-lit reference just outside each end of
        # the moving extent; flickering text/icons rows don't
        yc = int(round(np.average(b, weights=rc[b])))
        bb = slice(max(0, yc - len(b) // 2), yc + len(b) // 2 + 1)
        lx = np.flatnonzero(low[bb].any(0))
        if len(lx) < 10:
            return False
        st = [((a + c - 1) / 2) for a, c in runs(duty[bb].max(0) > 0.9) if c - a >= 2]
        ext = lx.max() - lx.min()
        near = 0.15 * ext
        return any(lx.min() - near < x < lx.min() + near for x in st) and any(
            lx.max() - near < x < lx.max() + near for x in st
        )

    good = [b for b in bands if has_refs(b)]
    fb = good[0] if good else bands[0]
    y_fine = int(round(np.average(fb, weights=rc[fb])))
    # coarse row: next band below the fine row (by row sum of low-duty pixels)
    below = [b for b in bands[1:] if b[0] > fb[-1] and b[0] - fb[-1] < 6 * len(fb)]
    y_coarse = int(round(np.average(below[0], weights=rc[below[0]]))) if below else None

    band = slice(max(0, y_fine - len(fb) // 2), y_fine + len(fb) // 2 + 1)
    # references: always-lit blobs on the row; the moving squares lie between
    stat = duty[band].max(0) > 0.9
    sb = [((a + b - 1) / 2, b - a) for a, b in runs(stat) if b - a >= 2]
    lowx = np.flatnonzero(low[band].any(0))
    # refs are the always-lit blobs at the two ends of the moving extent
    # (a square can look static mid-row if the preview integrates long)
    # (a square can look static mid-row if the preview integrates long, and
    # overlays such as the focus scale can extend the moving extent): take
    # the narrowest pair of static blobs that holds >= 85 % of moving pixels
    e_lo, e_hi = np.percentile(lowx, 0.5), np.percentile(lowx, 99.5)
    xsb = sorted(x for x, w in sb)
    best = None
    for i_, l_ in enumerate(xsb):
        for r_ in xsb[i_ + 1 :]:
            if r_ - l_ < 0.5 * (e_hi - e_lo):
                continue
            inside = ((lowx > l_) & (lowx < r_)).mean()
            if inside >= 0.85 and (best is None or r_ - l_ < best[1] - best[0]):
                best = (l_, r_)
    if best:
        ref_l, ref_r = float(best[0]), float(best[1])
    else:
        near = 0.12 * (e_hi - e_lo)
        left = [x for x in xsb if x < e_lo + near]
        right = [x for x in xsb if x > e_hi - near]
        ref_l = float(max(left)) if left else None
        ref_r = float(min(right)) if right else None
    # moving extent, excluding the blurred edges of the references
    lo = ref_l if ref_l is not None else -1e9
    hi = ref_r if ref_r is not None else 1e9
    span = (hi - lo) if ref_l is not None and ref_r is not None else (lowx.max() - lowx.min())
    margin = 0.9 * span / (n + 3)
    xs = lowx[(lowx > lo + margin) & (lowx < hi - margin)]
    x_lo, x_hi = xs.min(), xs.max()
    if ref_l is not None and ref_r is not None:
        pitch = (ref_r - ref_l) / (n + 3)
        x0 = ref_l + 2 * pitch
    else:
        pitch = (x_hi - x_lo) / n  # extent covers n squares incl. their width
        x0 = x_lo + pitch * 0.3
    cx = x0 + pitch * np.arange(n)

    # tilt: duty-weighted centroid of each square column
    cy = []
    ys = np.arange(max(0, y_fine - 3 * len(fb)), y_fine + 3 * len(fb))
    for x in cx:
        xi = int(round(x))
        col = low[ys, max(0, xi - 1) : xi + 2].sum(1) * duty[ys, max(0, xi - 1) : xi + 2].sum(1)
        cy.append(np.average(ys, weights=col) if col.sum() else y_fine)
    ty = np.polyval(np.polyfit(np.arange(n), cy, 1), np.arange(n))

    # reference centres in 2-D from the always-lit pixels (tilt makes an
    # extrapolation from the square row miss them)
    refs_xy = []
    for rx in (ref_l, ref_r):
        if rx is None:
            refs_xy.append(None)
            continue
        xa, xb = int(rx - pitch), int(rx + pitch) + 1
        ya, yb = max(0, y_fine - 3 * len(fb)), y_fine + 3 * len(fb)
        w = np.clip(duty[ya:yb, xa:xb] - 0.9, 0, None)
        ys_, xs_ = np.mgrid[ya:yb, xa:xb]
        refs_xy.append([float((xs_ * w).sum() / w.sum()), float((ys_ * w).sum() / w.sum())] if w.sum() else None)

    g = dict(
        n=n,
        y_fine=y_fine,
        y_coarse=y_coarse,
        pitch=float(pitch),
        refs_xy=refs_xy,
        band_rows=int(len(fb)),
        cx=cx.tolist(),
        cy=ty.tolist(),
        ref_l=ref_l,
        ref_r=ref_r,
        x_lo=int(x_lo),
        x_hi=int(x_hi),
    )
    return g, mx, duty


def centroid(lum, x, y, r, bg):
    """Intensity-weighted centroid in a (2r+1)^2 window around (x, y)."""
    yi, xi = int(round(y)), int(round(x))
    w = lum[yi - r : yi + r + 1, xi - r : xi + r + 1] - bg
    np.clip(w, 0, None, out=w)
    s = w.sum()
    if s < 1:
        return x, y, 0.0
    ys, xs = np.mgrid[yi - r : yi + r + 1, xi - r : xi + r + 1]
    return (xs * w).sum() / s, (ys * w).sum() / s, s


def track_box(lum, x, y, half, search):
    """Best position of a filled (2*half+1)^2 bright square within +-search
    px of (x, y): maximises the box sum (a thin outline can't beat a filled
    square), then refines with the centroid inside that box."""
    xi, yi = int(round(x)), int(round(y))
    r = half + search
    win = lum[yi - r : yi + r + 1, xi - r : xi + r + 1]
    if win.shape != (2 * r + 1, 2 * r + 1):
        return x, y, 0.0
    ii = np.pad(win, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    k = 2 * half + 1
    sums = ii[k:, k:] - ii[:-k, k:] - ii[k:, :-k] + ii[:-k, :-k]
    by, bx = np.unravel_index(np.argmax(sums), sums.shape)
    patch = win[by : by + k, bx : bx + k]
    w = np.clip(patch - patch.min(), 0, None)
    if w.sum() <= 0:
        return x, y, 0.0
    py, px = np.mgrid[:k, :k]
    cx_ = xi - r + bx + (px * w).sum() / w.sum()
    cy_ = yi - r + by + (py * w).sum() / w.sum()
    return cx_, cy_, float(sums[by, bx])


def extract(path, g, af_rois=(), af_icons=(), burst_rois=()):
    """Per frame: track both references (the EVF image drifts in the phone
    frame), place the N sample points on the line between them, and sample
    mean luma in a small box at each point and at each reference."""
    n = g['n']
    pitch = g['pitch']
    cx, cy = np.array(g['cx']), np.array(g['cy'])
    k = np.arange(n)
    slope = np.polyfit(k, cy, 1)[0]
    # references at slots -2 and n+1 in square-index units
    rxy = g.get('refs_xy') or [None, None]
    rl = list(rxy[0]) if rxy[0] else [g['ref_l'], cy[0] - 2 * slope]
    rr = list(rxy[1]) if rxy[1] else [g['ref_r'], cy[-1] + 2 * slope]
    y0 = int(min(cy)) - 60
    y1 = int(max(cy)) + int(4 * pitch) + 60
    rois = [('af', r_) for r_ in af_rois] + [('icon', r_) for r_ in af_icons] + [('burst', r_) for r_ in burst_rois]
    for _, r_ in rois:
        y0 = min(y0, r_[1] - 40)
        y1 = max(y1, r_[3] + 40)
    y0 = max(0, y0) // 2 * 2
    y1 = min(H, (y1 + 1) // 2 * 2)
    rl[1] -= y0
    rr[1] -= y0
    hb = max(1, int(round(pitch * 0.15)))  # sample box half size
    rhalf = max(2, int(round(pitch * 0.3)))  # half size of the ref square in the image
    rl.append(None)
    rr.append(None)  # reference patch sum, set on frame 0
    max_step = 1.5  # px per phone frame; the image drifts slowly
    frac = (k + 2) / (n + 3)  # position of slot k between refs

    out = {k_: [] for k_ in ('sq', 'blue', 'ref', 'refpos', 'drop', 'af', 'icon', 'burst')}
    rl0 = None
    hb2 = hb + max(2, int(round(pitch * 0.2)))  # wider box for overlay detection
    for f in frames(path, crop=(0, y0, W, y1 - y0), fmt='rgb24'):
        lum = f.mean(2)
        for rp in (rl, rr):
            # only the bright core counts, so nearby overlay lines (EVF border
            # flashing during bursts, AF point box) can't drag the tracker
            x, y, s = track_box(lum, rp[0], rp[1], rhalf, 3)
            xi, yi, rr_ = int(round(x)), int(round(y)), 3 * rhalf
            ring = lum[max(0, yi - rr_) : yi + rr_ + 1, max(0, xi - rr_) : xi + rr_ + 1]
            contrast = s / (2 * rhalf + 1) ** 2 - np.median(ring) if ring.size else 0
            if rp[2] is None:
                rp[2] = s
            if s > 0.4 * rp[2] and contrast > 40:
                rp[0], rp[1] = (
                    rp[0] + np.clip(x - rp[0], -max_step, max_step),
                    rp[1] + np.clip(y - rp[1], -max_step, max_step),
                )
        xs = rl[0] + frac * (rr[0] - rl[0])  # noqa
        ys = rl[1] + frac * (rr[1] - rl[1])
        box = lambda x, y: lum[
            int(round(y)) - hb : int(round(y)) + hb + 1, int(round(x)) - hb : int(round(x)) + hb + 1
        ].mean()
        out['sq'].append([box(x, y) for x, y in zip(xs, ys)])
        # camera overlays (AF tracking frames) are blue; the page is grey
        bb = []
        for x, y in zip(xs, ys):
            px = f[int(round(y)) - hb2 : int(round(y)) + hb2 + 1, int(round(x)) - hb2 : int(round(x)) + hb2 + 1].astype(
                np.int16
            )
            bb.append(float((px[..., 2] - (px[..., 0] + px[..., 1]) // 2).max()))
        out['blue'].append(bb)
        out['ref'].append([box(*rl[:2]), box(*rr[:2])])
        out['refpos'].append([rl[0], rl[1] + y0, rr[0], rr[1] + y0])
        # drop marker: under the left reference, on the coarse row
        dy = rl[1] + (g['y_coarse'] - g['y_fine']) if g['y_coarse'] else rl[1] + 3 * pitch
        px = f[
            int(round(dy)) - hb : int(round(dy)) + hb + 1, int(round(rl[0])) - hb : int(round(rl[0])) + hb + 1
        ].astype(float)
        out['drop'].append(px[..., 0].mean() - px[..., 1].mean())
        if rl0 is None:
            rl0 = (rl[0], rl[1])
        dx, dy_ = int(round(rl[0] - rl0[0])), int(round(rl[1] - rl0[1]))
        vals = {'af': [], 'icon': [], 'burst': []}
        for kind, (x0, ay0, x1, ay1) in rois:
            xa, xb = max(0, x0 + dx), min(W, x1 + dx)
            ya, yb = max(0, ay0 - y0 + dy_), min(lum.shape[0], ay1 - y0 + dy_)
            vals[kind].append(lum[ya:yb, xa:xb].mean())
        if rois:
            for k_ in vals:
                out[k_].append(vals[k_])
    return {k_: np.array(v) for k_, v in out.items()}


def blobs_circ(mask):
    """Runs of True in a circular 1-D mask: list of index arrays."""
    n = len(mask)
    if mask.all():
        return [np.arange(n)]
    if not mask.any():
        return []
    s = int(np.flatnonzero(~mask)[0])  # start scanning after a False
    r = np.roll(mask, -s)
    return [(np.arange(a, b) + s) % n for a, b in runs(r)]


def analyse(d, g, fps, laptop_hz, thr=0.35):
    n = g['n']
    sq = d['sq']
    T = len(sq)
    # per-frame normalisation: background = median square (only a few of the
    # N are lit at any time), full = brighter reference of this frame. The
    # preview brightness can change within a clip (exposure simulation off).
    bg = np.median(sq, axis=1)
    ref = d['ref'].max(1)
    refl = np.median(ref)
    span = ref - bg
    valid = span > 40  # not washed out / blacked out
    # per-square residual offset (coarse-row bleed, vignetting of the background)
    resid = np.percentile(sq[valid] - bg[valid, None], 5, axis=0) if valid.any() else np.zeros(n)
    v = (sq - bg[:, None] - resid) / np.where(valid, span, 1)[:, None]
    v[~valid] = 0.0
    # camera overlays (AF tracking frames etc.) sit still; a page square is
    # lit for only a few phone frames per cycle. Anything lit over a whole
    # window of `hold` frames (centred) is overlay, and so are its neighbours.
    hold = int(round(fps * 16 / 240))
    pad = np.pad(v, ((hold // 2, hold - hold // 2 - 1), (0, 0)), mode='edge')
    win = np.lib.stride_tricks.sliding_window_view(pad, hold, axis=0).min(-1)
    overlay = win > 0.2
    overlay = overlay | np.roll(overlay, 1, 1) | np.roll(overlay, -1, 1)
    v = np.where(overlay, 0.0, v)
    bad = overlay.any(1)  # frame has an overlay on the row
    ratio = laptop_hz / fps  # laptop squares per phone frame

    # newest blob per phone frame: the one whose leading edge is furthest
    # ahead of the laptop clock prediction (the older one is a previous EVF
    # frame still visible within the phone exposure)
    t = np.arange(T)
    lead = np.full(T, np.nan)  # leading edge, mod n
    integ = np.full(T, np.nan)  # sum of v over that blob
    nblob = np.zeros(T, int)
    per_frame = []
    for i in range(T):
        if not valid[i]:
            per_frame.append([])
            continue
        bl = blobs_circ(v[i] > thr)
        bl = [b for b in bl if len(b) < n // 2]
        nblob[i] = len(bl)
        cand = []
        for b in bl:
            e = b[-1]
            nx = (e + 1) % n
            L = e + 0.5 + float(np.clip(v[i, nx] / max(v[i, e], 1e-6), 0, 1))
            cand.append((L % n, float(v[i, b].clip(0, None).sum())))
        per_frame.append(cand)
    # clock phase: circular mean of (L - ratio*t)
    ph = [((L - ratio * i) % n) for i, c in enumerate(per_frame) for L, _ in c]
    ang = np.array(ph) * 2 * np.pi / n
    c0 = (np.angle(np.exp(1j * ang).mean()) % (2 * np.pi)) * n / (2 * np.pi)
    for _ in range(3):
        U, I, TT = [], [], []
        for i, c in enumerate(per_frame):
            if not c:
                continue
            P = c0 + ratio * i
            best = None
            for L, s in c:
                u = L + n * np.round((P - L) / n)
                if best is None or u > best[0]:
                    best = (u, s)
            U.append(best[0])
            I.append(best[1])
            TT.append(i)
        U, I, TT = map(np.array, (U, I, TT))
        # refit laptop/phone clock ratio and phase on the newest edges
        ratio, c0 = np.polyfit(TT, U, 1)
    lead[TT] = U
    integ[TT] = I

    # staircase: the newest edge only advances when the EVF shows a new frame
    ok = np.isfinite(lead)
    tt, ll = t[ok], lead[ok]
    ll = np.maximum.accumulate(ll)  # ignore small backward jitter
    dl = np.diff(ll)
    stp = list(np.flatnonzero(dl > 0.6) + 1)
    # an update straddling a phone exposure shows up as two partial steps in
    # consecutive phone frames; the EVF can't update twice in ~4 ms (<=120 Hz),
    # so merge such pairs into the later frame
    merged = []
    i = 0
    while i < len(stp):
        if i + 1 < len(stp) and tt[stp[i + 1]] - tt[stp[i]] == 1:
            merged.append(stp[i + 1])
            i += 2
        else:
            merged.append(stp[i])
            i += 1
    stp = np.array(merged)
    # laptop skips: a page frame the compositor never scanned out is a square
    # that is never lit, not even as IPS decay, while its neighbours are.
    # Mark every square position the newest run covers in any phone frame.
    u_lo, u_hi = int(np.floor(np.nanmin(lead))), int(np.ceil(np.nanmax(lead)))
    seen = np.zeros(u_hi - u_lo + 1, bool)
    known = np.zeros_like(seen)
    for i in np.flatnonzero(np.isfinite(lead)):
        top = int(np.floor(lead[i] - 0.5))
        for u in range(top - 4, top + 1):
            k = u % n
            if overlay[i, k]:
                continue
            known[u - u_lo] = True
            if v[i, k] > 0.15:
                seen[u - u_lo] = True
    skipped = known & ~seen
    skipped[:6] = False
    skipped[-6:] = False
    skip_u = np.flatnonzero(skipped) + u_lo
    skc = np.r_[0, np.cumsum(skipped)]

    def skips_between(a, b):  # skipped squares in (a, b]
        ia = int(np.clip(np.floor(a - 0.5) - u_lo + 1, 0, len(skipped)))
        ib = int(np.clip(np.floor(b - 0.5) - u_lo + 1, 0, len(skipped)))
        return skc[ib] - skc[ia]

    upd_t = tt[stp]  # phone frame of each EVF update
    upd_size = ll[stp] - ll[np.r_[0, stp[:-1]]]  # laptop refreshes between updates
    upd_size = upd_size[1:]  # first one has no predecessor
    prev_l, cur_l = ll[np.r_[0, stp[:-1]]][1:], ll[stp][1:]
    upd_skip = np.array([skips_between(a, b) for a, b in zip(prev_l, cur_l)])
    # not subtracted: the time scale comes from the measured edge slope, which
    # already includes skips; upd_skip only flags intervals that contain one
    upd_gap = np.diff(upd_t)
    # exposure proxy per EVF update: median blob integral over the frames it is newest
    upd_int = np.array([np.nanmedian(integ[tt[a:b]]) for a, b in zip(stp[:-1], stp[1:])])
    # an update is suspect if an overlay touched the row in any frame since the previous one
    badc = np.r_[0, np.cumsum(bad)]
    # ...or if frames without a usable image lie between the two updates
    invc = np.r_[0, np.cumsum(~valid)]
    upd_bad = np.array(
        [badc[tt[b] + 1] - badc[tt[a]] > 0 or invc[tt[b] + 1] - invc[tt[a]] > 0 for a, b in zip(stp[:-1], stp[1:])]
    )
    return dict(
        v=v,
        lead=lead,
        integ=integ,
        nblob=nblob,
        ratio=ratio,
        bad=bad,
        upd_bad=upd_bad,
        valid=valid,
        skip_u=skip_u,
        upd_skip=upd_skip,
        upd_t=upd_t,
        upd_size=upd_size,
        upd_gap=upd_gap,
        upd_int=upd_int,
        ref=ref,
        refl=refl,
    )


def auto_overlays(path, g, fps, scale=8):
    """Find camera overlay signals without user coordinates, from a low-res
    pass (1/scale) over the clip.

    burst: the EVF border flashes on shots; it lifts the mean brightness of
      the whole frame in short pulses. Signal = frame mean (strip excluded)
      minus a 0.25 s rolling median, clipped at 0.
    icon: pixels bright in the first 0.4 s (the clip starts idle) that go
      dark for long stretches together (IS icon etc. vanish while AF-ON is
      held). Clustered by agreeing with the majority on/off pattern.
    blackout: whole frame drops below 30 % of its median (burst start with
      blackout-free off)."""
    w, h = W // scale, H // scale
    cmd = [
        'ffmpeg',
        '-v',
        'error',
        '-i',
        path,
        '-vf',
        f'scale={w}:{h}:flags=area',
        '-f',
        'rawvideo',
        '-pix_fmt',
        'gray',
        '-',
    ]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(-1, h, w)
    T = len(a)
    # exclude the clock strip (fine + coarse rows) and a margin
    y_lo = int((min(g['cy']) - 2.5 * g['pitch']) / scale)
    y_hi = int((max(g['cy']) + 5 * g['pitch']) / scale) + 1
    keep = np.ones((h, w), bool)
    keep[max(0, y_lo) : y_hi] = False

    s = a[:, keep].mean(1).astype(float)
    k = int(round(fps / 4)) | 1
    pad = np.pad(s, (k // 2, k // 2), mode='edge')
    base = np.median(np.lib.stride_tricks.sliding_window_view(pad, k), -1)
    burst = np.clip(s - base, 0, None)
    blackout = s < 0.3 * np.median(s)

    # icon candidates
    n0 = max(10, int(0.4 * fps))
    v0 = np.median(a[:n0], 0).astype(float)
    cand = keep & (v0 > 80)
    ys, xs = np.nonzero(cand)
    icon = None
    info = dict(icon_px=0)
    if len(ys):
        px = a[:, ys, xs].astype(float)  # T x P
        dark = px < 0.35 * v0[ys, xs]
        frac = dark.mean(0)
        sel = (frac > 0.05) & (frac < 0.95)
        for _ in range(3):
            if sel.sum() < 4:
                break
            pat = dark[:, sel].mean(1) > 0.5
            agree = (dark == pat[:, None]).mean(0)
            sel = sel & (agree > 0.85) if _ else (agree > 0.85) & (frac > 0.05)
        if sel.sum() >= 4:
            icon = 200 * (px[:, sel] / v0[ys[sel], xs[sel]]).mean(1)  # ~200 lit, ~0 dark
            info = dict(
                icon_px=int(sel.sum()),
                icon_box=[
                    int(xs[sel].min() * scale),
                    int(ys[sel].min() * scale),
                    int((xs[sel].max() + 1) * scale),
                    int((ys[sel].max() + 1) * scale),
                ],
            )
    info['blackout_frames'] = int(blackout.sum())
    return dict(
        burst=burst[:, None], icon=(icon[:, None] if icon is not None else np.zeros((T, 0))), blackout=blackout
    ), info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('clip')
    ap.add_argument('--n', type=int, default=48)
    ap.add_argument('--fps', type=float, default=240)
    ap.add_argument('--laptop-hz', type=float, default=240)
    roi = lambda s: [int(x) for x in s.split(',')]
    ap.add_argument('--af-roi', type=roi, action='append', default=[])
    ap.add_argument('--af-icon', type=roi, action='append', default=[])
    ap.add_argument(
        '--burst-roi', type=roi, action='append', default=[], help='region of the EVF border that flashes on each shot'
    )
    ap.add_argument('--out', default=None)
    ap.add_argument('--geom-only', action='store_true')
    ap.add_argument('--reuse', action='store_true', help='reuse PREFIX_raw.npz')
    a = ap.parse_args()
    out = a.out or a.clip.rsplit('.', 1)[0]

    g, mx, mn = find_geometry(a.clip, a.n)
    json.dump(g, open(out + '_geom.json', 'w'), indent=1)
    print(
        f"fine row y={g['y_fine']} coarse y={g['y_coarse']} pitch={g['pitch']:.2f}px "
        f"refs={g['ref_l']},{g['ref_r']} moving x={g['x_lo']}..{g['x_hi']} band={g['band_rows']}rows"
    )
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    y = g['y_fine']
    vis = np.stack([mx] * 3, -1)[y - 60 : y + 120].copy()
    for x, yy in zip(g['cx'], g['cy']):
        vis[int(round(yy)) - y + 60, int(round(x))] = (255, 0, 0)
    for r in (g['ref_l'], g['ref_r']):
        if r is not None:
            vis[60, int(round(r))] = (0, 255, 0)
    plt.imsave(out + '_geom.png', np.kron(vis, np.ones((3, 3, 1), np.uint8)))
    if a.geom_only:
        return

    import os

    raw = out + '_raw.npz'
    if a.reuse and os.path.exists(raw):
        d = dict(np.load(raw))
    else:
        d = extract(a.clip, g, a.af_roi, a.af_icon, a.burst_roi)
        if not (a.af_roi or a.af_icon or a.burst_roi):
            ov, info = auto_overlays(a.clip, g, a.fps)
            T_ = min(len(d['sq']), len(ov['burst']))
            d = {k_: (v_[:T_] if len(v_) >= T_ else v_) for k_, v_ in d.items()}
            d.update({k_: v_[:T_] for k_, v_ in ov.items()})
            print(
                f"auto overlays: AF icon pixels {info['icon_px']} box {info.get('icon_box')}, "
                f"blackout frames {info['blackout_frames']}"
            )
        np.savez_compressed(raw, **d)
    r = analyse(d, g, a.fps, a.laptop_hz)
    T = len(d['sq'])
    t = np.arange(T) / a.fps
    lap_hz = r['ratio'] * a.fps

    # AF state: icons that vanish (preferred) or regions that light up
    def norm(x):
        lo, hi = np.percentile(x, 2), np.percentile(x, 98)
        return (x - lo) / (hi - lo) if hi - lo > 5 else np.full_like(x, np.nan)

    af_sig = None
    ic = d.get('icon', np.zeros((0,)))
    ar = d.get('af', np.zeros((0,)))
    if ic.ndim == 2 and ic.shape[1]:
        af_sig = np.nanmean([1 - norm(ic[:, j]) for j in range(ic.shape[1])], 0)
    elif ar.ndim == 2 and ar.shape[1]:
        af_sig = np.nanmean([norm(ar[:, j]) for j in range(ar.shape[1])], 0)
    af_on = None
    if af_sig is not None:
        # debounce: majority over 5 frames
        af_on = np.convolve(af_sig > 0.5, np.ones(5), 'same') >= 3

    # bursts: the EVF border flashes once per shot
    shots = np.array([], int)
    in_burst = np.zeros(T, bool)
    bu = d.get('burst', np.zeros((0,)))
    if bu.ndim == 2 and bu.shape[1]:
        bs = np.nanmean([norm(bu[:, j]) for j in range(bu.shape[1])], 0)
        hi = bs > 0.5
        shots = np.flatnonzero(hi[1:] & ~hi[:-1]) + 1
        if len(shots):
            grp = np.split(shots, np.flatnonzero(np.diff(shots) > 0.5 * a.fps) + 1)
            for gg in grp:
                per = int(np.median(np.diff(gg))) if len(gg) > 1 else 0
                in_burst[gg[0] : gg[-1] + per + 1] = True
        # the AF icons also vanish while shooting: hold the pre-burst AF state
        if af_on is not None:
            for sgm in np.split(np.arange(T), np.flatnonzero(np.diff(in_burst.astype(int))) + 1):
                if in_burst[sgm[0]] and sgm[0] > 0:
                    af_on[sgm] = af_on[sgm[0] - 1]
    # per-update table
    with open(out + '_updates.csv', 'w') as fh:
        fh.write('phone_frame,t,interval_refreshes,interval_ms,gap_phone_frames,blob_integral\n')
        for i in range(len(r['upd_size'])):
            pf = r['upd_t'][i + 1]
            fh.write(
                f"{pf},{pf / a.fps:.5f},{r['upd_size'][i]:.3f},{r['upd_size'][i] / lap_hz * 1e3:.3f},"
                f"{r['upd_gap'][i]},{r['upd_int'][i]:.3f}\n"
            )
    with open(out + '_frames.csv', 'w') as fh:
        fh.write('frame,t,lead,integral,nblob,ref_l,ref_r,refx_l,refy_l,refx_r,refy_r,drop,af_on\n')
        for i in range(T):
            rp = d['refpos'][i]
            fh.write(
                f"{i},{t[i]:.5f},{r['lead'][i]:.3f},{r['integ'][i]:.3f},{r['nblob'][i]},"
                f"{d['ref'][i, 0]:.1f},{d['ref'][i, 1]:.1f},{rp[0]:.1f},{rp[1]:.1f},{rp[2]:.1f},{rp[3]:.1f},"
                f"{d['drop'][i]:.1f},{int(af_on[i]) if af_on is not None else -1}\n"
            )

    ok = np.isfinite(r['lead'])
    print(f"frames {T} ({t[-1]:.2f} s)   newest edge found in {ok.mean() * 100:.1f}% of frames")
    print(
        f"frames without a usable strip image (washed out / blacked out): {(~r['valid']).sum()} "
        f"({(~r['valid']).mean() * 100:.1f}%)"
    )
    print(f"laptop clock from edge slope: {lap_hz:.2f} Hz  (phone assumed {a.fps} fps)")
    ns = len(r['skip_u'])
    print(
        f"laptop page frames never shown (compositor skips, not seen by the page's counter): {ns} = {ns / t[-1]:.2f}/s"
    )
    if ns > 1:
        gs = np.diff(r['skip_u'])
        print(
            f"  skip spacing (squares): median {np.median(gs):.0f}, p10 {np.percentile(gs, 10):.0f}, p90 {np.percentile(gs, 90):.0f}"
        )
    print(f"ref drift: left x {np.ptp(d['refpos'][:, 0]):.1f}px y {np.ptp(d['refpos'][:, 1]):.1f}px")
    sz = r['upd_size']
    ub = r['upd_bad']
    print(
        f"EVF updates {len(r['upd_t'])} -> {len(r['upd_t']) / t[-1]:.2f} per s; "
        f"{ub.mean() * 100:.1f}% touched by camera overlays (excluded below)"
    )
    print(f"frames with overlay on the row: {r['bad'].mean() * 100:.1f}%")

    def report(name, sel):
        s = sz[sel]
        if len(s) < 5:
            print(f"  {name:44s} n={len(s)} (too few)")
            return
        h = np.round(s * 2) / 2
        u, c = np.unique(h, return_counts=True)
        hist = ', '.join(f'{x:g}:{y}' for x, y in zip(u, c) if y >= max(2, 0.002 * len(s)))
        print(
            f"  {name:44s} n={len(s):5d}  median {np.median(s):.2f} refr = "
            f"{np.median(s) / lap_hz * 1e3:.2f} ms ({lap_hz / np.median(s):.1f} Hz)  "
            f"mean {s.mean() / lap_hz * 1e3:.2f} ms  phone-clock {phone_rate(sel):.1f}/s  blob {np.nanmedian(r['upd_int'][sel]):.2f} sq  | {hist}"
        )

    ut_f = r['upd_t'][1:]

    def phone_rate(sel):  # detected updates per real second
        u = ut_f[sel]
        return (len(u) - 1) / ((u[-1] - u[0]) / a.fps) if len(u) > 1 and u[-1] > u[0] else np.nan

    print('update interval by segment (laptop refreshes; histogram in 0.5 refresh bins):')
    report('all', ~ub)
    state = np.zeros(T, int)
    if af_on is not None:
        state += af_on.astype(int)
    state += 2 * in_burst
    names = {0: 'idle', 1: 'AF', 2: 'burst', 3: 'AF+burst'}
    if af_on is not None or in_burst.any():
        for sgm in np.split(np.arange(T), np.flatnonzero(np.diff(state)) + 1):
            a0, a1 = sgm[0], sgm[-1]
            sel = (ut_f >= a0) & (ut_f <= a1) & ~ub
            label = f"{names[state[a0]]} {a0 / a.fps:5.2f}-{a1 / a.fps:5.2f}s"
            if state[a0] >= 2:
                ns_ = ((shots >= a0) & (shots <= a1)).sum()
                label += f" [{ns_} shots, {ns_ / ((a1 - a0 + 1) / a.fps):.1f}/s]"
            report(label, sel)
    if 'blackout' in d and d['blackout'].any():
        bo = d['blackout'].astype(bool)
        for s0, s1 in runs(bo):
            print(f"  EVF blackout at {s0 / a.fps:6.3f} s: {(s1 - s0) / a.fps * 1e3:.1f} ms ({s1 - s0} phone frames)")
    print(f"drop marker frames: {(d['drop'] > 40).sum()}")

    # rolling rate: updates in 250 ms window
    win = int(a.fps / 4)
    m = np.zeros(T)
    m[r['upd_t']] = 1
    rate = np.convolve(m, np.ones(win), 'same') * (a.fps / win)
    ut = r['upd_t'][1:] / a.fps
    fig, ax = plt.subplots(5, 1, figsize=(15, 13), sharex=True)
    ax[0].plot(t, rate, lw=0.8)
    ax[0].set_ylabel('EVF updates/s\n(250 ms window)')
    for yv, cc in ((120, 'g'), (60, 'r')):
        ax[0].axhline(yv, ls=':', c=cc)
    ax[1].plot(ut[~r['upd_bad']], sz[~r['upd_bad']] / lap_hz * 1e3, '.', ms=2)
    ax[1].plot(ut[r['upd_bad']], sz[r['upd_bad']] / lap_hz * 1e3, 'x', ms=3, c='orange')
    ax[1].set_ylabel('update interval (ms)\nlaptop clock')
    ax[1].set_ylim(0, 40)
    for yv, cc in ((1e3 / 120, 'g'), (1e3 / 60, 'r')):
        ax[1].axhline(yv, ls=':', c=cc)
    ax[2].plot(ut, r['upd_int'], '.', ms=2)
    ax[2].set_ylabel('blob integral\n(squares)')
    ax[3].plot(t, d['ref'][:, 0], lw=0.5, label='ref L')
    ax[3].plot(t, d['ref'][:, 1], lw=0.5, label='ref R')
    ax[3].set_ylabel('ref level')
    ax[3].legend()
    if af_sig is not None:
        ax[4].plot(t, af_sig * 100, lw=0.6, label='AF signal')
        ax[4].fill_between(t, 0, af_on * 100, alpha=0.15, label='AF on')
    if in_burst.any():
        ax[4].fill_between(t, 0, in_burst * 60, alpha=0.3, color='k', label='burst')
        for axx in ax[:3]:
            for s_ in shots:
                axx.axvline(s_ / a.fps, c='k', lw=0.3, alpha=0.3)
    ax[4].plot(t, d['drop'], lw=0.6, c='r', label='drop (R-G)')
    ax[4].legend()
    ax[4].set_xlabel('real time (s)')
    fig.tight_layout()
    fig.savefig(out + '_timeline.png', dpi=80)

    # kymograph snippets for eyeballing
    fig, ax = plt.subplots(1, 3, figsize=(15, 10))
    for axx, s in zip(ax, (int(T * 0.15), int(T * 0.45), int(T * 0.75))):
        axx.imshow(
            r['v'][s : s + 120],
            aspect='auto',
            cmap='inferno',
            vmin=0,
            vmax=1.2,
            interpolation='nearest',
            extent=(-0.5, a.n - 0.5, s + 120, s),
        )
        L = r['lead'][s : s + 120] % a.n
        axx.plot(L - 0.5, np.arange(s, s + 120) + 0.5, 'c.', ms=3)
        axx.set_title(f'frames {s}..{s + 120}')
    fig.tight_layout()
    fig.savefig(out + '_kymo.png', dpi=70)


if __name__ == '__main__':
    main()
