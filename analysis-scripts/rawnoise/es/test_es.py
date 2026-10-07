# research spike, throwaway (Edge Spread, 2026-10-07). Synthetic check of es.py against the prototype's recovery numbers.
"""Renders a blurred straight edge on a non-square RGGB window (a = 2.633e-3 * ISO, b = (2.5 a)^2 + 19), runs
es.edge_spread and prints median sigma_hat [IQR] and the detail share, with and without R and B, plus a pure-noise null
and the time per call. Expect the prototype's behaviour: unbiased sigma at high contrast, detail share falling at high ISO."""

import numpy as np

import es as E

OFFS = ((0.0, 0.0), (0.0, 1.0), (1.0, 0.0), (1.0, 1.0))  # R, G1, G2, B (RGGB)
H, W = 288, 320  # sensor px of the window (non-square)
ZONE = (16, 16, W / 2 - 16, H / 2 - 16)


def noise(iso):
    a = 2.633e-3 * iso
    return a, (2.5 * a) ** 2 + 19.0


def render(f, a, b, rng):
    pl = []
    for off in OFFS:
        i, j = np.mgrid[0 : H // 2, 0 : W // 2].astype(float)
        m = np.maximum(f(2 * i + off[0], 2 * j + off[1]), 0.0)
        pl.append(a * rng.poisson(m / a) + rng.normal(0, np.sqrt(b), m.shape))
    return pl


def edge(th, s, lo, hi, off):
    ny, nx = np.sin(th), np.cos(th)
    return lambda y, x: lo + (hi - lo) * E.Phi(((y - H / 2) * ny + (x - W / 2) * nx - off) / s)


def main():
    rng = np.random.default_rng(1)
    for iso in (100, 800, 3200, 12800):
        a, b = noise(iso)
        obv = (b, b, b, b)
        for rgb in (False, True):
            row = 'ISO %5d %s' % (iso, 'rgb' if rgb else 'g  ')
            for s in (0.7, 1.5, 4.0):
                est, ms, det = [], [], 0
                for _ in range(8):
                    pl = render(edge(rng.uniform(0, np.pi), s, 600, 1400, rng.uniform(-1, 1)), a, b, rng)
                    r = E.edge_spread(pl, OFFS, a, obv, ZONE, rgb)
                    ms.append(r['ms'])
                    if r['state'] == 'detail':
                        det += 1
                        est.append(r['sigma'])
                med = np.median(est) if est else np.nan
                row += ' | true %.1f -> %5.2f detail %d/8' % (s, med, det)
            print(row, ' %.0f ms/zone' % np.mean(ms))
    a, b = noise(800)
    st = {}
    for _ in range(10):
        pl = [1000 + rng.normal(0, np.sqrt(a * 1000 + b), (H // 2, W // 2)) for _ in range(4)]
        s = E.edge_spread(pl, OFFS, a, (b,) * 4, ZONE)['state']
        st[s] = st.get(s, 0) + 1
    print('null (flat noise, ISO 800):', st)


if __name__ == '__main__':
    main()
