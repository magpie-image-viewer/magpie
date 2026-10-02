# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion spike, 2026-10-03). Not runtime, not maintained.

Shared helpers of the "Pan Vectors" spike: burst finding from CR3 timestamps, the 1/4-scale grey frame from
the embedded JPEG, the AF box of a frame from the maker notes, and the motion estimators compared:
  bg_shift     field.track.bg_shift (global phase correlation), run on the same 1/4 grey frames
  block_pc     block-wise phase correlation over a grid (numpy) -> vector field
  dis, farneback  OpenCV dense optical flow (research only; OpenCV is not a runtime dependency)
  split        robust split of a vector field: dominant background (median, RANSAC affine) vs residual cluster
Raws are read only. Run with the scratch venv's python from the repository root.
"""

import os, sys, time, math
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from field import cr3, tjdec, fastmeta, meta, track  # noqa: E402
from field import burst as fburst  # noqa: E402

RAWS = os.environ.get('MOTION_RAWS', '<raws>')  # folder of the CR3 files (set the variable)
QS = 4  # grey decode scale: 1/4 (2048 x 1366 px for 8192 px)


def meta_of(path):
    """-> (Exif-like dict, source) of one CR3 (header read only)"""
    head = cr3.read_head(path)
    return fastmeta.get(None, os.path.basename(path), head)


def stamp(e):
    return fburst._ts(e.get('SubSecDateTimeOriginal'))


def af_box_of(e):
    """AF box (x0, y0, x1, y1) in full-size px when the frame has exactly one AF area, else None"""
    try:
        bs = meta.af_boxes(
            e, e.get('ImageWidth') or e.get('ExifImageWidth'), e.get('ImageHeight') or e.get('ExifImageHeight')
        )
    except (KeyError, ValueError, TypeError):
        return None
    return tuple(bs[0]) if len(bs) == 1 and bs[0][2] > bs[0][0] else None


def frame_grey(path):
    """-> (grey uint8 at 1/QS, W, H full-size, decode ms incl. read)"""
    t = time.perf_counter()
    _, jpg = cr3.read_cr3(path)
    W, H, _ = tjdec.header(jpg)
    g = tjdec.decode_gray(jpg, None, scale=QS)
    return g, W, H, 1e3 * (time.perf_counter() - t)


# ---- estimators -----------------------------------------------------------------------------------------


def bg_shift_full(a, b):
    """track.bg_shift on 1/QS grey frames; track.SC is 8 there, so the result is rescaled to full-size px:
    -> (dx, dy, strength, ms). Note: track.bg_shift reduces 2x and multiplies by 2 * track.SC; here the frames
    are 1/QS, so the shift is (px at 1/QS/2 reduce) x 2 x QS"""
    t = time.perf_counter()
    dx, dy, s = track.bg_shift(a, b)
    k = QS / track.SC
    return dx * k, dy * k, s, 1e3 * (time.perf_counter() - t)


def _win(n):
    return np.outer(np.hanning(n), np.hanning(n)).astype(np.float32)


def block_pc(a, b, bs=64, step=32, up=True):
    """block-wise phase correlation. a, b: grey frames (1/QS). Blocks of bs x bs px at stride step; per block the
    FFT phase correlation peak (integer, parabolic sub-pixel when up). -> (xs, ys centres (px at 1/QS), vx, vy
    (px at 1/QS), peak strength), arrays over the grid, and ms"""
    t = time.perf_counter()
    h, w = a.shape
    ny, nx = (h - bs) // step + 1, (w - bs) // step + 1
    iy = (np.arange(ny) * step)[:, None] + np.arange(bs)[None, :]
    ix = (np.arange(nx) * step)[:, None] + np.arange(bs)[None, :]
    A = a.astype(np.float32)[iy[:, None, :, None], ix[None, :, None, :]]  # ny, nx, bs, bs
    B = b.astype(np.float32)[iy[:, None, :, None], ix[None, :, None, :]]
    A = A - A.mean(axis=(2, 3), keepdims=True)
    B = B - B.mean(axis=(2, 3), keepdims=True)
    wn = _win(bs)
    FA, FB = np.fft.rfft2(A * wn), np.fft.rfft2(B * wn)
    R = FB * np.conj(FA)
    R /= np.abs(R) + 1e-3
    c = np.fft.irfft2(R, s=(bs, bs))
    flat = c.reshape(ny, nx, -1)
    k = flat.argmax(-1)
    pk = np.take_along_axis(flat, k[..., None], -1)[..., 0]
    py, px = k // bs, k % bs
    vy = np.where(py > bs // 2, py - bs, py).astype(np.float32)
    vx = np.where(px > bs // 2, px - bs, px).astype(np.float32)
    if up:

        def sub(dm, d0, dp):
            den = dm - 2 * d0 + dp
            return np.where(np.abs(den) > 1e-6, 0.5 * (dm - dp) / den, 0.0)

        gy, gx = np.indices((ny, nx))
        cy = lambda d: c[gy, gx, (py + d) % bs, px]
        cx = lambda d: c[gy, gx, py, (px + d) % bs]
        vy = vy + np.clip(sub(cy(-1), pk, cy(1)), -0.5, 0.5)
        vx = vx + np.clip(sub(cx(-1), pk, cx(1)), -0.5, 0.5)
    xs = np.arange(nx) * step + bs / 2
    ys = np.arange(ny) * step + bs / 2
    X, Y = np.meshgrid(xs, ys)
    return X, Y, vx, vy, pk, 1e3 * (time.perf_counter() - t)


def _cv():
    import cv2

    cv2.setNumThreads(1)
    return cv2


def _down(a, s):
    cv2 = _cv()
    return a if s == 1 else cv2.resize(a, (a.shape[1] // s, a.shape[0] // s), interpolation=cv2.INTER_AREA)


def flow_dis(a, b, s=1, preset='medium', cell=32):
    """OpenCV DIS flow a -> b, single thread, on frames reduced a further s times (INTER_AREA, in the timing).
    -> (X, Y, vx, vy, ms): sampled every cell px (1/QS px), vectors in px at 1/QS"""
    cv2 = _cv()
    t = time.perf_counter()
    A, B = _down(a, s), _down(b, s)
    d = cv2.DISOpticalFlow_create(
        {'fast': cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST, 'medium': cv2.DISOPTICAL_FLOW_PRESET_MEDIUM}[preset]
    )
    f = d.calc(A, B, None)
    ms = 1e3 * (time.perf_counter() - t)
    return _sample(f, cell // s, s) + (ms,)


def flow_farneback(a, b, s=2, cell=32):
    cv2 = _cv()
    t = time.perf_counter()
    A, B = _down(a, s), _down(b, s)
    f = cv2.calcOpticalFlowFarneback(A, B, None, 0.5, 5, 21, 3, 5, 1.1, 0)
    ms = 1e3 * (time.perf_counter() - t)
    return _sample(f, cell // s, s) + (ms,)


def _sample(f, g, s):
    """lattice of the flow f (reduced s times) every g px of it -> X, Y (px at 1/QS), vx, vy (px at 1/QS)"""
    h, w = f.shape[:2]
    ys, xs = np.arange(g // 2, h - g // 2 + 1, g), np.arange(g // 2, w - g // 2 + 1, g)
    X, Y = np.meshgrid(xs, ys)
    return (X * s).astype(np.float32), (Y * s).astype(np.float32), f[Y, X, 0] * s, f[Y, X, 1] * s


def block_pc_init(a, b, bs=64, step=32):
    """global shift (track.bg_shift, 1/QS frames; ms counted) then block_pc on b compensated by it (blocks that
    would leave b are skipped: NaN vectors). -> (X, Y, vx, vy, peak, ms, (sx, sy) the global shift in px at 1/QS)"""
    t = time.perf_counter()
    dx, dy, st, _ = bg_shift_full(a, b)
    sx, sy = int(round(dx / QS)), int(round(dy / QS))  # px at 1/QS
    h, w = a.shape
    ax0, ax1 = max(0, -sx), min(w, w - sx)
    ay0, ay1 = max(0, -sy), min(h, h - sy)
    if ax1 - ax0 < 2 * bs or ay1 - ay0 < 2 * bs:
        X, Y, vx, vy, pk, _ = block_pc(a[: 2 * bs, : 2 * bs], b[: 2 * bs, : 2 * bs], bs, step)
        nan = np.full_like(vx, np.nan)
        return X, Y, nan, nan, pk, 1e3 * (time.perf_counter() - t), (sx, sy)
    X, Y, vx, vy, pk, _ = block_pc(a[ay0:ay1, ax0:ax1], b[ay0 + sy : ay1 + sy, ax0 + sx : ax1 + sx], bs, step)
    X, Y = X + ax0, Y + ay0
    return X, Y, vx + sx, vy + sy, pk, 1e3 * (time.perf_counter() - t), (sx, sy)


# ---- the split -------------------------------------------------------------------------------------------


def _affine_fit(x, y, vx, vy, w=None):
    M = np.stack([np.ones_like(x), x, y], 1)
    if w is not None:
        s = np.sqrt(w)[:, None]
        M, vx, vy = M * s, vx * s[:, 0], vy * s[:, 0]
    px = np.linalg.lstsq(M, vx, rcond=None)[0]
    py = np.linalg.lstsq(M, vy, rcond=None)[0]
    return px, py


def _affine_pred(p, x, y):
    return p[0][0] + p[0][1] * x + p[0][2] * y, p[1][0] + p[1][1] * x + p[1][2] * y


def split(X, Y, vx, vy, wt=None, model='affine', tau=1.5, seed=0, iters=200, rel=0.05, fw=2048, fh=1366):
    """robust split of a vector field into dominant background motion and the rest.
    model 'median': background = (median vx, median vy); 'affine': RANSAC affine (3 point samples, inlier when the
    vector lies within tau px (1/QS) of the model; refit on inliers). wt: optional weight per vector (peak strength;
    weight < 0.05 is dropped). -> dict(bg=(vx, vy at the frame centre), inl bool array, res_x, res_y residual
    vectors, share of valid vectors). tau_eff = tau + rel x |median vector|; fw, fh: frame size (1/QS px) for the border drop"""
    x, y, ux, uy = X.ravel(), Y.ravel(), vx.ravel(), vy.ravel()
    ok = np.isfinite(ux) & np.isfinite(uy)
    if wt is not None:
        ok &= wt.ravel() > 0.05
    if ok.sum() < 6:
        return None
    # tau grows with the speed (flow error is relative), and cells whose content leaves the frame are dropped
    m0 = (np.median(ux[ok]), np.median(uy[ok]))
    tau = tau + rel * math.hypot(*m0)
    if fw:
        ok &= (x + m0[0] > 0) & (x + m0[0] < fw) & (y + m0[1] > 0) & (y + m0[1] < fh)
    if ok.sum() < 6:
        return None
    if model == 'median':
        m = (np.median(ux[ok]), np.median(uy[ok]))
        # mode refinement: the largest cluster in the vectors, mean shift from the median
        for _ in range(5):
            d = np.hypot(ux - m[0], uy - m[1])
            sel = ok & (d < tau)
            if sel.sum() < 3:
                break
            m = (ux[sel].mean(), uy[sel].mean())
        rx, ry = ux - m[0], uy - m[1]
        inl = ok & (np.hypot(rx, ry) < tau)
        bg = m
    else:
        rng = np.random.default_rng(seed)
        idx = np.flatnonzero(ok)
        best, bn = None, -1
        for _ in range(iters):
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
        cx, cy = x[ok].mean(), y[ok].mean()
        bg = tuple(float(v) for v in _affine_pred(p, np.array(cx), np.array(cy)))
    return dict(
        bg=bg,
        inl=inl.reshape(X.shape),
        ok=ok.reshape(X.shape),
        rx=rx.reshape(X.shape),
        ry=ry.reshape(X.shape),
        share=float(inl.sum() / ok.sum()),
    )


def clusters(X, Y, sp, tau=1.5, min_cells=3, step=None):
    """connected components (8-neighbour) of the outlier cells (valid, residual >= tau) of a split.
    -> list of dict(cells, box (x0, y0, x1, y1 at 1/QS, spanning cell centres +- step/2), v (mean residual vx, vy),
    mean_res) sorted by cell count, largest first"""
    out_ = sp['ok'] & ~sp['inl']
    h, w = out_.shape
    seen = np.zeros_like(out_)
    step = step or float(X[0, 1] - X[0, 0])
    res = []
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
            if len(cells) < min_cells:
                continue
            c = np.array(cells)
            xs, ys = X[c[:, 0], c[:, 1]], Y[c[:, 0], c[:, 1]]
            res.append(
                dict(
                    cells=len(cells),
                    box=(
                        float(xs.min() - step / 2),
                        float(ys.min() - step / 2),
                        float(xs.max() + step / 2),
                        float(ys.max() + step / 2),
                    ),
                    v=(float(sp['rx'][c[:, 0], c[:, 1]].mean()), float(sp['ry'][c[:, 0], c[:, 1]].mean())),
                    mean_res=float(np.hypot(sp['rx'][c[:, 0], c[:, 1]], sp['ry'][c[:, 0], c[:, 1]]).mean()),
                )
            )
    res.sort(key=lambda r: -r['cells'])
    return res


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return ix / u if u > 0 else 0.0


# ---- multi-hypothesis block matching ('mh') ------------------------------------------------------------


def pc_peaks(a, b, k=4, sep=6):
    """top-k separated peaks of the global phase correlation of a, b reduced 2x (the track.bg_shift recipe).
    -> list of (dx, dy, strength) in px of the reduced frames"""

    def red(x):
        x = x[: x.shape[0] // 2 * 2, : x.shape[1] // 2 * 2].astype(np.float32)
        x = 0.25 * (x[0::2, 0::2] + x[1::2, 0::2] + x[0::2, 1::2] + x[1::2, 1::2])
        x -= x.mean()
        return x * np.outer(np.hanning(x.shape[0]), np.hanning(x.shape[1])).astype(np.float32)

    ra, rb = red(a), red(b)
    R = np.fft.rfft2(rb) * np.conj(np.fft.rfft2(ra))
    R /= np.abs(R) + 1e-6
    c = np.fft.irfft2(R, s=ra.shape)
    h, w = c.shape
    out = []
    c = c.copy()
    for _ in range(k):
        y, x = np.unravel_index(int(np.argmax(c)), c.shape)
        out.append((float(x - w if x > w // 2 else x), float(y - h if y > h // 2 else y), float(c[y, x])))
        for dy in range(-sep, sep + 1):
            for dx in range(-sep, sep + 1):
                c[(y + dy) % h, (x + dx) % w] = -1
    return out


def _box(cs, y0, x0, bs):
    """block sums from the zero-padded cumulative sum cs, blocks of bs x bs at (y0, x0) arrays"""
    return cs[y0 + bs, x0 + bs] - cs[y0, x0 + bs] - cs[y0 + bs, x0] + cs[y0, x0]


def mh_field(a, b, bs=24, step=12, k=3, jit=1, ncc_min=0.5, margin=0.15):
    """multi-hypothesis block matching on the 1/(2 QS) frames (a, b are 1/QS; reduced 2x here). Hypotheses: the top k
    global phase correlation peaks and the zero shift (the subject held still by the pan). Per block of bs px at stride
    step: the best normalised cross-correlation over each hypothesis +- jit px (a cross of offsets). The dominant
    hypothesis is the one that wins most blocks (the background); a block is foreground when another hypothesis beats
    it by margin with ncc >= ncc_min. -> (X, Y, vx, vy, fg bool, ok bool) on the block lattice (px at 1/QS), ms"""
    t = time.perf_counter()
    A = a[: a.shape[0] // 2 * 2, : a.shape[1] // 2 * 2].astype(np.float32)
    A = 0.25 * (A[0::2, 0::2] + A[1::2, 0::2] + A[0::2, 1::2] + A[1::2, 1::2])
    Bm = b[: b.shape[0] // 2 * 2, : b.shape[1] // 2 * 2].astype(np.float32)
    Bm = 0.25 * (Bm[0::2, 0::2] + Bm[1::2, 0::2] + Bm[0::2, 1::2] + Bm[1::2, 1::2])
    h, w = A.shape
    hyps = [(int(round(dx)), int(round(dy))) for dx, dy, _ in pc_peaks(a, b, k)]
    if (0, 0) not in hyps:
        hyps.append((0, 0))
    ny, nx = (h - bs) // step + 1, (w - bs) // step + 1
    y0 = (np.arange(ny) * step)[:, None] * np.ones((1, nx), int)
    x0 = (np.arange(nx) * step)[None, :] * np.ones((ny, 1), int)
    cz = lambda m: np.pad(m.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    n = bs * bs
    sa, saa = _box(cz(A), y0, x0, bs), _box(cz(A * A), y0, x0, bs)
    va = saa - sa * sa / n
    csb, csbb = cz(Bm), cz(Bm * Bm)
    best = []  # per hypothesis: (ncc, sx, sy) arrays
    for hx, hy in hyps:
        bn = np.full((ny, nx), -1.0, np.float32)
        bsx, bsy = np.zeros((ny, nx), np.float32), np.zeros((ny, nx), np.float32)
        for ox, oy in ((0, 0), (jit, 0), (-jit, 0), (0, jit), (0, -jit)):
            sx, sy = hx + ox, hy + oy
            xs0, ys0 = x0 + sx, y0 + sy
            ins = (xs0 >= 0) & (ys0 >= 0) & (xs0 + bs <= w) & (ys0 + bs <= h)
            xc, yc = np.clip(xs0, 0, w - bs), np.clip(ys0, 0, h - bs)
            sb, sbb = _box(csb, yc, xc, bs), _box(csbb, yc, xc, bs)
            # cross term: shifted product image, cumulative sums, box sums
            Bs = np.zeros_like(A)
            ya0, ya1, xa0, xa1 = max(0, -sy), min(h, h - sy), max(0, -sx), min(w, w - sx)
            Bs[ya0:ya1, xa0:xa1] = Bm[ya0 + sy : ya1 + sy, xa0 + sx : xa1 + sx]
            sab = _box(cz(A * Bs), y0, x0, bs)
            sb2 = _box(cz(Bs), y0, x0, bs)
            sbb2 = _box(cz(Bs * Bs), y0, x0, bs)
            vb = sbb2 - sb2 * sb2 / n
            cov = sab - sa * sb2 / n
            ncc = cov / np.sqrt(np.maximum(va * vb, 1e-3))
            ncc = np.where(ins & (va > 4 * n) & (vb > 4 * n), ncc, -1.0)
            up = ncc > bn
            bn, bsx, bsy = np.where(up, ncc, bn), np.where(up, sx, bsx), np.where(up, sy, bsy)
        best.append((bn, bsx, bsy))
    N = np.stack([b_[0] for b_ in best])  # nh, ny, nx
    win = N.argmax(0)
    good = N.max(0) >= ncc_min
    votes = [int(((win == i) & good).sum()) for i in range(len(hyps))]
    dom = int(np.argmax(votes))
    ok = N.max(0) > 0
    fg = (
        (win != dom) & good & (N[dom] > -0.99) & ((N.max(0) - N[dom]) >= margin)
    )  # the background hypothesis must be testable
    vx = np.where(fg, np.take_along_axis(np.stack([b_[1] for b_ in best]), win[None], 0)[0], best[dom][1]) * 2.0
    vy = np.where(fg, np.take_along_axis(np.stack([b_[2] for b_ in best]), win[None], 0)[0], best[dom][2]) * 2.0
    ok &= (N[dom] > 0) | fg
    xs = (np.arange(nx) * step + bs / 2) * 2.0
    ys = (np.arange(ny) * step + bs / 2) * 2.0
    X, Y = np.meshgrid(xs, ys)
    return (
        X.astype(np.float32),
        Y.astype(np.float32),
        vx.astype(np.float32),
        vy.astype(np.float32),
        fg,
        ok,
        1e3 * (time.perf_counter() - t),
        hyps,
        dom,
    )


def mh_split(a, b, min_cells=6, **kw):
    """mh_field -> the same dict as split() (bg, inl, ok, rx, ry, share) so clusters() applies; the grid step is 2 x step px.
    -> (sp, X, Y, vx, vy, ms)"""
    X, Y, vx, vy, fg, ok, ms, hyps, dom = mh_field(a, b, **kw)
    bx, by = hyps[dom][0] * 2.0, hyps[dom][1] * 2.0
    sp = dict(
        bg=(bx, by), inl=ok & ~fg, ok=ok, rx=vx - bx, ry=vy - by, share=float((ok & ~fg).sum() / max(1, ok.sum()))
    )
    return sp, X, Y, vx, vy, ms
