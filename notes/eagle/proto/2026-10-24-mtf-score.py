# PROTOTYPE, not runtime code
"""MTF Score (proposed), eagle 2026-10-24: the frame's own MTF from the RAW green planes, against the system MTF that the body,
lens aperture and pixel can deliver.

Three parts, all numpy:

1. System MTF (`system_mtf`): pixel aperture (box of one pitch), a 4-spot birefringent OLPF (spot spacing olpf_d px, a
   parameter to be measured, not a camera table), and the exact polychromatic diffraction MTF of a circular pupil at the
   EXIF f-number. Frequencies are in cycles per sensor px (cy/px); the sensor Nyquist is 0.5 cy/px.
2. Natural-edge e-SFR (`find_edges`, `edge_sfr`): ISO 12233 style slanted-edge MTF on the two green planes of the mosaic.
   Every green sample keeps its true sensor position (G1 and G2 one sensor px apart on the diagonal); the samples are
   projected on the edge normal and binned at 1/4 px (the oversampled ESF), one ESF per plane. The LSF is the derivative,
   the MTF the FFT normalised to DC. The two planes have independent noise, so Re(F1 conj F2) / (F1(0) F2(0)) estimates
   MTF^2 without a noise floor (the green-pair rule, KB section 0).
3. Box texture spectrum (`texture_spectrum`): the G1 x G2 cross spectrum of the whole box (G2 phase-shifted onto the G1
   positions), radially binned; the inputs of the texture paths A and B of the design note.

Physics a reader can check here:
- Gaussian edge of sigma s px: MTF(f) = exp(-2 pi^2 s^2 f^2); MTF50 = sqrt(ln 2 / (2 pi^2)) / s = 0.1874 / s cy/px.
- Uniform disc of diameter D px: MTF(f) = 2 J1(pi D f) / (pi D f); MTF50 = 0.7052 / D cy/px (first zero 1.2197 / D).
- lp/mm to cy/px: f[cy/px] = f[lp/mm] * pitch[mm].

Run this file to print the unit conversions and the synthetic recovery test (blurred edges rendered into a Bayer mosaic with
Poisson-Gaussian noise).
"""

import math

import numpy as np

# ------------------------------------------------------------------------------------------------ special functions


def bessel_j1(x):
    """J1(x) by its integral form J1(x) = (1/pi) int_0^pi cos(t - x sin t) dt (midpoint rule, 200 nodes; error < 1e-9 for
    |x| < 40). numpy has no Bessel function; scipy is not allowed."""
    x = np.asarray(x, float)
    t = (np.arange(200) + 0.5) * (math.pi / 200)
    return np.cos(t[None, :] - x.reshape(-1, 1) * np.sin(t)[None, :]).mean(axis=1).reshape(x.shape)


# ------------------------------------------------------------------------------------------------ MTF components


def pixel_mtf(f, theta, fill=1.0):
    """square pixel aperture of side fill (px) seen along a normal at angle theta (rad from the x axis):
    sinc(f fill cos theta) sinc(f fill sin theta); np.sinc(x) = sin(pi x) / (pi x)"""
    return np.sinc(f * fill * math.cos(theta)) * np.sinc(f * fill * math.sin(theta))


def olpf_mtf(f, theta, d=1.0):
    """4-spot birefringent low-pass filter, spots split by d px in x and in y: |cos(pi f d cos theta)| |cos(pi f d sin theta)|.
    d = 1.0 px puts the first zero at the sensor Nyquist along an axis. Canon publishes no strength: d is a parameter to
    measure (design note section 3.2), not a table value."""
    return np.abs(np.cos(math.pi * f * d * math.cos(theta)) * np.cos(math.pi * f * d * math.sin(theta)))


# green-channel weighting for polychromatic diffraction: a Gaussian around 530 nm, sd 40 nm (inferred shape of a green CFA
# filter times a daylight spectrum; the exact curve is not published; the MTF changes by < 0.01 between 520 and 550 nm centres)
LAMBDA_NM = np.arange(450.0, 631.0, 10.0)
LAMBDA_W = np.exp(-0.5 * ((LAMBDA_NM - 530.0) / 40.0) ** 2)
LAMBDA_W /= LAMBDA_W.sum()


def diffraction_mtf(f, fnum, pitch_um):
    """exact incoherent MTF of an aberration-free circular pupil, averaged over the green spectrum:
    MTF(nu) = (2/pi) (acos nu - nu sqrt(1 - nu^2)), nu = f / fc, fc = 1 / (lambda N) per mm -> times pitch for cy/px"""
    f = np.asarray(f, float)
    out = np.zeros_like(f)
    for lam_nm, w in zip(LAMBDA_NM, LAMBDA_W):
        fc = pitch_um / (lam_nm * 1e-3 * fnum)  # cutoff in cy/px: (1 / (lambda N)) cycles per um times pitch um
        nu = np.clip(f / fc, 0.0, 1.0)
        out += w * (2.0 / math.pi) * (np.arccos(nu) - nu * np.sqrt(1.0 - nu * nu))
    return out


def disc_mtf(f, D):
    """uniform defocus disc of diameter D px: 2 J1(pi D f) / (pi D f) (signed: it goes negative past the first zero)"""
    x = math.pi * D * np.asarray(f, float)
    out = np.ones_like(x)
    nz = x > 1e-9
    out[nz] = 2.0 * bessel_j1(x[nz]) / x[nz]
    return out


def gauss_mtf(f, s):
    return np.exp(-2.0 * math.pi**2 * s * s * np.asarray(f, float) ** 2)


def system_mtf(f, theta, fnum, pitch_um, olpf_d=1.0, fill=1.0):
    """the MTF the body and an aberration-free lens at this f-number can deliver along a normal at angle theta. The lens's
    own aberrations are NOT in it: the measured / system ratio carries lens + defocus + motion + scene"""
    return pixel_mtf(f, theta, fill) * olpf_mtf(f, theta, olpf_d) * diffraction_mtf(f, fnum, pitch_um)


def mtf50(f, m):
    """first frequency where the curve falls through 0.5 (linear interpolation); nan if it never does in range"""
    m = np.asarray(m, float)
    below = np.nonzero(m < 0.5)[0]
    if len(below) == 0 or below[0] == 0:
        return math.nan
    i = below[0]
    return float(f[i - 1] + (m[i - 1] - 0.5) * (f[i] - f[i - 1]) / (m[i - 1] - m[i]))


F_GRID = np.linspace(0.0, 1.0, 2001)  # cy/px, the grid for model curves


def system_mtf50(fnum, pitch_um, olpf_d=1.0, theta=math.radians(22.5)):
    return mtf50(F_GRID, system_mtf(F_GRID, theta, fnum, pitch_um, olpf_d))


def deq_from_mtf50(m50, fnum, pitch_um, olpf_d=1.0, theta=math.radians(22.5)):
    """the equal-disc diameter D (px) that, cascaded with the system MTF, gives the measured MTF50: the bridge from an MTF
    reading to the project's u = log2 D scale. 0.0 when the reading is at or above the system MTF50 (at the limit)."""
    if not (m50 > 0):
        return math.nan
    sysm = system_mtf(F_GRID, theta, fnum, pitch_um, olpf_d)
    if m50 >= mtf50(F_GRID, sysm):
        return 0.0
    lo, hi = 0.0, 200.0
    for _ in range(50):  # MTF50 of system x disc falls monotonically with D on [0, 200] px
        mid = 0.5 * (lo + hi)
        if mtf50(F_GRID, sysm * disc_mtf(F_GRID, mid)) > m50:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# ------------------------------------------------------------------------------------------------ green samples


def green_samples(planes, off, origin_g1):
    """values and sensor-px positions of every G1 and G2 sample of a window.
    planes: dict with 'G1', 'G2' (black-subtracted, DN, same shape; rawedge.planes_of); off: dict of G1-grid offsets in half
    px (row, col), rawedge.offsets_from_plane_offsets; origin_g1: sensor (row, col) of G1[0, 0].
    Returns dict plane -> (value image, row-position image, col-position image), sensor px."""
    out = {}
    r0, c0 = origin_g1
    for nm in ('G1', 'G2'):
        P = planes[nm]
        dr, dc = off[nm]
        ii, jj = np.mgrid[0 : P.shape[0], 0 : P.shape[1]]
        out[nm] = (P, r0 + 2.0 * (ii + dr), c0 + 2.0 * (jj + dc))
    return out


# ------------------------------------------------------------------------------------------------ edge finding


def gauss_kernel(sigma, deriv=False):
    r = int(math.ceil(3.5 * sigma))
    t = np.arange(-r, r + 1, dtype=float)
    g = np.exp(-0.5 * (t / sigma) ** 2)
    g /= g.sum()
    if deriv:
        # sep_conv correlates (out[x] = sum_t k(t) img(x + t)), so the derivative kernel is +t g / sigma^2
        return t / (sigma * sigma) * g
    return g


def sep_conv(img, ky, kx):
    """separable 'same' convolution with edge replication"""
    ry, rx = len(ky) // 2, len(kx) // 2
    P = np.pad(img, ((ry, ry), (rx, rx)), mode='edge')
    tmp = np.zeros((P.shape[0], img.shape[1]))
    for k, w in enumerate(kx):
        tmp += w * P[:, k : k + img.shape[1]]
    out = np.zeros(img.shape)
    for k, w in enumerate(ky):
        out += w * tmp[k : k + img.shape[0], :]
    return out


def find_seeds(planes, a, b, max_seeds=80, z_min=6.0, coh_min=0.75, spacing=8):
    """candidate edge points on the G1 grid (half px). Detection runs on the mean of the two smoothed planes at a coarse scale
    (derivative of Gaussian, sigma 1.5 half px = 3 sensor px): at that scale the noise that drives selection sits far below the
    frequencies the MTF is read at, so the selection bias on the fine-band MTF is small (it is not zero; the design note lists
    the split-plane alternative). z = gradient / its noise sd from var = a m + b. Orientation and coherence from the structure
    tensor at sigma 3 half px. Greedy non-maximum suppression at `spacing` half px."""
    G = 0.5 * (planes['G1'] + planes['G2'])  # detection only: the 1 px diagonal offset is far below the 3 px scale
    g = gauss_kernel(1.5)
    d = gauss_kernel(1.5, deriv=True)
    gx = sep_conv(G, g, d)
    gy = sep_conv(G, d, g)
    m = np.maximum(sep_conv(G, gauss_kernel(3.0), gauss_kernel(3.0)), 0.0)
    var_pix = (a * m + b) / 2.0  # the mean of two independent planes halves the variance
    sd_g = np.sqrt(var_pix * (d * d).sum() * (g * g).sum())
    z = np.hypot(gx, gy) / np.maximum(sd_g, 1e-9)
    gs = gauss_kernel(3.0)
    jxx, jyy, jxy = sep_conv(gx * gx, gs, gs), sep_conv(gy * gy, gs, gs), sep_conv(gx * gy, gs, gs)
    tr = jxx + jyy
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy**2) / np.maximum(tr, 1e-12)
    phi = 0.5 * np.arctan2(2 * jxy, jxx - jyy)  # dominant gradient direction (x = col, y = row)
    H, W = G.shape
    mask = (z >= z_min) & (coh >= coh_min)
    mask[:12, :] = mask[-12:, :] = False
    mask[:, :12] = mask[:, -12:] = False
    ii, jj = np.nonzero(mask)
    order = np.argsort(-z[ii, jj])
    seeds = []
    taken = np.zeros_like(mask)
    for k in order:
        i, j = ii[k], jj[k]
        if taken[i, j]:
            continue
        ph = float(phi[i, j])  # the tensor gives an orientation (mod pi); point it along the gradient (dark to bright)
        if math.cos(ph) * gx[i, j] + math.sin(ph) * gy[i, j] < 0:
            ph += math.pi
        seeds.append((int(i), int(j), ph, float(z[i, j])))
        taken[max(0, i - spacing) : i + spacing + 1, max(0, j - spacing) : j + spacing + 1] = True
        if len(seeds) >= max_seeds:
            break
    return seeds


# ------------------------------------------------------------------------------------------------ one edge: geometry, ESF, MTF

HALF_LEN = 16.0  # along-edge half length of the edge rectangle, sensor px
HALF_W = 16.0  # across-edge half width, sensor px (plateaus are |d| in [0.625, 1] HALF_W: [10, 16] at 16)
BIN = 0.25  # ESF bin, sensor px (4x oversampling, as ISO 12233)
NFFT = 512


def _within_bin_sse(d, v, binw):
    """sum of squared residuals of the samples about their bin means: small when the projection geometry is right"""
    k = np.floor(d / binw).astype(int)
    k -= k.min()
    n = np.bincount(k)
    s = np.bincount(k, v)
    s2 = np.bincount(k, v * v)
    ok = n > 0
    return float((s2[ok] - s[ok] ** 2 / n[ok]).sum())


def _project(rows, cols, cy, cx, phi, kappa=0.0):
    """normal distance d (along the gradient direction phi) and along-edge t, sensor px; kappa bends the edge: d - kappa t^2"""
    dy, dx = rows - cy, cols - cx
    d = dx * math.cos(phi) + dy * math.sin(phi)
    t = -dx * math.sin(phi) + dy * math.cos(phi)
    return d - kappa * t * t, t


def _esf(d, v, lo, hi, binw):
    """binned ESF on [lo, hi) with empty bins filled by linear interpolation; returns (centres, esf, counts)"""
    nb = int(round((hi - lo) / binw))
    k = np.floor((d - lo) / binw).astype(int)
    ok = (k >= 0) & (k < nb)
    n = np.bincount(k[ok], minlength=nb).astype(float)
    s = np.bincount(k[ok], v[ok], minlength=nb)
    c = lo + (np.arange(nb) + 0.5) * binw
    e = np.full(nb, np.nan)
    e[n > 0] = s[n > 0] / n[n > 0]
    good = n > 0
    if good.sum() >= 2:
        e[~good] = np.interp(c[~good], c[good], e[good])
    return c, e, n


def _mtf_from_esfs(e1, e2, binw):
    """cross MTF of two ESFs on the same bins: LSF by the central difference, a Hamming window centred on the LSF centroid,
    FFT, Re(F1 conj F2) / (F1(0) F2(0)) = MTF^2 (noise-unbiased), corrected for the central-difference and bin-box transfers.
    Returns (f cy/px, mtf, mtf2)"""
    l1 = np.gradient(e1)
    l2 = np.gradient(e2)
    n = len(l1)
    x = np.arange(n)
    w = np.abs(l1 + l2)
    cen = (x * w).sum() / max(w.sum(), 1e-12)
    ham = 0.54 + 0.46 * np.cos(np.pi * np.clip((x - cen) / (n / 2.0), -1, 1))
    F1 = np.fft.rfft(l1 * ham, NFFT)
    F2 = np.fft.rfft(l2 * ham, NFFT)
    f = np.fft.rfftfreq(NFFT, d=binw)
    m2 = np.real(F1 * np.conj(F2)) / (np.real(F1[0]) * np.real(F2[0]))
    corr = np.sinc(2.0 * f * binw) * np.sinc(f * binw)  # central difference over 2 bins, and the bin box
    m2 = m2 / np.maximum(corr, 1e-3) ** 2
    # smooth MTF^2 over +-0.02 cy/px (5 bins): the 32 px window already limits the frequency resolution to about 0.03 cy/px,
    # and an unsmoothed noisy curve crosses 0.5 early (a low bias of MTF50 at high ISO)
    k = np.ones(5) / 5.0
    m2 = np.convolve(np.concatenate([m2[2:0:-1], m2, m2[-2:-4:-1]]), k, mode='valid')
    return f, np.sign(m2) * np.sqrt(np.abs(m2)), m2


_FIT_L50 = np.arange(-6.0, 0.001, 0.02)  # log2 MTF50 grid, cy/px
_FIT_P = np.arange(1.0, 3.01, 0.25)  # shape exponent grid (Gaussian 2; real defocus with a pedestal below 2)


def fit_mtf50(f, m2, fmax=0.5):
    """MTF50 from a noisy MTF^2 curve by a least-squares fit of the two-parameter family m(f) = exp(-ln2 (f / f50)^p) to MTF^2
    over 0 < f <= fmax. The first-crossing rule on a noisy curve is biased low (a noise dip crosses 0.5 early; the square root
    of a noisy MTF^2 is biased low as well); fitting MTF^2 itself keeps the noise unbiased. Returns (f50, p)."""
    sel = (f > 0) & (f <= fmax)
    ff, yy = f[sel], m2[sel]
    f50 = 2.0**_FIT_L50
    best = (np.inf, math.nan, math.nan)
    for p in _FIT_P:
        mod = np.exp(-2.0 * math.log(2.0) * (ff[None, :] / f50[:, None]) ** p)  # m^2
        sse = ((mod - yy[None, :]) ** 2).sum(axis=1)
        i = int(np.argmin(sse))
        if sse[i] < best[0]:
            best = (sse[i], f50[i], p)
    return float(best[1]), float(best[2])


def edge_sfr(S, seed_rc, phi0, a, b, wmb, n_boot=12, rng=None, checks=True, search=True):
    """the e-SFR of one natural edge.
    S: green_samples(...); seed_rc: sensor (row, col) of the seed; phi0: gradient direction (rad); a, b: noise line of the
    plane (var = a m + b, DN); wmb: white minus black (DN). Returns a dict with ok (bool), why (rejection reason), and on success
    phi, C (contrast DN), snr (C / noise sd), mtf50 (cy/px), m125/m25 (MTF at 0.125 and 0.25 cy/px), sd_log2 (bootstrap sd of
    log2 MTF50), f and mtf (the curve), rise (10-90 % width, px)."""
    rng = rng or np.random.default_rng(0)
    P_IN, P_MID = 0.625 * HALF_W, 0.8125 * HALF_W  # plateau start and its midpoint, sensor px
    cy, cx = seed_rc
    pts = {}
    for nm in ('G1', 'G2'):
        P, R, Cc = S[nm]
        d, t = _project(R, Cc, cy, cx, phi0)
        sel = (np.abs(d) < HALF_W + 2) & (np.abs(t) < HALF_LEN)
        pts[nm] = (R[sel], Cc[sel], P[sel])
    if (
        min(len(pts['G1'][2]), len(pts['G2'][2])) < 0.5 * (2 * HALF_W + 4) * (2 * HALF_LEN) / 4
    ):  # half the expected count
        return dict(ok=False, why='few samples')
    allv = np.concatenate([pts['G1'][2], pts['G2'][2]])
    if allv.max() >= 0.95 * wmb:
        return dict(ok=False, why='clipped')
    R = np.concatenate([pts['G1'][0], pts['G2'][0]])
    Cc = np.concatenate([pts['G1'][1], pts['G2'][1]])
    # geometry: the angle (and a small bend) that makes the projected samples most one-dimensional (least within-bin SSE)
    best = None
    for dphi in np.radians(np.arange(-4.0, 4.01, 0.5) if search else [0.0]):
        d, _ = _project(R, Cc, cy, cx, phi0 + dphi)
        sse = _within_bin_sse(d, allv, 0.5)
        if best is None or sse < best[0]:
            best = (sse, phi0 + dphi)
    phi_c = best[1]
    for dphi in np.radians(np.arange(-0.5, 0.51, 0.1) if search else [0.0]):
        for kap in (-0.003, -0.0015, 0.0, 0.0015, 0.003) if search else (0.0,):  # sagitta kappa * 16^2 up to 0.77 px
            d, _ = _project(R, Cc, cy, cx, phi_c + dphi, kap)
            sse = _within_bin_sse(d, allv, 0.5)
            if sse < best[0]:
                best = (sse, phi_c + dphi, kap)
    phi = best[1]
    kap = best[2] if len(best) > 2 else 0.0
    # centre the edge: the 50 % crossing of the combined ESF
    d_all, _ = _project(R, Cc, cy, cx, phi, kap)
    c, e, _ = _esf(d_all, allv, -HALF_W - 2, HALF_W + 2, 0.5)
    lo_lvl, hi_lvl = np.median(e[c < -P_IN]), np.median(e[c > P_IN])
    mid = 0.5 * (lo_lvl + hi_lvl)
    cross = np.nonzero(np.diff(np.sign(e - mid)))[0]
    if len(cross) == 0:
        return dict(ok=False, why='no crossing')
    k = cross[np.argmin(np.abs(c[cross]))]
    d0 = c[k] + (mid - e[k]) * (c[k + 1] - c[k]) / (e[k + 1] - e[k] + 1e-12)
    if abs(d0) > 0.25 * HALF_W:
        return dict(ok=False, why='off centre')
    # per-plane ESFs on the 1/4 px grid
    per = {}
    for nm in ('G1', 'G2'):
        r_, c_, v_ = pts[nm]
        d, _ = _project(r_, c_, cy, cx, phi, kap)
        d = d - d0
        per[nm] = (d, v_)
    cen, e1, n1 = _esf(per['G1'][0], per['G1'][1], -HALF_W, HALF_W, BIN)
    _, e2, n2 = _esf(per['G2'][0], per['G2'][1], -HALF_W, HALF_W, BIN)
    core = np.abs(cen) < 4
    if checks and (
        ((n1 + n2)[core] == 0).mean() > 0.15 or (n1[core] == 0).mean() > 0.5 or (n2[core] == 0).mean() > 0.5
    ):
        return dict(ok=False, why='phase coverage')  # an edge too close to 0 / 45 / 90 deg gives no oversampling
    e = 0.5 * (e1 + e2)
    left, right = e[cen < -P_IN], e[cen > P_IN]
    C = float(np.mean(right) - np.mean(left))
    m_mid = max(0.5 * (np.mean(right) + np.mean(left)), 0.0)
    sd = math.sqrt(a * m_mid + b)
    snr = abs(C) / sd
    out = dict(ok=False, phi=float(phi), kappa=float(kap), C=C, snr=snr)
    if checks:
        if C <= 0:
            return dict(out, why='sign')
        if snr < 4.0:
            return dict(out, why='low contrast')
        # two-sided clearance: both plateaus flat (inner and outer halves within 12 % of C) and quiet (chi2 of the plateau
        # samples about their plateau mean, against the noise line, below 2.5: no texture or second edge on either side)
        for side in (-1, 1):
            inner = e[(side * cen > P_IN) & (side * cen < P_MID)]
            outer = e[(side * cen >= P_MID)]
            if abs(np.mean(outer) - np.mean(inner)) > 0.12 * C:
                return dict(out, why='plateau slope')
            vals = np.concatenate(
                [per[nm][1][(side * per[nm][0] > P_IN) & (side * per[nm][0] < HALF_W)] for nm in ('G1', 'G2')]
            )
            mv = np.mean(vals)
            chi = np.var(vals) / (a * max(mv, 0) + b)
            if chi > 2.5:
                return dict(out, why='busy plateau')
        # one-dimensional and step-like: LSF negative lobes (a bar or a line, not a step) and the whole-rectangle chi2
        # on a 1 px ESF: no excursion past either plateau by more than 15 % of C (a line, a bar or a halo is not a step)
        c1, e_1, n_1 = _esf(
            np.concatenate([per['G1'][0], per['G2'][0]]),
            np.concatenate([per['G1'][1], per['G2'][1]]),
            -HALF_W,
            HALF_W,
            1.0,
        )
        lo_p, hi_p = np.mean(e_1[c1 < -P_IN]), np.mean(e_1[c1 > P_IN])
        tol = 0.15 * C + 3.0 * sd / math.sqrt(max(np.median(n_1), 1.0))  # plus 3 noise sd of a 1 px bin mean
        if e_1.max() - hi_p > tol or lo_p - e_1.min() > tol:
            return dict(out, why='not a step')
        dd = np.concatenate([per['G1'][0], per['G2'][0]])
        vv = np.concatenate([per['G1'][1], per['G2'][1]])
        inside = np.abs(dd) < HALF_W
        resid = vv[inside] - np.interp(dd[inside], cen, e)
        chi_all = np.mean(resid**2 / (a * np.maximum(vv[inside], 0) + b))
        # the per-plane bin means carry noise too: the expected chi2 of a clean edge is about 1 + bins / samples
        if chi_all > 2.0:
            return dict(out, why='not 1-D', chi=float(chi_all))
        out['chi'] = float(chi_all)
    f, m, m2 = _mtf_from_esfs(e1, e2, BIN)
    m50_cross = mtf50(f, m)
    m50, pfit = fit_mtf50(f, m2)
    lev = (e - e[cen < -P_IN].mean()) / C
    try:
        r10 = cen[np.nonzero(lev > 0.1)[0][0]]
        r90 = cen[np.nonzero(lev > 0.9)[0][0]]
        rise = float(r90 - r10)
    except IndexError:
        rise = math.nan
    # bootstrap over samples (resampling within each plane) for the sampling error of log2 MTF50
    bs = []
    for _ in range(n_boot):
        es = []
        for nm in ('G1', 'G2'):
            d, v = per[nm]
            ix = rng.integers(0, len(v), len(v))
            es.append(_esf(d[ix], v[ix], -HALF_W, HALF_W, BIN)[1])
        fb, _, mb2 = _mtf_from_esfs(es[0], es[1], BIN)
        x = fit_mtf50(fb, mb2)[0]
        if x > 0:
            bs.append(math.log2(x))
    sdl = float(np.std(bs)) if len(bs) >= 4 else math.nan
    out.update(
        ok=bool(m50 > 0),
        why='' if m50 > 0 else 'no mtf50',
        mtf50=m50,
        mtf50_cross=m50_cross,
        p_fit=pfit,
        m125=float(np.interp(0.125, f, m)),
        m25=float(np.interp(0.25, f, m)),
        m375=float(np.interp(0.375, f, m)),
        sd_log2=sdl,
        rise=rise,
        f=f,
        mtf=m,
        d0=float(d0),
    )
    return out


def measure_edges(planes, off, origin_g1, a, b, wmb, max_seeds=80, rng=None, spacing=8):
    """every valid natural edge of a window: list of edge dicts (with the seed position) and a census of rejection reasons"""
    S = green_samples(planes, off, origin_g1)
    seeds = find_seeds(planes, a, b, max_seeds=max_seeds, spacing=spacing)
    edges, why = [], {}
    r0, c0 = origin_g1
    for i, j, phi, z in seeds:
        rc = (r0 + 2.0 * i + off['G1'][0] * 2, c0 + 2.0 * j + off['G1'][1] * 2)
        r = edge_sfr(S, rc, phi, a, b, wmb, rng=rng)
        if r['ok']:
            r['seed'] = rc
            r['z'] = z
            edges.append(r)
        else:
            why[r['why']] = why.get(r['why'], 0) + 1
    return edges, why, len(seeds)


def pool_edges(edges, k_sd=1.0, max_sd=0.5):
    """box MTF50 from its edges. Each edge's measured SFR is the system MTF times the spectrum of its own scene profile, which
    for a step softened by any non-negative kernel has modulus <= 1: so every edge gives a LOWER BOUND on the system MTF at its
    depth. The box estimate is the sharpest credible bound: the largest log2 MTF50 - k_sd * sd over edges with sd <= max_sd
    (so one noise-lucky edge does not win). Also returns the median and the count."""
    good = [e for e in edges if e.get('sd_log2') is not None and np.isfinite(e['sd_log2']) and e['sd_log2'] <= max_sd]
    if not good:
        return dict(n=0, n_all=len(edges))
    lb = np.array([math.log2(e['mtf50']) - k_sd * e['sd_log2'] for e in good])
    i = int(np.argmax(lb))
    l2 = np.array([math.log2(e['mtf50']) for e in good])
    top = np.sort(l2)[::-1][: min(3, len(l2))]
    return dict(
        n=len(good),
        n_all=len(edges),
        best=float(2 ** l2[i]),
        best_lb=float(2 ** lb[i]),
        best_phi=float(good[i]['phi']),
        median=float(2 ** np.median(l2)),
        top3=float(2 ** top.mean()),
    )


# ------------------------------------------------------------------------------------------------ box texture spectrum

TEX_BANDS = ((0.02, 0.04), (0.04, 0.07), (0.07, 0.11), (0.11, 0.16), (0.16, 0.22))  # cy per sensor px


def texture_spectrum(planes, off, a, b):
    """noise-unbiased radial cross spectrum of the box: Hann-windowed G1 and G2 (mean removed), G2 phase-shifted by its offset
    onto the G1 positions, X = F1 conj(F2 e^{+i 2 pi k.off}), Re X summed in radial bands of sensor-px frequency (the plane
    grid has 2 sensor px per sample, so plane frequency 0.5 cyc/sample = 0.25 cy/px). Returns band powers (Re X), the noise-only
    sd of each band sum (from sum Im X^2, which carries noise only for a fixed scene, KB 5ap) and the log-log slope over
    0.04-0.16 cy/px."""
    G1, G2 = planes['G1'], planes['G2']
    H, W = G1.shape
    win = np.outer(np.hanning(H), np.hanning(W))
    F1 = np.fft.rfft2((G1 - G1.mean()) * win)
    F2 = np.fft.rfft2((G2 - G2.mean()) * win)
    ky = np.fft.fftfreq(H)[:, None]  # cycles per plane sample
    kx = np.fft.rfftfreq(W)[None, :]
    dr, dc = off['G2'][0] - off['G1'][0], off['G2'][1] - off['G1'][1]  # half px (plane samples)
    F2 = F2 * np.exp(2j * np.pi * (ky * dr + kx * dc))
    X = F1 * np.conj(F2)
    fr = np.hypot(ky, kx) * 0.5  # cy per sensor px
    half = kx > 0  # one Hermitian half, axis lines out (KB 5ap)
    P, Z = [], []
    for lo, hi in TEX_BANDS:
        m = half & (fr >= lo) & (fr < hi)
        re = float(np.real(X[m]).sum())
        im2 = float((np.imag(X[m]) ** 2).sum())
        P.append(re)
        Z.append(math.sqrt(im2) if im2 > 0 else math.nan)
    # slope: per fine radial bin mean Re X, fit log P = c + slope log f over 0.04-0.16
    edges = np.geomspace(0.04, 0.16, 9)
    lf, lp = [], []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = half & (fr >= lo) & (fr < hi)
        v = float(np.real(X[m]).mean()) if m.any() else math.nan
        if v > 0:
            lf.append(math.log10(math.sqrt(lo * hi)))
            lp.append(math.log10(v))
    slope = float(np.polyfit(lf, lp, 1)[0]) if len(lf) >= 4 else math.nan
    return dict(P=P, Z=Z, slope=slope)


def texture_mtf50(tex, alpha0=2.0):
    """texture path A (as is): read the cross spectrum as |MTF|^2 times an assumed scene spectrum f^-alpha0, normalised at the
    lowest band. MTF_tex(f_b) = sqrt(P_b f_b^alpha0 / (P_0 f_0^alpha0)). Its MTF50 by interpolation over the band centres.
    The assumption is the weak point: KB 5ap measured in-focus scene exponents 1.8 to 3.25 (q10-q90)."""
    fc = np.array([math.sqrt(lo * hi) for lo, hi in TEX_BANDS])
    P = np.array(tex['P'])
    if not P[0] > 0:
        return math.nan
    m2 = P * fc**alpha0 / (P[0] * fc[0] ** alpha0)
    m = np.sign(m2) * np.sqrt(np.abs(m2))
    return mtf50(fc, np.minimum(m, 1.5))


# ------------------------------------------------------------------------------------------------ synthetic test


def render_edge_mosaic(H, W, phi, esf_fn, level0, C, a, b, rng, sub=4, white=16000.0):
    """a straight edge through the window centre with normal direction phi, ESF esf_fn(d) (0..1, d in px), integrated over each
    pixel's 1 x 1 aperture by sub x sub sampling, then Poisson-Gaussian noise var = a m + b. RGGB: G1 at (even row, odd col),
    G2 at (odd row, even col). Returns the green planes, offsets and the G1 origin as rawedge would give them."""
    rr, cc = np.mgrid[0:H, 0:W].astype(float)
    acc = np.zeros((H, W))
    for sy in range(sub):
        for sx in range(sub):
            y = rr + (sy + 0.5) / sub - 0.5
            x = cc + (sx + 0.5) / sub - 0.5
            d = (x - W / 2) * math.cos(phi) + (y - H / 2) * math.sin(phi)
            acc += esf_fn(d)
    m = level0 + C * acc / (sub * sub)
    noisy = m + rng.normal(0.0, 1.0, m.shape) * np.sqrt(a * m + b)
    noisy = np.minimum(noisy, white)
    G1 = noisy[0::2, 1::2][: H // 2 - 1, : W // 2 - 1]
    G2 = noisy[1::2, 0::2][: H // 2 - 1, : W // 2 - 1]
    off = {'G1': (0.0, 0.0), 'G2': (0.5, -0.5)}
    return {'G1': G1, 'G2': G2}, off, (0.0, 1.0)


def esf_gauss(s):
    from math import erf

    v = np.vectorize(lambda d: 0.5 * (1.0 + erf(d / (s * math.sqrt(2.0)))))
    return lambda d: v(d)


def esf_disc(D):
    """step blurred by a uniform disc of diameter D: the share of the disc on the bright side of the line"""
    R = D / 2.0

    def f(d):
        x = np.clip(d / R, -1.0, 1.0)
        seg = (np.arccos(-x) - (-x) * np.sqrt(1 - x * x)) / math.pi  # area share of the disc where (dist) < d
        return seg

    return f


def _self_test():
    rng = np.random.default_rng(7)
    print('UNIT CONVERSIONS')
    for name, pitch in (('R5 Mark II 4.39 um', 4.39), ('24 MP FF 5.95 um', 5.95), ('R1 6.00 um', 6.00)):
        print(
            f'  {name}: 10 lp/mm = {10 * pitch / 1000:.4f} cy/px, 30 lp/mm = {30 * pitch / 1000:.4f} cy/px, '
            f'Nyquist 0.5 cy/px = {0.5 / (pitch / 1000):.1f} lp/mm'
        )
    print('  Gaussian MTF50 constant sqrt(ln2/(2 pi^2)) =', round(math.sqrt(math.log(2) / (2 * math.pi**2)), 5))
    f = F_GRID
    for s in (0.5, 1.0, 2.0):
        print(f'  Gaussian s={s}: numeric MTF50 {mtf50(f, gauss_mtf(f, s)):.4f}, 0.1874/s = {0.1874 / s:.4f}')
    for D in (2.0, 4.0, 8.0):
        print(f'  disc D={D}: numeric MTF50 {mtf50(f, disc_mtf(f, D)):.4f}, 0.7052/D = {0.7052 / D:.4f}')
    th = math.radians(22.5)
    for N in (2.8, 5.6, 8.0, 11.0):
        print(
            f'  R5II system MTF50 at f/{N}: {system_mtf50(N, 4.39):.4f} cy/px (diffraction alone '
            f'{mtf50(f, diffraction_mtf(f, N, 4.39)):.4f}), MTF(0.1317)={float(np.interp(0.1317, f, system_mtf(f, th, N, 4.39))):.3f}'
        )
    print('\nSYNTHETIC RECOVERY (edge at 0.6 rad-ish angles, Bayer greens at true positions, Poisson-Gaussian noise)')
    print(
        '  truth | ISO-like (a, b, C) | measured MTF50 (median of 12 angles 3-83 deg, sd of log2) | expected (blur x pixel box) | edges valid'
    )
    cases = [
        ('gauss 0.6', esf_gauss(0.6), lambda ff, th: gauss_mtf(ff, 0.6)),
        ('gauss 1.0', esf_gauss(1.0), lambda ff, th: gauss_mtf(ff, 1.0)),
        ('gauss 2.0', esf_gauss(2.0), lambda ff, th: gauss_mtf(ff, 2.0)),
        ('disc 3', esf_disc(3.0), lambda ff, th: disc_mtf(ff, 3.0)),
        ('disc 6', esf_disc(6.0), lambda ff, th: disc_mtf(ff, 6.0)),
    ]
    for nm, esf, mfun in cases:
        for a, b, C, tag in (
            (1.0, 25.0, 800.0, 'ISO100-like C=800'),
            (8.0, 400.0, 400.0, 'ISO6400-like C=400'),
            (16.0, 1600.0, 300.0, 'ISO12800-like C=300'),
        ):
            vals, nv = [], 0
            for seed in range(12):
                phi = math.radians(3.0 + 7.3 * seed)  # 3 .. 83 deg
                planes, off, org = render_edge_mosaic(
                    72, 72, phi, esf, 600.0, C, a, b, np.random.default_rng(seed + 11)
                )
                S = green_samples(planes, off, org)
                r = edge_sfr(S, (36.0, 36.0), phi, a, b, 16000.0 - 0, rng=rng)
                if r['ok']:
                    nv += 1
                    vals.append(r['mtf50'])
            exp = mtf50(f, mfun(f, th) * pixel_mtf(f, th))
            if vals:
                lv = np.log2(vals)
                print(f'  {nm:9s} | {tag:20s} | {2 ** np.median(lv):.4f} (sd {lv.std():.3f}) | {exp:.4f} | {nv}/12')
            else:
                print(f'  {nm:9s} | {tag:20s} | none valid | {exp:.4f} | 0/12')


if __name__ == '__main__':
    _self_test()
