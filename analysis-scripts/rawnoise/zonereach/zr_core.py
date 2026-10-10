# THROWAWAY research code (zone-reach spike, 2026-10-11). Not runtime code: nothing under field/, the viewer or sharplib
# imports it. It reads field/rawedge.py and reuses its filters, thresholds and estimator; the one change is that the zone of
# the edge detection is a mask (the grown zone) instead of the window less a margin.
"""Zone Reach *(proposed)* of notes/eagle/2026-10-11-af-zone-expansion-design.md section 5, on one decoded RAW window.

Units: geometry of the masks in embedded-JPEG px (the frame of the AF boxes), arrays on the half-resolution G1 grid
("half px": one sample is 2 sensor px). Widths in sensor px (log2 s). Planes G1 and G2 as in field/rawedge.py.

  prep(...)          the per-window arrays: coordinates, saturation exclusion, detection-scale z maps and cosine, coarse
                     z product, cross-energy maps of the three scales
  edge_in(P, zone)   edge_mask of rawedge on an arbitrary zone mask (same T_GRID, FDR rule, MIN_CORE, texture share)
  read_core(P, mk)   RAW Edge Width reading of the band of a confirmed core (energies, p guard, jackknife se)
  grow(...)          steps 5 and 6 (nearest-first growth, information stop, accepted reading)
  components(...)    step 7 (depth conflict guard)
  rule_s(...)        negative control S: the sharpest accepted RAW window within the reach
"""

import math

import numpy as np

from field import rawedge as RE
from field import rawfeat_cpp

R_CAP = 1.5  # reach cap, AF-box sides (design 5.3)
SIGMA_TOL = 0.5  # depth tolerance, sensor px of Gaussian-equivalent defocus blur (design 5.3)
SLOPE = 1.0 / 3.0  # tolerated surface slope dz/dx (design 5.3, assumption)
STEP = 0.25  # radius step of the growth, AF-box sides (design 5.5)
SE_MAX = 0.35  # accepted jackknife se of log2 s (design 5.6)
U_MIN = 12.0  # erosion of the subject mask, sensor px at least (design 5.4)
LINE_P = 1.2  # profile exponent from which a component is a line (design 5.7)
CONFLICT_K = 2.0  # component readings differ by more than this many combined se: depth conflict (design 5.7)
COMP_BLOCKS = 4  # blocks a component needs (design 5.7)
SC = RE.SCALES[2]  # coarse scale of the information stop, half px
Q_STOP = 219000.0  # information that stops the growth: Q at which the median se of straight synthetic steps is 0.30 (t0_qstop.py)


# ---- reach -----------------------------------------------------------------------------------------------------------
def depth_tolerance_mm(sigma_tol_px, focal_mm, f_number, fd_mm, pitch_um):
    """depth offset (mm, in front of the focus plane) at which the thin-lens defocus blur of a uniform disc reaches a
    Gaussian-equivalent sigma (disc diameter / 4) of sigma_tol_px sensor px; the prototype's formula"""
    pitch_mm = pitch_um * 1e-3
    K = focal_mm**2 / (f_number * (fd_mm - focal_mm))
    b_tol = 4.0 * sigma_tol_px * pitch_mm
    return b_tol * fd_mm / (K + b_tol)


def reach(L_box, fl, fnum, fd_mm, pitch_um, slope=SLOPE, r_cap=R_CAP, sigma_tol=SIGMA_TOL):
    """(R, r_depth, unchecked): R = min(r_cap * L_box, r_depth) in sensor px, r_depth the lateral distance over which a
    surface tilted by `slope` stays within the depth tolerance (design 5.3); fd unknown or at most the focal length: R is the
    box limit, r_depth NaN, unchecked True"""
    box = r_cap * L_box
    if not (fd_mm and math.isfinite(fd_mm) and fd_mm > fl and math.isfinite(pitch_um) and math.isfinite(fnum)):
        return box, float('nan'), True
    d_tol = depth_tolerance_mm(sigma_tol, fl, fnum, fd_mm, pitch_um)
    obj_px = pitch_um * 1e-3 * (fd_mm - fl) / fl  # mm on the object per sensor px
    r_depth = d_tol / slope / obj_px
    return min(box, r_depth), r_depth, False


# ---- window arrays -----------------------------------------------------------------------------------------------------
def prep(win, ph, origin, black, a, obv, white, crop):
    """arrays of one decoded window. win, ph, origin, black, white: as rawedge.read_numpy; a: the frame slope; obv: the read
    variances (R, G1, G2, B, strip); crop: (left, top) of the embedded JPEG on the sensor. -> dict P with planes, off, X, Y
    (image px of the G1 samples, vectors), excl (saturation), z1, z2, cos (detection scale), zc (the product of the coarse
    z of G1 and G2), grad, maps (the three cross-energy maps), a, bd"""
    planes, off = RE.planes_of(win, ph, origin, black)
    bd = {nm: float(obv[q]) for q, nm in enumerate(RE.NAMES)}
    wmb = {nm: float(white) - float(black[q]) for q, nm in enumerate(RE.NAMES)}
    excl = RE.sat_mask(planes, wmb, a, bd)
    H, W = planes['G1'].shape
    offs = rawfeat_cpp.plane_offsets(ph, origin)
    qg = RE.NAMES.index('G1')
    X = origin[0] + offs[qg][1] + 2.0 * np.arange(W) - crop[0]
    Y = origin[1] + offs[qg][0] + 2.0 * np.arange(H) - crop[1]
    return prep_planes(planes, off, a, bd, excl, X, Y)


def prep_planes(planes, off, a, bd, excl, X, Y):
    """prep() from the four planes (dict R, G1, G2, B), their offsets, the slope a, the read variances bd (dict per plane), the
    saturation exclusion and the image-px coordinates of the samples (synthetic planes use this directly)"""
    G1, G2 = planes['G1'], planes['G2']
    g1y, g1x, k = RE.gradient(G1, 'G1', RE.SD, off)
    g2y, g2x, _ = RE.gradient(G2, 'G2', RE.SD, off)
    m1 = np.maximum(RE.smooth(G2, 'G2', off=off), 0.0)  # signal estimate for G1's noise from the other plane
    m2 = np.maximum(RE.smooth(G1, 'G1', off=off), 0.0)
    h1, h2 = np.hypot(g1y, g1x), np.hypot(g2y, g2x)
    z1 = h1 / (np.sqrt(a * m1 + bd['G1']) * k)
    z2 = h2 / (np.sqrt(a * m2 + bd['G2']) * k)
    cos = (g1y * g2y + g1x * g2x) / np.maximum(h1 * h2, 1e-12)
    c1y, c1x, kc = RE.gradient(G1, 'G1', SC, off)
    c2y, c2x, _ = RE.gradient(G2, 'G2', SC, off)
    zc = np.hypot(c1y, c1x) / (np.sqrt(a * m1 + bd['G1']) * kc) * np.hypot(c2y, c2x) / (np.sqrt(a * m2 + bd['G2']) * kc)
    maps = RE.cross_energy_maps(planes, off, None, (g1y, g1x, g2y, g2x))
    return dict(planes=planes, off=off, X=X, Y=Y, excl=excl, z1=z1, z2=z2, cos=cos, zc=zc, grad=(g1y, g1x, g2y, g2x), maps=maps,
                a=a, bd=bd)  # fmt: skip


def rect_mask(P, rect):
    """bool image of the samples inside the rectangle rect = (x0, y0, x1, y1) of embedded-JPEG px"""
    x0, y0, x1, y1 = rect
    return (P['Y'][:, None] >= y0) & (P['Y'][:, None] < y1) & (P['X'][None, :] >= x0) & (P['X'][None, :] < x1)


def disc_mask(P, c, r):
    """bool image of the samples within r px of c = (x, y)"""
    return (P['Y'][:, None] - c[1]) ** 2 + (P['X'][None, :] - c[0]) ** 2 <= r * r


def region_mask(P, mask, mbox, u_px):
    """Region of design 5.4: the detector mask (bool array over the box mbox = (x0, y0, x1, y1) of embedded-JPEG px, at its
    own resolution), laid on the window grid, eroded by u_px image px"""
    x0, y0, x1, y1 = mbox
    h, w = mask.shape
    jj = np.floor((P['X'] - x0) / (x1 - x0) * w).astype(int)
    ii = np.floor((P['Y'] - y0) / (y1 - y0) * h).astype(int)
    okj, oki = (jj >= 0) & (jj < w), (ii >= 0) & (ii < h)
    out = np.zeros((len(ii), len(jj)), bool)
    out[np.ix_(oki, okj)] = mask[np.ix_(ii[oki], jj[okj])]
    r = max(int(round(u_px / 2.0)), 1)  # half px
    return ~RE.dilate(~out, r) if r else out


# ---- edge detection on a zone mask -----------------------------------------------------------------------------------------
def edge_in(P, zone):
    """rawedge.edge_mask with the zone given as a mask (the window margin and the saturation exclusion still apply): dict(core,
    band, t, n_core, n_op, fdr, state ('none', 'texture', 'edge'), share, zone_px, q), q the information of the confirmed core:
    the sum of the coarse z1 * z2 over it (0 when there is no core)"""
    z = np.zeros(P['z1'].shape, bool)
    m = RE.ZONE_MARGIN
    z[m:-m, m:-m] = True
    z &= zone & ~P['excl']
    zpx = int(z.sum())
    chosen = None
    last = (0, 0)
    for t in RE.T_GRID:
        both = (P['z1'] >= t) & (P['z2'] >= t) & z
        n_al = int(np.sum(both & (P['cos'] >= RE.COS_MIN)))
        n_op = int(np.sum(both & (P['cos'] <= -RE.COS_MIN)))
        last = (n_al, n_op)
        if chosen is None and n_al >= 1 and n_op / max(n_al, 1) <= RE.FDR_MAX:
            chosen = (t, n_al, n_op)
            break
    if chosen is None:
        return dict(
            core=None,
            band=None,
            t=None,
            n_core=0,
            n_op=last[1],
            fdr=1.0,
            state='none',
            share=0.0,
            zone_px=zpx,
            q=0.0,
            zone=z,
        )
    t, n_al, n_op = chosen
    core = (P['z1'] >= t) & (P['z2'] >= t) & (P['cos'] >= RE.COS_MIN) & z
    share = n_al / max(zpx, 1)
    if n_al < RE.MIN_CORE:
        state, band = 'none', None
    else:
        state = 'texture' if share > RE.MAX_CORE_SHARE else 'edge'
        band = RE.dilate(core, RE.BAND) & z
    return dict(core=core, band=band, t=t, n_core=n_al, n_op=n_op, fdr=n_op / max(n_al, 1), state=state, share=share, zone_px=zpx,
                q=float(P['zc'][core].sum()), zone=z)  # fmt: skip


def read_band(P, band):
    """RAW Edge Width estimate of a band (bool image): dict(y, se, p, s_hat, x_E, blocks, pinned) or None (fewer than MIN_BLOCKS
    blocks, or the energies out of order). pinned: s_hat sits at an end of the step table (the L1 was clipped)"""
    B = RE.band_sums(RE.cross_energy_maps(P['planes'], P['off'], band, P['grad']), band)
    if B.shape[0] < RE.MIN_BLOCKS:
        return None
    est = RE.estimate_from_blocks(B)
    if est is None:
        return None
    y, se, p = est
    ends = (RE._LOGS_SORTED[0], RE._LOGS_SORTED[-1])
    return dict(y=y, se=se, p=p, s_hat=2.0**y, x_E=-RE.shrunk(y, se), blocks=int(B.shape[0]),
                pinned=bool(min(abs(math.log(2.0**y) - e) for e in ends) < 1e-6))  # fmt: skip


def accepted(mk, rd):
    """design 5.6: state edge, not pinned, se <= SE_MAX"""
    return mk['state'] == 'edge' and rd is not None and not rd['pinned'] and rd['se'] <= SE_MAX


# ---- grow ----------------------------------------------------------------------------------------------------------------------
def grow(P, seed_rect, c0, L_box, R, region, q_stop=None, max_k=None):
    """Zone Reach steps 5 and 6. Zone_k = seed_rect union disc(c0, k * STEP * L_box), k = 0 (the seed alone), 1, 2, ... while the
    radius is at most R; counted core = core in Zone_k and region (region None: the whole window). The read happens at the
    first k where the information q of the counted core reaches q_stop and the opposed count is within FDR_MAX; an accepted
    reading ends the growth, else k + 1. -> dict(k, radius (px), mk, rd, ok, trace): the last step tried; trace a list of
    (k, radius, state, n_core, q, se or None) of every step"""
    q_stop = Q_STOP if q_stop is None else q_stop
    seed = rect_mask(P, seed_rect)
    trace = []
    k = 0
    best = None
    while True:
        r = k * STEP * L_box
        if k > 0 and (r > R + 1e-9 or (max_k is not None and k > max_k)):
            break
        zone = seed | disc_mask(P, c0, r) if k else seed
        if region is not None:
            zone = zone & region
        mk = edge_in(P, zone)
        rd = None
        if mk['state'] == 'edge' and mk['q'] >= q_stop and mk['n_op'] <= RE.FDR_MAX * mk['n_core']:
            rd = read_band(P, mk['band'])
        trace.append((k, r, mk['state'], mk['n_core'], mk['q'], None if rd is None else rd['se']))
        best = dict(k=k, radius=r, mk=mk, rd=rd, ok=accepted(mk, rd) and rd is not None, trace=trace)
        if best['ok']:
            return best
        k += 1
    return best


# ---- step 7 ----------------------------------------------------------------------------------------------------------------------
def components(P, mk, c0, min_blocks=COMP_BLOCKS):
    """connected components (8-neighbour on the 16 x 16 block grid) of the core with at least min_blocks blocks, each read
    on its own band. -> list of dict(mask, blocks, dist (px from c0 to the nearest core sample), rd), nearest first"""
    core = mk['core']
    H, W = core.shape
    B = RE.BLOCK
    nbi, nbj = (H + B - 1) // B, (W + B - 1) // B
    occ = np.zeros((nbi, nbj), bool)
    for i in range(nbi):
        for j in range(nbj):
            occ[i, j] = core[i * B : (i + 1) * B, j * B : (j + 1) * B].any()
    lab = np.zeros((nbi, nbj), int)
    n = 0
    for i0, j0 in zip(*np.nonzero(occ)):
        if lab[i0, j0]:
            continue
        n += 1
        stack = [(i0, j0)]
        lab[i0, j0] = n
        while stack:
            i, j = stack.pop()
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    a, b = i + di, j + dj
                    if 0 <= a < nbi and 0 <= b < nbj and occ[a, b] and not lab[a, b]:
                        lab[a, b] = n
                        stack.append((a, b))
    out = []
    ys, xs = np.nonzero(core)
    d2 = (P['Y'][ys] - c0[1]) ** 2 + (P['X'][xs] - c0[0]) ** 2
    for c in range(1, n + 1):
        nb = int((lab == c).sum())
        if nb < min_blocks:
            continue
        m = np.zeros(core.shape, bool)
        sel = lab[ys // B, xs // B] == c
        m[ys[sel], xs[sel]] = True
        band = RE.dilate(m, RE.BAND) & mk['zone']
        out.append(dict(mask=m, blocks=nb, dist=float(np.sqrt(d2[sel].min())), rd=read_band(P, band)))
    out.sort(key=lambda d: d['dist'])
    return out


def consistency(comps):
    """step 7 verdict of a list of components (nearest first): (keep, conflict, line): keep the index of the component to read
    (the nearest one on a conflict, else None: read the whole core), conflict True when two readings differ by more than
    CONFLICT_K * sqrt(se_i^2 + se_j^2) in log2 s, line True when a component's profile exponent is at least LINE_P"""
    rds = [c['rd'] for c in comps if c['rd'] is not None]
    line = any(r['p'] >= LINE_P for r in rds)
    conflict = False
    for i in range(len(rds)):
        for j in range(i + 1, len(rds)):
            if abs(rds[i]['y'] - rds[j]['y']) > CONFLICT_K * math.hypot(rds[i]['se'], rds[j]['se']):
                conflict = True
    keep = next((i for i, c in enumerate(comps) if c['rd'] is not None), None) if conflict else None
    return keep, conflict, line


# ---- negative control S -----------------------------------------------------------------------------------------------------
def rule_s(P, c0, L_box, R, region, step_frac=0.5):
    """control S (sharpest RAW window in reach): AF-box-sized square windows centred on a grid of step_frac * L_box within
    the reach R of c0 (and inside the region when given), each read like a box; the accepted reading with the smallest s_hat
    wins. -> dict(rd, centre, n_windows, n_accepted) or None"""
    step = step_frac * L_box
    n_win, best = 0, None
    n_acc = 0
    k = int(R // step)
    for iy in range(-k, k + 1):
        for ix in range(-k, k + 1):
            c = (c0[0] + ix * step, c0[1] + iy * step)
            if math.hypot(c[0] - c0[0], c[1] - c0[1]) > R + 1e-9:
                continue
            h = L_box / 2.0
            zone = rect_mask(P, (c[0] - h, c[1] - h, c[0] + h, c[1] + h))
            if region is not None:
                zone &= region
            n_win += 1
            mk = edge_in(P, zone)
            if mk['state'] != 'edge':
                continue
            rd = read_band(P, mk['band'])
            if accepted(mk, rd):
                n_acc += 1
                if best is None or rd['s_hat'] < best['rd']['s_hat']:
                    best = dict(rd=rd, centre=c, mk=mk)
    if best is None:
        return None
    best.update(n_windows=n_win, n_accepted=n_acc)
    return best
