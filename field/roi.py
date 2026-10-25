# SPDX-License-Identifier: GPL-3.0-or-later
"""The Subject ROI: where the Subject target is scored (spec: notes/eagle/2026-10-19-target-roi-score-spec.md section 1). The AF box is not an
input. The ROI is the whole subject mask, Md: the detector's mask dilated by ROI_DILATE px. The eye and head ROIs of the first design
(the Part Stage's boxes) are gone: on the validation bursts, the crow and the cam0929 frames they sat on the wrong part in whole bursts
(a back, a wing root) and wandered by more than an ROI side, so no part is ever the target (notes/eagle/2026-10-19-roi-eye-head-judgement.md is
not kept; the numbers are in docs/STATUS.md).

A frame's ROI passes its geometry when the ROI's bounding box is at least ROI_MIN px a side and it covers at least ROI_AREA_SUBJECT x
ROI_MIN^2 px. The burst has a Subject target when the geometry passes on at least ROI_GEOM_SHARE of the frames that have a subject mask and
the ROI is readable on at least max(READ_MIN, READ_SHARE) of them (readable: no empty-target state, and a box tile or an edge / texture
reading, see readable). A frame without a passing ROI is unrated.

An ROI is a dict(kind ('subject'; 'box' for the user's own box, made in af_viewer.track_roi), box [x0, y0, x1, y1] (its bounding box, image px), mask (x0, y0, x1, y1, bool array of the box's size), area (px)).
Everything here is numpy; it holds no state."""

import numpy as np

ROI_DILATE = 16  # px the detector's mask is dilated by (Md): the mask is cell-limited and its edge is loose
ROI_MIN = 160  # smallest side of an ROI's bounding box, px; also the eye square's smallest side
ROI_AREA_SUBJECT = 1.0  # the covered area the subject mask needs, as a multiple of ROI_MIN^2
ROI_GEOM_SHARE = 0.6  # the ROI's geometry must pass on this share of a burst's subject frames
READ_SHARE = 0.25  # ... and a reading on this share of them
READ_MIN = 2  # ... or on this many, whichever is more
KINDS = (
    'subject',
    'box',
)  # the ROI kinds (the column roi_kind stays); 'box': the user's own box when the detector finds no mask (af_viewer.track_roi)
KIND_NAME = {'subject': 'Subject mask', 'box': 'Subject box'}  # the page's wording of a kind
_DIL_STEP = 4  # the dilation runs on a grid of this many px (the mask's own cells are far coarser)


def dilate(full, r=ROI_DILATE, W=None, H=None):
    """Md: the mask full ((x0, y0, x1, y1, bool array), subject_cpu.unpack_mask) dilated by r px (a square window, on a grid of _DIL_STEP px) ->
    the same tuple with its box grown by r and cut to the image (0, 0, W, H) when W and H are given. Empty mask: None"""
    x0, y0, x1, y1, m = full
    m = np.asarray(m, bool)
    if not m.any():
        return None
    s = _DIL_STEP
    gx0, gy0 = max(0, x0 - r) // s * s, max(0, y0 - r) // s * s
    gx1, gy1 = x1 + r if W is None else min(W, x1 + r), y1 + r if H is None else min(H, y1 + r)
    gx1, gy1 = max(gx1, x1), max(gy1, y1)  # the mask itself always fits
    gw, gh = -(-(gx1 - gx0) // s), -(-(gy1 - gy0) // s)  # grid cells
    big = np.zeros((gh * s, gw * s), bool)
    big[y0 - gy0 : y1 - gy0, x0 - gx0 : x1 - gx0] = m
    g = big.reshape(gh, s, gw, s).any(axis=(1, 3)).astype(np.int32)
    k = -(-r // s)  # the dilation in cells
    p = np.pad(g, k)
    c = np.cumsum(np.cumsum(np.pad(p, ((1, 0), (1, 0))), axis=0), axis=1)
    w = 2 * k + 1
    d = (c[w:, w:] - c[:-w, w:] - c[w:, :-w] + c[:-w, :-w]) > 0
    out = np.repeat(np.repeat(d, s, axis=0), s, axis=1)[: gy1 - gy0, : gx1 - gx0]
    return gx0, gy0, gx0 + out.shape[1], gy0 + out.shape[0], out


def _cut(md, rect):
    """the tuple md cut to the rectangle rect (x0, y0, x1, y1) -> the tuple tightened to the bounding box of the pixels that remain, or None
    when none remain"""
    x0, y0, x1, y1, m = md
    a, b = max(x0, int(rect[0])), max(y0, int(rect[1]))
    c, d = min(x1, int(rect[2])), min(y1, int(rect[3]))
    if c <= a or d <= b:
        return None
    sub = m[b - y0 : d - y0, a - x0 : c - x0]
    ys, xs = np.nonzero(sub.any(axis=1))[0], np.nonzero(sub.any(axis=0))[0]
    if not len(ys) or not len(xs):
        return None
    return (
        a + int(xs[0]),
        b + int(ys[0]),
        a + int(xs[-1]) + 1,
        b + int(ys[-1]) + 1,
        sub[ys[0] : ys[-1] + 1, xs[0] : xs[-1] + 1],
    )


def make(md):
    """the Subject ROI of one frame, or None when its geometry fails. md: Md (dilate) -> dict(kind, box, mask, area) (module docstring)"""
    if md is None:
        return None
    t = _cut(md, md[:4])
    if t is None:
        return None
    area = int(t[4].sum())
    if t[2] - t[0] < ROI_MIN or t[3] - t[1] < ROI_MIN or area < ROI_AREA_SUBJECT * ROI_MIN**2:
        return None
    return dict(kind='subject', box=[t[0], t[1], t[2], t[3]], mask=t, area=area)


def candidates(full, W, H):
    """the ROI of one frame -> {'subject': ROI or None}. full: the frame's subject mask ((x0, y0, x1, y1, bool), None for none)"""
    md = None if full is None else dilate(full, ROI_DILATE, W, H)
    return {'subject': make(md)}


OUTLINE_CELLS = 48  # the outline is traced on a grid of at most this many cells across the ROI's longer side
OUTLINE_TOL = 0.7  # the outline's simplification tolerance, in grid cells


def _dp(pts, tol):
    """Douglas-Peucker simplification of the closed polygon pts (list of (x, y)) -> the kept vertices (numpy, recursion on index ranges)"""
    a = np.asarray(pts, float)
    n = len(a)
    if n <= 4:
        return a
    keep = np.zeros(n, bool)
    keep[0] = keep[n // 2] = True
    stack = [
        (0, n // 2),
        (n // 2, n),
    ]  # the closed loop: split at its first and middle vertex, the last closes to the first
    while stack:
        i, j = stack.pop()
        b = a[j % n]
        d = b - a[i]
        seg = a[i + 1 : j]
        if not len(seg):
            continue
        L = np.hypot(*d)
        dist = (
            np.hypot(*(seg - a[i]).T)
            if L == 0
            else np.abs(d[0] * (seg[:, 1] - a[i][1]) - d[1] * (seg[:, 0] - a[i][0])) / L
        )
        k = int(np.argmax(dist))
        if dist[k] > tol:
            keep[i + 1 + k] = True
            stack += [(i, i + 1 + k), (i + 1 + k, j)]
    return a[keep]


def outline(r, cells=OUTLINE_CELLS, tol=OUTLINE_TOL):
    """the page's outline of the ROI r (dict(box, mask, ...)): the outer contour of its largest connected part, traced on a coarse grid
    (at most `cells` cells along the longer side) and simplified to tol cells -> 'x,y;x,y;...' in image px (clipped to the ROI's box), or ''
    when there is no part. The page draws it instead of the bounding box"""
    x0, y0, x1, y1, m = r['mask']
    h, w = m.shape
    s = max(1, int(np.ceil(max(h, w) / cells)))
    gh, gw = -(-h // s), -(-w // s)
    pad = np.zeros((gh * s, gw * s), bool)
    pad[:h, :w] = m
    g = pad.reshape(gh, s, gw, s).mean(axis=(1, 3)) >= 0.25
    if not g.any():
        return ''
    lab = np.zeros(g.shape, int)  # connected parts (4-neighbour), the biggest kept
    n = 0
    sizes = [0]
    for sy, sx in zip(*np.nonzero(g)):
        if lab[sy, sx]:
            continue
        n += 1
        lab[sy, sx] = n
        q, cnt = [(sy, sx)], 0
        while q:
            cy, cx = q.pop()
            cnt += 1
            for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                if 0 <= ny < gh and 0 <= nx < gw and g[ny, nx] and not lab[ny, nx]:
                    lab[ny, nx] = n
                    q.append((ny, nx))
        sizes.append(cnt)
    c = lab == int(np.argmax(sizes))
    e = np.pad(c, 1)
    edges = {}  # clockwise unit edges of the part's cells that touch no cell of it: start vertex -> end vertices
    for cy, cx in zip(*np.nonzero(c)):
        for dy, dx, a, b in (
            (-1, 0, (cx, cy), (cx + 1, cy)),
            (0, 1, (cx + 1, cy), (cx + 1, cy + 1)),
            (1, 0, (cx + 1, cy + 1), (cx, cy + 1)),
            (0, -1, (cx, cy + 1), (cx, cy)),
        ):
            if not e[cy + 1 + dy, cx + 1 + dx]:
                edges.setdefault(a, []).append(b)
    loops = []
    while edges:
        a0 = next(iter(edges))
        loop, a = [a0], a0
        while True:
            nxt = edges.get(a)
            if not nxt:
                break
            b = nxt.pop()
            if not nxt:
                del edges[a]
            if b == a0:
                break
            loop.append(b)
            a = b
        loops.append(loop)
    loop = max(loops, key=len)
    v = _dp(loop, tol)
    px = np.clip(v * s + np.array([x0, y0]), [x0, y0], [x1, y1])
    return ';'.join('%d,%d' % (int(round(a)), int(round(b))) for a, b in px)


def readable(fu):
    """True when the ROI reading in fu (track.measure_zone's dict of the ROI) is usable: the Empty Target gives no empty or too-noisy
    state, and the ROI has a box tile (fa_sm_fa_tile75) or a RAW Edge Width reading in the edge or texture state"""
    if not fu or fu.get('fa_sm_tg_state'):
        return False
    tile = fu.get('fa_sm_fa_tile75')
    row = fu.get('fa_sm_row') or {}
    has_tile = isinstance(tile, (int, float)) and tile == tile
    return has_tile or str(row.get('raw_ew_state') or '') in ('edge', 'texture')


def need_read(n):
    """readable frames the ROI needs among n subject frames: max(READ_MIN, READ_SHARE x n), rounded up, but never more than n (a one-frame burst needs its one frame)"""
    return min(int(n), max(READ_MIN, int(np.ceil(READ_SHARE * n))))


def need_geom(n):
    """frames the ROI's geometry must pass among n subject frames: at least ROI_GEOM_SHARE x n, rounded up"""
    return int(np.ceil(ROI_GEOM_SHARE * n - 1e-9))
