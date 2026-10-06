# THROWAWAY: white-noise calibration of the Hann factors of rawdetail_v2 (sd of z on pure noise).
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import rawdetail_v2 as R


def white_win(H, W, a, b, mean, rng):
    s = np.full((H, W), mean, np.float64)
    return (rng.poisson(s / a) * a + rng.normal(0, np.sqrt(b), s.shape)).astype(np.float32)


def run(H=240, n=200, a=3.0, b=150.0, mean=2500.0, seed=1):
    """sd of z_REF, z_B2, tile z (REF), pooled tile hi z over n white-noise windows (RGGB, black 0)"""
    rng = np.random.default_rng(seed)
    ph = np.array([[0, 1], [2, 3]])
    offs = R.plane_offsets(ph, (0, 0))
    zs = {k: [] for k in ('ref', 'b2', 'tile', 'pool', 'fine')}
    nv = a * mean + b
    for _ in range(n):
        pl, mn = R.split(white_win(H, H, a, b, mean, rng), offs, 0)
        g1, g2 = pl[1] - mn[1], pl[2] - mn[2]
        sp = R.g1g2_spectrum(g1, g2, offs)
        sx, nn, n2 = R.fine_sums(sp)
        var0 = np.full(len(R.FC), 0.5 * nv * sp['e1'] * nv * sp['e2'])
        zs['ref'].append(R.zband(sx, nn, n2, var0, R.REF_BINS, 1.0)[1])
        zs['b2'].append(R.zband(sx, nn, n2, var0, R.B2_BINS, 1.0)[1])
        zs['fine'].append(R.zband(sx, nn, n2, var0, (8,), 1.0)[1])
        ts = R.tile_stats(g1 + mn[1], g2 + mn[2], offs, a, b, b, 1.0)
        zs['tile'].append(ts['c_ref'] / np.sqrt(ts['v_ref']))
        zs['pool'].append(ts['c_hi'].sum() / np.sqrt(ts['v_hi'].sum()))
    return {k: (np.concatenate(v) if k == 'tile' else np.array(v)) for k, v in zs.items()}


if __name__ == '__main__':
    for H in (240, 512):
        z = run(H, n=200 if H < 300 else 80)
        print(H, {k: (round(float(v.mean()), 3), round(float(v.std()), 3), v.size) for k, v in z.items()})
