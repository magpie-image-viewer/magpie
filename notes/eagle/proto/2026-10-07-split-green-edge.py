# PROTOTYPE, not runtime code
"""Split-Green Edge Fit (proposed name "Edge Spread"): a RAW edge-width estimator for one AF zone.

Written by eagle on 2026-10-07 for the RAW edge proposal (notes/eagle/2026-10-07-raw-edge-proposal.md).
numpy only. Synthetic data only. Readable first: no speed tricks.

Idea in one paragraph
---------------------
The two green planes of an RGGB mosaic (G1 and G2) see the same scene through independent noise. We DETECT edge pieces on
one green plane and FIT the edge width on the other one, then swap the roles (two folds). Because the selection and the
measurement use independent noise, the fitted width is not biased toward "sharp" by the selection (no winner's curse), and
the contrast test on the fit plane is an honest significance test even on pure noise. The fit uses the true sensor
positions of the Bayer samples, projected on the edge normal (slanted-edge style), so the G1/G2 offset and the half-res
sampling do not blur the estimate. Detection uses elongated oriented filters (edge and ridge, 8 orientations) so thin
lines and low-contrast straight edges are found at high ISO. A connected contour is cut into short pieces (one tile
each); every piece has its own position, base and amplitude, the contour shares one sigma (profile likelihood summed
over the pieces). Each contour is fitted with a blurred step (erf) and with a blurred thin line (Gaussian ridge); the
lower chi^2 wins. A contour is valid if its contrast is significant ON THE FIT PLANE, its chi^2 is near 1 and its
sigma is precise. The zone reading is the "sharpest credible" valid contour (smallest log2 sigma + 1 sd), averaged over
the two folds; with no valid contour the zone reads "low SNR" (something significant but not measurable) or
"no detail". Optionally R and B are fitted too (own base and amplitude, shared position and sigma).

Units
-----
- Sensor px: one photosite. Every position and every sigma reported by this file is in sensor px.
- Half-res px: one sample of one Bayer plane (2 sensor px). Detection runs on the half-res planes.
- DN: black-subtracted raw counts (14-bit scale). Noise model var = a * mean + b (a in DN, b in DN^2).

Observation model
-----------------
G_p(i, j) = f(x_p(i, j)) + n,   f = scene (*) PSF,   PSF ~ Gaussian(sigma) (optics + OLPF + pixel aperture, one number),
n ~ Poisson-Gaussian: var(n) = a * f + b, independent between samples and between G1 and G2.
Bayer RGGB sites (row, col) in sensor px: R (2i, 2j), G1 (2i, 2j+1), G2 (2i+1, 2j), B (2i+1, 2j+1).

Sections
--------
1. small numeric helpers (erf, Gaussian kernels, separable convolution, connected components)
2. synthetic scenes and the Bayer/noise renderer
3. the estimator (detect on one plane, fit on the other, pool)
4. checks: recovery table, pure noise, blurred background, mixed zone, texture, CRLB, e2-style averaging, the Gemini CCST
Run: .venv/bin/python notes/eagle/proto/2026-10-07-split-green-edge.py [--quick]
"""

import sys
import time

import numpy as np

# ---------------------------------------------------------------------------------------------------------------------
# Parameters of the estimator (all units stated)
# ---------------------------------------------------------------------------------------------------------------------
SIGMA_DET = 1.0  # half-res px: Gaussian scale of the detection gradient
Z_PIX = 3.0  # detection: gradient magnitude / its noise sd, per pixel after non-maximum suppression
MIN_PIX = 5  # detection: minimum pixels per connected edge component (contour) and per piece
PIECE = 12  # half-res px: pieces are the parts of a contour inside one PIECE x PIECE tile (short = nearly straight)
Z_PIECE = 4.0  # detection: mean z over a piece
BAND = 12.0  # sensor px: fit samples within +-BAND of the piece centre along the normal
U0_COARSE = np.arange(-3.0, 3.0001, 0.25)  # sensor px: edge position offsets searched along the normal (coarse)
U0_FINE = np.arange(-0.2, 0.2001, 0.05)  # sensor px: refinement around the coarse best u0, per sigma
SIG_GRID = np.geomspace(0.35, 8.0, 46)  # sensor px: blur sigmas searched (common grid: profiles add across pieces)
T_CONTRAST = 6.0  # validity: combined |C| / se(C) of a contour on the FIT plane (calibrated on pure noise below)
CHI2_MAX = 1.6  # validity: reduced chi^2 of the chosen model (rejects texture, corners, double edges)
SD_LOG2_MAX = 0.40  # validity: sd of log2(sigma) of one contour in one fold (0.40 ~ +-32 %)
SD_ZONE_MAX = 0.25  # zone: sd of the pooled log2(sigma) needed for a "detail" reading (0.25 ~ +-19 %)
Z_UCB = 1.0  # zone: the reading is the valid contour with the smallest log2(sigma) + Z_UCB * sd ("sharpest credible")


# ---------------------------------------------------------------------------------------------------------------------
# 1. helpers
# ---------------------------------------------------------------------------------------------------------------------
def erf(x):
    """erf by Abramowitz & Stegun 7.1.26 (abs error < 1.5e-7); numpy has no erf and scipy is not allowed"""
    x = np.asarray(x, float)
    s = np.sign(x)
    ax = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * ax)
    poly = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))))
    return s * (1.0 - poly * np.exp(-ax * ax))


def Phi(x):
    """standard normal CDF: the edge spread function of a Gaussian PSF"""
    return 0.5 * (1.0 + erf(x / np.sqrt(2.0)))


def gauss_kernels(sigma):
    """1-D Gaussian g and its derivative dg (per px), radius 3 sigma; g sums to 1, dg is the exact derivative of g"""
    r = int(np.ceil(3.0 * sigma))
    x = np.arange(-r, r + 1, dtype=float)
    g = np.exp(-0.5 * (x / sigma) ** 2)
    g /= g.sum()
    dg = -x / sigma**2 * g
    return g, dg


def conv1(img, k, axis):
    """1-D convolution along one axis with reflect padding (same size)"""
    r = len(k) // 2
    pad = [(0, 0), (0, 0)]
    pad[axis] = (r, r)
    p = np.pad(img, pad, mode='reflect')
    out = np.zeros_like(img, dtype=float)
    n = img.shape[axis]
    for t, kv in enumerate(k[::-1]):  # true convolution
        sl = [slice(None), slice(None)]
        sl[axis] = slice(t, t + n)
        out += kv * p[tuple(sl)]
    return out


def conv_sep(img, ky, kx):
    return conv1(conv1(img, ky, 0), kx, 1)


def components(mask):
    """8-connected components of a boolean mask; returns a list of (rows, cols) index arrays (simple flood fill)"""
    lab = np.zeros(mask.shape, int)
    out = []
    H, W = mask.shape
    for i0, j0 in zip(*np.nonzero(mask)):
        if lab[i0, j0]:
            continue
        stack = [(i0, j0)]
        lab[i0, j0] = len(out) + 1
        pts = []
        while stack:
            i, j = stack.pop()
            pts.append((i, j))
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    ii, jj = i + di, j + dj
                    if 0 <= ii < H and 0 <= jj < W and mask[ii, jj] and not lab[ii, jj]:
                        lab[ii, jj] = len(out) + 1
                        stack.append((ii, jj))
        pts = np.array(pts)
        out.append((pts[:, 0], pts[:, 1]))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# 2. synthetic scenes and renderer
# ---------------------------------------------------------------------------------------------------------------------
N_HALF = 128  # half-res px per plane side: a 256 sensor px zone
G1_OFF = (0.0, 1.0)  # (row, col) sensor offset of G1 in the 2x2 RGGB cell
G2_OFF = (1.0, 0.0)
R_OFF = (0.0, 0.0)
B_OFF = (1.0, 1.0)
RB_SCALE = (0.55, 0.45)  # synthetic R and B response relative to green for a grey scene (white-balance-like)


def plane_coords(off, n=N_HALF):
    """sensor (row, col) of every sample of a plane"""
    i, j = np.mgrid[0:n, 0:n].astype(float)
    return 2.0 * i + off[0], 2.0 * j + off[1]


def iso_noise(iso):
    """ISO-like noise terms on an R5 Mark II-like 14-bit scale.
    a = 2.633 * ISO / 1000 DN per electron: the measured median (notes/2026-10-06-rawdetail-v2-spike.md, line 68).
    b = (2.5 e- read noise * a)^2 + 19 DN^2: an ASSUMED read noise that reproduces the measured b range (19 at ISO 100,
    ~7900 at ISO 12800, same note). Synthetic only."""
    a = 2.633e-3 * iso
    b = (2.5 * a) ** 2 + 19.0
    return a, b


def edge_scene(theta, sigma, lo, hi, c=(128.0, 128.0), off=0.0):
    """straight edge, normal angle theta (rad), Gaussian blur sigma (sensor px): f = lo + (hi-lo) Phi(d / sigma)"""
    ny, nx = np.sin(theta), np.cos(theta)

    def f(y, x):
        d = (y - c[0]) * ny + (x - c[1]) * nx - off
        return lo + (hi - lo) * Phi(d / sigma)

    return f


def line_scene(theta, sigma, base, amp, width, c=(128.0, 128.0), off=0.0):
    """thin line (bar) of `width` sensor px and amplitude amp on a flat base, Gaussian blur sigma (sensor px).
    The blurred profile is base + amp [Phi((d + w/2)/s) - Phi((d - w/2)/s)]; its own sigma is ~sqrt(s^2 + w^2/12)."""
    ny, nx = np.sin(theta), np.cos(theta)

    def f(y, x):
        d = (y - c[0]) * ny + (x - c[1]) * nx - off
        return base + amp * (Phi((d + width / 2) / sigma) - Phi((d - width / 2) / sigma))

    return f


def gauss_blur_fft(img, sigma):
    """Gaussian blur by FFT (periodic); sigma in px of img"""
    H, W = img.shape
    fy = np.fft.fftfreq(H)[:, None]
    fx = np.fft.fftfreq(W)[None, :]
    tf = np.exp(-2.0 * np.pi**2 * sigma**2 * (fx**2 + fy**2))
    return np.real(np.fft.ifft2(np.fft.fft2(img) * tf))


def texture_scene(rng, sigma, base, rms, n_sensor=256):
    """random texture on the sensor grid: white noise blurred by `sigma` sensor px, scaled to `rms` DN, plus base"""
    w = rng.standard_normal((n_sensor, n_sensor))
    t = gauss_blur_fft(w, sigma)
    t *= rms / t.std()
    img = base + t

    def f(y, x):
        return img[np.clip(np.rint(y).astype(int), 0, n_sensor - 1), np.clip(np.rint(x).astype(int), 0, n_sensor - 1)]

    return f


def render(f, a, b, rng, rb=False):
    """G1 and G2 planes (DN, black subtracted) of scene f with Poisson-Gaussian noise var = a m + b;
    with rb=True also R and B (scene scaled by RB_SCALE): returns G1, G2, R, B"""
    out = []
    planes = [(G1_OFF, 1.0), (G2_OFF, 1.0)] + ([(R_OFF, RB_SCALE[0]), (B_OFF, RB_SCALE[1])] if rb else [])
    for off, sc in planes:
        y, x = plane_coords(off)
        m = np.maximum(sc * f(y, x), 0.0)
        if a > 0:
            shot = a * rng.poisson(m / a)
        else:
            shot = m
        out.append(shot + rng.normal(0.0, np.sqrt(b), m.shape))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# 3. the estimator
# ---------------------------------------------------------------------------------------------------------------------
N_ORIENT = 8  # detection: orientations of the elongated filters over [0, pi)
SIG_ACROSS = 1.0  # half-res px: filter scale across the edge or line
SIG_ALONG = 3.0  # half-res px: filter scale along it (averages noise along a straight structure)


def oriented_kernels():
    """elongated detection kernels on the half-res grid: for each orientation theta (the NORMAL direction),
    an edge kernel (first derivative of a Gaussian across x Gaussian along) and a ridge kernel (minus the second
    derivative across, made exactly zero-mean on the grid). u = across, v = along, both in half-res px.
    Returns a list of (kind, theta, kernel)."""
    r = int(np.ceil(3.0 * SIG_ALONG))
    yy, xx = np.mgrid[-r : r + 1, -r : r + 1].astype(float)
    out = []
    for k in range(N_ORIENT):
        th = np.pi * k / N_ORIENT
        u = xx * np.cos(th) + yy * np.sin(th)
        v = -xx * np.sin(th) + yy * np.cos(th)
        env = np.exp(-0.5 * (u / SIG_ACROSS) ** 2 - 0.5 * (v / SIG_ALONG) ** 2)
        ke = -u / SIG_ACROSS**2 * env  # odd in u: zero-mean
        kr = (1.0 - (u / SIG_ACROSS) ** 2) * env  # Mexican-hat profile across: positive on a bright line
        kr -= kr.mean()
        out.append(('edge', th, ke))
        out.append(('ridge', th, kr))
    return out


_KERNELS = None


def conv_fft(img, k):
    """same-size 2-D convolution by FFT with reflect padding (no wrap-around at the zone border)"""
    r = k.shape[0] // 2
    p = np.pad(img, r, mode='reflect')
    H, W = p.shape
    K = np.zeros((H, W))
    K[: k.shape[0], : k.shape[1]] = k
    K = np.roll(K, (-r, -r), axis=(0, 1))  # kernel centre at (0, 0)
    out = np.real(np.fft.ifft2(np.fft.fft2(p) * np.fft.fft2(K)))
    return out[r:-r, r:-r]


def detect_pieces(D, a, b):
    """edge and line pieces on detection plane D (half-res, DN).
    For every pixel: z = max over orientations and kinds of |k * D| / sd(k * D), with sd(k * D) = sqrt(a m + b) ||k||_2
    for independent noise of local variance a m + b. Elongated kernels average noise ALONG the structure, so a straight
    thin line or a low-contrast edge reaches a usable z where an isotropic gradient does not (sqrt(2 sqrt(pi) SIG_ALONG)
    ~ 3.3x in amplitude SNR over a 1-px-long isotropic filter, less in practice because ||k|| also changes).
    Non-maximum suppression across the structure, hysteresis-free threshold Z_PIX, 8-connected contours, pieces = contour
    within one PIECE x PIECE tile. Returns pieces and the D-plane local mean (DN)."""
    global _KERNELS
    if _KERNELS is None:
        _KERNELS = oriented_kernels()
    gl, _ = gauss_kernels(2.0)
    m = conv_sep(D, gl, gl)  # local mean, DN
    sd_n = np.sqrt(np.maximum(a * np.maximum(m, 0.0) + b, 1e-9))
    z = np.zeros(D.shape)
    th_best = np.zeros(D.shape)
    for kind, th, k in _KERNELS:
        zk = np.abs(conv_fft(D, k)) / (sd_n * np.sqrt((k**2).sum()))
        better = zk > z
        z[better] = zk[better]
        th_best[better] = th
    # non-maximum suppression along the normal (4 direction bins of the best orientation)
    q = (np.rint(th_best / (np.pi / 4)).astype(int)) % 4  # 0: x, 1: diag, 2: y, 3: anti-diag
    steps = {0: (0, 1), 1: (1, 1), 2: (1, 0), 3: (1, -1)}
    zp = np.pad(z, 1, mode='constant')
    keep = np.zeros(z.shape, bool)
    H, W = z.shape
    for k, (di, dj) in steps.items():
        sel = q == k
        fwd = zp[1 + di : 1 + di + H, 1 + dj : 1 + dj + W]
        bwd = zp[1 - di : 1 - di + H, 1 - dj : 1 - dj + W]
        keep |= sel & (z >= fwd) & (z >= bwd)
    cand = keep & (z >= Z_PIX)
    # structure tensor for the piece normals: the filter bank's orientation is quantised to 180/N_ORIENT deg, too
    # coarse for a 24 sensor px piece (an 11 deg error smears the projected profile by ~2 px). The tensor of the
    # sigma-1 gradient, smoothed over sigma 2, gives a continuous orientation; noise adds a multiple of the identity
    # to its expectation, so the orientation is unbiased. Works on lines too (the two flanks have the same axis).
    g, dg = gauss_kernels(1.0)
    gx = conv_sep(D, g, dg)
    gy = conv_sep(D, dg, g)
    Jxx = conv_sep(gx * gx, gl, gl)
    Jyy = conv_sep(gy * gy, gl, gl)
    Jxy = conv_sep(gx * gy, gl, gl)
    bd = int(np.ceil(2 * SIG_ACROSS))
    cand[:bd, :] = cand[-bd:, :] = cand[:, :bd] = cand[:, -bd:] = False
    pieces = []
    for ic, (rows, cols) in enumerate(components(cand)):
        if len(rows) < MIN_PIX:
            continue
        tiles = (rows // PIECE) * 1000 + (cols // PIECE)
        for t in np.unique(tiles):
            s = tiles == t
            if s.sum() < MIN_PIX:
                continue
            r, c = rows[s], cols[s]
            zm = z[r, c].mean()
            if zm < Z_PIECE:
                continue
            # piece normal: principal axis of the summed structure tensor over the piece (angle from the column axis)
            sxx, syy, sxy = Jxx[r, c].sum(), Jyy[r, c].sum(), Jxy[r, c].sum()
            ang = 0.5 * np.arctan2(2.0 * sxy, sxx - syy)
            # (row, col) unit normal: theta is measured from the column axis toward the row axis
            pieces.append(dict(rows=r, cols=c, normal=(np.sin(ang), np.cos(ang)), zmean=zm, comp=ic))
    return pieces, m


def fit_grid(d, y, w, model, U, S):
    """least squares at every grid point (U[k], S[k]) (any equal-shape arrays of u0 and sigma, sensor px), with the
    linear parameters (base, amplitude) solved in closed form (variable projection). d: sample distance along the normal
    (sensor px); y: DN; w = 1/var. Returns chi2, amplitude and its standard error, each of U's shape.
    No slope term: a slope is nearly degenerate with a wide erf inside a +-12 px band and biased wide edges low."""
    t = (d[None, :] - U.reshape(-1, 1)) / S.reshape(-1, 1)
    if model == 'edge':
        shape = Phi(t)
    else:  # 'line': Gaussian ridge of sd sigma
        shape = np.exp(-0.5 * t * t)
    # 2x2 weighted normal equations for (base, amp), written out
    sw = w.sum()
    s1 = (shape * w).sum(1)
    s2 = (shape * shape * w).sum(1)
    sy = (y * w).sum()
    s1y = (shape * (y * w)).sum(1)
    det = sw * s2 - s1 * s1
    det = np.where(det > 1e-12 * sw * s2 + 1e-300, det, np.inf)
    base = (s2 * sy - s1 * s1y) / det
    amp = (sw * s1y - s1 * sy) / det
    resid = y[None, :] - base[:, None] - amp[:, None] * shape
    chi2 = (resid * resid * w[None, :]).sum(1)
    se_amp = np.sqrt(sw / det)
    return chi2.reshape(U.shape), amp.reshape(U.shape), se_amp.reshape(U.shape)


def profile_multi(chans, model):
    """profile chi2 over SIG_GRID (minimised over the shared edge position u0) for one piece and one model.
    chans: list of (d, y, w), one per fitted colour plane. Every plane has its own base and amplitude (a colour edge
    has a different step in each channel); position u0 and blur sigma are shared (no lateral chromatic aberration and
    one PSF width for all channels: an ASSUMPTION, see the proposal). Returns the profile chi2 and the combined
    contrast significance sqrt(sum_c t_c^2) at each sigma."""
    Uc, Sc = np.meshgrid(U0_COARSE, SIG_GRID, indexing='ij')
    chi2 = sum(fit_grid(d, y, w, model, Uc, Sc)[0] for d, y, w in chans)
    ub = U0_COARSE[np.argmin(chi2, 0)]  # coarse best u0 per sigma
    Uf = ub[None, :] + U0_FINE[:, None]
    Sf = np.broadcast_to(SIG_GRID[None, :], Uf.shape)
    chi2f, t2 = 0.0, 0.0
    for d, y, w in chans:
        c2, amp, se = fit_grid(d, y, w, model, Uf, Sf)
        chi2f = chi2f + c2
        t2 = t2 + (amp / se) ** 2
    k = np.argmin(chi2f, 0)
    cols = np.arange(len(SIG_GRID))
    return chi2f[k, cols], np.sqrt(t2[k, cols])


def profile_piece(d, y, w, model):
    """single-plane form of profile_multi"""
    return profile_multi([(d, y, w)], model)


def sigma_from_profile(prof):
    """minimum of a chi2 profile on SIG_GRID: sigma (parabola vertex in log2 sigma) and sd(log2 sigma) from the
    curvature, chi2(x) ~ chi2min + (x - x0)^2 / sd^2. At the lower grid bound the edge is "at least this sharp":
    one-sided sd from where chi2 rises by 1. At the upper bound: undetermined (sd = inf)."""
    x = np.log2(SIG_GRID)
    k = int(np.argmin(prof))
    if k == len(x) - 1:
        return SIG_GRID[k], np.inf
    if k == 0:
        above = np.nonzero(prof - prof[0] > 1.0)[0]
        return SIG_GRID[0], (x[above[0]] - x[0]) if len(above) else np.inf
    near = prof - prof[k] <= 9.0
    lo, hi = k, k
    while lo > 0 and near[lo - 1]:
        lo -= 1
    while hi < len(x) - 1 and near[hi + 1]:
        hi += 1
    lo, hi = min(lo, k - 1), max(hi, k + 1)
    c = np.polyfit(x[lo : hi + 1], prof[lo : hi + 1], 2)
    if c[0] <= 0:
        return SIG_GRID[k], np.inf
    x0 = -c[1] / (2 * c[0])
    if abs(x0 - x[k]) > (x[1] - x[0]):
        x0 = x[k]
    return 2.0**x0, np.sqrt(2.0 / c[0])


def measure_fold(D, F, offD, offF, a, b, extra=()):
    """detect on plane D, fit on plane F (independent noise). One result per CONTOUR (connected edge component):
    every piece of a contour keeps its own position, base and amplitude, the contour shares one sigma, so the
    profile chi2(sigma) of the contour is the sum of its pieces' profiles (profile likelihood).
    extra: optional further fit planes [(plane, offset)], e.g. R and B ("full-res" fit). Their weights come from their
    own local mean smoothed over sigma 2 half px (weakly dependent on their own noise; negligible at this smoothing)."""
    pieces, mD = detect_pieces(D, a, b)
    yF, xF = plane_coords(offF)
    gl, _ = gauss_kernels(2.0)
    extra = [(P, plane_coords(o), conv_sep(P, gl, gl)) for P, o in extra]
    contours = {}
    for p in pieces:
        ny, nx = p['normal']
        py = 2.0 * p['rows'] + offD[0]  # piece pixel positions in sensor px (D-plane sites)
        px = 2.0 * p['cols'] + offD[1]
        cy, cx = py.mean(), px.mean()
        s_pix = (py - cy) * (-nx) + (px - cx) * ny  # tangent coordinate of the piece pixels
        half = np.abs(s_pix).max() + 2.0
        dd = (yF - cy) * ny + (xF - cx) * nx  # F samples in the oriented band
        ss = (yF - cy) * (-nx) + (xF - cx) * ny
        sel = (np.abs(dd) <= BAND) & (np.abs(ss) <= half)
        if sel.sum() < 30:
            continue
        # weights: variance from the D-plane local mean at the same index (independent of F's noise)
        w = 1.0 / (a * np.maximum(mD[sel], 0.0) + b)
        chans = [(dd[sel], F[sel], w)]
        nsamp = int(sel.sum())
        for P, (yP, xP), mP in extra:
            dP = (yP - cy) * ny + (xP - cx) * nx
            sP = (yP - cy) * (-nx) + (xP - cx) * ny
            sl = (np.abs(dP) <= BAND) & (np.abs(sP) <= half)
            chans.append((dP[sl], P[sl], 1.0 / (a * np.maximum(mP[sl], 0.0) + b)))
            nsamp += int(sl.sum())
        c = contours.setdefault(
            p['comp'], dict(prof={'edge': 0.0, 'line': 0.0}, t2={'edge': 0.0, 'line': 0.0}, n=0, npieces=0)
        )
        for model in ('edge', 'line'):
            prof, tt = profile_multi(chans, model)
            c['prof'][model] = c['prof'][model] + prof
            c['t2'][model] = c['t2'][model] + tt**2  # t^2 adds across independent pieces (at each sigma)
        c['n'] += nsamp
        c['npieces'] += len(chans)  # base and amp per plane per piece; u0 shared (counted once per plane: conservative)
    out = []
    for c in contours.values():
        model = min(('edge', 'line'), key=lambda m: c['prof'][m].min())
        prof = c['prof'][model]
        sigma, sd = sigma_from_profile(prof)
        k = int(np.argmin(prof))
        dof = c['n'] - 3 * c['npieces'] - 1  # base, amp, u0 per piece; one shared sigma
        chi2r = prof[k] / max(dof, 1)
        sd *= np.sqrt(max(chi2r, 1.0))  # model misfit inflates the uncertainty (quasi-likelihood)
        t = np.sqrt(c['t2'][model][k])
        r = dict(model=model, sigma=sigma, sd_log2=sd, chi2r=chi2r, t=t, n=c['n'], npieces=c['npieces'])
        # a minimum at the lower grid bound (0.35 sensor px) is below the physical floor (pixel aperture 0.29 +
        # OLPF + diffraction ~ 0.6-0.8 sensor px): a noise or aliasing fit, not an edge width. Not valid.
        r['floor'] = k == 0
        r['valid'] = (t >= T_CONTRAST) and (chi2r <= CHI2_MAX) and (sd <= SD_LOG2_MAX) and not r['floor']
        out.append(r)
    return out


def weighted_quantile(x, w, q):
    o = np.argsort(x)
    x, w = x[o], w[o]
    if len(x) == 1:
        return x[0]
    cw = np.cumsum(w) - 0.5 * w
    return np.interp(q * w.sum(), cw, x)


def sharpest_credible(valid):
    """the valid contour with the smallest upper confidence bound log2(sigma) + Z_UCB sd: the sharpest edge we are
    sure of. Returns (log2 sigma, sd) or None. A zone holds one focus plane; a soft background or a soft part of
    the subject has wider edges and cannot pull the reading up, and a sharp edge needs a small sd to win."""
    if not valid:
        return None
    best = min(valid, key=lambda r: np.log2(r['sigma']) + Z_UCB * r['sd_log2'])
    return np.log2(best['sigma']), best['sd_log2']


def edge_spread(G1, G2, a, b, R=None, B=None):
    """zone reading. Fold A detects on G1 and fits on G2, fold B the reverse (independent noise in each fold).
    With R and B given, both folds also fit R and B ("full-res" fit; R and B are then shared by the two folds, so
    the fold average is no longer two independent halves).
    Returns dict: state ('detail', 'lowsnr', 'nodetail'); sigma (sensor px): the fold average of the sharpest
    credible contour; sd_log2 of it; sigma_q25 and sigma_med: information-weighted quantiles over all valid
    contours (reported for comparison); counts and per-contour results."""
    extA = [] if R is None else [(R, R_OFF), (B, B_OFF)]
    fA = measure_fold(G1, G2, G1_OFF, G2_OFF, a, b, extA)
    fB = measure_fold(G2, G1, G2_OFF, G1_OFF, a, b, extA)
    items = fA + fB
    valid = [r for r in items if r['valid']]
    signif = [r for r in items if r['t'] >= T_CONTRAST]
    res = dict(n_items=len(items), n_valid=len(valid), items=items)
    picks = [p for p in (sharpest_credible([r for r in f if r['valid']]) for f in (fA, fB)) if p is not None]
    if picks:
        x = np.mean([p[0] for p in picks])
        sd = np.sqrt(sum(p[1] ** 2 for p in picks)) / len(picks)
    if picks and sd <= SD_ZONE_MAX:
        xs = np.log2([r['sigma'] for r in valid])
        w = 1.0 / np.array([max(r['sd_log2'], 0.03) ** 2 for r in valid])
        res.update(
            state='detail',
            sigma=2.0**x,
            sd_log2=sd,
            sigma_q25=2.0 ** weighted_quantile(xs, w, 0.25),
            sigma_med=2.0 ** weighted_quantile(xs, w, 0.5),
        )
    else:
        res.update(
            state='lowsnr' if signif else 'nodetail', sigma=np.nan, sd_log2=np.nan, sigma_q25=np.nan, sigma_med=np.nan
        )
    return res


# ---------------------------------------------------------------------------------------------------------------------
# 4. checks
# ---------------------------------------------------------------------------------------------------------------------
ISOS = (100, 1600, 6400, 12800, 25600)


def summarize(vals):
    v = np.array([x for x in vals if np.isfinite(x)])
    if len(v) == 0:
        return '   --  [  --,   --]'
    return '%5.2f [%4.2f, %4.2f]' % (np.median(v), np.percentile(v, 25), np.percentile(v, 75))


def check_recovery(rng, trials):
    print(
        '\n== 1. Recovery of known blur: median sigma_hat [IQR] in sensor px, detail share; random angle and offset =='
    )
    scenes = {
        'edge C=800 (600->1400 DN)': lambda th, s, o: edge_scene(th, s, 600.0, 1400.0, off=o),
        'edge C=200 (900->1100 DN)': lambda th, s, o: edge_scene(th, s, 900.0, 1100.0, off=o),
        'thin line w=1 px, A=-600 on 1400': lambda th, s, o: line_scene(th, s, 1400.0, -600.0, 1.0, off=o),
    }
    sigmas = (0.7, 1.0, 1.5, 2.5, 4.0)
    for name, mk in scenes.items():
        print('\n  ' + name)
        print('  ISO    ' + ''.join('  true %.1f           ' % s for s in sigmas))
        for iso in ISOS:
            a, b = iso_noise(iso)
            row = '  %-6d' % iso
            for s in sigmas:
                est, det = [], 0
                for _ in range(trials):
                    th = rng.uniform(0, np.pi)
                    G1, G2 = render(mk(th, s, rng.uniform(-1, 1)), a, b, rng)
                    r = edge_spread(G1, G2, a, b)
                    if r['state'] == 'detail':
                        det += 1
                        est.append(r['sigma'])
                row += ' %s %3.0f%%' % (summarize(est), 100.0 * det / trials)
            print(row)
    print('  (line: the truth of the fitted Gaussian ridge is ~sqrt(s^2 + w^2/12): 0.76, 1.04, 1.53, 2.52, 4.01)')


def check_null(rng, trials):
    print('\n== 2. Pure noise (flat 1000 DN): state counts and false contours ==')
    for iso in ISOS:
        a, b = iso_noise(iso)
        states, npc, nvalid, tmax = {}, [], [], []
        for _ in range(trials):
            G1, G2 = render(lambda y, x: np.full(y.shape, 1000.0), a, b, rng)
            r = edge_spread(G1, G2, a, b)
            states[r['state']] = states.get(r['state'], 0) + 1
            npc.append(r['n_items'])
            nvalid.append(r['n_valid'])
            tmax += [it['t'] for it in r['items']]
        tm = ('max t(C) %.1f' % max(tmax)) if tmax else 'no contours'
        print(
            '  ISO %-6d %s  contours/zone mean %.2f  valid/zone mean %.3f  %s'
            % (iso, states, np.mean(npc), np.mean(nvalid), tm)
        )


def check_background(rng, trials):
    print('\n== 3. Blurred background only: texture sigma 4 px rms 150 DN, plus a blurred edge sigma 4 px C=800 ==')
    for iso in ISOS:
        a, b = iso_noise(iso)
        st, est = {}, []
        for _ in range(trials):
            tex = texture_scene(rng, 4.0, 1000.0, 150.0)
            ed = edge_scene(rng.uniform(0, np.pi), 4.0, -400.0, 400.0)
            G1, G2 = render(lambda y, x: tex(y, x) + ed(y, x), a, b, rng)
            r = edge_spread(G1, G2, a, b)
            st[r['state']] = st.get(r['state'], 0) + 1
            if r['state'] == 'detail':
                est.append(r['sigma'])
        print('  ISO %-6d states %s  sigma_hat %s' % (iso, st, summarize(est)))


def check_mixed(rng, trials):
    print('\n== 4. Mixed zone: sharp subject edge sigma 0.8 (left half) + blurred background sigma 4 (right half) ==')
    for iso in ISOS:
        a, b = iso_noise(iso)
        rd, q25, med, st = [], [], [], {}
        for _ in range(trials):
            sharp = edge_scene(rng.uniform(np.pi / 3, 2 * np.pi / 3), 0.8, 600.0, 1400.0, c=(128.0, 64.0))
            bg_tex = texture_scene(rng, 4.0, 1000.0, 150.0)
            bg_edges = [
                edge_scene(rng.uniform(0, np.pi), 4.0, -400.0, 400.0, c=(rng.uniform(40, 216), 192.0)) for _ in range(3)
            ]

            def f(y, x):
                left = sharp(y, x)
                right = bg_tex(y, x) + sum(e(y, x) for e in bg_edges)
                return np.where(x < 128.0, left, right)

            G1, G2 = render(f, a, b, rng)
            r = edge_spread(G1, G2, a, b)
            st[r['state']] = st.get(r['state'], 0) + 1
            if r['state'] == 'detail':
                rd.append(r['sigma'])
                q25.append(r['sigma_q25'])
                med.append(r['sigma_med'])
        print(
            '  ISO %-6d states %s  reading %s | info-weighted q25 %s  median %s'
            % (iso, st, summarize(rd), summarize(q25), summarize(med))
        )
    print('  (the seam at x = 128 is itself an edge between the two halves; its width is the subject side)')


def check_texture(rng, trials):
    print('\n== 5. Texture only (no edges): random texture rms 150 DN on 1000 DN ==')
    for ts in (0.8, 2.5):
        for iso in (100, 6400, 25600):
            a, b = iso_noise(iso)
            st, est, chi = {}, [], []
            for _ in range(trials):
                tex = texture_scene(rng, ts, 1000.0, 150.0)
                G1, G2 = render(tex, a, b, rng)
                r = edge_spread(G1, G2, a, b)
                st[r['state']] = st.get(r['state'], 0) + 1
                chi += [it['chi2r'] for it in r['items'] if it['t'] >= T_CONTRAST]
                if r['state'] == 'detail':
                    est.append(r['sigma'])
            print(
                '  texture sigma %.1f ISO %-6d states %s  sigma_hat %s  median chi2r of significant contours %s'
                % (ts, iso, st, summarize(est), ('%.2f' % np.median(chi)) if chi else '--')
            )


def crlb_sd_log2(sigma, C, base, a, b, theta, margin=6.0):
    """Cramer-Rao bound for sd(log2 sigma) of a straight edge through the zone centre, fitted on ONE green plane:
    every plane sample within +-BAND of the edge and `margin` sensor px inside the zone, parameters
    (base, C, u0, sigma) shared along the edge (the estimator frees base, C and u0 per piece, so it can only be worse),
    var = a m + b. Uses the actual G2 sample positions."""
    y, x = plane_coords(G2_OFF)
    ny, nx = np.sin(theta), np.cos(theta)
    d = (y - 128.0) * ny + (x - 128.0) * nx
    inside = (y > margin) & (y < 256 - margin) & (x > margin) & (x < 256 - margin)
    sel = (np.abs(d) <= BAND) & inside
    d = d[sel]
    t = d / sigma
    m = base + C * Phi(t)
    var = a * m + b
    phi = np.exp(-0.5 * t * t) / np.sqrt(2 * np.pi)
    J = np.stack([np.ones_like(d), Phi(t), -C * phi / sigma, -C * phi * t / sigma], 1)  # d mu / d (base, C, u0, sigma)
    Fm = J.T @ (J / var[:, None])
    cov = np.linalg.inv(Fm)
    return np.sqrt(cov[3, 3]) / sigma / np.log(2.0)  # sd of log2 sigma


def check_crlb(rng, trials):
    print(
        '\n== 6. CRLB vs empirical: sd(log2 sigma), one straight edge through the zone, ONE fold (fit on one plane) =='
    )
    print('  edge C=800 base 600; empirical = sd over trials of the fold\'s weighted median over its contours')
    print('  ISO     sigma  CRLB   empirical  bias(log2)  n')
    for iso in ISOS:
        a, b = iso_noise(iso)
        for s in (0.7, 1.5, 4.0):
            crs, emp = [], []
            for _ in range(trials):
                th = rng.uniform(0.1, np.pi / 2 - 0.1)
                crs.append(crlb_sd_log2(s, 800.0, 600.0, a, b, th))
                G1, G2 = render(edge_scene(th, s, 600.0, 1400.0, off=rng.uniform(-1, 1)), a, b, rng)
                its = [
                    r
                    for r in measure_fold(G1, G2, G1_OFF, G2_OFF, a, b)
                    if r['t'] >= T_CONTRAST and np.isfinite(r['sd_log2'])
                ]
                if its:
                    x = np.log2([r['sigma'] for r in its])
                    w = 1.0 / np.array([max(r['sd_log2'], 0.03) ** 2 for r in its])
                    emp.append(weighted_quantile(x, w, 0.5))
            e = np.std(emp) if len(emp) > 3 else np.nan
            bias = (np.mean(emp) - np.log2(s)) if emp else np.nan
            print('  %-6d  %4.1f   %5.3f  %5.3f      %+6.3f     %d' % (iso, s, np.mean(crs), e, bias, len(emp)))


def check_e2_averaging():
    print(
        '\n== 7. e2-style L = (G1+G2)/2 at the same index vs split-plane true positions (noise-free, true sigma 0.8) =='
    )
    for deg in (0, 45, 90, 135):
        th = np.deg2rad(deg)
        f = edge_scene(th, 0.8, 600.0, 1400.0)
        G1, G2 = render(f, 0.0, 1e-9, np.random.default_rng(0))
        ny, nx = np.sin(th), np.cos(th)
        # L sample placed at the cell centre (row 2i+0.5, col 2j+0.5)
        yL, xL = plane_coords((0.5, 0.5))
        L = 0.5 * (G1 + G2)
        res = {}
        for name, (yy, xx, vv) in {
            'L averaged': (yL, xL, L),
            'G2 alone, true sites': (*plane_coords(G2_OFF), G2),
        }.items():
            d = (yy - 128.0) * ny + (xx - 128.0) * nx
            s = (yy - 128.0) * (-nx) + (xx - 128.0) * ny
            sel = (np.abs(d) <= BAND) & (np.abs(s) <= 20)
            prof, _ = profile_piece(d[sel], vv[sel], np.ones(sel.sum()), 'edge')
            res[name] = sigma_from_profile(prof)[0]
        proj = abs(-ny + nx)  # projection of the G1-G2 offset (-1, +1) on the normal
        pred = np.sqrt(0.8**2 + (proj / 2) ** 2)
        print(
            '  normal %3d deg: L-averaged %.3f (predicted %.3f)  split %.3f'
            % (deg, res['L averaged'], pred, res['G2 alone, true sites'])
        )
    print('  (0 and 90 deg: axis-aligned edges; the plane samples sit every 2 px across the edge, so the fit relies on')
    print('   the model; random angles give dense projected positions, the slanted-edge effect)')


def ccst(G1, G2, rho=1.0):
    """the Gemini report's cross-channel structure tensor: central differences on G1 and G2 (same index, half-res px),
    J = K_rho * [g1x g2x, (g1x g2y + g1y g2x)/2; ., g1y g2y]; returns lambda1, lambda2"""

    def cd(P):
        gx = np.zeros_like(P)
        gy = np.zeros_like(P)
        gx[:, 1:-1] = 0.5 * (P[:, 2:] - P[:, :-2])
        gy[1:-1, :] = 0.5 * (P[2:, :] - P[:-2, :])
        return gx, gy

    g1x, g1y = cd(G1)
    g2x, g2y = cd(G2)
    r = 2
    xk = np.arange(-r, r + 1, dtype=float)
    k = np.exp(-0.5 * (xk / rho) ** 2)
    k /= k.sum()
    J11 = conv_sep(g1x * g2x, k, k)
    J22 = conv_sep(g1y * g2y, k, k)
    J12 = conv_sep(0.5 * (g1x * g2y + g1y * g2x), k, k)
    tr = 0.5 * (J11 + J22)
    disc = np.sqrt(0.25 * (J11 - J22) ** 2 + J12**2)
    return tr + disc, tr - disc


def check_ccst(rng):
    print('\n== 8. Gemini CCST checks (half-res px, as in the report) ==')
    s = 1.0
    G1 = rng.normal(0, s, (512, 512))
    G2 = rng.normal(0, s, (512, 512))
    g1x = 0.5 * (G1[:, 2:] - G1[:, :-2])
    g2x = 0.5 * (G2[:, 2:] - G2[:, :-2])
    g1y = 0.5 * (G1[2:, :] - G1[:-2, :])
    g2y = 0.5 * (G2[2:, :] - G2[:-2, :])
    prod = g1x[1:-1, :] * g2x[1:-1, :]
    trace = prod + (g1y[:, 1:-1] * g2y[:, 1:-1])
    print(
        '  per-pixel var(g1x g2x) = %.4f sigma^4 (derived 1/4); var(trace) = %.4f (derived 1/2); report: 1/8'
        % (prod.var(), trace.var())
    )
    print(
        '  excess kurtosis of g1x g2x: %.2f (Gaussian 0): heavy tails, 3-sigma p-values do not hold'
        % (((prod - prod.mean()) ** 4).mean() / prod.var() ** 2 - 3)
    )
    l1, l2 = ccst(G1, G2)
    l1 = l1[4:-4, 4:-4]
    l2 = l2[4:-4, 4:-4]
    thr = 3 * s**2 / np.sqrt(8 * 2 * np.pi)
    coh = ((l1 - l2) / (l1 + l2 + 1e-12)) ** 2
    print(
        '  pure noise: mean lambda1 = %+.4f sigma^2 (biased > 0), P(lambda1 > report gate %.3f) = %.4f (report: 0.0013)'
        % (l1.mean(), thr, (l1 > thr).mean())
    )
    print(
        '  pure noise: P(coherence >= 0.65) = %.3f; P(coherence > 1) = %.3f (cross tensor is not PSD)'
        % ((coh >= 0.65).mean(), (coh > 1).mean())
    )
    print(
        '  pure noise: P(lambda1 > gate AND coherence >= 0.65) = %.4f per pixel' % ((l1 > thr) & (coh >= 0.65)).mean()
    )
    # saturation and offset: noise-free edges, sigma_hat = C / (sqrt(2 pi) g_max), g_max = sqrt(max lambda1)
    print('  noise-free edge, C = 1: sigma_hat (half px) by the report formula vs truth, normals 0 / 45 / 135 deg')
    for sh in (0.2, 0.35, 0.5, 0.75, 1.0, 1.5, 2.0):
        out = []
        for deg in (0, 45, 135):
            th = np.deg2rad(deg)
            f = edge_scene(th, 2 * sh, 0.0, 1.0)  # sigma in sensor px = 2 * half px
            P1, P2 = render(f, 0.0, 1e-12, rng)
            l1, _ = ccst(P1, P2)
            gmax = np.sqrt(l1[10:-10, 10:-10].max())
            out.append(1.0 / (np.sqrt(2 * np.pi) * gmax))
        print('    true %.2f -> %.2f / %.2f / %.2f' % (sh, *out))
    # thin line: the report's contrast C = |median Y(u in [2, 3.5]) - median Y(u in [-3.5, -2])| (half px)
    th = np.deg2rad(30)
    f = line_scene(th, 0.8, 1400.0, -600.0, 1.0)
    P1, P2 = render(f, 0.0, 1e-12, rng)
    Y = 0.5 * (P1 + P2)
    yy, xx = plane_coords((0.5, 0.5))
    u = ((yy - 128.0) * np.sin(th) + (xx - 128.0) * np.cos(th)) / 2.0  # half px
    near = np.abs((yy - 128.0) * (-np.cos(th)) + (xx - 128.0) * np.sin(th)) < 10
    for side in (1.0, -1.0):  # report centres u on the NMS edge pixel: try both flanks of the line
        uu = u - side * 0.6
        Cr = abs(np.median(Y[near & (uu >= 2) & (uu <= 3.5)]) - np.median(Y[near & (uu >= -3.5) & (uu <= -2)]))
        print(
            '  thin line (A = -600 DN, w = 1 sensor px), report contrast C on a flank: %.1f DN -> fails C >= 3 sigma_n'
            % Cr
        )


def check_rb(rng, trials):
    print('\n== 10. Fit planes: G only vs G + R + B ("full res"), same frames; median sigma_hat [IQR], detail share ==')
    cases = {
        'edge C=200, true 1.0': lambda th, o: edge_scene(th, 1.0, 900.0, 1100.0, off=o),
        'edge C=800, true 0.7': lambda th, o: edge_scene(th, 0.7, 600.0, 1400.0, off=o),
        'line w=1 A=-600, true 0.8 (ridge truth 0.85)': lambda th, o: line_scene(th, 0.8, 1400.0, -600.0, 1.0, off=o),
    }
    for name, mk in cases.items():
        for iso in (6400, 12800, 25600):
            a, b = iso_noise(iso)
            g, gr, ng, ngr, sdg, sdgr = [], [], 0, 0, [], []
            for _ in range(trials):
                G1, G2, R, B = render(mk(rng.uniform(0, np.pi), rng.uniform(-1, 1)), a, b, rng, rb=True)
                r1 = edge_spread(G1, G2, a, b)
                r2 = edge_spread(G1, G2, a, b, R, B)
                if r1['state'] == 'detail':
                    ng += 1
                    g.append(r1['sigma'])
                    sdg.append(r1['sd_log2'])
                if r2['state'] == 'detail':
                    ngr += 1
                    gr.append(r2['sigma'])
                    sdgr.append(r2['sd_log2'])
            print(
                '  %-44s ISO %-6d G: %s %3.0f%% sd %.2f   G+R+B: %s %3.0f%% sd %.2f'
                % (
                    name,
                    iso,
                    summarize(g),
                    100.0 * ng / trials,
                    np.median(sdg) if sdg else np.nan,
                    summarize(gr),
                    100.0 * ngr / trials,
                    np.median(sdgr) if sdgr else np.nan,
                )
            )


def check_speed(rng):
    a, b = iso_noise(6400)
    G1, G2 = render(edge_scene(0.6, 1.0, 600.0, 1400.0), a, b, rng)
    t0 = time.perf_counter()
    r = edge_spread(G1, G2, a, b)
    dt = time.perf_counter() - t0
    print(
        '\n== 9. numpy prototype time, one zone with one edge: %.0f ms (%d contour fits over 2 folds). Not a C++ estimate. =='
        % (1000 * dt, r['n_items'])
    )


def main():
    quick = '--quick' in sys.argv
    trials = 4 if quick else 12
    rng = np.random.default_rng(20261007)
    check_ccst(rng)
    check_e2_averaging()
    check_speed(rng)
    check_null(rng, 3 * trials)
    check_recovery(rng, trials)
    check_background(rng, trials)
    check_mixed(rng, trials)
    check_texture(rng, trials)
    check_crlb(rng, trials)
    check_rb(rng, trials)


if __name__ == '__main__':
    main()
