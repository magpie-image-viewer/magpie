"""PROTOTYPE, not runtime code. eagle 2026-10-26: edge-anchored Box Edges and RAW Edge Areas. numpy only, readable first.

Owner, 2026-10-26: "tie raw edge width with boxes? Raw edge width finds the 'sharp' pixels, box edges samples around them with a small
intersect. Boxes can be freeform then ... we won't have to do the percentile thing." Reframed the same day: "if it's promising, we
promote the raw edge width to be raw edge width areas, refine the shapes, maybe use circles, and let it use more info for rating. Box
edges can then go back to being box based."

Two readings are built from the same anchors:

1. Anchored steepness (the first idea). The anchors are RAW Edge Width's confirmed core px (field/rawedge.py edge_mask, lines 198-253;
   C++ src/rawedge.cpp 400-414, exported per px by sharp_raw_mosaic_heat_edge, include/sharp/heatedge.h). Every anchor gets a window of
   radius r around it; the union of the windows, cut to the box, is a freeform region. In it the Box Edges per-px value v = |grad Y| / RG
   (gates: coherence HA >= 0.7, local range RG >= 40 grey; sharplib kernels_impl.inl 888-1011) is read three ways:
     AU_d  disk windows, median v of the steepest 10 % candidates of the region (Box Edges' own tile rule, one freeform tile)
     AU_s  the same with square windows
     AC_d  disk windows, median v over the edge crests in the region (candidate px that are a gradient-magnitude maximum along the
           gradient direction, Canny non-maximum suppression): the steepness at the middle of every anchored edge, no top-10 % rule
   Window radius, sensor px: r = 2 sqrt(s^2 + (2 SD)^2). s is the edge's blur sigma (sensor px), SD = 1.5 half px the detection scale
   of the core (2 SD in sensor px). A core px passes the z threshold anywhere the detection-smoothed edge profile, of sigma
   sqrt(s^2 + (2 SD)^2), is above threshold, so the edge crest lies within about two of those sigmas of any anchor. Pixel pitch enters
   through s: an optical blur in um is s * pitch, so on a coarser sensor the same lens gives a smaller s in px and a smaller window.

2. RAW Edge Areas (the reframed idea). Circles of radius R around anchors picked greedily (no centre within R of another, raster
   order), so the areas overlap by about half and cover every anchored edge. Per area:
     s_a   RAW Edge Width's own estimator on the area alone: the G1 x G2 cross-gradient energies at the three scales (SF 0.6, SM 1.5,
           SC 3.0 half px) summed over the band px inside the circle, solved through the same step table (rawedge.solve). Noise
           unbiased in expectation, as the whole-box reading (KNOWLEDGE section 0), but with fewer px, so noisier.
     sf_a  the same energies summed over every zone px of the circle (not only the band): the anchor-conditioned noise products
           (the cause of the 0.40 px blank-frame pin, KNOWLEDGE 5bx) are diluted by unconditioned px; tests the pin mechanism
     v_a   Box Edges steepness inside the circle (top-10 % median of candidates), and its width sigma_v = 1 / (sqrt(2 pi) v_a)
   Radius: R = max(24, 4 sqrt(s^2 + (2 SD)^2)) sensor px. The coarse scale SC = 3 half px = 6 sensor px needs about +-3 SC of profile
   on both sides of the edge (36 px across) for its energy to be complete; the floor of 24 px keeps >= ~450 plane px per area for the
   G1 x G2 integration (the green-pair rule: zero bias is not low variance).
   Frame readings from the areas: the median of log2 s_a (EA_med), its sharp quartile (EA_q25, diagnostic only: a best-feature
   statistic), the spread (IQR of log2 s_a), the share of areas within 0.5 log2 of the sharp quartile, and the per-area agreement of
   s_a and sigma_v (rank correlation over the areas of the frame).

Units: sensor px for s, r, R, the grey and v (1/px); plane px (half-res) for the mosaic planes; DN above black.

Synthetic tests (run this file): T1 known blur on random discs, T2 blank noise frame (the pin), T3 depth split (a sharp low-contrast
half and a soft high-contrast half: what each statistic reports), T4 error correlation of the anchored reading with ew_s over noise
draws at fixed blur (the independence question).
"""

import importlib.util
import math
import os

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, fn):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, fn))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BED = _load('bed', '2026-10-26-box-edges-dof.py')  # tile_values, candidate_mask, CCBE.maps (library replay)
CCBE = BED.CCBE

SD_SENSOR = 3.0  # rawedge detection scale SD = 1.5 half px = 3 sensor px
R_FLOOR = 24.0  # sensor px, minimum area radius (G1 x G2 integration)
SQRT2PI = math.sqrt(2 * math.pi)


def rawedge_mod():
    """field.rawedge from the main checkout (read only; the prototype imports runtime code, never the other way round)"""
    import sys

    repo = os.path.abspath(os.path.join(_HERE, '..', '..', '..'))
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from field import rawedge

    return rawedge


# ------------------------------------------------------------------------------------------------ geometry
def anchor_radius(s):
    """window radius around an anchor, sensor px: 2 x the detection-smoothed edge sigma"""
    return 2.0 * math.hypot(s, SD_SENSOR)


def area_radius(s):
    """RAW Edge Areas circle radius, sensor px"""
    return max(R_FLOOR, 4.0 * math.hypot(s, SD_SENSOR))


def disk_dilate(mask, r):
    """disk dilation (di^2 + dj^2 <= r^2) via the runtime's separable implementation"""
    return rawedge_mod().dilate(mask, r)


def square_dilate(mask, r):
    """square (Chebyshev) dilation of radius r px: a running max along each axis"""
    r = int(round(r))
    m = mask.astype(np.int32)
    for ax in (0, 1):
        c = np.cumsum(np.pad(m, [(r + 1, r) if a == ax else (0, 0) for a in (0, 1)]), axis=ax)
        n = m.shape[ax]
        hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=ax)
        lo = np.take(c, np.arange(0, n), axis=ax)
        m = (hi - lo > 0).astype(np.int32)
    return m.astype(bool)


def crest_mask(m, cand):
    """candidate px whose gradient magnitude MG is >= both neighbours along the gradient direction (4 direction bins)"""
    MG, gx, gy = m['MG'], m['gx'], m['gy']
    ang = (np.degrees(np.arctan2(gy, gx)) + 180.0) % 180.0
    H, W = MG.shape
    P = np.pad(MG, 1)
    nb = {0: ((0, 1), (0, -1)), 45: ((1, 1), (-1, -1)), 90: ((1, 0), (-1, 0)), 135: ((1, -1), (-1, 1))}
    out = np.zeros_like(cand)
    for a0, ((dy1, dx1), (dy2, dx2)) in nb.items():
        d = np.abs(((ang - a0) + 90) % 180 - 90)
        sel = d <= 22.5
        n1 = P[1 + dy1 : 1 + dy1 + H, 1 + dx1 : 1 + dx1 + W]
        n2 = P[1 + dy2 : 1 + dy2 + H, 1 + dx2 : 1 + dx2 + W]
        out |= sel & (MG >= n1) & (MG >= n2)
    return out & cand


def top10_median(MGv, Vv, min_sel):
    """Box Edges tile rule on a px list: median v over the steepest 10 % by MG (None below min_sel selected px)"""
    c = len(MGv)
    if c == 0:
        return None
    k = int(0.9 * (c - 1))
    sel = np.argsort(MGv, kind='stable')[k:]
    if len(sel) < min_sel:
        return None
    med = float(np.median(Vv[sel]))
    return med if med > 0 else None


def greedy_centres(ii, jj, spacing):
    """anchor indices whose positions are at least `spacing` from every earlier pick (raster order); a coarse grid hash keeps it fast"""
    cell = max(spacing, 1.0)
    grid = {}
    keep = []
    s2 = spacing * spacing
    for k in np.lexsort((jj, ii)):
        y, x = ii[k], jj[k]
        gy, gx = int(y // cell), int(x // cell)
        ok = True
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for yy, xx in grid.get((gy + dy, gx + dx), ()):
                    if (yy - y) ** 2 + (xx - x) ** 2 < s2:
                        ok = False
                        break
                if not ok:
                    break
            if not ok:
                break
        if ok:
            grid.setdefault((gy, gx), []).append((y, x))
            keep.append(k)
    return np.array(keep, int)


# ------------------------------------------------------------------------------------------------ the readings
def edge_areas(planes, off, a, bd, wmb, grey, box, plane_to_grey, s_ref=None, radii=(4.0, 8.0, 16.0), max_areas=4000):
    """all readings of one target.
    planes, off: the four black-subtracted Bayer planes and their G1-grid offsets (rawedge.planes_of); a: shot slope; bd, wmb: dicts per
    plane of read variance and white - black; grey: uint8 RAW Box grey (sensor px); box: (x0, y0, x1, y1) of the target in grey px;
    plane_to_grey(i, j) -> (y, x) grey px of the G1 sample of plane px (i, j); s_ref: the blur used for the radii (None: the frame's own
    RAW Edge Width s_hat, clipped to [0.4, 8]); radii: extra fixed anchor radii (sensitivity only).
    Returns dict of readings (log2 of v in 1/px for steepness; log2 s in sensor px for widths) and counts."""
    RE = rawedge_mod()
    out = {}
    # ---- RAW Edge Width as scored (numpy reference = C++ to float rounding)
    excl = RE.sat_mask(planes, wmb, a, bd)
    mk = RE.edge_mask(planes, a, bd, off, excl, None)
    out.update(ew_state=mk['state'], ew_core=int(mk['n_core']), ew_t=mk['t'])
    ew_y = None
    if mk['state'] != 'none':
        maps = RE.cross_energy_maps(planes, off, None, mk['grad'])
        B = RE.band_sums(maps, mk['band'])
        if B.shape[0] >= RE.MIN_BLOCKS:
            est = RE.estimate_from_blocks(B)
            if est is not None:
                ew_y, ew_se, _ = est
                out.update(ew_y=ew_y, ew_se=ew_se)
    else:
        maps = None
    # ---- Box Edges maps on the grey (library replay) and today's q75
    Y = grey.astype(np.float64)
    m = CCBE.maps(Y)
    cand, RG = BED.candidate_mask(m, Y.shape)
    inbox = np.zeros(Y.shape, bool)
    x0, y0, x1, y1 = box
    inbox[y0:y1, x0:x1] = True
    cand &= inbox
    V = m['MG'] / np.maximum(RG, 1e-9)
    t160 = BED.tile_values(m, cand, RG, box, 160, 4, 400, 40)
    out['q75'] = BED.q_stat(t160, 0.75)
    if mk['core'] is None or mk['state'] == 'none':
        return out
    # ---- anchors in grey px, inside the box
    ii, jj = np.nonzero(mk['core'])
    gy, gx = plane_to_grey(ii, jj)
    gy, gx = np.rint(gy).astype(int), np.rint(gx).astype(int)
    ok = (gy >= y0) & (gy < y1) & (gx >= x0) & (gx < x1)
    ii, jj, gy, gx = ii[ok], jj[ok], gy[ok], gx[ok]
    out['n_anchor'] = int(len(ii))
    if len(ii) < RE.MIN_CORE:
        return out
    s = s_ref if s_ref is not None else (2.0**ew_y if ew_y is not None else 1.0)
    s = min(max(s, 0.4), 8.0)
    r_phys = anchor_radius(s)
    out['r_phys'] = r_phys
    amask = np.zeros(Y.shape, bool)
    amask[gy, gx] = True
    crest = crest_mask(m, cand)

    def union_reading(U, tag):
        sel = U & cand
        n = int(sel.sum())
        out[f'n_{tag}'] = n
        v = top10_median(m['MG'][sel], V[sel], 40)
        out[f'AU_{tag}'] = math.log2(v) if v else None
        cr = U & crest
        out[f'nc_{tag}'] = int(cr.sum())
        mc = float(np.median(V[cr])) if cr.sum() >= RE.MIN_CORE else 0.0  # flat (clipped) crests can give MG 0
        out[f'AC_{tag}'] = math.log2(mc) if mc > 0 else None
        out[f'cover_{tag}'] = float((U & inbox).sum()) / max(1, inbox.sum())

    union_reading(disk_dilate(amask, r_phys) & inbox, 'd')
    union_reading(square_dilate(amask, r_phys) & inbox, 's')
    for r in radii:
        union_reading(disk_dilate(amask, r) & inbox, f'd{int(r)}')
    # ---- RAW Edge Areas
    R = area_radius(s)
    Rp = R / 2.0  # plane px
    out['R_area'] = R
    band, zone = mk['band'], np.zeros(planes['G1'].shape, bool)
    zone[RE.ZONE_MARGIN : -RE.ZONE_MARGIN, RE.ZONE_MARGIN : -RE.ZONE_MARGIN] = True
    zone &= ~excl
    cidx = greedy_centres(ii.astype(float), jj.astype(float), Rp)[:max_areas]
    H2, W2 = band.shape
    rp = int(math.ceil(Rp))
    dy, dx = np.mgrid[-rp : rp + 1, -rp : rp + 1]
    disk_p = dy * dy + dx * dx <= Rp * Rp
    rg = int(math.ceil(R))
    ey, ex = np.mgrid[-rg : rg + 1, -rg : rg + 1]
    disk_g = ey * ey + ex * ex <= R * R
    area_min_cand = max(10, int(0.0156 * disk_g.sum()))  # Box Edges' 400 candidates per 160^2 px, scaled to the circle
    rows = []
    for k in cidx:
        ci, cj = ii[k], jj[k]
        a0, a1, b0, b1 = max(ci - rp, 0), min(ci + rp + 1, H2), max(cj - rp, 0), min(cj + rp + 1, W2)
        dk = disk_p[a0 - ci + rp : a1 - ci + rp, b0 - cj + rp : b1 - cj + rp]
        bm = band[a0:a1, b0:b1] & dk
        zm = zone[a0:a1, b0:b1] & dk
        Eb = [float(mp[a0:a1, b0:b1][bm].sum()) for mp in maps]
        Ez = [float(mp[a0:a1, b0:b1][zm].sum()) for mp in maps]
        rb = RE.solve(Eb) if bm.sum() >= 40 else None
        rz = RE.solve(Ez) if zm.sum() >= 40 else None
        # steepness in the same circle on the grey
        yc, xc = gy[k], gx[k]
        c0, c1, d0, d1 = max(yc - rg, 0), min(yc + rg + 1, Y.shape[0]), max(xc - rg, 0), min(xc + rg + 1, Y.shape[1])
        dg = disk_g[c0 - yc + rg : c1 - yc + rg, d0 - xc + rg : d1 - xc + rg]
        sel = cand[c0:c1, d0:d1] & dg
        va = None
        if sel.sum() >= area_min_cand:
            va = top10_median(m['MG'][c0:c1, d0:d1][sel], V[c0:c1, d0:d1][sel], max(4, area_min_cand // 10))
        rows.append((rb[0] if rb else np.nan, rz[0] if rz else np.nan, math.log2(va) if va else np.nan, int(bm.sum())))
    A = np.array(rows, float).reshape(-1, 4)
    out['n_areas'] = int(len(A))
    sa = A[:, 0][np.isfinite(A[:, 0])]
    sz = A[:, 1][np.isfinite(A[:, 1])]
    va = A[:, 2]
    out['n_areas_solved'] = int(len(sa))
    out['areas'] = [[None if not np.isfinite(x) else round(float(x), 4) for x in row[:3]] + [int(row[3])] for row in A]
    if len(sa) >= 3:
        q25, q50, q75 = np.percentile(sa, [25, 50, 75])
        out.update(
            EA_med=float(q50), EA_q25=float(q25), EA_iqr=float(q75 - q25), EA_share=float(np.mean(sa <= q25 + 0.5))
        )
    if len(sz) >= 3:
        out['EAf_med'] = float(np.median(sz))
    both = np.isfinite(A[:, 0]) & np.isfinite(va)
    if both.sum() >= 5:
        x, y = A[both, 0], -va[both]  # width vs (minus log steepness): both larger = blurrier
        rx, ry = np.argsort(np.argsort(x)), np.argsort(np.argsort(y))
        out['EA_agree'] = float(np.corrcoef(rx, ry)[0, 1]) if rx.std() > 0 and ry.std() > 0 else None
    if np.isfinite(va).sum() >= 3:
        out['EA_vmed'] = float(np.nanmedian(va))
    return out


# ------------------------------------------------------------------------------------------------ synthetic world
def disc_scene(size, rng, n=60, base=1200.0, contrast=(500.0, 1500.0)):
    """random discs (all edge orientations) in DN above black on a flat base"""
    img = np.full((size, size), base)
    yy, xx = np.mgrid[0:size, 0:size]
    for _ in range(n):
        cy, cx = rng.uniform(0, size, 2)
        rad = rng.uniform(6, 40)
        img[(yy - cy) ** 2 + (xx - cx) ** 2 <= rad * rad] += rng.choice([-1, 1]) * rng.uniform(*contrast)
    return np.clip(img, 50, 14000)


def mosaic_planes(S):
    """RGGB planes of a monochrome sensor image (every plane sees the same scene): G1 at (2i, 2j+1), G2 at (2i+1, 2j) - rawedge's
    default geometry"""
    H2, W2 = S.shape[0] // 2, S.shape[1] // 2
    P = {
        'R': S[0 : 2 * H2 : 2, 0 : 2 * W2 : 2],
        'G1': S[0 : 2 * H2 : 2, 1 : 2 * W2 : 2],
        'G2': S[1 : 2 * H2 : 2, 0 : 2 * W2 : 2],
        'B': S[1 : 2 * H2 : 2, 1 : 2 * W2 : 2],
    }
    return {k: v[: H2 - 1, : W2 - 1].astype(float) for k, v in P.items()}


def run_synthetic(S_clean, rng, a=1.0, b=30.0, pad=40):
    """Poisson-Gaussian noise var = a m + b (DN), planes for rawedge, a grey (DN / 16 -> uint8) for Box Edges; all readings"""
    S = S_clean + rng.normal(0, 1, S_clean.shape) * np.sqrt(a * np.maximum(S_clean, 0) + b)
    planes = mosaic_planes(S)
    RE = rawedge_mod()
    off = RE.OFFSET
    bd = {k: b for k in RE.NAMES}
    wmb = {k: 16000.0 for k in RE.NAMES}
    grey = np.clip(np.rint(S / 16.0), 0, 255).astype(np.uint8)
    size = S.shape[0]
    box = (pad, pad, size - pad, size - pad)
    return edge_areas(planes, off, a, bd, wmb, grey, box, lambda i, j: (2 * i, 2 * j + 1))


def _fmt(x, inv=False):
    if x is None:
        return '   -  '
    return f'{2**x:6.2f}' if not inv else f'{1 / (SQRT2PI * 2**x):6.2f}'


def _t1():
    print(
        'T1 known Gaussian blur s (sensor px), random discs 360 px, a 1 b 30 DN^2. Widths in px; steepness shown as 1/(sqrt(2 pi) v) px'
    )
    print('     s   ew_s   EA_med  EAf_med  EA_q25 | q75   AU_d   AU_s   AC_d  EA_v | anchors areas solved')
    rng = np.random.default_rng(1)
    base = disc_scene(360, rng)
    for s in (0.7, 1.0, 1.5, 2.5, 4.0):
        Sc = CCBE.blur(base, s)
        r = run_synthetic(Sc, rng)
        print(f"  {s:4.1f} {_fmt(r.get('ew_y'))} {_fmt(r.get('EA_med'))} {_fmt(r.get('EAf_med'))}  {_fmt(r.get('EA_q25'))} |"
              f"{_fmt(r.get('q75'), 1)} {_fmt(r.get('AU_d'), 1)} {_fmt(r.get('AU_s'), 1)} {_fmt(r.get('AC_d'), 1)} {_fmt(r.get('EA_vmed'), 1)} |"
              f" {r.get('n_anchor', 0):6d} {r.get('n_areas', 0):4d} {r.get('n_areas_solved', 0):4d}")  # fmt: skip


def _t2():
    print('\nT2 blank frame (flat 1200 DN), noise a 1..8, b 30..400: the anchors are noise')
    print('   a     b   state   core anchors  ew_s  EA_med EAf_med  AU_d   AC_d  areas solved')
    rng = np.random.default_rng(2)
    for a, b in ((1.0, 30.0), (4.0, 120.0), (8.0, 400.0)):
        r = run_synthetic(np.full((360, 360), 1200.0), rng, a, b)
        print(f"  {a:3.0f} {b:5.0f}  {r['ew_state']:7s} {r['ew_core']:5d} {r.get('n_anchor', 0):6d} {_fmt(r.get('ew_y'))} {_fmt(r.get('EA_med'))} "
              f"{_fmt(r.get('EAf_med'))} {_fmt(r.get('AU_d'), 1)} {_fmt(r.get('AC_d'), 1)} {r.get('n_areas', 0):4d} {r.get('n_areas_solved', 0):4d}")  # fmt: skip


def _t3():
    print(
        '\nT3 depth split: left half s 0.8 contrast 300-500 DN, right half s 3.0 contrast 1200-1800 DN (in-focus truth 0.8)'
    )
    rng = np.random.default_rng(3)
    L = CCBE.blur(disc_scene(360, rng, contrast=(300.0, 500.0)), 0.8)
    Rr = CCBE.blur(disc_scene(360, rng, contrast=(1200.0, 1800.0)), 3.0)
    S = L.copy()
    S[:, 180:] = Rr[:, 180:]
    for a, b in ((0.5, 20.0), (4.0, 120.0)):
        r = run_synthetic(S, rng, a, b)
        print(f"  noise a {a}: ew_s {_fmt(r.get('ew_y'))} EA_med {_fmt(r.get('EA_med'))} EA_q25 {_fmt(r.get('EA_q25'))} EA_iqr "
              f"{r.get('EA_iqr', float('nan')):.2f} share {r.get('EA_share', float('nan')):.2f} agree {r.get('EA_agree') or float('nan'):.2f} | "
              f"q75 {_fmt(r.get('q75'), 1)} AU_d {_fmt(r.get('AU_d'), 1)} AC_d {_fmt(r.get('AC_d'), 1)}")  # fmt: skip


def _t4():
    print(
        '\nT4 error correlation over 16 noise draws, same scene, s 1.2, a 4 b 120 (the shared-noise part of anchored vs RAW Edge Width)'
    )
    rng = np.random.default_rng(4)
    Sc = CCBE.blur(disc_scene(360, rng, contrast=(250.0, 700.0)), 1.2)
    rows = []
    for _ in range(16):
        r = run_synthetic(Sc, rng, 4.0, 120.0)
        rows.append([r.get(k) for k in ('ew_y', 'EA_med', 'AU_d', 'AC_d', 'q75')])
    X = np.array([[np.nan if v is None else v for v in row] for row in rows])
    names = ('ew_y', 'EA_med', 'AU_d', 'AC_d', 'q75')
    for k in range(1, 5):
        ok = np.isfinite(X[:, 0]) & np.isfinite(X[:, k])
        c = np.corrcoef(X[ok, 0], X[ok, k])[0, 1] if ok.sum() > 3 else float('nan')
        print(f'   corr(ew_y, {names[k]:6s}) {c:+.2f}  (n {ok.sum()}; sd {np.nanstd(X[:, k]):.3f} log2)')
    print(f'   sd ew_y {np.nanstd(X[:, 0]):.3f} log2')


if __name__ == '__main__':
    _t1()
    _t2()
    _t3()
    _t4()
