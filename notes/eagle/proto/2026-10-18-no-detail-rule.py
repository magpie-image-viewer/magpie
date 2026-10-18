# PROTOTYPE, not runtime code
"""Empty Target (proposed): is there anything to measure inside the target at all?

eagle, 2026-10-18. Design note: notes/eagle/2026-10-18-no-detail-rule.md.

Question. The Fusion Score of a frame whose AF box (or subject zone) lies on featureless content (sky, a smooth
background) is a prior, not a measurement: every edge reading is missing, the burst medians stand in, and the stage-B
blur width comes from the Exposure Noise term alone (burst 129, R52_9823-9829: p 0.53-0.77, level likely). The rule
below withholds such a frame ("no detail in the target: unrated") instead of ranking it.

Observation model, per green plane P in {G1, G2} of the target (DN above black, plane px = 2 sensor px):
    P(x) = m + t(x) + s(x) + n_P(x)
  m     the mean level (DN);
  t(x)  a smooth trend (sky gradient, vignetting): removed by a least-squares plane fit;
  s(x)  the scene structure, the same in G1 and G2 up to the half-plane-px diagonal shift (the green-pair rule);
  n_P   noise, independent between G1 and G2, variance sigma^2 = a m + b (Frame Noise line of the frame, sensor-dictated).

Reading. The G1 x G2 cross power in a frequency band B (G2 phase-shifted onto the G1 grid) estimates the variance of the
shared structure in that band, S_B (DN^2), with no noise bias (noise terms have zero expectation). Under noise alone

    E[S_B] = 0,   SD[S_B] = kappa * sigma^2 * sqrt(N_B) / N      (derived below, checked numerically in selftest())

with N the plane pixel count, N_B the number of FFT bins in the band and kappa = sqrt(N sum w^4 / (sum w^2)^2) the
neighbour-bin correlation of the window (1.944 for 2-D Hann, KNOWLEDGE 5ac; 1.13 for the Tukey 0.25 used here; checked).
Three numbers per band:
    z_B = S_B / SD[S_B]            significance: is the shared structure above the noise at all?
    R_B = S_B / sigma^2            detail-to-noise variance ratio per pixel (size-independent)
    c_B = sqrt(max(S_B, 0)) / m    RMS modulation of the structure (dimensionless; what a sky can and cannot reach)

Bands, cycles per sensor px (plane Nyquist 0.25):
    coarse [F_LO, 0.03)   periods 33 px and up: what a deep defocus (disc 20-40 px) still keeps
    mid    [0.03, 0.08)   periods 12-33 px
    fine   [0.08, 0.25]   periods 4-12 px: gone under any blur above ~4 px
The row and column lines of the spectrum (fx = 0 or fy = 0) are left out: fixed row / column pattern noise is shared by
G1 and G2 and lives there (green-pair rule 5).

Rule (constants from the data of the note, section 3). Per band, the lower and upper confidence bounds of the modulation:
    L_B = sqrt(max(S_B - K_SD SD[S_B], 0)) / m,   U_B = sqrt(max(S_B + K_SD SD[S_B], 0)) / m
    L = max over the three bands of L_B,  U = max of U_B
    detail        L >= C_MIN   (some band holds structure of at least C_MIN modulation, beyond K_SD noise sd)
    empty         U <  C_MIN   (even the noise-allowed upper bound of every band is below the floor: nothing there)
    undetermined  otherwise    (too noisy to tell: a small target at high ISO)
Recommended use: rate only on 'detail'; 'empty' and 'undetermined' are unrated with their own reason text.
Why per band and not one whole band: a deep defocus keeps only the coarse band; summed with the mid and fine bins
(noise only) its z drops below any threshold (ISO 51200 stacks: z_all 0.6-2.9, z_coarse 8.8-21.6). Why a modulation and
not a z alone: at ISO 100 cloud is real structure (z_coarse up to 468 on a 480 px sky box) but its modulation stays
at or below 0.80 %; real AF boxes start at 1.23 %, real judged crops at 0.88 % (1 of 869 under 1 %).
"""

import math

import numpy as np

# ---- constants (section 3 of the note: the thresholds and where they come from) ----
F_LO_MIN = 0.008  # cycles per sensor px: lowest band edge (period 125 px)
F_EDGES = (0.03, 0.08)  # coarse / mid / fine split, cycles per sensor px
F_HI = 0.25  # plane Nyquist in cycles per sensor px
TUKEY_ALPHA = 0.25  # taper share of the analysis window (window2)
K_SD = 3.0  # noise sd taken off (L) or added (U) before the modulation is read
C_MIN = 0.010  # modulation floor, RMS structure / mean level (Tukey window): sky reads L <= 0.80 % (320 boxes, ISO
#                100-25600), real AF boxes L >= 1.23 % (288), real judged crops L >= 0.88 % (869; 1 below 1 %); note section 3
MIN_PLANE = 32  # plane px: a target smaller than this on a side is not tested (too few bins: the rule abstains)


# ---------------------------------------------------------------- planes and preprocessing


def green_planes(mosaic, cfa):
    """the two green planes of a Bayer mosaic window. mosaic: (H, W) DN above black; cfa: 2x2 array of colour letters of
    the window's top-left cell, e.g. [['R','G'],['G','B']]. Returns G1 (the green on the R row), G2 (the green on the B row)
    and off2 = (dy, dx) of G2 against G1 in plane px. For RGGB: G1 at (0, 1), G2 at (1, 0): off2 = (+0.5, -0.5)."""
    pos = [(r, c) for r in (0, 1) for c in (0, 1) if cfa[r][c] == 'G']
    row_r = [r for r in (0, 1) for c in (0, 1) if cfa[r][c] == 'R'][0]
    (r1, c1), (r2, c2) = sorted(pos, key=lambda rc: rc[0] != row_r)  # G1 is the green on the red row
    H2, W2 = mosaic.shape[0] // 2, mosaic.shape[1] // 2
    G1 = mosaic[r1 : 2 * H2 : 2, c1 : 2 * W2 : 2].astype(float)
    G2 = mosaic[r2 : 2 * H2 : 2, c2 : 2 * W2 : 2].astype(float)
    return G1, G2, ((r2 - r1) / 2.0, (c2 - c1) / 2.0)


def detrend(P):
    """P minus its least-squares plane c0 + cy y + cx x (removes the mean, a sky gradient, vignetting) -> (residual, mean)"""
    h, w = P.shape
    y, x = np.mgrid[0:h, 0:w]
    A = np.stack([np.ones(h * w), (y.ravel() - h / 2) / h, (x.ravel() - w / 2) / w], axis=1)
    coef, *_ = np.linalg.lstsq(A, P.ravel(), rcond=None)
    return P - (A @ coef).reshape(h, w), float(P.mean())


def tukey(n, alpha):
    """1-D Tukey (tapered cosine) window: flat in the middle, a cosine taper over alpha / 2 of the length at each end;
    alpha = 1 is the Hann window"""
    x = np.arange(n) / max(n - 1, 1)
    w = np.ones(n)
    t = alpha / 2.0
    lo, hi = x < t, x > 1 - t
    w[lo] = 0.5 * (1 - np.cos(math.pi * x[lo] / t))
    w[hi] = 0.5 * (1 - np.cos(math.pi * (1 - x[hi]) / t))
    return w


def window2(h, w):
    """the separable 2-D analysis window. Tukey, not Hann: a Hann window gives the outer third of the box almost no weight,
    so an edge near the box border (a building corner, a wing tip) is not seen (KNOWLEDGE 5ac; real case R52_3487 in the
    note); the short taper still stops the box border from leaking into the spectrum"""
    return np.outer(tukey(h, TUKEY_ALPHA), tukey(w, TUKEY_ALPHA))


def kappa_of(win):
    """SD inflation of a cross spectrum summed over a wide band, from the window's neighbour-bin correlation: the
    equivalent-noise-bandwidth factor sqrt(N sum w^4 / (sum w^2)^2) (derived; 1.944 for a 2-D Hann window = the 1.94 of
    KNOWLEDGE 5ac; checked by the null rows of selftest(), z sd ~1)"""
    return math.sqrt(win.size * float(np.sum(win**4)) / float(np.sum(win**2)) ** 2)


# ---------------------------------------------------------------- the reading


def band_masks(h, w):
    """boolean masks (h, w) of the FFT bins of each band, by radial frequency in cycles per SENSOR px (plane frequency / 2);
    the fx = 0 and fy = 0 lines are excluded (row / column pattern noise). F_LO = max(F_LO_MIN, 2 cycles over the short
    side): below two cycles a frequency is not resolved by the window."""
    fy = np.fft.fftfreq(h)[:, None] / 2.0  # cycles per sensor px
    fx = np.fft.fftfreq(w)[None, :] / 2.0
    fr = np.hypot(fy, fx)
    off_axes = (np.abs(fy) > 0) & (np.abs(fx) > 0)
    f_lo = max(F_LO_MIN, 2.0 / (2.0 * min(h, w)))  # 2 cycles over the short side, in cycles per sensor px
    e = (f_lo,) + F_EDGES + (F_HI + 1e-9,)
    names = ('coarse', 'mid', 'fine')
    m = {nm: off_axes & (fr >= e[k]) & (fr < e[k + 1]) for k, nm in enumerate(names)}
    m['all'] = off_axes & (fr >= f_lo) & (fr < F_HI + 1e-9)
    return m, f_lo


def target_detail(G1, G2, off2, a, b):
    """the Empty Target reading of one target. G1, G2: green planes (DN above black, same shape, plane px); off2: (dy, dx) of
    G2 against G1 in plane px; a, b: the frame's noise line var = a m + b (DN^2, per green plane; Frame Noise). Returns
    dict(m, sigma2, f_lo, and per band S, z, R, c, n_bins) and empty (bool) / why (str), or None when the target is too small."""
    h, w = min(G1.shape[0], G2.shape[0]), min(G1.shape[1], G2.shape[1])
    if min(h, w) < MIN_PLANE:
        return None
    r1, m1 = detrend(G1[:h, :w])
    r2, m2 = detrend(G2[:h, :w])
    m = 0.5 * (m1 + m2)
    sigma2 = a * max(m, 0.0) + b  # the noise variance of one green sample at this level (DN^2)
    win = window2(h, w)
    kappa = kappa_of(win)
    F1 = np.fft.fft2(r1 * win)
    F2 = np.fft.fft2(r2 * win)
    fy = np.fft.fftfreq(h)[:, None]
    fx = np.fft.fftfreq(w)[None, :]
    # G2[i] samples the scene at G1 position i + off2, so (numpy FFT sign convention) F2 = S exp(+2 pi i f.off2): multiply by
    # exp(-2 pi i f.off2) to move G2 onto the G1 grid (green-pair rule 3; sign checked in selftest, case 'sign check')
    F2 = F2 * np.exp(-2j * math.pi * (fy * off2[0] + fx * off2[1]))
    C = np.real(F1 * np.conj(F2))
    N = h * w
    W2 = float(np.sum(win**2))
    masks, f_lo = band_masks(h, w)
    out = dict(m=m, sigma2=sigma2, f_lo=f_lo, h=h, w=w)
    for nm, mk in masks.items():
        nb = int(mk.sum())
        # Parseval: sum_k |F_k|^2 = N sum_x |x w|^2, and sum_x (w x)^2 ~ var * W2, so the band variance is
        # sum_band C / (N W2) (DN^2); the noise-only SD of that sum is kappa sigma^2 sqrt(nb) / N
        S = float(C[mk].sum()) / (N * W2) if nb else float('nan')
        sd0 = kappa * sigma2 * math.sqrt(max(nb, 1)) / N
        out[nm] = dict(
            S=S,
            z=S / sd0 if sd0 > 0 else float('nan'),
            R=S / sigma2 if sigma2 > 0 else float('nan'),
            c=math.sqrt(max(S, 0.0)) / m if m > 0 else float('nan'),
            n_bins=nb,
        )
    L = U = 0.0
    for nm in ('coarse', 'mid', 'fine'):
        S, nb = out[nm]['S'], out[nm]['n_bins']
        if not nb or m <= 0:
            continue
        sd = kappa * sigma2 * math.sqrt(nb) / N
        out[nm]['L'] = math.sqrt(max(S - K_SD * sd, 0.0)) / m
        out[nm]['U'] = math.sqrt(max(S + K_SD * sd, 0.0)) / m
        L, U = max(L, out[nm]['L']), max(U, out[nm]['U'])
    out['L'], out['U'] = L, U
    out['state'] = 'detail' if L >= C_MIN else ('empty' if U < C_MIN else 'undetermined')
    out['empty'] = out['state'] != 'detail'  # the recommended rule: rate only on measured detail
    out['why'] = {
        'detail': '',
        'empty': f'no detail in the target (structure below {100 * C_MIN:.1f} % of the level at any scale): unrated',
        'undetermined': f'detail not measurable above the noise in this target (at most {100 * U:.1f} %): unrated',
    }[out['state']]
    return out


# ---------------------------------------------------------------- synthetic test


def _render(scene, a, b, rng):
    """a noisy RGGB mosaic from a scene sampled at sensor px (H, W), DN above black, Poisson-Gaussian noise var = a m + b
    (scaled Poisson: a electrons-to-DN, read noise b DN^2); only the greens matter here, R and B get the same scene"""
    e = rng.poisson(np.maximum(scene, 0) / a) * a
    return e + rng.normal(0.0, math.sqrt(b), scene.shape)


def _gauss_blur(img, s):
    """Gaussian blur of sigma s sensor px by FFT (periodic; the test scenes are padded)"""
    h, w = img.shape
    fy = np.fft.fftfreq(h)[:, None]
    fx = np.fft.fftfreq(w)[None, :]
    H = np.exp(-2 * math.pi**2 * s**2 * (fy**2 + fx**2))
    return np.real(np.fft.ifft2(np.fft.fft2(img) * H))


def selftest(seed=1):
    rng = np.random.default_rng(seed)
    cfa = [['R', 'G'], ['G', 'B']]
    size = 320  # sensor px, about an AF box
    yy, xx = np.mgrid[0:size, 0:size]
    rows = []

    def run(label, scene, a, b, reps=1):
        res = []
        for _ in range(reps):
            mos = _render(scene, a, b, rng)
            G1, G2, off2 = green_planes(mos, cfa)
            res.append(target_detail(G1, G2, off2, a, b))
        z = np.array([r['all']['z'] for r in res])
        L = np.array([r['L'] for r in res])
        st = [r['state'][0] for r in res]
        rows.append((label, a, b, float(np.mean(z)), float(np.std(z)), float(np.median(L)), ''.join(sorted(set(st)))))

    # 1. pure flat field with a gradient: the null. z must be ~N(0, 1) if kappa is right
    for a, b in ((0.4, 4.0), (6.0, 60.0), (25.0, 300.0)):  # ~ISO 100, ~1600, ~25600 at the R5 II's scale (orders only)
        sky = 3000.0 + 0.8 * xx + 0.3 * yy
        run('flat+gradient (null)', sky, a, b, reps=60)
    # 2. faint cloud: 0.15 % RMS structure at periods 100-300 px
    cloud = 3000.0 * (1 + 0.0015 * _gauss_blur(rng.normal(size=(size, size)), 25) / 0.0113)
    for a, b in ((0.4, 4.0), (25.0, 300.0)):
        run('cloud 0.15 % RMS', cloud, a, b, reps=20)
    # 3. a dark bird edge (step 3000 -> 600 DN) blurred by sigma 12 sensor px (deep defocus, disc ~30 px)
    edge = np.where(xx + 0.3 * yy > size / 2, 600.0, 3000.0)
    for s in (1.0, 12.0, 24.0):
        for a, b in ((0.4, 4.0), (25.0, 300.0)):
            run(f'edge, blur sigma {s:g} px', _gauss_blur(edge, s), a, b, reps=10)
    # 4. a low-contrast edge (5 % step) at blur 12 px, high ISO: the hardest real target
    edge5 = np.where(xx + 0.3 * yy > size / 2, 2850.0, 3000.0)
    run('5 % edge, blur 12 px', _gauss_blur(edge5, 12.0), 25.0, 300.0, reps=10)
    # 5. shared row pattern noise only (banding 2 DN RMS, identical in G1 and G2): must stay empty
    band = 3000.0 + np.repeat(rng.normal(0, 2.0, (size, 1)), size, axis=1)
    run('row banding 2 DN', band, 6.0, 60.0, reps=20)

    # 6. sign check of the G2 shift: noise-free fine texture, aligned cross power must be positive and close to the auto power
    tex = _gauss_blur(rng.normal(size=(size, size)) * 100.0, 0.7) + 3000.0
    G1, G2, off2 = green_planes(tex, cfa)
    good = target_detail(G1, G2, off2, 1e-9, 1e-9)['fine']['S']
    bad = target_detail(G1, G2, (-off2[0], -off2[1]), 1e-9, 1e-9)['fine']['S']
    print(f'sign check, fine band S (DN^2): shift as coded {good:.0f}, opposite sign {bad:.0f}')

    print(f'{"case":28s} {"a":>5s} {"b":>6s} {"z mean":>8s} {"z sd":>6s} {"L med %":>8s} {"states":>6s}')
    for r in rows:
        print(f'{r[0]:28s} {r[1]:5.1f} {r[2]:6.0f} {r[3]:8.2f} {r[4]:6.2f} {100 * r[5]:8.3f} {r[6]:>6s}')
    print('states: d = detail, e = empty, u = undetermined; z: whole-band significance (null sd should be ~1)')
    return rows


if __name__ == '__main__':
    selftest()
