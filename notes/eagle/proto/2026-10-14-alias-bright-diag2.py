# PROTOTYPE, not runtime code.
"""Follow-up of 2026-10-14-alias-bright-diag.py: (1) the Alias Map z of R52_9639 with the pool slope a (ISO 640,
park1, 6 frames, median 1.48) and with the flat-tile slope fitted on the frame (1.70, b' 78) instead of the frame's own
Frame Noise estimate (0.608, rel. se 0.46); (2) uniform synthetic Poisson-Gaussian fields at fixed luminance (the model
holds exactly): the false rate of z >= 3. Usage: python ...diag2.py CR3"""

import sys

import numpy as np

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
)  # the repository root
from field import aliasmap, fastframe, rawcrop, rawedge, rawgate  # noqa: E402

path = sys.argv[1]
row = fastframe.analyse(path, blur=False)
rd = rawgate._noise_read(path, row)
inf, obv = rd['inf'], rd['obv']
b = 0.5 * (float(obv[1]) + float(obv[2]))
W, H = inf['sensor']
cx, cy = inf['crop'][:2]
bx = [int(v) for v in row['af_boxes'].split(',')]
xc, yc = (bx[0] + bx[2]) // 2 + cx, (bx[1] + bx[3]) // 2 + cy
x0, y0 = (xc - 1024) & ~1, (yc - 1024) & ~1
mos = rawcrop.sensor(path, x0, y0, x0 + 2048, y0 + 2048)
P, offs = rawedge.planes_of(mos, inf['ph'], (x0, y0), inf['black'])
wmb = float(inf['white']) - 2048.15
mg = aliasmap.MARGIN
S2 = 0.5 * (P['G1'] + aliasmap.g2_on_g1(P['G2'], offs['G2']))[mg:-mg, mg:-mg]
T = aliasmap.TILE
ny, nx = S2.shape[0] // T, S2.shape[1] // T
m = S2[: ny * T, : nx * T].reshape(ny, T, nx, T).mean((1, 3))
q = np.quantile(m, [0, 0.2, 0.4, 0.6, 0.8, 1])
for a, bb, lab in (
    (float(rd['est']['a']), b, 'frame a'),
    (1.48, b, 'pool a 1.48'),
    (1.70, b, 'flat-fit a 1.70, b dark strip'),
    (1.70, 78.0, "flat-fit a 1.70, b' 78"),
):
    M = aliasmap.alias_maps(P['G1'], P['G2'], offs['G2'], a, bb, wmb)
    z = aliasmap.tile_z(M)
    k = np.nan_to_num(z, nan=-1) >= 3
    d = k & (aliasmap.neighbour_count(k) >= 2)
    s = ' '.join(
        f'{np.mean(k[(m >= q[i]) & (m <= q[i + 1])]):.3f}/{np.mean(d[(m >= q[i]) & (m <= q[i + 1])]):.3f}'
        for i in range(5)
    )
    print(f'{lab:32s} z3/drawn by luminance fifth: {s}  all drawn {d.mean():.3f}')
rng = np.random.default_rng(7)
for mm in (60, 300, 1200, 3000, 6000):
    zs = []
    for rep in range(4):
        G = [mm + rng.normal(0, 1, (300, 300)) * np.sqrt(1.48 * mm + b) for _ in range(2)]
        zs.append(aliasmap.tile_z(aliasmap.alias_maps(G[0], G[1], (0.5, -0.5), 1.48, b, wmb)).ravel())
    zs = np.concatenate(zs)
    print(f'uniform synthetic m={mm}: n={zs.size} median z {np.median(zs):+.2f} share z>=3 {np.mean(zs >= 3):.4f}')


def render(out_png, a_list):
    """side-by-side: the window (G1 plane, gamma) with the drawn tiles tinted, one panel per slope a"""
    from PIL import Image

    g = np.clip(S2 / np.quantile(S2, 0.995), 0, 1) ** 0.45
    panels = []
    for a in a_list:
        M = aliasmap.alias_maps(P['G1'], P['G2'], offs['G2'], a, b, wmb)
        z = aliasmap.tile_z(M)
        k = np.nan_to_num(z, nan=-1) >= 3
        d = k & (aliasmap.neighbour_count(k) >= 2)
        big = np.zeros(S2.shape, bool)
        big[: ny * T, : nx * T] = np.repeat(np.repeat(d, T, 0), T, 1)
        rgb = np.stack([g, g, g], -1)
        rgb[big] = 0.55 * rgb[big] + 0.45 * np.array([1.0, 0.2, 1.0])
        panels.append((rgb * 255).astype(np.uint8))
    im = Image.fromarray(np.concatenate(panels, 1)).resize((len(a_list) * 600, 600))
    im.save(out_png)


render(sys.argv[2], [float(rd['est']['a']), 1.48])

# region breakdown: the sunlit bench back (defocused, top-right of the window: tile rows < 0.40 ny, cols > 0.55 nx)
# against the rest; median z, share z>=3 and share drawn per slope
reg = np.zeros((ny, nx), bool)
reg[: int(0.40 * ny), int(0.55 * nx) :] = True
for a in (float(rd['est']['a']), 1.48, 1.70):
    M = aliasmap.alias_maps(P['G1'], P['G2'], offs['G2'], a, b, wmb)
    z = aliasmap.tile_z(M)
    k = np.nan_to_num(z, nan=-1) >= 3
    d = k & (aliasmap.neighbour_count(k) >= 2)
    for lab, s in (('bench back (defocused)', reg), ('rest', ~reg)):
        print(
            f'a={a:.3f} {lab:24s} n={s.sum():4d} m_med={np.median(m[s]):6.0f} z_med={np.nanmedian(z[s]):+6.2f}'
            f' z>=3 {np.mean(k[s]):.3f} drawn {np.mean(d[s]):.3f}'
        )

# proposed fix B: carry the slope's own uncertainty into the tile's standard error.
# var(excess) = 2 S sum v^2 (noise) + (sum dvarD/da * a_se)^2 (model): dvarD/da = m (1 + gs) per px, so
# se_model = a_se * sum(m) * (1 + gs) * mean-removal factor = a_se * sum(varD - b-part) / a; computed on the tile sums.
gs, Sg = aliasmap.noise_gains()
a_se = float(rd['est']['a_se'])
for a, ase, lab in ((float(rd['est']['a']), a_se, 'frame a, own a_se'), (1.48, 0.05 * 1.48, 'pool a, 5 % floor')):
    M = aliasmap.alias_maps(P['G1'], P['G2'], offs['G2'], a, b, wmb)
    ok = M['ok']

    def ts(x):
        return np.where(ok, x, 0.0)[: ny * T, : nx * T].reshape(ny, T, nx, T).sum((1, 3))

    exc = ts(M['D'] ** 2 - M['varD'])
    se_n = np.sqrt(2.0 * Sg * ts((M['varD'] / (1 + gs)) ** 2))
    vshot = ts(M['varD']) - ts(np.full(ok.shape, b * (1 + gs) * (1 - 1 / 49)))  # the a m part of the tile's sum var_D
    se_m = ase / a * vshot
    z2 = exc / np.sqrt(se_n**2 + se_m**2)
    k = np.nan_to_num(z2, nan=-1) >= 3
    d = k & (aliasmap.neighbour_count(k) >= 2)
    print(f'fix B {lab:20s}: bench back drawn {np.mean(d[reg]):.3f}, rest drawn {np.mean(d[~reg]):.3f}')
