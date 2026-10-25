"""PROTOTYPE, not runtime code. eagle 2026-10-26: Box Edges tile statistics. Which share of the box's tiles should set the reading:
today's 75th percentile, a higher quantile (q90), the owner's two-pass (120 + 240 px grids), a depth-of-field share quantile, or a
"sharpest in-focus cluster" found from the tile distribution itself. numpy only. Readable first, no speed tricks.

What Box Edges computes today (sharplib src/kernels_impl.inl 888-1475; replayed in numpy by notes/eagle/proto/2026-10-25-cc-boxedges.py,
equal to the library's rb_es_q75 to 0.000 log2):
  per px     v = |grad Y| / RG          steepness relative to the local range RG (max - min over 22 x 22 sensor px, on 2x2-binned grey)
  candidate  coherence HA >= 0.7 and RG >= 40 grey levels
  tile       160 px square (4 x 4 cells of 40 px); 16 grids (x and y offsets 0, 40, 80, 120 px); a partial tile is kept when it is longer
             than 80 px or spans the whole box; >= 400 candidates; value = median v over the top 10 % candidates by |grad Y| (>= 40 px)
  es_q75     75th percentile of ALL qualifying tile values of ALL 16 grids (overlapping tiles: one px is in up to 16 tiles)
  fa_tile75  es_q75 with the Airy width taken out (field/diffraction.py tile75: s_c = sqrt(s^2 - s_airy^2), floor 0.578 px)
  Units: v in 1/px (an isolated Gaussian step of sigma s reads ~ 1 / (sqrt(2 pi) s_eff)); everything here works in x = log2 v.

The question (owner, 2026-10-26): average of all tiles, or the sharpest 75-90 %? Tied to depth of field?
  - It is not an average: it is already the q75 of tile medians of the steepest 10 % px of each tile.
  - Depth of field. Thin lens, magnification m = f / (s - f) (f focal length, s focus distance, both from the file). The box of B px
    covers W_obj = B p / m of the subject plane (p pixel pitch). A point at depth offset dz from the focus plane has a defocus disc
    d = (f / N) m dz / (s (1 + m)) ... in the image; in sensor px with c = kappa p the total depth of field is
        DOF = 2 N kappa p (1 + m) / m^2                      (valid while DOF << s)
    so the ratio of DOF to the box's lateral object extent is
        R = DOF / W_obj = 2 N kappa (1 + m) / (m B)          (the pitch cancels: R needs only N, f, s and B)
    kappa is the extra defocus disc that keeps the frame inside the Sharp level: hypot(L, kappa) = L 2^e with L = hypot(D_PIX, airy)
    the system limit (equal-disc px) and e = log2(100/74): kappa = L sqrt(2^(2e) - 1) = 0.909 L.
    A subject whose depth extent across the box is Z = rho W_obj (rho = depth-to-width ratio of the content: unknown per frame; a
    face around an eye ~0.3-0.5, a bird's body ~1, a flat card 0 unless tilted) has an in-focus share of the box
        phi = min(1, R / rho)                                (for a depth ramp; a step in depth gives the same share in expectation)
    and the matching quantile is the median of the in-focus tiles: q = 1 - phi / 2 (phi = 1: q50; phi = 0.5: today's q75; phi = 0.2: q90).
  - What the file does NOT carry: rho. A single summed CR3 has no depth map (the dual-pixel halves are summed; only DPRAW keeps them).
    So a DOF quantile is a quantile set by an assumed rho, not by a measurement.

Synthetic tests (run this file):
  T1  tilted plane through focus: a random-edge scene on a plane whose depth ramps across the box; blur disc per column from the thin
      lens. For each statistic: the reading at the peak frame and 4 steps after it, against the flat-plane in-focus truth. Shows the
      kill mechanism: high quantiles keep reading "sharp" after the peak because a strip of the tilted plane is still in focus.
  T2  order-statistic bias: an all-in-focus flat plane at box sides 200 / 480 / 940 px and two noise levels. Fixed quantiles stay put,
      the best tile and the cluster rise with the tile count (box size) and with noise: a constant in px that does not scale.
"""

import importlib.util
import math
import os

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location('ccbe', os.path.join(_HERE, '2026-10-25-cc-boxedges.py'))
CCBE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CCBE)  # maps(): MG, HA (coherence), RG (local range) exactly as the library

COH, FLOOR = 0.7, 40.0  # library gates (sharplib src/internal.h 94-95)
D_PIX, AIRY_UM = 0.9, 0.958  # merged.py: in-focus floor (equal-disc px) and diffraction disc per f-number (um)
E_SHARP = math.log2(100 / 74)  # the Sharp band of S: e <= 0.434


# ------------------------------------------------------------------------------------------------ tile values at any tile size
def candidate_mask(m, shape):
    """full-res boolean map of edge candidates: half-grid coherence >= COH and local range >= FLOOR (the library's legacy gate)"""
    H, W = shape
    yy, xx = np.mgrid[0:H, 0:W]
    hy = np.minimum(yy // 2, m['HA'].shape[0] - 1)
    hx = np.minimum(xx // 2, m['HA'].shape[1] - 1)
    HA, RG = m['HA'][hy, hx], m['RG'][hy, hx]
    cand = (HA >= COH) & (RG >= FLOOR)
    cand[:, 0] = cand[:, -1] = False  # the library's central difference is 0 on the first and last column
    return cand, RG


def tile_grid(box, tile, n_off):
    """tiles (x0, y0, x1, y1) of n_off x n_off grids offset by tile / n_off (the library: tile 160, n_off 4 -> 16 grids). A partial tile
    is kept when it is longer than half a tile or spans the whole box (the library's spans())"""
    x0, y0, x1, y1 = box
    cell = tile // 4
    cpt = 4
    ncx, ncy = -(-(x1 - x0) // cell), -(-(y1 - y0) // cell)

    def spans(nc, extent, k):
        out, s = [], -k
        while s < nc:
            a, b = max(s, 0), min(s + cpt, nc)
            if b > a and ((min(b * cell, extent) - a * cell) * 2 > tile or (a == 0 and b == nc)):
                out.append((a, b))
            s += cpt
        return out

    ks = [i * cpt // n_off for i in range(n_off)]
    out = []
    for ky in ks:
        for kx in ks:
            for ay, by in spans(ncy, y1 - y0, ky):
                for ax, bx in spans(ncx, x1 - x0, kx):
                    out.append((x0 + ax * cell, y0 + ay * cell, min(x0 + bx * cell, x1), min(y0 + by * cell, y1)))
    return out


def tile_values(m, cand, RG, box, tile=160, n_off=4, min_cand=400, min_edge=40):
    """per tile: value = median of v = MG / RG over the steepest 10 % candidates (by MG), its log2, and the standard error of that
    log2 median (1.2533 sd / sqrt(n) for a median, converted with d log2 v = dv / (v ln 2); the selected px of one edge are correlated,
    so this is a lower bound). Returns a list of dicts (tiles that do not qualify are left out)."""
    out = []
    for tx0, ty0, tx1, ty1 in tile_grid(box, tile, n_off):
        ys, xs = np.nonzero(cand[ty0:ty1, tx0:tx1])
        c = len(ys)
        if c < min_cand:
            continue
        ys, xs = ys + ty0, xs + tx0
        key = m['MG'][ys, xs]
        k = int(0.9 * (c - 1))
        sel = np.argsort(key, kind='stable')[
            k:
        ]  # the top c - k px by gradient (ties resolved by order; the library by value)
        if len(sel) < min_edge:
            continue
        v = m['MG'][ys[sel], xs[sel]] / RG[ys[sel], xs[sel]]
        med = float(np.median(v))
        if med <= 0:
            continue
        se = 1.2533 * float(np.std(v)) / math.sqrt(len(v)) / (med * math.log(2))
        out.append(dict(x0=tx0, y0=ty0, x1=tx1, y1=ty1, v=med, x=math.log2(med), se=se, n=len(v)))
    return out


# ------------------------------------------------------------------------------------------------ the box statistics
def q_stat(tiles, q):
    """log2 of the q-quantile of the tile values (numpy linear interpolation, as the library's quantile_sorted); None without tiles"""
    if not tiles:
        return None
    return math.log2(float(np.quantile([t['v'] for t in tiles], q)))


def two_pass(tiles_120, tiles_240):
    """owner's two-pass Box Edges: the q75 of a 120 px grid and of a 240 px grid, combined by their median (= mean of two) in log2"""
    a, b = q_stat(tiles_120, 0.75), q_stat(tiles_240, 0.75)
    vals = [x for x in (a, b) if x is not None]
    return float(np.mean(vals)) if vals else None


def dof_ratio(N, f_mm, s_mm, box_px, pitch_um):
    """R = DOF / W_obj = 2 N kappa (1 + m) / (m B) with kappa = 0.909 hypot(D_PIX, airy) px (the defocus disc that keeps S >= 74).
    None when the thin lens has no magnification (s < 4 f) or an input is missing. The pitch enters only through airy."""
    if not (N and f_mm and s_mm and box_px and pitch_um) or s_mm < 4 * f_mm:
        return None
    m = f_mm / (s_mm - f_mm)
    L = math.hypot(D_PIX, AIRY_UM * N / pitch_um)
    kappa = L * math.sqrt(2 ** (2 * E_SHARP) - 1)
    return 2 * N * kappa * (1 + m) / (m * box_px)


def dof_quantile(tiles, R, rho=1.0):
    """the median of the in-focus share phi = min(1, R / rho) of the tiles: q = 1 - phi / 2, phi floored at one tile's share.
    rho (depth extent / lateral extent of the content) is an ASSUMPTION: the file does not carry it."""
    if not tiles or R is None:
        return None
    n = len(tiles)
    phi = max(min(1.0, R / rho), 1.0 / n)
    return q_stat(tiles, 1.0 - phi / 2.0)


def sharp_cluster(tiles, sigma_in, z=2.0, min_tiles=3):
    """'sharpest in-focus cluster' without geometry: sort tiles by x (log2 v) descending; start from the min_tiles best (so a single
    noise-lucky tile cannot set the reading); grow the cluster while the next tile is consistent with the cluster mean within
    z * sqrt(sigma_in^2 + se_cluster^2 + se_tile^2). sigma_in = the spread of tile x on in-focus flat content (to be calibrated on
    u_geo in-focus crops, never on the acceptance sets). Returns the inverse-variance mean x of the cluster and its size."""
    if len(tiles) < min_tiles:
        return (q_stat(tiles, 0.5), len(tiles)) if tiles else (None, 0)
    t = sorted(tiles, key=lambda d: -d['x'])
    clus = t[:min_tiles]
    for cand in t[min_tiles:]:
        w = np.array([1.0 / (sigma_in**2 + c['se'] ** 2) for c in clus])
        mu = float(np.sum(w * [c['x'] for c in clus]) / w.sum())
        se_mu = math.sqrt(1.0 / w.sum())
        if mu - cand['x'] <= z * math.sqrt(sigma_in**2 + se_mu**2 + cand['se'] ** 2):
            clus.append(cand)
        else:
            break
    w = np.array([1.0 / (sigma_in**2 + c['se'] ** 2) for c in clus])
    return float(np.sum(w * [c['x'] for c in clus]) / w.sum()), len(clus)


def all_stats(grey, box, meta=None, sigma_in=0.12, rho=1.0):
    """every statistic of one RAW Box grey (uint8) and box (x0, y0, x1, y1). meta: dict(N, f, s, pitch) for the DOF quantile."""
    Y = grey.astype(np.float64)
    m = CCBE.maps(Y)
    cand, RG = candidate_mask(m, Y.shape)
    t160 = tile_values(m, cand, RG, box, 160, 4, 400, 40)
    t120 = tile_values(m, cand, RG, box, 120, 4, 225, 23)  # count gates scaled with the tile area
    t240 = tile_values(m, cand, RG, box, 240, 4, 900, 90)
    t64 = tile_values(m, cand, RG, box, 64, 1, 160, 16)  # one grid: quasi-independent tiles
    B = min(box[2] - box[0], box[3] - box[1])
    R = dof_ratio(meta['N'], meta['f'], meta['s'], B, meta['pitch']) if meta else None
    clu, ncl = sharp_cluster(t64, sigma_in)
    return dict(
        n160=len(t160), n64=len(t64), R=R,
        q75_160=q_stat(t160, 0.75), q90_160=q_stat(t160, 0.90), max_160=q_stat(t160, 1.0), q50_160=q_stat(t160, 0.5),
        two_pass=two_pass(t120, t240), q75_64=q_stat(t64, 0.75), q90_64=q_stat(t64, 0.90),
        dof_160=dof_quantile(t160, R, rho), dof_64=dof_quantile(t64, R, rho), cluster_64=clu, n_cluster=ncl,
    )  # fmt: skip


# ------------------------------------------------------------------------------------------------ synthetic scenes
def edge_scene(size, rng, n_rect=140):
    """random overlapping rectangles: step edges of random orientation-free (axis) layout and contrast 40-120 grey on a 70 base"""
    img = np.full((size, size), 70.0)
    for _ in range(n_rect):
        w, h = rng.integers(8, 60, 2)
        x, y = rng.integers(0, size - 8, 2)
        img[y : y + h, x : x + w] += rng.uniform(-60, 60)
    return np.clip(img, 10, 240)


def gauss_blur(a, s):
    return a.copy() if s < 0.05 else CCBE.blur(a, s)


def spatial_blur(sharp, disc_of_col, sigma0=0.6, levels=None):
    """blur that varies by column: Gaussian sigma = hypot(sigma0, d / 4) (a disc of diameter d has LSF variance d^2 / 16), applied by
    picking, per column, the nearest of a ladder of pre-blurred images"""
    levels = levels if levels is not None else np.geomspace(0.6, 12.0, 28)
    stack = [gauss_blur(sharp, s) for s in levels]
    sig = np.hypot(sigma0, np.asarray(disc_of_col) / 4.0)
    idx = np.abs(np.log(sig)[:, None] - np.log(levels)[None, :]).argmin(1)
    out = np.empty_like(sharp)
    for j in range(sharp.shape[1]):
        out[:, j] = stack[idx[j]][:, j]
    return out


def add_noise(img, rng, a=0.08, b=2.0):
    """Poisson-Gaussian noise in grey levels: var = a * grey + b"""
    return np.clip(np.rint(img + rng.normal(0, 1, img.shape) * np.sqrt(a * img + b)), 0, 255).astype(np.uint8)


def _t1_tilted_plane():
    """depth ramp across the box: the defocus disc at column j for focus position k is |slope * (j - c_k)| (px), c_k = the in-focus column.
    Steps move the in-focus column by `step` px; the box is 480 px; the plane's tilt makes the in-focus strip ~ 2 * kappa / slope wide."""
    rng = np.random.default_rng(3)
    size, pad = 560, 40
    box = (pad, pad, size - pad, size - pad)
    sharp = edge_scene(size, rng)
    cols = np.arange(size)
    print(
        'T1 tilted plane, 480 px box, slope 0.03 px disc per px (in-focus strip at kappa 0.82: ~55 px = 11 % of the box)'
    )
    print(
        '   frame offset  q50_160 q75_160 q90_160 max_160 two_pass q75_64 q90_64 cluster_64   (log2 steepness; higher = sharper)'
    )
    flat = add_noise(spatial_blur(sharp, np.zeros(size)), rng)
    rf = all_stats(flat, box)
    keys = ('q50_160', 'q75_160', 'q90_160', 'max_160', 'two_pass', 'q75_64', 'q90_64', 'cluster_64')
    print('   flat in focus ' + ' '.join(f'{rf[k]:7.3f}' for k in keys))
    for off in (
        0,
        2,
        4,
        6,
    ):  # in-focus column moves from the box centre by off * 60 px; the box keeps a sharp strip until it leaves
        c = size / 2 + off * 60
        disc = 0.03 * np.abs(cols - c) + 0.0
        r = all_stats(add_noise(spatial_blur(sharp, disc), rng), box)
        print(f'   tilted +{off} step ' + ' '.join(f'{r[k]:7.3f}' for k in keys))
    print('   flat 4 steps defocused (disc 7.2 px everywhere):')
    r = all_stats(add_noise(spatial_blur(sharp, np.full(size, 7.2)), rng), box)
    print('                 ' + ' '.join(f'{r[k]:7.3f}' for k in keys))


def _t2_order_bias():
    rng = np.random.default_rng(5)
    print(
        '\nT2 all-in-focus flat plane: drift of each statistic with box side and noise (log2, relative to q75_160 of the same image)'
    )
    print('   side  noise  n160  n64   q90_160  max_160  q75_64  q90_64  cluster_64')
    for side in (200, 480, 940):
        for a, b in ((0.08, 2.0), (1.5, 30.0)):
            pad = 40
            size = side + 2 * pad
            sharp = edge_scene(size, rng, n_rect=int(140 * (size / 560) ** 2))
            img = add_noise(spatial_blur(sharp, np.zeros(size)), rng, a, b)
            r = all_stats(img, (pad, pad, size - pad, size - pad))
            base = r['q75_160']
            if base is None:
                print(f'   {side:4d}  {a:4.2f}  no tiles')
                continue
            print(f"   {side:4d}  {a:4.2f}  {r['n160']:4d} {r['n64']:4d}   " + '  '.join(
                f'{(r[k] - base):+7.3f}' if r[k] is not None else '   none' for k in ('q90_160', 'max_160', 'q75_64', 'q90_64', 'cluster_64')))  # fmt: skip


def _t3_dof_ratio():
    print('\nT3 DOF / box-width ratio R for the project\'s set-ups (R5 Mark II, 4.39 um; kappa from the Sharp band)')
    for name, N, f, s, B in (
        ('stage eye box, 200 mm f/2.8 at 10.5 m, 206 px', 2.8, 200, 10500, 206),
        ('close eye box, 111 mm f/2.8 at 4.1 m, 312 px', 2.8, 111, 4100, 312),
        ('stack card, 280 mm f/4 at 1.26 m, 940 px', 4.0, 280, 1260, 940),
        ('u_geo stack, 400 mm f/5.6 at 20 m, 480 px', 5.6, 400, 20000, 480),
        ('bird, 700 mm f/10 at 18 m, 820 px', 10.0, 700, 18000, 820),
        ('wide portrait, 85 mm f/1.4 at 2 m, 400 px', 1.4, 85, 2000, 400),
    ):
        R = dof_ratio(N, f, s, B, 4.39)
        print(
            f'   {name:48s} R {R:6.2f}  -> in-focus share at rho 0.5: {min(1, R / 0.5):4.2f}, rho 1: {min(1, R):4.2f}'
        )


if __name__ == '__main__':
    _t3_dof_ratio()
    _t1_tilted_plane()
    _t2_order_bias()
