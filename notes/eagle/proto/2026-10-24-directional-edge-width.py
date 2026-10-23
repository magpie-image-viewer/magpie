# PROTOTYPE, not runtime code (eagle, 2026-10-24).
"""Smear Check *(proposed)*: one-shot motion-smear detector from per-orientation RAW edge widths.

Physics
-------
A straight edge blurred by any PSF stays an edge of the same orientation; its profile along the edge normal n is the
step convolved with the projection of the PSF onto n, and variances add. Isotropic blur (defocus, lens, OLPF,
diffraction, pixel aperture) of Gaussian-equivalent sigma s, plus a uniform linear smear of length L along the unit
vector at angle u:

    s_n^2(phi) = s^2 + (L^2/12) cos^2(phi - u) = m + R cos 2(phi - u),   m = s^2 + L^2/24,  R = L^2/24.

So defocus moves only m, motion moves the cos 2 phi amplitude R. The width of an edge is a property of the PSF in
the edge's normal direction, not of the scene: the scene only decides how many edges each orientation has. That is
why this reads widths per orientation and never energies or edge counts per orientation (those carry the content
anisotropy that sank the earlier sector-energy and spectral readings, KNOWLEDGE 5u, 5bd).

Estimator (reuses RAW Edge Width, field/rawedge.py, unchanged):
  1 edge core and band from rawedge.edge_mask (the frame's own noise line a m + b, opposed-direction FDR rule);
  2 orientation of each band pixel: the cross structure tensor of the G1 and G2 detection-scale gradients, summed over
    the core pixels within BAND half px (core only: those pixels are significant; the tensor of G1 x G2 products is
    noise-unbiased), 4 bins of the normal angle centred on 0, 45, 90, 135 deg; incoherent pixels (corners, crossings,
    coherence < COH_MIN) are left out;
  3 per bin: the cross-gradient energies at the three RAW Edge Width scales summed per 16 x 16 block, solved by
    rawedge.solve (the same step table and edge-profile exponent p: a bin of thin lines and a bin of steps both get
    their own p, the guard against hair and twigs);
  4 ellipse: weighted fit of s_k^2 on (1, cos 2 phi_k, sin 2 phi_k) over the measured bins; the bin average of
    cos 2(phi - u) over a 45 deg bin is sin(pi/4)/(pi/4) = 0.900 of the centre value (derived), so R = R_fit / 0.900;
  5 joint block jackknife (leave one block out of every bin at once) gives se(R), which carries the noise, the content
    heterogeneity and the correlation between bins.

Decision, no px constant (every threshold is a ratio of widths, so it scales with the body and the lens by itself):
  statistic T = log2(s_major / s_minor) from the fitted ellipse, with the amplitude R Rician-debiased and s_minor
  floored at the step table's finest width (0.4 sensor px, the instrument floor); se(T) by the joint jackknife.
  visible smear: T >= DELTA = log2(100/74) = 0.434 octave, the width step that moves a frame from the top of the
  Sharp band of S out of it (S = 100 x 2^-e, Sharp at S >= 74). Equivalently R >= R_vis = m (k - 1)/(k + 1), k = 2^(2 DELTA).
  state 'detected'     T >= DELTA and T / se(T) >= Z_STAR (two orthogonal bins are enough: a lower bound on R);
  state 'not'          T + Z_NOT se(T) < DELTA with at least 3 bins measured (a smear along any axis would show);
  state 'undecidable'  anything else: one orientation only, adjacent bins only, or too noisy to tell;
  state 'none'         no edge core (rawedge state none).
Z_STAR is the one statistical constant; its value is set on a static null (owner's tripod stacks), not on a named frame.

Units: half px = one Bayer-plane sample (2 sensor px) inside; widths and L reported in sensor px; u in degrees, image
coordinates (x right, y down), the direction of the smear (= the normal of the widest edges).

Run: .venv/bin/python notes/eagle/proto/2026-10-24-directional-edge-width.py   (synthetic self-test, numpy only)
"""

import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from field import rawedge  # noqa: E402

K_BINS = 4  # orientation bins of the edge normal, centred on 0, 45, 90, 135 deg
COH_MIN = 0.5  # tensor coherence (l1 - l2)/(l1 + l2) below which a band pixel is a corner / crossing: left out
BIN_FACTOR = math.sin(math.pi / K_BINS) / (math.pi / K_BINS)  # mean of cos 2(phi - u) over a bin of width pi/K_BINS
DELTA = math.log2(100.0 / 74.0)  # octaves: the Sharp band of S (S >= 74 at e <= DELTA)
K_VIS = 2.0 ** (2 * DELTA)  # visible when s_major^2 / s_minor^2 >= K_VIS
Z_STAR = 3.0  # significance of R; to be set on the static null (section 3 of the design note)
MIN_BIN_CORE = rawedge.MIN_CORE  # core px per bin
MIN_BIN_BLOCKS = rawedge.MIN_BLOCKS  # 16 px blocks per bin
F2 = (
    float(rawedge.S_GRID[0]) ** 2
)  # sensor px^2: the finest width the step table resolves (0.4 sensor px), the floor of s_minor
Z_NOT = 2.0  # one-sided bound for the state 'not' (display only: 'not' and 'undecidable' both leave the level alone)


def box_sum(img, r):
    """sum of img over a (2r+1) x (2r+1) square around each pixel (zero outside), by cumulative sums"""
    H, W = img.shape
    c = np.zeros((H + 2 * r + 1, W + 2 * r + 1))
    c[r + 1 : r + 1 + H, r + 1 : r + 1 + W] = img
    c = c.cumsum(0).cumsum(1)
    return c[2 * r + 1 :, 2 * r + 1 :] - c[: H, 2 * r + 1 :] - c[2 * r + 1 :, : W] + c[: H, : W]  # fmt: skip


def orientation_bins(grad, core, r=rawedge.BAND):
    """bin index (0..K_BINS-1, -1 = left out) and coherence per pixel. grad: (g1y, g1x, g2y, g2x) at the detection scale.
    The tensor J = sum over core px within r of the G1 x G2 gradient products (noise-unbiased); the normal angle
    phi = atan2(2 Jxy, Jxx - Jyy)/2 (0 = normal along +x: a vertical edge)."""
    g1y, g1x, g2y, g2x = grad
    c = core.astype(float)
    jxx = box_sum(g1x * g2x * c, r)
    jyy = box_sum(g1y * g2y * c, r)
    jxy = box_sum(0.5 * (g1x * g2y + g1y * g2x) * c, r)
    tr = jxx + jyy
    coh = np.hypot(jxx - jyy, 2 * jxy) / np.maximum(tr, 1e-12)
    phi = np.mod(0.5 * np.arctan2(2 * jxy, jxx - jyy), math.pi)
    b = np.mod(np.round(phi / (math.pi / K_BINS)).astype(int), K_BINS)
    b[(tr <= 0) | (coh < COH_MIN)] = -1
    return b, coh


def block_bin_sums(maps, band, bins):
    """S[block, bin, scale]: per 16 x 16 block, per orientation bin, the sum of each scale's cross-energy map over the
    band pixels of that bin; only blocks holding band pixels"""
    H, W = band.shape
    B = rawedge.BLOCK
    rows = []
    for i0 in range(0, H, B):
        for j0 in range(0, W, B):
            bm = band[i0 : i0 + B, j0 : j0 + B]
            if not bm.any():
                continue
            bb = bins[i0 : i0 + B, j0 : j0 + B]
            S = np.zeros((K_BINS, len(maps)))
            for k in range(K_BINS):
                sel = bm & (bb == k)
                if sel.any():
                    S[k] = [mp[i0 : i0 + B, j0 : j0 + B][sel].sum() for mp in maps]
            rows.append(S)
    return np.array(rows).reshape(-1, K_BINS, len(maps))


def bin_widths(E):
    """s_k^2 (sensor px^2) per bin from the bin totals E[bin, scale]; NaN where rawedge.solve has no solution"""
    out = np.full(K_BINS, np.nan)
    for k in range(K_BINS):
        r = rawedge.solve(E[k])
        if r is not None:
            out[k] = 4.0 ** r[0]  # (2^y)^2
    return out


def fit(s2, w=None):
    """least squares s_k^2 = m + b cos 2phi_k + c sin 2phi_k over the finite bins -> (m, R_true, u_deg, n_bins) or None.
    Two orthogonal bins give only b (or c): R is then a lower bound, returned with n_bins 2."""
    phi = np.arange(K_BINS) * math.pi / K_BINS
    ok = np.isfinite(s2)
    n = int(ok.sum())
    if n < 2:
        return None
    X = np.stack([np.ones(K_BINS), np.cos(2 * phi), np.sin(2 * phi)], 1)[ok]
    y = s2[ok]
    if n == 2:  # two bins: m and one harmonic (orthogonal pair) or an under-determined pair
        k = np.flatnonzero(ok)
        if (k[1] - k[0]) % 2 == 1:  # adjacent bins (45 deg apart): not identifiable
            return None
        X = X[:, [0, 1]] if k[0] % 2 == 0 else X[:, [0, 2]]
        m, h = np.linalg.lstsq(X, y, rcond=None)[0]
        bc = (h, 0.0) if k[0] % 2 == 0 else (0.0, h)
    else:
        sol = (
            np.linalg.lstsq(X, y, rcond=None)[0]
            if w is None
            else np.linalg.lstsq(X * w[ok, None], y * w[ok], rcond=None)[0]
        )
        m, bc = sol[0], (sol[1], sol[2])
    R = math.hypot(*bc) / BIN_FACTOR
    u = math.degrees(0.5 * math.atan2(bc[1], bc[0])) % 180.0
    return m, R, u, n


def pair_test(S, usable):
    """the log-domain form: per bin y_k = log2 s_k (sensor px) with its own block jackknife se (rawedge.estimate_from_blocks,
    floor MIN_SE), then the two orthogonal-pair differences D_a = y_0 - y_90, D_b = y_45 - y_135 and their hypot D, which for
    a smear along a bin centre is log2(s_major / s_minor) (the ellipse's T). Rician debias D_db = sqrt(D^2 - var_a - var_b);
    zD = D_db / se(D). Also flags bins whose width sits at a table end (clip: their se is not trustworthy)."""
    y = np.full(K_BINS, np.nan)
    se = np.full(K_BINS, np.nan)
    p = np.full(K_BINS, np.nan)
    for k in range(K_BINS):
        if not usable[k]:
            continue
        Bk = S[:, k, :]
        Bk = Bk[np.abs(Bk).sum(axis=1) > 0]
        est = rawedge.estimate_from_blocks(Bk) if Bk.shape[0] >= MIN_BIN_BLOCKS else None
        if est is not None:
            y[k], se[k], p[k] = est
    lo, hi = math.log2(rawedge.S_GRID[0]) + 1e-6, math.log2(rawedge.S_GRID[-1]) - 1e-6
    clip = [bool(np.isfinite(v) and (v <= lo or v >= hi)) for v in y]
    D = []
    V = []
    for k in range(K_BINS // 2):
        if np.isfinite(y[k]) and np.isfinite(y[k + 2]):
            D.append(y[k] - y[k + 2])
            V.append(se[k] ** 2 + se[k + 2] ** 2)
    if not D:
        return dict(y=list(y), y_se=list(se), y_p=list(p), clip=clip, D=np.nan, D_db=np.nan, zD=np.nan, n_pairs=0)
    D, V = np.array(D), np.array(V)
    Dh = float(np.hypot.reduce(D)) if len(D) > 1 else float(abs(D[0]))
    var = float(V.sum()) if len(D) > 1 else float(V[0])
    D_db = math.sqrt(max(Dh * Dh - var, 0.0)) if len(D) > 1 else max(Dh, 0.0)
    seD = math.sqrt(float(np.sum(D**2 * V)) / max(Dh * Dh, 1e-12)) if Dh > 0 else math.sqrt(var)
    return dict(y=list(y), y_se=list(se), y_p=list(p), clip=clip, D=Dh, D_db=D_db, zD=D_db / max(seD, 1e-12),
                n_pairs=len(D))  # fmt: skip


def smear_check(planes, a, bd, off=rawedge.OFFSET, excl=None, z_star=Z_STAR):
    """the reading of one window. planes: dict R, G1, G2, B (black-subtracted, rawedge.planes_of); a: shot slope
    (DN^2/DN); bd: read variances per plane name. -> dict(state, L (sensor px), u (deg), s_minor, s_major (sensor px),
    ratio s_major/s_minor, z = R/se, R, se_R, R_vis, m, n_bins, s2 (per bin), core_per_bin, ew_state)"""
    out = dict(state='none', L=np.nan, u=np.nan, s_minor=np.nan, s_major=np.nan, ratio=np.nan, z=np.nan, R=np.nan,
               se_R=np.nan, R_vis=np.nan, m=np.nan, n_bins=0, s2=[np.nan] * K_BINS, core_per_bin=[0] * K_BINS,
               ew_state='none')  # fmt: skip
    mk = rawedge.edge_mask(planes, a, bd, off, excl)
    out['ew_state'] = mk['state']
    if mk['state'] == 'none':
        return out
    bins, _coh = orientation_bins(mk['grad'], mk['core'])
    band = mk['band'] & (bins >= 0)
    maps = rawedge.cross_energy_maps(planes, off, mk['band'], mk['grad'])
    S = block_bin_sums(maps, band, bins)
    core_k = [int(np.sum(mk['core'] & (bins == k))) for k in range(K_BINS)]
    blocks_k = (np.abs(S).sum(axis=2) > 0).sum(axis=0)
    usable = np.array([core_k[k] >= MIN_BIN_CORE and blocks_k[k] >= MIN_BIN_BLOCKS for k in range(K_BINS)])
    out['core_per_bin'] = core_k

    def widths(E):
        s2 = bin_widths(E)
        s2[~usable] = np.nan
        return s2

    E = S.sum(axis=0)
    s2 = widths(E)
    out['s2'] = [float(v) for v in s2]
    f = fit(s2)
    if f is None:  # edges exist but in one orientation (or two adjacent bins): anisotropy cannot be told from content
        out['state'] = 'undecidable'
        out['n_bins'] = int(np.isfinite(s2).sum())
        return out
    m, R, u, n = f

    def stat(m, R):
        """T = log2(s_major / s_minor), s_minor floored at the step table's finest width F (the instrument floor)"""
        return 0.5 * math.log2(max(m + R, F2) / max(m - R, F2))

    T = stat(m, R)
    # joint jackknife: one block out of every bin at once
    nb = S.shape[0]
    Ts, Rs = [], []
    for i in range(nb):
        fi = fit(widths(E - S[i]))
        ok = fi is not None and fi[3] == n
        Ts.append(stat(fi[0], fi[1]) if ok else T)
        Rs.append(fi[1] if ok else R)
    Ts, Rs = np.array(Ts), np.array(Rs)
    jk = lambda v: math.sqrt((nb - 1) / nb * np.sum((v - v.mean()) ** 2)) if nb > 1 else math.inf  # noqa: E731
    se_T, se = jk(Ts), jk(Rs)
    R_db = math.sqrt(max(R * R - se * se, 0.0))  # first-order Rician bias correction of an amplitude
    T_db = stat(m, R_db)
    R_vis = m * (K_VIS - 1) / (K_VIS + 1)
    z = T_db / max(se_T, 1e-12)
    if T_db >= DELTA and z >= z_star:
        state = 'detected'
    elif n >= 3 and T_db + Z_NOT * se_T < DELTA:
        state = 'not'
    else:
        state = 'undecidable'
    out.update(state=state, L=math.sqrt(24 * R_db), u=u, s_minor=math.sqrt(max(m - R_db, F2)),
               s_major=math.sqrt(max(m + R_db, F2)), ratio=2.0**T_db, T=T_db, se_T=se_T, z=z, R=R, se_R=se,
               R_vis=R_vis, m=m, n_bins=n)  # fmt: skip
    out.update(pair_test(S, usable))
    return out


def read_window(win, ph, origin, a, obv, black, white, z_star=Z_STAR):
    """smear_check on a mosaic window with the frame's own constants, as rawedge.read_numpy takes them"""
    planes, off = rawedge.planes_of(win, ph, origin, black)
    bd = {nm: float(obv[q]) for q, nm in enumerate(rawedge.NAMES)}
    wmb = {nm: float(white) - float(black[q]) for q, nm in enumerate(rawedge.NAMES)}
    excl = rawedge.sat_mask(planes, wmb, a, bd)
    return smear_check(planes, a, bd, off, excl, z_star)


# ---------------------------------------------------------------------------------------------------------------
# Synthetic self-test: blobs (edges at every orientation) and bars (one orientation), Gaussian blur s plus a uniform
# smear L along u, pixel aperture, G1 at sensor (2i, 2j+1), G2 at (2i+1, 2j) (G2 - G1 = (+0.5, -0.5) half px, the
# rawedge.OFFSET geometry), Poisson-Gaussian noise var = a m + b. Noise constants: R5 Mark II-like, a = 2.63 ISO/1000,
# b_G per ISO from KNOWLEDGE section 4 (a stated assumption of the test, not used by the estimator).
# ---------------------------------------------------------------------------------------------------------------

SUPER = 4
B_G = {400: 40.0, 1600: 153.0, 6400: 1970.0, 12800: 7807.0}


def render(n_sensor, rng, kind, level=600.0, contrast=350.0):
    n = n_sensor * SUPER
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    img = np.full((n, n), level)
    if kind == 'blobs':
        for _ in range(30):
            cy, cx = rng.uniform(0, n, 2)
            ay, ax = rng.uniform(8, 70, 2) * SUPER
            th = rng.uniform(0, math.pi)
            dy, dx = yy - cy, xx - cx
            r1 = (dx * math.cos(th) + dy * math.sin(th)) / ax
            r2 = (-dx * math.sin(th) + dy * math.cos(th)) / ay
            img[r1**2 + r2**2 <= 1] = level + rng.uniform(-contrast, contrast)
    else:  # bars near horizontal: edge normals near vertical (90 deg)
        for _ in range(14):
            th = rng.uniform(-10, 10) * math.pi / 180
            c0 = rng.uniform(0, n)
            w = rng.uniform(2, 30) * SUPER
            d = -(xx - n / 2) * math.sin(th) + (yy - c0) * math.cos(th)
            img[np.abs(d) <= w / 2] = level + rng.uniform(-contrast, contrast)
    return np.maximum(img, 1.0)


def synth_planes(scene, s, L, u_deg, iso, rng):
    n = scene.shape[0]
    f = np.fft.fftfreq(n)
    fy, fx = np.meshgrid(f, f, indexing='ij')
    u = math.radians(u_deg)
    otf = np.exp(-2 * math.pi**2 * (s * SUPER) ** 2 * (fx**2 + fy**2)) * np.sinc(
        L * SUPER * (fx * math.cos(u) + fy * math.sin(u))
    )
    img = np.real(np.fft.ifft2(np.fft.fft2(scene) * otf))
    ns = n // SUPER
    sen = img.reshape(ns, SUPER, ns, SUPER).mean(axis=(1, 3))
    a, b = 2.63 * iso / 1000.0, B_G[iso]
    G1 = sen[0::2, 1::2]
    G2 = sen[1::2, 0::2]
    noisy = [P + np.sqrt(a * np.maximum(P, 0) + b) * rng.standard_normal(P.shape) for P in (G1, G2)]
    planes = dict(G1=noisy[0], G2=noisy[1], R=noisy[0], B=noisy[1])
    return planes, a, dict(R=b, G1=b, G2=b, B=b)


def self_test():
    print('bin factor', round(BIN_FACTOR, 4), 'DELTA', round(DELTA, 3), 'K_VIS', round(K_VIS, 3))
    cells = [('blobs', 0.8, 0, 1600), ('blobs', 0.8, 4, 1600), ('blobs', 0.8, 8, 1600), ('blobs', 0.8, 16, 1600),
             ('blobs', 3.0, 0, 1600), ('blobs', 5.0, 0, 1600), ('blobs', 0.8, 8, 6400), ('blobs', 0.8, 16, 6400),
             ('blobs', 0.8, 0, 12800), ('blobs', 0.8, 16, 12800), ('bars', 0.8, 0, 1600), ('bars', 0.8, 12, 1600)]  # fmt: skip
    for kind, s, L, iso in cells:
        res = []
        for seed in range(4):
            rng = np.random.default_rng(1000 + seed)
            scene = render(384, rng, kind)
            planes, a, bd = synth_planes(scene, s, L, 30.0, iso, rng)
            res.append(smear_check(planes, a, bd))
        st = [r['state'][:3] for r in res]
        Ls = [r['L'] for r in res]
        print(
            f'{kind:5s} s {s:3.1f} L {L:2d} ISO {iso:5d}: states {st}  L {np.round(Ls, 1)}  u {np.round([r["u"] for r in res], 0)}'
            f'  ratio {np.round([r["ratio"] for r in res], 2)}  z {np.round([r["z"] for r in res], 1)}  bins {[r["n_bins"] for r in res]}'
            f'  D {np.round([r.get("D_db", np.nan) for r in res], 2)}  zD {np.round([r.get("zD", np.nan) for r in res], 1)}'
        )


if __name__ == '__main__':
    self_test()
