"""PROTOTYPE, not runtime code. eagle 2026-10-25, content correction research: a numpy replay of the library's legacy Box Edges
reading (sharplib kernels_impl.inl, the es_q50 / es_q75 / es_max block; fa_tile75 = es_q75 of the RAW Box grey) with every
intermediate exposed, so the content dependence of the reading can be taken apart. numpy only.

What the library computes (sensor px; the RAW Box grey is a full-resolution demosaic, one grey px per sensor px):
  Y        uint8 grey (Scoring Tone), box `bx` inside the padded crop
  g        central-difference gradient of Y (factor 0.5); MG = |g|
  Yb       2 x 2 mean binning of Y (half grid)
  HA       coherence of the binned structure tensor (sum of gx^2, gy^2, gx gy over each 2 x 2 cell), Gaussian sigma 0.75 half px:
           sqrt((a - b)^2 + 4 c^2) / (a + b)
  RG       local range (max - min) of Yb over 11 x 11 half px (22 x 22 sensor px)
  candidate px  inside the box, HA >= 0.7 and RG >= 40 grey levels (looked up at the px's half-grid cell)
  value    v = MG / RG   (steepness relative to the local range: ~ 1 / (sqrt(2 pi) sigma_edge) for an isolated Gaussian-blurred step)
  tile     160 px (4 x 4 cells of 40 px), 16 grids (x and y offsets 0, 40, 80, 120 px); a tile needs >= 400 candidates; its value is
           the median v over its top 10 % candidates by MG (>= 40 px)
  es_q75   75th percentile of the tile values over every tile of every grid (es_max the maximum)

Exposed here per selected px: MG, RG, v, the own-edge amplitude A (grey step across the edge measured along the gradient at +-d px on
a lightly smoothed Y), and the range contamination RG / A (> 1 when a stronger feature than the edge itself sits inside the 22 px
range window: the reading then under-reads the steepness, i.e. reads blurrier, by exactly that factor).

Synthetic self-test (run this file): an isolated blurred step reads v ~ 1 / (sqrt(2 pi) sigma_tot) with RG / A ~ 1; the same edge with a
bright dot 6 px away reads v lower by the dot's range excess, RG / A > 1; the own-amplitude steepness MG / A is unchanged."""

import math

import numpy as np

TILE, CELL, N_OFF = 160, 40, 4
COH, FLOOR, MIN_CAND, MIN_EDGE = 0.7, 40.0, 400, 40
RANGE_KB = 11  # half px


def gauss1d(s):
    r = max(1, int(math.ceil(3 * s)))
    x = np.arange(-r, r + 1)
    k = np.exp(-0.5 * (x / s) ** 2)
    return k / k.sum()


def blur(a, s):
    """separable Gaussian, edge samples clamped (the library pads by clamping)"""
    k = gauss1d(s)
    r = len(k) // 2
    p = np.pad(a, ((0, 0), (r, r)), mode='edge')
    a = sum(k[i] * p[:, i : i + a.shape[1]] for i in range(len(k)))
    p = np.pad(a, ((r, r), (0, 0)), mode='edge')
    return sum(k[i] * p[i : i + a.shape[0], :] for i in range(len(k)))


def run_range(a, kb):
    """max - min over a centred kb x kb window, edges clamped"""
    r = kb // 2
    p = np.pad(a, r, mode='edge')
    h, w = a.shape
    mx = np.full(a.shape, -np.inf)
    mn = np.full(a.shape, np.inf)
    for dy in range(kb):
        for dx in range(kb):
            s = p[dy : dy + h, dx : dx + w]
            mx = np.maximum(mx, s)
            mn = np.minimum(mn, s)
    return mx - mn


def maps(Y):
    """the per-px maps of the legacy reading on the whole padded crop Y (float)"""
    H, W = Y.shape
    gx = np.zeros_like(Y)
    gy = np.zeros_like(Y)
    gx[:, 1:-1] = 0.5 * (Y[:, 2:] - Y[:, :-2])
    gy[1:-1, :] = 0.5 * (Y[2:, :] - Y[:-2, :])
    MG = np.hypot(gx, gy)
    h, w = H // 2, W // 2

    def b2sum(a):
        return a[: 2 * h, : 2 * w].reshape(h, 2, w, 2).sum((1, 3))

    a, b, c = (blur(b2sum(t), 0.75) for t in (gx * gx, gy * gy, gx * gy))
    HA = np.sqrt((a - b) ** 2 + 4 * c * c) / (a + b + 1e-6)
    Yb = Y[: 2 * h, : 2 * w].reshape(h, 2, w, 2).mean((1, 3))
    RG = run_range(Yb, RANGE_KB)
    return dict(gx=gx, gy=gy, MG=MG, HA=HA, RG=RG, Yb=Yb)


def own_amplitude(Ys, ys, xs, gx, gy, d=4.0):
    """grey step across the edge at each px: Ys(p + d n) - Ys(p - d n), n the unit gradient, Ys = Y smoothed with sigma 1 (bilinear)"""
    g = np.hypot(gx, gy) + 1e-9
    nx, ny = gx / g, gy / g

    def bil(yy, xx):
        yy = np.clip(yy, 0, Ys.shape[0] - 1.001)
        xx = np.clip(xx, 0, Ys.shape[1] - 1.001)
        y0, x0 = np.floor(yy).astype(int), np.floor(xx).astype(int)
        fy, fx = yy - y0, xx - x0
        return (
            Ys[y0, x0] * (1 - fy) * (1 - fx)
            + Ys[y0 + 1, x0] * fy * (1 - fx)
            + Ys[y0, x0 + 1] * (1 - fy) * fx
            + Ys[y0 + 1, x0 + 1] * fy * fx
        )

    return np.abs(bil(ys + d * ny, xs + d * nx) - bil(ys - d * ny, xs - d * nx))


def tiles_of(box):
    """the tiles (x0, y0, x1, y1) of every grid, as the library's spans(): cells of CELL px from the box corner, tiles of 4 cells offset
    by k cells; a partial tile is kept when it is longer than half a tile or spans the whole box"""
    x0, y0, x1, y1 = box
    cpt = TILE // CELL
    ncx, ncy = -(-(x1 - x0) // CELL), -(-(y1 - y0) // CELL)

    def spans(nc, extent, k):
        out = []
        s = -k
        while s < nc:
            a, b = max(s, 0), min(s + cpt, nc)
            if b > a:
                ln = min(b * CELL, extent) - a * CELL
                if ln * 2 > TILE or (a == 0 and b == nc):
                    out.append((a, b))
            s += cpt
        return out

    ks = [i * cpt // N_OFF for i in range(N_OFF)]
    grids = [(k, k) for k in ks] + [(kx, ky) for ky in ks for kx in ks if kx != ky]
    out = []
    for gi, (kx, ky) in enumerate(grids):
        for ay, by in spans(ncy, y1 - y0, ky):
            for ax, bx_ in spans(ncx, x1 - x0, kx):
                out.append((gi, x0 + ax * CELL, y0 + ay * CELL, min(x0 + bx_ * CELL, x1), min(y0 + by * CELL, y1)))
    return out


def box_edges(grey, box, d_amp=4.0, keep_px=False):
    """-> dict(es_q75, es_q50, es_max, tiles [dicts], px (selected px records when keep_px)). grey: 2-D uint8 crop, box: (x0, y0, x1, y1)
    inside it. Each tile record: value (library), own (median MG / A over the same px), contamination (median RG / A), n_cand, n_sel."""
    Y = grey.astype(np.float64)
    m = maps(Y)
    H, W = Y.shape
    yy, xx = np.mgrid[0:H, 0:W]
    hy, hx = np.minimum(yy // 2, m['HA'].shape[0] - 1), np.minimum(xx // 2, m['HA'].shape[1] - 1)
    HA, RG = m['HA'][hy, hx], m['RG'][hy, hx]
    cand = (HA >= COH) & (RG >= FLOOR)
    cand[:, 0] = cand[:, -1] = False  # the library's gx is 0 on the first / last column
    Ys = blur(Y, 1.0)
    recs = []
    pxs = []
    for gi, tx0, ty0, tx1, ty1 in tiles_of(box):
        ys, xs = np.nonzero(cand[ty0:ty1, tx0:tx1])
        ys, xs = ys + ty0, xs + tx0
        c = len(ys)
        rec = dict(grid=gi, x0=tx0, y0=ty0, x1=tx1, y1=ty1, n_cand=c, n_sel=0, value=math.nan)
        if c >= MIN_CAND:
            key = m['MG'][ys, xs]
            k = int(0.9 * (c - 1))
            thr = np.partition(key, k)[k]
            top = np.nonzero(key > thr)[0]
            need = c - k
            if len(top) < need:  # ties at the threshold, as the library
                eq = np.nonzero(key == thr)[0][: need - len(top)]
                top = np.concatenate([top, eq])
            rec['n_sel'] = len(top)
            if len(top) >= MIN_EDGE:
                ty, tx = ys[top], xs[top]
                mg, rg = m['MG'][ty, tx], RG[ty, tx]
                A = own_amplitude(Ys, ty.astype(float), tx.astype(float), m['gx'][ty, tx], m['gy'][ty, tx], d=d_amp)
                rec['value'] = float(np.median(mg / rg))
                rec['own'] = float(np.median(mg / np.maximum(A, 1.0)))
                rec['contam'] = float(np.median(rg / np.maximum(A, 1.0)))
                rec['amp'] = float(np.median(A))
                rec['rg'] = float(np.median(rg))
                rec['mg'] = float(np.median(mg))
                if keep_px:
                    pxs.append(np.stack([tx, ty, mg, rg, A], 1))
        recs.append(rec)
    vals = np.array([r['value'] for r in recs if np.isfinite(r['value'])])
    out = dict(tiles=recs, n_tiles=len(vals))
    if len(vals):
        out.update(
            es_q75=float(np.quantile(vals, 0.75)), es_q50=float(np.quantile(vals, 0.5)), es_max=float(vals.max())
        )
        own = np.array([r['own'] for r in recs if np.isfinite(r['value'])])
        out.update(own_q75=float(np.quantile(own, 0.75)), own_max=float(own.max()))
    if keep_px:
        out['px'] = np.concatenate(pxs) if pxs else np.zeros((0, 5))
    return out


# ---------------------------------------------------------------------------------------------------------------- synthetic test
def _edge_image(sigma, contrast=80.0, base=90.0, dot=None, noise=0.0, size=360, seed=0):
    """a vertical step of `contrast` grey levels blurred by a Gaussian of `sigma` px; optional bright dot (dx, amplitude) beside it"""
    rng = np.random.default_rng(seed)
    x = np.arange(size) - size / 2
    prof = base + contrast * 0.5 * (1 + np.vectorize(math.erf)(x / (math.sqrt(2) * sigma)))
    img = np.tile(prof, (size, 1))
    if dot is not None:
        dx, amp = dot
        for yc in range(20, size - 20, 24):  # a column of small bright dots dx px right of the edge
            yy, xx = np.mgrid[0:size, 0:size]
            img += amp * np.exp(-((yy - yc) ** 2 + (xx - (size / 2 + dx)) ** 2) / (2 * 1.2**2))
    img = img + rng.normal(0, noise, img.shape) if noise else img
    return np.clip(np.rint(img), 0, 255).astype(np.uint8)


def _synthetic_test():
    box = (100, 100, 260, 260)
    print('sigma  case            es_q75   1/(sqrt(2pi) s_eff)  own_q75  contam')
    for s in (1.0, 1.5, 2.5):
        # the central difference and the 0.5 factor smooth by a [-1 0 1]/2 kernel: s_eff^2 ~ s^2 + 1/2 (derived: variance of the
        # gradient kernel's magnitude about its centre is 1, so the measured max-gradient width grows; checked numerically below)
        for name, kw in (('isolated', {}), ('dot 6 px, +120', dict(dot=(6, 120.0))), ('noise 3 DN', dict(noise=3.0))):
            r = box_edges(_edge_image(s, **kw), box)
            ref = 1 / (math.sqrt(2 * math.pi) * s)
            print(
                f'{s:4.1f}  {name:15s} {r.get("es_q75", float("nan")):7.3f}  {ref:7.3f}             '
                f'{r.get("own_q75", float("nan")):7.3f}  {np.nanmedian([t.get("contam", np.nan) for t in r["tiles"]]):6.2f}'
            )


if __name__ == '__main__':
    _synthetic_test()
