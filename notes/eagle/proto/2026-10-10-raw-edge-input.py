# PROTOTYPE, not runtime code. eagle 2026-10-10. numpy only; synthetic data; slow and readable on purpose.
#
# RAW Edge Width (proposed name for the spike): an edge-local, noise-unbiased, self-calibrated RAW edge reading for
# the Fusion Score, with a noise-robust edge mask. Design note: notes/eagle/2026-10-10-raw-edge-input-design.md.
#
# Units: half-res px (one Bayer-plane sample = 2 sensor px) unless stated; DN above black; s = Gaussian-equivalent
# blur sigma of the edge.
#
# Observation model (per Bayer plane P in {R, G1, G2, B}, sample at true sensor position x_p):
#   P(p) = k_P * (I * h_s)(x_p) + n_P(p),   n_P ~ N(0, a * m + b_P), independent between photosites,
#   so independent between the four planes (shot and read noise; pattern noise is the exception, see the note).
#
# Pipeline (one zone):
#   1. Mask (section A): Gaussian-derivative gradient at the detection scale SD on G1 and on G2 separately, both
#      evaluated at the G1 grid points with kernels sampled at each plane's true positions. Per-pixel z from the
#      frame's own noise model var = a m + b, with m taken from the OTHER green plane (independent of this plane's
#      noise). An edge pixel is CONFIRMED when z1 >= t, z2 >= t and the two gradient directions agree (cos >= COS_MIN).
#      Pixels where both pass but the directions are OPPOSED (cos <= -COS_MIN) can only be noise (G1 and G2 see the
#      same scene), and by the symmetry of the noise null they count the false confirmations: FDR ~ n_opposed /
#      n_aligned. The threshold t is the smallest of T_GRID with FDR <= FDR_MAX. Coverage rules give the state.
#   2. Reading (section B): integrated cross-gradient energy at three scales SF < SM < SC over the mask band (the
#      confirmed core dilated by BAND), between planes whose noise is independent:
#        E_k = sum_{p in band} grad_k G1(p) . grad_k G2(p)   (+ the same for R x B, optional)
#      E[E_k] has no noise term. Model E_k = A (s^2 + sigma_k^2)^(-p) (p = 1/2 step, 3/2 thin line, 2 texture).
#      The fine pair gives the width, the coarse pair the type p (guard against blurred lines reading sharp); the
#      inversion uses a table built by this same discrete pipeline on noise-free steps.
#   3. Precision: block jackknife over 16 x 16 blocks of the band gives se(log2 s) from the frame itself.
#   4. Shrinkage: y_post = (y / se^2 + mu0 / tau0^2) / (1 / se^2 + 1 / tau0^2), y = log2 s (sensor px). A frame with
#      too few or too weak edges moves to the prior and so to the median z in the Fusion Score.
import math

import numpy as np

# --- constants (half-res px unless stated) --------------------------------------------------------------------------
SD = 1.5  # detection scale
BAND = 5  # dilation of the confirmed core for the measurement band (covers about 2 x the coarse scale)
COS_MIN = 0.87  # direction agreement for confirmation (|angle| <= 30 deg)
T_GRID = (3.0, 3.25, 3.5, 4.0, 4.5, 5.0)  # per-plane z thresholds tried, lowest first
FDR_MAX = 0.05  # accepted share of false confirmations, estimated from the opposed count
MIN_CORE = 20  # minimum confirmed core pixels for a reading
MIN_BLOCKS = 4  # minimum 16 x 16 blocks holding band pixels (jackknife)
MAX_CORE_SHARE = 0.5  # core share of the zone above which the zone is texture, not edges
BLOCK = 16

# Plane positions in G1-grid coordinates (half px), RGGB: sensor R (0,0), G1 (0,1), G2 (1,0), B (1,1);
# G1-grid coordinate = ((row - 0) / 2, (col - 1) / 2)
OFFSET = {'R': (0.0, -0.5), 'G1': (0.0, 0.0), 'G2': (0.5, -0.5), 'B': (0.5, 0.0)}


# --- synthetic data -------------------------------------------------------------------------------------------------
def phi(x):
    """standard normal CDF (vectorised math.erf)"""
    return 0.5 * (1.0 + np.vectorize(math.erf)(np.asarray(x, dtype=float) / math.sqrt(2.0)))


def noise_model(iso, body_a_per_kiso=2.633):
    """R5 Mark II-like noise (KNOWLEDGE.md section 4): a = 2.633 ISO / 1000 DN per DN; b = (2.5 a)^2 + 19 DN^2 (the
    prototype assumption; b(12800) about 7800 matches the measured b_G 7807)"""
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
    """Gaussian-blurred straight step through `centre` (sensor px) at normal angle theta. The pixel aperture (box of
    one sensor px) is folded in as a Gaussian of variance 1/12. half_len: optional edge half length along the edge
    (sensor px): outside it the edge fades out over 4 px (a short edge piece on a flat background)"""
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


# --- filters at true sample positions ---------------------------------------------------------------------------------
def kernels(sigma, shift):
    """1-D Gaussian g and derivative-of-Gaussian d, sampled at tap positions t - shift (t integer taps, the output
    sits at tap 0), normalised so that sum g = 1 and the derivative of a unit ramp is 1 (sum -x d(x) = 1)"""
    r = int(math.ceil(4 * sigma)) + 1
    t = np.arange(-r, r + 1, dtype=float)
    x = t + shift  # displacement output - sample
    g = np.exp(-0.5 * (x / sigma) ** 2)
    g /= g.sum()
    # derivative of the Gaussian: a sample at displacement x = output - sample gets weight -x g(x); the DC part
    # that sampling at a fractional shift leaves is removed, then a unit ramp (value = sample position) gives 1:
    # response = sum d (i - x) = i sum d - sum d x, so sum d = 0 and sum d x = -1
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


def gradient(P, name, sigma):
    """Gaussian-derivative gradient (gy, gx) of plane `name` at the G1 grid points, DN per half px, and the white-noise
    gain ||k|| of each component (sd of the output per unit input sd)"""
    oy, ox = OFFSET[name]
    # sample (i', j') of this plane sits at G1 coordinate (i' + oy, j' + ox); output (i, j): displacement
    # output - sample = (t - oy, u - ox) for i' = i - t, j' = j - u
    ty, gy_, dy_ = kernels(sigma, -oy)
    tx, gx_, dx_ = kernels(sigma, -ox)
    gy = sep_filter(P, (ty, dy_), (tx, gx_))
    gx = sep_filter(P, (ty, gy_), (tx, dx_))
    gain_y = math.sqrt(np.sum(dy_**2) * np.sum(gx_**2))
    gain_x = math.sqrt(np.sum(gy_**2) * np.sum(dx_**2))
    return gy, gx, 0.5 * (gain_y + gain_x)


def smooth(P, name, sigma=2.0):
    """local mean of plane `name` at the G1 grid points"""
    oy, ox = OFFSET[name]
    ty, gy_, _ = kernels(sigma, -oy)
    tx, gx_, _ = kernels(sigma, -ox)
    return sep_filter(P, (ty, gy_), (tx, gx_))


def dilate(mask, r):
    out = mask.copy()
    for di in range(-r, r + 1):
        for dj in range(-r, r + 1):
            if di * di + dj * dj <= r * r:
                out |= np.roll(np.roll(mask, di, 0), dj, 1)
    return out


# --- A. noise-robust edge mask ----------------------------------------------------------------------------------------
def edge_mask(planes, a, b, zone_margin=8):
    """confirmed edge core (bool), band, threshold, FDR estimate, state, counts.
    a: shot slope (DN per DN); b: dict of read variances per plane (DN^2), both from the frame (Frame Noise, Dark
    Strip). planes: black-subtracted DN."""
    G1, G2 = planes['G1'], planes['G2']
    g1y, g1x, k = gradient(G1, 'G1', SD)
    g2y, g2x, _ = gradient(G2, 'G2', SD)
    # variance of each plane from the OTHER plane's local mean: no coupling of the z to the plane's own noise
    m_for_1 = np.maximum(smooth(G2, 'G2'), 0.0)
    m_for_2 = np.maximum(smooth(G1, 'G1'), 0.0)
    z1 = np.hypot(g1y, g1x) / (np.sqrt(a * m_for_1 + b['G1']) * k)
    z2 = np.hypot(g2y, g2x) / (np.sqrt(a * m_for_2 + b['G2']) * k)
    cos = (g1y * g2y + g1x * g2x) / np.maximum(np.hypot(g1y, g1x) * np.hypot(g2y, g2x), 1e-12)
    zone = np.zeros(G1.shape, bool)
    zone[zone_margin:-zone_margin, zone_margin:-zone_margin] = True
    chosen = None
    for t in T_GRID:
        both = (z1 >= t) & (z2 >= t) & zone
        n_al = int(np.sum(both & (cos >= COS_MIN)))
        n_op = int(np.sum(both & (cos <= -COS_MIN)))
        fdr = n_op / max(n_al, 1)
        if n_al >= 1 and fdr <= FDR_MAX:
            chosen = (t, n_al, n_op, fdr)
            break
    if chosen is None:  # no threshold controls the false share: nothing confirmed beyond noise
        t = T_GRID[-1]
        both = (z1 >= t) & (z2 >= t) & zone
        n_al = int(np.sum(both & (cos >= COS_MIN)))
        n_op = int(np.sum(both & (cos <= -COS_MIN)))
        return dict(
            core=np.zeros_like(zone),
            band=np.zeros_like(zone),
            t=None,
            n_core=0,
            n_op=n_op,
            fdr=n_op / max(n_al, 1),
            state='none',
            share=0.0,
        )
    t, n_al, n_op, fdr = chosen
    core = (z1 >= t) & (z2 >= t) & (cos >= COS_MIN) & zone
    band = dilate(core, BAND) & zone
    share = n_al / zone.sum()
    if n_al < MIN_CORE:
        state = 'none'  # too little edge: no reading
    elif share > MAX_CORE_SHARE:
        state = 'texture'  # the zone is all structure: reading valid but not an edge finding (no No-Edge rescue)
    else:
        state = 'edge'
    return dict(core=core, band=band, t=t, n_core=n_al, n_op=n_op, fdr=fdr, state=state, share=share)


# --- B. reading on the mask: cross-gradient energies at three scales -------------------------------------------------
#
# Model (derived; checked noise-free in test 0). For a structure whose profile across its orientation is a
# Gaussian-blurred step (p = 1/2), a thin line (p = 3/2) or 2-D white texture (p = 2), the cross-gradient energy
# integrated over the structure at Gaussian-derivative scale sigma is
#     E(sigma) = A * (s^2 + sigma^2)^(-p)
# (step: the filtered profile is C G_tau, tau^2 = s^2 + sigma^2, and int (C G_tau)^2 = C^2 / (2 sqrt(pi) tau); a Gaussian
# ridge gives tau^-3; white texture in 2-D gives tau^-4). A = contrast^2 x length is unknown and cancels in ratios.
#
#   L1 = ln(E_f / E_m) = p * ln((s^2 + SM^2) / (s^2 + SF^2))    carries the width s (the fine scale sees it)
#   L2 = ln(E_m / E_c) = p * ln((s^2 + SC^2) / (s^2 + SM^2))    carries mostly the type p (s << SM, SC)
#
# Estimator ("p-guarded two-scale"): p_hat from L2 at the current s, clipped to [1/2, 2]; s from L1 * (1/2) / p_hat
# through the step table (noise-free steps through this discrete pipeline: sampled kernels, plane offsets, band
# truncation); two iterations. Without the guard a blurred thin line reads as a sharp step (two-scale, first run: a
# line at s 2.0 sensor px read 0.5, the table floor), a false sharp on twigs. The pure three-scale inversion
# q = L1 / L2 (p-free) was tried first and is noisier near the sharp end (sd(log2 s) 0.27 vs 0.11 at ISO 1600, s 0.75):
# kept as a diagnostic only.
SCALES = (0.6, 1.5, 3.0)  # SF, SM, SC, half px
P_MIN, P_MAX = 0.5, 2.0


def cross_energy_maps(planes, pair, scales=SCALES):
    """per-pixel cross-gradient products at each scale between two planes with independent noise:
    Q_k(p) = grad_k A(p) . grad_k B(p); E[Q_k] has no noise term"""
    A, B = pair
    maps = []
    for sig in scales:
        ay, ax, _ = gradient(planes[A], A, sig)
        by, bx, _ = gradient(planes[B], B, sig)
        maps.append(ay * by + ax * bx)
    return maps


def band_sums(maps, band):
    """per-block sums of each scale's map over the band: array (n_blocks, n_scales)"""
    H, W = band.shape
    rows = []
    for i0 in range(0, H, BLOCK):
        for j0 in range(0, W, BLOCK):
            m = band[i0 : i0 + BLOCK, j0 : j0 + BLOCK]
            if m.sum():
                rows.append([mp[i0 : i0 + BLOCK, j0 : j0 + BLOCK][m].sum() for mp in maps])
    return np.array(rows).reshape(-1, len(maps))


# --- calibration: L1 -> s for steps, noise-free, through the same discrete pipeline --------------------------------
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
    """table (s_sensor, L1) of noise-free steps at random angles and sub-pixel offsets"""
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


def reading(planes, a, b, pairs=(('G1', 'G2'),), mu0=math.log2(1.6), tau0=1.0):
    """the zone reading: dict(state, y = log2 s (sensor px), se, y_post (shrunk), p, mask stats)"""
    mk = edge_mask(planes, a, b)
    out = dict(
        state=mk['state'],
        t=mk['t'],
        n_core=mk['n_core'],
        fdr=mk['fdr'],
        share=mk['share'],
        y=float('nan'),
        se=float('inf'),
        y_post=mu0,
        p=float('nan'),
    )
    if mk['state'] == 'none':
        return out
    B = sum(band_sums(cross_energy_maps(planes, pr), mk['band']) for pr in pairs)  # pairs pooled per block
    if B.shape[0] < MIN_BLOCKS:
        out['state'] = 'none'
        return out
    est = estimate_from_blocks(B)
    if est is None:
        out['state'] = 'lowsnr'  # energies out of order: the noise dominates the fine scale
        return out
    y, se = est['y'], est['se']
    out.update(y=y, se=se, p=est['p'], y_post=(y / se**2 + mu0 / tau0**2) / (1 / se**2 + 1 / tau0**2))
    return out


# --- old mask (field/rawgate.py detect_edge_mask), reproduced for the black-level check -----------------------------
def old_mask_z(planes_raw_with_black, a, bR, bB):
    """z of the current detect_edge_mask: D = (R + B) / 2 on RAW DN WITH the black level, var = a/2 D + (bR + bB) / 4"""
    D = 0.5 * (planes_raw_with_black['R'] + planes_raw_with_black['B'])
    x = np.arange(-3, 4, dtype=float)
    g = np.exp(-0.5 * x**2)
    g /= g.sum()
    dg = -x * g
    gx = sep_filter(D, (np.arange(-3, 4), g), (np.arange(-3, 4), dg))
    gy = sep_filter(D, (np.arange(-3, 4), dg), (np.arange(-3, 4), g))
    nk = math.sqrt(np.sum(g**2) * np.sum(dg**2))
    return np.hypot(gx, gy) / (np.sqrt(a / 2 * np.maximum(D, 0) + (bR + bB) / 4) * nk)


# --- synthetic tests ----------------------------------------------------------------------------------------------------
def main():
    rng = np.random.default_rng(20261010)
    n = 96  # half-res samples per side (192 sensor px zone)
    ctr = (n, n)  # zone centre in sensor px
    print('calibration (noise-free steps): s sensor px -> L1 = ln(E_f / E_m)')
    sg, l1 = calibration()
    sf, sm, _ = SCALES
    print('  table: ' + ', '.join(f'{s:.2f}:{v:.3f}' for s, v in zip(sg, l1)))
    print(
        '  continuous model 0.5 ln((s^2+SM^2)/(s^2+SF^2)): '
        + ', '.join(f'{s:.2f}:{0.5 * math.log(((s / 2) ** 2 + sm**2) / ((s / 2) ** 2 + sf**2)):.3f}' for s in sg)
    )

    def run(label, scene, iso, trials, pairs=(('G1', 'G2'),)):
        a, b0 = noise_model(iso)
        b = {'R': 1.3 * b0, 'G1': b0, 'G2': b0, 'B': 1.3 * b0}
        res = [reading(render(n, scene(), a, b0, rng), a, b, pairs) for _ in range(trials)]
        states = [r['state'] for r in res]
        ys = np.array([r['y'] for r in res if r['state'] != 'none'])
        ses = np.array([r['se'] for r in res if r['state'] != 'none'])
        posts = np.array([r['y_post'] for r in res])
        s_med = 2 ** np.median(ys) if len(ys) else float('nan')
        print(
            f'  {label:44s} ISO {iso:6d}: states {dict((s, states.count(s)) for s in set(states))}; '
            f's_hat median {s_med:.2f} sensor px; sd(log2 s) MC {ys.std() if len(ys) > 1 else float("nan"):.3f}, '
            f'jackknife se median {np.median(ses) if len(ses) else float("nan"):.3f}; y_post mean {posts.mean():.2f} '
            f'(prior {math.log2(1.6):.2f}); core px median {np.median([r["n_core"] for r in res]):.0f}; '
            f'FDR median {np.median([r["fdr"] for r in res]):.3f}'
        )
        return res

    print('\n0. noise-free type invariance: s_hat (sensor px) and p for steps, thin lines (2 px wide) and texture')
    for s_true in (0.75, 1.2, 2.0, 3.0):
        row = []
        for label, sc in (
            ('step', step_scene(s_true, 0.3, 1000.0, 600.0, ctr)),
            ('line', line_scene(s_true, 2.0, 0.3, 1200.0, -600.0, ctr)),
            ('texture', bokeh_scene(n, s_true, 150.0, 900.0, rng)),
        ):
            P = render(n, sc, 0.0, 1e-6, rng)
            band = noise_free_band(P) if label != 'texture' else np.pad(np.ones((n - 16, n - 16), bool), 8)
            est = estimate_from_blocks(band_sums(cross_energy_maps(P, ('G1', 'G2')), band))
            row.append(f"{label} {2 ** est['y']:.2f} (p {est['p']:.2f})" if est else f'{label} n/a')
        print(f'  true s {s_true}: ' + '; '.join(row))

    T = 8
    print('\n1. pure noise (flat 800 DN): expect state none')
    for iso in (100, 1600, 12800, 25600):
        run('flat', lambda: lambda y, x: 800.0 + 0 * y, iso, T)

    print('\n2. long step C 600 on 1000 DN (whole zone), true s sensor px 0.75 / 1.2 / 2.0 / 3.0')
    for iso in (1600, 12800):
        for s in (0.75, 1.2, 2.0, 3.0):
            run(f'step s {s}', lambda s=s: step_scene(s, rng.uniform(0, math.pi), 1000.0, 600.0, ctr), iso, T)

    print('\n3. short step pieces at ISO 12800 (S1 failure regime): C 600, edge length 25 / 50 / 100 half px')
    for hl in (25, 50, 100):
        for s in (0.75, 2.0):
            run(
                f'short step s {s} length {hl} half px',
                lambda s=s, hl=hl: step_scene(s, rng.uniform(0, math.pi), 1000.0, 600.0, ctr, half_len=hl),
                12800,
                T,
            )

    print('\n4. low contrast step C 200 at ISO 12800 (information limit): expect none or wide se, y_post near prior')
    for s in (0.75, 2.0):
        run(f'step C 200 s {s}', lambda s=s: step_scene(s, rng.uniform(0, math.pi), 1000.0, 200.0, ctr), 12800, T)

    print('\n5. thin dark line (twig) width 2 sensor px, amp -600 on 1200 DN, flat sky')
    for iso in (400, 12800):
        for s in (0.75, 2.0):
            run(f'line s {s}', lambda s=s: line_scene(s, 2.0, rng.uniform(0, math.pi), 1200.0, -600.0, ctr), iso, T)

    print('\n6. bokeh (smooth texture, s 8 sensor px, rms 150 DN): expect none, or soft')
    for iso in (1600, 12800):
        run('bokeh s 8', lambda: bokeh_scene(n, 8.0, 150.0, 900.0, rng), iso, T)

    print('\n7. R x B added to G1 x G2 (independent of the detection planes), step C 600 s 0.75 at ISO 12800')
    run(
        'step s 0.75, G1xG2 + RxB',
        lambda: step_scene(0.75, rng.uniform(0, math.pi), 1000.0, 600.0, ctr),
        12800,
        T,
        pairs=(('G1', 'G2'), ('R', 'B')),
    )
    run(
        'step s 0.75, RxB only (no selection coupling)',
        lambda: step_scene(0.75, rng.uniform(0, math.pi), 1000.0, 600.0, ctr),
        12800,
        T,
        pairs=(('R', 'B'),),
    )

    print('\n8. old mask black-level error: flat 500 DN above black 2048 at ISO 12800, and a C 400 step')
    a, b0 = noise_model(12800)
    for label, sc in (
        ('flat', lambda y, x: 500.0 + 0 * y),
        ('step C 400 s 0.75', step_scene(0.75, 0.4, 500.0, 400.0, ctr)),
    ):
        P = render(n, sc, a, b0, rng)
        Pk = {k: v + 2048.0 for k, v in P.items()}
        z_old = old_mask_z(Pk, a, 1.3 * b0, 1.3 * b0)[8:-8, 8:-8]
        P0 = {k: v for k, v in P.items()}
        z_fix = old_mask_z({k: v + 0.0 for k, v in P0.items()}, a, 1.3 * b0, 1.3 * b0)[8:-8, 8:-8]
        print(
            f'  {label:20s} old (black in var): max z {z_old.max():.2f}, px >= 5: {(z_old >= 5).sum()}; '
            f'black removed: max z {z_fix.max():.2f}, px >= 5: {(z_fix >= 5).sum()}'
        )


if __name__ == '__main__':
    main()
