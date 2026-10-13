# PROTOTYPE, not runtime code.
"""View pass for the experimental RAW view: light chroma noise reduction, very light luma noise reduction and a mild,
noise-cored unsharp mask, applied to the RGB8 output of the crxfast render (after the tone LUT, before the JPEG encode).

Why on the RGB8 output (gamma-encoded, 0..255):
  - the sRGB gamma roughly stabilises shot noise (sigma_lin ~ sqrt(x), slope of x^(1/2.4) ~ x^-0.58, so the noise in
    the output is almost flat over mid tones), so one noise scale s per frame is a fair model, and thresholds in
    8-bit units mean the same thing in shadows and mid tones;
  - it is the image the user sees, and the JPEG encoder sees: the pass only has to look natural there;
  - in C++ it becomes a second band-parallel phase over the finished RGB8 frame: halo rows come from neighbouring
    bands that are already rendered, so no mosaic rows are recomputed (the fused render+encode lesson of the perf note).

Observation model (per output pixel, 8-bit units):
  Y_obs = Y + n_Y,  C_obs = C + n_C,   n_Y ~ s, n_C ~ s_C (correlated over ~3-5 px by the Malvar-He-Cutler demosaic).
  s comes from the frame (robust high-pass scale of Y, estimate_noise_scale), not from a body table.

Pass, in JPEG full-range YCbCr (BT.601, the space the JPEG encoder uses anyway):
  1. Chroma NR: guided filter (He, Sun, Tang 2010/2013) of Cb and Cr with Y as the guide, on the 2 x 2 mean
     (half-resolution) image, upsampled bilinearly. Flat areas: a -> 0, output = box mean of chroma (noise variance down
     by ~1/(2r+1)^2 per box pass). Luma edges: a = cov(Y, C) / (var Y + eps), chroma follows the luma edge, so colour
     does not bleed across it. Half resolution is free in quality: the JPEG is 4:2:0, it keeps chroma at half
     resolution anyway.
  2. Luma NR (optional, off at low noise): self-guided filter of Y, radius 1, eps = (k s)^2, blended by w. Removes only
     the part of the 3 x 3 local variance that is below the noise level; detail with local std >> k s passes.
  3. Sharpening: unsharp mask on Y, Gaussian sigma_u (output px), amount A, with soft coring of the detail band
     d' = d * d^2 / (d^2 + (t s)^2), so noise-level detail (|d| < t s) is barely amplified, real edges get the full
     gain. Linear part: H(f) = 1 + A (1 - exp(-2 pi^2 sigma_u^2 f^2)): gain rises with frequency, so it multiplies the
     high-band energy of an in-focus frame more than that of a defocused one (it cannot create a band that is not
     there; it widens, not narrows, the sharp/soft ratio of high-band energy).
  4. Optional halo clamp: Y' limited to [min 3x3 - h, max 3x3 + h] of the pre-sharpening Y.

numpy only. Run this file to see the synthetic test (known blur, Poisson-Gaussian-like noise).
"""

import numpy as np

# ---------------------------------------------------------------- colour space (JPEG full-range BT.601)


def rgb_to_ycc(rgb8):
    """RGB8 (h, w, 3) -> float32 Y, Cb, Cr in 0..255 (Cb, Cr centred on 0, not 128)"""
    f = rgb8.astype(np.float32)
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = -0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 0.5 * r - 0.418688 * g - 0.081312 * b
    return y, cb, cr


def ycc_to_rgb8(y, cb, cr):
    r = y + 1.402 * cr
    g = y - 0.344136 * cb - 0.714136 * cr
    b = y + 1.772 * cb
    out = np.stack([r, g, b], -1)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- separable building blocks


def box(a, r):
    """mean over a (2r+1) x (2r+1) window, edges replicated. Separable running sums: 2 adds per pixel per axis,
    independent of r (the C++ form keeps one running sum per column for the vertical pass)."""
    if r <= 0:
        return a.astype(np.float32, copy=True)
    p = np.pad(a.astype(np.float64), r, mode='edge')
    c = np.cumsum(p, 0)
    c = np.concatenate([np.zeros((1, c.shape[1])), c], 0)
    v = c[2 * r + 1 :] - c[: -2 * r - 1]  # vertical sums, shape (h, w + 2r)
    c = np.cumsum(v, 1)
    c = np.concatenate([np.zeros((c.shape[0], 1)), c], 1)
    h = c[:, 2 * r + 1 :] - c[:, : -2 * r - 1]
    return (h / (2 * r + 1) ** 2).astype(np.float32)


def gauss_taps(sigma, radius=None):
    radius = int(np.ceil(2.5 * sigma)) if radius is None else radius
    x = np.arange(-radius, radius + 1, dtype=np.float64)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    return (k / k.sum()).astype(np.float32)


def sep_conv(a, taps):
    """separable convolution with symmetric taps, edges replicated"""
    r = len(taps) // 2
    p = np.pad(a, ((r, r), (0, 0)), mode='edge')
    v = sum(taps[i] * p[i : i + a.shape[0]] for i in range(len(taps)))
    p = np.pad(v, ((0, 0), (r, r)), mode='edge')
    return sum(taps[i] * p[:, i : i + a.shape[1]] for i in range(len(taps))).astype(np.float32)


# ---------------------------------------------------------------- noise scale from the frame


def estimate_noise_scale(y, step=8):
    """robust std (8-bit units) of white-ish luma noise: r = Y - mean of the 4 neighbours at distance 2 (distance 2
    skips the strongest demosaic correlation), on every step-th row; MAD -> sigma with the Gaussian factor and the
    filter gain sqrt(1 + 4/16) = 1.118 for white noise. Scene detail fattens the tail, not the median, on frames whose
    background is mostly smooth (the bird case); a textured full frame reads high (stated risk)."""
    rows = y[2:-2:step]
    yy = y
    idx = np.arange(2, y.shape[0] - 2, step)
    up, dn = yy[idx - 2], yy[idx + 2]
    c = rows[:, 2:-2]
    nb = 0.25 * (up[:, 2:-2] + dn[:, 2:-2] + rows[:, :-4] + rows[:, 4:])
    r = (c - nb).ravel()
    keep = (c.ravel() > 8) & (c.ravel() < 247)  # skip clipped black and white
    r = r[keep]
    return float(1.4826 * np.median(np.abs(r - np.median(r))) / 1.118)


# ---------------------------------------------------------------- the pass


def guided_filter(guide, src, r, eps):
    """He et al. guided filter, box radius r, regulariser eps (guide units squared)"""
    mI, mp = box(guide, r), box(src, r)
    cov = box(guide * src, r) - mI * mp
    var = box(guide * guide, r) - mI * mI
    a = cov / (var + eps)
    b = mp - a * mI
    return box(a, r) * guide + box(b, r)


def guided_filter_fast(guide, src, r, eps):
    """fast guided filter (He and Sun 2015, arXiv:1505.00996): the box statistics and the coefficients a, b on the
    2 x 2 subsampled grid (radius r there), a and b upsampled bilinearly, q = A guide + B on the input grid. Edges
    still come from the full guide; the cost of the box passes drops 4x."""
    gs, ss = half(guide), half(src)
    mI, mp = box(gs, r), box(ss, r)
    cov = box(gs * ss, r) - mI * mp
    var = box(gs * gs, r) - mI * mI
    a = cov / (var + eps)
    b = mp - a * mI
    A, B = up2(box(a, r), guide.shape), up2(box(b, r), guide.shape)
    return A * guide + B


def half(a):
    """2 x 2 mean (odd edge row / column dropped then restored by the upsample)"""
    h, w = a.shape[0] // 2 * 2, a.shape[1] // 2 * 2
    a = a[:h, :w]
    return 0.25 * (a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2])


def up2(a, shape):
    """bilinear x2 upsample of a 2x2-mean image back to shape (sample centres at 0.5 + 2i of the full grid)"""
    H, W = shape
    ys = (np.arange(H) - 0.5) / 2.0
    xs = (np.arange(W) - 0.5) / 2.0
    y0 = np.clip(np.floor(ys).astype(int), 0, a.shape[0] - 1)
    x0 = np.clip(np.floor(xs).astype(int), 0, a.shape[1] - 1)
    y1 = np.clip(y0 + 1, 0, a.shape[0] - 1)
    x1 = np.clip(x0 + 1, 0, a.shape[1] - 1)
    fy = np.clip(ys - np.floor(ys), 0, 1)[:, None].astype(np.float32)
    fx = np.clip(xs - np.floor(xs), 0, 1)[None, :].astype(np.float32)
    top = a[y0][:, x0] * (1 - fx) + a[y0][:, x1] * fx
    bot = a[y1][:, x0] * (1 - fx) + a[y1][:, x1] * fx
    return (top * (1 - fy) + bot * fy).astype(np.float32)


def s_from_iso(iso):
    """fallback luma noise scale (8-bit, flat mid tones) from ISO, fitted on six R5 Mark II testset frames
    (ISO 400-12800, full decode, current tone LUT): s = 1.8 (ISO / 400) ^ 0.53. Body- and tone-specific: use it only
    where the frame estimate is not available (the pruned decode has no high band to measure it from)."""
    return 1.8 * (max(iso, 100) / 400.0) ** 0.53


def params_for(s, pruned=False):
    """pass parameters from the frame's luma noise scale s (8-bit units, flat mid tones of the RGB8 render).
    c_r: chroma guided-filter box radius (quarter-grid px with c_fast, else half-res px); c_eps_k: eps = (c_eps_k s)^2;
    l_w: luma NR blend weight (self-guided filter radius 1, eps = (l_k s)^2); u_sigma (px), u_amount, u_t: cored USM.
    Chosen on the 2026-10-12 sweep (notes/2026-10-12-raw-view-denoise-sharpen.md)."""
    p = dict(
        c_fast=True,  # fast guided filter: statistics on the quarter grid (equal noise to half-res r 3, 4x cheaper)
        c_r=1 if s < 5.0 else 2,  # quarter-grid px (r 1 ~ 12 x 12 sensor px box, r 2 ~ 20 x 20)
        c_eps_k=3.0,
        l_w=0.0 if s < 3.0 else 0.25,
        l_k=1.0,
        u_sigma=0.8,
        u_amount=0.5,
        u_t=2.0,
        halo_h=None,
    )
    if pruned:
        p['l_w'] = 0.0  # the pruned decode has little high-band luma noise left
        p['u_amount'] = 0.0  # sharpening a band-limited image only adds ringing on the wavelet edges
    return p


def view_pass(rgb8, s=None, p=None, pruned=False, return_parts=False):
    """apply the pass to an RGB8 image; s: luma noise scale (estimated from the image when None)"""
    y, cb, cr = rgb_to_ycc(rgb8)
    if s is None:
        s = estimate_noise_scale(y)
    p = params_for(s, pruned) if p is None else p
    # 1. chroma NR at half resolution, guided by luma
    if p['c_r'] > 0:
        yh = half(y)
        eps = (p['c_eps_k'] * max(s, 0.5)) ** 2
        gf = guided_filter_fast if p.get('c_fast') else guided_filter
        cbh = gf(yh, half(cb), p['c_r'], eps)
        crh = gf(yh, half(cr), p['c_r'], eps)
        # replace only the low-pass chroma: keep the full-res chroma detail above what the half grid holds
        cb = up2(cbh, y.shape)  # the JPEG keeps chroma at half resolution (4:2:0) anyway
        cr = up2(crh, y.shape)
    # 2. very light luma NR (self-guided, radius 1)
    y0 = y
    if p['l_w'] > 0:
        yd = guided_filter(y, y, 1, (p['l_k'] * s) ** 2)
        y = y + p['l_w'] * (yd - y)
    # 3. cored unsharp mask
    if p['u_amount'] > 0:
        d = y - sep_conv(y, gauss_taps(p['u_sigma'], 2))
        th = (p['u_t'] * max(s, 0.5)) ** 2
        d = d * (d * d) / (d * d + th + 1e-12)
        y = y + p['u_amount'] * d
        if p['halo_h'] is not None:
            from numpy.lib.stride_tricks import sliding_window_view as swv

            pp = np.pad(y0, 1, mode='edge')
            w = swv(pp, (3, 3))
            y = np.clip(y, w.min((-1, -2)) - p['halo_h'], w.max((-1, -2)) + p['halo_h'])
    out = ycc_to_rgb8(y, cb, cr)
    return (out, s, p) if return_parts else out


# ---------------------------------------------------------------- synthetic test


def _erf(x):
    # Abramowitz-Stegun 7.1.26 (|err| < 1.5e-7), numpy has no erf
    s = np.sign(x)
    x = np.abs(x)
    t = 1 / (1 + 0.3275911 * x)
    y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413061) * t - 0.284496736) * t + 0.254829592) * t * np.exp(
        -x * x
    )
    return s * y


def synth_edge(sigma_px, lo=60.0, hi=180.0, n=256, angle_deg=5.0, noise=0.0, chroma_noise=0.0, corr=1.2, seed=0):
    """slanted grey edge (RGB8), Gaussian blur sigma_px, plus luma and chroma noise low-passed by a Gaussian of
    sigma corr px (stands in for the demosaic correlation), amplitudes are the std after filtering (8-bit)"""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float64)
    a = np.deg2rad(angle_deg)
    d = (xx - n / 2) * np.cos(a) + (yy - n / 2) * np.sin(a)
    Y = lo + (hi - lo) * 0.5 * (1 + _erf(d / (np.sqrt(2) * sigma_px)))

    def cnoise(amp):
        if amp <= 0:
            return 0.0
        z = sep_conv(rng.standard_normal((n, n)).astype(np.float32), gauss_taps(corr))
        return amp * z / z.std()

    Yn = Y + cnoise(noise)
    Cb, Cr = cnoise(chroma_noise), cnoise(chroma_noise)
    return ycc_to_rgb8(Yn.astype(np.float32), np.float32(Cb) + 0 * Yn, np.float32(Cr) + 0 * Yn), Y


def edge_width_1090(img_y, angle_deg=5.0):
    """10-90 % rise (px) of the edge-normal profile, averaged along the edge (noise averages out), via the
    projected-distance binning of the slanted-edge method (bins of 0.25 px)"""
    n = img_y.shape[0]
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float64)
    a = np.deg2rad(angle_deg)
    d = (xx - n / 2) * np.cos(a) + (yy - n / 2) * np.sin(a)
    m = (np.abs(yy - n / 2) < n / 2 - 8) & (np.abs(d) < 12)
    bins = np.round(d[m] * 4).astype(int)
    v = img_y[m]
    ks = np.unique(bins)
    prof = np.array([v[bins == k].mean() for k in ks])
    x = ks / 4.0
    lo, hi = prof[:8].mean(), prof[-8:].mean()
    p = (prof - lo) / (hi - lo)

    # first crossings from the centre outwards, linear interpolation
    def cross(level):
        i = np.argmax(p >= level)
        return x[i - 1] + (level - p[i - 1]) / (p[i] - p[i - 1]) * (x[i] - x[i - 1])

    over = (prof.max() - hi) / (hi - lo)
    return cross(0.9) - cross(0.1), over


def synth_grating(f_cyc, amp, n=256, noise=0.0, seed=1):
    """low-contrast sinusoid (fine texture) at f cycles/px, amplitude amp (8-bit), on grey 120, plus noise"""
    rng = np.random.default_rng(seed)
    xx = np.arange(n)[None, :].repeat(n, 0).astype(np.float64)
    Y = 120 + amp * np.sin(2 * np.pi * f_cyc * xx)
    z = sep_conv(rng.standard_normal((n, n)).astype(np.float32), gauss_taps(0.6))
    Yn = Y + noise * z / z.std()
    zero = np.zeros_like(Yn, dtype=np.float32)
    return ycc_to_rgb8(Yn.astype(np.float32), zero, zero), Y


def grating_amp(y, f_cyc):
    """amplitude of the f component (projection on sin / cos along x, averaged over rows)"""
    n = y.shape[1]
    x = np.arange(n)
    s, c = np.sin(2 * np.pi * f_cyc * x), np.cos(2 * np.pi * f_cyc * x)
    m = y[16:-16, 16:-16] - y[16:-16, 16:-16].mean()
    xs, xc = s[16:-16], c[16:-16]
    return float(2 * np.hypot((m * xs).mean(), (m * xc).mean()))


if __name__ == '__main__':
    print('noise-scale estimator on pure correlated noise (true luma std, read):')
    for amp in (1.0, 2.0, 4.0, 8.0):
        img, _ = synth_edge(1.0, noise=amp, n=512, seed=3)
        y, _, _ = rgb_to_ycc(img)
        flat = y[:, :150]
        print(f'  amp {amp:4.1f}: estimate {estimate_noise_scale(flat):5.2f}')
    print('edge 10-90 width (px) and overshoot, before -> after the pass, per noise level and blur:')
    for s_noise in (1.0, 3.0, 6.0):
        for sig in (0.7, 1.0, 1.4, 2.0, 3.0):
            ws = []
            for seed in range(4):
                img, _ = synth_edge(sig, noise=s_noise, chroma_noise=1.5 * s_noise, seed=seed)
                y0, _, _ = rgb_to_ycc(img)
                out = view_pass(img, s=s_noise)
                y1, _, _ = rgb_to_ycc(out)
                ws.append((*edge_width_1090(y0), *edge_width_1090(y1)))
            w = np.mean(ws, 0)
            print(
                f'  s {s_noise:3.1f} sigma {sig:3.1f}: width {w[0]:5.2f} -> {w[2]:5.2f}'
                f' (ratio {w[2] / w[0]:4.2f}), overshoot {w[1]:5.3f} -> {w[3]:5.3f}'
            )
    print('fine texture amplitude kept (after / before) at f cycles/px, amp 3 levels:')
    for s_noise in (1.0, 3.0, 6.0):
        row = []
        for f in (0.05, 0.1, 0.2, 0.3):
            img, _ = synth_grating(f, 3.0, noise=s_noise)
            y0, _, _ = rgb_to_ycc(img)
            y1, _, _ = rgb_to_ycc(view_pass(img, s=s_noise))
            row.append(grating_amp(y1, f) / grating_amp(y0, f))
        print(f'  s {s_noise:3.1f}: ' + ', '.join(f'f {f}: {v:4.2f}' for f, v in zip((0.05, 0.1, 0.2, 0.3), row)))
