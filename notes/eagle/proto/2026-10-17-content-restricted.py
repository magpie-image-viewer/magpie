# PROTOTYPE, not runtime code. eagle 2026-10-17, note notes/eagle/2026-10-17-noedge-sky-box.md
"""Content Map and content-restricted RAW Detail (lum_r2post) for an AF box that is mostly empty sky.

Problem. lum_r2post is the log10 ratio of the fine band (0.15-0.25 cycles per sensor px) to the coarse band (0.05-0.10)
of the (G1 + G2) x (R + B) cross spectrum over the WHOLE box, Hann-windowed (field/rawfeat.py lum_features). On a box
that is mostly sky:
  1. both band sums are pure noise, so r2 is the log of a ratio of two zero-mean noises: heavy tailed, sign of S_REF
     decides between -3.0 (S_REF <= 0) and anything up to +1;
  2. the posterior shrinkage uses 1 / z^2 from z values that are about 2x too large (adjacent Hann-windowed DFT cells
     are correlated, the band sum's variance is not n x the per-cell variance), so it trusts that ratio too much;
  3. the Hann window weights the box centre; content in a corner gets about 5 % of the weight.

Method here (readable, slow, numpy only):
  content_map      per tile of the box, the coarse-band (DoG, 0.01-0.05 cycles per sensor px) energy of
                   G1 x G2 (green-pair rule: noise-unbiased product) over its noise power. Blur tolerant: a soft subject
                   keeps its coarse structure, flat sky has none after the band-pass (smooth gradients are rejected).
  restricted_lum   the lum_features sums of field/rawfeat.py on 128 sensor px tiles, summed over the content tiles only,
                   with the band-sum variance corrected for the Hann cell correlation (KAPPA), and no ratio when the
                   coarse band is not detected on the content (z_REF < Z_REF_MIN): the reading is 'nodetail'.
  coverage         content share of the box (area of content tiles / box area).

Units: sensor px for windows and tiles; half px (one Bayer-plane sample) inside content_map; DN above black.
Run: python 2026-10-17-content-restricted.py            synthetic test
     python 2026-10-17-content-restricted.py REAL ...   real frames (needs rawpy and the replay stage JSONs)
"""

import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
from field import rawfeat  # noqa: E402

# Hann-windowed DFT cells: neighbour correlation 2/3 (lag 1) and 1/6 (lag 2) per axis for white noise. A cross-spectrum
# product of two independent white fields correlates as rho^2: per axis 1 + 2 (4/9) + 2 (1/36) = 1.944; two axes 3.78,
# so the band-sum sd is sqrt(3.78) = 1.94 times what lum_from_sums assumes (derived; checked numerically in
# synthetic_null(): sd of z on pure noise 1.95 at 256 px, 1.60 at 1024 px, where the annulus edge cells see fewer
# neighbours inside the band).
KAPPA = 1.94
Z_REF_MIN = 5.0  # coarse band must be detected at 5 sigma (after KAPPA) for the ratio to be a reading
TILE = 128  # sensor px, RAW Detail tiles
CMAP_TILE = 32  # half px (64 sensor px), Content Map tiles
DOG = (1.5, 6.0)  # half px, Gaussian sigmas of the content band-pass
CONTENT_SNR = 1.0  # coarse-band signal power >= noise power in that band: visible structure
TILE_CONTENT_MIN = 0.5  # a RAW Detail tile counts when at least half of it is content


# ---------------------------------------------------------------------------------------------------------- helpers
def gauss_kernel(sigma):
    r = int(np.ceil(4 * sigma))
    x = np.arange(-r, r + 1, dtype=np.float64)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    return k / k.sum()


def blur(img, sigma):
    """separable Gaussian blur with edge padding (numpy only)"""
    k = gauss_kernel(sigma)
    r = len(k) // 2
    p = np.pad(img, r, mode='edge')
    p = np.apply_along_axis(lambda v: np.convolve(v, k, mode='valid'), 1, p)
    p = np.apply_along_axis(lambda v: np.convolve(v, k, mode='valid'), 0, p)
    return p


def dog_noise_gain():
    """sum of the squared 2-D DoG kernel: the variance gain of white noise through the band-pass"""
    n = 64
    d = np.zeros((2 * n + 1, 2 * n + 1))
    d[n, n] = 1.0
    k = blur(d, DOG[0]) - blur(d, DOG[1])
    return float((k**2).sum())


# ------------------------------------------------------------------------------------------------------ Content Map
def content_map(g1, g2, a, b):
    """per CMAP_TILE x CMAP_TILE half-px tile: snr = mean(bp(G1) bp(G2)) / noise variance of bp(G1).

    g1, g2  green planes, DN above black (half-res, same shape; their half-px offset does not matter at these
            frequencies)
    a, b    noise model var = a m + b (DN^2), m the local mean in DN
    Returns (snr per tile, boolean content per tile)."""
    bp1 = blur(g1, DOG[0]) - blur(g1, DOG[1])
    bp2 = blur(g2, DOG[0]) - blur(g2, DOG[1])
    prod = bp1 * bp2  # noise terms of G1 and G2 are independent: E[prod] = signal power in the band
    m = 0.5 * (blur(g1, DOG[1]) + blur(g2, DOG[1]))
    vn = (a * np.maximum(m, 0) + b) * dog_noise_gain()  # noise variance of bp(G1) per px
    H, W = g1.shape
    ny, nx = H // CMAP_TILE, W // CMAP_TILE
    snr = np.zeros((ny, nx))
    for i in range(ny):
        for j in range(nx):
            s = np.s_[i * CMAP_TILE : (i + 1) * CMAP_TILE, j * CMAP_TILE : (j + 1) * CMAP_TILE]
            snr[i, j] = prod[s].mean() / vn[s].mean()
    return snr, snr >= CONTENT_SNR


# -------------------------------------------------------------------------------------- content-restricted RAW Detail
def tile_sums(win, ph, black, obv, origin):
    """the a-independent lum_features sums of one tile (field/rawfeat.py)"""
    f = rawfeat.lum_features(win, ph, black, obv, 1.0, origin=origin)
    return {k: f[k] for k in ('S_B2', 'S_REF', 'n_B2', 'n_REF', 'mean', 'ob', 'w2')}


def tile_var(s, a):
    """noise variance of the cross-spectrum per cell of one tile (as lum_from_sums), DN^4"""
    nR, nG1, nG2, nB = ((a * max(m, 0.0) + v) * s['w2'] / 4 for m, v in zip(s['mean'], s['ob']))
    return (nG1 + nG2) * (nR + nB)


def restricted_lum(sums_list, a, shift=0.0):
    """lum_r2post / z values from the sums of the chosen tiles.

    z = sum S / (KAPPA sqrt(sum vpb n)); no ratio (state 'nodetail', lum_r2post None) when z_REF < Z_REF_MIN."""
    if not sums_list:
        return dict(state='nocontent', lum_r2post=None, lum_z2_log10=None, z_B2=np.nan, z_REF=np.nan, r2=np.nan)
    sb2 = sum(s['S_B2'] for s in sums_list)
    sref = sum(s['S_REF'] for s in sums_list)
    vb2 = sum(tile_var(s, a) * s['n_B2'] for s in sums_list)
    vref = sum(tile_var(s, a) * s['n_REF'] for s in sums_list)
    z2 = sb2 / (KAPPA * np.sqrt(vb2))
    zr = sref / (KAPPA * np.sqrt(vref))
    if zr < Z_REF_MIN:
        # content is there (the Content Map found coarse structure at 0.01-0.05 cycles per sensor px) but the
        # 0.05-0.10 band is not detected on it: the blur is larger than about 4 sensor px. That is a soft reading, not
        # a missing one: r2 NaN, which posterior() reads as -3.0 shrunk toward the prior (about -1.65)
        return dict(
            state='nodetail',
            lum_r2post=rawfeat.posterior(float('nan'), z2, zr, shift),
            lum_z2_log10=float(np.log10(max(z2, rawfeat.Z_FLOOR))),
            z_B2=z2,
            z_REF=zr,
            r2=np.nan,
        )
    r2 = float(np.log10(max(sb2, 1e-3 * sref) / sref))
    return dict(
        state='detail',
        lum_r2post=rawfeat.posterior(r2, z2, zr, shift),
        lum_z2_log10=float(np.log10(max(z2, rawfeat.Z_FLOOR))),
        z_B2=z2,
        z_REF=zr,
        r2=r2,
    )


def planes(win, ph, black, origin):
    offs = rawfeat.plane_offsets(ph, origin)
    return [win[r::2, c::2].astype(np.float64) - black[k] for k, (r, c) in enumerate(offs)]


def analyse(win, ph, black, obv, a, origin, box_in_win):
    """everything for one window: whole-box reading (as runtime), content map, restricted reading, coverage.

    box_in_win: (x0, y0, x1, y1) of the target box inside win, sensor px."""
    b = float(np.mean([obv[1], obv[2]]))
    _, g1, g2, _ = planes(win, ph, black, origin)
    snr, content = content_map(g1, g2, a, b)
    # content share of the target box (content-map tiles whose centre falls inside the box)
    bx0, by0, bx1, by1 = box_in_win
    cy = (np.arange(content.shape[0]) + 0.5) * CMAP_TILE * 2
    cx = (np.arange(content.shape[1]) + 0.5) * CMAP_TILE * 2
    inbox = ((cy[:, None] >= by0) & (cy[:, None] < by1)) & ((cx[None, :] >= bx0) & (cx[None, :] < bx1))
    share = float(content[inbox].mean()) if inbox.any() else 0.0
    whole = rawfeat.lum_features(win, ph, black, obv, a, origin=origin)
    # RAW Detail tiles: TILE x TILE sensor px inside the box, kept when >= TILE_CONTENT_MIN of their map is content
    chosen, all_t = [], []
    for y in range(by0 & ~1, by1 - TILE + 1, TILE):
        for x in range(bx0 & ~1, bx1 - TILE + 1, TILE):
            s = tile_sums(win[y : y + TILE, x : x + TILE], ph, black, obv, (origin[0] + x, origin[1] + y))
            i0, i1 = y // (2 * CMAP_TILE), (y + TILE) // (2 * CMAP_TILE)
            j0, j1 = x // (2 * CMAP_TILE), (x + TILE) // (2 * CMAP_TILE)
            frac = float(content[i0:i1, j0:j1].mean()) if content[i0:i1, j0:j1].size else 0.0
            all_t.append(s)
            if frac >= TILE_CONTENT_MIN:
                chosen.append(s)
    return dict(
        whole=dict((k, whole[k]) for k in ('lum_r2post', 'lum_z2_log10', 'z_B2', 'z_REF', 'r2')),
        tiles_all=restricted_lum(all_t, a),
        restricted=restricted_lum(chosen, a),
        n_tiles=len(all_t),
        n_content_tiles=len(chosen),
        content_share=share,
    )


# ------------------------------------------------------------------------------------------------------- synthetic
def mosaic_from_scene(scene, ph, a, b, black, rng):
    """RGGB mosaic of a grey scene (DN above black) with Poisson-Gaussian noise (Gaussian approximation)"""
    H, W = scene.shape
    out = np.empty((H, W))
    out[:] = scene
    out = out + rng.normal(0, 1, (H, W)) * np.sqrt(a * np.maximum(scene, 0) + b)
    return out + black


def synthetic_scene(H, W, blur_sigma, rng, corner=0.12):
    """flat sky 900 DN with a slow gradient; a dark subject (300 DN) with a 1/f^2 texture in the top-right corner
    covering `corner` of the area; the subject blurred by a Gaussian of blur_sigma sensor px"""
    yy, xx = np.mgrid[0:H, 0:W]
    sky = 900 + 60 * xx / W + 40 * yy / H
    side = np.sqrt(corner)
    subj = (xx > W * (1 - side)) & (yy < H * side)
    f = np.fft.fft2(rng.normal(0, 1, (H, W)))
    fy, fx = np.meshgrid(np.fft.fftfreq(H), np.fft.fftfreq(W), indexing='ij')
    tex = np.real(np.fft.ifft2(f / np.maximum(np.hypot(fx, fy), 1.0 / H)))
    tex = 80 * tex / tex.std()
    scene = np.where(subj, 300 + tex, sky)
    if blur_sigma > 0:
        g = np.exp(-2 * (np.pi * blur_sigma) ** 2 * (fx**2 + fy**2))
        scene = np.real(np.fft.ifft2(np.fft.fft2(scene) * g))
    return scene


def synthetic_null():
    """sd of z_B2 / z_REF of rawfeat.lum_features on pure noise (KAPPA check)"""
    rng = np.random.default_rng(1)
    ph = np.array([[0, 1], [1, 2]], np.int8)
    a, b, black = 3.0, 250.0, 2048.0
    z = []
    for _ in range(100):
        img = black + 800 + rng.normal(0, np.sqrt(a * 800 + b), (256, 256))
        f = rawfeat.lum_features(img, ph, black, [b] * 4, a)
        z.append((f['z_B2'], f['z_REF']))
    z = np.array(z)
    print('null 256 px: sd z_B2 %.2f, sd z_REF %.2f (KAPPA %.2f)' % (z[:, 0].std(), z[:, 1].std(), KAPPA))


def synthetic_test():
    ph = np.array([[0, 1], [1, 2]], np.int8)
    a, b, black = 3.0, 250.0, 2048.0
    H, W = 1024, 1536
    print('synthetic: 1024 x 1536 sensor px box, subject in the top-right corner, ISO 1250-like noise (a 3, b 250)')
    print(' corner  blur | whole r2post  z_REF | restricted state r2post z_REF | share  tiles')
    for corner in (0.12, 0.5):
        for s in (0.0, 1.0, 3.0, 6.0):
            vals = []
            for seed in range(4):
                rng = np.random.default_rng(100 + seed)
                win = mosaic_from_scene(synthetic_scene(H, W, s, rng, corner), ph, a, b, black, rng)
                r = analyse(win, ph, [black] * 4, [b] * 4, a, (0, 0), (0, 0, W, H))
                vals.append(r)
            w = np.array([v['whole']['lum_r2post'] for v in vals])
            wz = np.array([v['whole']['z_REF'] for v in vals])
            rr = [v['restricted'] for v in vals]
            rp = np.array([x['lum_r2post'] if x['lum_r2post'] is not None else np.nan for x in rr])
            rz = np.array([x['z_REF'] for x in rr])
            sh = np.array([v['content_share'] for v in vals])
            nt = np.array([v['n_content_tiles'] for v in vals])
            print(
                f' {corner:5.2f} {s:5.1f} | {np.nanmean(w):7.2f} {np.nanmean(wz):8.1f} | '
                f'{",".join(x["state"][0] for x in rr):8s} {np.nanmean(rp):6.2f} {np.nanmean(rz):7.1f} | '
                f'{sh.mean():.2f} {nt.mean():5.1f}'
            )
    # pure sky
    vals = []
    for seed in range(4):
        rng = np.random.default_rng(200 + seed)
        win = mosaic_from_scene(synthetic_scene(H, W, 0, rng, 0.0), ph, a, b, black, rng)
        vals.append(analyse(win, ph, [black] * 4, [b] * 4, a, (0, 0), (0, 0, W, H)))
    print(
        ' sky only: whole r2post',
        [round(v['whole']['lum_r2post'], 2) for v in vals],
        'restricted',
        [v['restricted']['state'] for v in vals],
        'share',
        [round(v['content_share'], 3) for v in vals],
    )


# ------------------------------------------------------------------------------------------------------- real frames
def real(names, card, replay):
    import rawpy

    out = {}
    for name in names:
        st = lambda k: json.load(open(f'{replay}/{name}/stages/{k}'))  # noqa: E731
        s1, s2 = st('01-raw-decode.json')['outputs'], st('02-dark-strip-noise.json')
        o = s2['outputs']
        a = o['frame_noise_a']
        if a is None:
            print(name, 'no own noise slope a: skipped')
            continue
        wx0, wy0, wx1, wy1 = s2['inputs']['window_sensor_px']
        ph = np.array(s1['bayer_phase'], np.int8)
        with rawpy.imread(f'{card}/{name}.CR3') as r:
            win = r.raw_image[wy0:wy1, wx0:wx1].astype(np.float64)
        M = rawfeat.MARGIN
        res = analyse(
            win,
            ph,
            o['black_measured'],
            o['read_noise_variance_R_G1_G2_B'],
            a,
            (wx0, wy0),
            (M, M, win.shape[1] - M, win.shape[0] - M),
        )
        out[name] = res
        w, t, rr = res['whole'], res['tiles_all'], res['restricted']
        print(
            f'{name} share {res["content_share"]:.3f} tiles {res["n_content_tiles"]}/{res["n_tiles"]} | whole r2 {w["r2"]:.2f} '
            f'zREF {w["z_REF"]:.1f} post {w["lum_r2post"]:.2f} | all-tiles {t["state"]} zREF {t["z_REF"]:.1f} '
            f'post {t["lum_r2post"]} | content {rr["state"]} r2 {rr["r2"]:.2f} zB2 {rr["z_B2"]:.1f} zREF {rr["z_REF"]:.1f} '
            f'post {rr["lum_r2post"]}'
        )
    return out


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'REAL':
        card, replay, outp = sys.argv[2], sys.argv[3], sys.argv[4]
        res = real(sys.argv[5:], card, replay)
        json.dump(res, open(outp, 'w'), indent=1, default=float)
    else:
        synthetic_null()
        synthetic_test()
