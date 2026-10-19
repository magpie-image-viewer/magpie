#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). The G1 x G2 cross-spectrum cutoff and a spectral blur fit, numpy only.
"""Single-frame blur readings from the noise-free G1 x G2 cross spectrum of a RAW crop (KNOWLEDGE section 0).

Observation model (all frequencies f in cycles per SENSOR px; the green planes are sampled every 2 sensor px, so their
Nyquist is 0.25):

    G1(x) = (s * h)(x) + n1(x),   G2(x) = (s * h)(x + delta) + n2(x),   delta = one sensor px on the diagonal
    X(f)  = F1(f) conj(F2(f)) exp(+i 2 pi f . delta)          (the phase-corrected cross spectrum)
    E[X]  = |S(f)|^2 |H(f)|^2                                 (n1, n2 independent: no noise bias)
    Var Re X = E[Im X]^2                                      (for a fixed scene; signal x noise and noise x noise terms
                                                               are circular, so Re and Im share their variance)

with H = H_floor (diffraction from the f-number, a Gaussian sigma0 for pixel aperture + OLPF + lens) x B_d, the defocus
disc of diameter d sensor px, B_d(f) = 2 J1(pi d f) / (pi d f), first zero at f = 1.22 / d.

Readings
  cutoff_run   the m14 side detector (KNOWLEDGE 5ao), re-implemented on the half plane: the centre of the last bin of the
               first run of bins whose z = sum Re / sqrt(sum Im^2) >= zmin (the m14 code counted every bin twice, both
               halves of the Hermitian plane, so its z was sqrt(2) high: its zmin 2 is about 1.41 here).
  fit_blur     a profile fit of E[S_k] = A sum_{f in bin k} f^-alpha |H_floor(f)|^2 |B_d(f)|^2 over a grid of (d, alpha):
               A in closed form, per-bin variance = the Im^2 noise estimate + (tau x model)^2 (tau: how far a real scene
               strays from a power law per bin, a model-error term). The profile of chi^2 over d gives d_hat and an
               interval (chi^2 rise of 1 x the reduced chi^2): the per-frame "cannot tell" state reads the interval width.

Self-test (python cutoff-lib.py): a synthetic full-resolution scene (power-law texture plus edges), blurred with a known disc
and floor, sampled at the true G1 / G2 positions and given Poisson-Gaussian noise var = a m + b; prints the recovered d."""

import math

import numpy as np

LAMBDA_UM = 0.53  # green centre wavelength for the diffraction MTF (micrometres)


# ---------------------------------------------------------------------------------------------------------------------
# special functions and MTFs (numpy only)
# ---------------------------------------------------------------------------------------------------------------------
def bessel_j1(x):
    """J1(x) by the periodic trapezoid rule on J1(x) = (1 / 2 pi) int_-pi^pi cos(t - x sin t) dt; exponentially accurate
    for |x| < about 200 with 512 nodes (checked against the series at x = 0.5, 3.8317 (zero), 10, 50)"""
    x = np.asarray(x, float)
    t = np.linspace(-np.pi, np.pi, 512, endpoint=False)
    return np.cos(t[None, :] - x.reshape(-1, 1) * np.sin(t)[None, :]).mean(axis=1).reshape(x.shape)


def disc_mtf(f, d):
    """MTF of a uniform disc of diameter d (sensor px) at radial frequency f (cycles per sensor px); signed (negative
    between the first and second zero). d = 0 gives 1"""
    f = np.asarray(f, float)
    if d <= 0:
        return np.ones_like(f)
    x = np.pi * d * f
    out = np.ones_like(f)
    nz = x > 1e-9
    out[nz] = 2.0 * bessel_j1(x[nz]) / x[nz]
    return out


def diffraction_mtf(f, fnum, pitch_um):
    """incoherent diffraction MTF of a circular pupil at f (cycles per sensor px), f-number fnum, pitch in um"""
    fc = pitch_um / (LAMBDA_UM * fnum)  # the optical cutoff in cycles per sensor px (1.4 at f/5.6 on 4.39 um)
    v = np.clip(np.asarray(f, float) / fc, 0, 1)
    return (2 / np.pi) * (np.arccos(v) - v * np.sqrt(1 - v * v))


def floor_mtf2(f, fnum, pitch_um, sigma0):
    """|H_floor|^2: diffraction x a Gaussian of sigma0 sensor px (pixel aperture, OLPF and lens residue, lumped)"""
    return (diffraction_mtf(f, fnum, pitch_um) * np.exp(-2 * (np.pi * sigma0 * f) ** 2)) ** 2


# ---------------------------------------------------------------------------------------------------------------------
# the cross spectrum
# ---------------------------------------------------------------------------------------------------------------------
def tukey(n, alpha=0.25):
    x = np.linspace(0, 1, n)
    t = np.ones(n)
    lo, hi = x < alpha / 2, x > 1 - alpha / 2
    t[lo] = 0.5 * (1 + np.cos(2 * np.pi / alpha * (x[lo] - alpha / 2)))
    t[hi] = 0.5 * (1 + np.cos(2 * np.pi / alpha * (x[hi] - 1 + alpha / 2)))
    return t


def detrend(g):
    """remove the best plane a + b y + c x (the illumination gradient would leak into the low bins)"""
    h, w = g.shape
    yy, xx = np.mgrid[0:h, 0:w]
    A = np.column_stack([np.ones(h * w), yy.ravel(), xx.ravel()])
    coef = np.linalg.lstsq(A, g.ravel().astype(float), rcond=None)[0]
    return g - (A @ coef).reshape(h, w)


def cross_spectrum(g1, g2, d12, taper=0.25):
    """phase-corrected G1 x G2 cross spectrum on the half plane fx > 0 (the other half is its complex conjugate and carries
    no new information), fy = 0 and fx = 0 lines left out (row / column pattern noise is shared by G1 and G2).
    g1, g2: the two green planes (DN, same shape); d12: (dy, dx) of G2 against G1 in plane px (+-0.5).
    -> dict(X complex 1-D, f cycles per sensor px, th orientation of the frequency vector in radians [0, pi), side)"""
    h, w = g1.shape
    win = np.outer(tukey(h, taper), tukey(w, taper))
    F1 = np.fft.fft2(detrend(g1) * win)
    F2 = np.fft.fft2(detrend(g2) * win)
    fy = np.fft.fftfreq(h)[:, None] * np.ones((1, w))
    fx = np.fft.fftfreq(w)[None, :] * np.ones((h, 1))
    X = F1 * np.conj(F2) * np.exp(2j * np.pi * (fy * d12[0] + fx * d12[1]))
    keep = (fx > 0) & (fy != 0)
    fyk, fxk = fy[keep], fx[keep]
    f = np.hypot(fyk, fxk) / 2.0  # plane cycles -> sensor cycles
    th = np.mod(np.arctan2(fyk, fxk), np.pi)
    m = f <= 0.25
    return dict(X=X[keep][m], f=f[m], th=th[m], side=(h, w))


def radial(cs, nb=40, fmax=0.25, sector=None):
    """per radial bin of width fmax / nb: S = sum Re X, V = sum Im X^2 (the variance of S under noise), n bins. sector:
    (centre, half width) in radians of the frequency-vector orientation, or None for all"""
    f, X = cs['f'], cs['X']
    m = np.ones(f.shape, bool)
    if sector is not None:
        c, hw = sector
        dth = np.abs(np.mod(cs['th'] - c + np.pi / 2, np.pi) - np.pi / 2)
        m = dth <= hw
    k = np.minimum((f[m] / fmax * nb).astype(int), nb - 1)
    S = np.bincount(k, X.real[m], nb)
    V = np.bincount(k, X.imag[m] ** 2, nb)
    n = np.bincount(k, None, nb)
    centres = (np.arange(nb) + 0.5) * fmax / nb
    return dict(S=S, V=V, n=n, fc=centres, nb=nb, fmax=fmax, f=f[m])


def zprof(rp):
    return rp['S'] / np.sqrt(np.maximum(rp['V'], 1e-30))


def cutoff_run(rp, zmin=3.0, k0=2):
    """the centre frequency of the last bin of the first run of bins with z >= zmin, counted from bin k0 (the first bins
    are inside the detrend and window footprint). Returns the lowest bin centre / 2 when bin k0 already fails"""
    z = zprof(rp)
    k = k0
    while k < rp['nb'] and z[k] >= zmin:
        k += 1
    if k == k0:
        return rp['fc'][k0] / 2
    return rp['fc'][k - 1]


def cutoff_pooled(rp, zmin=3.0, k0=2, span=3):
    """the highest bin centre f_k such that the pooled band [k, k+span) still has z >= zmin (the pooled z is sum S over
    sqrt sum V); robust to one dipping bin, which the first-run rule stops at"""
    S, V = rp['S'], rp['V']
    best = rp['fc'][k0] / 2
    for k in range(k0, rp['nb'] - span + 1):
        z = S[k : k + span].sum() / math.sqrt(max(V[k : k + span].sum(), 1e-30))
        if z >= zmin:
            best = rp['fc'][k + span // 2]
    return best


# ---------------------------------------------------------------------------------------------------------------------
# the spectral blur fit
# ---------------------------------------------------------------------------------------------------------------------
D_GRID = 2.0 ** np.arange(-1.0, 6.51, 0.125)  # disc diameters 0.5 .. 90 sensor px
A_GRID = np.arange(1.0, 4.51, 0.25)  # scene power-law exponents of |S|^2 ~ f^-alpha
SUB = 8  # sub-samples per bin for the bin-averaged model


_BASE = {}


def _base(nb, fmax, fnum, pitch_um, sigma0):
    """the model per unit count at the sub-bin centres, f^-alpha |H_floor|^2 |B_d|^2 -> (len D_GRID, len A_GRID, nb*SUB);
    cached per (nb, fmax, f-number, pitch, sigma0): the Bessel work is done once per lens setting, not per frame"""
    key = (nb, fmax, round(float(fnum), 2), round(float(pitch_um), 3), sigma0)
    if key not in _BASE:
        ns = nb * SUB
        fs = (np.arange(ns) + 0.5) * fmax / ns
        fl = floor_mtf2(fs, fnum, pitch_um, sigma0)
        b2 = np.stack([disc_mtf(fs, d) ** 2 for d in D_GRID])  # (D, ns)
        pw = np.stack([fs**-al for al in A_GRID])  # (A, ns)
        _BASE[key] = b2[:, None, :] * pw[None, :, :] * fl[None, None, :]
    return _BASE[key]


def _design(rp, fnum, pitch_um, sigma0):
    """per (d, alpha): the bin sums G_k of f^-alpha |H_floor|^2 |B_d|^2 over the bin's members, by sub-binning the
    members' f histogram (exact counts, model at sub-bin centres) -> array (len D_GRID, len A_GRID, nb)"""
    nb, fmax = rp['nb'], rp['fmax']
    ns = nb * SUB
    cnt = np.bincount(np.minimum((rp['f'] / fmax * ns).astype(int), ns - 1), None, ns)
    base = _base(nb, fmax, fnum, pitch_um, sigma0)
    return (base * cnt[None, None, :]).reshape(len(D_GRID), len(A_GRID), nb, SUB).sum(axis=3)


def fit_blur(rp, fnum, pitch_um, sigma0=0.6, tau=0.35, k0=2, alpha_prior=None):
    """profile fit of the radial cross spectrum (module docstring). Returns dict(d (sensor px), lo, hi (interval on d),
    alpha, chi2r, prof (chi^2 over D_GRID, profiled over alpha and A)). alpha_prior: (mean, sd) adds a Gaussian penalty, or
    a single value fixes alpha at the nearest grid point."""
    S, V = rp['S'][k0:], rp['V'][k0:]
    G = _design(rp, fnum, pitch_um, sigma0)[:, :, k0:]
    # pilot weights: noise variance plus a model-error term from a smoothed |S| (the per-bin content deviation from a law)
    Ssm = np.convolve(np.maximum(S, 0), np.ones(3) / 3, mode='same')
    W = 1.0 / (V + (tau * Ssm) ** 2 + 1e-30)
    num = (G * (S * W)).sum(axis=2)
    den = (G * G * W).sum(axis=2)
    A = np.maximum(num / np.maximum(den, 1e-300), 0)
    chi2 = (((S - A[..., None] * G) ** 2) * W).sum(axis=2)
    if alpha_prior is not None:
        if np.isscalar(alpha_prior):
            j = int(np.argmin(np.abs(A_GRID - alpha_prior)))
            pen = np.full(len(A_GRID), np.inf)
            pen[j] = 0
        else:
            pen = ((A_GRID - alpha_prior[0]) / alpha_prior[1]) ** 2
        chi2 = chi2 + pen[None, :]
    prof = chi2.min(axis=1)
    i = int(np.argmin(prof))
    j = int(np.argmin(chi2[i]))
    dof = max(len(S) - 3, 1)
    chi2r = max(prof[i] / dof, 1.0)
    ok = prof <= prof[i] + chi2r  # the interval: a chi^2 rise of one reduced chi^2
    idx = np.nonzero(ok)[0]
    return dict(
        d=float(D_GRID[i]),
        lo=float(D_GRID[idx.min()]),
        hi=float(D_GRID[idx.max()]),
        alpha=float(A_GRID[j]),
        chi2r=float(prof[i] / dof),
        prof=prof,
        edge_lo=bool(idx.min() == 0),
        edge_hi=bool(idx.max() == len(D_GRID) - 1),
    )


def fit_curvature(S, V, n, k0=2, zmin=5.0, tau=0.15, nb=40, fmax=0.25):
    """the log-domain fall-off fit tried after the disc fit (killed on real stacks, kept for the record): over the
    contiguous run of bins from k0 with z >= zmin, least squares of log P_k = log A - alpha log f_k - 4 pi^2 sigma^2 f_k^2
    (P_k = S_k / n_k; a Gaussian blur of sigma sensor px), weights 1 / (1 / z^2 + tau^2). Returns (sigma^2, its SE,
    alpha, the last valid f). On real defocus the valid band shrinks with blur and alpha absorbs the curvature."""
    S, V, n = np.asarray(S, float), np.asarray(V, float), np.asarray(n, float)
    fc = (np.arange(nb) + 0.5) * fmax / nb
    z = S / np.sqrt(np.maximum(V, 1e-30))
    k = k0
    while k < nb and z[k] >= zmin:
        k += 1
    if k - k0 < 4:
        return math.nan, math.nan, math.nan, fc[k0]
    sl = slice(k0, k)
    y, f, w = np.log(S[sl] / n[sl]), fc[sl], 1.0 / (1.0 / z[sl] ** 2 + tau**2)
    X = np.column_stack([np.ones(k - k0), -np.log(f), -4 * np.pi**2 * f**2])
    C = np.linalg.inv((X.T * w) @ X)
    b = C @ ((X.T * w) @ y)
    chi2r = max(float(((y - X @ b) ** 2 * w).sum()) / max(k - k0 - 3, 1), 1.0)
    return float(b[2]), float(math.sqrt(C[2, 2] * chi2r)), float(b[1]), float(fc[k - 1])


# ---------------------------------------------------------------------------------------------------------------------
# synthetic frames for the self-tests
# ---------------------------------------------------------------------------------------------------------------------
def synth_scene(n=512, alpha=2.0, edges=3, contrast=0.3, mean=2000.0, seed=0):
    """a full-resolution (sensor px) scene in DN above black: a random-phase texture with |S|^2 ~ f^-alpha (relative sd
    `contrast` of the mean) plus `edges` straight steps of random orientation"""
    rng = np.random.default_rng(seed)
    fy = np.fft.fftfreq(n)[:, None]
    fx = np.fft.fftfreq(n)[None, :]
    f = np.hypot(fy, fx)
    f[0, 0] = 1.0
    amp = f ** (-alpha / 2)
    amp[0, 0] = 0
    tex = np.real(np.fft.ifft2(amp * np.exp(2j * np.pi * rng.random((n, n)))))
    tex *= contrast * mean / tex.std()
    yy, xx = np.mgrid[0:n, 0:n] - n / 2
    img = mean + tex
    for _ in range(edges):
        t = rng.uniform(0, np.pi)
        off = rng.uniform(-n / 4, n / 4)
        img += rng.uniform(-0.3, 0.3) * mean * (np.cos(t) * xx + np.sin(t) * yy > off)
    return np.maximum(img, 1.0)


def blur_full(img, d, fnum=5.6, pitch_um=4.39, sigma0=0.6, line=None):
    """blur a full-resolution image with the floor (diffraction x Gaussian sigma0) and a disc of diameter d, or with a
    motion line of `line` = (length px, angle rad) instead of the disc"""
    n0, n1 = img.shape
    fy = np.fft.fftfreq(n0)[:, None]
    fx = np.fft.fftfreq(n1)[None, :]
    f = np.hypot(fy, fx)
    H = diffraction_mtf(f, fnum, pitch_um) * np.exp(-2 * (np.pi * sigma0 * f) ** 2)
    if line is not None:
        L, a = line
        H = H * np.sinc(L * (fx * math.cos(a) + fy * math.sin(a)))
    else:
        H = H * disc_mtf(f.ravel(), d).reshape(f.shape)
    return np.real(np.fft.ifft2(np.fft.fft2(img) * H))


def sample_greens(img, a, b, seed=1):
    """G1 at sensor (2i, 2j+1), G2 at (2i+1, 2j) (RGGB), Poisson-Gaussian noise var = a m + b (DN). -> g1, g2, d12"""
    rng = np.random.default_rng(seed)
    g1 = img[0::2, 1::2]
    g2 = img[1::2, 0::2]

    def noisy(g):
        return g + rng.standard_normal(g.shape) * np.sqrt(a * np.maximum(g, 0) + b)

    # G2 at (2i+1, 2j) sits +0.5 plane px down and -0.5 plane px left of G1 at (2i, 2j+1)
    return noisy(g1), noisy(g2), (0.5, -0.5)


def r5m2_noise(iso):
    """R5 Mark II noise line for synthetic tests (KNOWLEDGE section 4: a ~ 2.63 ISO / 1000; b_g from the strip table,
    interpolated in log ISO). A test assumption, not a runtime table."""
    a = 2.63 * iso / 1000.0
    isos = np.array([100, 400, 1600, 3200, 6400, 12800, 25600, 51200], float)
    bs = np.array([19, 99, 153, 554, 1970, 7807, 31000, 124000], float)
    b = float(np.exp(np.interp(math.log(iso), np.log(isos), np.log(bs))))
    return a, b


def _selftest():
    # J1 check against its power series
    for x in (0.5, 3.8317, 10.0, 50.0):
        s = sum((-1) ** m / (math.factorial(m) * math.factorial(m + 1)) * (x / 2) ** (2 * m + 1) for m in range(80))
        print(f'J1({x}) trapezoid {float(bessel_j1(np.array([x]))[0]):+.6f}  series {s:+.6f}')
    # null: white noise only, z should have sd ~ 1
    rng = np.random.default_rng(5)
    zs = []
    for s in range(20):
        g1, g2 = rng.standard_normal((240, 240)), rng.standard_normal((240, 240))
        zs.append(zprof(radial(cross_spectrum(g1, g2, (0.5, -0.5)))))
    zs = np.array(zs)[:, 2:]
    print(f'null z: mean {zs.mean():+.3f} sd {zs.std():.3f} (40 bins, 240 plane px, 20 draws)')
    print('synthetic recovery (scene alpha 2, 3 edges, 480 sensor px, f/5.6, sigma0 0.6):')
    print(' ISO    d_true  cut_run  1.22/cut  d_fit [lo, hi]  alpha  chi2r')
    for iso in (100, 1600, 12800):
        a, b = r5m2_noise(iso)
        for d in (0.0, 2.0, 4.0, 8.0, 16.0):
            img = synth_scene(n=480, seed=3)
            bl = blur_full(img, d)
            g1, g2, d12 = sample_greens(bl, a, b, seed=7)
            rp = radial(cross_spectrum(g1, g2, d12))
            fc = cutoff_run(rp)
            r = fit_blur(rp, 5.6, 4.39)
            print(
                f'{iso:6d} {d:6.1f} {fc:8.4f} {1.22 / fc:9.2f}  {r["d"]:6.2f} [{r["lo"]:.2f}, {r["hi"]:.2f}]  {r["alpha"]:.2f}  {r["chi2r"]:.2f}'
            )


if __name__ == '__main__':
    _selftest()
