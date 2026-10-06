# THROWAWAY research prototype (RAW Detail v2 spike, 2026-10-06). Not runtime code: nothing under field/, the viewer
# or sharplib imports it, and its constants are not versioned. Numpy only.
"""RAW Detail v2: RAW-only sharpness features that noise cannot push toward "sharp".

One decode (the rows the Noise Gate already reads, from column 0, box excluded for the noise part) feeds four parts:

  1. noise      per-frame gain a and read variance b of var = a * mean + b. a: quincunx G1 residual on 64 px tiles of
                the band rows outside the AF box (box +- 64 px excluded), 25th percentile per mean bin with the
                chi-square correction, b fixed to the Dark Strip; the per-frame a is meant to be pooled by median
                over a folder per (camera model, ISO) (pool_noise); b stays per frame. The noise is not white in
                the high band (PSD 0.84-0.89 of white at high ISO on the R5 Mark II), so the high-band noise level
                is scaled by a measured factor NF (spectral high-band over quincunx variance). No NOISE_A table.
  2. G1xG2      cross-spectrum of the two green planes (zero-filled at their true positions = plane FFTs with the
                half-pixel phase), Hann, the fx = 0 and fy = 0 lines dropped (+- 1 bin), noise variance per cell
                from (a, b), z corrected for the Hann cell correlation (HANN_*, calibrated on white noise).
  3. Tile Ratio T64 hop 32 tiles selected by REF-band coherence (never the high band); pooled high/REF ratio.
  4. Blur Radius profile-likelihood fit of sigma (and beta) on the fine bins, the Dark Strip floor subtracted.

Entry points: prepare(path, box) (decode, once), compute(bundle, a=None, nf=None) (numpy only, used by the
synthetic tests too), features_v2(path, box, ...) (both, plus the v1 values of the same window).
"""

import math, os, time
import numpy as np

# ---- constants ------------------------------------------------------------------------------------------------
FINE = 0.0125  # fine radial bin width, cycles per sensor px
FEDGES = np.arange(FINE, 0.25 + 1e-9, FINE)  # 0.0125 ... 0.25 (20 bins)
FC = 0.5 * (FEDGES[:-1] + FEDGES[1:])  # bin centres
REF_BINS = (4, 5, 6, 7)  # 0.05-0.10
HI_BINS = (12, 13, 14, 15, 16, 17, 18)  # 0.15-0.2375 ... see B2_BINS
B2_BINS = tuple(range(12, 19))  # 0.15-0.2375 (19 bins in FEDGES: 0..18); the last bin 0.2375-0.25 is B2 too
B2_BINS = tuple(range(12, 19))
Z_HI_BINS = tuple(range(9, 19))  # 0.125-0.25: the evidence gate of the blur fit
AXIS_BINS = 1  # cells within this many bins of fx = 0 or fy = 0 are dropped
TILE = 64  # tile size, sensor px
HOP = 32
TILE_Z_SEL = 3.0  # REF-band z a tile needs to be selected
Z_DET = 3.0  # z_REF and z_B2 needed for the state "detail"
PRIOR_R, PRIOR_VAR, WIDE_SD, Z_FLOOR = -1.5, 0.25, 1.0, 0.3  # as v1, and the sd reported when nothing is known
NOISE_TILE = 64  # noise estimator tile, sensor px
NOISE_BINS = 16
NOISE_Q = 0.25
NOISE_Q_CORR = 0.970  # q25 of a 1023-sample variance over its mean (review 2)
NOISE_QUINC = 1.25  # var(D2) / 1.25 = noise variance for white noise
NOISE_BOX_EXCL = 64  # px around the AF box left out of the noise tiles
NF_DEFAULT = 0.88  # high-band noise PSD over white, R5 Mark II at ISO >= 2000 (review 2)
NF_MIN_TILES = 150
M_MIN = 20.0  # DN, tiles darker than this carry no gain information
SIG = np.arange(0.0, 8.0001, 0.1)  # blur sigma grid (px)
BETA = np.arange(0.5, 4.5001, 0.2)  # scene slope grid
SIGMA_GATE_Z = 5.0  # evidence (z over 0.125-0.25) a "measured" blur needs
SIGMA_MAX_WIDTH = 1.5
SIGMA_LB_MIN = 0.75  # a lower bound this large is reported as such, else "unknown"
LAMBDA = 0.55e-3  # mm, diffraction wavelength

# Hann cell-correlation corrections: sd of the z statistic on white noise, so z / HANN is N(0, 1). Filled by
# calibrate_hann() on white-noise simulations (test_rawdetail_v2.py prints and checks them).
HANN = dict(ref=1.90, b2=1.90, fine=1.80, tile_ref=1.70, tile_b2=1.70, pool=1.92)  # measured: test_rawdetail_v2.py


# ---- planes and spectra ----------------------------------------------------------------------------------------
def plane_offsets(ph, origin=(0, 0)):
    """(row, col) offsets of R, G1, G2, B inside a mosaic whose first pixel is sensor `origin` (as field.rawfeat)"""
    ph = np.asarray(ph).reshape(2, 2)
    x0, y0 = origin
    loc = np.empty((2, 2), int)
    for r in range(2):
        for c in range(2):
            loc[r, c] = ph[(r + y0) % 2, (c + x0) % 2]
    rr, rc = [(r, c) for r in range(2) for c in range(2) if loc[r, c] == 0][0]
    return (rr, rc), (rr, 1 - rc), (1 - rr, rc), (1 - rr, 1 - rc)


def split(win, offs, black):
    """the four planes (R, G1, G2, B) of a mosaic, black subtracted, float32, and the plane means"""
    img = np.asarray(win)
    H, W = img.shape
    H -= H % 2
    W -= W % 2
    blk = np.broadcast_to(np.asarray(black, np.float32), (4,))
    pl = [img[:H, :W][r::2, c::2].astype(np.float32) - blk[k] for k, (r, c) in enumerate(offs)]
    return pl, [float(p.mean()) for p in pl]


_cache = {}


def _cells(h, w):
    """per rfft2 cell of an h x w plane: fy, fx (cycles per sensor px), the fine bin (-1 outside), Hermitian weight.
    A plane FFT cell at plane frequency f_p is the zero-filled full-grid cell at f_p / 2; radius < 0.25 per sensor
    px is exactly one plane period, so each cell appears once. Axes (|cell| <= AXIS_BINS on fx or fy) get bin -1."""
    key = (h, w)
    c = _cache.get(key)
    if c is None:
        fyp = np.fft.fftfreq(h)[:, None]
        fxp = np.fft.rfftfreq(w)[None, :]
        fy, fx = fyp / 2, fxp / 2
        fr = np.hypot(fx, fy)
        fr = np.broadcast_to(fr, (h, w // 2 + 1))
        idx = np.searchsorted(FEDGES, fr, side='right') - 1
        ok = (fr >= FEDGES[0]) & (fr < FEDGES[-1])
        ix = np.abs(np.broadcast_to(np.arange(w // 2 + 1)[None, :], idx.shape))
        iy = np.minimum(np.arange(h), h - np.arange(h))[:, None] * np.ones((1, w // 2 + 1), int)
        ok &= (ix > AXIS_BINS) & (iy > AXIS_BINS)
        idx = np.where(ok, idx, -1)
        wt = np.full(idx.shape, 2.0)
        wt[:, 0] = 1.0
        if w % 2 == 0:
            wt[:, -1] = 1.0
        c = (np.broadcast_to(fy, idx.shape).copy(), np.broadcast_to(fx, idx.shape).copy(), idx, wt)
        if len(_cache) > 64:
            _cache.clear()
        _cache[key] = c
    return c


def _phase(offs, fy, fx):
    """exp(-2 pi i (fy dr + fx dc)): turns P1 conj P2 (plane FFTs) into F1 conj F2 of the zero-filled planes"""
    (r1, c1), (r2, c2) = offs[1], offs[2]
    return np.exp(-2j * np.pi * (fy * (r1 - r2) + fx * (c1 - c2)))


def _hann_planes(H, W, offs):
    """Hann window of the H x W mosaic sampled at the G1 and G2 plane positions"""
    w = np.outer(np.hanning(H), np.hanning(W)).astype(np.float32)
    return [w[r::2, c::2] for r, c in (offs[1], offs[2])]


def g1g2_spectrum(g1, g2, offs, wins=None, win_full=None):
    """cross-spectrum cells of two zero-filled green planes.

    g1, g2: plane arrays (plane means removed by the caller). Returns dict: cells (the real part of F1 conj F2 on
    every used cell), idx (fine bin per used cell), wt (Hermitian weights), e1, e2 (sum of the window squared over
    each plane's samples: E|F_p|^2 = noise variance x e_p), shape."""
    h, w = g1.shape
    H, W = 2 * h, 2 * w
    if wins is None:
        wins = _hann_planes(H, W, offs)
    fy, fx, idx, wt = _cells(h, w)
    sel = idx >= 0
    P1 = np.fft.rfft2(g1 * wins[0])
    P2 = np.fft.rfft2(g2 * wins[1])
    x = (P1 * np.conj(P2) * _phase(offs, fy, fx)).real
    return dict(
        x=x[sel],
        idx=idx[sel],
        wt=wt[sel],
        e1=float((wins[0] ** 2).sum()),
        e2=float((wins[1] ** 2).sum()),
        p1=(np.abs(P1) ** 2)[sel],
        p2=(np.abs(P2) ** 2)[sel],
    )


def fine_sums(sp):
    """per fine bin: sum of w x (sx), sum w (n), sum w^2 (n2)"""
    nb = len(FEDGES) - 1
    i, w = sp['idx'], sp['wt']
    return (
        np.bincount(i, weights=sp['x'] * w, minlength=nb),
        np.bincount(i, weights=w, minlength=nb),
        np.bincount(i, weights=w * w, minlength=nb),
    )


# ---- noise (component 1) ---------------------------------------------------------------------------------------
def _tiles(a, t):
    """non-overlapping t x t blocks of a 2-D array as (n, t, t)"""
    h, w = a.shape
    a = a[: h - h % t, : w - w % t]
    return a.reshape(a.shape[0] // t, t, a.shape[1] // t, t).swapaxes(1, 2).reshape(-1, t, t)


def quincunx_residual(g1, g2, offs):
    """D2 = G1 - mean of its four diagonal G2 neighbours on the plane grid (interior only) and the matching G1 / G2
    interior; geometry from the plane offsets (G1 at (rr, 1 - rc), G2 at (1 - rr, rc))."""
    rr, rc = offs[1][0], offs[2][1]
    h, w = g1.shape
    ds = (rr - 1, rr)
    dj = (-rc, 1 - rc)
    acc = 0
    for a in ds:
        for b in dj:
            acc = acc + g2[1 + a : h - 1 + a, 1 + b : w - 1 + b]
    return g1[1:-1, 1:-1] - acc / 4, g1[1:-1, 1:-1]


def noise_tiles(g1, g2, offs, excl=None, white=None):
    """tile statistics of a band: arrays (mean, var) over non-overlapping NOISE_TILE sensor px tiles, with the
    quincunx noise variance var(D2) / 1.25 and the mean of G1 (black subtracted). excl: (x0, y0, x1, y1) in plane
    px of g1 to leave out; white: tiles with a mean above 0.6 of it are dropped. Returns (mean, var, tile index
    (ti, tj) of each, the G1 tiles)."""
    d2, g = quincunx_residual(g1, g2, offs)
    t = NOISE_TILE // 2
    D, G = _tiles(d2, t), _tiles(g, t)
    nj = d2.shape[1] // t
    ti, tj = np.divmod(np.arange(len(D)), nj)
    m = G.mean((1, 2))
    v = D.var((1, 2)) / NOISE_QUINC
    ok = m > M_MIN
    if white:
        ok &= m < 0.6 * white
    if excl is not None:
        x0, y0, x1, y1 = excl
        # tile (ti, tj) covers plane px [tj t + 1, (tj + 1) t + 1) in g1 coordinates (interior shift 1)
        hit = ((tj + 1) * t + 1 > x0) & (tj * t + 1 < x1) & ((ti + 1) * t + 1 > y0) & (ti * t + 1 < y1)
        ok &= ~hit
    return m[ok], v[ok], (ti[ok], tj[ok])


def fit_gain(m, v, b):
    """a of var = a m + b with b fixed: 25th percentile of the tile variances in NOISE_BINS log-spaced mean bins
    (chi-square corrected), then a weighted least squares through the origin on (m, v - b). Returns (a, n bins)"""
    if len(m) < 30:
        return float('nan'), 0
    edges = np.geomspace(max(m.min(), M_MIN), m.max() * 1.0001 + 1e-6, NOISE_BINS + 1)
    k = np.clip(np.searchsorted(edges, m, side='right') - 1, 0, NOISE_BINS - 1)
    num = den = 0.0
    nb = 0
    for j in range(NOISE_BINS):
        s = k == j
        if s.sum() < 8:
            continue
        q = np.quantile(v[s], NOISE_Q) / NOISE_Q_CORR
        mm = float(np.median(m[s]))
        w = 1.0 / max(q, 1e-6) ** 2
        num += w * mm * (q - b)
        den += w * mm * mm
        nb += 1
    if nb == 0 or den <= 0:
        return float('nan'), 0
    return float(max(num / den, 0.0)), nb


def band_hi_power(g1, offs, tiles_idx, t=NOISE_TILE // 2):
    """per tile (the same non-overlapping blocks as noise_tiles' G1 interior blocks) mean |F(G1)|^2 in the high band
    (plane 0.3-0.5 cyc = 0.15-0.25 per sensor px), Hann, in variance units (a white tile of variance s gives s)"""
    G = _tiles(g1[1:-1, 1:-1], t)
    nj = (g1.shape[1] - 2) // t
    sel = tiles_idx[0] * nj + tiles_idx[1]
    G = G[sel]
    G = G - G.mean((1, 2), keepdims=True)
    win = np.outer(np.hanning(t), np.hanning(t)).astype(np.float32)
    F = np.abs(np.fft.rfft2(G * win)) ** 2
    key = ('hi', t)
    mk = _cache.get(key)
    if mk is None:
        fy = np.fft.fftfreq(t)[:, None]
        fx = np.fft.rfftfreq(t)[None, :]
        fr = np.hypot(fx, fy)
        wt = np.full(fr.shape, 2.0)
        wt[:, 0] = 1.0
        mk = ((fr >= 0.3) & (fr < 0.5)) * wt
        mk = mk / (mk.sum() * float((win**2).sum()))
        _cache[key] = mk
    return (F * mk).sum((1, 2)) * (mk.sum() * float((win**2).sum()))  # = weighted mean power / sum w^2


def nf_factor(m, v, hi):
    """high-band noise PSD over the white level implied by the variance: median over mean bins of
    q25(hi) / q25(v), divided by NF_WHITE (the same ratio on white noise, measured by calibrate_nf)"""
    if len(m) < NF_MIN_TILES:
        return float('nan')
    edges = np.geomspace(max(m.min(), M_MIN), m.max() * 1.0001 + 1e-6, NOISE_BINS + 1)
    k = np.clip(np.searchsorted(edges, m, side='right') - 1, 0, NOISE_BINS - 1)
    r = []
    for j in range(NOISE_BINS):
        s = k == j
        if s.sum() >= 12:
            r.append(np.quantile(hi[s], NOISE_Q) / max(np.quantile(v[s], NOISE_Q), 1e-9))
    return float(np.median(r) / NF_WHITE) if r else float('nan')


NF_WHITE = 0.95  # q25(high-band power) / q25(quincunx variance) on white noise (calibrated, 1176 tiles)


def pool_key(model, iso, b):
    """the pooling key of a frame: (camera model, ISO, shutter mode, bit depth) of its prepared bundle"""
    return (model, iso, b.get('shutter'), b.get('nbits'))


def pool_noise(items, keyf=None):
    """median per key (pool_key) of the per-frame gains. items: iterable of (key, a, nf); returns {key: (a, nf, n)}"""
    g = {}
    for k, a, nf in items:
        g.setdefault(k, []).append((a, nf))
    out = {}
    for k, v in g.items():
        a = np.array([x[0] for x in v], float)
        f = np.array([x[1] for x in v], float)
        out[k] = (
            float(np.nanmedian(a)) if np.isfinite(a).any() else float('nan'),
            float(np.nanmedian(f)) if np.isfinite(f).any() else float('nan'),
            len(v),
        )
    return out


def noise_nf(nf, iso=None):
    """the high-band factor to use: the pooled value, else NF_DEFAULT"""
    return nf if nf is not None and np.isfinite(nf) else NF_DEFAULT


# ---- the feature computation (components 2-4) ------------------------------------------------------------------
def _nvar(a, mean, b, nf=1.0):
    """noise variance per sample of a plane of mean `mean` (DN above black)"""
    return (a * max(mean, 0.0) + b) * nf


def _nf_of_f(f, nf):
    """high-band scaling of the noise level at radial frequency f: 1 up to 0.10, nf from 0.15, linear between"""
    return np.interp(f, (0.10, 0.15), (1.0, nf))


def zband(sx, n, n2, var0, bins, fac):
    """z of a band: sum over bins of the weighted cross sums over sqrt(sum of per-bin variance), corrected by fac.
    var0: per-bin per-cell noise variance of the cross (array over fine bins)"""
    b = list(bins)
    s = float(sx[b].sum())
    sd = math.sqrt(max(float((n2[b] * var0[b]).sum()), 1e-30))
    return s, s / sd / fac, sd * fac


def tile_stats(g1, g2, offs, a, b1, b2, nf, which=('ref', 'hi')):
    """T64 hop-32 G1xG2 tiles of the planes (means NOT removed: the per-tile mean is removed here).
    Returns dict of per-tile arrays: c_ref, c_hi (band sums of w Re(F1 conj F2)), v_ref, v_hi (their noise
    variance under the model, before the Hann factor), mean (of G), plus the tile origin (plane px)."""
    t = TILE // 2
    hop = HOP // 2
    h, w = g1.shape
    if h < t or w < t:
        return None
    from numpy.lib.stride_tricks import sliding_window_view as swv

    V1 = swv(g1, (t, t))[::hop, ::hop]
    V2 = swv(g2, (t, t))[::hop, ::hop]
    ni, nj = V1.shape[:2]
    V1 = V1.reshape(-1, t, t)
    V2 = V2.reshape(-1, t, t)
    wins = _hann_planes(TILE, TILE, offs)
    fy, fx, idx, wt = _cells(t, t)
    ph = _phase(offs, fy, fx)
    e1, e2 = float((wins[0] ** 2).sum()), float((wins[1] ** 2).sum())
    mref = np.isin(idx, REF_BINS)
    mhi = np.isin(idx, B2_BINS)
    out = dict(c_ref=[], c_hi=[], m=[], ti=[], tj=[])
    for s in range(0, len(V1), 512):
        A = V1[s : s + 512]
        B = V2[s : s + 512]
        ma, mb = A.mean((1, 2)), B.mean((1, 2))
        P1 = np.fft.rfft2((A - ma[:, None, None]) * wins[0])
        P2 = np.fft.rfft2((B - mb[:, None, None]) * wins[1])
        x = (P1 * np.conj(P2) * ph).real * wt
        out['c_ref'].append(x[:, mref].sum(1))
        out['c_hi'].append(x[:, mhi].sum(1))
        out['m'].append(0.5 * (ma + mb))
    for k in ('c_ref', 'c_hi', 'm'):
        out[k] = np.concatenate(out[k])
    k = np.arange(len(out['m']))
    out['ti'], out['tj'] = np.divmod(k, nj)
    out['mask_ref'], out['mask_hi'], out['wt'], out['e'] = mref, mhi, wt, (e1, e2)
    # model noise variance of one tile's band sum: sum w^2 x N1 N2 e1 e2 / 2
    n1 = a * np.maximum(out['m'], 0) + b1
    n2 = a * np.maximum(out['m'], 0) + b2
    c = 0.5 * n1 * n2 * e1 * e2
    out['v_ref'] = c * float((wt[mref] ** 2).sum())
    out['v_hi'] = c * nf * nf * float((wt[mhi] ** 2).sum())
    return out


def _fit_sigma(C, nw, n2w, f, s2, N1, N2, kappa, floor, floor_var):
    """profile likelihood grid fit of C_k = A f^-beta s2 exp(-4 pi^2 sigma^2 f^2) per fine bin (mean cross per cell).

    nw, n2w: per bin sum w and sum w^2; N1, N2: per-bin noise power per cell of the two planes (E|F|^2); kappa:
    Hann variance factor; floor/floor_var: Dark Strip floor (subtracted) and its variance. Returns dict."""
    C = C - floor
    neff = np.maximum(nw * nw / np.maximum(n2w, 1e-9) / kappa, 1.0)
    shape = (
        (f[None, None, :] ** -BETA[None, :, None])
        * s2[None, None, :]
        * np.exp(-4 * np.pi**2 * SIG[:, None, None] ** 2 * f[None, None, :] ** 2)
    )
    var0 = N1 * N2 / 2 / neff + floor_var
    w = 1 / var0
    A = np.maximum((shape * C * w).sum(-1) / np.maximum((shape**2 * w).sum(-1), 1e-30), 0)
    for _ in range(2):
        mod = A[..., None] * shape
        var = ((mod + N1) * (mod + N2) + mod**2) / 2 / neff + floor_var
        w = 1 / var
        A = np.maximum((shape * C * w).sum(-1) / np.maximum((shape**2 * w).sum(-1), 1e-30), 0)
    mod = A[..., None] * shape
    var = ((mod + N1) * (mod + N2) + mod**2) / 2 / neff + floor_var
    chi = (((C - mod) ** 2) / var).sum(-1) + np.log(var).sum(-1)
    prof = chi.min(1)
    i = int(prof.argmin())
    j = int(chi[i].argmin())
    pure = float((((C - mod[i, j]) ** 2) / var[i, j]).sum())
    infl = max(1.0, pure / max(len(f) - 3, 1))
    ok = prof - prof[i] < 3.84 * infl
    return dict(
        sigma=float(SIG[i]),
        lo=float(SIG[ok].min()),
        hi=float(SIG[ok].max()),
        beta=float(BETA[j]),
        infl=infl,
        at_edge=bool(SIG[ok].max() >= SIG[-1] - 1e-9),
    )


def sys_mtf2(f, pitch_um=None, fnum=None):
    """squared system MTF known before the fit: pixel aperture sinc(f), and diffraction at fnum when the pitch is known"""
    m = np.sinc(f) ** 2
    if pitch_um and fnum and pitch_um > 0:
        v = np.clip(f / (pitch_um * 1e-3) * LAMBDA * fnum, 0, 1)
        md = 2 / np.pi * (np.arccos(v) - v * np.sqrt(1 - v * v))
        m = m * md**2
    return m


def strip_floor(strip, ph, origin, black, obv):
    """G1xG2 cross-spectrum density of a Dark Strip per fine bin: (mean cross per cell / sqrt(e1 e2), its variance
    in the same units, from the strip's own cell counts and Hann factor). None for a missing strip."""
    if strip is None:
        return None
    offs = plane_offsets(ph, origin)
    pl, _ = split(strip, offs, black)
    g1 = pl[1] - pl[1].mean()
    g2 = pl[2] - pl[2].mean()
    h, w = g1.shape
    if h < 8 or w < 8:
        return None
    sp = g1g2_spectrum(g1, g2, offs)
    sx, n, n2 = fine_sums(sp)
    dens = sx / np.maximum(n, 1) / math.sqrt(sp['e1'] * sp['e2'])
    v1, v2 = float(obv[1]), float(obv[2])  # the white read-noise variances, not the raw variance (slow structure)
    var = 0.5 * v1 * v2 * HANN['fine'] ** 2 * n2 / np.maximum(n, 1) ** 2
    return dens, var


def compute(bundle, a=None, nf=None, floor=True):
    """all v2 features of a prepared window.

    bundle: dict(win, ph, black (R, G1, G2, B), obv (4 variances), origin, iso, strip (Dark Strip mosaic or None),
    strip_origin, fnum, pitch_um, a_frame, nf_frame). a: gain to use (a pooled value), else the frame's own; nf:
    high-band noise factor (None: the frame's own, else NF_DEFAULT). Returns a dict of features."""
    t0 = time.perf_counter()
    win, ph = bundle['win'], bundle['ph']
    origin = bundle.get('origin', (0, 0))
    offs = plane_offsets(ph, origin)
    pl, means = split(win, offs, bundle['black'])
    H2, W2 = pl[1].shape
    obv = list(bundle['obv'])
    b1, b2 = obv[1], obv[2]
    a_used = a if a is not None and np.isfinite(a) else bundle.get('a_frame', float('nan'))
    a_src = 'given' if (a is not None and np.isfinite(a)) else 'frame'
    if not np.isfinite(a_used):
        a_used, a_src = 0.0, 'none'
    nfv = nf if nf is not None and np.isfinite(nf) else bundle.get('nf_frame', float('nan'))
    nfv = noise_nf(nfv)
    g1 = pl[1] - means[1]
    g2 = pl[2] - means[2]
    out = dict(
        noise_a=a_used,
        noise_a_src=a_src,
        noise_b=0.5 * (b1 + b2),
        noise_nf=nfv,
        noise_a_iso=a_used / (bundle['iso'] / 1000.0) if bundle.get('iso') else float('nan'),
    )
    t1 = time.perf_counter()
    # ---- G1xG2 cross-spectrum of the window
    sp = g1g2_spectrum(g1, g2, offs)
    sx, n, n2 = fine_sums(sp)
    N1 = _nvar(a_used, means[1], b1) * sp['e1'] * _nf_of_f(FC, nfv)  # E|F1|^2 per cell at each bin
    N2 = _nvar(a_used, means[2], b2) * sp['e2'] * _nf_of_f(FC, nfv)
    var0 = N1 * N2 / 2  # per-cell variance of the cross
    sR, zR, sdR = zband(sx, n, n2, var0, REF_BINS, HANN['ref'])
    sB, zB, sdB = zband(sx, n, n2, var0, B2_BINS, HANN['b2'])
    r2 = float(np.log10(max(sB, 1e-3 * abs(sR)) / sR)) if sR > 0 else float('nan')
    state = 'nodetail' if zR < Z_DET else ('detail' if zB >= Z_DET else 'lowsnr')
    if state == 'lowsnr' and sR > 0:
        r2_ub = float(np.log10(max(sB + 2 * sdB, 1e-3 * sR) / sR))
    else:
        r2_ub = float('nan')
    v = (1 / max(zB, Z_FLOOR) ** 2 + 1 / max(zR, Z_FLOOR) ** 2) / np.log(10) ** 2
    rhat = r2 if np.isfinite(r2) else -3.0
    if state == 'nodetail':
        post, psd = PRIOR_R, WIDE_SD
    else:
        post = float((rhat / v + PRIOR_R / PRIOR_VAR) / (1 / v + 1 / PRIOR_VAR))
        psd = float(math.sqrt(1 / (1 / v + 1 / PRIOR_VAR)))
    out.update(
        z_REF=zR,
        z_B2=zB,
        S_REF=sR,
        S_B2=sB,
        r2=r2,
        r2_ub=r2_ub,
        state=state,
        r2post_v2=post,
        r2post_v2_sd=psd,
        H=2 * H2,
        W=2 * W2,
    )
    t2 = time.perf_counter()
    # ---- tiles
    ts = tile_stats(g1 + means[1], g2 + means[2], offs, a_used, b1, b2, nfv)
    if ts is None or len(ts['m']) == 0:
        out.update(raw_tr2=float('nan'), raw_tz=float('nan'), raw_tn=0, raw_tt=0)
    else:
        zt = ts['c_ref'] / np.sqrt(np.maximum(ts['v_ref'], 1e-30)) / HANN['tile_ref']
        sel = zt > TILE_Z_SEL
        nsel = int(sel.sum())
        if nsel:
            cr, ch = float(ts['c_ref'][sel].sum()), float(ts['c_hi'][sel].sum())
            tr2 = float(np.log10(max(ch, 1e-3 * cr) / cr)) if cr > 0 else float('nan')
            tz = ch / math.sqrt(float(ts['v_hi'][sel].sum())) / HANN['pool']
        else:
            tr2 = tz = float('nan')
        out.update(
            raw_tr2=tr2,
            raw_tz=float(tz),
            raw_tn=nsel,
            raw_tt=len(zt),
            _tile=dict(ti=ts['ti'], tj=ts['tj'], zt=zt, c_hi=ts['c_hi'], c_ref=ts['c_ref']),
        )
    t3 = time.perf_counter()
    # ---- blur fit
    f_dens = np.zeros(len(FC))
    f_var = np.zeros(len(FC))
    if floor and bundle.get('strip') is not None:
        sf = strip_floor(bundle['strip'], ph, bundle.get('strip_origin', origin), bundle['black'], obv)
        if sf is not None:
            scale = math.sqrt(sp['e1'] * sp['e2'])
            f_dens, f_var = sf[0] * scale, sf[1] * scale * scale
    Cb = sx / np.maximum(n, 1)
    s2 = sys_mtf2(FC, bundle.get('pitch_um'), bundle.get('fnum'))
    kap = HANN['fine'] ** 2
    fit = _fit_sigma(Cb, n, n2, FC, s2, N1, N2, kap, f_dens, f_var)
    zg = list(Z_HI_BINS)
    sdh = np.sqrt(
        np.maximum(((n[zg] / np.maximum(n[zg], 1)) ** 2 * 0 + n2[zg] * var0[zg] * kap), 1e-30)
        + (n[zg] ** 2) * f_var[zg]
    )
    z_hi = float(((sx[zg] - n[zg] * f_dens[zg]).sum()) / math.sqrt(float((sdh**2).sum())))
    if zR < Z_DET:
        sst = 'unknown'
    elif z_hi >= SIGMA_GATE_Z and not fit['at_edge'] and fit['hi'] - fit['lo'] <= SIGMA_MAX_WIDTH:
        sst = 'measured'
    elif fit['lo'] >= SIGMA_LB_MIN:
        sst = 'lowerbound'
    else:
        sst = 'unknown'
    out.update(
        raw_sigma=fit['sigma'],
        raw_sigma_lo=fit['lo'],
        raw_sigma_hi=fit['hi'],
        raw_beta=fit['beta'],
        raw_sigma_state=sst,
        raw_z_hi=z_hi,
    )
    t4 = time.perf_counter()
    out['ms'] = dict(noise_apply=1e3 * (t1 - t0), cross=1e3 * (t2 - t1), tiles=1e3 * (t3 - t2), fit=1e3 * (t4 - t3))
    return out


# ---- decode and noise estimate ---------------------------------------------------------------------------------
def prepare(path, box, fnum=None, diag=None):
    """decode the AF box window, the Dark Strip and the band rows once (the read rawgate.features does), and estimate
    the frame's noise (a, nf) on the band rows outside the box. Returns a bundle for compute()."""
    from field import rawcrop, rawfeat, rawfeat_cpp, optics

    t0 = time.perf_counter()
    inf = rawcrop.info(path, measure=False)
    W, H = inf['sensor']
    (sx0, sy0, sx1, sy1), (oy0, oy1) = rawfeat_cpp.box_window(box, inf['crop'][0], inf['crop'][1], W, H)
    tm, lm = inf['ob_extra']['margins']
    by0, by1 = rawfeat.band_rows(oy0, oy1, tm, H)
    X1 = max(sx1, lm + rawfeat.OB_SCAN_PAST + 1) + 1 & ~1
    m = rawcrop.sensor(path, 0, by0, X1, by1)
    ob, blk, note, _ = rawfeat.measure_rows(m, by0, path, lm, inf['ph'], inf['ob_extra']['tag_black'])
    if ob is None:
        raise RuntimeError('no optical-black strip: ' + str(note))
    o0, o1 = ob
    black = (float(blk[0]), float(blk[1]), float(blk[3]), float(blk[2]))
    t1 = time.perf_counter()
    mm = m[oy0 - by0 : oy1 - by0]
    win = mm[sy0 - oy0 : sy1 - oy0, sx0:sx1]
    strip = mm[:, o0:o1]
    obv = rawfeat.ob_variances(strip, inf['ph'], (o0, oy0))
    pitch = None
    if diag:
        pitch = optics.pitch_from_diag(diag, W, H)
    b = dict(
        win=np.ascontiguousarray(win),
        ph=inf['ph'],
        black=black,
        obv=obv,
        origin=(sx0, sy0),
        iso=inf['iso'],
        strip=np.ascontiguousarray(strip),
        strip_origin=(o0, oy0),
        fnum=fnum,
        pitch_um=pitch,
        white=inf['white'],
        path=str(path),
        box=tuple(box),
        sensor=(W, H),
        crop=inf['crop'],
        ms_decode=1e3 * (t1 - t0),
    )
    # noise on the band rows (columns from the left margin), the box and 64 px around it excluded
    xa = (lm + 2) & ~1
    band = m[:, xa:]
    boff = (xa, by0)
    offs = plane_offsets(inf['ph'], boff)
    pl, _ = split(band, offs, black)
    ex = (
        (sx0 + (box[0] - box[0]) - NOISE_BOX_EXCL - xa) // 2,
        (sy0 - NOISE_BOX_EXCL - by0) // 2,
        (sx1 + NOISE_BOX_EXCL - xa) // 2,
        (sy1 + NOISE_BOX_EXCL - by0) // 2,
    )
    t2 = time.perf_counter()
    mt, vt, ti = noise_tiles(pl[1], pl[2], offs, excl=ex, white=inf['white'] - black[1])
    bgr = 0.5 * (obv[1] + obv[2])
    a, nb = fit_gain(mt, vt, bgr)
    nfr = float('nan')
    if len(mt) >= NF_MIN_TILES:
        hi = band_hi_power(pl[1], offs, ti)
        nfr = nf_factor(mt, vt, hi)
    # pool key parts: shutter mode (Canon FileInfo 0x0093 index 23, 'ShutterMode', read by field.fastmeta) and the bit depth
    # of the decoder's white level (16383 -> 14, 4095 -> 12)
    try:
        from field import cr3, fastmeta

        shutter = fastmeta.meta(cr3.read_head(path)).get('ShutterMode')
    except Exception:
        shutter = None
    nbits = int(math.ceil(math.log2(float(inf['white']) + 1)))
    rng_dn = float(inf['white']) - black[1]
    b.update(
        a_frame=a,
        nf_frame=nfr,
        noise_tiles=len(mt),
        noise_bins=nb,
        shutter=shutter,
        nbits=nbits,
        a_norm=a / rng_dn * 1e4 if np.isfinite(a) else float('nan'),
    )  # a per 1e4 of the usable range
    b['ms_noise'] = 1e3 * (time.perf_counter() - t2)
    return b


def v1_values(bundle, threads=1):
    """the v1 features (lum_r2post, lum_z2_log10, z_B2, z_REF) of the bundle's window, as rawgate.features computes them"""
    from field import rawfeat_cpp

    t0 = time.perf_counter()
    f = rawfeat_cpp.lum_features(
        bundle['win'],
        bundle['ph'],
        bundle['black'],
        bundle['obv'],
        bundle['iso'],
        origin=bundle.get('origin', (0, 0)),
        threads=threads,
    )
    return dict(
        lum_r2post=float(f['lum_r2post']),
        lum_z2_log10=float(f['lum_z2_log10']),
        v1_z_B2=float(f['z_B2']),
        v1_z_REF=float(f['z_REF']),
        ms_v1=1e3 * (time.perf_counter() - t0),
    )


def features_v2(path, box, iso=None, fnum=None, diag=None, a=None, nf=None):
    """v2 and v1 features of the AF box (x0, y0, x1, y1 in embedded-JPEG px) of a CR3, from one decode.
    a, nf: pooled noise values (pool_noise), else the frame's own estimate. Returns one flat dict."""
    b = prepare(path, box, fnum=fnum, diag=diag)
    if iso:
        b['iso'] = iso
    out = compute(b, a=a, nf=nf)
    out.update(v1_values(b))
    out['ms'].update(decode=b['ms_decode'], noise=b['ms_noise'])
    return out
