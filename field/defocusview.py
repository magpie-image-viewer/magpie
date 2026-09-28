# SPDX-License-Identifier: GPL-3.0-or-later
"""Defocus View (proposed): the viewer's "Defocus map" layer. The Defocus Map (field/defocus.py) of the AF box
plus a margin (or, with a subject selected in the burst, of the selected subject's box plus a small margin), as a colour image of the blur sigma per cell (cells without evidence stay clear) and the sigma
grid for the page's readout, which converts sigma to a distance from the focus plane with the thin lens
(defocus.to_mm) when the Lens Floor (field/lensfloor.py) has a floor for the frame's setting. Display only:
nothing here feeds a band or a row.
"""
import io, math

import numpy as np

MARGIN = 0.5            # the region: the AF box + this x its long side on every side
MARGIN_SUBJECT = 0.05   # the same around a selected subject's box, which the library view shows with little margin
MAX_PX = 6.0e6          # larger AF-box regions are decoded at DCT scale 2 (sigma scaled back to full-size px). A
                        # selected subject's region is always decoded at full size: on a 45 MP frame the median
                        # sigma read 2.78 px at full size, 3.08 px at scale 2 and 4.56 px at scale 4 (2.2 s vs 0.3 s)
LO, HI = 0.5, 16.0      # colour scale: log sigma from LO (sharp, blue) to HI px (blurred, red)
ALPHA = 200
# colour stops (blue, cyan, green, yellow, red) along log sigma
_STOPS = np.array([[0.0, 40, 70, 220], [0.25, 0, 190, 230], [0.5, 40, 200, 60], [0.75, 250, 220, 30],
                   [1.0, 230, 40, 30]], np.float64)


def _lut():
    t = np.linspace(0.0, 1.0, 256)
    return np.stack([np.interp(t, _STOPS[:, 0], _STOPS[:, c]) for c in (1, 2, 3)], 1).round().astype(np.uint8)


LUT = _lut()


def region(box, W, H, margin=MARGIN):
    x0, y0, x1, y1 = box
    m = margin * max(x1 - x0, y1 - y0)
    return (int(max(0, math.floor(x0 - m))), int(max(0, math.floor(y0 - m))),
            int(min(W, math.ceil(x1 + m))), int(min(H, math.ceil(y1 + m))))


def colour_png(sig):
    """RGBA PNG (one px per cell) of sigma (NaN: clear)"""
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
    """the layer of one frame: dict(rect, step, sc, gw, gh, sigma (bytes: row-major little-endian uint16 in 0.01 px,
    0 where there is no evidence), png (bytes), box_p50, cells, ms) or dict(error) when it cannot be made. box: the AF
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
    if sc != 1:
        sig = sig * np.float32(sc)
    step = defocus.STEP * sc                        # cell size in full-size px
    gh, gw = sig.shape
    x0, y0, x1, y1 = box
    inner = sig[max(0, int((y0 - R[1]) // step)):max(0, int((y1 - R[1]) // step)),
                max(0, int((x0 - R[0]) // step)):max(0, int((x1 - R[0]) // step))]
    inner = inner[np.isfinite(inner) & (inner > 0)]
    ok = np.isfinite(sig) & (sig > 0)
    q = np.zeros(sig.shape, '<u2')                  # sigma in 0.01 px, 0 = no evidence
    q[ok] = np.clip(np.round(sig[ok] * 100.0), 1, 65535).astype('<u2')
    return dict(rect=[R[0], R[1], R[0] + gw * step, R[1] + gh * step], step=step, sc=sc, gw=gw, gh=gh, sigma=q.tobytes(),
                png=colour_png(sig), box_p50=round(float(np.median(inner)), 3) if inner.size else None,
                cells=int(inner.size), noise=round(float(info['noise_sigma']), 3), lo=LO, hi=HI,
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
    if s <= f:
        return None, 'focus distance not beyond the focal length'
    if not (pitch_um and pitch_um > 0):
        return None, 'no pixel pitch'
    return dict(f_mm=f, n=n, s_mm=s, pitch_mm=pitch_um / 1000.0, floor_px=floor_px, fd_src=src), None
