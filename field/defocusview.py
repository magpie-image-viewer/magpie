# SPDX-License-Identifier: GPL-3.0-or-later
"""Defocus View (proposed): the viewer's "Defocus map" layer. The Defocus Map (field/defocus.py) of the AF box
plus a margin (or, with a subject selected in the burst, of the selected subject's box plus a small margin), gated
cell by cell (verify) and then grouped into coarse blocks (block_map: the median sigma of the cells that kept one,
blocks with too little evidence stay clear), as a colour image of the blur sigma per block and the sigma
grid for the page's readout, which converts sigma to a distance from the focus plane with the thin lens
(defocus.to_mm) when the Lens Floor (field/lensfloor.py) has a floor for the frame's setting. Display only:
nothing here feeds a band or a row.
"""
import io, math, warnings

import numpy as np

MARGIN = 0.5            # the region: the AF box + this x its long side on every side
MARGIN_SUBJECT = 0.05   # the same around a selected subject's box, which the library view shows with little margin
MAX_PX = 6.0e6          # larger AF-box regions are decoded at DCT scale 2 (sigma scaled back to full-size px). A
                        # selected subject's region is always decoded at full size: on a 45 MP frame the median
                        # sigma read 2.78 px at full size, 3.08 px at scale 2 and 4.56 px at scale 4 (2.2 s vs 0.3 s)
RANGE_PX = 28.0         # the Defocus Map measures blur up to about 31 px (its coarsest level; a step edge blurred with sigma 30 reads
                        # 30.5, one blurred with 35 reads nothing), and cells near the limit read at it whatever the true blur. From
                        # here up a cell is "beyond range": its mm is a lower bound, not a distance. (Measured on synthetic edges
                        # with the library's default parameters; R52_9205 has 595 cells at 28-31 px in its AF box)
BLOCKS_ACROSS = 16      # the block size aims at this many blocks across the region's long side ...
BLOCK_MIN_PX, BLOCK_MAX_PX = 16, 48    # ... within these full-size px (a 192 px AF box + margin: 24 px blocks, 16 across; a full-frame
                        # box: 48 px). Measured on R52_9205/9265/9217/9247/9259: the block-to-block spread of the median does not fall with block size
                        # (about 0.2 in ln sigma from 16 to 48 px), but a block under 24 px holds few cells and over 32 px hides the eye-sized detail
BLOCK_MIN_CELLS = 3     # a block needs this many gated cells ...
BLOCK_MIN_FRAC = 0.10   # ... and this fraction of its cells (whichever is more), else it has no evidence
LO, HI = 0.5, 16.0      # colour scale: log sigma from LO (sharp, blue) to HI px (blurred, red)
ALPHA = 200
# colour stops (blue, cyan, green, yellow, red) along log sigma
_STOPS = np.array([[0.0, 40, 70, 220], [0.25, 0, 190, 230], [0.5, 40, 200, 60], [0.75, 250, 220, 30],
                   [1.0, 230, 40, 30]], np.float64)


def _lut():
    t = np.linspace(0.0, 1.0, 256)
    return np.stack([np.interp(t, _STOPS[:, 0], _STOPS[:, c]) for c in (1, 2, 3)], 1).round().astype(np.uint8)


LUT = _lut()


GATE_RATIO = 1.35        # a cell keeps its sigma only when the blur measured again inside a window sized to that sigma agrees within this factor
GATE_SNR2 = 10.0        # ... and that window holds an edge: its steepest gradient^2 exceeds this x the measured noise (the library's own gate: 1 + gsnr^2)
_SMOOTH2 = 1.0833       # variance the library's sigma-1 smoothing adds to a blur measured on the smoothed image (its constant)
_SQ2PI = math.sqrt(2.0 * math.pi)


def _smooth(a):
    k = np.array([1, 4, 6, 4, 1], np.float32) / 16.0        # close to a sigma-1 Gaussian
    p = np.pad(a, 2, mode='edge')
    a = sum(k[i] * p[:, i:i + a.shape[1]] for i in range(5))
    p = np.pad(a, ((2, 2), (0, 0)), mode='edge')
    return sum(k[i] * p[i:i + a.shape[0]] for i in range(5))


def _levels(g, n):
    """box-averaged pyramid of the grey image, n levels (each half the size of the one before)"""
    out = [g.astype(np.float32)]
    for _ in range(n - 1):
        a = out[-1]
        h, w = (a.shape[0] // 2) * 2, (a.shape[1] // 2) * 2
        out.append(a[:h:2, :w:2] * .25 + a[1:h:2, :w:2] * .25 + a[:h:2, 1:w:2] * .25 + a[1:h:2, 1:w:2] * .25)
    return out


def verify(g, sig, step):
    """per-cell evidence gate. g: grey image of the region (float or uint8, region px); sig: the Defocus Map's sigma grid
    (full-size px per cell, NaN: no evidence, one cell every step region px, cell (i, j) at the centre of its step x step
    square). A cell keeps its sigma only when the blur, measured again in a window around the cell sized to that sigma
    (three sigma each side) on the pyramid level nearest to it, agrees within GATE_RATIO and the window holds an edge above the noise
    of that level (measured from the image: the lower quartile of the squared gradient). The library takes the estimate of the strongest gradient within
    6 level px, which at the coarse levels is a long way off: dark, faint shading next to a real edge then read as
    heavily defocused. Cells that fail become NaN (no evidence). Returns (sigma grid, cells kept, cells checked)."""
    ok = np.isfinite(sig) & (sig > 0)
    ii, jj = np.nonzero(ok)
    if not ii.size:
        return sig, 0, 0
    s = sig[ii, jj].astype(np.float64)
    lev = np.clip(np.round(np.log2(np.maximum(s, 1.0))), 0, 4).astype(int)
    pyr = _levels(np.asarray(g, np.float32), 5)
    keep = np.zeros(ii.size, bool)
    for l in range(5):
        sel = np.nonzero(lev == l)[0]
        if not sel.size:
            continue
        a = _smooth(pyr[l])
        gy, gx = np.gradient(a)
        g2 = gx * gx + gy * gy
        if min(a.shape) < 8:
            continue
        gn2 = float(np.percentile(g2, 25)) / math.log(4.0 / 3.0)         # exponential tail: p25 = mean * ln(4/3)
        sl = s[sel] / (1 << l)                                           # sigma in level px
        sc2 = sl * sl + _SMOOTH2
        w = np.ceil(3.0 * np.maximum(sl, 1.0)).astype(int) + 1
        cy = ((ii[sel] + 0.5) * step) / (1 << l)
        cx = ((jj[sel] + 0.5) * step) / (1 << l)
        for wv in np.unique(w):
            m = w == wv
            ys = np.clip(np.floor(cy[m]).astype(int)[:, None] + np.arange(-wv, wv + 1)[None], 0, a.shape[0] - 1)
            xs = np.clip(np.floor(cx[m]).astype(int)[:, None] + np.arange(-wv, wv + 1)[None], 0, a.shape[1] - 1)
            pa = a[ys[:, :, None], xs[:, None, :]]
            pg = g2[ys[:, :, None], xs[:, None, :]]
            A = pa.max((1, 2)) - pa.min((1, 2))
            G = np.sqrt(pg.max((1, 2)))
            edge = (pg.max((1, 2)) > GATE_SNR2 * gn2) & (G > 0)
            sm = np.where(edge, A / (_SQ2PI * np.maximum(G, 1e-9)), 0.0)  # blur on the smoothed image, level px
            r = (sm * sm) / sc2[m]
            keep[sel[np.nonzero(m)[0]]] = edge & (r < GATE_RATIO ** 2) & (r > 1.0 / GATE_RATIO ** 2)
    out = np.full(sig.shape, np.nan, sig.dtype)
    out[ii[keep], jj[keep]] = sig[ii[keep], jj[keep]]
    return out, int(keep.sum()), int(ii.size)


def block_size(region_long, step):
    """cells per block side for a region whose long side is region_long full-size px, cells of step px"""
    px = min(BLOCK_MAX_PX, max(BLOCK_MIN_PX, region_long / BLOCKS_ACROSS))
    return max(2, int(round(px / step)))


def block_map(sig, b):
    """group the gated cells of sig (NaN: no evidence) into blocks of b x b cells and take the median sigma of the cells
    that kept one; a block with fewer than max(BLOCK_MIN_CELLS, BLOCK_MIN_FRAC x b^2) such cells is NaN. The median, not a
    low percentile: a low percentile (p25) drags a defocused frame's blocks toward sharp (R52_9217: block median in the AF box
    3.8 px at 24 px blocks, p25 1.6 px, the sharp R52_9265 1.5 / 1.0) and reads below the lens floor on a quarter of the blocks;
    the median keeps the cell scale. Returns a float32 grid of ceil(gh/b) x ceil(gw/b) blocks."""
    gh, gw = sig.shape
    bh, bw = -(-gh // b), -(-gw // b)
    p = np.full((bh * b, bw * b), np.nan, np.float32)
    p[:gh, :gw] = sig
    t = p.reshape(bh, b, bw, b).transpose(0, 2, 1, 3).reshape(bh, bw, b * b)
    cnt = np.isfinite(t).sum(2)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        v = np.nanmedian(t, axis=2).astype(np.float32)
    v[cnt < max(BLOCK_MIN_CELLS, BLOCK_MIN_FRAC * b * b)] = np.nan
    return v


def region(box, W, H, margin=MARGIN):
    x0, y0, x1, y1 = box
    m = margin * max(x1 - x0, y1 - y0)
    return (int(max(0, math.floor(x0 - m))), int(max(0, math.floor(y0 - m))),
            int(min(W, math.ceil(x1 + m))), int(min(H, math.ceil(y1 + m))))


def colour_png(sig):
    """RGBA PNG (one px per block) of sigma (NaN: clear)"""
    from PIL import Image
    ok = np.isfinite(sig) & (sig > 0)
    t = np.zeros(sig.shape, np.float64)
    t[ok] = (np.log(np.clip(sig[ok], LO, HI)) - math.log(LO)) / (math.log(HI) - math.log(LO))
    rgba = np.zeros(sig.shape + (4,), np.uint8)
    rgba[..., :3] = LUT[np.round(t * 255).astype(np.int32)]
    rgba[..., 3] = np.where(ok, ALPHA, 0)
    b = io.BytesIO()
    Image.fromarray(rgba, 'RGBA').save(b, 'PNG', optimize=False, compress_level=6)
    return b.getvalue()


def compute(jpg, box, margin=MARGIN, max_px=MAX_PX):
    """the layer of one frame: dict(rect, step (block size, full-size px), sc, gw, gh, sigma (bytes: row-major little-endian uint16 in 0.01 px,
    0 where there is no evidence), png (bytes), box_p50 (median of the blocks centred in the box), cells (of those, the blocks
    with evidence), blocks, cell_px (the Defocus Map's cell), dropped (cells the gate removed), ms) or dict(error) when it cannot be made. box: the AF
    box (or the selected subject's box) in image px; margin: the region around it, in units of its long side; max_px:
    larger regions are decoded at scale 2 (None: always at full size)"""
    import time
    from field import defocus, tjdec
    if not defocus.available():
        return dict(error=f'Defocus Map unavailable: {defocus.library_status()}')
    t0 = time.perf_counter()
    W, H, _ = tjdec.header(jpg)
    R = region(box, W, H, margin)
    if R[2] - R[0] < 32 or R[3] - R[1] < 32:
        return dict(error='box too small or outside the image')
    sc = 1 if max_px is None or (R[2] - R[0]) * (R[3] - R[1]) <= max_px else 2
    g = tjdec.decode_gray(jpg, tuple(v // sc for v in R) if sc > 1 else R, sc)
    r = defocus.defocus_map(g)
    if r is None:
        return dict(error='region too small for the Defocus Map')
    sig, info = r
    sig, kept, checked = verify(g, sig, defocus.STEP)   # cells without a real edge of that blur around them: no evidence
    if sc != 1:
        sig = sig * np.float32(sc)
    b = block_size(max(R[2] - R[0], R[3] - R[1]), defocus.STEP * sc)
    sig = block_map(sig, b)                         # coarse blocks: the median of the gated cells in each
    step = defocus.STEP * sc * b                    # block size in full-size px
    gh, gw = sig.shape
    x0, y0, x1, y1 = box
    ci = R[1] + (np.arange(gh) + 0.5) * step        # block centres in image px
    cj = R[0] + (np.arange(gw) + 0.5) * step
    sel = ((ci >= y0) & (ci <= y1))[:, None] & ((cj >= x0) & (cj <= x1))[None, :]
    inner = sig[sel]
    blocks = int(sel.sum())
    inner = inner[np.isfinite(inner) & (inner > 0)]
    ok = np.isfinite(sig) & (sig > 0)
    q = np.zeros(sig.shape, '<u2')                  # sigma in 0.01 px, 0 = no evidence
    q[ok] = np.clip(np.round(sig[ok] * 100.0), 1, 65535).astype('<u2')
    return dict(rect=[R[0], R[1], R[0] + gw * step, R[1] + gh * step], step=step, sc=sc, gw=gw, gh=gh, sigma=q.tobytes(),
                png=colour_png(sig), box_p50=round(float(np.median(inner)), 3) if inner.size else None,
                cells=int(inner.size), blocks=blocks, cell_px=defocus.STEP * sc, dropped=checked - kept, noise=round(float(info['noise_sigma']), 3), lo=LO, hi=HI,
                ms=round(1e3 * (time.perf_counter() - t0), 1))


def mm_params(fr, floor_px, pitch_um):
    """the thin-lens inputs of the page's mm readout (defocus.to_mm): dict(f_mm, n, s_mm, pitch_mm, floor_px, fd_src)
    or (None, why not)"""
    f = float(fr.get('fl') or math.nan) if fr.get('fl') is not None else math.nan
    n = float(fr.get('fnum') or math.nan) if fr.get('fnum') is not None else math.nan
    s, src = math.nan, ''
    for k in ('fd_img', 'fd_mm'):
        try:
            v = float(fr.get(k))
        except (TypeError, ValueError):
            continue
        if math.isfinite(v) and v > 0:
            s, src = v, k
            break
    if not (math.isfinite(f) and f > 0):
        return None, 'no focal length in the file'
    if not (math.isfinite(n) and n > 0):
        return None, 'no f-number in the file'
    if not math.isfinite(s):
        return None, 'no focus distance in the file'
    from . import optics
    mo = optics.magnification(dict(fr, fd_img=math.nan if src == 'fd_mm' else fr.get('fd_img')))
    if not math.isfinite(mo['m']):
        return None, 'focus distance too close to the focal length for the thin lens'
    if not (pitch_um and pitch_um > 0):
        return None, 'no pixel pitch'
    # the thin lens sits at the object distance that belongs to the magnification (the focus-distance tag is
    # measured from the focal plane); f is the effective focal length (shorter than nominal for a macro lens)
    return dict(f_mm=mo['f_eff'], n=n, s_mm=mo['s_obj'], pitch_mm=pitch_um / 1000.0, floor_px=floor_px, fd_src=src,
                mag=mo['m'], mag_src=mo['src']), None
