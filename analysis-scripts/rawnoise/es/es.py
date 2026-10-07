# research spike, throwaway (Edge Spread, 2026-10-07). Not runtime code. numpy only.
"""Edge Spread (es): the Split-Green Edge Fit of eagle's proposal (notes/eagle/2026-10-07-raw-edge-proposal.md), run on real
CR3 windows. This is a port of the readable prototype notes/eagle/proto/2026-10-07-split-green-edge.py; the estimator is the
same (parameters, detection filters, piece cutting, variable-projection profile likelihood, validity gates, sharpest
credible pooling, states). What changed to run on real frames (each is a change for the data, not for the idea):

  1. Planes come from a decoded window (rawdetail_v2.prepare) with the Bayer phase of its origin, so the plane offsets
     are those of plane_offsets(), not the fixed RGGB of the synthetic renderer; windows are not square.
  2. The window is the AF zone plus a 16 px margin. Detection runs on the whole plane (the margin gives the filters their
     support) but a piece counts only when its centre lies inside the zone; fit samples may come from the margin.
  3. Noise: var = a * mean + b with the frame's own a (v2 estimator) and the Dark Strip read variance of the plane that is
     fitted (G1 or G2 or R or B), not one b for all planes.
  4. No pattern removal (v3n Dark Strip row/column offsets): not applied. The prototype assumes independent noise; the
     R5 Mark II has a small GxRB coherent floor.
  5. Pieces and contours also keep their sensor positions so the figure script can draw them.

Units as in the prototype: sensor px for positions and sigma, half-res px for plane indices, DN black subtracted.
Entry points: edge_spread(planes, offs, a, obv, zone, rgb) -> dict (state, sigma, sd_log2, ...), window_planes(bundle)."""

import time

import numpy as np

SIGMA_DET = 1.0  # half-res px: Gaussian scale of the detection gradient
Z_PIX = 3.0  # detection: gradient magnitude / its noise sd, per pixel after non-maximum suppression
MIN_PIX = 5  # detection: minimum pixels per connected edge component (contour) and per piece
PIECE = 12  # half-res px: pieces are the parts of a contour inside one PIECE x PIECE tile
Z_PIECE = 4.0  # detection: mean z over a piece
BAND = 12.0  # sensor px: fit samples within +-BAND of the piece centre along the normal
U0_COARSE = np.arange(-3.0, 3.0001, 0.25)  # sensor px: edge position offsets searched along the normal (coarse)
U0_FINE = np.arange(-0.2, 0.2001, 0.05)  # sensor px: refinement around the coarse best u0, per sigma
SIG_GRID = np.geomspace(0.35, 8.0, 46)  # sensor px: blur sigmas searched (common grid: profiles add across pieces)
T_CONTRAST = 6.0  # validity: combined |C| / se(C) of a contour on the FIT plane
CHI2_MAX = 1.6  # validity: reduced chi^2 of the chosen model
SD_LOG2_MAX = 0.40  # validity: sd of log2(sigma) of one contour in one fold
SD_ZONE_MAX = 0.25  # zone: sd of the pooled log2(sigma) needed for a "detail" reading
Z_UCB = 1.0  # zone: the reading is the valid contour with the smallest log2(sigma) + Z_UCB * sd
N_ORIENT = 8  # detection: orientations of the elongated filters over [0, pi)
SIG_ACROSS = 1.0  # half-res px: filter scale across the edge or line
SIG_ALONG = 3.0  # half-res px: filter scale along it
PLANES = ('R', 'G1', 'G2', 'B')


# ---- helpers (as the prototype) ---------------------------------------------------------------------------------------
def erf(x):
    """erf by Abramowitz & Stegun 7.1.26 (abs error < 1.5e-7); numpy has no erf and scipy is not allowed"""
    x = np.asarray(x, float)
    s = np.sign(x)
    ax = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * ax)
    poly = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))))
    return s * (1.0 - poly * np.exp(-ax * ax))


def Phi(x):
    """standard normal CDF: the edge spread function of a Gaussian PSF"""
    return 0.5 * (1.0 + erf(x / np.sqrt(2.0)))


def gauss_kernels(sigma):
    """1-D Gaussian g and its derivative dg (per px), radius 3 sigma; g sums to 1, dg is the exact derivative of g"""
    r = int(np.ceil(3.0 * sigma))
    x = np.arange(-r, r + 1, dtype=float)
    g = np.exp(-0.5 * (x / sigma) ** 2)
    g /= g.sum()
    dg = -x / sigma**2 * g
    return g, dg


def conv1(img, k, axis):
    """1-D convolution along one axis with reflect padding (same size)"""
    r = len(k) // 2
    pad = [(0, 0), (0, 0)]
    pad[axis] = (r, r)
    p = np.pad(img, pad, mode='reflect')
    out = np.zeros_like(img, dtype=float)
    n = img.shape[axis]
    for t, kv in enumerate(k[::-1]):  # true convolution
        sl = [slice(None), slice(None)]
        sl[axis] = slice(t, t + n)
        out += kv * p[tuple(sl)]
    return out


def conv_sep(img, ky, kx):
    return conv1(conv1(img, ky, 0), kx, 1)


def components(mask):
    """8-connected components of a boolean mask; returns a list of (rows, cols) index arrays (simple flood fill)"""
    lab = np.zeros(mask.shape, int)
    out = []
    H, W = mask.shape
    for i0, j0 in zip(*np.nonzero(mask)):
        if lab[i0, j0]:
            continue
        stack = [(i0, j0)]
        lab[i0, j0] = len(out) + 1
        pts = []
        while stack:
            i, j = stack.pop()
            pts.append((i, j))
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    ii, jj = i + di, j + dj
                    if 0 <= ii < H and 0 <= jj < W and mask[ii, jj] and not lab[ii, jj]:
                        lab[ii, jj] = len(out) + 1
                        stack.append((ii, jj))
        pts = np.array(pts)
        out.append((pts[:, 0], pts[:, 1]))
    return out


def plane_coords(off, shape):
    """sensor (row, col), relative to the window origin, of every sample of a plane of the given shape"""
    i, j = np.mgrid[0 : shape[0], 0 : shape[1]].astype(float)
    return 2.0 * i + off[0], 2.0 * j + off[1]


# ---- detection --------------------------------------------------------------------------------------------------------
def oriented_kernels():
    """elongated detection kernels on the half-res grid: for each orientation theta (the NORMAL direction), an edge kernel
    (first derivative of a Gaussian across x Gaussian along) and a ridge kernel (minus the second derivative across, made
    exactly zero-mean on the grid). Returns a list of (kind, theta, kernel)."""
    r = int(np.ceil(3.0 * SIG_ALONG))
    yy, xx = np.mgrid[-r : r + 1, -r : r + 1].astype(float)
    out = []
    for k in range(N_ORIENT):
        th = np.pi * k / N_ORIENT
        u = xx * np.cos(th) + yy * np.sin(th)
        v = -xx * np.sin(th) + yy * np.cos(th)
        env = np.exp(-0.5 * (u / SIG_ACROSS) ** 2 - 0.5 * (v / SIG_ALONG) ** 2)
        ke = -u / SIG_ACROSS**2 * env
        kr = (1.0 - (u / SIG_ACROSS) ** 2) * env
        kr -= kr.mean()
        out.append(('edge', th, ke))
        out.append(('ridge', th, kr))
    return out


_KERNELS = None
_KFFT = {}


def _kernel_ffts(shape):
    """FFTs of the kernels placed at the origin of a padded array of `shape` (cached per shape)"""
    if shape not in _KFFT:
        out = []
        for kind, th, k in _KERNELS:
            r = k.shape[0] // 2
            K = np.zeros(shape)
            K[: k.shape[0], : k.shape[1]] = k
            K = np.roll(K, (-r, -r), axis=(0, 1))
            out.append((np.fft.rfft2(K), float(np.sqrt((k**2).sum()))))
        _KFFT[shape] = out
    return _KFFT[shape]


def detect_pieces(D, a, bD, zone):
    """edge and line pieces on detection plane D (half-res, DN), as the prototype's detect_pieces, with the pieces
    restricted to those whose pixels lie inside `zone` (x0, y0, x1, y1 half-res plane index). Returns pieces and the
    D-plane local mean (DN)."""
    global _KERNELS
    if _KERNELS is None:
        _KERNELS = oriented_kernels()
    gl, _ = gauss_kernels(2.0)
    m = conv_sep(D, gl, gl)
    sd_n = np.sqrt(np.maximum(a * np.maximum(m, 0.0) + bD, 1e-9))
    r = _KERNELS[0][2].shape[0] // 2
    p = np.pad(D, r, mode='reflect')
    FD = np.fft.rfft2(p)
    z = np.zeros(D.shape)
    th_best = np.zeros(D.shape)
    for (kind, th, k), (FK, nrm) in zip(_KERNELS, _kernel_ffts(p.shape)):
        conv = np.fft.irfft2(FD * FK, s=p.shape)[r:-r, r:-r]
        zk = np.abs(conv) / (sd_n * nrm)
        better = zk > z
        z[better] = zk[better]
        th_best[better] = th
    q = (np.rint(th_best / (np.pi / 4)).astype(int)) % 4
    steps = {0: (0, 1), 1: (1, 1), 2: (1, 0), 3: (1, -1)}
    zp = np.pad(z, 1, mode='constant')
    keep = np.zeros(z.shape, bool)
    H, W = z.shape
    for k, (di, dj) in steps.items():
        sel = q == k
        fwd = zp[1 + di : 1 + di + H, 1 + dj : 1 + dj + W]
        bwd = zp[1 - di : 1 - di + H, 1 - dj : 1 - dj + W]
        keep |= sel & (z >= fwd) & (z >= bwd)
    cand = keep & (z >= Z_PIX)
    g, dg = gauss_kernels(1.0)
    gx = conv_sep(D, g, dg)
    gy = conv_sep(D, dg, g)
    Jxx = conv_sep(gx * gx, gl, gl)
    Jyy = conv_sep(gy * gy, gl, gl)
    Jxy = conv_sep(gx * gy, gl, gl)
    bd = int(np.ceil(2 * SIG_ACROSS))
    cand[:bd, :] = cand[-bd:, :] = cand[:, :bd] = cand[:, -bd:] = False
    zx0, zy0, zx1, zy1 = zone
    ii, jj = np.mgrid[0:H, 0:W]
    cand &= (jj >= zx0) & (jj < zx1) & (ii >= zy0) & (ii < zy1)
    pieces = []
    for ic, (rows, cols) in enumerate(components(cand)):
        if len(rows) < MIN_PIX:
            continue
        tiles = (rows // PIECE) * 1000 + (cols // PIECE)
        for t in np.unique(tiles):
            s = tiles == t
            if s.sum() < MIN_PIX:
                continue
            r_, c_ = rows[s], cols[s]
            zm = z[r_, c_].mean()
            if zm < Z_PIECE:
                continue
            sxx, syy, sxy = Jxx[r_, c_].sum(), Jyy[r_, c_].sum(), Jxy[r_, c_].sum()
            ang = 0.5 * np.arctan2(2.0 * sxy, sxx - syy)
            pieces.append(dict(rows=r_, cols=c_, normal=(np.sin(ang), np.cos(ang)), zmean=zm, comp=ic))
    return pieces, m


# ---- fit --------------------------------------------------------------------------------------------------------------
def fit_grid(d, y, w, model, U, S):
    """least squares at every grid point (U[k], S[k]) with base and amplitude solved in closed form (variable projection).
    d: sample distance along the normal (sensor px); y: DN; w = 1/var. Returns chi2, amplitude and its standard error."""
    t = (d[None, :] - U.reshape(-1, 1)) / S.reshape(-1, 1)
    if model == 'edge':
        shape = Phi(t)
    else:
        shape = np.exp(-0.5 * t * t)
    # same least squares as the prototype, written with matrix-vector products: y is centred on its weighted mean (so the
    # base absorbs the shift and sum(w y) = 0), and chi2 = sum(w y^2) - amp * sum(w shape y) at the solution
    sw = w.sum()
    yc = y - (y * w).sum() / sw
    s1 = shape @ w
    s2 = (shape * shape) @ w
    s1y = shape @ (yc * w)
    det = sw * s2 - s1 * s1
    det = np.where(det > 1e-12 * sw * s2 + 1e-300, det, np.inf)
    amp = sw * s1y / det
    chi2 = (yc * yc * w).sum() - amp * s1y
    se_amp = np.sqrt(sw / det)
    return chi2.reshape(U.shape), amp.reshape(U.shape), se_amp.reshape(U.shape)


def profile_multi(chans, model):
    """profile chi2 over SIG_GRID (minimised over the shared edge position u0) for one piece and one model. chans: list of
    (d, y, w), one per fitted colour plane (own base and amplitude, shared u0 and sigma). Returns the profile chi2 and the
    combined contrast significance sqrt(sum_c t_c^2) at each sigma."""
    Uc, Sc = np.meshgrid(U0_COARSE, SIG_GRID, indexing='ij')
    chi2 = sum(fit_grid(d, y, w, model, Uc, Sc)[0] for d, y, w in chans)
    ub = U0_COARSE[np.argmin(chi2, 0)]
    Uf = ub[None, :] + U0_FINE[:, None]
    Sf = np.broadcast_to(SIG_GRID[None, :], Uf.shape)
    chi2f, t2 = 0.0, 0.0
    for d, y, w in chans:
        c2, amp, se = fit_grid(d, y, w, model, Uf, Sf)
        chi2f = chi2f + c2
        t2 = t2 + (amp / se) ** 2
    k = np.argmin(chi2f, 0)
    cols = np.arange(len(SIG_GRID))
    return chi2f[k, cols], np.sqrt(t2[k, cols])


def sigma_from_profile(prof):
    """minimum of a chi2 profile on SIG_GRID: sigma (parabola vertex in log2 sigma) and sd(log2 sigma) from the curvature.
    Lower grid bound: one-sided sd from where chi2 rises by 1. Upper bound: undetermined (sd = inf)."""
    x = np.log2(SIG_GRID)
    k = int(np.argmin(prof))
    if k == len(x) - 1:
        return SIG_GRID[k], np.inf
    if k == 0:
        above = np.nonzero(prof - prof[0] > 1.0)[0]
        return SIG_GRID[0], (x[above[0]] - x[0]) if len(above) else np.inf
    near = prof - prof[k] <= 9.0
    lo, hi = k, k
    while lo > 0 and near[lo - 1]:
        lo -= 1
    while hi < len(x) - 1 and near[hi + 1]:
        hi += 1
    lo, hi = min(lo, k - 1), max(hi, k + 1)
    c = np.polyfit(x[lo : hi + 1], prof[lo : hi + 1], 2)
    if c[0] <= 0:
        return SIG_GRID[k], np.inf
    x0 = -c[1] / (2 * c[0])
    if abs(x0 - x[k]) > (x[1] - x[0]):
        x0 = x[k]
    return 2.0**x0, np.sqrt(2.0 / c[0])


def measure_fold(D, F, offD, offF, a, bD, bF, zone, extra=(), fold=''):
    """detect on plane D, fit on plane F (independent noise). One result per CONTOUR (connected edge component): every
    piece keeps its own position, base and amplitude, the contour shares one sigma (profile chi2 summed over pieces).
    bD, bF: read variances of the planes (DN^2). extra: further fit planes [(plane, offset, b)], e.g. R and B."""
    pieces, mD = detect_pieces(D, a, bD, zone)
    yF, xF = plane_coords(offF, F.shape)
    gl, _ = gauss_kernels(2.0)
    extra = [(P, plane_coords(o, P.shape), conv_sep(P, gl, gl), bP) for P, o, bP in extra]
    contours = {}
    for p in pieces:
        ny, nx = p['normal']
        py = 2.0 * p['rows'] + offD[0]
        px = 2.0 * p['cols'] + offD[1]
        cy, cx = py.mean(), px.mean()
        s_pix = (py - cy) * (-nx) + (px - cx) * ny
        half = np.abs(s_pix).max() + 2.0
        dd = (yF - cy) * ny + (xF - cx) * nx
        ss = (yF - cy) * (-nx) + (xF - cx) * ny
        sel = (np.abs(dd) <= BAND) & (np.abs(ss) <= half)
        if sel.sum() < 30:
            continue
        w = 1.0 / (a * np.maximum(mD[sel], 0.0) + bF)
        chans = [(dd[sel], F[sel], w)]
        nsamp = int(sel.sum())
        for P, (yP, xP), mP, bP in extra:
            dP = (yP - cy) * ny + (xP - cx) * nx
            sP = (yP - cy) * (-nx) + (xP - cx) * ny
            sl = (np.abs(dP) <= BAND) & (np.abs(sP) <= half)
            chans.append((dP[sl], P[sl], 1.0 / (a * np.maximum(mP[sl], 0.0) + bP)))
            nsamp += int(sl.sum())
        c = contours.setdefault(
            p['comp'],
            dict(prof={'edge': 0.0, 'line': 0.0}, t2={'edge': 0.0, 'line': 0.0}, n=0, npieces=0, pos=[]),
        )
        for model in ('edge', 'line'):
            prof, tt = profile_multi(chans, model)
            c['prof'][model] = c['prof'][model] + prof
            c['t2'][model] = c['t2'][model] + tt**2
        c['n'] += nsamp
        c['npieces'] += len(chans)
        c['pos'].append((py, px))
    out = []
    for c in contours.values():
        model = min(('edge', 'line'), key=lambda m: c['prof'][m].min())
        prof = c['prof'][model]
        sigma, sd = sigma_from_profile(prof)
        k = int(np.argmin(prof))
        dof = c['n'] - 3 * c['npieces'] - 1
        chi2r = prof[k] / max(dof, 1)
        sd *= np.sqrt(max(chi2r, 1.0))
        t = np.sqrt(c['t2'][model][k])
        r = dict(model=model, sigma=sigma, sd_log2=sd, chi2r=chi2r, t=t, n=c['n'], npieces=c['npieces'], fold=fold)
        r['floor'] = k == 0
        r['valid'] = (t >= T_CONTRAST) and (chi2r <= CHI2_MAX) and (sd <= SD_LOG2_MAX) and not r['floor']
        r['pos'] = np.concatenate([np.stack(p_, 1) for p_ in c['pos']])  # (n, 2) sensor (row, col) in the window
        out.append(r)
    return out


def weighted_quantile(x, w, q):
    o = np.argsort(x)
    x, w = x[o], w[o]
    if len(x) == 1:
        return x[0]
    cw = np.cumsum(w) - 0.5 * w
    return np.interp(q * w.sum(), cw, x)


def sharpest_credible(valid):
    """the valid contour with the smallest upper confidence bound log2(sigma) + Z_UCB sd. Returns (log2 sigma, sd, item)"""
    if not valid:
        return None
    best = min(valid, key=lambda r: np.log2(r['sigma']) + Z_UCB * r['sd_log2'])
    return np.log2(best['sigma']), best['sd_log2'], best


def edge_spread(pl, offs, a, obv, zone, rgb=False):
    """zone reading. pl: planes (R, G1, G2, B) of the window, black subtracted (rawdetail_v2.split); offs: their (row, col)
    offsets (plane_offsets); a: shot-noise slope; obv: read variances (R, G1, G2, B); zone: x0, y0, x1, y1 half-res.
    Fold A detects on G1 and fits on G2, fold B the reverse. rgb: R and B join the fit in both folds (es_rgb).
    Returns dict: state, sigma (sensor px), sd_log2, sigma_q25, sigma_med, counts, items (every contour of both folds)."""
    R_, G1, G2, B_ = pl
    t0 = time.perf_counter()
    ext = [(R_, offs[0], obv[0]), (B_, offs[3], obv[3])] if rgb else []
    fA = measure_fold(G1, G2, offs[1], offs[2], a, obv[1], obv[2], zone, ext, 'A')
    fB = measure_fold(G2, G1, offs[2], offs[1], a, obv[2], obv[1], zone, ext, 'B')
    items = fA + fB
    valid = [r for r in items if r['valid']]
    signif = [r for r in items if r['t'] >= T_CONTRAST]
    res = dict(n_items=len(items), n_valid=len(valid), n_signif=len(signif), items=items)
    picks = [p for p in (sharpest_credible([r for r in f if r['valid']]) for f in (fA, fB)) if p is not None]
    res['tmax'] = max([r['t'] for r in items], default=0.0)
    if picks:
        x = np.mean([p[0] for p in picks])
        sd = np.sqrt(sum(p[1] ** 2 for p in picks)) / len(picks)
        res['model'] = min(picks, key=lambda p: p[0] + p[1])[2]['model']
    if picks and sd <= SD_ZONE_MAX:
        xs = np.log2([r['sigma'] for r in valid])
        w = 1.0 / np.array([max(r['sd_log2'], 0.03) ** 2 for r in valid])
        res.update(
            state='detail',
            sigma=2.0**x,
            sd_log2=sd,
            sigma_q25=2.0 ** weighted_quantile(xs, w, 0.25),
            sigma_med=2.0 ** weighted_quantile(xs, w, 0.5),
        )
    else:
        res.update(
            state='lowsnr' if signif else 'nodetail', sigma=np.nan, sd_log2=np.nan, sigma_q25=np.nan, sigma_med=np.nan
        )
        res.setdefault('model', '')
    res['ms'] = 1e3 * (time.perf_counter() - t0)
    return res


def window_zone(b):
    """zone of a rawdetail_v2.prepare bundle in half-res plane index of the window: (x0, y0, x1, y1), as edge.prepare_edge"""
    box = b['box']
    cl, ct = b['crop'][0], b['crop'][1]
    sx0, sy0 = b['origin']
    H, W = b['win'].shape
    return (
        max(0.0, (box[0] + cl - sx0) / 2),
        max(0.0, (box[1] + ct - sy0) / 2),
        min(W / 2.0, (box[2] + cl - sx0) / 2),
        min(H / 2.0, (box[3] + ct - sy0) / 2),
    )
