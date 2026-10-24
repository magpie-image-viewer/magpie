"""PROTOTYPE, not runtime code.

Smear Length *(proposed)*: a ONE-FRAME estimate of linear motion-smear length L (full-res px) and direction from the steepest edges
of each orientation in a target box.

Physics (derived):
- A linear smear of length L along direction theta convolves the image with a box PSF of length L along theta. An ideal step edge
  whose normal makes the angle phi with theta becomes a linear ramp of width L |cos(phi - theta)| (the box projected onto the edge
  normal), convolved with the static system PSF (lens, diffraction, OLPF, pixel, defocus).
- Measure a ramp width that is content-robust: the 10-90 % rise distance of the edge profile along its normal over 0.8,
  W = (t90 - t10) / 0.8 on the monotone rise. For a ramp of width L it is L; for a Gaussian PSF of sd s it is 3.2 s; combined,
  W^2 ~ w0^2 + L^2 cos^2(phi - theta) (quadrature, an approximation; checked on synthetic data below). Level positions are integrals,
  so W is far less noise-biased than a slope-peak (equivalent) width, which a first version used and which under-read L by ~2x.
- Content only WIDENS edges (soft shading, out-of-focus parts), never narrows them below the PSF: so per orientation bin the LOW
  quantile of W (the steepest credible edges) bounds the PSF width in that orientation (KB 5bg principle). A thin line has two
  steep sides, so it gives small W, not a false length (the Blur Meter's increment crossover reads a line's own length instead).
- cos^2(phi - theta) = (1 + cos 2(phi - theta)) / 2, so W^2(phi) = A + B cos 2phi + C sin 2phi with R = hypot(B, C) = L^2 / 2,
  theta = atan2(C, B) / 2, w0^2 = A - R. Linear least squares over the populated orientation bins (weights sqrt(n)).
- Identifiability: L needs steep edges near BOTH theta and theta + 90 (an orientation with no edges cannot tell smear from
  content). Without them the frame is 'undecidable' (no smear claim), e.g. defocused parallel lines, a single edge.

Units: px of the input grey (full-res JPEG luma here, 1 px = 1 sensor px on the R5 II embedded JPEG); angles in deg, image axes
(x right, y down), mod 180; theta = direction of motion (= the normal of the most widened edges).
Noise: sigma from the MAD of a 2x2 difference image (DN of the grey); an edge must rise >= C_MIN sigma.

numpy only. Readable first; vectorised over edge pixels only where it keeps the idea visible. Synthetic test: python <this file>.
"""

import math

import numpy as np

# ---------------------------------------------------------------- parameters (all in px of the input or in noise sigmas)
SMOOTH_S = 0.7  # Gaussian pre-smoothing sd (px): tames JPEG / sensor noise in the derivative, adds 1.75 px^2 to W^2 (removed below)
N_BINS = 8  # orientation bins of the edge normal over 180 deg (22.5 deg each)
STEP = 0.5  # profile sample step along the normal (px)
C_MIN = 10.0  # minimum edge rise in noise sigmas
STOP_FRAC = 0.10  # the rise ends where dI/dn falls below this fraction of its peak (or changes sign)
Q_LOW = 0.20  # low quantile of W per bin: the steepest credible edges
MIN_EDGES = 12  # edges a bin needs to count
MAX_EDGES = 3000  # edge pixels measured per box (strongest first, spatially thinned)
COVER_DEG = 25.0  # a populated bin must lie within this of theta and of theta + 90 for a decision
L_FLOOR = 4.0  # px: below this L is reported as 0 (pixel-grid / PSF-asymmetry floor, synthetic check)


def gauss_blur(img, s):
    """separable Gaussian blur (reflect borders), sd s px"""
    r = max(1, int(math.ceil(3 * s)))
    x = np.arange(-r, r + 1)
    k = np.exp(-0.5 * (x / s) ** 2)
    k /= k.sum()
    p = np.pad(img, r, mode='reflect')
    p = np.apply_along_axis(lambda v: np.convolve(v, k, 'valid'), 0, p)
    return np.apply_along_axis(lambda v: np.convolve(v, k, 'valid'), 1, p)


def noise_sigma(img):
    """noise sd (DN) from the MAD of the 2x2 cross difference (x[i,j] - x[i+1,j] - x[i,j+1] + x[i+1,j+1] has variance 4 sigma^2)"""
    d = img[:-1, :-1] - img[1:, :-1] - img[:-1, 1:] + img[1:, 1:]
    return float(1.4826 * np.median(np.abs(d - np.median(d))) / 2.0)


def bilinear(img, y, x):
    """bilinear samples of img at float coordinates (arrays), clipped to the image"""
    h, w = img.shape
    x = np.clip(x, 0, w - 1.001)
    y = np.clip(y, 0, h - 1.001)
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - x0, y - y0
    return (
        img[y0, x0] * (1 - fx) * (1 - fy)
        + img[y0, x0 + 1] * fx * (1 - fy)
        + img[y0 + 1, x0] * (1 - fx) * fy
        + img[y0 + 1, x0 + 1] * fx * fy
    )


def edge_pixels(g, sigma):
    """candidate edge pixels: gradient-magnitude local maxima along the gradient (non-maximum suppression), strong enough over noise.
    -> (ys, xs, normal angle deg mod 180)"""
    gy, gx = np.gradient(g)
    mag = np.hypot(gx, gy)
    ang = np.degrees(np.arctan2(gy, gx)) % 180.0
    # NMS against the two neighbours along the quantised gradient direction
    q = (np.round(ang / 45.0).astype(int)) % 4
    offs = {0: (0, 1), 1: (1, 1), 2: (1, 0), 3: (1, -1)}
    keep = np.zeros_like(mag, bool)
    for k, (dy, dx) in offs.items():
        a = np.roll(np.roll(mag, dy, 0), dx, 1)
        b = np.roll(np.roll(mag, -dy, 0), -dx, 1)
        keep |= (q == k) & (mag >= a) & (mag >= b)
    # noise-only gradient threshold (no percentile: a smeared edge has a LOW peak gradient R / L and must not be cut by content);
    # the edge's total rise is checked against C_MIN sigma later, which is what rejects noise
    thr = 3.0 * sigma / (2.0 * SMOOTH_S**2 + 1.0)
    keep &= mag > thr
    keep[:3, :] = keep[-3:, :] = keep[:, :3] = keep[:, -3:] = False
    ys, xs = np.nonzero(keep)
    order = np.argsort(-mag[ys, xs])
    ys, xs = ys[order], xs[order]
    # spatial thinning: at most one edge pixel per 3 x 3 cell, strongest first (neighbours on one edge are not independent), and at
    # most MAX_EDGES / N_BINS per orientation bin, so the strong unsmeared orientations cannot crowd out the weak smeared one
    width = 180.0 / N_BINS
    bins = (np.floor((ang[ys, xs] + width / 2) / width).astype(int)) % N_BINS
    per = MAX_EDGES // N_BINS
    seen, sel, cnt = set(), [], np.zeros(N_BINS, int)
    for i, (y, x) in enumerate(zip(ys, xs)):
        c = (y // 3, x // 3)
        if c not in seen and cnt[bins[i]] < per:
            seen.add(c)
            sel.append(i)
            cnt[bins[i]] += 1
    sel = np.array(sel, int)
    return ys[sel], xs[sel], ang[ys[sel], xs[sel]]


def ramp_widths(g, ys, xs, ang, sigma, reach):
    """ramp width W (px) and rise (DN) of each edge along its normal, out to +-reach px.
    The intensity profile along the normal is averaged over 5 parallel lines (+-2 px along the edge) to cut noise. The rise is the
    monotone stretch around the centre where the (lightly smoothed) slope stays above STOP_FRAC of its maximum; W is the 10-90 %
    rise distance over 0.8, which equals L for a linear ramp of width L and 3.2 sd for a Gaussian edge (noise-robust: positions of
    integral levels, not a slope peak). Censored edges (rise not finished inside reach) and weak ones (rise < C_MIN sigma) get nan."""
    t = np.arange(-reach, reach + STEP / 2, STEP)
    a = np.radians(ang)[:, None, None]
    s = np.arange(-2, 3)[None, :, None]  # offsets along the edge tangent
    py = ys[:, None, None] + t[None, None, :] * np.sin(a) + s * np.cos(a)
    px = xs[:, None, None] + t[None, None, :] * np.cos(a) - s * np.sin(a)
    prof = bilinear(g, py, px).mean(axis=1)  # (n, T)
    d = np.gradient(prof, STEP, axis=1)
    k = np.ones(5) / 5.0  # 2.5 px running mean of the slope, only to find where the rise ends
    ds = np.apply_along_axis(lambda v: np.convolve(v, k, 'same'), 1, d)
    c = len(t) // 2
    W = np.full(len(ys), np.nan)
    rise = np.zeros(len(ys))
    for i in range(len(ys)):
        di = ds[i]
        if di[c] <= 0:
            continue
        pk = di[max(0, c - 4) : c + 5].max()
        lo = c
        while lo > 0 and di[lo - 1] > STOP_FRAC * pk:
            lo -= 1
            pk = max(pk, di[lo])
        hi = c
        while hi < len(t) - 1 and di[hi + 1] > STOP_FRAC * pk:
            hi += 1
            pk = max(pk, di[hi])
        if lo == 0 or hi == len(t) - 1:
            continue  # censored
        seg = prof[i, lo : hi + 1]
        r = seg[-1] - seg[0]
        rise[i] = r
        if r < C_MIN * sigma:
            continue
        frac = (seg - seg[0]) / r
        t10 = np.interp(0.1, np.maximum.accumulate(frac), t[lo : hi + 1])
        t90 = np.interp(0.9, np.maximum.accumulate(frac), t[lo : hi + 1])
        W[i] = (t90 - t10) / 0.8
    return W, rise


def orientation_table(ang, W):
    """per orientation bin of the edge normal: centre (deg), n edges, low-quantile W (px)"""
    width = 180.0 / N_BINS
    b = (np.floor((ang + width / 2) / width).astype(int)) % N_BINS
    rows = []
    for k in range(N_BINS):
        w = W[(b == k) & np.isfinite(W)]
        rows.append((k * width, len(w), float(np.quantile(w, Q_LOW)) if len(w) >= MIN_EDGES else math.nan))
    return rows


def fit_smear(rows):
    """W^2(phi) = A + B cos 2phi + C sin 2phi over populated bins -> (L px, theta deg, w0 px, state)"""
    pts = [(phi, n, w) for phi, n, w in rows if n >= MIN_EDGES and np.isfinite(w)]
    if len(pts) < 3:
        return math.nan, math.nan, math.nan, 'undecidable'
    phi = np.radians([p[0] for p in pts])
    y = (
        np.array([p[2] for p in pts]) ** 2 - (3.2 * SMOOTH_S) ** 2
    )  # remove the pre-smoothing (Gaussian: W = 3.2 sd), quadrature
    wt = np.sqrt([p[1] for p in pts])
    X = np.stack([np.ones_like(phi), np.cos(2 * phi), np.sin(2 * phi)], 1)
    A, B, C = np.linalg.lstsq(X * wt[:, None], y * wt, rcond=None)[0]
    R = math.hypot(B, C)
    L = math.sqrt(2.0 * R)
    theta = (math.degrees(math.atan2(C, B)) / 2.0) % 180.0
    w0 = math.sqrt(max(A - R, 0.0))
    have = [p[0] for p in pts]
    near = lambda a: min(min(abs(h - a) % 180.0, 180.0 - abs(h - a) % 180.0) for h in have)  # noqa: E731
    if near(theta) > COVER_DEG or near(theta + 90.0) > COVER_DEG:
        return L, theta, w0, 'undecidable'
    return (0.0 if L < L_FLOOR else L), theta, w0, 'ok'


def smear_length(gray, reach=None, boot=0, rng=None):
    """one-frame smear estimate of a grey box (float or uint8, full-res px). -> dict(L, theta, w0, state, n_edges, bins, L_se)"""
    g0 = np.asarray(gray, float)
    sigma = noise_sigma(g0)
    g = gauss_blur(g0, SMOOTH_S)
    reach = reach or int(min(160, max(24, min(g.shape) // 3)))
    ys, xs, ang = edge_pixels(g, sigma)
    if len(ys) == 0:
        return dict(
            L=math.nan, theta=math.nan, w0=math.nan, state='undecidable', n_edges=0, bins=[], L_se=math.nan, sigma=sigma
        )
    W, _rise = ramp_widths(g, ys, xs, ang, sigma, reach)
    rows = orientation_table(ang, W)
    L, th, w0, st = fit_smear(rows)
    se = math.nan
    if boot and st == 'ok':
        rng = rng or np.random.default_rng(0)
        Ls = []
        for _ in range(boot):
            i = rng.integers(0, len(W), len(W))
            Lb, _t, _w, sb = fit_smear(orientation_table(ang[i], W[i]))
            if np.isfinite(Lb):
                Ls.append(Lb)
        se = float(np.std(Ls)) if Ls else math.nan
    return dict(L=L, theta=th, w0=w0, state=st, n_edges=int(np.isfinite(W).sum()), bins=rows, L_se=se, sigma=sigma)


# ---------------------------------------------------------------- synthetic test
def scene(n=384, kind='shapes', rng=None):
    """a static scene in DN: 'shapes' (random discs and rectangles at several orientations), 'lines' (thin parallel bars, comb-like)"""
    rng = rng or np.random.default_rng(1)
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    img = np.full((n, n), 60.0)
    if kind == 'shapes':
        for _ in range(40):
            cy, cx, r = rng.uniform(0, n), rng.uniform(0, n), rng.uniform(8, 50)
            if rng.random() < 0.5:
                img[(yy - cy) ** 2 + (xx - cx) ** 2 < r * r] = rng.uniform(20, 220)
            else:
                a = rng.uniform(0, np.pi)
                u = (xx - cx) * np.cos(a) + (yy - cy) * np.sin(a)
                v = -(xx - cx) * np.sin(a) + (yy - cy) * np.cos(a)
                img[(np.abs(u) < r) & (np.abs(v) < r * rng.uniform(0.2, 1.0))] = rng.uniform(20, 220)
    else:  # vertical bars 6 px wide every 18 px
        img[(xx % 18) < 6] = 200.0
    return img


def blur_fft(img, sd, L, theta_deg):
    """Gaussian PSF (sd px) then a box of length L along theta, in the Fourier domain (periodic; the test crops the border)"""
    n0, n1 = img.shape
    fy = np.fft.fftfreq(n0)[:, None]
    fx = np.fft.fftfreq(n1)[None, :]
    H = np.exp(-2 * (np.pi * sd) ** 2 * (fx**2 + fy**2))
    if L > 0:
        u = fx * math.cos(math.radians(theta_deg)) + fy * math.sin(math.radians(theta_deg))
        H = H * np.sinc(u * L)  # np.sinc(x) = sin(pi x) / (pi x): the box of length L
    return np.real(np.fft.ifft2(np.fft.fft2(img) * H))


def noisy(img, gain=0.5, read=2.0, rng=None):
    """Poisson-Gaussian noise: var = gain * signal + read^2 (DN)"""
    rng = rng or np.random.default_rng(2)
    return img + rng.normal(0, 1, img.shape) * np.sqrt(np.maximum(gain * img, 0) + read**2)


def _test():
    import time

    rng = np.random.default_rng(7)
    print(
        'synthetic: shapes 448 px scene, cropped 384 px box, Gaussian sd 1.0 px + box L along theta, Poisson-Gaussian noise'
    )
    print(' L_true theta_true |  L_est  theta_est  w0   state   (n edges)  ms')
    for L in (0, 6, 12, 24, 48, 96):
        for th in (0, 45, 100):
            img = scene(448, 'shapes', rng)
            b = noisy(blur_fft(img, 1.0, L, th), rng=rng)[32:-32, 32:-32]
            t0 = time.perf_counter()
            r = smear_length(b)
            ms = (time.perf_counter() - t0) * 1000
            print(
                f' {L:5d} {th:9d}      | {r["L"]:6.1f} {r["theta"]:8.1f} {r["w0"]:5.2f}  {r["state"]:11s} ({r["n_edges"]:4d}) {ms:6.0f}'
            )
    print(
        'lines (vertical 6 px bars, period 18): static sharp, defocused (sd 4), smear across (L 12, theta 0), along (L 40, theta 90)'
    )
    for name, sd, L, th in (
        ('sharp', 1.0, 0, 0),
        ('defocused', 4.0, 0, 0),
        ('across L12', 1.0, 12, 0),
        ('along L40', 1.0, 40, 90),
    ):
        b = noisy(blur_fft(scene(448, 'lines'), sd, L, th), rng=rng)[32:-32, 32:-32]
        r = smear_length(b)
        print(f'   {name:11s} L {r["L"]:6.1f} theta {r["theta"]:6.1f} w0 {r["w0"]:5.2f} state {r["state"]}')


if __name__ == '__main__':
    _test()
