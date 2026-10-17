# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the Region-Balanced Band Ladder (field/bandladder.py tile_features, rb_x, burst_scores) against the four test vectors of
the port spec (reference: notes/eagle/2026-10-17-bl-rb-reference.py of the research tree) to 1e-6, and the tile grid against the
zone. The test windows are built here with the reference's recipe (numpy default_rng, draws: texture, G1 noise, G2 noise).
Run from the repository root: python tools/check_bandladder_rb.py  (prints OK)"""

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from field import bandladder as bl  # noqa: E402

VECTORS = [  # name, seed, level DN, texture share, a, b, blur sigma plane px, expected RB
    ('T1 low ISO, sharp texture', 1, 1500.0, 0.10, 0.5, 20.0, 0.0, -32.6876520730),
    ('T2 low ISO, blurred 2 px', 1, 1500.0, 0.10, 0.5, 20.0, 2.0, -40.0084944872),
    ('T3 high ISO, sharp texture', 2, 800.0, 0.08, 35.0, 8800.0, 0.0, -35.0889592785),
    ('T4 dark, flat (floor-bound)', 3, 60.0, 0.0, 4.0, 400.0, 0.0, -37.2633873059),
]
E0 = {  # tile 0 octave energies of the spec
    'T1': [4137.7887972034, 3151.0697729452, 3062.6388687669, 3991.489856201, 2688.5557032342],
    'T4': [284.6615393309, 45.0241836852, 11.044482128, 4.1119282044, 1.9555666374],
}


def test_window(seed, level, texture, noise_a, noise_b, blur):
    """the spec's synthetic window: gradient, sinusoids and 1/f texture (blurred by blur plane px), Poisson-Gaussian noise"""
    rng = np.random.default_rng(seed)
    n = bl.WIN_PL
    yy, xx = np.mgrid[0:n, 0:n]
    f = np.hypot(np.fft.fftfreq(n)[:, None], np.fft.rfftfreq(n)[None, :])
    tex = np.fft.irfft2(np.fft.rfft2(rng.standard_normal((n, n))) / np.maximum(f, 1.0 / n), s=(n, n))
    clean = (
        level * (1.0 + 0.2 * xx / n)
        + 0.05 * level * np.sin(xx / 7.0) * np.cos(yy / 11.0)
        + texture * level * tex / tex.std()
    )
    if blur > 0:
        clean = np.fft.irfft2(np.fft.rfft2(clean) * np.exp(-2 * (math.pi * f * blur) ** 2), s=(n, n))
    clean = np.maximum(clean, 0.0)
    g1 = clean + rng.standard_normal((n, n)) * np.sqrt(noise_a * clean + noise_b)
    g2 = clean + rng.standard_normal((n, n)) * np.sqrt(noise_a * clean + noise_b)
    return g1, g2


def main():
    assert bl.ZONE_PL % bl.TILE_PL == 0 and bl.NT * bl.TILE_PL == bl.ZONE_PL, 'tiles must tile the zone exactly'
    cover = np.zeros((bl.ZONE_PL, bl.ZONE_PL), int)  # each zone pixel belongs to exactly one tile
    for i in range(bl.NT):
        for j in range(bl.NT):
            cover[i * bl.TILE_PL : (i + 1) * bl.TILE_PL, j * bl.TILE_PL : (j + 1) * bl.TILE_PL] += 1
    assert (cover == 1).all(), 'tile grid leaves a gap or overlaps'
    rbs = []
    for name, seed, level, tex, a, b, blur, want in VECTORS:
        g1, g2 = test_window(seed, level, tex, a, b, blur)
        f = bl.tile_features(g1, g2, (0.5, -0.5))
        rb = float(bl.rb_x(f['E'][None], f['mloc'][None], f['m'][None], a, b)[0])
        rbs.append(rb)
        assert abs(rb - want) < 1e-6, '%s: RB %.10f, expected %.10f' % (name, rb, want)
        k = name[:2]
        if k in E0:
            assert np.allclose(f['E'][0], E0[k], rtol=1e-6, atol=0), '%s: tile 0 energies differ' % name
        print('%s: RB %.10f (expected %.10f)' % (name, rb, want))
    assert rbs[0] > rbs[1], 'a sharper window must score higher'
    fs = [bl.tile_features(*test_window(*v[1:7]), (0.5, -0.5)) for v in VECTORS[:2]]  # burst_scores of two frames
    x, rel = bl.burst_scores(
        np.stack([f['E'] for f in fs]), np.stack([f['mloc'] for f in fs]), np.stack([f['m'] for f in fs]), 0.5, 20.0
    )
    assert abs(x[0] - VECTORS[0][-1]) < 1e-6 and abs(rel[0] + rel[1]) < 1e-9 and rel[0] > 0
    print('OK')


if __name__ == '__main__':
    main()
