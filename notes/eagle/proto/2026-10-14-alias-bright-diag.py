# PROTOTYPE, not runtime code.
"""Diagnose why the Alias Map lights bright defocused tiles (R52_9639, pigeon on bench).

Runs field/aliasmap.py's own maps on a window around the AF box, prints per-tile z, mean signal m (DN above black),
observed D sd, predicted D sd, and the ratio, and runs the hypothesis tests:
  plane noise   per-plane noise variance from a 3x3 Laplacian of G1 alone and of G2 alone (no shift, no G1/G2 pairing)
                on flat tiles, against the model v = a m + b  (tests H(a): model too low in bright tiles)
  gain          per-tile regression slope of D on S (tests H(b): spatially varying G1/G2 gain)
  spectrum      the 2-D power spectrum of D on lit tiles over the noise-only shape (tests H(c)/H(e): where the excess
                sits in frequency)
  blur          the mosaic planes blurred by sigma 3 sensor px plus synthetic Poisson-Gaussian noise of the model
                (tests H(b)-(d) together: no scene detail beyond Nyquist, exact noise model)
  blur-real     the same blur, but the real noise kept: real - blur(real) high-pass residual is NOT used; instead the
                planes are blurred then the real noise of the other plane pair is not available -> see note
Usage: python 2026-10-14-alias-bright-diag.py CR3 OUTDIR
"""

import json
import os
import sys

import numpy as np

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
)  # the repository root
from field import aliasmap, fastframe, rawcrop, rawedge, rawgate  # noqa: E402

T = aliasmap.TILE
SIDE = 2048  # sensor px of the analysed window, as ALIAS_MAX_SIDE


def gauss1d(sig):
    r = int(np.ceil(4 * sig))
    x = np.arange(-r, r + 1)
    k = np.exp(-0.5 * (x / sig) ** 2)
    return k / k.sum()


def blur(P, sig):
    """separable Gaussian blur of a plane, sigma in plane px, reflect padding"""
    k = gauss1d(sig)
    r = len(k) // 2
    Q = np.pad(P, r, mode='reflect')
    Q = np.apply_along_axis(lambda v: np.convolve(v, k, 'valid'), 0, Q)
    Q = np.apply_along_axis(lambda v: np.convolve(v, k, 'valid'), 1, Q)
    return Q


def tile_sum(x, ok, T=T):
    ny, nx = x.shape[0] // T, x.shape[1] // T
    return np.where(ok, x, 0.0)[: ny * T, : nx * T].reshape(ny, T, nx, T).sum((1, 3))


def tile_stats(G1, G2, off, a, b, wmb):
    """aliasmap maps + per-tile z, m, observed and predicted D variance"""
    M = aliasmap.alias_maps(G1, G2, off, a, b, wmb)
    z = aliasmap.tile_z(M)
    G2s = aliasmap.g2_on_g1(G2, off)
    mg = 0.5 * (G1 + G2s)
    mg = mg[aliasmap.MARGIN : -aliasmap.MARGIN, aliasmap.MARGIN : -aliasmap.MARGIN]
    n = tile_sum(np.ones(M['ok'].shape), M['ok'])
    m = tile_sum(mg, M['ok']) / n
    vo = tile_sum(M['D'] ** 2, M['ok']) / n
    vp = tile_sum(M['varD'], M['ok']) / n
    return M, z, m, vo, vp


def plane_noise(P, ok_tiles_shape):
    """per-tile noise variance of one plane from the 3x3 Laplacian [[0,1,0],[1,-4,1],[0,1,0]] (gain 20 on white noise),
    cropped to the alias maps' margin so the tiles line up"""
    L = np.zeros_like(P)
    L[1:-1, 1:-1] = P[:-2, 1:-1] + P[2:, 1:-1] + P[1:-1, :-2] + P[1:-1, 2:] - 4 * P[1:-1, 1:-1]
    mg = aliasmap.MARGIN
    L = L[mg:-mg, mg:-mg]
    ok = np.ones(L.shape, bool)
    n = tile_sum(np.ones(L.shape), ok)
    return tile_sum(L**2, ok) / n / 20.0


def main(path, out):
    row = fastframe.analyse(path, blur=False)
    rd = rawgate._noise_read(path, row)
    inf = rd['inf']
    a = float(rd['est']['a'])
    obv = rd['obv']
    b = 0.5 * (float(obv[1]) + float(obv[2]))
    black = inf['black']
    white = float(inf['white'])
    W, H = inf['sensor']
    cx, cy = inf['crop'][0], inf['crop'][1]
    bx = [int(v) for v in row['af_boxes'].split(';')[0].split(',')]
    xc, yc = (bx[0] + bx[2]) // 2 + cx, (bx[1] + bx[3]) // 2 + cy
    x0, y0 = max(0, xc - SIDE // 2) & ~1, max(0, yc - SIDE // 2) & ~1
    x1, y1 = min(W, x0 + SIDE), min(H, y0 + SIDE)
    mos = rawcrop.sensor(path, x0, y0, x1, y1)
    planes, offs = rawedge.planes_of(mos, inf['ph'], (x0, y0), black)
    G1, G2 = planes['G1'], planes['G2']
    wmb = white - 0.5 * (black[1] + black[2])
    info = dict(
        a=a,
        b=b,
        est={k: (float(v) if isinstance(v, (int, float, np.floating)) else v) for k, v in rd['est'].items()},
        black=list(map(float, black)),
        white=white,
        window=(x0, y0, x1, y1),
        af_box=bx,
        crop=(cx, cy),
        off=offs['G2'],
        iso=row.get('iso'),
    )
    print(json.dumps(info, default=str))

    # 1. real frame
    M, z, m, vo, vp = tile_stats(G1, G2, offs['G2'], a, b, wmb)
    mask = np.nan_to_num(z, nan=-1) >= 3
    drawn = mask & (aliasmap.neighbour_count(mask) >= 2)
    np.savez(out + '/real.npz', z=z, m=m, vo=vo, vp=vp, drawn=drawn)

    # plane noise via Laplacian (per plane, no pairing); flatness from the blurred-plane gradient
    v1 = plane_noise(G1, z.shape)[: z.shape[0], : z.shape[1]]
    v2 = plane_noise(G2, z.shape)[: z.shape[0], : z.shape[1]]
    vmod = a * m + b

    # local gradient of the scene (blurred G1, sigma 2 plane px), per tile mean |grad| in DN per plane px
    Gb = blur(G1, 2.0)
    gy, gx = np.gradient(Gb)
    gm = np.hypot(gx, gy)[aliasmap.MARGIN : -aliasmap.MARGIN, aliasmap.MARGIN : -aliasmap.MARGIN]
    gt = tile_sum(gm, np.ones(gm.shape, bool))[: z.shape[0], : z.shape[1]] / T**2

    # per-tile gain: slope of D on S within the tile (local mismatch); D here is the cleaned D (global fit removed)
    # 2. blurred mosaic planes (sigma 3 sensor px = 1.5 plane px) + model noise (Poisson-Gaussian: gain from a)
    rng = np.random.default_rng(1)
    res = {}
    for name, sig in (('blur3', 1.5),):
        B1, B2 = blur(G1, sig), blur(G2, sig)
        # blur(G1) and blur(G2) still differ by the half-px shift of their grids, as a smooth scene should
        N1 = B1 + rng.normal(0, 1, B1.shape) * np.sqrt(np.maximum(a * B1, 0) + b)
        N2 = B2 + rng.normal(0, 1, B2.shape) * np.sqrt(np.maximum(a * B2, 0) + b)
        _, zb, mb, vob, vpb = tile_stats(N1, N2, offs['G2'], a, b, wmb)
        # blurred, no noise added: residual D^2 of the smooth scene alone, in units of the model noise
        _, z0, _, vo0, vp0 = tile_stats(B1, B2, offs['G2'], a, b, wmb)
        res[name] = dict(z=zb, m=mb, vo=vob, vp=vp0, vo0=vo0)
    np.savez(out + '/blur.npz', zb=res['blur3']['z'], vo0=res['blur3']['vo0'], vob=res['blur3']['vo'])

    # 3. pure synthetic shot noise at the same per-tile luminance (flat tiles)
    flat = np.repeat(np.repeat(m, T, 0), T, 1)
    flat = np.pad(flat, aliasmap.MARGIN, mode='edge')
    flat = np.maximum(flat, 0)
    S1 = flat + rng.normal(0, 1, flat.shape) * np.sqrt(a * flat + b)
    S2 = flat + rng.normal(0, 1, flat.shape) * np.sqrt(a * flat + b)
    _, zs, _, vos, vps = tile_stats(S1, S2, offs['G2'], a, b, wmb)

    # tables
    ok = np.isfinite(z)
    q = np.quantile(m[ok], [0, 0.2, 0.4, 0.6, 0.8, 1.0])
    print('\nper luminance fifth (real frame): m range, n tiles, share z>=3, share drawn, median z, median vo/vp,')
    print('   median plane-noise (Laplacian) / model for G1, G2, median z blur3+noise, median z synth')
    for i in range(5):
        s = ok & (m >= q[i]) & (m <= q[i + 1])
        print(
            f'  {q[i]:7.0f}-{q[i + 1]:7.0f} n={s.sum():4d} z3={np.mean(z[s] >= 3):.3f} drawn={np.mean(drawn[s]):.3f}'
            f' zmed={np.median(z[s]):6.2f} vo/vp={np.median(vo[s] / vp[s]):.3f}'
            f' lapG1/mod={np.median(v1[s] / vmod[s]):.3f} lapG2/mod={np.median(v2[s] / vmod[s]):.3f}'
            f' zblur={np.nanmedian(res["blur3"]["z"][s]):6.2f} z3blur={np.mean(res["blur3"]["z"][s] >= 3):.3f}'
            f' zsyn={np.nanmedian(zs[s]):6.2f} z3syn={np.mean(zs[s] >= 3):.3f}'
            f' smooth_resid/vp={np.median(res["blur3"]["vo0"][s] / vp[s]):.4f}'
        )
    # flat tiles only: lowest gradient third
    gq = np.quantile(gt[ok], 1 / 3)
    print('\nflat tiles (gradient lowest third) per luminance fifth: n, z3, median vo/vp, lap/mod G1, G2')
    for i in range(5):
        s = ok & (m >= q[i]) & (m <= q[i + 1]) & (gt <= gq)
        if s.sum() < 5:
            continue
        print(
            f'  {q[i]:7.0f}-{q[i + 1]:7.0f} n={s.sum():4d} z3={np.mean(z[s] >= 3):.3f} vo/vp={np.median(vo[s] / vp[s]):.3f}'
            f' lapG1/mod={np.median(v1[s] / vmod[s]):.3f} lapG2/mod={np.median(v2[s] / vmod[s]):.3f}'
        )
    np.savez(out + '/extra.npz', v1=v1, v2=v2, gt=gt, zs=zs, m=m)
    # fit observed plane noise on flat tiles: v = a' m + b'
    s = ok & (gt <= gq)
    X = np.stack([m[s], np.ones(s.sum())], 1)
    for nm, vv in (('lapG1', v1), ('lapG2', v2)):
        c, *_ = np.linalg.lstsq(X, vv[s], rcond=None)
        print(f'fit {nm} on flat tiles: a\'={c[0]:.4f} b\'={c[1]:.1f}  (model a={a:.4f} b={b:.1f})')
    # fit of vo (D variance / (1+gs) / mean-removal factor) on flat tiles
    gs, _ = aliasmap.noise_gains()
    fac = (1 + gs) * (1 - 1 / 49)
    c, *_ = np.linalg.lstsq(X, vo[s] / fac, rcond=None)
    print(f'fit D-implied per-plane variance on flat tiles: a\'={c[0]:.4f} b\'={c[1]:.1f}')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
