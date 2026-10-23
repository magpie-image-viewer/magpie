# PROTOTYPE, not runtime code (eagle, 2026-10-24).
"""Edge Rose *(proposed)*: one-shot motion-smear reading from the steepest edges of each orientation.

Why the steepest edges
----------------------
Any PSF bounds how steep an edge can be: an edge whose normal makes angle phi with the smear direction u has a width of
at least the PSF's projection onto that normal, sqrt(s^2 + (L^2/12) cos^2(phi - u)) for an isotropic blur s plus a
uniform smear of length L. The scene can only make edges wider (soft shading, out-of-focus parts), never narrower. So
the STEEPEST edges of each orientation read the PSF, while mean or energy-weighted widths read the content (feather
barbs fine in one direction, soft shading in another): that is why the per-orientation RAW Edge Width (energy-weighted
over the whole band, 2026-10-24-directional-edge-width.py) reads content and failed on real frames (AUC 0.51-0.60),
while the shipped box_mb (median steepness of the top-10 % gradients per direction) reads motion (AUC 0.79-0.89).
The residual ambiguity is fundamental for one frame: an orientation with no sharp edge in the scene looks like smear.
The content control is therefore: every orientation must hold enough strong-edge candidates, and the orthogonal pair
(widest direction and its perpendicular) must both be measured, else the state is 'undecidable'.

Reading (units: px of the grey image the reading runs on; full resolution, 1 px = 1 sensor px)
  1 grey g of the target region: the RAW Scoring Tone grey (rawcrop.tone_m of the camera-matrix luma, full decode),
    the same grey the RAW Box features are read on; no JPEG;
  2 gradient (central differences) and local range r over K_RANGE px (sharp.py), the steepness ratio es = |grad| / r,
    which for a step of any contrast blurred to width w is about 1/w;
  3 candidates: in the box, r >= floor, floor = max(FLOOR_GREY, K_NOISE * sigma_g), and |grad| >= K_GRAD sigma_g/sqrt 2
    (a real edge of that orientation, not noise next to an edge of another orientation); |grad| noise-debiased
    (|grad|^2 - sigma_g^2); sigma_g the grey's own noise
    (robust MAD of the 4-neighbour Laplacian over the box; the runtime would take it from the frame's noise line through
    the tone curve slope);
  4 four orientation bins of the gradient angle (0, 45, 90, 135 deg; 0 = gradient along x); in EACH bin (not
    globally: a global top share starves the smeared bin) the top TOP share by |grad|, at least N_MIN of them; the
    bin's steepness is the median es of those;
  5 the widest direction k_max = argmin es (the smear direction), its orthogonal bin k_perp = k_max + 2;
    A = log2(es[k_perp] / es[k_max]) in octaves of edge width; block bootstrap (16 px blocks, B draws, the argmin redone
    in each draw) gives se(A) and the bias of the max-min selection;
  6 states: 'none' (no bin measured), 'undecidable' (k_max or k_perp unmeasured, or fewer than 3 bins),
    'detected' when A_db = A - bias >= DELTA and A_db / se >= Z_STAR, 'not' when A_db + Z_NOT se < DELTA, else
    'undecidable'. DELTA = log2(100/74) = 0.434 octave: the width step that takes a frame out of the Sharp band of S.
    Smear length: L = sqrt(12 (w_max^2 - w_perp^2)) with w = 1/es (px, a box-width scale: an estimate, not calibrated).
No px threshold: A is a ratio of widths, so it scales with the body and the lens. K_RANGE (21 px) sets the longest
smear the ratio can show before it saturates (a smear over ~K_RANGE px reads as ~1/K_RANGE): kept from sharp.py.
"""

import math
import sys

import numpy as np

K_RANGE = 21  # px, local-range window (sharp.py)
FLOOR_GREY = 25.0  # grey levels: the lowest contrast floor of sharp.py (FLOORS[0]); the noise floor usually dominates
K_NOISE = 8.0  # local range must exceed this many noise sd (a 4-sd swing either way)
K_GRAD = 4.0  # a candidate's gradient must exceed this many noise sd of one gradient component (Rayleigh tail e^-8)
TOP = 0.10  # share of the strongest gradients kept per bin
N_MIN = 30  # kept edge px per bin for the bin to count as measured
BLOCK = 16  # px, bootstrap block
B_DRAWS = 200
DELTA = math.log2(100.0 / 74.0)
Z_STAR = 3.0
Z_NOT = 2.0


def local_range(g, k=K_RANGE):
    """max - min over a k x k window (edges clamped), by running max/min along each axis (readable, not fast)"""
    r = k // 2

    def run(a, axis, fn):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r, r)
        p = np.pad(a, pad, mode='edge')
        out = p.take(range(0, a.shape[axis]), axis=axis)
        for d in range(1, 2 * r + 1):
            out = fn(out, p.take(range(d, d + a.shape[axis]), axis=axis))
        return out

    mx = run(run(g, 0, np.maximum), 1, np.maximum)
    mn = run(run(g, 0, np.minimum), 1, np.minimum)
    return mx - mn


def noise_sd(g, box):
    """robust noise sd of g inside box: MAD of the 4-neighbour Laplacian, divided by its noise gain sqrt(20)
    (a 4 g - sum of 4 neighbours of white noise has variance 16 + 4 = 20 sigma^2)"""
    x0, y0, x1, y1 = box
    a = g[y0:y1, x0:x1]
    lap = 4 * a[1:-1, 1:-1] - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:]
    return 1.4826 * float(np.median(np.abs(lap - np.median(lap)))) / math.sqrt(20.0)


def candidates(g, box):
    """per candidate pixel in the box: es, |grad|, bin (0..3), block id; and the floor used"""
    g = np.asarray(g, float)
    gx = np.zeros_like(g)
    gy = np.zeros_like(g)
    gx[:, 1:-1] = 0.5 * (g[:, 2:] - g[:, :-2])
    gy[1:-1, :] = 0.5 * (g[2:, :] - g[:-2, :])
    r = local_range(g)
    x0, y0, x1, y1 = box
    sig = noise_sd(g, box)
    floor = max(FLOOR_GREY, K_NOISE * sig)
    sl = (slice(y0, y1), slice(x0, x1))
    gxs, gys, rs = gx[sl], gy[sl], r[sl]
    mag_all = np.hypot(gxs, gys)
    # a candidate is a significant gradient (|grad| >= K_GRAD noise sd of one gradient component, sigma/sqrt(2) for a
    # central difference) inside a contrast above the floor; the steepness is noise-debiased: E|grad_noise|^2 = sigma^2
    ok = (rs >= floor) & (mag_all >= K_GRAD * sig / math.sqrt(2.0))
    mag = np.sqrt(np.maximum(mag_all[ok] ** 2 - sig**2, 0.0))
    es = mag / rs[ok]
    ang = np.degrees(np.arctan2(gys[ok], gxs[ok])) % 180.0
    bins = ((ang + 22.5) // 45).astype(int) % 4
    yy, xx = np.mgrid[0 : y1 - y0, 0 : x1 - x0]
    nbx = (x1 - x0 + BLOCK - 1) // BLOCK
    blk = ((yy // BLOCK) * nbx + (xx // BLOCK))[ok]
    return es, mag, bins, blk, floor, sig


def bin_steepness(es, mag, bins):
    """median es of the top TOP share by |grad| in each bin; NaN where fewer than N_MIN kept px"""
    out = np.full(4, np.nan)
    n = np.zeros(4, int)
    for k in range(4):
        sel = bins == k
        m = mag[sel]
        if m.size == 0:
            continue
        keep = max(int(round(TOP * m.size)), 1)
        if keep < N_MIN:
            n[k] = keep
            continue
        idx = np.argpartition(m, m.size - keep)[m.size - keep :]
        out[k] = float(np.median(es[sel][idx]))
        n[k] = keep
    return out, n


def anisotropy(st):
    """(A, k_max, k_perp) from per-bin steepness, or (nan, -1, -1) when the widest bin or its orthogonal is unmeasured"""
    if np.isfinite(st).sum() < 2:
        return math.nan, -1, -1
    k = int(np.nanargmin(st))
    kp = (k + 2) % 4
    if not np.isfinite(st[kp]):
        return math.nan, k, kp
    return math.log2(st[kp] / st[k]), k, kp


def edge_rose(g, box, rng=None):
    """the reading on grey image g and box (x0, y0, x1, y1) in g's px -> dict"""
    rng = rng or np.random.default_rng(0)
    es, mag, bins, blk, floor, sig = candidates(g, box)
    st, n = bin_steepness(es, mag, bins)
    A, k, kp = anisotropy(st)
    out = dict(state='none', A=A, A_db=math.nan, se=math.nan, z=math.nan, dir=math.nan, L=math.nan,
               es=[float(v) for v in st], n=[int(v) for v in n], floor=floor, sigma=sig, n_bins=int(np.isfinite(st).sum()))  # fmt: skip
    if out['n_bins'] == 0:
        return out
    if not math.isfinite(A) or out['n_bins'] < 3:  # one orientation, or the widest bin's orthogonal unmeasured
        out['state'] = 'undecidable'
        return out
    # block bootstrap: resample 16 px blocks with replacement, redo the bin medians and the argmin
    ub = np.unique(blk)
    pos = {b: np.flatnonzero(blk == b) for b in ub}
    As = []
    for _ in range(B_DRAWS):
        pick = rng.choice(ub, ub.size)
        idx = np.concatenate([pos[b] for b in pick])
        s2, _ = bin_steepness(es[idx], mag[idx], bins[idx])
        a2, _, _ = anisotropy(s2)
        if math.isfinite(a2):
            As.append(a2)
    As = np.array(As)
    se = float(As.std()) if As.size > 10 else math.inf
    bias = float(As.mean() - A) if As.size > 10 else 0.0  # bootstrap estimate of the max-min selection bias
    A_db = A - max(bias, 0.0)
    z = A_db / max(se, 1e-9)
    if A_db >= DELTA and z >= Z_STAR:
        state = 'detected'
    elif A_db + Z_NOT * se < DELTA:
        state = 'not'
    else:
        state = 'undecidable'
    w_max, w_perp = 1.0 / st[k], 1.0 / st[kp]
    out.update(state=state, A_db=A_db, se=se, z=z, dir=45.0 * k, L=math.sqrt(max(12 * (w_max**2 - w_perp**2), 0.0)))
    return out


# ---------------------------------------------------------------------------------------------------------------
# Synthetic self-test on a grey image: random ellipses, Gaussian blur s plus a box smear L along u, Gaussian noise.
# ---------------------------------------------------------------------------------------------------------------


def synth(n, s, L, u_deg, noise, rng, kind='blobs'):
    sup = 4
    N = n * sup
    yy, xx = np.mgrid[0:N, 0:N].astype(float)
    img = np.full((N, N), 120.0)
    if kind == 'blobs':
        for _ in range(30):
            cy, cx = rng.uniform(0, N, 2)
            ay, ax = rng.uniform(8, 60, 2) * sup
            th = rng.uniform(0, math.pi)
            dy, dx = yy - cy, xx - cx
            r1 = (dx * math.cos(th) + dy * math.sin(th)) / ax
            r2 = (-dx * math.sin(th) + dy * math.cos(th)) / ay
            img[r1**2 + r2**2 <= 1] = 120 + rng.uniform(-80, 80)
    else:  # near-horizontal bars: one orientation of edges
        for _ in range(14):
            th = rng.uniform(-10, 10) * math.pi / 180
            c0 = rng.uniform(0, N)
            w = rng.uniform(2, 30) * sup
            d = -(xx - N / 2) * math.sin(th) + (yy - c0) * math.cos(th)
            img[np.abs(d) <= w / 2] = 120 + rng.uniform(-80, 80)
    f = np.fft.fftfreq(N)
    fy, fx = np.meshgrid(f, f, indexing='ij')
    u = math.radians(u_deg)
    otf = np.exp(-2 * math.pi**2 * (s * sup) ** 2 * (fx**2 + fy**2)) * np.sinc(
        L * sup * (fx * math.cos(u) + fy * math.sin(u))
    )
    img = np.real(np.fft.ifft2(np.fft.fft2(img) * otf)).reshape(n, sup, n, sup).mean(axis=(1, 3))
    return img + noise * rng.standard_normal(img.shape)


def self_test():
    print('DELTA', round(DELTA, 3))
    for kind, s, L, noise in [('blobs', 1.0, 0, 2), ('blobs', 1.0, 3, 2), ('blobs', 1.0, 6, 2), ('blobs', 1.0, 12, 2),
                              ('blobs', 3.0, 0, 2), ('blobs', 6.0, 0, 2), ('blobs', 1.0, 0, 8), ('blobs', 1.0, 6, 8),
                              ('blobs', 1.0, 12, 8), ('bars', 1.0, 0, 2), ('bars', 1.0, 8, 2)]:  # fmt: skip
        res = []
        for seed in range(4):
            rng = np.random.default_rng(500 + seed)
            g = synth(300, s, L, 30.0, noise, rng, kind)
            res.append(edge_rose(g, (30, 30, 270, 270), rng))
        print(
            f'{kind:5s} s {s:3.1f} L {L:2d} noise {noise}: {[r["state"][:3] for r in res]} A_db {np.round([r["A_db"] for r in res], 2)}'
            f' z {np.round([r["z"] for r in res], 1)} dir {[r["dir"] for r in res]} L {np.round([r["L"] for r in res], 1)} bins {[r["n_bins"] for r in res]}'
        )


if __name__ == '__main__' and len(sys.argv) == 1:
    self_test()


# ---------------------------------------------------------------------------------------------------------------
# Co-located form (variant L): the content control moved inside the statistic. A smear widens every edge of the
# smeared orientation everywhere on the subject; a scene that is soft in one orientation (shading on a curved surface,
# a lamp with sharp horizontal rims and soft vertical shading, a twig) is soft there only in some regions. So the
# orthogonal pairs are compared only inside blocks that hold strong edges of BOTH orientations of the pair, and the
# block log ratios are pooled by their median. Per block and bin the steepness is the P_STEEP quantile of es (the
# steepest edges present: the PSF bounds them, the scene can only widen them).
# ---------------------------------------------------------------------------------------------------------------

LBLOCK = 48  # px, co-location block
NB_MIN = 8  # candidates per bin in a block
P_STEEP = 90  # percentile of es per block and bin
MIN_PAIR_BLOCKS = 4  # blocks with both orientations of a pair, for the pair to count


def block_pairs(es, bins, lblk):
    """per pair (0-90, 45-135): array of block log2 ratios es[k]/es[k+2] over the blocks that hold both orientations"""
    out = {0: [], 1: []}
    for b in np.unique(lblk):
        sel = lblk == b
        e, k = es[sel], bins[sel]
        q = np.full(4, np.nan)
        for j in range(4):
            v = e[k == j]
            if v.size >= NB_MIN:
                q[j] = np.percentile(v, P_STEEP)
        for p in (0, 1):
            if np.isfinite(q[p]) and np.isfinite(q[p + 2]):
                out[p].append(math.log2(q[p] / q[p + 2]))
    return {p: np.array(v) for p, v in out.items()}


def pooled(D):
    """(A, dir_deg, n_pairs) from the per-pair block medians: A = hypot of the pair medians (log2 width ratio of the
    widest to the orthogonal direction for a smear along a bin centre); dir from the sign and size of the two medians"""
    med = [float(np.median(D[p])) if D[p].size >= MIN_PAIR_BLOCKS else math.nan for p in (0, 1)]
    ok = [m for m in med if math.isfinite(m)]
    if not ok:
        return math.nan, math.nan, 0
    a = math.hypot(*ok)
    m0 = med[0] if math.isfinite(med[0]) else 0.0
    m1 = med[1] if math.isfinite(med[1]) else 0.0
    # es[k] < es[k+2] (negative log ratio) means bin k is the wider one; the ellipse angle of the widening
    u = math.degrees(0.5 * math.atan2(-m1, -m0)) % 180.0
    return a, u, len(ok)


def edge_rose_local(g, box, rng=None):
    rng = rng or np.random.default_rng(0)
    g = np.asarray(g, float)
    x0, y0, x1, y1 = box
    es, mag, bins, _blk, floor, sig = candidates(g, box)
    # block ids on the co-location grid (recomputed: candidates() returns its own 16 px ids)
    gx = np.zeros_like(g)
    gy = np.zeros_like(g)
    gx[:, 1:-1] = 0.5 * (g[:, 2:] - g[:, :-2])
    gy[1:-1, :] = 0.5 * (g[2:, :] - g[:-2, :])
    r = local_range(g)
    sl = (slice(y0, y1), slice(x0, x1))
    ok = (r[sl] >= floor) & (np.hypot(gx[sl], gy[sl]) >= K_GRAD * sig / math.sqrt(2.0))
    yy, xx = np.mgrid[0 : y1 - y0, 0 : x1 - x0]
    nbx = (x1 - x0 + LBLOCK - 1) // LBLOCK
    lblk = ((yy // LBLOCK) * nbx + (xx // LBLOCK))[ok]
    D = block_pairs(es, bins, lblk)
    A, u, npairs = pooled(D)
    out = dict(state='none', A=A, A_db=math.nan, se=math.nan, z=math.nan, dir=u, n_blocks=[int(D[0].size), int(D[1].size)],
               n_pairs=npairs, floor=floor, sigma=sig)  # fmt: skip
    if npairs == 0:
        out['state'] = 'undecidable' if es.size else 'none'
        return out
    # bootstrap over blocks of each pair
    As = []
    for _ in range(B_DRAWS):
        Db = {p: (D[p][rng.integers(0, D[p].size, D[p].size)] if D[p].size else D[p]) for p in (0, 1)}
        a, _, _ = pooled(Db)
        if math.isfinite(a):
            As.append(a)
    As = np.array(As)
    se = float(As.std()) if As.size > 10 else math.inf
    bias = float(As.mean() - A) if As.size > 10 else 0.0
    A_db = A - max(bias, 0.0)
    z = A_db / max(se, 1e-9)
    if A_db >= DELTA and z >= Z_STAR:
        state = 'detected'
    elif npairs == 2 and A_db + Z_NOT * se < DELTA:
        state = 'not'
    else:
        state = 'undecidable'
    out.update(state=state, A_db=A_db, se=se, z=z)
    return out


def self_test_local():
    for kind, s, L, noise in [('blobs', 1.0, 0, 2), ('blobs', 1.0, 3, 2), ('blobs', 1.0, 6, 2), ('blobs', 1.0, 12, 2),
                              ('blobs', 3.0, 0, 2), ('blobs', 6.0, 0, 2), ('blobs', 1.0, 6, 8), ('bars', 1.0, 0, 2)]:  # fmt: skip
        res = []
        for seed in range(4):
            rng = np.random.default_rng(500 + seed)
            gimg = synth(300, s, L, 30.0, noise, rng, kind)
            res.append(edge_rose_local(gimg, (30, 30, 270, 270), rng))
        print(
            f'LOCAL {kind:5s} s {s:3.1f} L {L:2d} noise {noise}: {[r["state"][:3] for r in res]} A_db {np.round([r["A_db"] for r in res], 2)}'
            f' z {np.round([r["z"] for r in res], 1)} dir {np.round([r["dir"] for r in res], 0)} blocks {[r["n_blocks"] for r in res]}'
        )


if __name__ == '__main__' and len(sys.argv) > 1 and sys.argv[1] == 'local':
    self_test_local()
