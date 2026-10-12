# PROTOTYPE, not runtime code. eagle, 2026-10-12. numpy only (imports the numpy reference of RAW Edge Width).
"""Sharpest Region: a whole-frame RAW blur map and the sharpest credible region of the frame, in px on the Blur Scale.

Problem
  Estimate, from the RAW mosaic of one frame, the blur of the sharpest part of the image as the diameter D of a defocus
  disc in sensor px (the Blur Scale's unit, field/blurscale.py), independent of the AF box and of any subject finder.

Observation model (sensor px, DN above black)
  green planes G1 (sensor (2i, 2j+1)) and G2 (sensor (2i+1, 2j)) of the mosaic:
      G_k = (scene * PSF)(sampled at the plane's positions) + n_k,   var(n_k) = a m + b_k,   n_1, n_2 independent
  PSF = pixel aperture (box, sigma 0.29) * OLPF (4-spot, sigma about 0.5, inferred) * lens (unknown) * Airy (sigma
  0.42 lambda N_eff / pitch) * defocus disc (diameter D) * motion (not modelled here).
  Per edge, the Gaussian-equivalent width adds in variance:
      s^2 = s0^2 + s_airy^2 + (D / 4)^2           (a disc of diameter D has per-axis sigma D / 4)
  s0 is the system floor without diffraction (pixel, OLPF, lens): not in the file, calibrated (section "floor").

Estimator (per 16 x 16 half-px block, then pooled over a region)
  1  edge evidence: RAW Edge Width's confirmed edge core (both green planes, per-plane z against a m + b, direction
     agreement, FDR on the opposed-direction count), chosen per TILE (8 x 8 blocks = 128 half px = 256 sensor px), and
     its band (core dilated by 5 half px).
  2  energies: the G1 x G2 cross products of Gaussian-derivative gradients at three scales (0.6, 1.5, 3.0 half px),
     summed over the band per block. Independent noise -> the sums hold signal only (zero-mean noise term).
  3  width: the energy ratios L1 = ln(E_f / E_m), L2 = ln(E_m / E_c) through the step table and the profile exponent
     guard of field/rawedge.solve -> log2 s (sensor px). Ratios are formed from POOLED energies (sum first, then
     ratio), never by averaging per-block widths: the ratio of sums is the noise-proper pooling.
  4  region: the sharpest credible connected set of tiles (pick_region). Selection and reading use disjoint blocks
     (checkerboard split of the blocks): the selection cannot pick blocks whose noise happened to make them sharp, so
     the reading is free of the winner's curse.
  5  scale: D_eff = 4 sqrt(max(s^2 - s0^2, 0)) (includes the Airy disc, like the Blur Scale's eff_limits), graded
     against sqrt(L^2 + airy^2), L = 1.5 / 3 / 6 px.

Self test: `python 2026-10-12-sharpest-region.py` renders dead-leaves scenes through the physical PSF with
Poisson-Gaussian noise (R5 Mark II noise model) and prints the recovery tables quoted in the note.
"""

import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))
from field import rawedge as RE  # noqa: E402  (numpy reference of RAW Edge Width: kernels, mask rules, step table)

BLOCK = RE.BLOCK  # 16 half px
TILE_B = 8  # blocks per tile side: a tile is 128 half px = 256 sensor px
MARGIN = 24  # half px of context around each stripe (covers the widest kernel, 4 x 3.0 + 1, and the band dilation)
MIN_TILE_CORE = 20  # confirmed core px for a tile to count (RE.MIN_CORE)
MAX_REGION_TILES = 6  # a region is at most 6 tiles (about 0.4 MP): one depth plane of a bird-sized subject
SEEDS = 8  # candidate seeds tried
JOIN_LOG2 = 0.35  # a neighbour joins when its selection width is within this (log2) of the region's, or within 2 se
LIMITS = (1.5, 3.0, 6.0)  # Blur Scale limits, disc diameter px


# ---------------------------------------------------------------------------------------------------------------------
# 1-3: block energy map of a whole frame
# ---------------------------------------------------------------------------------------------------------------------
def _tile_threshold(z1, z2, cos, zone):
    """the lowest per-plane z threshold of RE.T_GRID whose opposed-direction count is at most RE.FDR_MAX of the aligned
    count inside this tile (the RAW Edge Width rule, applied per tile instead of per AF box). -> t or None"""
    for t in RE.T_GRID:
        both = (z1 >= t) & (z2 >= t) & zone
        n_al = int(np.sum(both & (cos >= RE.COS_MIN)))
        n_op = int(np.sum(both & (cos <= -RE.COS_MIN)))
        if n_al >= 1 and n_op <= RE.FDR_MAX * n_al:
            return t
    return None


def block_energies(planes, a, b, off=RE.OFFSET, white_minus_black=None):
    """the whole-frame block map. planes: dict R, G1, G2, B (black-subtracted, equal shape, half px); a: shot slope
    (DN^2 per DN); b: dict of read variances per plane; off: plane offsets in half px (RE convention).
    -> dict E (nby, nbx, 3) cross energies over the band per block, nband (band px per block), core (tile core px per
    tile), tstate (tile state: 0 none, 1 edge, 2 texture), share (tile core share)"""
    G1, G2 = planes['G1'], planes['G2']
    H, W = G1.shape
    nby, nbx = H // BLOCK, W // BLOCK
    nty, ntx = -(-nby // TILE_B), -(-nbx // TILE_B)
    E = np.zeros((nby, nbx, len(RE.SCALES)))
    nband = np.zeros((nby, nbx), int)
    core_t = np.zeros((nty, ntx), int)
    tstate = np.zeros((nty, ntx), int)
    share_t = np.zeros((nty, ntx))
    S = TILE_B * BLOCK
    for ty in range(nty):
        r0, r1 = ty * S, min((ty + 1) * S, nby * BLOCK)
        q0, q1 = max(r0 - MARGIN, 0), min(r1 + MARGIN, H)  # stripe with context
        P = {nm: planes[nm][q0:q1] for nm in RE.NAMES}
        excl = RE.sat_mask(P, white_minus_black, a, b) if white_minus_black else np.zeros(P['G1'].shape, bool)
        # detection-scale gradients, local means from the OTHER plane (keeps z free of its own noise), per-plane z
        g1y, g1x, k = RE.gradient(P['G1'], 'G1', RE.SD, off)
        g2y, g2x, _ = RE.gradient(P['G2'], 'G2', RE.SD, off)
        m1 = np.maximum(RE.smooth(P['G2'], 'G2', off=off), 0.0)
        m2 = np.maximum(RE.smooth(P['G1'], 'G1', off=off), 0.0)
        h1, h2 = np.hypot(g1y, g1x), np.hypot(g2y, g2x)
        z1 = h1 / (np.sqrt(a * m1 + b['G1']) * k)
        z2 = h2 / (np.sqrt(a * m2 + b['G2']) * k)
        cos = (g1y * g2y + g1x * g2x) / np.maximum(h1 * h2, 1e-12)
        # frame zone: 8 half px from the frame border, no saturated neighbourhood
        zone = np.zeros(z1.shape, bool)
        zone[:, RE.ZONE_MARGIN : W - RE.ZONE_MARGIN] = True
        if q0 == 0:
            zone[: RE.ZONE_MARGIN] = False
        if q1 == H:
            zone[-RE.ZONE_MARGIN :] = False
        zone &= ~excl
        core = np.zeros(z1.shape, bool)
        lo = r0 - q0  # stripe row of the tile row's first row
        for tx in range(ntx):
            c0, c1 = tx * S, min((tx + 1) * S, nbx * BLOCK)
            tz = np.zeros(z1.shape, bool)
            tz[lo : lo + (r1 - r0), c0:c1] = True
            tz &= zone
            t = _tile_threshold(z1, z2, cos, tz)
            if t is None:
                continue
            c = (z1 >= t) & (z2 >= t) & (cos >= RE.COS_MIN) & tz
            n = int(c.sum())
            core_t[ty, tx] = n
            share_t[ty, tx] = n / max(int(tz.sum()), 1)
            if n >= MIN_TILE_CORE:
                core |= c
                tstate[ty, tx] = 2 if share_t[ty, tx] > RE.MAX_CORE_SHARE else 1
        if not core.any():
            continue
        band = RE.dilate(core, RE.BAND) & zone
        maps = RE.cross_energy_maps(P, off, band, (g1y, g1x, g2y, g2x))
        for by in range(r0 // BLOCK, r1 // BLOCK):
            i0 = by * BLOCK - q0
            for bx in range(nbx):
                j0 = bx * BLOCK
                m = band[i0 : i0 + BLOCK, j0 : j0 + BLOCK]
                n = int(m.sum())
                if n:
                    nband[by, bx] = n
                    for s_i, mp in enumerate(maps):
                        E[by, bx, s_i] = mp[i0 : i0 + BLOCK, j0 : j0 + BLOCK][m].sum()
    return dict(E=E, nband=nband, core=core_t, tstate=tstate, share=share_t)


# ---------------------------------------------------------------------------------------------------------------------
# width of a set of blocks (pooled energies) with a jackknife standard error
# ---------------------------------------------------------------------------------------------------------------------
P_LOW = 0.45  # profile exponent below which the energies fit no member of the family (see on_model)
S_FLOOR = 0.41  # sensor px: a reading at the step table's end (0.40) is a clipped one, not a width


def on_model(E):
    """True when the pooled energies E (3,) fit the profile family E(sigma) = A (s^2 + sigma^2)^-p with p >= P_LOW and a
    width inside the step table. Real frames hold content outside it (2026-10-12 probe, R52_0961/0962 regions: L1 1.0,
    L2 0.52-0.65, i.e. more fine energy than any step and less mid-to-coarse fall than a step: band-limited fine texture
    such as feather barbs, or aliasing). Such content has no defocus width; the sharpest-tile search finds it first
    because it maximises L1. Off-model sums are 'no reading', never 'sharp'."""
    Ef, Em, Ec = E
    if not (Ec > 0 and Em > Ec and Ef > Em):
        return False
    L1, L2 = math.log(Ef / Em), math.log(Em / Ec)
    sm, sc = RE.SCALES[1], RE.SCALES[2]
    s = RE.s_from_step_L1(L1)
    for _ in range(3):
        sh2 = (s / 2) ** 2
        p_raw = L2 / math.log((sh2 + sc**2) / (sh2 + sm**2))
        s = RE.s_from_step_L1(L1 * 0.5 / min(max(p_raw, RE.P_MIN), RE.P_MAX))
    return p_raw >= P_LOW and s >= S_FLOOR


GATE = True  # on_model gate on (the prototype's default); False reproduces the RAW Edge Width solve alone


def width_of_blocks(B):
    """(log2 s in sensor px, jackknife se, p) of block energy rows B (n, 3), or None when the pooled energies are out
    of order (noise or no edge) or off the profile family (on_model). The pooled ratio is the estimate;
    leave-one-block-out gives its se"""
    if B.shape[0] < RE.MIN_BLOCKS:
        return None
    if GATE and not on_model(B.sum(axis=0)):
        return None
    return RE.estimate_from_blocks(B)


def tile_blocks(EM, ty, tx, parity=None):
    """block energy rows of tile (ty, tx); parity 0 / 1 keeps the blocks with (by + bx) % 2 == parity (the
    checkerboard split), None keeps all. Only blocks of tiles whose state is edge or texture count"""
    E, nb = EM['E'], EM['nband']
    if EM['tstate'][ty, tx] == 0:
        return np.zeros((0, 3))
    rows = []
    for by in range(ty * TILE_B, min((ty + 1) * TILE_B, E.shape[0])):
        for bx in range(tx * TILE_B, min((tx + 1) * TILE_B, E.shape[1])):
            if nb[by, bx] and (parity is None or (by + bx) % 2 == parity):
                rows.append(E[by, bx])
    return np.array(rows).reshape(-1, 3)


def region_blocks(EM, tiles, parity=None):
    return np.concatenate([tile_blocks(EM, ty, tx, parity) for ty, tx in tiles] or [np.zeros((0, 3))])


# ---------------------------------------------------------------------------------------------------------------------
# 4: the sharpest credible region
# ---------------------------------------------------------------------------------------------------------------------
def tile_map(EM, parity=None):
    """per tile (log2 s, se) of the tile's blocks (NaN when no reading)"""
    nty, ntx = EM['tstate'].shape
    Y, SE = np.full((nty, ntx), np.nan), np.full((nty, ntx), np.nan)
    for ty in range(nty):
        for tx in range(ntx):
            r = width_of_blocks(tile_blocks(EM, ty, tx, parity))
            if r is not None:
                Y[ty, tx], SE[ty, tx] = r[0], r[1]
    return Y, SE


def grow(EM, seed, Ysel, SEsel, sel_parity):
    """grow a connected region from seed: add the 8-neighbour tile whose selection width is closest to the region's
    pooled selection width, while it lies within JOIN_LOG2 or 2 joint se of it, up to MAX_REGION_TILES. The region is
    one depth plane: a neighbour that is much softer (background) or much sharper (a twig in front) stays out"""
    reg = [seed]
    nty, ntx = Ysel.shape
    while len(reg) < MAX_REGION_TILES:
        r = width_of_blocks(region_blocks(EM, reg, sel_parity))
        if r is None:
            break
        y_reg, se_reg = r[0], r[1]
        best, best_d = None, None
        for ty, tx in reg:
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    q = (ty + dy, tx + dx)
                    if q in reg or not (0 <= q[0] < nty and 0 <= q[1] < ntx) or not np.isfinite(Ysel[q]):
                        continue
                    d = abs(Ysel[q] - y_reg)
                    if d <= max(JOIN_LOG2, 2 * math.hypot(SEsel[q], se_reg)) and (best is None or d < best_d):
                        best, best_d = q, d
        if best is None:
            break
        reg.append(best)
    return reg


def pick_region(EM, sel_parity=0, k_ucb=1.0):
    """the sharpest credible region. Selection on the blocks of parity sel_parity, reading on the others.
    Seeds: the SEEDS tiles with the smallest upper bound y + k_ucb se (a single noisy tile cannot win on luck: its se is
    large). Each seed grows a region; the region with the smallest pooled upper bound y_sel + k_ucb se_sel wins.
    -> dict(tiles, y_sel, se_sel, y, se (held-out reading, log2 s sensor px), y_all, n_blocks) or None"""
    Ysel, SEsel = tile_map(EM, sel_parity)
    ok = np.isfinite(Ysel)
    if not ok.any():
        return None
    ucb = np.where(ok, Ysel + k_ucb * SEsel, np.inf)
    order = np.argsort(ucb, axis=None)[:SEEDS]
    best = None
    for flat in order:
        if not np.isfinite(ucb.flat[flat]):
            break
        seed = tuple(int(v) for v in np.unravel_index(flat, ucb.shape))
        reg = grow(EM, seed, Ysel, SEsel, sel_parity)
        r = width_of_blocks(region_blocks(EM, reg, sel_parity))
        if r is None:
            continue
        u = r[0] + k_ucb * r[1]
        if best is None or u < best[0]:
            best = (u, reg, r)
    if best is None:
        return None
    _, reg, rsel = best
    held = width_of_blocks(region_blocks(EM, reg, 1 - sel_parity))
    allr = width_of_blocks(region_blocks(EM, reg, None))
    return dict(
        tiles=reg,
        y_sel=rsel[0],
        se_sel=rsel[1],
        y=held[0] if held else math.nan,
        se=held[1] if held else math.nan,
        y_all=allr[0] if allr else math.nan,
        se_all=allr[1] if allr else math.nan,
        n_blocks=int(region_blocks(EM, reg, None).shape[0]),
    )


# ---------------------------------------------------------------------------------------------------------------------
# 5: the Blur Scale
# ---------------------------------------------------------------------------------------------------------------------
def disc_px(s, s0):
    """Blur Scale disc diameter (sensor px, includes diffraction) of a Gaussian-equivalent width s over the system
    floor s0 (both sensor px): D_eff = 4 sqrt(s^2 - s0^2), 0 at or below the floor"""
    return 4.0 * math.sqrt(max(s * s - s0 * s0, 0.0))


def airy_disc_px(n_eff, pitch_um, lam_um=0.55):
    """the Blur Scale's Airy disc: 4 x Gaussian sigma 0.42 lambda N / pitch (field/blurscale.airy_px)"""
    return 4.0 * 0.42 * lam_um * n_eff / pitch_um


def grade(d_eff, airy):
    """Blur Scale grade of an effective disc d_eff against the limits sqrt(L^2 + airy^2)"""
    eff = [math.hypot(L, airy) for L in LIMITS]
    for name, lim in zip(('sharp', 'slight', 'soft'), eff):
        if d_eff <= lim:
            return name
    return 'verysoft'


# ---------------------------------------------------------------------------------------------------------------------
# synthetic scenes and the physical PSF (self test)
# ---------------------------------------------------------------------------------------------------------------------
def dead_leaves(n_fine, rng, lo, hi, r_min, r_max, n_discs):
    """dead-leaves scene on an n_fine x n_fine grid: discs with radius density r^-3 (scale invariant) between r_min and
    r_max fine px, levels uniform in [lo, hi] DN, painted back to front. Edges of every orientation and curvature"""
    img = np.full((n_fine, n_fine), 0.5 * (lo + hi))
    u = rng.random(n_discs)
    r = 1.0 / np.sqrt(u * (r_min**-2 - r_max**-2) + r_max**-2)  # inverse CDF of p(r) ~ r^-3
    cy, cx = rng.random(n_discs) * n_fine, rng.random(n_discs) * n_fine
    lev = rng.uniform(lo, hi, n_discs)
    for k in range(n_discs):
        y0, y1 = int(max(cy[k] - r[k], 0)), int(min(cy[k] + r[k] + 1, n_fine))
        x0, x1 = int(max(cx[k] - r[k], 0)), int(min(cx[k] + r[k] + 1, n_fine))
        if y1 <= y0 or x1 <= x0:
            continue
        yy, xx = np.mgrid[y0:y1, x0:x1]
        m = (yy + 0.5 - cy[k]) ** 2 + (xx + 0.5 - cx[k]) ** 2 <= r[k] ** 2
        img[y0:y1, x0:x1][m] = lev[k]
    return img


def psf_otf(n_fine, os_, D, s_gauss, olpf_d):
    """optical transfer function on the fine grid (os_ fine px per sensor px) of: defocus disc of diameter D sensor px
    (anti-aliased, 8 x 8 sub-samples per fine px), Gaussian sigma s_gauss sensor px (lens + Airy), 4-spot OLPF of spot
    spacing olpf_d sensor px. The pixel aperture is applied later by block-averaging os_ x os_ fine px"""
    f = np.fft.fftfreq(n_fine)  # cycles per fine px
    FY, FX = np.meshgrid(f, f, indexing='ij')
    H = np.exp(-2 * (math.pi * s_gauss * os_) ** 2 * (FY**2 + FX**2)).astype(complex)
    # OLPF: four impulses at (0, 0), (d, 0), (0, d), (d, d): transfer cos(pi f d) per axis (centred), magnitude only
    d = olpf_d * os_
    H *= np.cos(math.pi * FY * d) * np.cos(math.pi * FX * d)
    if D > 0:
        R = 0.5 * D * os_
        rr = int(math.ceil(R)) + 1
        ss = 8
        t = (np.arange(-rr * ss, (rr + 1) * ss) + 0.5) / ss - 0.5
        yy, xx = np.meshgrid(t, t, indexing='ij')
        inside = (yy**2 + xx**2 <= R * R).astype(float)
        k = inside.reshape(2 * rr + 1, ss, 2 * rr + 1, ss).mean(axis=(1, 3))
        k /= k.sum()
        K = np.zeros((n_fine, n_fine))
        K[: 2 * rr + 1, : 2 * rr + 1] = k
        K = np.roll(K, (-rr, -rr), axis=(0, 1))
        H *= np.fft.fft2(K)
    return H


def render_planes(scene_fine, os_, H, a, b_g, rng):
    """blur the fine scene by H, integrate os_ x os_ (pixel aperture, 100 % fill), take the green planes of an RGGB
    mosaic (G1 at sensor (2i, 2j+1), G2 at (2i+1, 2j)) and add Poisson-Gaussian noise var = a m + b. R and B get the
    green values (only the greens are read). -> dict of planes (half px), DN above black"""
    img = np.real(np.fft.ifft2(np.fft.fft2(scene_fine) * H))
    n = img.shape[0] // os_
    sens = img[: n * os_, : n * os_].reshape(n, os_, n, os_).mean(axis=(1, 3))
    g1 = sens[0::2, 1::2]
    g2 = sens[1::2, 0::2]
    h = min(g1.shape[0], g2.shape[0]) - 1
    w = min(g1.shape[1], g2.shape[1]) - 1
    g1, g2 = g1[:h, :w], g2[:h, :w]
    g1 = g1 + np.sqrt(a * np.maximum(g1, 0) + b_g) * rng.standard_normal(g1.shape)
    g2 = g2 + np.sqrt(a * np.maximum(g2, 0) + b_g) * rng.standard_normal(g2.shape)
    return dict(R=g1.copy(), G1=g1, G2=g2, B=g2.copy())


R5M2_B = {100: 19.0, 400: 99.0, 1600: 153.0, 3200: 554.0, 6400: 1970.0, 12800: 7807.0}  # b_G DN^2 (KNOWLEDGE 4)


def r5m2_noise(iso):
    """R5 Mark II noise model for synthetic data: a = 2.63 ISO / 1000 (median of 159 frames), b from the Dark Strip"""
    return 2.63 * iso / 1000.0, R5M2_B[iso]


def synth_frame(D_map, iso, seed, n_sens=1024, os_=4, s_gauss=0.45, olpf_d=1.0, lo=200.0, hi=1400.0):
    """a synthetic frame. D_map: a float (uniform disc) or a function (y, x sensor px) -> D of the region (the scene is
    rendered once per distinct D and composed by the map). -> planes, a, b"""
    rng = np.random.default_rng(seed)
    nf = n_sens * os_
    scene = dead_leaves(nf, rng, lo, hi, 0.8 * os_, nf / 6, 9000)
    a, bg = r5m2_noise(iso)
    if callable(D_map):
        yy, xx = np.mgrid[0:nf, 0:nf] / os_
        Dm = D_map(yy, xx)
        out = np.zeros((nf, nf))
        for D in np.unique(Dm):
            out[Dm == D] = np.real(np.fft.ifft2(np.fft.fft2(scene) * psf_otf(nf, os_, D, s_gauss, olpf_d)))[Dm == D]
        H = np.ones((nf, nf), complex)
        planes = render_planes(out, os_, H, a, bg, rng)
    else:
        planes = render_planes(scene, os_, psf_otf(nf, os_, float(D_map), s_gauss, olpf_d), a, bg, rng)
    b = {nm: bg for nm in RE.NAMES}
    return planes, a, b


def self_test():
    print('Sharpest Region self test (dead leaves, R5 Mark II noise, OLPF 4-spot d 1 px, lens+Airy Gaussian 0.45 px)')
    t0 = time.time()
    # (A) uniform blur: the reading against the disc, and the quadrature check s^2 - s(D=0)^2 = (D / 4)^2
    print('\n(A) uniform disc D, region reading (held-out blocks) mean +- sd over seeds; D_hat = 4 sqrt(s^2 - s_ref^2)')
    for iso in (400, 3200, 12800):
        ref = None
        for D in (0.0, 1.5, 3.0, 4.5, 6.0, 9.0):
            ys, ses, yall = [], [], []
            for seed in range(4):
                P, a, b = synth_frame(D, iso, 100 + seed)
                EM = block_energies(P, a, b)
                r = pick_region(EM)
                if r and np.isfinite(r['y']):
                    ys.append(r['y'])
                    ses.append(r['se'])
                    yall.append(r['y_all'])
            ys = np.array(ys)
            s = 2 ** ys.mean() if len(ys) else math.nan
            if D == 0:
                ref = s
            dh = disc_px(s, ref) if ref else math.nan
            print(
                f'  ISO {iso:5d} D {D:4.1f}: s {s:5.3f} sensor px, sd(log2 s) {ys.std():.3f}, mean se {np.mean(ses):.3f}, '
                f'D_hat {dh:4.2f}, n {len(ys)}'
            )
    # (B) mixed frame: left half sharp, right half bokeh: the region must sit in the sharp half
    print('\n(B) left half D 1.0, right half D 8.0 (bokeh): region side and reading')
    for iso in (400, 3200, 12800):
        for seed in range(3):
            P, a, b = synth_frame(lambda y, x: np.where(x < 512, 1.0, 8.0), iso, 200 + seed)
            EM = block_energies(P, a, b)
            r = pick_region(EM)
            cols = sorted(tx for _, tx in r['tiles']) if r else []
            print(
                f'  ISO {iso:5d} seed {seed}: tiles {r["tiles"] if r else None}, held-out s {2 ** r["y"]:.3f}'
                if r
                else '  none'
            )
    # (C) winner's curse: uniform D 3 at ISO 12800, selection-block vs held-out reading
    print("\n(C) winner's curse, uniform D 3.0, ISO 12800: selection reading vs held-out reading (log2 s)")
    d = []
    for seed in range(8):
        P, a, b = synth_frame(3.0, 12800, 300 + seed)
        r = pick_region(block_energies(P, a, b))
        if r:
            d.append((r['y_sel'], r['y']))
    d = np.array(d)
    print(
        f'  selection mean {d[:, 0].mean():.3f}, held-out mean {d[:, 1].mean():.3f}, bias {np.mean(d[:, 0] - d[:, 1]):+.3f}'
    )
    # (D) flat + noise: no region
    print('\n(D) flat grey + noise: region found?')
    for iso in (400, 12800):
        rng = np.random.default_rng(5)
        a, bg = r5m2_noise(iso)
        g = lambda: 800 + np.sqrt(a * 800 + bg) * rng.standard_normal((511, 511))  # noqa: E731
        P = dict(G1=g(), G2=g())
        P['R'], P['B'] = P['G1'].copy(), P['G2'].copy()
        r = pick_region(block_energies(P, a, {nm: bg for nm in RE.NAMES}))
        print(f'  ISO {iso}: {"none" if r is None else r}')
    print(f'\nself test {time.time() - t0:.0f} s')


if __name__ == '__main__':
    self_test()
