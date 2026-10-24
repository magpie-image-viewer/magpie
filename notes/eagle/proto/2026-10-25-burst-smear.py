"""PROTOTYPE, not runtime code.

Burst Smear *(proposed)*: the motion-smear length L (full-res px) and direction of a frame's TARGET, from registration of the target
window against the neighbouring frames of its burst. Owner exception 2026-10-25: the smear detector may read neighbouring frames
(motion only); the sharpness level stays one-shot.

Observation model (derived):
- During the exposure t the target's image moves with velocity v (px/s, image coordinates): camera rotation + subject motion. Linear
  motion over t smears the target with a box PSF of length L = |v| t along v.
- Between frame k and its neighbour j (capture times from SubSecDateTimeOriginal, dt = t_j - t_k, typically 0.05-0.11 s in H / H+
  drive) the target content moves by d_kj. If v is constant over [t_k - |dt|, t_k + |dt|], v = d_kj / dt, so L = |d_kj| t / |dt|.
  The extrapolation factor t / |dt| is small (1/120 s over 0.1 s = 0.08), so a 1 px registration error gives < 0.1 px of L; the
  error budget is dominated by acceleration (a whip reversing, a head turning), which the forward / backward consistency test catches.
- Camera vs subject: the WHOLE-FRAME shift (background, low resolution) is the camera's image motion; the TARGET-window shift is what
  smears the target. A pan that tracks the subject moves the background (large global shift) but not the target (small local shift):
  the target is sharp, and L is read on the target only. The global shift is used as the search prior and reported as diagnosis.
- AF boxes jump between frames: only frame k's own target rectangle is used (in frame k's image coordinates); the neighbours are
  searched around it (prior = global shift). A neighbour with no matching content is refused by the match-quality tests, never guessed.

Refusals (state != 'ok'): no neighbour within DT_MAX (burst of one, gap), flat target (too little gradient energy over noise), low
normalised cross-correlation at the peak, ambiguous peak (second peak too close: periodic content such as railings or comb teeth),
peak at the search border, aperture problem (1-D content: the shift along the lines is unobservable; L is then a LOWER bound from
the observable component and the state says so), forward / backward velocities inconsistent (acceleration: L reported as an
interval, the rule uses the smaller one).

Units: px are full-res px of the embedded JPEG (= sensor px on the R5 Mark II); the working scale is 1/2 (JPEG draft), shifts are
scaled back. Angles in deg, image axes (x right, y down), mod 180.
numpy only (PIL only to decode the embedded JPEG; the runtime has the decoded crop already).
"""

import datetime
import io
import math

import numpy as np

DT_MAX = 0.5  # s: a neighbour further away than this is not used
GLOBAL_SCALE = 8  # whole-frame shift on the 1/8 image
LOCAL_SCALE = 2  # target registration on the 1/2 image
SURROUND = 1.5  # target window = AF box grown by this factor (side), so a small eye box still holds structure
MIN_SIDE = 256  # full-res px, minimum window side
MAX_SIDE = 768  # full-res px, maximum window side
NCC_MIN = 0.60  # minimum normalised cross-correlation at the peak
PEAK_RATIO = 1.5  # main / second phase-correlation peak (outside a 3 px exclusion) minimum
APERTURE = 0.15  # minimum ratio of the small to the large curvature of the NCC peak (below: 1-D content)
FLAT_SNR = 2.0  # minimum structure sd (plane removed) over the noise sd (the 2x2 MAD also counts fine texture, so it is conservative)
CONSIST = 0.5  # forward / backward velocity difference over their mean magnitude: above it, 'accelerating'


# ---------------------------------------------------------------- decoding and timing
def capture_time(s):
    """SubSecDateTimeOriginal string -> seconds (float)"""
    s = s.replace(':', '-', 2)
    for fmt in ('%Y-%m-%d %H:%M:%S.%f%z', '%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d %H:%M:%S%z', '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.datetime.strptime(s[:32], fmt).timestamp()
        except ValueError:
            pass
    return None


def grey_from_jpeg(jpg_bytes, scale):
    """grey image (float) of an embedded JPEG at 1/scale via the JPEG DCT draft (fast), sqrt tone (compresses highlights so a lit
    window does not dominate the correlation)"""
    from PIL import Image

    im = Image.open(io.BytesIO(jpg_bytes))
    im.draft('L', (im.size[0] // scale, im.size[1] // scale))
    a = np.asarray(im.convert('L'), float)
    return np.sqrt(a)


# ---------------------------------------------------------------- registration primitives
def hann2(h, w):
    return np.outer(np.hanning(h), np.hanning(w))


def phase_corr(a, b):
    """shift d (dy, dx) with b(x) ~ a(x - d), sub-pixel (parabolic), the correlation surface and the main / second peak ratio"""
    win = hann2(*a.shape)
    A = np.fft.fft2((a - a.mean()) * win)
    B = np.fft.fft2((b - b.mean()) * win)
    R = B * np.conj(A)
    R /= np.maximum(np.abs(R), 1e-12)
    r = np.real(np.fft.ifft2(R))
    h, w = r.shape
    iy, ix = np.unravel_index(int(np.argmax(r)), r.shape)

    def sub(c, n, get):
        p, q, s = get((c - 1) % n), get(c), get((c + 1) % n)
        den = p - 2 * q + s
        return c + (0.5 * (p - s) / den if den != 0 else 0.0)

    fy, fx = sub(iy, h, lambda k: r[k, ix]), sub(ix, w, lambda k: r[iy, k])
    fy = fy - h if fy > h / 2 else fy
    fx = fx - w if fx > w / 2 else fx
    r2 = r.copy()
    yy, xx = np.ogrid[:h, :w]
    dy = np.minimum(np.abs(yy - iy), h - np.abs(yy - iy))
    dx = np.minimum(np.abs(xx - ix), w - np.abs(xx - ix))
    r2[(dy <= 3) & (dx <= 3)] = -np.inf
    ratio = float(r[iy, ix] / max(r2.max(), 1e-12))
    return (fy, fx), ratio


def crop(img, y0, x0, h, w):
    """crop with zero padding outside the image (returns the crop and the share of it inside the image)"""
    H, W = img.shape
    out = np.zeros((h, w))
    ys, xs = max(0, y0), max(0, x0)
    ye, xe = min(H, y0 + h), min(W, x0 + w)
    if ye <= ys or xe <= xs:
        return out, 0.0
    out[ys - y0 : ye - y0, xs - x0 : xe - x0] = img[ys:ye, xs:xe]
    return out, (ye - ys) * (xe - xs) / float(h * w)


def ncc(a, b):
    a = a - a.mean()
    b = b - b.mean()
    den = math.sqrt(float((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / den) if den > 0 else 0.0


def ncc_curvature(a, img_b, y0, x0):
    """2 x 2 curvature (negative Hessian) of the NCC surface at integer offset (y0, x0) of window a in img_b, from the 3 x 3 NCC
    neighbourhood -> eigenvalues (small, large) and the eigenvector of the small one (dy, dx): the direction the shift is weakest in"""
    h, w = a.shape
    c = np.zeros((3, 3))
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            b, _f = crop(img_b, y0 + i, x0 + j, h, w)
            c[i + 1, j + 1] = ncc(a, b)
    hyy = c[0, 1] - 2 * c[1, 1] + c[2, 1]
    hxx = c[1, 0] - 2 * c[1, 1] + c[1, 2]
    hxy = (c[2, 2] - c[2, 0] - c[0, 2] + c[0, 0]) / 4.0
    Hm = -np.array([[hyy, hxy], [hxy, hxx]])
    ev, evec = np.linalg.eigh(Hm)
    return float(ev[0]), float(ev[1]), evec[:, 0]


def grad_snr(a):
    """structure over noise: sd of the window after removing its plane fit, over the noise sd (2 x 2 cross-difference MAD)"""
    d = a[:-1, :-1] - a[1:, :-1] - a[:-1, 1:] + a[1:, 1:]
    sig = 1.4826 * np.median(np.abs(d - np.median(d))) / 2.0
    yy, xx = np.mgrid[0 : a.shape[0], 0 : a.shape[1]]
    X = np.stack([np.ones(a.size), yy.ravel(), xx.ravel()], 1)
    res = a.ravel() - X @ np.linalg.lstsq(X, a.ravel(), rcond=None)[0]
    return float(res.std() / max(sig, 1e-9))


# ---------------------------------------------------------------- one neighbour
def target_shift(img_k, img_j, glob_shift, box, scale=LOCAL_SCALE):
    """shift (full-res px, dy, dx) of frame k's target window into frame j, with quality, or a refusal.
    img_k, img_j: grey at 1/scale; glob_shift: whole-frame shift k -> j in full-res px (prior); box: frame k's target (x0, y0, x1, y1)
    full-res px."""
    cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    side = min(MAX_SIDE, max(MIN_SIDE, SURROUND * max(box[2] - box[0], box[3] - box[1])))
    n = int(side / scale) // 2 * 2
    ty, tx = int(round(cy / scale - n / 2)), int(round(cx / scale - n / 2))
    a, fa = crop(img_k, ty, tx, n, n)
    if fa < 0.8:
        return dict(state='edge of frame')
    if grad_snr(a) < FLAT_SNR:
        return dict(state='flat target')
    gy, gx = int(round(glob_shift[0] / scale)), int(round(glob_shift[1] / scale))
    b, fb = crop(img_j, ty + gy, tx + gx, n, n)  # the same window moved by the camera's shift
    if fb < 0.5:
        return dict(state='left the frame')
    (dy, dx), ratio = phase_corr(a, b)
    if max(abs(dy), abs(dx)) > 0.35 * n:
        return dict(state='peak at search border')
    iy, ix = int(round(dy)), int(round(dx))
    q = ncc(a, crop(img_j, ty + gy + iy, tx + gx + ix, n, n)[0])
    q0 = ncc(a, b)  # the camera-motion prior: the target rides with the whole frame
    if ratio < PEAK_RATIO:
        # periodic or self-similar target (railings, comb teeth): the phase-correlation peak is not unique. Accept the camera prior
        # only when it matches as well as the best peak (Occam: the target moved with the frame); otherwise refuse.
        if q0 >= NCC_MIN and q0 >= q - 0.03:
            iy = ix = 0
            dy = dx = 0.0
            q = q0
            prior = True
        else:
            return dict(state='ambiguous peak', ncc=q, ratio=ratio)
    else:
        prior = False
    out = dict(ncc=q, ratio=ratio, dy=(gy + dy) * scale, dx=(gx + dx) * scale, prior=prior)
    if q < NCC_MIN:
        out['state'] = 'no matching content'
        return out
    lam_s, lam_l, vec = ncc_curvature(a, img_j, ty + gy + iy, tx + gx + ix)
    out.update(curv_small=lam_s, curv_large=lam_l, weak_dir=math.degrees(math.atan2(vec[0], vec[1])) % 180.0)
    out['state'] = 'aperture' if lam_l <= 0 or lam_s / lam_l < APERTURE else 'ok'
    return out


# ---------------------------------------------------------------- one frame
def burst_smear(frames, k, box):
    """smear of frame k of a burst. frames: list of dict(jpg=bytes, t=capture seconds, exp=exposure s) in capture order; box: frame
    k's target (full-res px). -> dict(L px, dir deg, L_lo, L_hi, state, camera L (whole-frame), per-neighbour details)"""
    fk = frames[k]
    gk_g = grey_from_jpeg(fk['jpg'], GLOBAL_SCALE)
    gk_l = grey_from_jpeg(fk['jpg'], LOCAL_SCALE)
    vels, cams, notes = [], [], []
    for j in (k - 1, k + 1):
        if j < 0 or j >= len(frames):
            continue
        dt = frames[j]['t'] - fk['t']
        if not (0 < abs(dt) <= DT_MAX):
            notes.append(dict(j=j, state='no neighbour in time'))
            continue
        gj_g = grey_from_jpeg(frames[j]['jpg'], GLOBAL_SCALE)
        h = min(gk_g.shape[0], gj_g.shape[0])
        w = min(gk_g.shape[1], gj_g.shape[1])
        (gdy, gdx), _gr = phase_corr(gk_g[:h, :w], gj_g[:h, :w])
        glob = (gdy * GLOBAL_SCALE, gdx * GLOBAL_SCALE)
        cams.append((glob[1] / dt, glob[0] / dt))
        r = target_shift(gk_l, grey_from_jpeg(frames[j]['jpg'], LOCAL_SCALE), glob, box)
        r.update(j=j, dt=dt)
        notes.append(r)
        if r['state'] in ('ok', 'aperture'):
            vels.append((r['dx'] / dt, r['dy'] / dt, r['state'], r.get('weak_dir')))
    exp = fk['exp']
    cam_L = float(np.mean([math.hypot(*c) for c in cams]) * exp) if cams else math.nan
    if not vels:
        return dict(L=math.nan, dir=math.nan, L_lo=math.nan, L_hi=math.nan, state=(notes[0]['state'] if notes else 'burst of one'),
                    cam_L=cam_L, notes=notes)  # fmt: skip
    sp = [math.hypot(v[0], v[1]) for v in vels]
    vx, vy = np.mean([v[0] for v in vels]), np.mean([v[1] for v in vels])
    L = math.hypot(vx, vy) * exp
    state = 'ok'
    if any(v[2] == 'aperture' for v in vels):
        state = 'aperture (lower bound)'
    if len(vels) == 2:
        dv = math.hypot(vels[0][0] - vels[1][0], vels[0][1] - vels[1][1])
        if dv > CONSIST * max(np.mean(sp), 1e-9) and max(sp) * exp > 2.0:
            state = 'accelerating' if state == 'ok' else state + ', accelerating'
    elif state == 'ok':
        state = 'one neighbour'
    return dict(
        L=L,
        dir=math.degrees(math.atan2(vy, vx)) % 180.0,
        L_lo=min(sp) * exp,
        L_hi=max(sp) * exp,
        state=state,
        cam_L=cam_L,
        notes=notes,
    )


# ---------------------------------------------------------------- level rule (thresholds to be fitted on held-out owner grades)
def rule_length(r, width_px, ref_width_px=8192):
    """the length the level rule reads, in reference-body px: the mean-velocity L, or the smaller of the two neighbour lengths when
    the motion is accelerating (a whip reversing between frames: the mean vector cancels and would under-read, the larger one may
    over-read); scaled to the reference image width (R5 Mark II 8192 px) so a threshold means the same fraction of the frame on any
    body (assumption to test on a second body: the owner judges smear at viewing scale, card 2 / card 3 evidence)"""
    L = r['L_lo'] if 'accelerating' in r.get('state', '') else r['L']
    return L * ref_width_px / float(width_px)


def smear_cap(L, state, L_min_px, L_soft_px):
    """level ceiling from the smear: 0 = no ceiling, 1 = at most Probably sharp, 2 = at most Soft. Accelerating frames use L_lo
    (passed in as L by the caller); refusals give no ceiling (the one-frame fallback decides)."""
    if not (L == L) or state.startswith(('no ', 'flat', 'ambiguous', 'edge', 'left', 'peak', 'burst')):
        return 0
    return 2 if L >= L_soft_px else 1 if L >= L_min_px else 0


# ---------------------------------------------------------------- synthetic test
def _test():
    """two textured frames: background shifted by the camera, a target patch moving on its own; checks camera vs target separation,
    a pan (target still, background moving), a periodic target (ambiguous / aperture), and a target that leaves (refusal)."""
    rng = np.random.default_rng(3)
    H, W = 1200, 1800

    def texture(h, w, s):
        f = rng.normal(0, 1, (h, w))
        F = np.fft.fft2(f)
        fy = np.fft.fftfreq(h)[:, None]
        fx = np.fft.fftfreq(w)[None, :]
        F /= np.maximum(np.hypot(fx, fy), 1.0 / s)  # 1/f texture
        g = np.real(np.fft.ifft2(F))
        return 128 + 40 * g / g.std()

    bg = texture(H + 400, W + 400, 200)
    tg = texture(300, 300, 50)
    lines = 128 + 80 * ((np.arange(300)[None, :] % 16) < 5) * np.ones((300, 1))

    def frame(cam, tgt, patch):
        img = bg[200 + cam[0] : 200 + cam[0] + H, 200 + cam[1] : 200 + cam[1] + W].copy()
        y, x = 450 + tgt[0], 750 + tgt[1]
        if 0 <= y and y + 300 <= H and 0 <= x and x + 300 <= W:
            img[y : y + 300, x : x + 300] = patch
        img += rng.normal(0, 2, img.shape)
        from PIL import Image

        buf = io.BytesIO()
        Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(buf, 'JPEG', quality=95)
        return buf.getvalue()

    box = (750 + 50, 450 + 50, 750 + 250, 450 + 250)
    cases = [
        ('camera 30 px/frame, target moves the other way', [(0, 0), (0, 30), (0, 60)], [(0, 0), (0, 30), (0, 60)], tg),
        (
            'pan: camera 40 px/frame, target fixed in the image',
            [(0, 0), (0, 40), (0, 80)],
            [(0, 0), (0, 0), (0, 0)],
            tg,
        ),
        ('subject moves 24 px/frame, camera still', [(0, 0), (0, 0), (0, 0)], [(0, 0), (12, 21), (24, 42)], tg),
        (
            'periodic target (vertical bars) moves 8 px across',
            [(0, 0), (0, 0), (0, 0)],
            [(0, 0), (0, 8), (0, 16)],
            lines,
        ),
        ('periodic target moves 20 px ALONG the bars', [(0, 0), (0, 0), (0, 0)], [(0, 0), (20, 0), (40, 0)], lines),
        ('target leaves the frame after k', [(0, 0), (0, 0), (0, 0)], [(0, 0), (0, 0), (0, 2000)], tg),
        (
            'periodic target vs camera, opposite 30 px/frame',
            [(0, 0), (0, 30), (0, 60)],
            [(0, 0), (0, 30), (0, 60)],
            lines,
        ),
    ]
    dt, exp = 0.1, 1 / 120
    for name, cam, tgt, patch in cases:
        # frame image coordinates: background crop moves by +cam, so content moves by -cam; the target is pasted at +tgt
        frames = [dict(jpg=frame(c, t, patch), t=i * dt, exp=exp) for i, (c, t) in enumerate(zip(cam, tgt))]
        r = burst_smear(frames, 1, box)
        truth = math.hypot(tgt[2][0] - tgt[0][0], tgt[2][1] - tgt[0][1]) / (2 * dt) * exp
        print(
            f'{name:50s} truth L {truth:5.2f}  est L {r["L"]:6.2f} dir {r["dir"]:6.1f}  cam L {r["cam_L"]:5.2f}  state {r["state"]}'
        )


if __name__ == '__main__':
    _test()
