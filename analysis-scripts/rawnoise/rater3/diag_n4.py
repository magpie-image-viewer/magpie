# THROWAWAY research code (RAW noise spike, round-3 phone rater diagnostic, 2026-10-07). Not runtime code. Raw files are
# opened read only. Output goes to <scratch>/rawnoise/rater3/diag.
"""Diagnostic of two rater items: does RAW v3 n4 decide on the sky or on the line, what does RAW v2 do per cell, and how
wide is the line's edge in the RAW and in the embedded JPEG?

    python analysis-scripts/rawnoise/rater3/diag_n4.py 31 25

For every item idx of items.json it prints
  1. the n4 internals on the item's window: every SUB x SUB subtile (hop SUB / 2) with its box (JPEG px), reference z
     (zr), whether it passed zr >= SUB_Z, r2, z2, and the share of its area on the line mask; the subtiles that set the
     SUB_Q quantile are marked (the quantile interpolates between two sorted r2 values: both are named);
  2. RAW v2 per cell (4 x 4 cells of the zone, same compute as the Measurer): r2post, state, z values;
  3. edge-width fits on profiles across the strongest edges of the zone, on the half-res green (G1 + G2) / 2 (linear,
     black removed) and on the embedded JPEG luma at the same spots. Each profile is the mean of 5 parallel lines (1
     half-res px apart along the edge), 41 samples across (0.5 half-res px = 1 sensor px apart); two models are fitted
     by a grid over centre and sigma with the offset and amplitude solved linearly: erf step edge (sigma of the edge)
     and Gaussian line (sigma of the line profile, which includes the blur and the line's own width); the model with the
     smaller rms residual is kept. Sigma is in half-res px for the RAW and in JPEG px for the JPEG (1 JPEG px = 1
     sensor px = 0.5 half-res px);
  4. the same RAW and JPEG fits on the 3 reference tiles of the item's ISO band that RAW v2 scores highest.
It also writes the images <idx>_n4.png (window with the subtiles) and <idx>_profiles.png.
"""

import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for d in ('.', '..', '../picker', '../v3n', '../../..'):
    sys.path.insert(0, os.path.normpath(os.path.join(HERE, d)))
import numpy as np
from PIL import Image, ImageDraw

import measure
import reference
import registry
import v3
import v3n
import rawdetail_v2 as R

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
OUT = os.path.join(SCRATCH, 'rawnoise', 'rater3')
BASE = os.path.join(SCRATCH, 'rawnoise', 'base')
DIAG = os.path.join(OUT, 'diag')
NPROF = 8  # profiles per spot set
SPACING = 6.0  # half-res px between profile centres
HALF = 10.0  # half-length of a profile, half-res px
LINES = 5  # parallel lines averaged per profile


def erf(x):
    """Abramowitz-Stegun 7.1.26 (abs error 1.5e-7), numpy"""
    s = np.sign(x)
    x = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * x)
    y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * np.exp(
        -x * x
    )
    return s * y


def smooth(a, s=1.0):
    """separable Gaussian smoothing (sigma s px) with edge-replicated borders"""
    r = int(math.ceil(3 * s))
    k = np.arange(-r, r + 1)
    g = np.exp(-k * k / (2 * s * s))
    g /= g.sum()
    p = np.pad(a, r, mode='edge')
    p = np.apply_along_axis(lambda v: np.convolve(v, g, 'valid'), 0, p)
    return np.apply_along_axis(lambda v: np.convolve(v, g, 'valid'), 1, p)[: a.shape[0], : a.shape[1]]


def bilin(a, x, y):
    """bilinear samples of a at (x, y) arrays (pixel units, centres at integers); outside: nan"""
    h, w = a.shape
    ok = (x >= 0) & (y >= 0) & (x <= w - 1) & (y <= h - 1)
    x0 = np.clip(np.floor(x).astype(int), 0, w - 2)
    y0 = np.clip(np.floor(y).astype(int), 0, h - 2)
    fx, fy = x - x0, y - y0
    v = (a[y0, x0] * (1 - fx) * (1 - fy) + a[y0, x0 + 1] * fx * (1 - fy) + a[y0 + 1, x0] * (1 - fx) * fy
         + a[y0 + 1, x0 + 1] * fx * fy)  # fmt: skip
    return np.where(ok, v, np.nan)


def ridge_points(a, region, n=NPROF, spacing=SPACING, rel=0.4, kind='edge', sm=1.0):
    """strongest points of the smoothed image a (sigma sm) inside region (x0, y0, x1, y1 in a's px) by non-maximum
    suppression (spacing px apart), with the profile direction (unit vector across the structure) -> (list of
    (x, y, nx, ny, strength), mask). kind 'edge': gradient magnitude, direction = the gradient (structure tensor, radius
    3 px smoothing); kind 'line': the largest |eigenvalue| of the Hessian (thin dark or bright line), direction = its
    eigenvector. The mask is the pixels whose strength is at least rel of the region maximum, dilated by 3 px"""
    s = smooth(a, sm)
    gy, gx = np.gradient(s)
    if kind == 'edge':
        st = np.hypot(gx, gy)
    else:
        hyy, hyx = np.gradient(gy)
        hxy, hxx = np.gradient(gx)
        hxy = 0.5 * (hxy + hyx)
        tr, df = hxx + hyy, np.hypot(hxx - hyy, 2 * hxy)
        l1, l2 = 0.5 * (tr + df), 0.5 * (tr - df)  # l1 >= l2
        use1 = l1 >= -l2
        st = np.where(use1, l1, -l2)
        th_h = np.where(use1, 0.5 * np.arctan2(2 * hxy, hxx - hyy), 0.5 * np.arctan2(2 * hxy, hxx - hyy) + np.pi / 2)
    x0, y0, x1, y1 = (int(round(v)) for v in region)
    sub = np.zeros_like(st)
    sub[max(y0, 6) : y1, max(x0, 6) : x1] = st[max(y0, 6) : y1, max(x0, 6) : x1]
    mx = sub.max()
    from numpy.lib.stride_tricks import sliding_window_view as swv

    mask = swv(np.pad(st >= rel * mx, 3), (7, 7)).any((2, 3))
    if kind == 'edge':
        jxx, jyy, jxy = smooth(gx * gx, 3), smooth(gy * gy, 3), smooth(gx * gy, 3)
    order = np.argsort(sub.ravel())[::-1]
    pts = []
    for o in order[:50000]:
        y, x = divmod(int(o), st.shape[1])
        if sub[y, x] < rel * mx or len(pts) >= n:
            break
        if all(math.hypot(x - p[0], y - p[1]) >= spacing for p in pts):
            if kind == 'edge':
                th = 0.5 * math.atan2(2 * jxy[y, x], jxx[y, x] - jyy[y, x])
            else:
                th = float(th_h[y, x])
            pts.append((float(x), float(y), math.cos(th), math.sin(th), float(sub[y, x])))
    return pts, mask


def profile(a, p, step, half=HALF, lines=LINES):
    """mean of `lines` parallel profiles across the edge at point p (normal (nx, ny)), samples `step` px apart over +-half
    -> (x offsets, values)"""
    x, y, nx, ny, _ = p
    t = np.arange(-half, half + 1e-9, step)
    acc = []
    for k in range(lines):
        o = k - (lines - 1) / 2
        acc.append(bilin(a, x + o * (-ny) + t * nx, y + o * nx + t * ny))
    return t, np.mean(acc, 0)


def fit(t, v, xr=None, smax=None):
    """fit the profile v(t) with three models, each by a grid over centre x0 (+-xr), sigma (0.25 .. smax, step 0.05) and, for the
    box line, width w (0.5 .. 5, step 0.5), the offset and amplitude solved linearly: 'step' erf step edge, 'line' Gaussian
    line, 'box' box of width w blurred by a Gaussian of sigma (a finite-width line, so that the blur and the line's own width
    separate). -> dict per model (sigma, w, x0, amp, rms) and 'best' = the model with the smallest rms; None when too short.
    The rms of a model with more free parameters is not penalised: 'box' always fits at least as well as 'line'."""
    ok = np.isfinite(v)
    if ok.sum() < 20:
        return None
    t, v = t[ok], v[ok]
    xr = xr or 0.5 * (t.max() - t.min()) * 0.4
    smax = smax or 0.3 * (t.max() - t.min())
    sg = np.arange(0.25, smax + 1e-9, 0.05)
    xs = np.arange(-xr, xr + 1e-9, 0.1)
    out = {}
    n = len(t)
    for model in ('step', 'line', 'box'):
        ws = np.arange(0.5, 5.01, 0.5) if model == 'box' else [0.0]
        best = None
        for w in ws:
            S, X = np.meshgrid(sg, xs, indexing='ij')
            u = (t[None, None, :] - X[..., None]) / (S[..., None] * math.sqrt(2))
            if model == 'step':
                f = 0.5 * (1 + erf(u))
            elif model == 'line':
                f = np.exp(-(u**2))
            else:
                f = 0.5 * (
                    erf(u + w / 2 / (S[..., None] * math.sqrt(2))) - erf(u - w / 2 / (S[..., None] * math.sqrt(2)))
                )
            sf, sff = f.sum(-1), (f * f).sum(-1)
            sv, sfv = v.sum(), (f * v).sum(-1)
            det = n * sff - sf**2
            det = np.where(det > 1e-9, det, np.nan)
            A = (n * sfv - sf * sv) / det
            B = (sv - A * sf) / n
            res = ((B[..., None] + A[..., None] * f - v) ** 2).mean(-1)
            res = np.where(np.isfinite(res), res, np.inf)
            i, j = np.unravel_index(np.argmin(res), res.shape)
            r = float(math.sqrt(res[i, j]))
            if best is None or r < best['rms']:
                best = dict(sigma=float(S[i, j]), w=float(w), x0=float(X[i, j]), amp=float(A[i, j]), rms=r)
        out[model] = best
    out['best'] = min(('step', 'line', 'box'), key=lambda m: out[m]['rms'] if m != 'box' else out[m]['rms'] * 1.15)
    return out


def halfres_green(sb):
    offs = R.plane_offsets(sb['ph'], sb['origin'])
    pl, _ = v3n.planes_of(sb['win'], offs, sb['black'])
    return (pl[1] + pl[2]) / 2


def jpeg_luma(jpg):
    return np.asarray(Image.open(__import__('io').BytesIO(jpg)).convert('L'), np.float32)


def fmt_fit(f):
    return 'step s %.2f (rms %.1f) | line s %.2f (rms %.1f) | box w %.1f s %.2f (rms %.1f) | amp %.0f' % (
        f['step']['sigma'], f['step']['rms'], f['line']['sigma'], f['line']['rms'], f['box']['w'], f['box']['sigma'],
        f['box']['rms'], f['line']['amp'])  # fmt: skip


def summarise(rows, unit):
    out = {}
    for m in ('step', 'line', 'box'):
        s = np.array([r[m]['sigma'] for r in rows])
        out[m] = s
        print(
            '    %-4s sigma median %.2f mean %.2f sd %.2f min %.2f max %.2f %s'
            % (m, np.median(s), s.mean(), s.std(), s.min(), s.max(), unit)
        )
    w = np.array([r['box']['w'] for r in rows])
    print(
        '    box  width  median %.2f mean %.2f sd %.2f min %.2f max %.2f %s'
        % (np.median(w), w.mean(), w.std(), w.min(), w.max(), unit)
    )


def edge_fits(M, rel, box, tag, kind, plot=None):
    """RAW (half-res green) and JPEG (luma) profile fits at the strongest structures (kind 'edge' or 'line') of box"""
    sb, top = v3.window_bundle(M, rel, box)
    p = M.prep(rel)
    cx, cy = sb['crop'][0], sb['crop'][1]
    ox, oy = sb['origin']
    G = halfres_green(sb)
    reg = ((box[0] + cx - ox) / 2, (box[1] + cy - oy) / 2, (box[2] + cx - ox) / 2, (box[3] + cy - oy) / 2)
    pts, mask = ridge_points(G, reg, kind=kind, sm=1.5 if sb['iso'] > 3000 else 1.0)
    print('  [%s, %s detector] %s' % (tag, kind, rel))
    rows, shown = [], []
    for q in pts:
        t, v = profile(G, q, 0.5)
        f = fit(t, v)
        if f:
            print('    RAW at half-res (%.0f, %.0f) %s' % (q[0], q[1], fmt_fit(f)))
            rows.append(f)
            shown.append((t, v, f))
    if rows:
        print('   RAW half-res px, %d profiles' % len(rows))
        summarise(rows, 'half-res px')
    L = jpeg_luma(p['jpg'])
    jrows, jshown = [], []
    for q in pts:
        x, y = q[0] * 2 + ox - cx, q[1] * 2 + oy - cy
        jq = (x, y, q[2], q[3], q[4])
        t, v = profile(L, jq, 1.0, half=2 * HALF, lines=2 * LINES - 1)
        f = fit(t, v)
        if f:
            print('    JPEG at JPEG px (%.0f, %.0f) %s' % (x, y, fmt_fit(f)))
            jrows.append(f)
            jshown.append((t, v, f))
    if jrows:
        print('   JPEG luma, JPEG px, %d profiles (x0.5 = half-res px)' % len(jrows))
        summarise(jrows, 'JPEG px')
    if plot is not None and shown:
        plot.append((tag + ' ' + kind, shown, jshown))
    return rows, jrows


def n4_internals(M, rel, box, idx):
    sb, top = v3.window_bundle(M, rel, box)
    p = M.prep(rel)
    mos, info = v3n.pattern_correct(sb, top)
    offs = R.plane_offsets(sb['ph'], sb['origin'])
    a, nf, _ = v3n.noise_params(sb, 'n4')
    rd = v3n.tile_reads(mos, offs, sb['black'], list(sb['obv']), a, v3n.SUB, v3n.SUB // 2, True, nf, v3n.K_FLOOR)
    post, ns = v3n.subtile_read(rd)
    full = v3n.compute_v3n(sb, ('n4',), top)['n4']
    cx, cy = sb['crop'][0], sb['crop'][1]
    ox, oy = sb['origin']
    G = halfres_green(sb)
    reg = ((box[0] + cx - ox) / 2, (box[1] + cy - oy) / 2, (box[2] + cx - ox) / 2, (box[3] + cy - oy) / 2)
    _, mask = ridge_points(G, reg, kind='line', sm=1.5 if sb['iso'] > 3000 else 1.0)
    sel = rd['zr'] >= v3n.SUB_Z
    idxs = np.where(sel)[0]
    order = idxs[np.argsort(rd['r2'][idxs])]
    deciding = []
    if len(order):
        pos = v3n.SUB_Q * (len(order) - 1)
        deciding = sorted({int(order[int(math.floor(pos))]), int(order[int(math.ceil(pos))])})
    print(
        'n4 item %d: post4 %.4f n_sub %d selected %d (zr >= %.1f) quantile %.2f'
        % (idx, post, len(rd['r2']), ns, v3n.SUB_Z, v3n.SUB_Q)
    )
    print(
        '  stored n4 score of compute_v3n: %.4f; window n4 post_window %.4f; pattern info %s; a %.4g nf %.3g'
        % (
            full['post'],
            full['post_window'],
            {k: (round(v, 3) if isinstance(v, float) else v) for k, v in info.items()},
            a,
            nf,
        )
    )
    print(
        '  box = x0,y0,x1,y1 in JPEG px of the whole frame; zone box %s; line = share of the subtile on pixels whose thin-structure (Hessian) strength is >= 0.4 of the zone max'
        % (list(box),)
    )
    print('  k   box(JPEG px)              zr      z2      r2       pass  line%  deciding')
    cells = []
    for k in range(len(rd['r2'])):
        sx, sy = ox + rd['tj'][k], oy + rd['ti'][k]
        jb = (sx - cx, sy - cy, sx - cx + v3n.SUB, sy - cy + v3n.SUB)
        h0y, h0x = rd['ti'][k] // 2, rd['tj'][k] // 2
        h = v3n.SUB // 2
        lf = (
            float(mask[h0y : h0y + h, h0x : h0x + h].mean())
            if mask[h0y : h0y + h, h0x : h0x + h].size
            else float('nan')
        )
        print(
            '  %-3d %-26s %7.2f %7.2f %8.3f %-5s %5.0f %s'
            % (
                k,
                jb,
                rd['zr'][k],
                rd['z2'][k],
                rd['r2'][k],
                'yes' if sel[k] else 'no',
                100 * lf,
                'DECIDES' if k in deciding else '',
            )
        )
        cells.append((jb, bool(sel[k]), k in deciding, float(rd['zr'][k]), float(rd['r2'][k]), lf))
    if deciding:
        print('  sorted passing r2: %s' % np.round(np.sort(rd['r2'][idxs]), 3).tolist())
        print(
            '  quantile %.2f at position %.2f of %d: deciding subtiles %s (r2 %s)'
            % (
                v3n.SUB_Q,
                v3n.SUB_Q * (len(order) - 1),
                len(order),
                deciding,
                [round(float(rd['r2'][k]), 3) for k in deciding],
            )
        )
        print(
            '  mean line share of deciding subtiles %.0f%%, of all passing %.0f%%, of failing %.0f%%'
            % (
                100 * np.mean([c[5] for c in cells if c[2]]),
                100 * np.mean([c[5] for c in cells if c[1]]),
                100 * np.mean([c[5] for c in cells if not c[1]] or [float('nan')]),
            )
        )
    # image: JPEG colour of the window (JPEG px) at 2x, subtiles outlined
    wx0, wy0 = ox - cx, oy - cy
    wx1, wy1 = wx0 + sb['win'].shape[1], wy0 + sb['win'].shape[0]
    im = Image.open(__import__('io').BytesIO(p['jpg'])).convert('RGB').crop((wx0, wy0, wx1, wy1))
    z = 2
    im = im.resize((im.width * z, im.height * z), Image.LANCZOS)
    dr = ImageDraw.Draw(im)
    for jb, ps, dc, zr, r2, lf in cells:
        r = [(jb[0] - wx0) * z, (jb[1] - wy0) * z, (jb[2] - wx0) * z - 1, (jb[3] - wy0) * z - 1]
        if dc:
            dr.rectangle(r, outline=(255, 0, 255), width=4)
        elif ps:
            dr.rectangle(r, outline=(0, 255, 0), width=1)
    zb = [(box[0] - wx0) * z, (box[1] - wy0) * z, (box[2] - wx0) * z, (box[3] - wy0) * z]
    dr.rectangle(zb, outline=(255, 255, 0), width=2)
    im.save(os.path.join(DIAG, f'{idx}_n4.png'))
    return sb


def v2_cells(M, rel, box, idx):
    p = M.prep(rel)
    b = p['bundle']
    from field import rawcrop, rawfeat_cpp

    pooled = M.v2[rel]
    n = (box[2] - box[0]) // 4
    print(
        'RAW v2 per cell of item %d (pooled a %.4g nf %.3g); cell(row, col): r2post_v2 / state / other numbers'
        % (idx, float(pooled['noise_a']), float(pooled['noise_nf']))
    )
    for i in range(4):
        for j in range(4):
            cb = (box[0] + j * n, box[1] + i * n, box[0] + (j + 1) * n, box[1] + (i + 1) * n)
            (sx0, sy0, sx1, sy1), _ = rawfeat_cpp.box_window(
                cb, b['crop'][0], b['crop'][1], b['sensor'][0], b['sensor'][1]
            )
            win = np.ascontiguousarray(rawcrop.sensor(p['path'], sx0, sy0, sx1, sy1))
            sb = dict(b)
            sb.update(win=win, origin=(sx0, sy0))
            o = R.compute(sb, a=float(pooled['noise_a']), nf=float(pooled['noise_nf']))
            ks = {
                k: (round(v, 3) if isinstance(v, float) else v)
                for k, v in o.items()
                if isinstance(v, (int, float, str)) and k != 'state'
            }
            print(
                '  (%d,%d) r2post %s state %s %s'
                % (i, j, None if o.get('r2post_v2') is None else round(float(o['r2post_v2']), 3), o.get('state'), ks)
            )


def main():
    idxs = [int(a) for a in sys.argv[1:]] or [31, 25]
    os.makedirs(DIAG, exist_ok=True)
    items = json.load(open(os.path.join(OUT, 'items.json')))['items']
    M = measure.Measurer(os.path.join(OUT, 'work'), BASE)
    ids = [r['id'] for r in registry.READINGS]
    refs = json.load(open(os.path.join(OUT, 'work', 'ref_tiles_v3.json')))['tiles']
    for idx in idxs:
        it = items[idx]
        print('=' * 100)
        print(
            'ITEM %d %s ISO %s band %s box %s cards %s'
            % (idx, it['file'], it['iso'], it['band'], it['box'], it['cards'])
        )
        box = it['box']
        n4_internals(M, it['rel'], box, idx)
        v2_cells(M, it['rel'], box, idx)
        print('EDGE WIDTH, item zone')
        plots = []
        for kind in ('line', 'edge'):
            edge_fits(M, it['rel'], box, 'item', kind, plots)
        cand = [t for t in refs if t['band'] == it['band'] and t['rec']['c'] and t['rec'].get('v2') is not None]
        cand.sort(key=lambda t: -t['rec']['v2'])
        print('EDGE WIDTH, 3 reference tiles of band %s with the highest RAW v2 score' % it['band'])
        for t in cand[:3]:
            print(
                '  reference tile v2 score %.3f v1 %.3f jpeg %.3f' % (t['rec']['v2'], t['rec']['v1'], t['rec']['jpeg'])
            )
            for kind in ('line', 'edge'):
                edge_fits(M, t['rel'], t['box'], 'ref', kind, plots)
        plot_profiles(plots, os.path.join(DIAG, f'{idx}_profiles.png'))


def plot_profiles(plots, path):
    """first 4 RAW and first 4 JPEG profiles of each set with the best of the step / line fits drawn"""
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(len(plots), 8, figsize=(24, 2.4 * len(plots)), squeeze=False)
    for r, (name, raw, jp) in enumerate(plots):
        for c, (lab, sh) in enumerate([('RAW', raw[:4]), ('JPEG', jp[:4])]):
            for k, (t, v, f) in enumerate(sh):
                a = ax[r, c * 4 + k]
                a.plot(t, v, 'k.', ms=3)
                m = 'step' if f['step']['rms'] <= f['line']['rms'] else 'line'
                d = f[m]
                x = (t - d['x0']) / (d['sigma'] * math.sqrt(2))
                y = 0.5 * (1 + erf(x)) if m == 'step' else np.exp(-(x**2))
                ok = np.isfinite(v)
                A = np.stack([np.ones(ok.sum()), y[ok]], 1)
                cc, *_ = np.linalg.lstsq(A, v[ok], rcond=None)
                a.plot(t[ok], A @ cc, 'r-')
                a.set_title('%s %s %s s=%.2f' % (name, lab, m, d['sigma']), fontsize=7)
                a.tick_params(labelsize=6)
    fig.tight_layout()
    fig.savefig(path, dpi=70)
    plt.close(fig)


if __name__ == '__main__':
    main()
