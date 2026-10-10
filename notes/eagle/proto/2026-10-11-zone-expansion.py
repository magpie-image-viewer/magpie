# PROTOTYPE, not runtime code.
"""Zone Expansion (proposed): when the AF box holds no measurable edge, move the measured window to the nearest
window that holds an edge of the same subject, and read the edge width there.

Design note: notes/eagle/2026-10-11-af-zone-expansion-design.md.

What this file shows, on synthetic two-plane (G1, G2) mosaics with Poisson-Gaussian noise:

  1. reach_px: the search radius from camera values only (focal length, f-number, focus distance, pixel pitch) and
     the AF box size. Printed for the two project cases: RF50 f/1.4 at 1.65 m (faces) and 500 mm f/7.1 at 20 m (birds).
  2. coarse-scale qualification: a window qualifies when its confirmed edge core (both planes over a z threshold at
     the coarse scale SC = 3 half px, directions agreeing, opposed-direction count as the empirical false-alarm null)
     is large enough. At SC the gradient peak of a step barely depends on its blur, so the choice of window does not
     favour sharp edges (printed check).
  3. three pick rules on the same frame:
       A  "nearest any"     : the nearest qualifying window, no subject gate (pure distance);
       B  "nearest subject" : the nearest qualifying window whose core lies on the subject mask (the proposal);
       S  "sharpest reach"  : the qualifying window with the smallest measured width within the reach (what a
                              sharpest-zone picker such as Anchor Zone or Subject Tiles does);
       Gc / Gi "grown zone" : the design's form (Zone Reach): the AF box plus a disc around its centre, grown in
                              0.25 box-side steps up to the reach, on the subject with its contour (Gc) or on the
                              subject interior only (Gi, mask eroded by its boundary uncertainty); the growth stops on
                              the coarse core count, the reading is taken once on everything inside.
     and three scenes:
       focus      : subject in focus (lid / brow stripe s 0.8 sensor px), background twig out of focus (s 3.0);
       backfocus  : the camera focused on the twig behind the subject: subject soft (s 2.5), twig sharp (s 0.8);
       nosubjedge : the subject has no edge within the reach (flat face against a wall of the same brightness), a
                    sharp twig behind it is within the reach.
     Expected: B reads the subject's blur in focus and backfocus and abstains on nosubjedge; A and S take the twig
     when it is near or sharp, which is the round-7 bird failure (a sharp twig around a soft bird).
  4. the width reading: the three-scale G1 x G2 cross-gradient energy ratio of RAW Edge Width (field/rawedge.py),
     re-implemented compactly with its own noise-free step table, so the file is self-contained.

Assumptions (stated, not measured):
  - G1 and G2 are rendered at the same positions (the runtime uses the true half-pixel offsets of the mosaic; the
    noise independence between the planes, which is what matters here, is kept).
  - Structures are axis-aligned blurred rectangles (Gaussian PSF), so the scene is exact and separable.
  - The subject mask is the oracle (the true subject rectangle). The runtime mask is the detector's instance mask
    (Nearest Subject) or a colour-continuity region; its errors are a risk listed in the design note.

Units: half px (one Bayer-plane sample = 2 sensor px) for all image geometry; widths are reported in sensor px
(s_sensor = 2 s_half). Signal in DN above black. Noise var = a m + b (a the shot slope, DN^2 per DN; b read variance).

Run: .venv/bin/python -I notes/eagle/proto/2026-10-11-zone-expansion.py   (a few minutes)

Depth reach in closed form (derived; pitch cancels): r_depth = 4 N fd sigma_tol / (slope f) sensor px, the
small-defocus limit of reach_px (277 px for RF50 f/1.4 at 1.65 m against 275 from the exact form).
"""

import math

import numpy as np

# ----------------------------------------------------------------------------------------------------------------------
# 1. Reach from camera values
# ----------------------------------------------------------------------------------------------------------------------


def depth_tolerance_mm(sigma_tol_px, focal_mm, f_number, fd_mm, pitch_um):
    """Depth offset |delta| (mm, in front of the focus plane, the shorter side) at which the defocus blur reaches a
    Gaussian-equivalent sigma of sigma_tol_px sensor px.

    Thin lens focused at fd (object distance from the lens, mm). An object at fd - delta images with a blur disc of
    diameter b = K * delta / (fd - delta) on the sensor, K = f^2 / (N (fd - f)) (mm). The Gaussian-equivalent sigma of
    a uniform disc is about b / 4 (KNOWLEDGE section 7). Solve b / 4 = sigma_tol * pitch for delta."""
    pitch_mm = pitch_um * 1e-3
    K = focal_mm**2 / (f_number * (fd_mm - focal_mm))
    b_tol = 4.0 * sigma_tol_px * pitch_mm
    return b_tol * fd_mm / (K + b_tol)


def object_px_mm(focal_mm, fd_mm, pitch_um):
    """Size on the object (mm) of one sensor px at the focus distance: pitch / magnification, m = f / (fd - f)"""
    return pitch_um * 1e-3 * (fd_mm - focal_mm) / focal_mm


def reach_px(box_side_px, focal_mm, f_number, fd_mm, pitch_um, sigma_tol_px=0.5, slope_inv=3.0, cap_boxes=1.5):
    """Search radius (sensor px) for the window centre, measured from the AF box centre.

    Two limits, the smaller wins:
      - a box limit: cap_boxes AF-box sides (the user's "an edge very close to the AF zone");
      - a depth limit: a surface that tilts away from the camera with slope dz/dx <= 1 / slope_inv stays within the
        depth tolerance over a lateral distance slope_inv * delta_tol (object mm), converted to sensor px.
    slope_inv 3 (surfaces within about 18 degrees of frontal around the AF point) is an assumption to sweep in the
    spike, not a measured value. When the focus distance is unknown (fd_mm NaN) only the box limit applies."""
    box_limit = cap_boxes * box_side_px
    if not (fd_mm and math.isfinite(fd_mm)) or fd_mm <= focal_mm:
        return box_limit, float('nan')
    d_tol = depth_tolerance_mm(sigma_tol_px, focal_mm, f_number, fd_mm, pitch_um)
    depth_limit = slope_inv * d_tol / object_px_mm(focal_mm, fd_mm, pitch_um)
    return min(box_limit, depth_limit), d_tol


# ----------------------------------------------------------------------------------------------------------------------
# 2. Synthetic scene: blurred rectangles on two noisy green planes
# ----------------------------------------------------------------------------------------------------------------------

_erf = np.vectorize(math.erf)


def blurred_box_1d(n, lo, hi, s):
    """Gaussian-blurred indicator of [lo, hi) sampled at pixel centres 0.5 .. n - 0.5 (half px); s = blur sigma, half px"""
    x = np.arange(n) + 0.5
    c = 1.0 / (math.sqrt(2.0) * s)
    return 0.5 * (_erf((hi - x) * c) - _erf((lo - x) * c))


def blurred_rect(shape, r0, r1, c0, c1, s):
    """Gaussian-blurred indicator of a rectangle (rows r0..r1, cols c0..c1); separable, exact for a Gaussian PSF"""
    return np.outer(blurred_box_1d(shape[0], r0, r1, s), blurred_box_1d(shape[1], c0, c1, s))


SHAPE = (512, 512)  # half px
BOX_CENTRE = (300.0, 256.0)  # (row, col), half px
BOX_SIDE = 136  # half px (272 sensor px, a typical Eye-AF box of the 2026-10-10 card)


def scene(kind, s_subject_sensor, s_twig_sensor):
    """noise-free plane (DN above black) and the subject mask (bool) for one scene kind.

    Layout (half px): the subject covers rows 200..512 (its top contour is 100 half px above the box centre); a
    twig (rows 172..186) runs behind the subject, visible just above its contour, 114-128 half px above the box
    centre (14 half px thick: a branch whose two sides act as steps at the three scales); a dark band on the subject
    (a lid crease or brow, rows 420..470, cols 190..330) has its top edge 120 half px below the box centre (the bottom
    edge is out of reach). So the nearest windows above the box hold the subject's contour and the twig together, and
    the band's top edge is about as far below. The AF box (rows 232..368, cols 188..324) holds only smooth shading: no edge."""
    s_sub, s_tw = s_subject_sensor / 2.0, s_twig_sensor / 2.0
    background, subject_level = 500.0, 900.0
    if kind == 'nosubjedge':
        subject_level = background  # the subject's contour has no contrast (same brightness as the wall)
    alpha = blurred_rect(SHAPE, 200, 10_000, -10_000, 10_000, s_sub)  # subject coverage, blurred like the subject
    img = background + (subject_level - background) * alpha
    rows = np.arange(SHAPE[0])[:, None] + 0.5
    img = img + 60.0 * np.exp(-(((rows - 300.0) / 150.0) ** 2)) * alpha  # smooth skin shading, no edge
    if kind != 'nosubjedge':
        img = img - 380.0 * blurred_rect(SHAPE, 420, 470, 190, 330, s_sub)  # dark band (lid crease) on the subject
    twig = blurred_rect(SHAPE, 172, 186, -10_000, 10_000, s_tw)
    img = img - 350.0 * twig * (1.0 - alpha)  # the twig is behind the subject: hidden where the subject covers it
    mask = np.zeros(SHAPE, bool)
    mask[200:, :] = True
    return img, mask


def noisy_planes(clean, iso, rng, a_per_kiso=2.633, b_read=None):
    """two independent Poisson-Gaussian realisations (G1, G2) of the same plane. a = a_per_kiso * ISO / 1000 (R5 Mark II
    median, KNOWLEDGE section 4); b from the R5 Mark II Dark Strip values of KNOWLEDGE 4 when not given"""
    a = a_per_kiso * iso / 1000.0
    if b_read is None:
        b_read = {1600: 153.0, 3200: 554.0, 6400: 1970.0, 12800: 7807.0}[iso]
    planes = []
    for _ in range(2):
        electrons = rng.poisson(np.maximum(clean, 0.0) / a)
        planes.append(electrons * a + rng.normal(0.0, math.sqrt(b_read), clean.shape))
    return planes[0], planes[1], a, b_read


# ----------------------------------------------------------------------------------------------------------------------
# 3. Filters: separable Gaussian and Gaussian-derivative correlation (as field/rawedge.py, without the plane offsets)
# ----------------------------------------------------------------------------------------------------------------------


def kernels(sigma):
    """1-D Gaussian g (sum 1) and derivative d (unit response to a unit ramp), taps -r..r"""
    r = int(math.ceil(4 * sigma)) + 1
    x = np.arange(-r, r + 1, dtype=float)
    g = np.exp(-0.5 * (x / sigma) ** 2)
    g /= g.sum()
    d = -x * g
    d /= -np.sum(x * d)
    return g, d


def correlate_rows(P, k):
    """out[:, j] = sum_t k[t] P[:, j + t - r], reflect padding (one tap at a time: slow, plain)"""
    r = len(k) // 2
    Pp = np.pad(P, ((0, 0), (r, r)), mode='reflect')
    out = np.zeros_like(P, dtype=float)
    for t in range(len(k)):
        out += k[t] * Pp[:, t : t + P.shape[1]]
    return out


def separable(P, k_rows, k_cols):
    """apply k_cols along each row (x) and k_rows along each column (y)"""
    return correlate_rows(correlate_rows(P, k_cols).T, k_rows).T


def gradient(P, sigma):
    """(gy, gx) Gaussian-derivative gradient at scale sigma (half px), DN per half px, and the white-noise gain of one
    component (output sd per unit input sd)"""
    g, d = kernels(sigma)
    gy = separable(P, d, g)
    gx = separable(P, g, d)
    gain = math.sqrt(np.sum(d**2) * np.sum(g**2))
    return gy, gx, gain


def dilate(mask, r):
    """disc dilation by r px (plain loop over offsets)"""
    out = np.zeros_like(mask)
    H, W = mask.shape
    for di in range(-r, r + 1):
        for dj in range(-r, r + 1):
            if di * di + dj * dj > r * r:
                continue
            src = mask[max(0, -di) : H - max(0, di), max(0, -dj) : W - max(0, dj)]
            out[max(0, di) : H - max(0, -di), max(0, dj) : W - max(0, -dj)] |= src
    return out


# ----------------------------------------------------------------------------------------------------------------------
# 4. Coarse-scale edge core (qualification) and the three-scale width reading
# ----------------------------------------------------------------------------------------------------------------------

SC_QUAL = 3.0  # qualification scale, half px: the gradient peak of a step is nearly blur-independent here
SCALES = (0.6, 1.5, 3.0)  # SF, SM, SC of RAW Edge Width, half px
COS_MIN = 0.87  # direction agreement (30 degrees)
T_GRID = (3.0, 3.5, 4.0, 4.5, 5.0, 6.0)
FDR_MAX = 0.05
MIN_CORE = 40  # confirmed core px in the window (on the region) for a window to qualify
MIN_REGION_SHARE = 0.3  # share of the window on the region (the subject) for the window to count
SE_MAX = 0.35  # accepted jackknife se of log2 s (the rescue gate of the RAW Edge Width design)
BAND = 5  # dilation of the core for the energy band, half px
BLOCK = 16


def coarse_core(G1, G2, a, b):
    """per-pixel confirmed core at SC_QUAL and the opposed (false-alarm) map, at the frame's lowest threshold whose
    opposed / aligned count over the whole image is <= FDR_MAX. z uses var = a m + b with m from the other plane's
    smoothed level (independent noise), as field/rawedge.edge_mask does at its detection scale."""
    g1y, g1x, gain = gradient(G1, SC_QUAL)
    g2y, g2x, _ = gradient(G2, SC_QUAL)
    gk, _ = kernels(2.0)
    m1 = np.maximum(separable(G2, gk, gk), 0.0)
    m2 = np.maximum(separable(G1, gk, gk), 0.0)
    h1, h2 = np.hypot(g1y, g1x), np.hypot(g2y, g2x)
    z1 = h1 / (np.sqrt(a * m1 + b) * gain)
    z2 = h2 / (np.sqrt(a * m2 + b) * gain)
    cos = (g1y * g2y + g1x * g2x) / np.maximum(h1 * h2, 1e-12)
    for t in T_GRID:
        both = (z1 >= t) & (z2 >= t)
        aligned, opposed = both & (cos >= COS_MIN), both & (cos <= -COS_MIN)
        if aligned.sum() >= 1 and opposed.sum() <= FDR_MAX * aligned.sum():
            return aligned, opposed, t
    return np.zeros_like(z1, bool), np.zeros_like(z1, bool), None


def cross_energy_maps(G1, G2):
    """G1 x G2 cross-gradient product at the three scales: its expectation holds signal only (independent noise)"""
    maps = []
    for s in SCALES:
        ay, ax, _ = gradient(G1, s)
        by, bx, _ = gradient(G2, s)
        maps.append(ay * by + ax * bx)
    return maps


def block_sums(maps, band):
    """per 16 x 16 block sums of each scale's map over the band -> array (n_blocks, 3)"""
    rows = []
    H, W = band.shape
    for i0 in range(0, H, BLOCK):
        for j0 in range(0, W, BLOCK):
            m = band[i0 : i0 + BLOCK, j0 : j0 + BLOCK]
            if m.any():
                rows.append([mp[i0 : i0 + BLOCK, j0 : j0 + BLOCK][m].sum() for mp in maps])
    return np.array(rows).reshape(-1, 3)


def build_step_table():
    """L1 = ln(E_f / E_m) of noise-free straight steps against their blur (sensor px), through the same pipeline
    (the band is the dilated noise-free core of the step). L1 falls as the blur grows."""
    s_grid = np.array([0.4, 0.5, 0.6, 0.75, 0.9, 1.1, 1.35, 1.65, 2.0, 2.5, 3.0, 4.0, 5.0, 6.5])
    L1 = []
    for s in s_grid:
        P = 400.0 + 300.0 * blurred_rect((96, 96), -1000, 1000, 48.3, 10_000, s / 2.0)
        maps = cross_energy_maps(P, P)
        core = np.zeros(P.shape, bool)
        core[16:80, 46:51] = True
        band = dilate(core, BAND)
        E = block_sums(maps, band).sum(axis=0)
        L1.append(math.log(E[0] / E[1]))
    L1 = np.array(L1)
    order = np.argsort(L1)
    return L1[order], np.log(s_grid[order])


STEP_L1, STEP_LOGS = None, None


def s_from_L1(L1):
    x = min(max(L1, STEP_L1[0]), STEP_L1[-1])
    return float(np.exp(np.interp(x, STEP_L1, STEP_LOGS)))


def solve(E):
    """(s sensor px, pinned) from the three energies, with the profile exponent p of RAW Edge Width
    (E(sigma) ~ (s^2 + sigma^2)^-p: 0.5 step, 1.5 line). pinned: L1 beyond the noise-free table (the reading sits at
    a table end, no physical edge gives it). None unless E_f > E_m > E_c > 0"""
    Ef, Em, Ec = E
    if not (Ec > 0 and Em > Ec and Ef > Em):
        return None
    L1, L2 = math.log(Ef / Em), math.log(Em / Ec)
    sm, sc = SCALES[1], SCALES[2]
    s = s_from_L1(L1)
    p = 0.5
    for _ in range(3):
        sh2 = (s / 2.0) ** 2
        p = min(max(L2 / math.log((sh2 + sc**2) / (sh2 + sm**2)), 0.5), 2.0)
        s = s_from_L1(L1 * 0.5 / p)
    pinned = L1 * 0.5 / p >= STEP_L1[-1] or L1 * 0.5 / p <= STEP_L1[0]
    return s, pinned


def read_width(maps, core, window, region):
    """width reading of the core inside window AND region: (s sensor px, se of log2 s by block jackknife, n core,
    pinned) or None"""
    keep = window & region
    c = core & keep
    if c.sum() < MIN_CORE:
        return None
    band = dilate(c, BAND) & keep
    B = block_sums(maps, band)
    if B.shape[0] < 4:
        return None
    r = solve(B.sum(axis=0))
    if r is None:
        return None
    s, pinned = r
    loo = []
    for k in range(B.shape[0]):
        rk = solve(B.sum(axis=0) - B[k])
        loo.append(math.log2(rk[0]) if rk is not None else math.log2(s))
    loo = np.array(loo)
    nb = len(loo)
    se = math.sqrt((nb - 1) / nb * np.sum((loo - loo.mean()) ** 2))
    return s, max(se, 0.03), int(c.sum()), pinned, c


# ----------------------------------------------------------------------------------------------------------------------
# 5. Candidate windows on rings, and the three pick rules
# ----------------------------------------------------------------------------------------------------------------------

RING_STEP = 0.5  # in AF-box sides


def candidate_windows(centre, side, reach):
    """AF-box-sized windows centred on rings around the box centre: ring k at distance k * RING_STEP * side (k = 0 is
    the box itself), 8 k directions on ring k; only rings within the reach. -> list of (ring, distance, (r0, r1, c0,
    c1)) clipped to the image"""
    out = []
    k = 0
    while k * RING_STEP * side <= reach + 1e-9:
        d = k * RING_STEP * side
        n_dir = max(1, 8 * k)
        for i in range(n_dir):
            ang = 2.0 * math.pi * i / n_dir
            cy, cx = centre[0] + d * math.sin(ang), centre[1] + d * math.cos(ang)
            r0, c0 = int(round(cy - side / 2)), int(round(cx - side / 2))
            r0, c0 = min(max(r0, 0), SHAPE[0] - side), min(max(c0, 0), SHAPE[1] - side)
            out.append((k, d, (r0, r0 + side, c0, c0 + side)))
        k += 1
    return out


def window_mask(rect):
    m = np.zeros(SHAPE, bool)
    m[rect[0] : rect[1], rect[2] : rect[3]] = True
    return m


def measure_maps(G1, G2, a, b):
    """the per-frame maps every rule shares: the coarse confirmed core, its opposed (false-alarm) map, the threshold,
    and the three cross-energy maps"""
    core, opposed, t = coarse_core(G1, G2, a, b)
    return dict(core=core, opposed=opposed, t=t, maps=cross_energy_maps(G1, G2))


def accepted(r):
    """a width reading counts when it exists, is not pinned at a table end and has se <= SE_MAX"""
    return r is not None and not r[3] and r[1] <= SE_MAX


def expand(M, region, reach, rule):
    """moving-window rules A, B, S (one AF-box-sized window moved onto a ring). M: measure_maps(); region: bool image
    the core must lie on (the dilated subject mask for rule B, everything for A and S).
    -> dict(rule, ring, rect, s, se, core, pinned, cmask) or dict(rule, ring=None) when nothing qualifies"""
    core, opposed, maps = M['core'], M['opposed'], M['maps']
    cands = []
    for ring, dist, rect in candidate_windows(BOX_CENTRE, BOX_SIDE, reach):
        win = window_mask(rect)
        if (win & region).sum() < MIN_REGION_SHARE * win.sum():
            continue
        n_core = int((core & win & region).sum())
        n_opp = int((opposed & win & region).sum())
        # window-local false-alarm check: the frame threshold may be set low by strong edges elsewhere
        if n_core < MIN_CORE or n_opp > FDR_MAX * n_core:
            continue
        cands.append((ring, dist, rect, n_core, win))
    if not cands:
        return dict(rule=rule, ring=None)
    if rule in ('A', 'B'):
        # nearest ring first; inside a ring the window with the most confirmed core (evidence), never the sharpest.
        # A reading that is pinned at a table end or has se > SE_MAX is not accepted: the next candidate is tried.
        for ring, dist, rect, n_core, win in sorted(cands, key=lambda c: (c[0], -c[3])):
            r = read_width(maps, core, win, region)
            if not accepted(r):
                continue
            return dict(rule=rule, ring=ring, rect=rect, s=r[0], se=r[1], core=r[2], pinned=r[3], cmask=r[4])
        return dict(rule=rule, ring=None)
    # rule S: the sharpest qualifying window within the reach
    best = None
    for ring, dist, rect, n_core, win in cands:
        r = read_width(maps, core, win, region)
        if r is not None and (best is None or r[0] < best[3][0]):
            best = (ring, dist, rect, r)
    if best is None:
        return dict(rule=rule, ring=None)
    ring, dist, rect, r = best
    return dict(rule=rule, ring=ring, rect=rect, s=r[0], se=r[1], core=r[2], pinned=r[3], cmask=r[4])


# Grown zone (the proposal's form): the AF box plus a disc around its centre whose radius grows in steps until the
# confirmed core on the region holds N_STOP px; the reading is taken once on everything inside. The stopping rule looks
# only at the coarse-scale core count, which barely depends on the blur (check 2), so the stop does not favour sharp
# edges. A failed reading (None, pinned, se > SE_MAX) continues to the next radius; the zone only grows, so a later
# reading contains the earlier pixels (no hopping between windows).
GROW_STEP = 0.25  # radius step, AF-box sides
N_STOP = 3 * MIN_CORE  # core px that stop the growth


def disc_mask(centre, radius):
    rows = np.arange(SHAPE[0])[:, None] + 0.5
    cols = np.arange(SHAPE[1])[None, :] + 0.5
    return (rows - centre[0]) ** 2 + (cols - centre[1]) ** 2 <= radius**2


def grow(M, region, reach, rule='G'):
    """grown-zone rule. region: the eligible pixels (subject interior, or subject with its contour). reach: largest
    disc radius (half px) from the AF box centre. -> dict(rule, ring=radius in box sides, s, se, core, pinned, cmask)"""
    core, opposed, maps = M['core'], M['opposed'], M['maps']
    r0, c0 = int(BOX_CENTRE[0] - BOX_SIDE / 2), int(BOX_CENTRE[1] - BOX_SIDE / 2)
    box = window_mask((r0, r0 + BOX_SIDE, c0, c0 + BOX_SIDE))
    k = 1
    while k * GROW_STEP * BOX_SIDE <= reach + 1e-9:
        radius = k * GROW_STEP * BOX_SIDE
        zone = box | disc_mask(BOX_CENTRE, radius)
        n_core = int((core & zone & region).sum())
        n_opp = int((opposed & zone & region).sum())
        if n_core >= N_STOP and n_opp <= FDR_MAX * n_core:
            r = read_width(maps, core, zone, region)
            if accepted(r):
                return dict(rule=rule, ring=radius / BOX_SIDE, s=r[0], se=r[1], core=r[2], pinned=r[3], cmask=r[4])
        k += 1
    return dict(rule=rule, ring=None)


def erode(mask, r):
    """disc erosion by r px: the complement of the dilated complement"""
    return ~dilate(~mask, r)


def what_is_read(cmask):
    """label of the structures the measured core lies on (share of core px >= 10 %): twig (rows 164..193), subject
    contour (194..208), stripe (410..480), other (noise)"""
    rows = np.nonzero(cmask)[0]
    n = max(len(rows), 1)
    parts = []
    for name, lo, hi in (('twig', 164, 194), ('contour', 194, 209), ('stripe', 410, 481)):
        if np.sum((rows >= lo) & (rows < hi)) >= 0.1 * n:
            parts.append(name)
    other = np.sum(~(((rows >= 164) & (rows < 209)) | ((rows >= 410) & (rows < 481))))
    if other >= 0.1 * n:
        parts.append('other')
    return '+'.join(parts) if parts else 'none'


# ----------------------------------------------------------------------------------------------------------------------
# 6. Tests
# ----------------------------------------------------------------------------------------------------------------------


def test_reach():
    print('1. reach from camera values (sigma_tol 0.5 sensor px, slope_inv 3, cap 1.5 box sides)')
    for name, f, N, fd, pitch, box in (
        ('RF50 f/1.4 at 1.65 m, R5 Mark II, box 272 px', 50.0, 1.4, 1650.0, 4.39, 272),
        ('500 mm f/7.1 at 20 m, R5 Mark II, box 400 px', 500.0, 7.1, 20000.0, 4.39, 400),
        ('RF50 f/1.4, focus distance unknown', 50.0, 1.4, float('nan'), 4.39, 272),
    ):
        reach, d_tol = reach_px(box, f, N, fd, pitch)
        extra = ''
        if math.isfinite(d_tol):
            extra = ', depth tolerance %.1f mm, object px %.3f mm' % (d_tol, object_px_mm(f, fd, pitch))
        print('   %-48s reach %5.0f sensor px = %.2f box sides%s' % (name, reach, reach / box, extra))


def test_qualification_blur_invariance():
    """the coarse-scale gradient peak of a step against its blur: the window choice should not favour sharp edges"""
    g, d = kernels(SC_QUAL)
    print(
        '2. coarse-scale (SC %.1f half px) gradient peak of a unit step vs blur (relative to s 0.8 sensor px)' % SC_QUAL
    )
    peaks = {}
    for s in (0.8, 1.2, 1.6, 2.5, 3.0, 5.0):
        prof = blurred_box_1d(200, 100.3, 10_000, s / 2.0)
        r = len(d) // 2
        resp = np.array([np.dot(d, prof[i - r : i + r + 1]) for i in range(r, 200 - r)])
        peaks[s] = np.abs(resp).max()
    for s, v in peaks.items():
        print('   s %.1f sensor px: peak %.3f' % (s, v / peaks[0.8]))
    fine_g, fine_d = kernels(SCALES[0])
    print(
        '   (at the fine scale SF %.1f the same ratio s 2.5 / s 0.8 is about %.2f: selecting on SF would favour'
        ' sharp edges)' % (SCALES[0], _fine_ratio(fine_d))
    )


def _fine_ratio(d):
    r = len(d) // 2
    out = []
    for s in (0.8, 2.5):
        prof = blurred_box_1d(100, 50.3, 10_000, s / 2.0)
        out.append(np.abs([np.dot(d, prof[i - r : i + r + 1]) for i in range(r, 100 - r)]).max())
    return out[1] / out[0]


def test_width_noise_free():
    print('3. width reading on noise-free straight steps (table self-check, sensor px)')
    for s in (0.8, 1.2, 2.5, 4.0):
        P = 400.0 + 300.0 * blurred_rect((96, 96), -1000, 1000, 47.7, 10_000, s / 2.0)
        maps = cross_energy_maps(P, P)
        core = np.zeros(P.shape, bool)
        core[16:80, 45:50] = True
        E = block_sums(maps, dilate(core, BAND)).sum(axis=0)
        print('   true %.2f read %.2f' % (s, solve(E)[0]))


def test_rules(n_seeds=8):
    print('4. pick rules on three scenes (R5 Mark II noise; %d seeds per cell; widths in sensor px)' % n_seeds)
    print('   A nearest window any; B nearest window on subject (contour counts); S sharpest window in reach;')
    print(
        '   Gc grown zone on subject with contour; Gi grown zone on the subject interior (mask eroded %d half px)'
        % ERODE
    )
    reach_sensor, _ = reach_px(2 * BOX_SIDE, 50.0, 1.4, 1650.0, 4.39)
    reach = reach_sensor / 2.0
    print(
        '   reach (RF50 f/1.4 at 1.65 m, 272 sensor px box): %.0f half px = %.2f box sides' % (reach, reach / BOX_SIDE)
    )
    cases = (
        ('focus', 0.8, 3.0, 'subject in focus, twig soft: truth = sharp (0.8)'),
        ('backfocus', 2.5, 0.8, 'focus on the twig behind: truth = soft (2.5)'),
        ('nosubjedge', 0.8, 0.8, 'no subject edge in reach, sharp twig: truth = no reading'),
    )
    for kind, s_sub, s_tw, label in cases:  # noise-free reference of the grown-zone rules
        clean, mask = scene(kind, s_sub, s_tw)
        # near noise-free: ISO 100 noise of the R5 Mark II (a 0.263 DN, b 19 DN^2), so the core rule still works
        G1, G2, a, b = noisy_planes(clean, 100, np.random.default_rng(7), b_read=19.0)
        M = measure_maps(G1, G2, a, b)
        ref = []
        for rule, region in (('Gc', dilate(mask, 3)), ('Gi', erode(mask, ERODE))):
            r = grow(M, region, reach, rule)
            ref.append(
                '%s %s' % (rule, 'none' if r['ring'] is None else '%.2f (%s)' % (r['s'], what_is_read(r['cmask'])))
            )
        print('   noise-free %-10s %s' % (kind, ', '.join(ref)))
    for iso in (6400, 12800):
        for kind, s_sub, s_tw, label in cases:
            clean, mask = scene(kind, s_sub, s_tw)
            regions = dict(
                A=np.ones(SHAPE, bool),
                B=dilate(mask, 3),
                S=np.ones(SHAPE, bool),
                Gc=dilate(mask, 3),
                Gi=erode(mask, ERODE),
            )
            res = {k: [] for k in regions}
            for seed in range(n_seeds):
                rng = np.random.default_rng(1000 * iso + seed)
                G1, G2, a, b = noisy_planes(clean, iso, rng)
                M = measure_maps(G1, G2, a, b)
                for rule, region in regions.items():
                    if rule.startswith('G'):
                        res[rule].append(grow(M, region, reach, rule))
                    else:
                        res[rule].append(expand(M, region, reach, rule))
            print('   ISO %5d %-10s (%s)' % (iso, kind, label))
            for rule in regions:
                rs = res[rule]
                found = [r for r in rs if r['ring'] is not None]
                if not found:
                    print('      %-2s: no reading in %d of %d' % (rule, len(rs), len(rs)))
                    continue
                s_all = np.array([r['s'] for r in found])
                se_med = float(np.median([r['se'] for r in found]))
                where = sorted({what_is_read(r['cmask']) for r in found})
                rings = sorted({round(r['ring'], 2) for r in found})
                pinned = sum(bool(r['pinned']) for r in found)
                print(
                    '      %-2s: reading in %d of %d, s median %.2f [min %.2f, max %.2f] (se log2 %.2f), ring %s, reads %s,'
                    ' pinned %d'
                    % (
                        rule,
                        len(found),
                        len(rs),
                        float(np.median(s_all)),
                        s_all.min(),
                        s_all.max(),
                        se_med,
                        rings,
                        where,
                        pinned,
                    )
                )


ERODE = 6  # half px: the subject mask's own boundary uncertainty (assumed); the interior rule starts this far inside


if __name__ == '__main__':
    STEP_L1, STEP_LOGS = build_step_table()
    test_reach()
    test_qualification_blur_invariance()
    test_width_noise_free()
    test_rules()
