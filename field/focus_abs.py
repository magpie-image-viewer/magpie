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

Subject context (fa3). The R5 II AF box lags a flying bird by 20-55 ms in clean
flight and 60-150 ms after twigs, so the box often sits on grass or background
just behind the bird while the bird itself is sharp, or on sharp grass beside a
soft bird. When the optional detector (field/subject.py: YOLO11-seg through
onnxruntime) finds the bird near the box, measure_subject() rates the bird's own
pixels: tiles and hf_snr inside the eroded mask, outline blur of the interior's
step edges (fa_s_ob) and of the bird's boundary against the background (fa_s_bb:
band points whose edge normal follows the mask normal). classify() then applies
the user's rule "same subject, a zone some distance away in focus: pass":
fa_s_bb <= S_SHARP promotes the frame to 'likely' whatever the box shows, and a
sharp/likely box whose bird has fa_s_bb >= S_SOFT becomes 'wrongpart' unless the
box lies almost entirely on the bird (fa_s_cov >= S_COV: then the crisp box part
IS the bird). fa_s_bb beat the interior blur, its q25, the best outline cell,
the masked tile/hf logistic and the best zone on leave-one-burst-out accuracy.
Without the detector, a bird or a mask the band is the box-only band above.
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
# subject context (field/subject.py): best-zone cluster size (tiles per side), tiles it needs
ZONE, ZONE_MIN_TILES = 2, 3
HF_MASK_FILL = 0.9          # hf_snr on a mask: share of a 128 px tile that must be bird
MASK_ERODE, MASK_ERODE_REL = 8, 0.015   # bird interior: mask eroded by max(px, share of the bird's size)
OBZ_CELL, OBZ_MIN = 320, 30             # best outline cell on the bird: cell size (px), points it needs
BB_COS = 0.8                            # boundary points: |cos| between edge normal and mask normal
# subject rule (fitted on 175 rated frames, leave-one-burst-out; analysis-scripts/focus_abs/refit.py):
# bird boundary blur >= S_SOFT px demotes a sharp/likely box to 'wrongpart' unless >= S_COV of the
# box lies on the bird; <= S_SHARP px promotes any other band except 'nodata' to 'likely'
S_SOFT, S_SHARP, S_COV = 1.7, 1.5, 0.9
MODEL_V = 'fa3'      # bump when the coefficients or bands change (stored with the user's viewer ratings)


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


def hf_snr(yb, sn, mb=None):
    """log(box power in HF_BAND / white-noise power of sigma sn), over 128 px tiles;
    mb: optional bool array (yb's shape), only tiles at least HF_MASK_FILL inside it count"""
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
            if mb is not None and mb[i:i + t, j:j + t].mean() < HF_MASK_FILL:
                continue
            a = yb[i:i + t, j:j + t]
            P += float((np.abs(np.fft.fft2((a - a.mean()) * win)) ** 2)[band].mean())
            n += 1
    if n == 0:
        return float('nan')
    return float(np.log((P / n) / (sn ** 2 * (np.hanning(t) ** 2).sum() ** 2)))


def tile_values(y, box, sel=None):
    """per-tile coherent-edge steepness in the box: list of (tile x0, tile y0, value) in y's pixels;
    sel: optional bool array (y's shape), only those pixels count (e.g. the bird's mask)"""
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
            sel_ = keep[sl] & (r[sl] >= FLOOR)
            if sel is not None:
                sel_ &= sel[sl]
            v = m[sl][sel_]
            if v.size < 400:
                continue
            s = sel_ & (m[sl] >= np.quantile(v, 0.9))
            if s.sum() >= MIN_EDGE_PX:
                vals.append((tx, ty, float(np.median(m[sl][s] / r[sl][s]))))
    return vals


def tile75(y, box, tv=None):
    """75th percentile of per-tile coherent-edge steepness in the box; (value, tiles used)"""
    vals = [v for _, _, v in (tile_values(y, box) if tv is None else tv)]
    return (float(np.quantile(vals, 0.75)) if vals else float('nan')), len(vals)


def outline_points(y, box, sn):
    """per-point blur sigma of the box's major step edges (the estimator of outline_blur):
    dict of arrays ey, ex (points in y px), nx, ny (unit gradient), sb (blur sigma px),
    w (coarse gradient, the weight), k (point passes the amplitude floor and the
    step-edge ratio cap); None when the box has fewer than OB_MIN_N candidate points"""
    x0, y0, x1, y1 = box
    if not np.isfinite(sn):
        return None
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
        return None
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
    return dict(ey=ey, ex=ex, nx=nx, ny=ny, sb=sb, w=w, k=k)


def _wq(s, w, q):
    """weighted q-quantile"""
    o = np.argsort(s)
    return float(s[o][min(len(s) - 1, np.searchsorted(np.cumsum(w[o]) / w.sum(), q))])


def outline_stat(P, pick=None, q=0.5):
    """weighted q-quantile of the blur sigma over the points of outline_points (pick: optional
    bool array over the points); (value, points used)"""
    if P is None or (pick is not None and pick.sum() < OB_MIN_N):
        return float('nan'), 0
    k = P['k'] if pick is None else P['k'] & pick
    if k.sum() < 20:
        return float('nan'), int(k.sum())
    return _wq(P['sb'][k], P['w'][k], q), int(k.sum())


def outline_blur(y, box, sn, sel=None):
    """median blur sigma (px, weighted by coarse gradient) of the box's major step edges; (value, points)
    sel: optional bool array (y's shape), only edge points inside it count

    Step edge blurred by sb: peak |grad| at scale s is A / sqrt(2 pi (sb^2 + s^2)), so the
    fine/coarse peak ratio r gives sb^2 = (SC^2 - r^2 SF^2) / (r^2 - 1) and A. Points: coarse
    gradient maxima along the gradient (NMS), coarse coherence >= 0.5, the fine peak taken
    within +-3 px along the normal, white-noise bias removed in quadrature."""
    P = outline_points(y, box, sn)
    return outline_stat(P, None if (P is None or sel is None) else sel[P['ey'], P['ex']])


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


def _num(v, default=float('nan')):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v if np.isfinite(v) else default


def classify(t75, tiles, hf, iso, ob=float('nan'), obn=0, s_bb=float('nan'), s_bbn=0, s_cov=float('nan')):
    """(p_sharp, band) from the stored features: lets cached rows be rescored after a refit

    s_bb, s_bbn, s_cov: optional subject-context features (fa_s_bb, fa_s_bbn, fa_s_cov of
    measure_subject); NaN / 0 (no detector, no bird, no mask) leaves the box-only band."""
    p = p_sharp(t75, hf, iso)
    if tiles == 0 and np.isfinite(hf):
        b = 'noedge'
    else:
        b = band(p)
        if b in ('sharp', 'likely') and obn >= OB_MIN_N and ob >= OB_SOFT:
            b = 'wrongpart'
    s_bb, s_bbn, s_cov = _num(s_bb), _num(s_bbn, 0), _num(s_cov)
    if s_bbn >= OB_MIN_N and np.isfinite(s_bb):
        if b in ('sharp', 'likely') and s_bb >= S_SOFT and not s_cov >= S_COV:
            b = 'wrongpart'         # the box is crisp, the bird beside it is soft
        elif b not in ('sharp', 'likely', 'nodata') and s_bb <= S_SHARP:
            b = 'likely'            # the bird near the box is crisp: same subject, pass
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


def best_zone(y, box, tv, sn, sel=None):
    """the steepest ZONE x ZONE cluster of TILE px tiles in the box: (zone box, tile75 of its tiles,
    tiles, hf_snr); zone box None when no cluster has >= ZONE_MIN_TILES measurable tiles"""
    x0, y0 = box[0], box[1]
    g = {((ty - y0) // TILE, (tx - x0) // TILE): (tx, ty, v) for tx, ty, v in tv}
    best, key = None, -1.0
    for (i, j) in g:
        for di in range(-ZONE + 1, 1):
            for dj in range(-ZONE + 1, 1):
                cell = [g[(i + a, j + b)] for a in range(di, di + ZONE) for b in range(dj, dj + ZONE) if (i + a, j + b) in g]
                if len(cell) < ZONE_MIN_TILES:
                    continue
                v = float(np.quantile([c[2] for c in cell], 0.75))
                if v > key:
                    key, best = v, cell
    if best is None:
        return None, float('nan'), 0, float('nan')
    zb = (min(c[0] for c in best), min(c[1] for c in best),
          min(box[2], max(c[0] for c in best) + TILE), min(box[3], max(c[1] for c in best) + TILE))
    return zb, key, len(best), hf_snr(y[zb[1]:zb[3], zb[0]:zb[2]], sn, None if sel is None else sel[zb[1]:zb[3], zb[0]:zb[2]])


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return float(ix / u) if u > 0 else 0.0


SUBJECT_KEYS = ('fa_s_conf', 'fa_s_iou', 'fa_s_off', 'fa_s_cov', 'fa_s_mask', 'fa_s_tile75', 'fa_s_tiles', 'fa_s_hf',
                'fa_s_ob', 'fa_s_obn', 'fa_s_ob25', 'fa_s_obz', 'fa_s_bb', 'fa_s_bbn', 'fa_z_tile75', 'fa_z_tiles', 'fa_z_hf')


def subject_empty(ran=True):
    """features of a frame without a subject: fa_s_conf 0 when the detector ran and found no bird,
    NaN when it did not run"""
    d = {k: float('nan') for k in SUBJECT_KEYS}
    d.update(subj_box='', fa_s_conf=0.0 if ran else float('nan'), fa_s_tiles=0, fa_s_obn=0, fa_s_bbn=0, fa_z_tiles=0,
             fa_s_mask=0)
    return d


def _morph(m, k, op):
    """binary erosion (op np.minimum) or dilation (np.maximum) with a k x k square"""
    if k < 2:
        return m
    a = m.astype(np.uint8)
    return sharp._run(sharp._run(a, k, 0, op), k, 1, op).astype(bool)


def subject_mask(sub, shape, origin):
    """the subject's mask (subject.find_subject) on a crop grid: bool array of shape, crop
    origin (x, y) in full-res px; None when the subject has no mask"""
    if sub.get('mask') is None:
        return None
    from PIL import Image
    x0, y0, x1, y1 = sub['box']
    w, h = x1 - x0, y1 - y0
    if w < 2 or h < 2:
        return None
    mm = np.asarray(Image.fromarray(sub['mask'].astype(np.uint8) * 255).resize((w, h), Image.BILINEAR)) >= 128
    out = np.zeros(shape, bool)
    a0, b0 = x0 - origin[0], y0 - origin[1]
    ya, yb = max(0, b0), min(shape[0], b0 + h)
    xa, xb = max(0, a0), min(shape[1], a0 + w)
    if ya < yb and xa < xb:
        out[ya:yb, xa:xb] = mm[ya - b0:yb - b0, xa - a0:xb - a0]
    return out


def measure_subject(y, origin, sub, afbox):
    """focus features of the bird found by subject.find_subject -> dict (SUBJECT_KEYS + subj_box)

    y: grey full-res decode of a region around the subject box, origin: its top-left in
    full-res px, sub: find_subject's result (box, conf, mask), afbox: the AF box in full-res
    px. With a mask only bird pixels count: tile steepness and hf_snr inside the eroded mask
    (eye, bill, markings), outline blur of the interior's step edges (fa_s_ob) and of the
    bird's boundary against the background (fa_s_bb, points within the erosion width of the
    mask edge). Grass blades crossing the bird are thin lines, which outline_blur's ratio cap
    leaves out. Without a mask the whole subject box counts (fa_s_mask 0).
    best_zone() adds the steepest 2 x 2 tile cluster on the bird: "some part of the bird is
    crisp" when the whole-bird percentile is diluted by soft or featureless plumage."""
    y = np.asarray(y, np.float32)
    out = subject_empty()
    fb = tuple(int(v) for v in sub['box'])
    out['subj_box'] = '%d,%d,%d,%d' % fb
    out['fa_s_conf'] = float(sub['conf'])
    out['fa_s_iou'] = _iou(fb, afbox)
    s = max(afbox[2] - afbox[0], afbox[3] - afbox[1], 1)
    out['fa_s_off'] = float(np.hypot((fb[0] + fb[2] - afbox[0] - afbox[2]) / 2, (fb[1] + fb[3] - afbox[1] - afbox[3]) / 2) / s)
    ox, oy = origin
    x0, y0 = max(2, fb[0] - ox), max(2, fb[1] - oy)
    x1, y1 = min(y.shape[1] - 2, fb[2] - ox), min(y.shape[0] - 2, fb[3] - oy)
    if x1 - x0 < 32 or y1 - y0 < 32:
        return out
    b = (x0, y0, x1, y1)
    M = subject_mask(sub, y.shape, origin)
    inner = band = None
    if M is not None and M.any():
        out['fa_s_mask'] = 1
        e = int(max(MASK_ERODE, MASK_ERODE_REL * max(fb[2] - fb[0], fb[3] - fb[1])))
        inner = _morph(M, 2 * e + 1, np.minimum)
        band = _morph(M, 2 * e + 1, np.maximum) & ~inner
        # share of the AF box on the bird (AF box clipped to the crop)
        ax0, ay0 = int(max(0, afbox[0] - ox)), int(max(0, afbox[1] - oy))
        ax1, ay1 = int(min(y.shape[1], afbox[2] - ox)), int(min(y.shape[0], afbox[3] - oy))
        area = max(1.0, (afbox[2] - afbox[0]) * (afbox[3] - afbox[1]))
        out['fa_s_cov'] = float(M[ay0:ay1, ax0:ax1].sum() / area) if ax1 > ax0 and ay1 > ay0 else 0.0
    tv = tile_values(y, b, inner)
    out['fa_s_tile75'], out['fa_s_tiles'] = tile75(y, b, tv)
    sn = noise_sigma(y)
    out['fa_s_hf'] = hf_snr(y[y0:y1, x0:x1], sn, None if inner is None else inner[y0:y1, x0:x1])
    P = outline_points(y, b, sn)
    if P is not None:
        pin = None if inner is None else inner[P['ey'], P['ex']]
        out['fa_s_ob'], out['fa_s_obn'] = outline_stat(P, pin)
        out['fa_s_ob25'] = outline_stat(P, pin, 0.25)[0]
        # best cell: the lowest median blur over OBZ_CELL px cells with >= OBZ_MIN points
        k = P['k'] if pin is None else P['k'] & pin
        if k.sum() >= OBZ_MIN:
            cell = (P['ey'][k] // OBZ_CELL) * 100000 + P['ex'][k] // OBZ_CELL
            sb, w = P['sb'][k], P['w'][k]
            v = [_wq(sb[cell == c], w[cell == c], 0.5) for c in np.unique(cell) if (cell == c).sum() >= OBZ_MIN]
            out['fa_s_obz'] = float(min(v)) if v else float('nan')
        if band is not None:
            # bird-background boundary: points in the band whose edge normal follows the mask normal
            q = 4
            Mq = M[::q, ::q].astype(np.float32)
            gx, gy = _grads(_gblur(Mq, max(1.0, e / q / 2)))
            iy, ix = np.clip(P['ey'] // q, 0, Mq.shape[0] - 1), np.clip(P['ex'] // q, 0, Mq.shape[1] - 1)
            mx, my = gx[iy, ix], gy[iy, ix]
            mn = np.hypot(mx, my)
            cos = np.abs(P['nx'] * mx + P['ny'] * my) / (mn + 1e-9)
            pb = band[P['ey'], P['ex']] & (mn > 1e-3) & (cos >= BB_COS)
            out['fa_s_bb'], out['fa_s_bbn'] = outline_stat(P, pb)
    _, out['fa_z_tile75'], out['fa_z_tiles'], out['fa_z_hf'] = best_zone(y, b, tv, sn, inner)
    return out
