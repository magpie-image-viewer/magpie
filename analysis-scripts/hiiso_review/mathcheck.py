"""Maths audit checks, 2026-11-11 (magpie). Synthetic only, no RAWs, no labels. Throwaway numeric checks of three formulas:
 A. Frame Noise slope (sharplib src/rawnoise.cpp): per mean bin the lower quartile of the tile variances over kWhiteQ25 is paired with the
    MEDIAN tile mean. When the variance changes with the mean inside a bin, the lower quartile belongs to a lower mean than the median.
 B. Detail SNR / Empty Target noise-only SD (field/emptytarget.py): kappa sigma^2 sqrt(nb) / N with sigma^2 at the window's MEAN level.
    Noise whose variance follows the brightness (var = a m + b) is not stationary inside a window that holds dark and bright parts.
 C. Level v3 posterior (field/levelv3.py): a frame whose only reading is censored (cutoff at the Nyquist pin) gets a median that
    depends on where U_GRID starts.
Usage: mathcheck.py REPO (the magpie checkout)."""

import math, sys
import numpy as np

sys.path.insert(0, sys.argv[1])
rng = np.random.default_rng(7)

print(
    'A. Frame Noise slope: recovered a / true a (numpy copy of the bin, quantile and weighted fit; tile variance scatter sd 4.75 % so that q25 = 0.968)'
)
KQ25, KBINS, KMIN = 0.9679090819887177, 16, 8


def fit_a(m, v, b):
    e = np.geomspace(m.min(), m.max() * 1.0001, KBINS + 1)
    k = np.clip(np.searchsorted(e, m, side='right') - 1, 0, KBINS - 1)
    xb, yb, nb = [], [], []
    for q in range(KBINS):
        s = k == q
        if s.sum() < KMIN:
            continue
        xb.append(np.median(m[s]))
        yb.append(np.quantile(v[s], 0.25) / KQ25)
        nb.append(s.sum())
    xb, yb, nb = map(np.array, (xb, yb, nb))
    w = nb / np.maximum(yb, 1e-9) ** 2
    return float(np.sum(w * xb * (yb - b)) / np.sum(w * xb * xb))


for name, a, b in (
    ('ISO 100-like (a 0.6, b 20)', 0.6, 20.0),
    ('ISO 12800 (a 34.8, b 8827)', 34.8, 8827.0),
    ('ISO 51200 (a 131.8, b 115353)', 131.8, 115353.0),
):
    row = []
    for lo, hi in ((800, 1600), (300, 3000), (50, 8000)):
        r = []
        for _ in range(40):
            m = np.exp(rng.uniform(math.log(lo), math.log(hi), 1500))
            v = (a * m + b) * (1 + 0.0475 * rng.standard_normal(m.size))
            r.append(fit_a(m, v, b) / a)
        row.append(f'means {lo}-{hi} DN: {np.mean(r):.3f} (sd {np.std(r):.3f})')
    print(f'  {name:30} ' + '   '.join(row))

print(
    '\nB. Noise-only SD of the band sums: simulated SD over the formula kappa (a m_mean + b) sqrt(nb) / N (coarse, mid, fine); 240 x 240 plane px, 300 draws'
)
from field import emptytarget as E

H = W = 240
win = np.outer(E._tukey(H, E.TUKEY_ALPHA), E._tukey(W, E.TUKEY_ALPHA))
mk = E._masks(H, W)
N, W2s, kap = H * W, float(np.sum(win**2)), E._kappa(win)
ph = np.exp(-2j * math.pi * (np.fft.fftfreq(H)[:, None] * 0.5 + np.fft.fftfreq(W)[None, :] * -0.5))


def bands(G1, G2):
    d1, _ = E._detrend(G1)
    d2, _ = E._detrend(G2)
    C = np.real(np.fft.fft2(d1 * win) * np.conj(np.fft.fft2(d2 * win) * ph))
    return [float(C[k].sum()) / (N * W2s) for k in mk]


yy, xx = np.mgrid[0:H, 0:W]
scenes = {
    'flat 1060 DN': np.full((H, W), 1060.0),
    'half 300 / half 3000 DN (smooth step, 12 px)': 300 + 2700 / (1 + np.exp(-(xx - W / 2) / 3.0)),
    'bright blob 4000 on 300 (sd 30 px)': 300 + 3700 * np.exp(-((xx - 120) ** 2 + (yy - 120) ** 2) / (2 * 30.0**2)),
}
for name, a, b in (('ISO 12800', 34.8, 8827.0), ('ISO 25600', 68.0, 34504.0)):
    for sn, L in scenes.items():
        var = a * L + b
        for mode, vv in (('noise follows the level', var), ('same mean variance, flat', np.full_like(var, var.mean()))):
            out = np.array(
                [
                    bands(L + np.sqrt(vv) * rng.standard_normal((H, W)), L + np.sqrt(vv) * rng.standard_normal((H, W)))
                    for _ in range(300)
                ]
            )
            f = [kap * (a * L.mean() + b) * math.sqrt(k.sum()) / N for k in mk]
            print(
                f'  {name} {sn:46} {mode:26} '
                + ' '.join(f'{out[:, i].std() / f[i]:5.2f}' for i in range(3))
                + f'   fine-band z shift of the mean {out[:, 2].mean() / f[2]:+.2f}'
            )

print(
    '\nC. Level v3, the only reading a Spectral Cutoff at its Nyquist pin (no Box Edges): posterior median u and S against where the u grid starts (airy 1.05 px, Ln 0)'
)
from field import levelv3 as L3

f = dict(fa_tile75=None, raw_cut=0.25, c_zc=2.5, sn_ref=L3.S0, airy=1.05, tdf=1.5, ew_s=None)
for lo in (-0.5, -1.0, -2.0, -4.0):
    L3.U_GRID = np.arange(lo, 7.0, 0.01)
    r = L3.level_of(f, False)
    print(f'  grid from {lo:5.1f}: u1 {r["u1"]:+.3f}  u2 {r["u2"]:+.3f}  u_lim {r["u_lim"]:+.3f}  S {r["S"]:.1f}')
