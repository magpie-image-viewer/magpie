# SPDX-License-Identifier: GPL-3.0-or-later
"""Rating scale v2: blur-size grades, reference swatches and the focus miss each grade means.

The user's feedback ratings grade a frame by the size of its defocus blur at 100 % view, as the
diameter of the blur disc in image pixels:

    Sharp      <= 1.5 px
    Slight     1.5 - 3 px
    Soft       3 - 6 px
    Very soft  > 6 px

LIMITS_PX holds the three limits; it is the only place in the code that defines them. config.json
of the viewer may override them with "blur_limits": [a, b, c] (a < b < c, px) for tuning, without a
code change. REP_RULE gives the blur each swatch shows: the midpoint of the grade, and for Very soft
its lower limit.

This module has no viewer state. It provides:

  * optics: pixel pitch of the JPEG (from EXIF FocalPlaneXResolution, else the sensor width of the
    body, else 36 mm), the diffraction floor (Airy disc diameter 2.44 * 0.55 um * N / pitch) and the
    focus miss that gives each grade limit, from the thin-lens blur circle
        c = f^2 |delta| / (N (s - f) (s + delta))
    for an object at s + delta when the lens is focused at s;
  * swatches: a reference image (a crop at 100 % from a sharp frame of the shoot, or a procedural
    pattern) blurred with an anti-aliased disc kernel of each grade's size, by FFT in linear light;
  * patterns: Siemens star, small print, line pairs / fine checker, natural texture (no image files).

numpy and Pillow only (no scipy), so it runs on Windows and Linux alike.
"""
import io, math, struct

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---- the scale ----
SCALE_V = 'v2'
LIMITS_PX = (1.5, 3.0, 6.0)      # upper limits of Sharp, Slight, Soft: blur disc diameter in px at 100 %
GRADES = (('sharp', 'Sharp'), ('slight', 'Slight'), ('soft', 'Soft'), ('verysoft', 'Very soft'))
CATEGORIES = (('motion', 'Motion'), ('wrongpart', 'Wrong part in focus'), ('nosubject', 'No subject'))
LABELS = tuple(k for k, _ in GRADES + CATEGORIES)
LAMBDA_UM = 0.55                 # wavelength for the diffraction floor (green)
SENSOR_MM = {                    # sensor width by EXIF Model, when the file has no FocalPlaneXResolution
    'Canon EOS R5m2': 36.0, 'Canon EOS R5': 36.0, 'Canon EOS R6m2': 35.9, 'Canon EOS R6': 35.9,
    'Canon EOS R3': 36.0, 'Canon EOS R1': 36.0, 'Canon EOS R8': 35.9, 'Canon EOS RP': 35.9,
    'Canon EOS R': 36.0, 'Canon EOS R7': 22.3, 'Canon EOS R10': 22.3, 'Canon EOS R50': 22.3,
    'Canon EOS R100': 22.3,
}
SENSOR_DEFAULT_MM = 36.0
PAD = 16                         # margin around a swatch for the blur (covers discs up to about 28 px)
PATTERNS = (('star', 'Siemens star'), ('text', 'Small print'), ('lines', 'Line pairs / fine checker'),
            ('texture', 'Natural texture'))
PATTERN_NAMES = dict(PATTERNS)

# ---- combined ratings ----
# A scale v2 rating is one optional blur grade plus any set of situation tags (the CATEGORIES). What the grade
# measures depends on the tags:
#   no tag     the sharpness of the intended subject (the AF box);
#   motion     the size of the motion blur, on the same disc scale;
#   wrongpart  the sharpness of the part that IS in focus (optionally marked with a focus point);
#   nosubject  the sharpness of whatever is in focus (optionally marked with a focus point).
# The ratings CSV keeps the single `rating` column for older readers. It holds the rating's answer to the focus
# question, so a reader that knows only `rating` never counts a tagged frame as in focus: the first tag present in
# the order nosubject, wrongpart, motion, else the grade. Rows written before combined ratings only have `rating`; row_rating() derives grade and tags
# from it, so both kinds read the same.
GRADE_KEYS = tuple(k for k, _ in GRADES)
TAGS = tuple(k for k, _ in CATEGORIES)
RATING_COLS = ('grade', 'tags', 'focus_x', 'focus_y')    # ratings CSV columns of combined ratings (af_viewer)


LABEL_TAG_ORDER = ('nosubject', 'wrongpart', 'motion')   # which tag answers the focus question first


def rating_label(grade, tags):
    """the ratings CSV `rating` value of a combined rating: the first tag in LABEL_TAG_ORDER, else the grade, else ''
    (cleared). A tag wins over the grade so that readers of `rating` alone see 'sharp' only for grade Sharp with no
    tag, the same rule as focus_pass()"""
    for t in LABEL_TAG_ORDER:
        if t in tags:
            return t
    return grade or ''


def norm_tags(tags):
    """tags as a tuple in TAGS order without duplicates, or None when one is unknown. Accepts a list or a
    semicolon-joined string"""
    if isinstance(tags, str):
        tags = [t for t in tags.split(';') if t]
    if not isinstance(tags, (list, tuple, set)) or not all(isinstance(t, str) for t in tags):
        return None
    if not set(tags) <= set(TAGS):
        return None
    return tuple(t for t in TAGS if t in tags)


def row_rating(row):
    """(grade, tags, focus) of a ratings CSV row (a dict of strings); focus is (x, y) in image pixels or None.
    Scale v1 rows (no scale value) give ('', (), None): v1 grades do not mean v2 grades, so the caller keeps
    their `rating` label"""
    if (row.get('scale') or 'v1') == 'v1':
        return '', (), None
    grade, tags = row.get('grade') or '', norm_tags(row.get('tags') or '') or ()
    if not grade and not tags:                  # written before combined ratings: only the single label
        r = row.get('rating') or ''
        grade, tags = (r, ()) if r in GRADE_KEYS else ('', (r,)) if r in TAGS else ('', ())
    fx, fy = _f(row.get('focus_x')), _f(row.get('focus_y'))
    return grade, tags, (fx, fy) if math.isfinite(fx) and math.isfinite(fy) else None


def focus_pass(row):
    """True when a scale v2 row says the intended subject is sharp: grade sharp and no situation tag"""
    g, t, _ = row_rating(row)
    return g == 'sharp' and not t


def limits(cfg=None):
    """the grade limits (a, b, c) in px: config.json "blur_limits" when it is valid, else LIMITS_PX"""
    v = (cfg or {}).get('blur_limits')
    try:
        a, b, c = (float(x) for x in v)
        if 0 < a < b < c <= 2 * PAD - 4:           # the swatch margin limits the largest disc
            return (a, b, c)
    except (TypeError, ValueError):
        pass
    return LIMITS_PX


def rep_sizes(lim):
    """blur disc diameter each swatch shows: the grade's midpoint, the lower limit for Very soft"""
    a, b, c = lim
    return (a / 2, (a + b) / 2, (b + c) / 2, c)


def grade_ranges(lim):
    a, b, c = lim
    return ((0.0, a), (a, b), (b, c), (c, math.inf))


# ---- optics ----
def pitch_from_head(head, img_w, model=None):
    """-> (pixel pitch of the img_w-wide image in um, source text). EXIF FocalPlaneXResolution of the
    CR3 (CMT2 block) is relative to the Exif image width; a smaller JPEG has a larger pitch"""
    if head:
        try:
            from . import fastmeta
            _, bo, ex = fastmeta._tiff(head, b'CMT2')
            if 0xa20e in ex:
                n, d = struct.unpack_from(bo + 'II', ex[0xa20e][2], 0)
                unit = struct.unpack_from(bo + 'H', ex[0xa210][2], 0)[0] if 0xa210 in ex else 2
                mm = {2: 25.4, 3: 10.0, 4: 1.0}.get(unit)
                exw = img_w
                if 0xa002 in ex:
                    t = ex[0xa002][0]
                    exw = struct.unpack_from(bo + ('H' if t == 3 else 'I'), ex[0xa002][2], 0)[0]
                if n and d and mm and img_w:
                    return 1000 * mm * d / n * exw / img_w, 'EXIF focal-plane resolution'
        except Exception:
            pass
    return pitch_from_model(img_w, model)


def pitch_from_model(img_w, model=None):
    w = SENSOR_MM.get(model or '')
    if w and img_w:
        return 1000 * w / img_w, f'{w:g} mm sensor width of the {model}'
    return 1000 * SENSOR_DEFAULT_MM / (img_w or 8192), f'assumed {SENSOR_DEFAULT_MM:g} mm sensor width'


def airy_px(fnum, pitch_um):
    """diameter of the Airy disc (first dark ring) in px"""
    if not (fnum and pitch_um) or not math.isfinite(fnum):
        return math.nan
    return 2.44 * LAMBDA_UM * fnum / pitch_um


def focus_miss(f, N, s, c):
    """-> (front, back) in mm: how far in front of / behind the focus plane an object must lie for its
    blur circle to reach c (mm on the sensor), thin lens focused at s (mm). back is inf beyond the
    hyperfocal distance"""
    if not all(math.isfinite(x) and x > 0 for x in (f, N, s, c)) or s <= f:
        return math.nan, math.nan
    k = c * N * (s - f)
    front = k * s / (f * f + k)
    back = k * s / (f * f - k) if f * f > k else math.inf
    return front, back


def optics(fr, lim, pitch_um):
    """the focus miss of each grade limit for frame row fr (fl, fnum, fd_img / fd_mm): a dict for the
    page and the ratings snapshot. When the diffraction floor is above the Sharp limit, Sharp means 'at
    the diffraction limit' and its focus-miss limit uses the Airy diameter instead"""
    f, N = _f(fr.get('fl')), _f(fr.get('fnum'))
    airy = airy_px(N, pitch_um)
    eff = list(lim)
    dl = bool(math.isfinite(airy) and airy > lim[0])
    if dl:
        eff = [max(x, airy) for x in lim]
    out = dict(fl=f, fnum=N, airy_px=airy, diffraction=dl, eff_px=eff, fd_mm=math.nan, fd_src='', miss=None,
               reason='')
    s, src = _f(fr.get('fd_img')), 'lag-corrected'
    if not math.isfinite(s):
        s, src = _f(fr.get('fd_mm')), 'focus-distance tag (not lag-corrected)'
    if not (math.isfinite(f) and f > 0 and math.isfinite(N) and N > 0):
        out['reason'] = 'no focal length or f-number in the metadata'
        return out
    if not math.isfinite(s):
        out['reason'] = 'no focus distance in the metadata (lens without distance data, or manual focus)'
        return out
    if s <= f * 1.01:
        out['reason'] = 'focus distance too close to the focal length for the thin-lens formula'
        return out
    out.update(fd_mm=s, fd_src=src)
    out['miss'] = [focus_miss(f, N, s, e * pitch_um / 1000) for e in eff]
    return out


def _f(v):
    try:
        v = float(v)
        return v if math.isfinite(v) else math.nan
    except (TypeError, ValueError):
        return math.nan


def snapshot(lim, pitch_um, pitch_src, op, ref):
    """ratings CSV columns that record what the scale panel showed (af_viewer.SCALE_COLS)"""
    g = lambda v, d=3: 'inf' if v == math.inf else '' if v is None or not math.isfinite(v) else round(v, d)
    row = dict(scale=SCALE_V, bs_limits=';'.join(f'{x:g}' for x in lim), bs_pitch_um=g(pitch_um, 4),
               bs_pitch_src=pitch_src, bs_airy_px=g(op['airy_px']), bs_sharp_eff=g(op['eff_px'][0]),
               bs_fl=g(op['fl'], 1), bs_fnum=g(op['fnum'], 1), bs_fd_m=g(op['fd_mm'] / 1000, 4),
               bs_fd_src=op['fd_src'] or op['reason'], bs_ref=ref)
    for (k, _), m in zip(GRADES[:3], op['miss'] or [(math.nan, math.nan)] * 3):
        row[f'miss_{k}_front_mm'] = g(m[0], 1)
        row[f'miss_{k}_back_mm'] = g(m[1], 1)
    return row


# ---- images ----
def srgb_to_lin(a):
    a = a.astype(np.float32) / 255
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)


def lin_to_srgb(a):
    a = np.clip(a, 0, 1)
    return np.clip(np.where(a <= 0.0031308, 12.92 * a, 1.055 * a ** (1 / 2.4) - 0.055) * 255 + 0.5, 0, 255).astype(np.uint8)


def disc_kernel(d, ss=8):
    """normalised disc of diameter d px with an anti-aliased edge (pixel coverage from ss x ss samples)"""
    r = d / 2
    if r < 0.25:
        return np.ones((1, 1), np.float32)
    h = int(math.ceil(r + 0.5))
    o = (np.arange(ss) + 0.5) / ss - 0.5
    ax = np.arange(-h, h + 1)
    x = (ax[:, None] + o[None, :]).ravel()                # sample x positions along one axis
    inside = (x[:, None] ** 2 + x[None, :] ** 2) <= r * r
    k = inside.reshape(2 * h + 1, ss, 2 * h + 1, ss).mean(axis=(1, 3)).astype(np.float32)
    return k / k.sum()


def blur(lin, d):
    """disc blur of a linear-light H x W x C image by FFT (circular: the caller keeps a margin >= d/2 + 1).
    The pixel-coverage kernel of a disc of diameter d also carries the pixel's own area (variance 1/12 px^2
    per axis), which the reference image already has; the disc is shrunk so the kernel's variance is that
    of the ideal disc, d^2 / 16 per axis. Discs below 2 / sqrt(3) = 1.15 px are left out (no blur)"""
    d2 = d * d - 4 / 3
    if d2 <= 0:
        return lin
    k = disc_kernel(math.sqrt(d2))
    if k.shape == (1, 1):
        return lin
    H, W = lin.shape[:2]
    kp = np.zeros((H, W), np.float32)
    h = k.shape[0] // 2
    kp[:k.shape[0], :k.shape[1]] = k
    kp = np.roll(kp, (-h, -h), axis=(0, 1))
    K = np.fft.rfft2(kp)
    out = np.empty_like(lin)
    for c in range(lin.shape[2]):
        out[..., c] = np.fft.irfft2(np.fft.rfft2(lin[..., c]) * K, s=(H, W))
    return out


def swatch_png(lin_padded, d, size):
    """PNG of the centre size x size of the padded linear image, blurred by a disc of diameter d"""
    b = blur(lin_padded, d)
    p = (b.shape[0] - size) // 2
    q = (b.shape[1] - size) // 2
    im = Image.fromarray(lin_to_srgb(b[p:p + size, q:q + size]))
    out = io.BytesIO()
    im.save(out, 'PNG', optimize=False)
    return out.getvalue()


ROT = {90: -1, 180: 2, 270: 1}   # np.rot90 k for the display rotation of af_viewer / the page (CW degrees)


def rotation(orientation):
    o = orientation or ''
    return 90 if '90 CW' in o else 270 if '270 CW' in o else 180 if '180' in o else 0


def pick_window(rgb, size, box):
    """top-left (y, x) of the size x size window with the most detail (gradient energy of the luma) whose
    centre lies inside box (x0, y0, x1, y1, relative to rgb); rgb must be at least size in each direction"""
    g = rgb.astype(np.float32).mean(2)
    e = np.zeros_like(g)
    e[:, 1:] += np.abs(np.diff(g, axis=1))
    e[1:, :] += np.abs(np.diff(g, axis=0))
    ii = np.pad(e.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    s = ii[size:, size:] - ii[:-size, size:] - ii[size:, :-size] + ii[:-size, :-size]   # window sums, (H-size+1, W-size+1)
    H, W = s.shape
    ys, xs = np.arange(H) + size / 2, np.arange(W) + size / 2
    x0, y0, x1, y1 = box
    m = ((ys >= y0) & (ys <= y1))[:, None] & ((xs >= x0) & (xs <= x1))[None, :]
    if not m.any():
        m[:] = True
    s = np.where(m, s, -1)
    y, x = np.unravel_index(int(np.argmax(s)), s.shape)
    return int(y), int(x)


def crop_reference(jpg, box, size, orientation=None, decode=None):
    """linear-light (size + 2 PAD)^2 x 3 crop at 100 % from a JPEG around AF box (x0, y0, x1, y1 in JPEG
    px): the size x size window with the most detail whose centre lies in the box, plus the margin.
    decode(jpg, region) -> RGB uint8 (tjdec.decode); Pillow is the fallback"""
    im_w, im_h = _jpeg_size(jpg)
    n = size + 2 * PAD
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    half_w = max((x1 - x0) // 2, 0) + n // 2 + 1
    half_h = max((y1 - y0) // 2, 0) + n // 2 + 1
    half_w, half_h = min(half_w, 640), min(half_h, 640)
    rx0, ry0 = max(0, cx - half_w), max(0, cy - half_h)
    rx1, ry1 = min(im_w, cx + half_w), min(im_h, cy + half_h)
    if rx1 - rx0 < n:
        rx0, rx1 = (max(0, rx1 - n), max(0, rx1 - n) + n) if rx1 - n >= 0 else (0, min(im_w, n))
    if ry1 - ry0 < n:
        ry0, ry1 = (max(0, ry1 - n), max(0, ry1 - n) + n) if ry1 - n >= 0 else (0, min(im_h, n))
    rgb = None
    if decode is not None:
        try:
            rgb = decode(jpg, (rx0, ry0, rx1, ry1))
        except Exception:
            rgb = None
    if rgb is None or rgb.ndim != 3:
        rgb = np.asarray(Image.open(io.BytesIO(jpg)).convert('RGB').crop((rx0, ry0, rx1, ry1)))
    if rgb.shape[0] < n or rgb.shape[1] < n:
        raise ValueError('image smaller than the swatch')
    # window centre inside the AF box (shrunk by the margin), relative to the decoded region
    bx = (x0 - rx0 + PAD, y0 - ry0 + PAD, x1 - rx0 - PAD, y1 - ry0 - PAD)
    if bx[2] < bx[0] or bx[3] < bx[1]:
        bx = (cx - rx0, cy - ry0, cx - rx0, cy - ry0)
    y, x = pick_window(rgb, n, bx)
    win = rgb[y:y + n, x:x + n]
    k = ROT.get(rotation(orientation))
    if k:
        win = np.rot90(win, k)
    return srgb_to_lin(np.ascontiguousarray(win))


def _jpeg_size(jpg):
    try:
        from . import tjdec
        if tjdec.available:
            w, h, _ = tjdec.header(jpg)
            return w, h
    except Exception:
        pass
    return Image.open(io.BytesIO(jpg)).size


# ---- patterns ----
def pattern(name, size):
    """linear-light (size + 2 PAD)^2 x 3 procedural test pattern"""
    n = size + 2 * PAD
    f = {'star': _star, 'text': _text, 'lines': _lines, 'texture': _texture}.get(name, _star)
    g = f(n)
    if g.ndim == 2:
        g = np.repeat(g[..., None], 3, 2)
    return srgb_to_lin(g)


def _star(n, spokes=36, ss=4):
    c = (n - 1) / 2
    y, x = np.mgrid[0:n * ss, 0:n * ss] / ss - c + (0.5 / ss - 0.5)
    a = np.arctan2(y, x)
    v = (np.floor(a / (2 * np.pi) * spokes * 2) % 2).astype(np.float32)
    r = np.hypot(x, y)
    v = np.where(r < 1.5, 0.5, v)
    v = v.reshape(n, ss, n, ss).mean(axis=(1, 3))
    return (30 + 200 * v).astype(np.uint8)


def _font(px):
    try:
        return ImageFont.load_default(px)
    except TypeError:                           # Pillow < 10.1: fixed bitmap font only
        return ImageFont.load_default()


def _text(n):
    im = Image.new('L', (n, n), 235)
    d = ImageDraw.Draw(im)
    words = ('focus depth field blur disc aperture 0123456789 sharp detail edge pixel plane lens shutter '
             'subject miss front behind grain noise contrast').split()
    rng = np.random.default_rng(7)
    y, size = 1, 8
    while y < n:
        f = _font(size)
        line = ' '.join(words[i] for i in rng.integers(0, len(words), 12))
        d.text((1 - (y * 7) % 23, y), line, fill=20, font=f)
        y += size + 2
        size = 8 if size >= 12 else size + 2
    return np.asarray(im)


def _lines(n):
    a = np.full((n, n), 128, np.float32)
    h = n // 2
    y, x = np.mgrid[0:n, 0:n]
    lo, hi = 35, 220
    q = [(y < h) & (x < h), (y < h) & (x >= h), (y >= h) & (x < h), (y >= h) & (x >= h)]
    a[q[0]] = np.where((x[q[0]] + y[q[0]]) % 2, hi, lo)            # 1-px checker
    a[q[1]] = np.where((y[q[1]] // 2) % 2, hi, lo)                 # horizontal 2-px line pairs
    a[q[2]] = np.where((x[q[2]] // 4) % 2, hi, lo)                 # vertical 4-px line pairs
    a[q[3]] = np.where((y[q[3]] // 6) % 2, hi, lo)                 # horizontal 6-px line pairs
    a[h - 1:h + 1, :] = 128
    a[:, h - 1:h + 1] = 128
    return a.astype(np.uint8)


def _texture(n, seed=3):
    """fur / foliage-like: multi-scale noise, leaf patches with hard edges, and fine strands"""
    rng = np.random.default_rng(seed)
    acc = np.zeros((n, n), np.float32)
    for k, amp in ((2, 0.35), (4, 0.3), (8, 0.25), (16, 0.2), (n, 0.12)):
        m = max(2, n // k)
        z = rng.standard_normal((m, m)).astype(np.float32)
        acc += amp * np.asarray(Image.fromarray(z, 'F').resize((n, n), Image.BICUBIC))
    low = np.asarray(Image.fromarray(rng.standard_normal((6, 6)).astype(np.float32), 'F').resize((n, n), Image.BICUBIC))
    base = 0.45 + 0.12 * acc + 0.18 * (low > 0.1)                   # patches with hard borders
    im = Image.fromarray(np.clip(base * 255, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    ang = rng.uniform(0, np.pi)
    for _ in range(int(n * n / 40)):                               # strands along a flow direction
        x, y = rng.uniform(0, n, 2)
        a = ang + 0.5 * math.sin(x / n * 6) + rng.normal(0, 0.15)
        L = rng.uniform(3, 10)
        v = int(rng.choice([25, 60, 200, 240]))
        d.line([(x, y), (x + L * math.cos(a), y + L * math.sin(a))], fill=v, width=1)
    return np.asarray(im)
