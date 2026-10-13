# PROTOTYPE, not runtime code. eagle 2026-10-12. numpy only (plus the existing ctypes bindings to crxfast and sharplib).
"""Preprocessing of the CR3 RAW signal before it reaches Magpie's sharpness readings.

Four candidate input changes, each written so the mathematics is visible:

  A. Wavelet shrink instead of PRUNE_HF (RAW Box input).
     crxfast's pruned decode drops the finest level (L0) of the CRX 5/3 wavelet of every Bayer plane (bands 7, 8, 9).
     Checked numerically on an ISO 12800 window: zeroing the L0 high bands of a float 5/3 transform of the full decode
     reproduces the pruned decode to 0.35 DN rms (the integer rounding), against 150-200 DN rms of L0 content.
     So "pruned" = an ideal-ish low-pass of each half-resolution plane at about 0.25 cycles per plane px. A local
     Wiener shrink of the same coefficients keeps the L0 detail where it stands above the noise model var = a m + b:
         d' = d * max(0, 1 - k * v_d / E_loc),   v_d = (a m + b_p) * |psi|^2,   E_loc = 3 x 3 mean of d^2
     (m from the LL band, |psi|^2 the white-noise gain of the 5/3 analysis filter of that sub-band).

  B. Lateral chromatic aberration (CA) alignment of R and B onto G before the RAW Detail cross spectrum.
     RAW Detail reads Re{F(G1 + G2) conj F(R + B)}. A shift D (sensor px) between the G and R images multiplies each
     cell by cos(2 pi f . D): at f = 0.2 cycles/px a 0.5 px shift keeps 0.81 of the band power, 1 px keeps 0.31,
     while the reference band (about 0.075) keeps 0.95 / 0.89. The shift is estimated per window from the phase of
     the low-frequency cross spectrum (grid search of the real part of sum C(f) exp(-2 pi i f . D)).

  C. Other noise-free cross spectra for RAW Detail: G1 x G2 only (colour and CA free) and all six plane pairs
     ((G1 + R) x (G2 + B) + (G1 + B) x (G2 + R)): distinct planes have independent noise, so every pair is unbiased;
     distinct pairs are uncorrelated, so var = sum c_pq^2 n_p n_q.

  D. Four-plane RAW Edge Width: the cross-gradient energy of A = G1 + R and B = G2 + B (raw DN, no white balance)
     instead of G1 x G2. For a neutral edge in the shot-noise limit the inverse-variance weight of R in A is
     (C_R / sigma_R^2) / (C_G / sigma_G^2) = (1 / wb_R) * wb_R = 1: unweighted raw DN is the matched sum. The two
     sums have independent noise, so the products stay noise-unbiased.
     Plus a censoring fix: rawedge clips L1 to the step table before the jackknife, so a reading at the table floor
     (s = 0.4 sensor px) gets se 0 -> MIN_SE 0.03 and is not shrunk at all; here the table is extrapolated linearly
     in log s so the leave-one-block-out spread is real.

  E. Shared G1 / G2 noise audit on the Dark Strip: diagonal-neighbour correlation and row-pair correlation. Every
     G1 x G2 reading assumes the two greens have independent noise (KNOWLEDGE section 0, rule 5: shared noise is
     invisible to G1 x G2 checks, test it separately).

Units: sensor px unless stated; half px = one Bayer-plane sample; DN above black; frequencies in cycles per sensor px.

Usage:  py.sh 2026-10-12-raw-signal.py --test        synthetic checks (printed)
The real-data runners are 2026-10-12-raw-signal-run.py (per frame) and 2026-10-12-raw-signal-eval.py (metrics).
"""

import math
import sys

import numpy as np

# ===================================================================== A. 5/3 wavelet, prune and shrink ===============
# One analysis level of the reversible LeGall 5/3 wavelet that CRX uses (crxfast src/wavelet.cpp, from LibRaw), in
# float (no rounding): high = odd - (left even + right even) / 2; low = even + (left high + right high) / 4.
# Equivalent filters: low (-1/8, 1/4, 3/4, 1/4, -1/8), high (-1/2, 1, -1/2).
LOW_GAIN2 = 0.71875  # sum of squared low-pass taps (white-noise variance gain)
HIGH_GAIN2 = 1.5  # sum of squared high-pass taps


def _fwd_axis0(x):
    """one 5/3 analysis step along axis 0 (even length, first sample even) -> (low, high)"""
    e, o = x[0::2], x[1::2]
    e_right = np.concatenate([e[1:], e[-1:]], 0)  # symmetric extension at the end
    d = o - 0.5 * (e + e_right)
    d_left = np.concatenate([d[:1], d[:-1]], 0)
    s = e + 0.25 * (d_left + d)
    return s, d


def _inv_axis0(s, d):
    """inverse of _fwd_axis0"""
    d_left = np.concatenate([d[:1], d[:-1]], 0)
    e = s - 0.25 * (d_left + d)
    e_right = np.concatenate([e[1:], e[-1:]], 0)
    o = d + 0.5 * (e + e_right)
    x = np.empty((2 * s.shape[0],) + s.shape[1:])
    x[0::2], x[1::2] = e, o
    return x


def dwt53(p):
    """one 2-D level: plane p (even shape, origin at an even plane index) -> dict LL, HL (high along x), LH, HH"""
    lo_x, hi_x = (a.T for a in _fwd_axis0(p.T.astype(float)))  # along x (columns)
    LL, LH = _fwd_axis0(lo_x)  # along y
    HL, HH = _fwd_axis0(hi_x)
    return dict(LL=LL, HL=HL, LH=LH, HH=HH)


def idwt53(b):
    lo_x = _inv_axis0(b['LL'], b['LH'])
    hi_x = _inv_axis0(b['HL'], b['HH'])
    return _inv_axis0(lo_x.T, hi_x.T).T


# white-noise variance gain of each sub-band (product of the 1-D gains)
BAND_GAIN2 = dict(HL=HIGH_GAIN2 * LOW_GAIN2, LH=LOW_GAIN2 * HIGH_GAIN2, HH=HIGH_GAIN2 * HIGH_GAIN2)


def box_mean3(x):
    """3 x 3 moving mean with edge replication"""
    p = np.pad(x, 1, mode='edge')
    acc = np.zeros_like(x)
    for dy in range(3):
        for dx in range(3):
            acc += p[dy : dy + x.shape[0], dx : dx + x.shape[1]]
    return acc / 9.0


def prune_l0(p):
    """what crxfast PRUNE_HF does to one plane: the L0 high bands set to zero"""
    b = dwt53(p)
    for k in ('HL', 'LH', 'HH'):
        b[k] = np.zeros_like(b[k])
    return idwt53(b)


def shrink_l0(p, black, a, b_read, k=1.0):
    """local Wiener shrink of the L0 high bands of plane p (raw DN with black); the noise variance of a coefficient is
    (a m + b_read) * gain^2 with m = LL - black (the LL band has unit DC gain, so it is the local mean)"""
    b = dwt53(p)
    m = np.maximum(b['LL'] - black, 0.0)
    v = a * m + b_read  # per-pixel noise variance of the plane, DN^2
    for key in ('HL', 'LH', 'HH'):
        d = b[key]
        e_loc = box_mean3(d * d)
        gain = np.clip(1.0 - k * v * BAND_GAIN2[key] / np.maximum(e_loc, 1e-9), 0.0, 1.0)
        b[key] = d * gain
    return idwt53(b)


def process_mosaic(win, origin, black4, a, obv4, mode, ph):
    """apply mode ('full', 'prune', 'shrink', 'shrink2', 'shrinkh' = k 0.5) to every Bayer plane of the sensor window win (uint16, origin
    a multiple of 4 so that the plane origin is an even 5/3 index). black4, obv4: R, G1, G2, B order"""
    from field import rawfeat

    if mode == 'full':
        return win.astype(float)
    out = win.astype(float).copy()
    offs = rawfeat.plane_offsets(ph, origin)  # R, G1, G2, B
    for q, (r, c) in enumerate(offs):
        p = out[r::2, c::2]
        H2, W2 = (p.shape[0] // 2) * 2, (p.shape[1] // 2) * 2
        sub = p[:H2, :W2]
        if mode == 'prune':
            sub2 = prune_l0(sub)
        else:
            sub2 = shrink_l0(sub, black4[q], a, obv4[q], k={'shrink2': 2.0, 'shrinkh': 0.5}.get(mode, 1.0))
        p[:H2, :W2] = sub2
        out[r::2, c::2] = p
    return out


# ===================================================================== B / C. cross spectra and CA ====================
EDGES = (0.0, 0.025, 0.05, 0.075, 0.1, 0.125, 0.15, 0.175, 0.2, 0.225, 0.25)  # rawfeat radial bins, cycles per px
REF, B2 = (2, 3), (6, 7, 8, 9)  # rawfeat bands: 0.05-0.10 and 0.15-0.25
CA_BAND = (0.025, 0.15)  # cells used to estimate the R / B shift against G
CA_MAX_CELLS = 4000  # strongest cross-spectrum cells kept for the shift search


def destripe(win, strip, win_row0_in_strip, ph, strip_origin):
    """subtract from every row of the mosaic window the Dark Strip offset of the same sensor row (strip row mean after the
    per-plane column means are removed). The strip and the window are read out by the same row; an offset common to the
    row pair (2k, 2k+1) is then gone from G1 and G2 alike; the estimate's own noise (var v_pix / strip width) is
    independent per row, so it adds variance but no shared term. win_row0_in_strip: strip row of the window's row 0."""
    from field import rawfeat

    s = np.asarray(strip, float)
    full = np.zeros_like(s)
    for r, c in rawfeat.plane_offsets(ph, strip_origin):
        p = s[r::2, c::2]
        full[r::2, c::2] = p - p.mean(0, keepdims=True)
    off = full.mean(1)
    w = np.asarray(win, float)
    return w - off[win_row0_in_strip : win_row0_in_strip + w.shape[0], None]


def strip_noise_cross(strip, ph, strip_origin, obv4, size=None):
    """pure-noise test of the cross spectra: lum-type band sums on square chunks of the Dark Strip itself (no scene),
    raw and destriped (row means of the chunk's own rows removed per plane). Returns per kind the mean z of the B2 band
    and of the REF band over chunks; under independent plane noise both are N(0, 1)."""
    s = np.asarray(strip, float)
    H, W = s.shape
    n = (min(W, 256) // 4) * 4
    out = {}
    for tag in ('raw', 'destriped'):
        zs = {k: ([], []) for k in ('GRB', 'GG', 'ALL6')}
        for y0 in range(0, H - n + 1, n):
            ch = s[y0 : y0 + n, :n]
            if tag == 'destriped':
                ch = ch - ch.mean(1, keepdims=True)  # whole-row offsets (no scene in the strip)
            sums = cross_sums(ch, ph, (strip_origin[0], strip_origin[1] + y0), np.zeros(4), None)
            for k in zs:
                f = features_from_sums(sums, k, 1e-9, obv4)
                zs[k][0].append(f['z2'])
                zs[k][1].append(f['zr'])
        for k, (z2, zr) in zs.items():
            out[f'{tag}_{k}_zB2'] = float(np.mean(z2)) if z2 else np.nan
            out[f'{tag}_{k}_zREF'] = float(np.mean(zr)) if zr else np.nan
            out[f'{tag}_{k}_n'] = len(z2)
    return out


def plane_ffts(win, ph, origin, black4):
    """zero-filled, mean-removed, Hann-windowed full-grid FFTs of the four planes (R, G1, G2, B), their means, the
    squared window sum, the cell frequencies"""
    from field import rawfeat

    img = np.asarray(win, float)
    H, W = img.shape
    H -= H % 2
    W -= W % 2
    img = img[:H, :W]
    w = np.outer(np.hanning(H), np.hanning(W))
    F, means = [], []
    for q, (r, c) in enumerate(rawfeat.plane_offsets(ph, origin)):
        z = np.zeros((H, W))
        p = img[r::2, c::2] - black4[q]
        means.append(float(p.mean()))
        z[r::2, c::2] = p - p.mean()
        F.append(np.fft.rfft2(z * w))
    fy = np.fft.fftfreq(H)[:, None] * np.ones((1, W // 2 + 1))
    fx = np.fft.rfftfreq(W)[None, :] * np.ones((H, 1))
    wt = np.full(fx.shape, 2.0)
    wt[:, 0] = 1.0
    return F, means, float((w * w).sum()), fy, fx, wt


def ca_shift(Fg, Fc, fy, fx, wt):
    """shift D = (dy, dx) in sensor px of colour image c against g, from the low-band cross spectrum: maximise
    |Re sum wt C exp(-2 pi i f . D)| over a grid, then refine. Returns (dy, dx, peak, zero) with peak = objective at D
    and zero = objective at D = 0 (their ratio says how much an alignment changes)"""
    fr = np.hypot(fx, fy)
    sel = (fr >= CA_BAND[0]) & (fr < CA_BAND[1]) & ((np.abs(fx) + np.abs(fy)) < 0.5)
    C = (Fg * np.conj(Fc))[sel] * wt[sel]
    ffy, ffx = fy[sel], fx[sel]
    if C.size > CA_MAX_CELLS:  # speed only: the strongest cells carry the phase information
        keep = np.argpartition(np.abs(C), -CA_MAX_CELLS)[-CA_MAX_CELLS:]
        C, ffy, ffx = C[keep], ffy[keep], ffx[keep]

    def obj(dy, dx):
        ph = np.exp(-2j * np.pi * (np.multiply.outer(dy, ffy) + np.multiply.outer(dx, ffx)))
        return (ph * C).real.sum(-1)

    best = None
    for step, half in ((0.1, 2.0), (0.01, 0.1)):
        cy = 0.0 if best is None else best[0]
        cx = 0.0 if best is None else best[1]
        gy = cy + np.arange(-half, half + 1e-9, step)
        gx = cx + np.arange(-half, half + 1e-9, step)
        DY, DX = np.meshgrid(gy, gx, indexing='ij')
        J = obj(DY.ravel(), DX.ravel())
        i = int(np.argmax(np.abs(J)))
        best = (float(DY.ravel()[i]), float(DX.ravel()[i]), float(J[i]))
    zero = float(obj(np.array([0.0]), np.array([0.0]))[0])
    return best[0], best[1], best[2], zero


def cross_sums(win, ph, origin, black4, shifts=None):
    """band sums of several noise-free cross spectra of one RAW Detail window.
    shifts: dict R, B -> (dy, dx) sensor px of that colour against G (None: no alignment variant).
    Returns dict kind -> (S_B2, S_REF, coeffs) with coeffs the pair weights c_pq used for the noise variance, plus
    'n_B2', 'n_REF' (cell counts), 'mean' (R, G1, G2, B), 'w2'."""
    F, means, w2, fy, fx, wt = plane_ffts(win, ph, origin, black4)
    Fr, Fg1, Fg2, Fb = F
    fr = np.hypot(fx, fy)
    idx = np.searchsorted(np.asarray(EDGES), fr, side='right') - 1
    ok = ((np.abs(fx) + np.abs(fy)) < 0.5) & (fr < EDGES[-1])
    idx = np.where(ok, idx, -1)

    def bands(cross):
        x = np.bincount(idx[ok], weights=(cross * wt)[ok], minlength=len(EDGES) - 1)
        return float(x[list(B2)].sum()), float(x[list(REF)].sum())

    def re(a, b):
        return (a * np.conj(b)).real

    n = np.bincount(idx[ok], weights=wt[ok], minlength=len(EDGES) - 1)
    out = dict(n_B2=float(n[list(B2)].sum()), n_REF=float(n[list(REF)].sum()), mean=means, w2=w2)
    # pair coefficient dicts over plane names, for the variance sum c^2 n_p n_q
    out['GRB'] = bands(re(Fg1 + Fg2, Fr + Fb)) + (dict(G1R=1, G1B=1, G2R=1, G2B=1),)
    out['GG'] = bands(re(Fg1, Fg2)) + (dict(G1G2=1),)
    out['ALL6'] = bands(re(Fg1 + Fr, Fg2 + Fb) + re(Fg1 + Fb, Fg2 + Fr)) + (
        dict(G1G2=2, RB=2, G1R=1, G1B=1, G2R=1, G2B=1),
    )
    if shifts is not None:
        ramp = {
            k: np.exp(2j * np.pi * (fy * shifts[k][0] + fx * shifts[k][1])) for k in ('R', 'B')
        }  # F of c(x + D): undo the shift
        Fra, Fba = Fr * ramp['R'], Fb * ramp['B']
        out['GRBa'] = bands(re(Fg1 + Fg2, Fra + Fba)) + (dict(G1R=1, G1B=1, G2R=1, G2B=1),)
        out['ALL6a'] = bands(re(Fg1 + Fra, Fg2 + Fba) + re(Fg1 + Fba, Fg2 + Fra)) + (
            dict(G1G2=2, RB=2, G1R=1, G1B=1, G2R=1, G2B=1),
        )
    return out


def features_from_sums(sums, kind, a, obv4, shift=0.0):
    """lum_r2post / lum_z2_log10 analogue of rawfeat.lum_from_sums for cross kind (same posterior, same z floor)"""
    from field import rawfeat

    s2, sr, coef = sums[kind]
    names = ('R', 'G1', 'G2', 'B')
    nv = {nm: (a * max(m, 0.0) + v) * sums['w2'] / 4 for nm, m, v in zip(names, sums['mean'], obv4)}
    pair = dict(G1R=('G1', 'R'), G1B=('G1', 'B'), G2R=('G2', 'R'), G2B=('G2', 'B'), G1G2=('G1', 'G2'), RB=('R', 'B'))
    vpc = sum(c * c * nv[pair[k][0]] * nv[pair[k][1]] for k, c in coef.items())  # noise variance per cell
    z2 = s2 / math.sqrt(max(vpc * sums['n_B2'], 1e-9))
    zr = sr / math.sqrt(max(vpc * sums['n_REF'], 1e-9))
    r2 = math.log10(max(s2, 1e-3 * abs(sr)) / sr) if sr > 0 else float('nan')
    return dict(
        r2post=rawfeat.posterior(r2, z2, zr, shift), z2log=math.log10(max(z2, rawfeat.Z_FLOOR)), r2=r2, z2=z2, zr=zr
    )


# ===================================================================== D. four-plane RAW Edge Width ===================
def s_from_L1_ext(L1):
    """log2 s (sensor px) of a step with this L1, the rawedge table extended linearly in ln s beyond both ends (no clip)"""
    from field import rawedge as E

    x, y = E._L1_SORTED, E._LOGS_SORTED
    if L1 < x[0]:
        k = (y[1] - y[0]) / (x[1] - x[0])
        return (y[0] + k * (L1 - x[0])) / math.log(2)
    if L1 > x[-1]:
        k = (y[-1] - y[-2]) / (x[-1] - x[-2])
        return (y[-1] + k * (L1 - x[-1])) / math.log(2)
    return float(np.interp(L1, x, y)) / math.log(2)


def solve_ext(E3):
    """rawedge.solve with the extended table (same p iteration); None unless E_f > E_m > E_c > 0"""
    from field import rawedge as E

    Ef, Em, Ec = E3
    if not (Ec > 0 and Em > Ec and Ef > Em):
        return None
    L1, L2 = math.log(Ef / Em), math.log(Em / Ec)
    sf, sm, sc = E.SCALES
    y = s_from_L1_ext(L1)
    p = 0.5
    for _ in range(3):
        sh2 = (2.0**y / 2) ** 2
        p = min(max(L2 / math.log((sh2 + sc**2) / (sh2 + sm**2)), E.P_MIN), E.P_MAX)
        y = s_from_L1_ext(L1 * 0.5 / p)
    return y, p


def estimate(B, censor):
    """(y, se) from block sums B; censor True: extended table for y and for every leave-one-out value"""
    from field import rawedge as E

    if not censor:
        r = E.estimate_from_blocks(B)
        return None if r is None else (r[0], r[1])
    tot = B.sum(0)
    r = solve_ext(tot)
    if r is None:
        return None
    y = r[0]
    loo = []
    for k in range(B.shape[0]):
        rk = solve_ext(tot - B[k])
        loo.append(rk[0] if rk is not None else y)
    loo = np.array(loo)
    nb = B.shape[0]
    se = math.sqrt((nb - 1) / nb * np.sum((loo - loo.mean()) ** 2)) if nb > 1 else float('inf')
    return y, max(se, E.MIN_SE)


def four_plane_mask(planes, a, bd, off, excl):
    """rawedge.edge_mask with A = G1 + R and B = G2 + B in place of G1 and G2 (same thresholds, FDR rule, band)"""
    from field import rawedge as E

    def grad(names, sig):
        gy = gx = 0.0
        var_gain = []
        for nm in names:
            y_, x_, k = E.gradient(planes[nm], nm, sig, off)
            gy, gx = gy + y_, gx + x_
            var_gain.append(k * k)
        return gy, gx, var_gain

    ay, ax, ka = grad(('G1', 'R'), E.SD)
    by_, bx, kb = grad(('G2', 'B'), E.SD)
    # local means from the planes of the other sum where possible (independence, as rawedge does for the greens)
    mG_for_A = np.maximum(E.smooth(planes['G2'], 'G2', off=off), 0.0)
    mG_for_B = np.maximum(E.smooth(planes['G1'], 'G1', off=off), 0.0)
    mR = np.maximum(E.smooth(planes['R'], 'R', off=off), 0.0)
    mB = np.maximum(E.smooth(planes['B'], 'B', off=off), 0.0)
    vA = ka[0] * (a * mG_for_A + bd['G1']) + ka[1] * (a * mR + bd['R'])
    vB = kb[0] * (a * mG_for_B + bd['G2']) + kb[1] * (a * mB + bd['B'])
    hA, hB = np.hypot(ay, ax), np.hypot(by_, bx)
    z1, z2 = hA / np.sqrt(vA), hB / np.sqrt(vB)
    cos = (ay * by_ + ax * bx) / np.maximum(hA * hB, 1e-12)
    zone = np.zeros(planes['G1'].shape, bool)
    zone[E.ZONE_MARGIN : -E.ZONE_MARGIN, E.ZONE_MARGIN : -E.ZONE_MARGIN] = True
    if excl is not None:
        zone &= ~excl
    zpx = int(zone.sum())
    chosen = None
    for t in E.T_GRID:
        both = (z1 >= t) & (z2 >= t) & zone
        n_al = int(np.sum(both & (cos >= E.COS_MIN)))
        n_op = int(np.sum(both & (cos <= -E.COS_MIN)))
        if n_al >= 1 and n_op / max(n_al, 1) <= E.FDR_MAX:
            chosen = (t, n_al)
            break
    if chosen is None or chosen[1] < E.MIN_CORE:
        return dict(state='none', band=None, n_core=0 if chosen is None else chosen[1], share=0.0)
    t, n_al = chosen
    core = (z1 >= t) & (z2 >= t) & (cos >= E.COS_MIN) & zone
    share = n_al / max(zpx, 1)
    return dict(
        state='texture' if share > E.MAX_CORE_SHARE else 'edge', band=E.dilate(core, E.BAND) & zone, n_core=n_al,
        share=share,
    )  # fmt: skip


def four_plane_maps(planes, off, band):
    """cross-gradient products of A = G1 + R and B = G2 + B at the three rawedge scales"""
    from field import rawedge as E

    maps = []
    for sig in E.SCALES:
        ay = ax = by_ = bx = 0.0
        for nm in ('G1', 'R'):
            y_, x_, _ = E.gradient(planes[nm], nm, sig, off)
            ay, ax = ay + y_, ax + x_
        for nm in ('G2', 'B'):
            y_, x_, _ = E.gradient(planes[nm], nm, sig, off)
            by_, bx = by_ + y_, bx + x_
        maps.append(ay * by_ + ax * bx)
    return maps


def edge_width(planes, off, a, bd, wmb, mode, censor):
    """RAW Edge Width reading of mode 'G' (G1 x G2, the shipped one) or '4P'; censor as estimate(). -> dict y, se, state"""
    from field import rawedge as E

    excl = E.sat_mask(planes, wmb, a, bd)
    if mode == 'G':
        mk = E.edge_mask(planes, a, bd, off, excl)
        if mk['state'] == 'none':
            return dict(state='none', y=np.nan, se=np.nan, n_core=mk['n_core'])
        maps = E.cross_energy_maps(planes, off, mk['band'], mk['grad'])
    else:
        mk = four_plane_mask(planes, a, bd, off, excl)
        if mk['state'] == 'none':
            return dict(state='none', y=np.nan, se=np.nan, n_core=mk['n_core'])
        maps = four_plane_maps(planes, off, mk['band'])
    B = E.band_sums(maps, mk['band'])
    if B.shape[0] < E.MIN_BLOCKS:
        return dict(state='none', y=np.nan, se=np.nan, n_core=mk['n_core'])
    r = estimate(B, censor)
    if r is None:
        return dict(state='lowsnr', y=np.nan, se=np.nan, n_core=mk['n_core'])
    return dict(state=mk['state'], y=r[0], se=r[1], n_core=mk['n_core'])


# ===================================================================== E. shared noise of the greens (Dark Strip) ======
def strip_stats(strip, ph, origin):
    """correlations of the Dark Strip noise: diagonal G1-G2 neighbours (the green pair of a Bayer cell and the next
    cell's), a 3 px control pair, and the row means of row pairs (2k, 2k+1) against (2k+1, 2k+2). Column means removed
    per plane first (fixed column pattern)."""
    from field import rawfeat

    s = np.asarray(strip, float)
    H, W = (s.shape[0] // 2) * 2, (s.shape[1] // 2) * 2
    s = s[:H, :W]
    offs = rawfeat.plane_offsets(ph, origin)
    P = {}
    for nm, (r, c) in zip(('R', 'G1', 'G2', 'B'), offs):
        p = s[r::2, c::2]
        P[nm] = p - p.mean(0, keepdims=True)
    # G1 at sensor (r1 + 2i, c1 + 2j); G2 at (r2 + 2i, c2 + 2j); their diagonal neighbours differ by (r2 - r1, c2 - c1)
    g1, g2 = P['G1'], P['G2']

    def corr(a, b):
        a, b = a.ravel(), b.ravel()
        return float(np.corrcoef(a, b)[0, 1])

    # same index = one diagonal neighbour; shift by one plane px along x or y = the other diagonals
    near = [corr(g1, g2), corr(g1[:, 1:], g2[:, :-1]), corr(g1[:, :-1], g2[:, 1:])]
    near += [corr(g1[1:], g2[:-1]), corr(g1[:-1], g2[1:])]
    far = corr(g1[2:, 2:], g2[:-2, :-2])  # 3-4 sensor px apart: control
    rb = corr(P['R'], P['B'])
    # row means of each sensor row after the per-plane column means are removed
    rows = np.empty(H)
    for nm, (r, c) in zip(('R', 'G1', 'G2', 'B'), offs):
        rows[r::2] = 0.0
    full = np.zeros((H, W))
    for nm, (r, c) in zip(('R', 'G1', 'G2', 'B'), offs):
        full[r::2, c::2] = P[nm]
    rows = full.mean(1)
    pair_in = corr(rows[0::2], rows[1::2])  # rows (2k, 2k+1)
    pair_across = corr(rows[1:-1:2], rows[2::2])  # rows (2k+1, 2k+2)
    v_pix = float(full.var())
    b_row = float(rows.var() - v_pix / W)  # row-noise variance beyond the white part, DN^2
    return dict(
        g1g2_near=float(np.mean(near)), g1g2_near_max=float(np.max(np.abs(near))), g1g2_far=far, rb=rb,
        row_pair_in=pair_in, row_pair_across=pair_across, b_row=b_row, v_pix=v_pix, rows=H, cols=W,
    )  # fmt: skip


# ===================================================================== synthetic checks ===============================
def _mosaic_scene(fn, H, W, shifts, levels, a, b, rng):
    """RGGB mosaic (R at (0,0)) of a scene function fn(y, x) -> value in [0, 1] sampled at each photosite (sensor px),
    colour c sampled at its site plus shifts[c] (lateral CA), scaled by levels[c] = (offset, contrast) in DN, with
    Poisson-Gaussian noise var = a m + b. Returns uint-like float mosaic (no black) and ph."""
    yy, xx = np.mgrid[0:H, 0:W].astype(float)
    col = np.where((yy % 2 == 0) & (xx % 2 == 0), 0, np.where((yy % 2 == 1) & (xx % 2 == 1), 2, 1))
    m = np.zeros((H, W))
    for c in (0, 1, 2):
        dy, dx = shifts.get(c, (0.0, 0.0))
        off, con = levels[c]
        v = off + con * fn(yy - dy, xx - dx)
        m = np.where(col == c, v, m)
    noisy = m + rng.normal(size=m.shape) * np.sqrt(a * np.maximum(m, 0) + b)
    ph = np.array([[0, 1], [1, 2]], np.int8)
    return noisy, m, ph


def _erf(x):
    # Abramowitz-Stegun 7.1.26, |error| < 1.5e-7, vectorised
    t = 1.0 / (1.0 + 0.3275911 * np.abs(x))
    y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * np.exp(
        -x * x
    )
    return np.sign(x) * y


def test_shrink(rng):
    """T1: a vertical Gaussian-blurred step (sigma 1.0 sensor px), ISO 6400-like noise (a 17, b 1970 DN^2,
    R5 Mark II values of KNOWLEDGE section 4), level 600 + 600 DN: green-plane 10-90 % width and flat-area noise sd after
    full / prune / shrink / shrink2."""
    H, W = 128, 128
    s = 1.0
    fn = lambda y, x: 0.5 * (1 + _erf((x - 64.3) / (s * math.sqrt(2))))
    levels = {0: (300, 300), 1: (600, 600), 2: (400, 400)}
    res = {k: dict(w=[], sd=[]) for k in ('full', 'prune', 'shrink', 'shrink2', 'shrinkh')}
    for _ in range(8):
        mos, clean, ph = _mosaic_scene(fn, H, W, {}, levels, 17.0, 1970.0, rng)
        for mode in res:
            out = process_mosaic(mos, (0, 0), (0, 0, 0, 0), 17.0, (1970.0,) * 4, mode, ph)
            g1 = out[0::2, 1::2]  # G1 plane (R row), x = 2j + 1
            prof = g1[16:-16].mean(0)  # mean over rows: the profile across the edge
            x = 2 * np.arange(len(prof)) + 1
            lo, hi = prof[:20].mean(), prof[-20:].mean()
            t = (prof - lo) / (hi - lo)
            x10 = np.interp(0.1, t[20:45], x[20:45])
            x90 = np.interp(0.9, t[20:45], x[20:45])
            res[mode]['w'].append(x90 - x10)
            res[mode]['sd'].append(g1[16:-16, 4:20].std())
    print(
        'T1 shrink (truth 10-90 %% width of a sigma 1.0 step: 2.56 sensor px; noise sd at 600 DN: %.0f DN)'
        % math.sqrt(17 * 600 + 1970)
    )
    for mode, r in res.items():
        print(f'   {mode:8s} width {np.mean(r["w"]):.2f} sensor px   flat sd {np.mean(r["sd"]):.1f} DN')


def test_ca(rng):
    """T2: random 1/f texture through a Gaussian of 0.8 px; R shifted by (+0.6, -0.3), B by (-0.4, +0.5) sensor px;
    estimate the shifts, and the r2 of GRB / GRBa / GG / ALL6 against the unshifted truth."""
    H = W = 256
    f = np.fft.fftfreq(H)
    FY, FX = np.meshgrid(f, f, indexing='ij')
    FR = np.hypot(FY, FX)
    spec = (
        (rng.normal(size=(H, W)) + 1j * rng.normal(size=(H, W)))
        / np.maximum(FR, 1 / H)
        * np.exp(-2 * (np.pi * 0.8 * FR) ** 2)
    )

    def tex(dy, dx):
        img = np.fft.ifft2(spec * np.exp(-2j * np.pi * (FY * dy + FX * dx))).real
        return (img - img.min()) / (img.max() - img.min())

    shifts = {0: (0.6, -0.3), 2: (-0.4, 0.5)}
    yy, xx = np.mgrid[0:H, 0:W]
    col = np.where((yy % 2 == 0) & (xx % 2 == 0), 0, np.where((yy % 2 == 1) & (xx % 2 == 1), 2, 1))
    ph = np.array([[0, 1], [1, 2]], np.int8)
    for name, sh in (('no CA', {}), ('CA', shifts)):
        m = np.zeros((H, W))
        for c in (0, 1, 2):
            dy, dx = sh.get(c, (0.0, 0.0))
            m = np.where(col == c, 200 + 2000 * tex(dy, dx), m)
        m = m + rng.normal(size=m.shape) * np.sqrt(2.0 * m + 100)
        F, means, w2, fy, fx, wt = plane_ffts(m, ph, (0, 0), (0, 0, 0, 0))
        Fg = F[1] + F[2]
        dR = ca_shift(Fg, F[0], fy, fx, wt)
        dB = ca_shift(Fg, F[3], fy, fx, wt)
        sums = cross_sums(m, ph, (0, 0), (0, 0, 0, 0), dict(R=dR[:2], B=dB[:2]))
        r2 = {k: math.log10(sums[k][0] / sums[k][1]) for k in ('GRB', 'GRBa', 'GG', 'ALL6', 'ALL6a')}
        print(
            f'T2 {name:6s} R shift est ({dR[0]:+.2f}, {dR[1]:+.2f}) B ({dB[0]:+.2f}, {dB[1]:+.2f});  r2 '
            + ', '.join(f'{k} {v:+.3f}' for k, v in r2.items())
        )


def test_edge(rng):
    """T3: grey step, sigma s sensor px, random angle and offset, RGGB with WB-like levels (R 1/2.0, B 1/1.6 of G),
    R5 Mark II noise at ISO 6400 (a 17, b 1970) and 12800 (a 34, b 7800); G1 x G2 vs four-plane reading, mean and sd of
    log2 s over seeds"""
    from field import rawedge as E

    H = W = 160
    for iso, a, b in ((6400, 17.0, 1970.0), (12800, 34.0, 7800.0)):
        for s in (0.75, 1.5):
            out = {('G', False): [], ('4P', False): [], ('4P', True): []}
            for seed in range(10):
                th = rng.uniform(0, np.pi)
                d0 = rng.uniform(-2, 2)
                fn = lambda y, x: (
                    0.5
                    * (1 + _erf(((x - W / 2) * math.cos(th) + (y - H / 2) * math.sin(th) - d0) / (s * math.sqrt(2))))
                )
                G0, C = 500.0, 3 * math.sqrt(a * 650 + b)  # contrast 3 noise sd of the green
                levels = {0: (G0 / 2.0, C / 2.0), 1: (G0, C), 2: (G0 / 1.6, C / 1.6)}
                mos, _, ph = _mosaic_scene(fn, H, W, {}, levels, a, b, rng)
                offs = {'R': (0.0, -0.5), 'G1': (0.0, 0.0), 'G2': (0.5, -0.5), 'B': (0.5, 0.0)}
                # planes in the rawedge convention: R at (0,0), G1 at (0,1), G2 at (1,0), B at (1,1)
                pl = {'R': mos[0::2, 0::2], 'G1': mos[0::2, 1::2], 'G2': mos[1::2, 0::2], 'B': mos[1::2, 1::2]}
                pl = {k: v[:-1, :-1] for k, v in pl.items()}
                bd = {k: b for k in pl}
                wmb = {k: 1e9 for k in pl}
                for key in out:
                    r = edge_width(pl, offs, a, bd, wmb, key[0], key[1])
                    out[key].append(r['y'])
            line = f'T3 ISO {iso:5d} s {s:4.2f} (log2 {math.log2(s):+.2f}):'
            for key, v in out.items():
                v = np.array(v, float)
                line += f'  {key[0]}{"c" if key[1] else ""} mean {np.nanmean(v):+.2f} sd {np.nanstd(v):.2f} n {np.isfinite(v).sum()}'
            print(line)


if __name__ == '__main__':
    if '--test' in sys.argv:
        rng = np.random.default_rng(20261012)
        test_shrink(rng)
        test_ca(rng)
        test_edge(rng)


# ===================================================================== F. finest CRX level as the detail signal ========
# Follow-up (2026-10-12): instead of dropping L0 (PRUNE_HF) or shrinking it, read it directly, per tile, as the detail
# signal of the box. Tiles are TILE_L0 x TILE_L0 L0 coefficients (one L0 coefficient = 2 plane px = 4 sensor px).
# Readings per tile:
#   a  auto energy of G1 and G2 at L0 minus the noise-model expectation (C-RAW quantisation included), over the tile's
#      coarse (LL) variance: noise-corrected fine energy relative to local contrast
#   b  cross energy X0 = sum d_G1 d_G2 over HL, LH, HH at L0 (noise-free in expectation: the two planes have independent
#      noise); 'b0' at the same coefficient index (G2 half a plane px off along both axes, a fixed geometric attenuation),
#      'b1' with G2 Fourier-shifted onto the G1 grid before the transform
#   c  ratio L0 / L1 per tile, auto (noise-corrected) and cross (X0 / X1): a dyadic band ratio taken from the wavelet
# Box statistics: q75 and energy-weighted totals over the tiles whose L1 cross energy is significant (z1 >= Z_SEL).
TILE_L0 = 16
L1_GAIN2 = dict(
    HL=0.580, LH=0.580, HH=1.785
)  # sum of squared impulse responses, checked on white noise (0.576-0.597, 1.80)
Z_SEL = 4.0


def detect_q(d):
    """quantisation step of one sub-band from the comb of its coefficients (C-RAW); 0 when no comb (lossless)"""
    d = d.ravel()
    d = d[np.abs(d) > 2]
    if d.size < 500:
        return 0.0
    best = (0.0, 0)
    for q in range(4, 129):
        r = np.abs(d - q * np.round(d / q))
        s = np.mean(r < 1.0) / (2.0 / q)
        if s > best[0]:
            best = (s, q)
    return float(best[1]) if best[0] > 3.0 else 0.0


def quant_noise_power(v, q):
    """E[Q(n)^2] for n ~ N(0, v), mid-tread rounding to multiples of q (q 0: v). Vectorised over v."""
    v = np.asarray(v, float)
    if q <= 0:
        return v
    # speed only: exact values on a log grid of v, interpolated (the function is smooth in log v)
    lo, hi = max(float(v.min()), 1e-3), max(float(v.max()), 1e-2)
    grid = np.geomspace(lo, hi * 1.0001, 96)
    return np.interp(v, grid, _quant_exact(grid, q))


def _quant_exact(v, q):
    s = np.sqrt(np.maximum(v, 1e-9))
    kmax = int(np.ceil(8 * s.max() / q)) + 1
    k = np.arange(1, kmax + 1, dtype=float)
    # P(round(n/q) = k) = Phi((k + 0.5) q / s) - Phi((k - 0.5) q / s), symmetric in k
    hi = 0.5 * (1 + _erf(((k[None, :] + 0.5) * q) / (s.ravel()[:, None] * math.sqrt(2))))
    lo = 0.5 * (1 + _erf(((k[None, :] - 0.5) * q) / (s.ravel()[:, None] * math.sqrt(2))))
    return (2 * ((hi - lo) * (k * q) ** 2).sum(1)).reshape(v.shape)


def frac_shift(p, dy, dx):
    """plane p shifted by (dy, dx) plane px with a Fourier phase ramp (out(y, x) = p(y - dy, x - dx)); mean kept"""
    H, W = p.shape
    fy = np.fft.fftfreq(H)[:, None]
    fx = np.fft.fftfreq(W)[None, :]
    m = p.mean()
    F = np.fft.fft2(p - m) * np.exp(-2j * np.pi * (fy * dy + fx * dx))
    return np.fft.ifft2(F).real + m


def _tile_sums(x, t):
    """sum of x over non-overlapping t x t tiles (cropped to whole tiles)"""
    H, W = (x.shape[0] // t) * t, (x.shape[1] // t) * t
    return x[:H, :W].reshape(H // t, t, W // t, t).sum((1, 3))


def finest_level_features(planes, off, a, bd, black_free=True, qsteps=None):
    """per-box readings of the finest CRX level. planes: dict R, G1, G2, B (black-subtracted, equal shape, plane px);
    off: rawedge offsets (half px) of each plane on the G1 grid; a, bd: Frame Noise slope and read variances.
    Returns dict of box statistics and the tile count."""
    G1, G2 = planes['G1'], planes['G2']
    H, W = (G1.shape[0] // 4) * 4, (G1.shape[1] // 4) * 4
    G1, G2 = G1[:H, :W], G2[:H, :W]
    dy, dx = off['G2'][0] - off['G1'][0], off['G2'][1] - off['G1'][1]  # G2 position relative to G1, plane px
    G2s = frac_shift(
        G2, dy, dx
    )  # G2 resampled at the G1 positions: G2s(i, j) = G2 at G1-grid point (i, j) (noise stays independent of G1)
    w1, w2, w2s = dwt53(G1), dwt53(G2), dwt53(G2s)
    v1, v2, v2s = dwt53(w1['LL']), dwt53(w2['LL']), dwt53(w2s['LL'])  # level 1 (L1) from the LL bands
    t0, t1 = TILE_L0, TILE_L0 // 2
    # local means m (DN above black) on the L0 grid and the L1 grid, from the other green (independence)
    m0 = np.maximum(w2['LL'], 0.0)
    m0_1 = np.maximum(w1['LL'], 0.0)
    m1 = np.maximum(v2['LL'], 0.0)
    m1_1 = np.maximum(v1['LL'], 0.0)
    out = {}
    E0 = N0 = X0b0 = X0b1 = VX0 = 0.0
    E1 = N1 = X1 = VX1 = 0.0
    for k in ('HL', 'LH', 'HH'):
        g = BAND_GAIN2[k]
        q1 = qsteps.get(('G1', k), 0.0) if qsteps else 0.0
        q2 = qsteps.get(('G2', k), 0.0) if qsteps else 0.0
        va = (a * m0 + bd['G1']) * g  # noise variance of a G1 L0 coefficient (signal-dependent)
        vb = (a * m0_1 + bd['G2']) * g
        E0 = E0 + _tile_sums(0.5 * (w1[k] ** 2 + w2[k] ** 2), t0)
        N0 = N0 + _tile_sums(0.5 * (quant_noise_power(va, q1) + quant_noise_power(vb, q2)), t0)
        X0b0 = X0b0 + _tile_sums(w1[k] * w2[k], t0)
        X0b1 = X0b1 + _tile_sums(w1[k] * w2s[k], t0)
        VX0 = VX0 + _tile_sums(va * vb, t0)
        # L1: white-noise gain of the two-level filter (the LL band is not white, so the 1-D gains do not multiply)
        g1 = L1_GAIN2[k]
        va1 = (a * m1 + bd['G1']) * g1
        vb1 = (a * m1_1 + bd['G2']) * g1
        E1 = E1 + _tile_sums(0.5 * (v1[k] ** 2 + v2[k] ** 2), t1)
        N1 = N1 + _tile_sums(0.5 * (va1 + vb1), t1)
        X1 = X1 + _tile_sums(v1[k] * v2s[k], t1)
        VX1 = VX1 + _tile_sums(va1 * vb1, t1)
    nt = min(E0.shape[0], E1.shape[0]), min(E0.shape[1], E1.shape[1])
    cut = lambda x: x[: nt[0], : nt[1]]
    E0, N0, X0b0, X0b1, VX0, E1, N1, X1, VX1 = map(cut, (E0, N0, X0b0, X0b1, VX0, E1, N1, X1, VX1))
    llvar = cut(_tile_sums(w1['LL'] ** 2, t0) / t0**2 - (_tile_sums(w1['LL'], t0) / t0**2) ** 2)
    z1 = X1 / np.sqrt(np.maximum(VX1, 1e-9))
    z0 = X0b1 / np.sqrt(np.maximum(VX0, 1e-9))
    sel = z1 >= Z_SEL
    out['n_tiles'] = int(sel.sum())
    out['n_all'] = int(sel.size)
    out['z0_q75'] = float(np.percentile(z0, 75)) if z0.size else np.nan
    mtile = cut(_tile_sums(m0, t0) / t0**2)
    out['srel'] = float(np.median(np.sqrt(a * np.maximum(mtile, 1) + bd['G1']) / np.maximum(mtile, 1)))
    lg = lambda num, den: np.log10(np.maximum(num, 1e-3 * np.abs(den)) / np.maximum(den, 1e-9))
    if sel.any():
        ra = lg(E0 - N0, E1 - N1)[sel]
        rb0 = lg(X0b0, X1)[sel]
        rb1 = lg(X0b1, X1)[sel]
        fa = lg(E0 - N0, llvar * t0**2)[sel]
        out.update(
            a_q75=float(np.percentile(fa, 75)),
            c_auto_q75=float(np.percentile(ra, 75)),
            b0_q75=float(np.percentile(rb0, 75)),
            b1_q75=float(np.percentile(rb1, 75)),
            b1_q90=float(np.percentile(rb1, 90)),
            b1_tot=float(lg(X0b1[sel].sum(), X1[sel].sum())),
            b0_tot=float(lg(X0b0[sel].sum(), X1[sel].sum())),
            c_auto_tot=float(lg((E0 - N0)[sel].sum(), (E1 - N1)[sel].sum())),
            x0z_tot=float(X0b1[sel].sum() / math.sqrt(max(VX0[sel].sum(), 1e-9))),
        )
    else:
        for k in ('a_q75', 'c_auto_q75', 'b0_q75', 'b1_q75', 'b1_q90', 'b1_tot', 'b0_tot', 'c_auto_tot', 'x0z_tot'):
            out[k] = np.nan
    # whole-box sums without tile selection (noise-unbiased cross terms; area-weighted like RAW Detail) and a looser selection
    out['b1_all'] = float(lg(X0b1.sum(), X1.sum()))
    out['b0_all'] = float(lg(X0b0.sum(), X1.sum()))
    out['c_auto_all'] = float(lg((E0 - N0).sum(), (E1 - N1).sum()))
    out['z1_all'] = float(X1.sum() / math.sqrt(max(VX1.sum(), 1e-9)))
    out['z0_all'] = float(X0b1.sum() / math.sqrt(max(VX0.sum(), 1e-9)))
    s2 = z1 >= 2.0
    out['n_tiles2'] = int(s2.sum())
    out['b1_q75_z2'] = float(np.percentile(lg(X0b1, X1)[s2], 75)) if s2.any() else np.nan
    out['a_q75_z2'] = float(np.percentile(lg(E0 - N0, llvar * t0**2)[s2], 75)) if s2.any() else np.nan
    # pure-noise check value: auto excess over the whole box relative to its expectation (should be about 0 on flat areas)
    out['auto_excess_rel'] = float((E0.sum() - N0.sum()) / max(N0.sum(), 1e-9))
    return out


def _craw(plane, q):
    """simulate C-RAW on one plane: L0 high bands rounded to multiples of q (q 0: lossless)"""
    if q <= 0:
        return plane
    b = dwt53(plane)
    for k in ('HL', 'LH', 'HH'):
        b[k] = q * np.round(b[k] / q)
    return idwt53(b)


def test_finest(rng):
    """T4: scene of 12 random Gaussian-blurred steps (sigma s sensor px, contrast 3 green noise sd at ISO 6400 level 500
    DN), RGGB, Poisson-Gaussian noise at ISO 400 / 3200 / 12800 (R5 Mark II a, b), C-RAW quantisation of L0 (q 40 HL/LH,
    80 HH) on or off; finest-level readings, mean (sd) over 6 seeds. Pure noise rows: contrast 0."""
    H = W = 384
    offs = {'R': (0.0, -0.5), 'G1': (0.0, 0.0), 'G2': (0.5, -0.5), 'B': (0.5, 0.0)}
    keys = ('b1_q75', 'b1_tot', 'b0_tot', 'c_auto_q75', 'a_q75', 'n_tiles', 'auto_excess_rel', 'z0_q75')
    for iso, a, b in ((400, 1.05, 99.0), (3200, 8.4, 554.0), (12800, 34.0, 7807.0)):
        for craw in (False, True):
            for s in (0.0, 0.75, 1.5, 3.0):
                res = {k: [] for k in keys}
                for seed in range(6):
                    edges = [
                        (rng.uniform(0, np.pi), rng.uniform(-150, 150), rng.choice([-1.0, 1.0])) for _ in range(12)
                    ]
                    C = 0.0 if s == 0 else 120.0  # DN per edge on the green, the same scene at every ISO
                    ss = max(s, 0.5)

                    def fn(y, x, edges=edges, ss=ss):
                        v = 0.0
                        for th, d0, sg in edges:
                            v = v + sg * (
                                _erf(
                                    ((x - W / 2) * math.cos(th) + (y - H / 2) * math.sin(th) - d0) / (ss * math.sqrt(2))
                                )
                            )
                        return 0.5 * v  # in [-6, 6]

                    levels = {0: (500.0, C / 2.0), 1: (1000.0, C), 2: (620.0, C / 1.6)}
                    mos, _, ph = _mosaic_scene(fn, H, W, {}, levels, a, b, rng)
                    pl = {'R': mos[0::2, 0::2], 'G1': mos[0::2, 1::2], 'G2': mos[1::2, 0::2], 'B': mos[1::2, 1::2]}
                    qs = {}
                    if craw:
                        pl = {k: _craw(v, 40.0) for k, v in pl.items()}  # one step for all bands (simplification)
                        qs = {(nm, k): 40.0 for nm in ('G1', 'G2') for k in ('HL', 'LH', 'HH')}
                    f = finest_level_features(pl, offs, a, {k: b for k in pl}, qsteps=qs)
                    for k in keys:
                        res[k].append(f[k])
                line = f'T4 ISO {iso:5d} {"C-RAW" if craw else "lossless":8s} s {s:4.2f}:'
                for k in keys:
                    v = np.array(res[k], float)
                    line += f' {k} {np.nanmean(v):+.2f}({np.nanstd(v):.2f})'
                print(line)


if __name__ == '__main__' and '--test-finest' in sys.argv:
    test_finest(np.random.default_rng(7))
