# THROWAWAY spike code (RAW Edge Width, proposed; 2026-10-10). Not runtime. numpy only.
"""RAW Edge Width: port of eagle's prototype (notes/eagle/proto/2026-10-10-raw-edge-input.py) for the real-data spike.

The constants, the filters, the mask, the three-scale cross-gradient reading, the step table, the p-guarded inversion and
the block jackknife are eagle's, unchanged. What is new here:
  - the plane offsets are a parameter (the frame's own plane_offsets relative to G1) instead of a module global; the
    step table is always built with the default RGGB geometry that the synthetic renderer uses;
  - the saturation rule (design note A2, step 8): every pixel within 3 SC of a sample at or above
    white - black - 3 sqrt(a m + b) (m = white - black) is excluded from the zone (see `sat_mask`);
  - the disk dilation is separable per row (same disk, no wrap-around, fast on large zones);
  - the mask result also carries the orientation histogram of the confirmed core (row pattern noise check, D1) and the
    aligned / opposed counts at every threshold of the grid.
Units: half-res px (one Bayer-plane sample = 2 sensor px) unless stated; DN above black; s = Gaussian-equivalent blur
sigma of the edge in sensor px. Inputs are the four planes (dict R, G1, G2, B) of equal shape, black already subtracted,
`a` the frame's shot slope and `b` the dict of per-plane read variances (Dark Strip).
"""

import math

import numpy as np

# --- constants (eagle's, fixed; half-res px unless stated) ---------------------------------------------------------
SD = 1.5  # detection scale
BAND = 5  # dilation of the confirmed core for the measurement band
COS_MIN = 0.87  # direction agreement for confirmation (|angle| <= 30 deg)
T_GRID = (3.0, 3.25, 3.5, 4.0, 4.5, 5.0)  # per-plane z thresholds tried, lowest first
FDR_MAX = 0.05  # accepted share of false confirmations, estimated from the opposed count
MIN_CORE = 20  # minimum confirmed core pixels for a reading
MIN_BLOCKS = 4  # minimum 16 x 16 blocks holding band pixels (jackknife)
MAX_CORE_SHARE = 0.5  # core share of the zone above which the zone is texture, not edges
BLOCK = 16
SCALES = (0.6, 1.5, 3.0)  # SF, SM, SC, half px
P_MIN, P_MAX = 0.5, 2.0
MU0, TAU0 = math.log2(1.6), 1.0  # prior of y = log2 s (sensor px); the spike also fits them by empirical Bayes
SAT_K = 3.0  # saturation margin in noise sd
SAT_R = 3.0 * SCALES[2]  # exclusion radius around a saturated sample: 3 SC, half px
ZONE_MARGIN = 8  # half px (16 sensor px, the rating pass margin)

# plane positions in G1-grid coordinates (half px), RGGB default; the frame's own come from plane_offsets
OFFSET = {'R': (0.0, -0.5), 'G1': (0.0, 0.0), 'G2': (0.5, -0.5), 'B': (0.5, 0.0)}
NAMES = ('R', 'G1', 'G2', 'B')


def offsets_from_plane_offsets(offs):
    """plane_offsets (rows, cols per plane in R, G1, G2, B order, sensor px) -> dict of G1-grid offsets in half px"""
    r1, c1 = offs[1]
    return {nm: ((offs[q][0] - r1) / 2.0, (offs[q][1] - c1) / 2.0) for q, nm in enumerate(NAMES)}


# --- synthetic data (eagle's) --------------------------------------------------------------------------------------
def phi(x):
    """standard normal CDF (vectorised math.erf)"""
    return 0.5 * (1.0 + np.vectorize(math.erf)(np.asarray(x, dtype=float) / math.sqrt(2.0)))


def noise_model(iso, body_a_per_kiso=2.633):
    """R5 Mark II-like noise: a = 2.633 ISO / 1000 DN per DN; b = (2.5 a)^2 + 19 DN^2 (eagle's prototype assumption)"""
    a = body_a_per_kiso * iso / 1000.0
    return a, (2.5 * a) ** 2 + 19.0


def render(n, scene, a, b, rng, gains=None):
    """the four Bayer planes (n x n half-res samples each) of a scene function of sensor coordinates (y, x), with
    Poisson-Gaussian noise approximated as Gaussian of variance a m + b. gains: per-plane response k_P"""
    gains = gains or {'R': 0.6, 'G1': 1.0, 'G2': 1.0, 'B': 0.45}
    i, j = np.mgrid[0:n, 0:n].astype(float)
    planes = {}
    for name, (dy, dx) in {'R': (0, 0), 'G1': (0, 1), 'G2': (1, 0), 'B': (1, 1)}.items():
        m = gains[name] * scene(2 * i + dy, 2 * j + dx)
        planes[name] = m + rng.standard_normal(m.shape) * np.sqrt(a * np.maximum(m, 0) + b)
    return planes


def step_scene(s_sensor, theta, base, contrast, centre, half_len=None):
    """Gaussian-blurred straight step through `centre` (sensor px) at normal angle theta (pixel aperture folded in as a
    Gaussian of variance 1/12). half_len: optional edge half length along the edge (sensor px), fading over 4 px"""
    se = math.sqrt(s_sensor**2 + 1.0 / 12.0)
    c, sn = math.cos(theta), math.sin(theta)

    def f(y, x):
        d = (x - centre[1]) * c + (y - centre[0]) * sn
        val = contrast * phi(d / se)
        if half_len is not None:
            t = -(x - centre[1]) * sn + (y - centre[0]) * c
            val = val * np.clip((half_len - np.abs(t)) / 4.0 + 0.5, 0.0, 1.0)
        return base + val

    return f


def line_scene(s_sensor, width, theta, base, amp, centre):
    """thin line (twig, wire) of `width` sensor px and amplitude amp (negative = dark) on a flat background"""
    se = math.sqrt(s_sensor**2 + 1.0 / 12.0)
    c, sn = math.cos(theta), math.sin(theta)

    def f(y, x):
        d = (x - centre[1]) * c + (y - centre[0]) * sn
        return base + amp * (phi((d + width / 2) / se) - phi((d - width / 2) / se))

    return f


def bokeh_scene(n, s_sensor, rms, base, rng):
    """smooth random texture: white noise blurred by s (sensor px), scaled to rms DN; a defocused background"""
    N = 2 * n
    w = rng.standard_normal((N, N))
    f = np.fft.fftfreq(N)
    F = np.fft.fft2(w) * np.exp(-2 * math.pi**2 * s_sensor**2 * (f[:, None] ** 2 + f[None, :] ** 2))
    tex = np.real(np.fft.ifft2(F))
    tex *= rms / tex.std()

    def f_(y, x):
        return base + tex[np.clip(y.astype(int), 0, N - 1), np.clip(x.astype(int), 0, N - 1)]

    return f_


# --- filters at true sample positions ------------------------------------------------------------------------------
def kernels(sigma, shift):
    """1-D Gaussian g and derivative-of-Gaussian d, sampled at tap positions t - shift, normalised so that sum g = 1 and
    the derivative of a unit ramp is 1; returns (taps, g, d)"""
    r = int(math.ceil(4 * sigma)) + 1
    t = np.arange(-r, r + 1, dtype=float)
    x = t + shift  # displacement output - sample
    g = np.exp(-0.5 * (x / sigma) ** 2)
    g /= g.sum()
    d = -x * g
    d -= g * d.sum()
    d /= -np.sum(x * d)
    return t.astype(int), g, d


def sep_filter(P, ky, kx):
    """separable correlation out(i, j) = sum_t sum_u ky[t] kx[u] P(i - t, j - u), reflect padding"""
    ty, wy = ky
    tx, wx = kx
    ry, rx = int(np.abs(ty).max()), int(np.abs(tx).max())
    Pp = np.pad(P, ((ry, ry), (rx, rx)), mode='reflect')
    H, W = P.shape
    tmp = sum(w * Pp[ry - t : ry - t + H, :] for t, w in zip(ty, wy))
    return sum(w * tmp[:, rx - u : rx - u + W] for u, w in zip(tx, wx))


def gradient(P, name, sigma, off=OFFSET):
    """Gaussian-derivative gradient (gy, gx) of plane `name` at the G1 grid points, DN per half px, and the white-noise
    gain of each component (sd of the output per unit input sd)"""
    oy, ox = off[name]
    ty, gy_, dy_ = kernels(sigma, -oy)
    tx, gx_, dx_ = kernels(sigma, -ox)
    gy = sep_filter(P, (ty, dy_), (tx, gx_))
    gx = sep_filter(P, (ty, gy_), (tx, dx_))
    gain_y = math.sqrt(np.sum(dy_**2) * np.sum(gx_**2))
    gain_x = math.sqrt(np.sum(gy_**2) * np.sum(dx_**2))
    return gy, gx, 0.5 * (gain_y + gain_x)


def smooth(P, name, sigma=2.0, off=OFFSET):
    """local mean of plane `name` at the G1 grid points"""
    oy, ox = off[name]
    ty, gy_, _ = kernels(sigma, -oy)
    tx, gx_, _ = kernels(sigma, -ox)
    return sep_filter(P, (ty, gy_), (tx, gx_))


def dilate(mask, r):
    """disk dilation, the disk di^2 + dj^2 <= r^2 of eagle's prototype, no wrap-around (separable per row offset)"""
    H, W = mask.shape
    m = mask.astype(np.int32)
    out = np.zeros((H, W), bool)
    cache = {}
    for di in range(-int(r), int(r) + 1):
        w = int(math.floor(math.sqrt(max(r * r - di * di, 0.0)) + 1e-9))
        if w not in cache:
            c = np.zeros((H, W + 2 * w + 1), np.int32)
            c[:, w + 1 : w + 1 + W] = np.cumsum(m, axis=1)
            c[:, w + 1 + W :] = c[:, w + W : w + W + 1]
            cache[w] = c[:, 2 * w + 1 : 2 * w + 1 + W] - c[:, 0:W] > 0  # any set pixel in [j - w, j + w]
        h = cache[w]
        if di >= 0:
            out[di:] |= h[: H - di]
        else:
            out[:di] |= h[-di:]
    return out


# --- saturation rule (design note A2 step 8) -----------------------------------------------------------------------
def sat_mask(planes, white_minus_black, a, b):
    """zone exclusion: True within SAT_R half px of a sample at or above (white - black) - 3 sqrt(a m + b), m = white -
    black, any plane. white_minus_black: dict per plane (white level minus that plane's black level, DN)"""
    sat = np.zeros(planes['G1'].shape, bool)
    for nm in NAMES:
        full = float(white_minus_black[nm])
        sat |= planes[nm] >= full - SAT_K * math.sqrt(a * full + b[nm])
    return dilate(sat, SAT_R) if sat.any() else sat


# --- A. noise-robust edge mask --------------------------------------------------------------------------------------
def edge_mask(planes, a, b, off=OFFSET, excl=None, zone_margin=ZONE_MARGIN):
    """confirmed edge core (bool), band, threshold, FDR estimate, state, counts. excl: optional bool mask of pixels left
    out of the zone (saturation rule). The result also carries `ang` (18-bin histogram of the confirmed core's gradient
    axis, 0 = horizontal gradient) and `zone_px`."""
    G1, G2 = planes['G1'], planes['G2']
    g1y, g1x, k = gradient(G1, 'G1', SD, off)
    g2y, g2x, _ = gradient(G2, 'G2', SD, off)
    m_for_1 = np.maximum(smooth(G2, 'G2', off=off), 0.0)
    m_for_2 = np.maximum(smooth(G1, 'G1', off=off), 0.0)
    h1, h2 = np.hypot(g1y, g1x), np.hypot(g2y, g2x)
    z1 = h1 / (np.sqrt(a * m_for_1 + b['G1']) * k)
    z2 = h2 / (np.sqrt(a * m_for_2 + b['G2']) * k)
    cos = (g1y * g2y + g1x * g2x) / np.maximum(h1 * h2, 1e-12)
    zone = np.zeros(G1.shape, bool)
    zone[zone_margin:-zone_margin, zone_margin:-zone_margin] = True
    if excl is not None:
        zone &= ~excl
    zpx = int(zone.sum())
    counts = []
    chosen = None
    for t in T_GRID:
        both = (z1 >= t) & (z2 >= t) & zone
        n_al = int(np.sum(both & (cos >= COS_MIN)))
        n_op = int(np.sum(both & (cos <= -COS_MIN)))
        counts.append((t, n_al, n_op))
        if chosen is None and n_al >= 1 and n_op / max(n_al, 1) <= FDR_MAX:
            chosen = (t, n_al, n_op, n_op / max(n_al, 1))
    base = dict(counts=counts, zone_px=zpx, ang=np.zeros(18, int))
    if chosen is None:
        t, n_al, n_op = counts[-1]
        return dict(
            core=np.zeros_like(zone), band=np.zeros_like(zone), t=None, n_core=0, n_op=n_op,
            fdr=n_op / max(n_al, 1), state='none', share=0.0, **base,
        )  # fmt: skip
    t, n_al, n_op, fdr = chosen
    core = (z1 >= t) & (z2 >= t) & (cos >= COS_MIN) & zone
    band = dilate(core, BAND) & zone
    share = n_al / max(zpx, 1)
    ang = np.arctan2(g1y[core], g1x[core]) % math.pi  # axis of the gradient, 0 = across a vertical edge
    base['ang'] = np.histogram(ang, bins=18, range=(0.0, math.pi))[0]
    if n_al < MIN_CORE:
        state = 'none'
    elif share > MAX_CORE_SHARE:
        state = 'texture'
    else:
        state = 'edge'
    return dict(core=core, band=band, t=t, n_core=n_al, n_op=n_op, fdr=fdr, state=state, share=share, **base)


# --- B. reading on the mask -------------------------------------------------------------------------------------------
def cross_energy_maps(planes, pair, scales=SCALES, off=OFFSET):
    """per-pixel cross-gradient products at each scale between two planes with independent noise"""
    A, B = pair
    maps = []
    for sig in scales:
        ay, ax, _ = gradient(planes[A], A, sig, off)
        by, bx, _ = gradient(planes[B], B, sig, off)
        maps.append(ay * by + ax * bx)
    return maps


def band_sums(maps, band):
    """per-block sums of each scale's map over the band: array (n_blocks, n_scales)"""
    H, W = band.shape
    rows = []
    for i0 in range(0, H, BLOCK):
        for j0 in range(0, W, BLOCK):
            m = band[i0 : i0 + BLOCK, j0 : j0 + BLOCK]
            if m.any():
                rows.append([mp[i0 : i0 + BLOCK, j0 : j0 + BLOCK][m].sum() for mp in maps])
    return np.array(rows).reshape(-1, len(maps))


# --- calibration: L1 -> s for steps, noise-free, through the same discrete pipeline ---------------------------------
_CAL = None
S_GRID = np.array([0.4, 0.5, 0.6, 0.75, 0.9, 1.1, 1.35, 1.65, 2.0, 2.5, 3.0, 4.0, 5.0, 6.5, 8.0])  # sensor px


def noise_free_band(P):
    gy, gx, _ = gradient(P['G1'], 'G1', SD)
    mag = np.hypot(gy, gx)
    band = dilate(mag >= 0.3 * mag.max(), BAND)
    band[:8, :] = band[-8:, :] = False
    band[:, :8] = band[:, -8:] = False
    return band


def calibration(n=64, rng_seed=7):
    """table (s_sensor, L1) of noise-free steps at random angles and sub-pixel offsets (default RGGB geometry)"""
    global _CAL
    if _CAL is not None:
        return _CAL
    rng = np.random.default_rng(rng_seed)
    l1 = []
    for s in S_GRID:
        vals = []
        for _ in range(6):
            sc = step_scene(s, rng.uniform(0, math.pi), 1000.0, 600.0, (n + rng.uniform(-1, 1), n + rng.uniform(-1, 1)))
            P = render(n, sc, 0.0, 1e-6, rng)
            E = band_sums(cross_energy_maps(P, ('G1', 'G2')), noise_free_band(P)).sum(axis=0)
            vals.append(math.log(E[0] / E[1]))
        l1.append(float(np.median(vals)))
    _CAL = (S_GRID.copy(), np.array(l1))
    return _CAL


def s_from_step_L1(L1):
    """sensor-px sigma of a step with this L1 (L1 falls as s grows), clipped to the table ends"""
    s_grid, l1 = calibration()
    order = np.argsort(l1)
    x = min(max(L1, l1.min()), l1.max())
    return float(np.exp(np.interp(x, l1[order], np.log(s_grid[order]))))


def solve(E):
    """(y = log2 s in sensor px, p_hat) from the three energies; None unless E_f > E_m > E_c > 0"""
    Ef, Em, Ec = E
    if not (Ec > 0 and Em > Ec and Ef > Em):
        return None
    L1, L2 = math.log(Ef / Em), math.log(Em / Ec)
    sf, sm, sc = SCALES
    p = 0.5
    s = s_from_step_L1(L1)
    for _ in range(3):
        sh2 = (s / 2) ** 2  # half px
        p = min(max(L2 / math.log((sh2 + sc**2) / (sh2 + sm**2)), P_MIN), P_MAX)
        s = s_from_step_L1(L1 * 0.5 / p)
    return math.log2(s), p


def estimate_from_blocks(B):
    """y, its block-jackknife se, p_hat; None when the energies are out of order (noise dominates)"""
    E = B.sum(axis=0)
    r = solve(E)
    if r is None:
        return None
    y, p = r
    nb = B.shape[0]
    loo = []
    for k in range(nb):
        rk = solve(E - B[k])
        loo.append(rk[0] if rk is not None else y)
    loo = np.array(loo)
    se = math.sqrt((nb - 1) / nb * np.sum((loo - loo.mean()) ** 2)) if nb > 1 else float('inf')
    return dict(y=y, se=max(se, 0.03), p=p)


def shrink(y, se, mu0=MU0, tau0=TAU0):
    """posterior mean of y with the prior N(mu0, tau0^2); a missing y (nan) or infinite se returns mu0"""
    y = np.asarray(y, float)
    se = np.asarray(se, float)
    ok = np.isfinite(y) & np.isfinite(se)
    w = np.where(ok, 1.0 / np.where(ok, se, 1.0) ** 2, 0.0)
    return (np.where(ok, y, 0.0) * w + mu0 / tau0**2) / (w + 1.0 / tau0**2)


def reading(planes, a, b, pairs=(('G1', 'G2'),), mu0=MU0, tau0=TAU0, off=OFFSET, excl=None, keep=False):
    """the zone reading: dict(state, y = log2 s (sensor px), se, y_post (shrunk), p, mask stats). keep=True adds the core
    and band masks (images)"""
    mk = edge_mask(planes, a, b, off, excl)
    out = dict(
        state=mk['state'], t=mk['t'], n_core=mk['n_core'], n_op=mk['n_op'], fdr=mk['fdr'], share=mk['share'],
        zone_px=mk['zone_px'], counts=mk['counts'], ang=mk['ang'],
        y=float('nan'), se=float('inf'), y_post=mu0, p=float('nan'), nb=0,
    )  # fmt: skip
    if keep:
        out['core'], out['band'] = mk['core'], mk['band']
    if mk['state'] == 'none':
        return out
    B = sum(band_sums(cross_energy_maps(planes, pr, off=off), mk['band']) for pr in pairs)
    out['nb'] = int(B.shape[0])
    if B.shape[0] < MIN_BLOCKS:
        out['state'] = 'none'
        return out
    est = estimate_from_blocks(B)
    if est is None:
        out['state'] = 'lowsnr'
        return out
    y, se = est['y'], est['se']
    out.update(y=y, se=se, p=est['p'], y_post=(y / se**2 + mu0 / tau0**2) / (1 / se**2 + 1 / tau0**2))
    return out
