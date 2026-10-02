#!/usr/bin/env python3
"""Python box features (focus_abs, fa2) and cheap noise-corrected variants, for the high-ISO study.

usage: hiso_feats.py manifest FRAMES.csv --out feats.csv [-j 5]
       hiso_feats.py ladder LADDER.csv --out ladder_feats.csv [-j 5]

manifest: every frame is decoded as in frame.analyse (sharp.region around the af_box column, grey
crop decode) and measured. ladder: the ISO-ladder crops (JPEG files of the box + margin, synthetic
high-ISO noise on low-ISO frames, built by the library's high-ISO agent A) are measured as they are.

Columns: the production features fa_tile75, fa_tiles, fa_sn, fa_hf, fa_ob, fa_obn (fastbox.measure,
identical to focus_abs.measure) and per-frame noise statistics measured in the flattest quarter of
the 16 px blocks (the blocks noise_sigma uses), which give each operator its own noise level instead
of the white-noise formula (the "NLF per operator" idea of the library agents):
  n_gx2, n_gy2   variance of the central-difference gradients (per component)
  n_f2           variance of the OB_SF-blurred gradient magnitude components (outline fine scale)
  n_rng          mean local range (K_RANGE window) of the flat blocks
  n_pband        HF_BAND power of the flattest 128 px tiles of the crop (measured grain spectrum),
                 NaN when fewer than 3 usable tiles
and the variants:
  t75_nc     tile75 with the coherence computed on the noise-corrected structure tensor
             (Jxx - n_gx2, Jyy - n_gy2): grain no longer dilutes the coherence of real edges
  t75_nm     t75_nc and the steepness |g| taken as sqrt(max(|g|^2 - n_gx2 - n_gy2, 0))
  t75_nmr    t75_nm and the local range as sqrt(max(r^2 - n_rng^2, 1))
  hf_sub     log(max(P - Pn, 0.05 Pn) / Pn) with Pn the white-noise power of fa_sn (noise-energy
             subtraction on the production normalisation)
  hf_meas    the same with Pn = n_pband (the measured grain power in the band)
  ob_nlf     outline blur with the fine-gradient noise bias taken from n_f2 instead of
             2 sn^2 / (4 pi SF^4) (white noise); obn_nlf its point count
"""

import argparse, csv, os, sys
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, ROOT)
import numpy as np  # noqa: E402
from field import fastbox, focus_abs as fa, sharp, tjdec  # noqa: E402

NAN = float('nan')


def noise_stats(y):
    """per-operator noise statistics from the flattest quarter of the 16 px blocks"""
    H, W = (y.shape[0] // 16) * 16, (y.shape[1] // 16) * 16
    out = dict(n_gx2=NAN, n_gy2=NAN, n_f2=NAN, n_rng=NAN, n_pband=NAN)
    if H < 32 or W < 32:
        return out
    lr = sharp.local_range(y)
    rb = lr[:H, :W].reshape(H // 16, 16, W // 16, 16).mean((1, 3))
    q = rb <= np.quantile(rb, 0.25)
    gx, gy = fa._grads(y)
    fx, fy = fa._grads(fa._gblur(y, fa.OB_SF))

    def bvar(a):
        # interior blocks only would be cleaner; the gradients are zero on the outer 1 px ring, which
        # the flattest blocks rarely touch
        return float(np.median(a[:H, :W].reshape(H // 16, 16, W // 16, 16).var((1, 3))[q]))

    out['n_gx2'], out['n_gy2'] = bvar(gx), bvar(gy)
    out['n_f2'] = bvar(fx) + bvar(fy)
    out['n_rng'] = float(np.median(rb[q]))
    # grain power in the HF band from the flattest 128 px tiles (mid-grey: not clipped)
    t = 128
    if y.shape[0] >= t and y.shape[1] >= t:
        win = np.outer(np.hanning(t), np.hanning(t))
        f = np.fft.fftfreq(t)
        rad = np.hypot(f[:, None], f[None, :])
        band = (rad >= fa.HF_BAND[0]) & (rad < fa.HF_BAND[1])
        tiles = []
        for i in range(0, y.shape[0] - t + 1, t // 2):
            for j in range(0, y.shape[1] - t + 1, t // 2):
                a = y[i : i + t, j : j + t]
                mu = float(a.mean())
                if 16 <= mu <= 240:
                    tiles.append((float(lr[i : i + t, j : j + t].mean()), i, j))
        if len(tiles) >= 3:
            tiles.sort()
            sel = tiles[: max(3, len(tiles) // 5)]
            P = [
                float(
                    (np.abs(np.fft.fft2((y[i : i + t, j : j + t] - y[i : i + t, j : j + t].mean()) * win)) ** 2)[
                        band
                    ].mean()
                )
                for _, i, j in sel
            ]
            out['n_pband'] = float(np.median(P))
    return out


def tile_values_nc(y, box, ns, mode):
    """focus_abs._tile_values with noise corrections (mode: 'nc', 'nm', 'nmr'); on the window cut"""
    yw, (x0, y0, x1, y1), _, _ = fa._window(y, box)
    gx, gy = fa._grads(yw)
    jxx, jyy, jxy = fa._gblur(gx * gx, 1.5), fa._gblur(gy * gy, 1.5), fa._gblur(gx * gy, 1.5)
    B = (slice(y0, y1), slice(x0, x1))
    a = np.maximum(jxx[B] - ns['n_gx2'], 0)
    b = np.maximum(jyy[B] - ns['n_gy2'], 0)
    c = jxy[B]
    keep = np.sqrt((a - b) ** 2 + 4 * c**2) / (a + b + 1e-6) >= fa.COH
    m = np.hypot(gx[B], gy[B])
    if mode in ('nm', 'nmr'):
        m = np.sqrt(np.maximum(m * m - ns['n_gx2'] - ns['n_gy2'], 0))
    r = sharp.local_range(yw)[B]
    rr = np.sqrt(np.maximum(r * r - ns['n_rng'] ** 2, 1)) if mode == 'nmr' else r
    vals = []
    for ty in range(y0, max(y0 + 1, y1 - fa.TILE // 2), fa.TILE):
        for tx in range(x0, max(x0 + 1, x1 - fa.TILE // 2), fa.TILE):
            sb = (slice(ty - y0, min(ty + fa.TILE, y1) - y0), slice(tx - x0, min(tx + fa.TILE, x1) - x0))
            sel_ = keep[sb] & (r[sb] >= fa.FLOOR)
            v = m[sb][sel_]
            if v.size < 400:
                continue
            s = sel_ & (m[sb] >= np.quantile(v, 0.9))
            if s.sum() >= fa.MIN_EDGE_PX:
                vals.append(float(np.median(m[sb][s] / rr[sb][s])))
    return (float(np.quantile(vals, 0.75)) if vals else NAN), len(vals)


def _outline_points_bias(y, box, sn, bias):
    """copy of focus_abs._outline_points with the fine-gradient noise bias as an argument
    (production: 2 sn^2 / (4 pi SF^4)). Per-point blur sigma of the box's major step edges (the estimator of outline_blur):
    dict of arrays ey, ex (points in y px), nx, ny (unit gradient), sb (blur sigma px),
    w (coarse gradient, the weight), k (point passes the amplitude floor and the
    step-edge ratio cap); None when the box has fewer than fa.OB_MIN_N candidate points"""
    x0, y0, x1, y1 = box
    if not np.isfinite(sn):
        return None
    H, W = y.shape
    rows, cols = np.arange(H)[y0:y1], np.arange(W)[x0:x1]  # the box as slicing y clips it
    if rows.size == 0 or cols.size == 0:
        return None
    fx, fy = fa._grads(fa._gblur(y, fa.OB_SF))
    cx, cy = fa._grads(fa._gblur(y, fa.OB_SC))
    jxx, jyy, jxy = fa._gblur(cx * cx, 3), fa._gblur(cy * cy, 3), fa._gblur(cx * cy, 3)
    # The rest is element-wise, so each value is computed only where it is used: the coarse
    # gradient over the box + 1 px (NMS neighbours, edge-replicated at y's border), the angle over
    # the box, the coherence at the NMS maxima, the fine gradient at the points and along their normals.
    r0, r1, c0, c1 = int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1
    e0, e1, f0, f1 = max(r0 - 1, 0), min(r1 + 1, H), max(c0 - 1, 0), min(c1 + 1, W)
    p = np.hypot(cx[e0:e1, f0:f1], cy[e0:e1, f0:f1])
    if (e0, e1, f0, f1) != (r0 - 1, r1 + 1, c0 - 1, c1 + 1):  # the box touches y's border
        p = np.pad(p, ((1 - r0 + e0, 1 - e1 + r1), (1 - c0 + f0, 1 - f1 + c1)), mode='edge')
    bh, bw = r1 - r0, c1 - c0
    gc = p[1 : 1 + bh, 1 : 1 + bw]
    ang = (np.round(np.arctan2(cy[r0:r1, c0:c1], cx[r0:r1, c0:c1]) / (np.pi / 4)) % 4).astype(int)
    nms = np.zeros_like(gc, bool)
    for a, (dy, dx) in enumerate(((0, 1), (1, 1), (1, 0), (1, -1))):
        nms |= (
            (ang == a)
            & (gc >= p[1 + dy : 1 + dy + bh, 1 + dx : 1 + dx + bw])
            & (gc >= p[1 - dy : 1 - dy + bh, 1 - dx : 1 - dx + bw])
        )
    iy, ix = np.nonzero(nms)  # row-major, as np.nonzero over the whole array
    ey, ex = iy + r0, ix + c0
    a, b, c = jxx[ey, ex], jyy[ey, ex], jxy[ey, ex]
    keep = np.sqrt((a - b) ** 2 + 4 * c**2) / (a + b + 1e-9) >= 0.5
    iy, ix, ey, ex = iy[keep], ix[keep], ey[keep], ex[keep]
    if ey.size < fa.OB_MIN_N:
        return None
    w = gc[iy, ix]
    nx, ny = cx[ey, ex] / (w + 1e-9), cy[ey, ex] / (w + 1e-9)
    gfm = np.hypot(fx[ey, ex], fy[ey, ex])
    for t in (-3, -2, -1, 1, 2, 3):
        py, px = (
            np.clip(np.round(ey + t * ny).astype(int), 0, H - 1),
            np.clip(np.round(ex + t * nx).astype(int), 0, W - 1),
        )
        gfm = np.maximum(gfm, np.hypot(fx[py, px], fy[py, px]))
    gfc = np.sqrt(np.maximum(gfm**2 - bias, 0))
    r = np.clip(gfc / (w + 1e-9), 1.0005, None)
    sb = np.sqrt(np.clip((fa.OB_SC**2 - r**2 * fa.OB_SF**2) / (r**2 - 1), 0.25, 100))
    k = (w * np.sqrt(2 * np.pi * (sb**2 + fa.OB_SC**2)) >= max(fa.OB_AMIN, 8 * sn)) & (r <= fa.OB_RSTEP)
    return dict(ey=ey, ex=ex, nx=nx, ny=ny, sb=sb, w=w, k=k)


def outline_nlf(y, box, sn, nf2):
    """focus_abs.outline_blur with the measured fine-gradient noise power nf2 as the bias in place of
    the white-noise 2 sn^2 / (4 pi SF^4); the amplitude gate stays max(50, 8 sn)"""
    if not (np.isfinite(sn) and np.isfinite(nf2)):
        return NAN, 0
    yw, bw, _, _ = fa._window(y, box)
    return fa.outline_stat(_outline_points_bias(yw, bw, sn, nf2))


def features(y, box, iso):
    y = np.asarray(y, np.float32)
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0, x1, y1 = max(2, x0), max(2, y0), min(y.shape[1] - 2, x1), min(y.shape[0] - 2, y1)
    o = fastbox.measure(y, (x0, y0, x1, y1), iso)
    o.pop('fa_p', None)
    o.pop('fa_band', None)
    keys = ('t75_nc', 't75_nm', 't75_nmr', 'hf_sub', 'hf_meas', 'ob_nlf', 'obn_nlf')
    o.update({k: NAN for k in keys})
    o.update(noise_stats(y))
    if x1 - x0 < 32 or y1 - y0 < 32 or not np.isfinite(o['n_gx2']):
        return o
    for mode in ('nc', 'nm', 'nmr'):
        o['t75_' + mode], o['tiles_' + mode] = tile_values_nc(y, (x0, y0, x1, y1), o, mode)
    if np.isfinite(o['fa_hf']):
        P = np.exp(o['fa_hf'])  # box band power / white-noise power
        o['hf_sub'] = float(np.log(max(P - 1, 0.05)))
        if np.isfinite(o['n_pband']) and np.isfinite(o['fa_sn']):
            Pn_white = o['fa_sn'] ** 2 * (np.hanning(128) ** 2).sum() ** 2
            Pm = o['n_pband'] / Pn_white  # measured grain power, same unit
            o['hf_meas'] = float(np.log(max(P - Pm, 0.05 * Pm) / Pm))
    o['ob_nlf'], o['obn_nlf'] = outline_nlf(y, (x0, y0, x1, y1), o['fa_sn'], o['n_f2'])
    return o


def job(a):
    kind, row = a
    try:
        if kind == 'manifest':
            from core import af_bird

            _, jpg = af_bird.read_cr3(row['path'])
            W, H, _ = tjdec.header(jpg)
            b = [float(v) for v in row['af_box'].split(',')]
            mbox = (max(0, b[0]), max(0, b[1]), min(W, b[2]), min(H, b[3]))
            R, bb = sharp.region(mbox, W, H)
            y = tjdec.decode_gray(jpg, R)
            box = (bb[0] - R[0], bb[1] - R[1], bb[2] - R[0], bb[3] - R[1])
            iso = float(row['iso'])
            key = dict(path=row['path'])
        else:
            with open(row['jpg'], 'rb') as f:
                y = tjdec.decode_gray(f.read())
            box = [float(v) for v in row['box'].split(',')]
            iso = float(row['iso_equiv'])
            key = dict(idx=row['idx'], rung=row['rung'], iso_equiv=row['iso_equiv'], src_path=row['src_path'])
        o = features(y, box, iso)
        return {**key, 'rc': 0, **o}
    except Exception as e:
        return {
            **(dict(path=row.get('path')) if kind == 'manifest' else dict(idx=row['idx'], rung=row['rung'])),
            'rc': -1,
            'err': f'{type(e).__name__}: {e}',
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('kind', choices=('manifest', 'ladder'))
    ap.add_argument('csv')
    ap.add_argument('--out', required=True)
    ap.add_argument('-j', type=int, default=5)
    ap.add_argument('--n', type=int, default=0)
    a = ap.parse_args()
    rows = list(csv.DictReader(open(a.csv)))
    if a.n:
        rows = rows[: a.n]
    with ProcessPoolExecutor(a.j) as ex:
        res = list(ex.map(job, [(a.kind, r) for r in rows], chunksize=4))
    keys = []
    for r in res:
        keys += [k for k in r if k not in keys]
    with open(a.out, 'w', newline='') as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(res)
    print(f'{len(res)} rows, {sum(1 for r in res if r["rc"])} errors -> {a.out}')


if __name__ == '__main__':
    main()
