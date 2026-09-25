"""Absolute, noise-robust focus rating of the bird in the AF box (no burst reference).

Built on the user's own blind ratings of park1 frames (anchor rounds 1 and 2,
park1-work/anchor/): round 2 asked "is the bird inside the AF box in focus, any
part counts"; round 1 asked about the head. The old burst-relative es_rel failed
(a burst with nothing sharp still has a "100 %" frame), and the plain box es lost
power above ISO 3200. Two features survived cross-validation:

  tile75   edge steepness (|grad| / local range, as sharp.py) per 160 px tile of
           the box, at pixels whose gradient direction agrees with their
           neighbourhood (structure-tensor coherence >= 0.7: sensor noise has
           none) and local range >= 40; the 75th percentile over the tiles with
           >= 40 edge pixels. "Some part of the bird is crisp" without letting
           one lucky twig decide.
  hf_snr   log of the box's spectral power at 0.16-0.30 cycles/px over the
           white-noise power expected from the noise sigma (flattest blocks):
           fine detail that stands above the grain.

p_sharp = logistic(B0 + B_TILE * tile75 + B_HF * hf_snr + B_ISO * log2(ISO/1600)),
fitted on 250 rated frames (park1-work/anchor/fit_focus_abs.py). The ISO term
only recalibrates: grain lowers hf_snr even on sharp frames, so without it high-ISO
sharp frames sank into the middle bands (ranking is unchanged). Out-of-fold AUC
(sharp vs slight/soft/motion): 0.81 overall, 0.82 above ISO 3200 (plain es 0.74 /
0.72); round 2 alone above ISO 3200 0.91 (plain es 0.80).

Rating bands: sharp / likely / unsure / soft; 'noedge' when no tile of the box
has enough crisp coherent edges (nothing in the box is sharp enough to measure:
usually defocus, sometimes featureless plumage; R52_6464-6467, a soft ISO 12800
head burst, land here); 'nodata' when the box is too small or the noise cannot be
estimated. Motion blur is not separated.

'wrongpart' (missed focus target): tile75 is decided by the crispest edges, so a
sharp grass blade or leaf in front of or behind a soft bird can push a frame into
sharp/likely (R52_6469: one crisp blade across a very soft head). outline_blur()
measures the blur of the box's MAJOR step edges (bird outline, markings) with a
fine/coarse gradient-ratio estimator: edge amplitude >= max(50, 8 sn) grey levels,
so correlated high-ISO noise cannot fake sharpness, and fine/coarse ratios above
what any step edge can give (thin lines, fine texture) are left out. A sharp or
likely frame whose major edges have a median blur sigma >= OB_SOFT px (from >= OB_MIN_N
edge points) becomes 'wrongpart'. On the 189 rated frames with p >= 0.5 this fired
on 5, all rated not sharp (4 soft, 1 motion); it also catches R52_6469, while
R52_6473-6479 read ~1.4 px (park1-work/cover/outline.py).
"""
import numpy as np
from . import sharp

TILE, COH, FLOOR, MIN_EDGE_PX = 160, 0.7, 40, 40
HF_BAND = (0.16, 0.30)
# fitted by park1-work/anchor/fit_focus_abs.py (raw feature scale)
B0, B_TILE, B_HF, B_ISO = -6.2068, 19.9578, 0.6478, 0.2835
# out-of-fold share of frames the user rated sharp: >= 0.8: 89 % (85-96 % in every
# ISO band); 0.5-0.8: 68 %; 0.2-0.5: 40 %; < 0.2: 4 % (250 rated frames, both rounds)
BANDS = ((0.80, 'sharp'), (0.50, 'likely'), (0.20, 'unsure'), (0.0, 'soft'))
# major-edge blur: scales, amplitude floor, step-edge ratio cap, wrongpart threshold
OB_SF, OB_SC, OB_AMIN, OB_RSTEP = 2.0, 4.0, 50.0, 2.1
OB_SOFT, OB_MIN_N = 3.0, 50
MODEL_V = 'fa2'      # bump when the coefficients or bands change (stored with the user's viewer ratings)


def _gblur(a, s):
    r = max(1, int(np.ceil(3 * s)))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / s) ** 2)
    k /= k.sum()
    p = np.pad(a, r, mode='edge')
    t = sum(k[i] * p[:, i:i + a.shape[1]] for i in range(2 * r + 1))
    return sum(k[i] * t[i:i + a.shape[0]] for i in range(2 * r + 1))


def _grads(y):
    gx = np.zeros_like(y); gy = np.zeros_like(y)
    gx[:, 1:-1] = 0.5 * (y[:, 2:] - y[:, :-2])
    gy[1:-1, :] = 0.5 * (y[2:, :] - y[:-2, :])
    return gx, gy


def noise_sigma(y):
    """noise sigma from the sigma-1 high-pass residual in the flattest quarter of 16 px blocks"""
    h = y - _gblur(y, 1.0)
    H, W = (y.shape[0] // 16) * 16, (y.shape[1] // 16) * 16
    if H < 32 or W < 32:
        return float('nan')
    rb = sharp.local_range(y)[:H, :W].reshape(H // 16, 16, W // 16, 16).mean((1, 3))
    hb = h[:H, :W].reshape(H // 16, 16, W // 16, 16).std((1, 3))
    q = rb <= np.quantile(rb, 0.25)
    s = float(np.median(hb[q]) / 0.62)          # the residual keeps ~62 % of white-noise sigma
    return s if s > 0 else float('nan')


def hf_snr(yb, sn):
    """log(box power in HF_BAND / white-noise power of sigma sn), over 128 px tiles"""
    t = 128
    H, W = yb.shape
    if H < t or W < t or not np.isfinite(sn):
        return float('nan')
    win = np.outer(np.hanning(t), np.hanning(t))
    f = np.fft.fftfreq(t)
    rad = np.hypot(f[:, None], f[None, :])
    band = (rad >= HF_BAND[0]) & (rad < HF_BAND[1])
    P, n = 0.0, 0
    for i in range(0, H - t + 1, t):
        for j in range(0, W - t + 1, t):
            a = yb[i:i + t, j:j + t]
            P += float((np.abs(np.fft.fft2((a - a.mean()) * win)) ** 2)[band].mean())
            n += 1
    return float(np.log((P / n) / (sn ** 2 * (np.hanning(t) ** 2).sum() ** 2)))


def tile75(y, box):
    """75th percentile of per-tile coherent-edge steepness in the box; (value, tiles used)"""
    x0, y0, x1, y1 = box
    gx, gy = _grads(y)
    m = np.hypot(gx, gy)
    jxx, jyy, jxy = _gblur(gx * gx, 1.5), _gblur(gy * gy, 1.5), _gblur(gx * gy, 1.5)
    keep = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2) / (jxx + jyy + 1e-6) >= COH
    r = sharp.local_range(y)
    vals = []
    for ty in range(y0, max(y0 + 1, y1 - TILE // 2), TILE):
        for tx in range(x0, max(x0 + 1, x1 - TILE // 2), TILE):
            sl = (slice(ty, min(ty + TILE, y1)), slice(tx, min(tx + TILE, x1)))
            sel = keep[sl] & (r[sl] >= FLOOR)
            v = m[sl][sel]
            if v.size < 400:
                continue
            s = sel & (m[sl] >= np.quantile(v, 0.9))
            if s.sum() >= MIN_EDGE_PX:
                vals.append(float(np.median(m[sl][s] / r[sl][s])))
    return (float(np.quantile(vals, 0.75)) if vals else float('nan')), len(vals)


def outline_blur(y, box, sn):
    """median blur sigma (px, weighted by coarse gradient) of the box's major step edges; (value, points)

    Step edge blurred by sb: peak |grad| at scale s is A / sqrt(2 pi (sb^2 + s^2)), so the
    fine/coarse peak ratio r gives sb^2 = (SC^2 - r^2 SF^2) / (r^2 - 1) and A. Points: coarse
    gradient maxima along the gradient (NMS), coarse coherence >= 0.5, the fine peak taken
    within +-3 px along the normal, white-noise bias removed in quadrature."""
    x0, y0, x1, y1 = box
    if not np.isfinite(sn):
        return float('nan'), 0
    fx, fy = _grads(_gblur(y, OB_SF)); cx, cy = _grads(_gblur(y, OB_SC))
    gf, gc = np.hypot(fx, fy), np.hypot(cx, cy)
    jxx, jyy, jxy = _gblur(cx * cx, 3), _gblur(cy * cy, 3), _gblur(cx * cy, 3)
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2) / (jxx + jyy + 1e-9)
    ang = (np.round(np.arctan2(cy, cx) / (np.pi / 4)) % 4).astype(int)
    H, W = y.shape
    p = np.pad(gc, 1, mode='edge')
    nms = np.zeros_like(gc, bool)
    for a, (dy, dx) in enumerate(((0, 1), (1, 1), (1, 0), (1, -1))):
        nms |= (ang == a) & (gc >= p[1 + dy:1 + dy + H, 1 + dx:1 + dx + W]) & (gc >= p[1 - dy:1 - dy + H, 1 - dx:1 - dx + W])
    e = np.zeros_like(nms); e[y0:y1, x0:x1] = True
    e &= nms & (coh >= 0.5)
    ey, ex = np.nonzero(e)
    if ey.size < OB_MIN_N:
        return float('nan'), 0
    nx, ny = cx[e] / (gc[e] + 1e-9), cy[e] / (gc[e] + 1e-9)
    gfm = gf[e]
    for t in (-3, -2, -1, 1, 2, 3):
        gfm = np.maximum(gfm, gf[np.clip(np.round(ey + t * ny).astype(int), 0, H - 1),
                                 np.clip(np.round(ex + t * nx).astype(int), 0, W - 1)])
    gfc = np.sqrt(np.maximum(gfm ** 2 - 2 * sn ** 2 / (4 * np.pi * OB_SF ** 4), 0))
    w = gc[e]
    r = np.clip(gfc / (w + 1e-9), 1.0005, None)
    sb = np.sqrt(np.clip((OB_SC ** 2 - r ** 2 * OB_SF ** 2) / (r ** 2 - 1), 0.25, 100))
    k = (w * np.sqrt(2 * np.pi * (sb ** 2 + OB_SC ** 2)) >= max(OB_AMIN, 8 * sn)) & (r <= OB_RSTEP)
    if k.sum() < 20:
        return float('nan'), int(k.sum())
    s, ww = sb[k], w[k]
    o = np.argsort(s)
    return float(s[o][np.searchsorted(np.cumsum(ww[o]) / ww.sum(), 0.5)]), int(k.sum())


def p_sharp(t75, hf, iso):
    if not (np.isfinite(t75) and np.isfinite(hf) and iso and iso > 0):
        return float('nan')
    return float(1 / (1 + np.exp(-(B0 + B_TILE * t75 + B_HF * hf + B_ISO * np.log2(iso / 1600)))))


def band(p):
    if not np.isfinite(p):
        return 'nodata'
    for lo, name in BANDS:
        if p >= lo:
            return name
    return 'soft'


def classify(t75, tiles, hf, iso, ob=float('nan'), obn=0):
    """(p_sharp, band) from the stored features: lets cached rows be rescored after a refit"""
    p = p_sharp(t75, hf, iso)
    if tiles == 0 and np.isfinite(hf):
        return p, 'noedge'
    b = band(p)
    if b in ('sharp', 'likely') and obn >= OB_MIN_N and ob >= OB_SOFT:
        b = 'wrongpart'
    return p, b


def measure(y, box, iso):
    """y: grey decode region (sharp.region), box in its pixels, iso: the frame's ISO -> dict
    fa_tile75, fa_tiles, fa_sn, fa_hf, fa_ob, fa_obn, fa_p, fa_band"""
    y = np.asarray(y, np.float32)
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0, x1, y1 = max(2, x0), max(2, y0), min(y.shape[1] - 2, x1), min(y.shape[0] - 2, y1)
    out = dict(fa_tile75=float('nan'), fa_tiles=0, fa_sn=float('nan'), fa_hf=float('nan'),
               fa_ob=float('nan'), fa_obn=0, fa_p=float('nan'), fa_band='nodata')
    if x1 - x0 < 32 or y1 - y0 < 32:
        return out
    out['fa_tile75'], out['fa_tiles'] = tile75(y, (x0, y0, x1, y1))
    out['fa_sn'] = noise_sigma(y)
    out['fa_hf'] = hf_snr(y[y0:y1, x0:x1], out['fa_sn'])
    out['fa_ob'], out['fa_obn'] = outline_blur(y, (x0, y0, x1, y1), out['fa_sn'])
    out['fa_p'], out['fa_band'] = classify(out['fa_tile75'], out['fa_tiles'], out['fa_hf'], iso,
                                           out['fa_ob'], out['fa_obn'])
    return out
