# PROTOTYPE, not runtime code (eagle, 2026-10-07). Numpy only. Reads CR3 files read only, through field.rawcrop.
"""Per-frame RAW noise model: var(DN^2) = a * m + b_k (+ c * m^2), estimated on one frame.

Quantities (all in raw DN of the 14-bit mosaic, black subtracted; "plane px" = one Bayer-plane sample = 2 sensor px):

    m      mean signal above black of a tile (DN)
    a      shot-noise slope (DN^2 per DN = DN per photo-electron, the conversion gain inverse). One value for all four
           planes: the photodiodes of R, G1, G2 and B share the same charge-to-DN chain, white balance is metadata.
    b_k    read-noise variance of plane k (R, G1, G2, B), DN^2, from the Dark Strip (masked optical-black columns)
    c      optional PRNU term (pixel response non-uniformity, relative sd p, c = p^2). Fixed-pattern, but spatially
           white and independent between planes, so to every reading it is noise like the shot noise.
    b_row  variance of the row means of the strip that is NOT explained by pixel noise: row banding, common to every
           column (and, on most bodies, to every plane of a row). It is reported, not added to b.

Estimator of a (the v2 spike's, rawnoise/rawdetail_v2.py, with three changes marked NEW):

  1. Quincunx residual on the greens: D = G1 - mean of the 4 diagonal G2 neighbours (and NEW: the same with the roles
     swapped, which doubles the tiles). For white noise of variance s^2 in both planes, var(D) = s^2 (1 + 4/16) =
     1.25 s^2. A smooth scene cancels to second order (the 4 neighbours sit at +-1 sensor px diagonally).
  2. Non-overlapping 32 x 32 plane-px tiles (64 sensor px); per tile the mean m of the two greens and v = var(D)/1.25.
     Tiles with clipped pixels are dropped (NEW: by a pile-up test, not only by the mean): clipped pixels have no
     variance and would pull the lower quantile toward 0.
  3. Tiles binned by log m; per bin the 25th percentile of v, divided by the 25th percentile that pure noise gives
     (Q_CORR; NEW: computed here by simulation of the same residual and tile size, not a hand constant). The low
     quantile ignores tiles where scene texture leaks into D.
  4. Weighted least squares of (q_bin - b_G) = a m_bin (+ c m_bin^2), with b_G = mean(b_G1, b_G2) fixed from the strip.
     Standard error of a from the residual scatter between bins.

Checks reported per frame:
  - a_R, a_B, a_G1ax: a from same-plane residuals of R, B and G1 (p - mean of its 4 axial neighbours of the same
    plane, var factor 1.25 for white noise). Tests the "one a for all planes" assumption. More scene leakage
    (neighbours 2 sensor px away), so the per-plane gain is read as the ratio g_k = a_k / a_G1ax of the same residual,
    in which the leakage largely cancels. Measured 2026-10-07: g_B 1.15-1.25 on the R5 Mark II and the R1, about 1.0
    on the R5, so "one a" is false on the newer bodies (see the design note).
  - contam: q10/q25 of v over the same ratio for pure noise, median over bins. 1.0 = the low quantiles behave like
    noise; well below 1 = texture spreads the distribution (a may be biased up).
  - c (PRNU) from the quadratic fit, and a_lin vs a_quad.

Usage:  .venv/bin/python notes/eagle/noise_model_proto.py FILE.CR3 [FILE.CR3 ...]
        .venv/bin/python notes/eagle/noise_model_proto.py --synthetic
"""

import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, REPO)

TILE = 32  # tile side in plane px (64 sensor px), as the v2 spike
N_BINS = 16  # log-spaced mean bins
MIN_PER_BIN = 8  # tiles a bin needs
Q = 0.25  # lower quantile of the tile variances per bin
M_MIN = 20.0  # DN: tiles darker than this carry almost no information on a
CLIP_FRAC = 0.6  # tiles with a mean above this share of (white - black) are dropped (nonlinearity near the top)
QUINC = 1.25  # var(D) / s^2 for white noise (1 + 4 x 1/16)
BAND_ROWS = 1024  # sensor rows read for the estimate (the runtime reads up to 1024 rows above the AF window)


# ---------------------------------------------------------------------------------------------------------------------
# Bayer planes
# ---------------------------------------------------------------------------------------------------------------------
def plane_offsets(ph, x0=0, y0=0):
    """(row, col) offsets inside the 2 x 2 cell of the R, G1, G2, B planes of a mosaic whose first pixel is sensor
    (x0, y0). ph[y % 2][x % 2]: 0 R, 1 G, 2 B (field/rawcrop convention). G1 = the green on the red row."""
    ph = np.asarray(ph).reshape(2, 2)
    cells = {(r, c): int(ph[(y0 + r) % 2, (x0 + c) % 2]) for r in range(2) for c in range(2)}
    red = [k for k, v in cells.items() if v == 0][0]
    blue = [k for k, v in cells.items() if v == 2][0]
    greens = [k for k, v in cells.items() if v in (1, 3)]
    g1 = [g for g in greens if g[0] == red[0]][0]
    g2 = [g for g in greens if g != g1][0]
    return [red, g1, g2, blue]


def split_planes(mosaic, offs, black):
    """four float64 planes (R, G1, G2, B), black subtracted, all cut to the same shape"""
    h, w = mosaic.shape[0] // 2, mosaic.shape[1] // 2
    out = []
    for (r, c), bk in zip(offs, black):
        out.append(mosaic[r::2, c::2][:h, :w].astype(np.float64) - float(bk))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# read noise b from the Dark Strip
# ---------------------------------------------------------------------------------------------------------------------
def dark_strip_noise(strip, offs):
    """per plane (R, G1, G2, B): b = variance with the column means removed (as rawfeat.ob_variances), and b_row = the
    variance of the row means that pixel noise does not explain (row banding), both in DN^2 per pixel."""
    b, b_row = [], []
    for r, c in offs:
        p = strip[r::2, c::2].astype(np.float64)
        p = p - p.mean(0, keepdims=True)  # column offsets (fixed column pattern) are not temporal noise here
        b.append(float(p.var()))
        ncol = p.shape[1]
        row_means = p.mean(1)
        # a row mean of ncol independent pixels has variance b / ncol; anything above that is common to the row
        b_row.append(max(float(row_means.var()) - b[-1] / ncol, 0.0))
    return b, b_row


# ---------------------------------------------------------------------------------------------------------------------
# residuals
# ---------------------------------------------------------------------------------------------------------------------
def quincunx_residual(ga, gb, off_a, off_b):
    """D = ga - mean of the 4 gb samples at +-1 sensor px diagonally, on the interior of the plane grid.

    ga, gb: green planes; off_a, off_b: their (row, col) offsets in the 2 x 2 cell. A ga sample at plane (i, j) sits
    at sensor (2i + ra, 2j + ca); its diagonal neighbours at sensor rows 2i + ra +- 1 belong to gb plane rows
    (ra +- 1 - rb) / 2 + i, and likewise for columns. Returns (D, ga interior), both (h - 2) x (w - 2)."""
    (ra, ca), (rb, cb) = off_a, off_b
    di = [(ra - 1 - rb) // 2, (ra + 1 - rb) // 2]  # integer plane-row shifts of the two neighbour rows
    dj = [(ca - 1 - cb) // 2, (ca + 1 - cb) // 2]
    h, w = ga.shape
    acc = np.zeros((h - 2, w - 2))
    for a in di:
        for b in dj:
            acc += gb[1 + a : h - 1 + a, 1 + b : w - 1 + b]
    return ga[1:-1, 1:-1] - acc / 4.0, ga[1:-1, 1:-1]


def axial_residual(p):
    """D = p - mean of its 4 axial neighbours in the same plane (2 sensor px away). var(D) = 1.25 s^2 for white noise."""
    h, w = p.shape
    nb = p[0 : h - 2, 1 : w - 1] + p[2:h, 1 : w - 1] + p[1 : h - 1, 0 : w - 2] + p[1 : h - 1, 2:w]
    return p[1:-1, 1:-1] - nb / 4.0, p[1:-1, 1:-1]


def tiles(a, t=TILE):
    """non-overlapping t x t blocks as (n, t, t)"""
    h, w = a.shape
    a = a[: h - h % t, : w - w % t]
    return a.reshape(a.shape[0] // t, t, a.shape[1] // t, t).swapaxes(1, 2).reshape(-1, t, t)


def tile_stats(d, ref, ok_mask=None, t=TILE):
    """per tile: mean of ref (signal, DN), var(d) / QUINC (noise variance, DN^2), and whether the tile is usable"""
    D, R = tiles(d, t), tiles(ref, t)
    m = R.mean((1, 2))
    v = D.var((1, 2)) / QUINC
    ok = np.ones(len(m), bool) if ok_mask is None else tiles(ok_mask.astype(np.float64), t).min((1, 2)) > 0.5
    return m, v, ok


# ---------------------------------------------------------------------------------------------------------------------
# quantile correction, by simulation of pure white noise through the same residual and tile size
# ---------------------------------------------------------------------------------------------------------------------
_QCACHE = {}


def noise_quantiles(q, kind='quinc', n_tiles=4000, seed=1):
    """quantile q of var(D)/1.25 over tiles of unit-variance white noise, for the quincunx or the axial residual"""
    key = (q, kind)
    if key in _QCACHE:
        return _QCACHE[key]
    rng = np.random.default_rng(seed)
    side = TILE * 20 + 2
    vals = []
    while len(vals) < n_tiles:
        if kind == 'quinc':
            ga, gb = rng.standard_normal((side, side)), rng.standard_normal((side, side))
            d, _ = quincunx_residual(ga, gb, (0, 1), (1, 0))
        else:
            d, _ = axial_residual(rng.standard_normal((side, side)))
        vals.extend(tiles(d).var((1, 2)) / QUINC)
    v = float(np.quantile(np.asarray(vals[:n_tiles]), q))
    _QCACHE[key] = v
    return v


# ---------------------------------------------------------------------------------------------------------------------
# the fit
# ---------------------------------------------------------------------------------------------------------------------
def binned_quantiles(m, v, kind='quinc', m_hi=None):
    """per log-spaced mean bin with >= MIN_PER_BIN tiles: (median m, corrected q25 of v, n tiles, q10/q25 ratio over
    the pure-noise ratio). Returns arrays."""
    sel = m > M_MIN
    if m_hi is not None:
        sel &= m < m_hi
    m, v = m[sel], v[sel]
    if len(m) < MIN_PER_BIN:
        return (np.zeros(0),) * 4
    edges = np.geomspace(m.min(), m.max() * 1.0001, N_BINS + 1)
    k = np.clip(np.searchsorted(edges, m, side='right') - 1, 0, N_BINS - 1)
    qc = noise_quantiles(Q, kind)
    r_noise = noise_quantiles(0.10, kind) / qc
    out = []
    for j in range(N_BINS):
        s = k == j
        if s.sum() < MIN_PER_BIN:
            continue
        q25 = float(np.quantile(v[s], Q))
        q10 = float(np.quantile(v[s], 0.10))
        out.append((float(np.median(m[s])), q25 / qc, int(s.sum()), (q10 / max(q25, 1e-12)) / r_noise))
    if not out:
        return (np.zeros(0),) * 4
    return tuple(np.array(c) for c in zip(*out))


def fit_slope(mb, qb, nb, b, quadratic=False):
    """weighted least squares of (qb - b) = a mb (+ c mb^2). Weight per bin n / q^2 (the variance of a quantile of a
    variance scales as q^2 / n). Returns (a, se_a, c or nan)."""
    if len(mb) < 2:
        return float('nan'), float('nan'), float('nan')
    w = nb / np.maximum(qb, 1e-9) ** 2
    y = qb - b
    X = np.stack([mb, mb**2], 1) if quadratic and len(mb) >= 4 else mb[:, None]
    XtW = X.T * w
    A = XtW @ X
    coef = np.linalg.solve(A, XtW @ y)
    resid = y - X @ coef
    dof = max(len(mb) - X.shape[1], 1)
    s2 = float((w * resid**2).sum() / dof)
    se = float(np.sqrt(s2 * np.linalg.inv(A)[0, 0]))
    return float(coef[0]), se, float(coef[1]) if X.shape[1] == 2 else float('nan')


def clip_mask(raw_plane_dn, white):
    """True where a pixel is not clipped. A pixel at the band's maximum code is clipped when that code holds a pile-up
    (> 0.05 % of the samples) and lies above half the white level; plus anything at or above white."""
    mx = int(raw_plane_dn.max())
    ok = raw_plane_dn < white
    if mx >= 0.5 * white and (raw_plane_dn == mx).mean() > 5e-4:
        ok &= raw_plane_dn < mx - 1
    return ok


def estimate(mosaic, ph, x0, y0, black, white, strip, strip_x0, exclude=None):
    """noise model of one frame from a band of its mosaic.

    mosaic: uint16 sensor rows (all lit columns or a part), first pixel at sensor (x0, y0); strip: the Dark Strip
    columns of the same rows, first pixel at sensor (strip_x0, y0); black: (R, G1, G2, B) DN; white: DN.
    exclude: (x0, y0, x1, y1) plane-px rectangle left out (the AF window +- 64 sensor px in the runtime)."""
    t0 = time.perf_counter()
    offs = plane_offsets(ph, x0, y0)
    b, b_row = dark_strip_noise(strip, plane_offsets(ph, strip_x0, y0))
    raw_planes = split_planes(mosaic, offs, (0, 0, 0, 0))
    planes = [p - bk for p, bk in zip(raw_planes, black)]
    oks = [clip_mask(p, white) for p in raw_planes]
    R, G1, G2, B = planes
    m_hi = CLIP_FRAC * (white - black[1])

    # greens: both directions of the quincunx residual
    ms, vs = [], []
    for ga, gb, oa, ob_, ka, kb in ((G1, G2, offs[1], offs[2], 1, 2), (G2, G1, offs[2], offs[1], 2, 1)):
        d, ref = quincunx_residual(ga, gb, oa, ob_)
        ok = oks[ka][1:-1, 1:-1] & oks[kb][1:-1, 1:-1]
        m, v, okt = tile_stats(d, ref, ok)
        if exclude is not None:
            n_j = d.shape[1] // TILE
            ti, tj = np.divmod(np.arange(len(m)), n_j)
            ex0, ey0, ex1, ey1 = exclude
            hit = (
                ((tj + 1) * TILE + 1 > ex0)
                & (tj * TILE + 1 < ex1)
                & ((ti + 1) * TILE + 1 > ey0)
                & (ti * TILE + 1 < ey1)
            )
            okt &= ~hit
        ms.append(m[okt])
        vs.append(v[okt])
    m, v = np.concatenate(ms), np.concatenate(vs)
    bG = 0.5 * (b[1] + b[2])
    mb, qb, nb, contam = binned_quantiles(m, v, 'quinc', m_hi)
    a, se, _ = fit_slope(mb, qb, nb, bG)
    a2, se2, c2 = fit_slope(mb, qb, nb, bG, quadratic=True)

    # red and blue: same-plane axial residual, as a check of "one a for all planes"
    a_rb = []  # R, B and (as the reference of the same residual) G1: a per plane from the axial residual
    for k, P in ((0, R), (3, B), (1, G1)):
        d, ref = axial_residual(P)
        mm, vv, okt = tile_stats(d, ref, oks[k][1:-1, 1:-1])
        mbk, qbk, nbk, _ = binned_quantiles(mm[okt], vv[okt], 'axial', m_hi)
        a_rb.append(fit_slope(mbk, qbk, nbk, b[k])[0])

    return dict(
        a=a,
        a_se=se,
        a_quad=a2,
        c_quad=c2,
        a_R=a_rb[0],
        a_B=a_rb[1],
        a_G1ax=a_rb[2],
        # per-plane gain relative to green, from the same residual on both (texture leakage of the axial residual
        # largely cancels in the ratio): a_k = a * g_k
        g_R=a_rb[0] / a_rb[2],
        g_B=a_rb[1] / a_rb[2],
        b=b,
        b_row=b_row,
        n_tiles=int(len(m)),
        n_bins=int(len(mb)),
        m_range=(float(mb.min()), float(mb.max())) if len(mb) else (float('nan'),) * 2,
        contam=float(np.median(contam)) if len(contam) else float('nan'),
        ms=1e3 * (time.perf_counter() - t0),
    )


# ---------------------------------------------------------------------------------------------------------------------
# CR3 front end (read only) and the R5 Mark II table, for comparison
# ---------------------------------------------------------------------------------------------------------------------
def run_file(path, band_rows=BAND_ROWS):
    from field import rawcrop, rawfeat

    inf = rawcrop.info(path)
    W, H = inf['sensor']
    cl, ct, cw, ch = inf['crop']
    if inf['ob'] is None:
        return dict(path=path, error='no Dark Strip: ' + str(inf['ob_note']))
    o0, o1 = inf['ob']
    y0 = (ct + ch // 2 - band_rows // 2) & ~1  # a band through the frame centre (the AF area is often there)
    y1 = y0 + band_rows
    xa = (cl + 2) & ~1
    t0 = time.perf_counter()
    m = rawcrop.sensor(path, 0, y0, (cl + cw) & ~1, y1)
    t_dec = 1e3 * (time.perf_counter() - t0)
    res = estimate(m[:, xa:], inf['ph'], xa, y0, inf['black'], float(inf['white']), m[:, o0:o1], o0)
    iso = float(inf['iso'])
    res.update(
        path=path,
        iso=iso,
        nbits=inf['nbits'],
        a_per_kiso=res['a'] / (iso / 1000.0),
        a_table=rawfeat.noise_a(iso),
        decode_ms=t_dec,
    )
    return res


def model_of(path):
    try:
        from field import cr3, fastmeta

        return fastmeta.meta(cr3.read_head(path)).get('Model', '?')
    except Exception:
        return '?'


# ---------------------------------------------------------------------------------------------------------------------
# synthetic test: a textured Bayer scene with known a, b, c, saturation and dark areas
# ---------------------------------------------------------------------------------------------------------------------
def synthetic(a_true=8.0, b_true=400.0, c_true=0.0, H=1024, W=3072, seed=7, texture=0.3, blur=1.0):
    """mosaic (uint16, black 512, white 16383) of a scene with smooth gradients, 1/f texture of relative amplitude
    `texture`, a flat sky strip, a black area and a clipped area. Poisson-Gaussian noise var = a m + b + c m^2.
    Returns (mosaic, strip, black, white, truth)."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    base = 50.0 + 9000.0 * (xx / W) ** 2 * (0.3 + 0.7 * yy / H)  # 50 .. ~9000 DN gradient
    # 1/f texture, built in the Fourier domain
    fy = np.fft.fftfreq(H)[:, None]
    fx = np.fft.fftfreq(W)[None, :]
    f = np.hypot(fx, fy)
    f[0, 0] = 1.0
    spec = (rng.standard_normal((H, W)) + 1j * rng.standard_normal((H, W))) / f
    spec[0, 0] = 0
    # optics: lens + low-pass filter as a Gaussian of `blur` sensor px (0 = an unblurred 1/f scene, the worst case)
    spec *= np.exp(-2.0 * (math.pi * blur * f) ** 2)
    tex = np.fft.ifft2(spec).real
    tex /= tex.std()
    scene = base * (1.0 + texture * np.clip(tex, -3, 3) / 3.0)
    scene[: H // 4, : W // 3] = 1500.0  # flat sky
    scene[H // 2 :, : W // 8] = 5.0  # near-black
    scene[: H // 8, -W // 6 :] = 30000.0  # clipped
    scene = np.maximum(scene, 0.0)
    # Poisson-Gaussian: shot noise with variance a m via scaled Poisson, read noise b, PRNU c m^2
    electrons = rng.poisson(scene / a_true)
    sig = electrons * a_true
    sig = sig * (1.0 + math.sqrt(c_true) * rng.standard_normal((H, W))) if c_true > 0 else sig
    black, white = 512.0, 16383.0
    raw = sig + black + math.sqrt(b_true) * rng.standard_normal((H, W))
    raw = np.clip(np.round(raw), 0, white).astype(np.uint16)
    strip = np.clip(np.round(black + math.sqrt(b_true) * rng.standard_normal((H, 120))), 0, white).astype(np.uint16)
    return raw, strip, (black,) * 4, white, dict(a=a_true, b=b_true, c=c_true)


def synthetic_test():
    ph = np.array([[0, 1], [1, 2]])
    print('synthetic: true (a, b, c) -> estimated a +- se, a_R, a_B, b_G, contam')
    for a_true, b_true, c_true, tex, blur in (
        (0.26, 19.0, 0.0, 0.3, 1.0),  # ISO 100-like (R5 Mark II slope 2.63e-3 x ISO), optics blur 1 px
        (0.26, 19.0, 0.0, 0.3, 0.0),  # same, unblurred 1/f texture (worst case)
        (0.26, 19.0, 2.5e-5, 0.3, 1.0),  # ISO 100 with 0.5 % PRNU
        (4.2, 120.0, 0.0, 0.3, 1.0),  # ISO 1600-like
        (4.2, 120.0, 0.0, 0.3, 0.0),  # ISO 1600, unblurred
        (33.7, 7930.0, 0.0, 0.3, 1.0),  # ISO 12800-like
        (33.7, 7930.0, 0.0, 1.0, 0.0),  # ISO 12800, strong unblurred texture everywhere
        (135.0, 31720.0, 0.0, 0.3, 1.0),  # ISO 51200-like (b x 4 assumed)
    ):
        raw, strip, black, white, tr = synthetic(a_true, b_true, c_true, texture=tex, blur=blur)
        r = estimate(raw, ph, 0, 0, black, white, strip, 0)
        print(
            f'  a {a_true:7.3f} b {b_true:7.1f} c {c_true:.1e} tex {tex:.1f} blur {blur:.0f} -> a {r["a"]:8.4f} +- {r["a_se"]:.4f} '
            f'(rel err {r["a"] / a_true - 1:+.3f}), a_quad {r["a_quad"]:.4f} c {r["c_quad"]:.2e}, '
            f'a_R {r["a_R"]:.4f} a_B {r["a_B"]:.4f}, b_G {0.5 * (r["b"][1] + r["b"][2]):.1f}, '
            f'contam {r["contam"]:.2f}, tiles {r["n_tiles"]}, bins {r["n_bins"]}, {r["ms"]:.0f} ms'
        )


def main(argv):
    if not argv or argv[0] == '--synthetic':
        synthetic_test()
        return
    for p in argv:
        try:
            r = run_file(p)
        except Exception as e:  # a decode failure on one file must not stop the others
            print(f'{p}: {type(e).__name__}: {e}')
            continue
        if 'error' in r:
            print(f'{p}: {r["error"]}')
            continue
        b = r['b']
        print(
            f'{os.path.basename(p)} {model_of(p)} ISO {r["iso"]:.0f} {r["nbits"]}-bit: a {r["a"]:.3f} +- {r["a_se"]:.3f} '
            f'(a/kISO {r["a_per_kiso"]:.3f}), a_quad {r["a_quad"]:.3f} c {r["c_quad"]:.2e}, a_R {r["a_R"]:.3f} '
            f'a_B {r["a_B"]:.3f} a_G1ax {r["a_G1ax"]:.3f} (g_R {r["g_R"]:.3f} g_B {r["g_B"]:.3f}; sqrt b ratio R {math.sqrt(b[0] / (0.5 * (b[1] + b[2]))):.3f} B {math.sqrt(b[3] / (0.5 * (b[1] + b[2]))):.3f}), b R/G1/G2/B {b[0]:.1f}/{b[1]:.1f}/{b[2]:.1f}/{b[3]:.1f}, b_row G1 {r["b_row"][1]:.2f}, '
            f'tiles {r["n_tiles"]} bins {r["n_bins"]} m {r["m_range"][0]:.0f}-{r["m_range"][1]:.0f}, '
            f'contam {r["contam"]:.2f}, NOISE_A {r["a_table"]:.2f}, est {r["ms"]:.0f} ms, decode {r["decode_ms"]:.0f} ms'
        )


if __name__ == '__main__':
    main(sys.argv[1:])
