# PROTOTYPE, not runtime code.
"""Smear Ellipse (proposed): motion length, direction and isotropic blur from per-orientation RAW edge widths.

Idea
----
A straight edge blurred by any PSF stays a straight edge with the same orientation. Its 1-D profile along the edge
normal n is the step convolved with the projection of the PSF onto n. For an isotropic blur (defocus, lens, OLPF,
pixel aperture) of Gaussian-equivalent sigma s plus a uniform linear smear of length L along the unit vector u, that
projection has variance

    s_n^2 = s^2 + (L^2 / 12) * cos^2(phi - u)          (phi = angle of the edge normal)
          = m + b cos(2 phi) + c sin(2 phi),
    m = s^2 + L^2 / 24,  R = hypot(b, c) = L^2 / 24,  u = atan2(c, b) / 2.

So the per-orientation squared edge width is an ellipse in phi: the major axis lies along the smear, the minor axis
is the isotropic blur s (defocus is isotropic and only moves m), and L = sqrt(24 R). The variance of a box of length
ell is ell^2 / 12; the cross-gradient energy of a box-blurred step is within about 2 % of that of a Gaussian step of
the same variance (1 / ell vs 0.977 / ell at scale 0), so the Gaussian step model of RAW Edge Width carries over.

Per-orientation widths come from the RAW Edge Width machinery (field/rawedge.py): cross-gradient energies of the two
green planes (independent noise, so the products hold signal only) at several scales, summed over a confirmed edge
band, here split into K orientation bins by the edge normal, then the scale ratio inverted per bin through a table
made by the same pipeline on noise-free synthetic scenes (as RAW Edge Width's CAL_L1 table: the half-res sampling
and the finite band make the analytic model read sharp edges too sharp). A block jackknife gives the standard
errors; a weighted least-squares fit of s_k^2 against phi_k gives (m, b, c), hence L, u and s.

Units: half px = one Bayer-plane sample = 2 sensor px. Reported L and s in sensor px. Signal in DN above black.
Assumptions (stated, not measured): R5 Mark II-like noise var = a m + b with a = 2.63 ISO/1000 and the measured b_G
per ISO (KNOWLEDGE section 4); G1 at sensor (2i, 2j), G2 at (2i+1, 2j+1); no OLPF in the synthetic scene (its sigma
would add to s only); steps only (the p guard of RAW Edge Width is left out); bins at their centre angles; the
calibration table is made on the same kind of scene (blobs) it is tested on, which flatters the absolute widths.

Run: .venv/bin/python notes/eagle/proto/2026-10-11-smear-ellipse.py   (numpy only; a few minutes)
"""

import math

import numpy as np

# ----------------------------------------------------------------------------------------------------------------
# Synthetic scene, optics and sensor
# ----------------------------------------------------------------------------------------------------------------

SUPER = 4  # supersampling of the rendered scene per sensor px
B_G = {1600: 153.0, 6400: 1970.0, 12800: 7807.0}  # R5 Mark II green read variance, DN^2 (KNOWLEDGE section 4)


def shot_slope(iso):
    """R5 Mark II green shot slope a (a / (ISO/1000) = 2.63, KNOWLEDGE section 4)"""
    return 2.63 * iso / 1000.0


def render_scene(n_sensor, rng, kind='blobs', level=600.0, contrast=350.0):
    """scene radiance on a grid of n_sensor * SUPER fine px, DN above black.

    kind 'blobs': random filled ellipses (edges at every orientation, like a bird's outline, eye and feather groups).
    kind 'bars':  straight bars, all within 15 deg of horizontal (an anisotropic scene: twigs, grass, wing bars)."""
    n = n_sensor * SUPER
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    img = np.full((n, n), level)
    if kind == 'blobs':
        for _ in range(30):
            cy, cx = rng.uniform(0, n, 2)
            ay, ax = rng.uniform(8, 70, 2) * SUPER  # semi-axes, fine px
            th = rng.uniform(0, math.pi)
            dy, dx = yy - cy, xx - cx
            r1 = (dx * math.cos(th) + dy * math.sin(th)) / ax
            r2 = (-dx * math.sin(th) + dy * math.cos(th)) / ay
            img[r1**2 + r2**2 <= 1] = level + rng.uniform(-contrast, contrast)
    elif kind == 'bars':
        for _ in range(14):
            th = rng.uniform(-15, 15) * math.pi / 180  # bar direction near horizontal: normals near vertical
            c0 = rng.uniform(0, n)
            w = rng.uniform(6, 30) * SUPER
            d = -(xx - n / 2) * math.sin(th) + (yy - c0) * math.cos(th)
            img[np.abs(d) <= w / 2] = level + rng.uniform(-contrast, contrast)
    return np.maximum(img, 1.0)


def optics_otf(n_fine, s_sensor, L_sensor, u_rad):
    """OTF on the fine grid: isotropic Gaussian (sigma s) times a uniform linear smear of length L along u.
    u is the angle of the motion vector in image coordinates (x = column, y = row)."""
    f = np.fft.fftfreq(n_fine)  # cycles per fine px
    fy, fx = np.meshgrid(f, f, indexing='ij')
    s = s_sensor * SUPER
    L = L_sensor * SUPER
    gauss = np.exp(-2 * math.pi**2 * s**2 * (fx**2 + fy**2))
    smear = np.sinc(L * (fx * math.cos(u_rad) + fy * math.sin(u_rad)))  # np.sinc = sin(pi x) / (pi x)
    return gauss * smear


def clean_planes(scene, s_sensor, L_sensor, u_rad):
    """blur the scene, integrate over the pixel aperture (SUPER x SUPER box, 100 % fill), sample G1 and G2"""
    n = scene.shape[0]
    blurred = np.real(np.fft.ifft2(np.fft.fft2(scene) * optics_otf(n, s_sensor, L_sensor, u_rad)))
    ns = n // SUPER
    sensor = blurred.reshape(ns, SUPER, ns, SUPER).mean(axis=(1, 3))
    return sensor[0::2, 0::2], sensor[1::2, 1::2]


def sensor_planes(scene, s_sensor, L_sensor, u_rad, iso, rng):
    """clean planes plus Poisson-Gaussian noise var = a m + b (normal approximation). Returns (G1, G2, a, b)."""
    a, b = shot_slope(iso), B_G[iso]
    planes = []
    for clean in clean_planes(scene, s_sensor, L_sensor, u_rad):
        var = a * np.maximum(clean, 0) + b
        planes.append(clean + np.sqrt(var) * rng.standard_normal(clean.shape))
    return planes[0], planes[1], a, b


# ----------------------------------------------------------------------------------------------------------------
# Estimator
# ----------------------------------------------------------------------------------------------------------------

SCALES = (0.6, 1.2, 2.4, 4.8, 7.2)  # half px: the energy ratio across these scales gives the width per orientation
SD = 2.4  # detection scale, half px: coarse, so a long smear does not hide the edges it widens (KNOWLEDGE 5d)
Z_DET = 5.0  # cross-gradient z of a core pixel at SD
COS_MIN = 0.87  # G1/G2 gradient direction agreement of a core pixel
BAND = 12  # half px dilation of the core: the band must hold the gradient energy of a smeared edge at coarse scales
RHO = 3.0  # half px smoothing of the structure tensor that sets each band pixel's normal angle
K_BINS = 8  # orientation bins over [0, pi)
BLOCK = 16  # half px jackknife block
MARGIN = 16  # half px left out at the window border (periodic FFT wrap and kernel support)
VAR_FLOOR = 0.01  # sensor px^4: floor of a bin's jackknife variance of s^2 (a bin at the table end has variance 0)
G2_SHIFT = (0.5, 0.5)  # G2 sample positions relative to G1, (row, col) half px


def fourier_filter(P, sigma, order, shift=(0.0, 0.0)):
    """Gaussian smoothing (order None) or gradient (order 'y'/'x') of plane P at scale sigma (half px), evaluated at
    positions offset by -shift from P's own samples (brings G2 onto the G1 grid). Periodic boundaries."""
    n0, n1 = P.shape
    fy = np.fft.fftfreq(n0)[:, None]
    fx = np.fft.fftfreq(n1)[None, :]
    H = np.exp(-2 * math.pi**2 * sigma**2 * (fx**2 + fy**2))
    H = H * np.exp(-2j * math.pi * (fy * shift[0] + fx * shift[1]))
    if order == 'y':
        H = H * (2j * math.pi * fy)
    elif order == 'x':
        H = H * (2j * math.pi * fx)
    return np.real(np.fft.ifft2(np.fft.fft2(P) * H))


def gradients(P, sigma, shift):
    return fourier_filter(P, sigma, 'y', shift), fourier_filter(P, sigma, 'x', shift)


def dilate(mask, r):
    """square dilation by r px (readable, not fast)"""
    out = mask.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out |= np.roll(np.roll(mask, dy, 0), dx, 1)
    return out


def edge_band(G1, G2, a, b, m_planes=None):
    """confirmed edge core at the coarse detection scale and its band. The null of the cross product g1 . g2 of two
    independent noise gradients has mean 0 and sd sqrt(2) v, v = noise var * integral (d/dx G_sigma)^2 =
    var / (8 pi sigma^4) per component (continuous approximation, close for sigma >= 1 half px).
    m_planes: planes used for the local mean of the noise model (the table pass gives the clean planes)."""
    g1y, g1x = gradients(G1, SD, (0, 0))
    g2y, g2x = gradients(G2, SD, G2_SHIFT)
    M1, M2 = m_planes if m_planes is not None else (G1, G2)
    m = np.maximum(0.5 * (fourier_filter(M1, 2.0, None) + fourier_filter(M2, 2.0, None, G2_SHIFT)), 0)
    v = (a * m + b) / (8 * math.pi * SD**4)
    e = g1y * g2y + g1x * g2x
    z = e / (math.sqrt(2) * v)
    cos = e / np.maximum(np.hypot(g1y, g1x) * np.hypot(g2y, g2x), 1e-12)
    core = (z >= Z_DET) & (cos >= COS_MIN)
    inside = np.zeros_like(core)
    inside[MARGIN:-MARGIN, MARGIN:-MARGIN] = True
    core &= inside
    band = dilate(core, BAND) & inside
    return core, band


def normal_angle(G1, G2):
    """edge-normal angle phi in [0, pi) per pixel from the cross structure tensor (noise-unbiased: products of G1 and
    G2 gradients), smoothed over RHO. phi = 0: the normal points along +x (a vertical edge)."""
    g1y, g1x = gradients(G1, 1.2, (0, 0))
    g2y, g2x = gradients(G2, 1.2, G2_SHIFT)
    jxx = fourier_filter(g1x * g2x, RHO, None)
    jyy = fourier_filter(g1y * g2y, RHO, None)
    jxy = fourier_filter(0.5 * (g1x * g2y + g1y * g2x), RHO, None)
    return np.mod(0.5 * np.arctan2(2 * jxy, jxx - jyy), math.pi)


def block_bin_sums(G1, G2, band, phi):
    """S[block, bin, scale] = sum over band pixels of the cross-gradient energy g1 . g2 at each scale."""
    energies = []
    for sig in SCALES:
        g1y, g1x = gradients(G1, sig, (0, 0))
        g2y, g2x = gradients(G2, sig, G2_SHIFT)
        energies.append(g1y * g2y + g1x * g2x)
    bins = np.minimum((phi / math.pi * K_BINS).astype(int), K_BINS - 1)
    H, W = band.shape
    rows = []
    for i0 in range(0, H, BLOCK):
        for j0 in range(0, W, BLOCK):
            bm = band[i0 : i0 + BLOCK, j0 : j0 + BLOCK]
            if not bm.any():
                continue
            bb = bins[i0 : i0 + BLOCK, j0 : j0 + BLOCK]
            S = np.zeros((K_BINS, len(SCALES)))
            for k in range(K_BINS):
                sel = bm & (bb == k)
                if sel.any():
                    for j, e in enumerate(energies):
                        S[k, j] = e[i0 : i0 + BLOCK, j0 : j0 + BLOCK][sel].sum()
            rows.append(S)
    return np.array(rows)


# Calibration table: log energies per scale of noise-free scenes blurred by a known isotropic s (sensor px), through
# the same band and sums. Built once at import time from three blob scenes (about 30 s).
S_TABLE = np.exp(np.linspace(math.log(0.3), math.log(16.0), 22))  # sensor px


def _build_table():
    rows = []
    for s in S_TABLE:
        acc = np.zeros(len(SCALES))
        for seed in (101, 102, 103):
            scene = render_scene(384, np.random.default_rng(seed))
            C1, C2 = clean_planes(scene, s, 0.0, 0.0)
            _, band = edge_band(C1, C2, shot_slope(1600), B_G[1600], (C1, C2))  # mask as at ISO 1600
            S = block_bin_sums(C1, C2, band, np.zeros_like(C1))  # orientation irrelevant here: everything in bin 0
            acc += S.sum(axis=(0, 1))
        rows.append(np.log(acc))
    return np.array(rows)  # (len(S_TABLE), len(SCALES))


S_GRID = np.exp(np.linspace(math.log(S_TABLE[0]), math.log(S_TABLE[-1]), 400))  # sensor px, fine solve grid
_MODEL_SHAPE = None


def model_shape():
    """table log energies interpolated in log s onto S_GRID: (grid, scales)"""
    global _MODEL_SHAPE
    if _MODEL_SHAPE is None:
        T = _build_table()
        _MODEL_SHAPE = np.stack(
            [np.interp(np.log(S_GRID), np.log(S_TABLE), T[:, j]) for j in range(len(SCALES))], axis=1
        )
    return _MODEL_SHAPE


def width_from_energies(E):
    """Gaussian-equivalent width s (sensor px) of steps whose cross-gradient energies at SCALES are E, by least
    squares in log energy against the table shape (the overall level A is eliminated in closed form).
    None when any energy is not positive (noise dominates the bin)."""
    if np.any(E <= 0):
        return None
    resid = np.log(E)[None, :] - model_shape()
    resid -= resid.mean(axis=1, keepdims=True)  # closed-form log A
    return S_GRID[np.argmin(np.sum(resid**2, axis=1))]


def per_bin_widths(S):
    """s_k^2 (sensor px^2) per orientation bin and its block-jackknife variance. Bins with no solve get NaN."""
    nb = S.shape[0]
    tot = S.sum(axis=0)
    s2 = np.full(K_BINS, np.nan)
    var = np.full(K_BINS, np.nan)
    for k in range(K_BINS):
        w = width_from_energies(tot[k])
        if w is None:
            continue
        loo = []
        for i in range(nb):
            wi = width_from_energies(tot[k] - S[i, k])
            loo.append((wi if wi is not None else w) ** 2)
        loo = np.array(loo)
        s2[k] = w**2
        var[k] = max((nb - 1) / nb * np.sum((loo - loo.mean()) ** 2), VAR_FLOOR)
    return s2, var


def fit_ellipse(s2, var):
    """weighted least squares s_k^2 = m + b cos 2 phi_k + c sin 2 phi_k (sensor px^2). None when fewer than 4 bins
    are valid (then the ellipse is not identifiable)."""
    phi = (np.arange(K_BINS) + 0.5) * math.pi / K_BINS
    ok = np.isfinite(s2) & np.isfinite(var)
    if ok.sum() < 4:
        return None
    w = 1.0 / var[ok]
    X = np.stack([np.ones(ok.sum()), np.cos(2 * phi[ok]), np.sin(2 * phi[ok])], axis=1)
    XtW = X.T * w
    cov = np.linalg.inv(XtW @ X)
    m, b, c = cov @ (XtW @ s2[ok])
    R = math.hypot(b, c)
    # se of R by the delta method along (b, c); on pure noise R has a Rician bias of about se_R
    g = np.array([0.0, b / max(R, 1e-12), c / max(R, 1e-12)])
    se_R = math.sqrt(max(g @ cov @ g, 0.0))
    return dict(m=m, b=b, c=c, R=R, se_R=se_R, se_m=math.sqrt(cov[0, 0]), n_bins=int(ok.sum()))


def smear_ellipse(G1, G2, a, b):
    """the reading. L (sensor px), u (deg, motion axis, 0 = along x), s_minor (sensor px, isotropic blur), s_major,
    s_pooled (all orientations pooled: what an orientation-blind width such as RAW Edge Width reads), z_R = R / se_R.
    """
    core, band = edge_band(G1, G2, a, b)
    if core.sum() < 20:
        return None
    phi = normal_angle(G1, G2)
    S = block_bin_sums(G1, G2, band, phi)
    s2, var = per_bin_widths(S)
    pooled = width_from_energies(S.sum(axis=(0, 1)))
    el = fit_ellipse(s2, var)
    if el is None:
        return None
    R = el['R']
    R_db = math.sqrt(max(R**2 - el['se_R'] ** 2, 0.0))  # first-order Rician bias correction of the amplitude
    return dict(
        L=math.sqrt(24 * R), L_db=math.sqrt(24 * R_db), u=math.degrees(0.5 * math.atan2(el['c'], el['b'])) % 180,
        s_minor=math.sqrt(max(el['m'] - R, 0.0)), s_major=math.sqrt(max(el['m'] + R, 0.0)),
        s_pooled=(pooled if pooled is not None else float('nan')), z_R=R / max(el['se_R'], 1e-9),
        n_core=int(core.sum()), n_bins=el['n_bins'], s2=s2, var=var,
    )  # fmt: skip


def burst_relative(readings):
    """Burst mode: per-bin s_k^2 minus the burst's per-bin median, then the ellipse on the differences. The scene's
    own per-orientation widths (the same subject in every frame) cancel; what remains is each frame's extra smear
    (L_rel) and extra isotropic blur (dm, sensor px^2) relative to the burst."""
    nan = np.full(K_BINS, np.nan)
    S2 = np.array([r['s2'] if r is not None else nan for r in readings])
    V = np.array([r['var'] if r is not None else nan for r in readings])
    ref = np.nanmedian(S2, axis=0)
    out = []
    for s2, v in zip(S2, V):
        el = fit_ellipse(s2 - ref, v)
        if el is None:
            out.append(None)
            continue
        out.append(dict(L_rel=math.sqrt(24 * el['R']), z_R=el['R'] / max(el['se_R'], 1e-9),
                        u=math.degrees(0.5 * math.atan2(el['c'], el['b'])) % 180, dm=el['m']))  # fmt: skip
    return out


# ----------------------------------------------------------------------------------------------------------------
# Checks
# ----------------------------------------------------------------------------------------------------------------


def check_shift_sign():
    """G2 filtered with G2_SHIFT must equal G1 filtered on the same noise-free scene (shift sign check)."""
    scene = render_scene(128, np.random.default_rng(0))
    c1, c2 = clean_planes(scene, 1.5, 0.0, 0.0)
    good = np.abs(fourier_filter(c1, 1.0, None) - fourier_filter(c2, 1.0, None, G2_SHIFT))[8:-8, 8:-8].mean()
    bad = np.abs(fourier_filter(c1, 1.0, None) - fourier_filter(c2, 1.0, None, (-0.5, -0.5)))[8:-8, 8:-8].mean()
    print(f'shift check: mean |G1 - G2 shifted| {good:.2f} DN with the sign used, {bad:.2f} DN with the other sign')


def check_box_vs_gauss():
    """1-D check of the variance-matching claim: the cross-gradient energy of a step blurred by a box of length ell
    (plus Gaussian t) against a Gaussian of variance t^2 + ell^2 / 12, at measuring scale sigma."""
    x = np.arange(-400, 400, 0.05)
    for ell in (4.0, 8.0, 16.0):
        for sigma in (0.6, 2.4, 7.2):
            t = math.hypot(0.5, sigma)
            g = np.exp(-0.5 * (x / t) ** 2) / (t * math.sqrt(2 * math.pi))
            box = (np.abs(x) <= ell / 2) / ell
            prof = np.convolve(box, g, mode='same') * 0.05
            e_box = np.sum(prof**2) * 0.05
            w = math.sqrt(t**2 + ell**2 / 12)
            e_gauss = 1 / (2 * math.sqrt(math.pi) * w)
            print(f'  ell {ell:4.1f} sigma {sigma:3.1f}: E_box / E_gauss(matched variance) {e_box / e_gauss:5.3f}')


def run(n_sensor, s, L, u_deg, iso, seed, kind='blobs'):
    rng = np.random.default_rng(seed)
    scene = render_scene(n_sensor, rng, kind)
    G1, G2, a, b = sensor_planes(scene, s, L, math.radians(u_deg), iso, rng)
    return smear_ellipse(G1, G2, a, b)


U_TRUE = 30.0


def summarise(label, rs):
    rs = [r for r in rs if r is not None]
    if not rs:
        print(f'{label:30s} no reading')
        return
    f = lambda key: np.array([r[key] for r in rs])  # noqa: E731
    L, z = f('L'), f('z_R')
    du = (f('u') - U_TRUE + 90) % 180 - 90
    print(
        f'{label:30s} n {len(rs)}  L {L.mean():5.1f} sd {L.std():4.1f}  L_db {f("L_db").mean():5.1f}  '
        f'z_R med {np.median(z):5.1f}  z>=3 {np.mean(z >= 3):4.2f}  '
        f'dir err {np.median(np.abs(du)):4.1f}  s_minor {f("s_minor").mean():4.2f}  '
        f's_major {f("s_major").mean():5.2f}  s_pooled {f("s_pooled").mean():4.2f}  core {int(np.median(f("n_core")))}'
    )


if __name__ == '__main__':
    check_shift_sign()
    print('box vs Gaussian energy (1-D, t = hypot(0.5, sigma)):')
    check_box_vs_gauss()
    model_shape()
    seeds = range(6)
    print('\nE1 recovery: blobs, 192 half px window (384 sensor px), u = 30 deg; L, s in sensor px')
    for iso in (1600, 6400, 12800):
        for s in (0.8, 2.0):
            for L in (0, 4, 8, 16, 32):
                summarise(f'ISO {iso:5d} s {s:3.1f} L {L:2d}', [run(384, s, L, U_TRUE, iso, sd) for sd in seeds])
    print('\nE2 defocus only (L 0), large blur: false motion')
    for iso in (1600, 12800):
        for s in (3.0, 5.0):
            summarise(f'ISO {iso:5d} s {s:3.1f} L  0', [run(384, s, 0, U_TRUE, iso, sd) for sd in seeds])
    print('\nE3 window size (edge pixels) at ISO 6400, s 0.8, L 8')
    for n in (128, 256, 384):
        summarise(f'window {n // 2:3d} half px', [run(n, 0.8, 8, U_TRUE, 6400, sd) for sd in range(6)])
    print('\nE4 anisotropic scene (bars within 15 deg of horizontal), s 0.8, ISO 1600')
    for L in (0, 8):
        summarise(f'bars L {L:2d}', [run(384, 0.8, L, U_TRUE, 1600, sd, 'bars') for sd in seeds])
    print('\nE5 burst mode: one scene, 6 frames, smear L per frame (frame 5: s 1.6), ISO 6400')
    Ls = (0, 0, 4, 8, 16, 0)
    ss = (0.8, 0.8, 0.8, 0.8, 0.8, 1.6)
    for kind in ('blobs', 'bars'):
        reads = []
        for i, (L, s) in enumerate(zip(Ls, ss)):
            scene = render_scene(384, np.random.default_rng(7), kind)  # the same scene in every frame
            G1, G2, a, b = sensor_planes(scene, s, L, math.radians(U_TRUE), 6400, np.random.default_rng(100 + i))
            reads.append(smear_ellipse(G1, G2, a, b))
        rel = burst_relative(reads)
        for i, (r, q) in enumerate(zip(reads, rel)):
            if r is None or q is None:
                print(f'{kind:5s} frame {i} true L {Ls[i]:2d}: no reading (fewer than 4 orientation bins)')
                continue
            print(
                f'{kind:5s} frame {i} true L {Ls[i]:2d} s {ss[i]:3.1f}: absolute L {r["L"]:5.1f} (z {r["z_R"]:4.1f}) '
                f's_minor {r["s_minor"]:4.2f} pooled {r["s_pooled"]:4.2f} | relative L {q["L_rel"]:5.1f} '
                f'(z {q["z_R"]:4.1f}) dm {q["dm"]:+5.2f}'
            )
