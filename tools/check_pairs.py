#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check of Pair Rating's fit (field/pairs.py), numpy only, no raw file needed.

usage: python3 tools/check_pairs.py

A simulated observer (logistic psychometric function in log2 D, 75 % correct at a step of W log2 units, ties near 50 %)
judges the pairs the adaptive pairing picks, for a 20-frame burst with true D from 1.6 to 7 px and the six anchors. The
fit must put the frames back on the px scale: the median error of log2 D and the rank correlation are checked against
limits (W 0.35, 300 judgements: error below 0.35 log2 units, rho above 0.88), and the Davidson fit is checked on
a hand case (a clear win gives t_i > t_j). Also the a trous shrink on pure noise (it must remove most of the variance)
and the equalisation (both crops end with the noisier one's variance). The registration (match_part) on synthetic
scenes: a template cut from a noisy scene is found at the shifted place in a noisier copy (position exact, score over
SCORE_MIN even where the plain correlation is lower), and a different scene is refused. Exit status 1 on a failure.
"""

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from field import pairs  # noqa: E402


def simulate(n_judgements, W, seed, n_frames=20):
    rng = np.random.default_rng(seed)
    true = np.log2(rng.uniform(1.6, 7.0, n_frames))
    b = pairs.Burst('sim', 'sim', [f'f{i}' for i in range(n_frames)])
    b.items = list(b.names) + [f'anchor:{d:g}' for d in pairs.ANCHOR_D]
    b.ok = [True] * n_frames
    b.mach = [None] * n_frames
    logD = np.concatenate([true, np.log2(np.hypot(pairs.ANCHOR_D, pairs.D_BASE))])
    beta = math.log(3) / W
    for _ in range(n_judgements):
        pr = b.next_pair(rng)
        if pr is None:
            break
        i, j = pr
        if rng.random() < 0.5:
            i, j = j, i
        p = 1 / (1 + math.exp(-beta * (logD[j] - logD[i])))
        o = 0.5 if abs(p - 0.5) < 0.1 and rng.random() < 0.3 else (1.0 if rng.random() < p else 0.0)
        b.comps.append((i, j, o, i))
        k = (min(i, j), max(i, j))
        b.pair_n[k] = b.pair_n.get(k, 0) + 1
    sol = b.solve()
    if not sol['ok_scale']:
        return None
    est = sol['u']
    rho = np.corrcoef(np.argsort(np.argsort(est)), np.argsort(np.argsort(true)))[0, 1]
    cover = float(np.mean(np.abs(est - true) <= 1.96 * sol['se']))
    return float(np.median(np.abs(est - true))), float(rho), cover, len(b.comps)


def check_registration():
    """match_part on synthetic G1 planes -> number of failed checks"""
    bad = 0
    rng = np.random.default_rng(3)
    H = pairs.SEARCH // 2 - 1
    t = pairs.TMPL // 2

    def scene(seed):
        r = np.random.default_rng(seed)
        z = pairs.lowpass(r.standard_normal((H + 80, H + 80)), 5.0)
        return 800.0 + 70.0 * z / z.std()

    def noisy(x, a, b, r):
        return x + np.sqrt(a * x + b) * r.standard_normal(x.shape)

    S = scene(1)
    iy, ix = 37, 52  # where the template lies in the search plane
    for name, (a, b), (a2, b2) in (
        ('same noise', (0.5, 4.0), (0.5, 4.0)),
        ('very noisy frame', (0.5, 4.0), (60.0, 400.0)),
    ):
        T = noisy(S[60 : 60 + t, 60 : 60 + t], a, b, rng)
        B = noisy(S[60 - iy : 60 - iy + H, 60 - ix : 60 - ix + H], a2, b2, rng)
        m = pairs.match_part(T, B, (a, b), (a2, b2))
        ok = (
            (m['iy'], m['ix']) == (iy, ix)
            and not m['edge']
            and m['score'] >= pairs.SCORE_MIN
            and m['ncc'] >= pairs.NCC_MIN
        )
        print(
            f"registration, {name}: found ({m['iy']}, {m['ix']}) of ({iy}, {ix}), ncc {m['ncc']:.2f}, ceil {m['ceil']:.2f}, score {m['score']:.2f}"
        )
        bad += not ok
    T = noisy(S[60 : 60 + t, 60 : 60 + t], 0.5, 4.0, rng)
    B = noisy(scene(2)[:H, :H], 0.5, 4.0, rng)
    m = pairs.match_part(T, B, (0.5, 4.0), (0.5, 4.0))
    print(f"registration, other scene: ncc {m['ncc']:.2f}, score {m['score']:.2f} (must stay under {pairs.SCORE_MIN})")
    bad += not (m['score'] < pairs.SCORE_MIN)
    return bad


def main():
    bad = 0
    t, cov = pairs.fit_bt(2, [(0, 1, 1.0)] * 3)
    print('hand case: t', np.round(t, 3))
    bad += not (t[0] > t[1])
    res = [simulate(300, 0.35, s) for s in range(10)]
    res = [r for r in res if r]
    err, rho, cover = (np.median([r[k] for r in res]) for k in (0, 1, 2))
    print(
        f'W 0.35, 300 judgements, {len(res)} runs: median |err log2 D| {err:.3f} (x{2**err:.2f}), rank rho {rho:.3f}, 95 % band covers {cover:.2f}, judgements used {np.median([r[3] for r in res]):.0f}'
    )
    bad += not (err < 0.35 and rho > 0.88)
    rng = np.random.default_rng(0)
    z = rng.standard_normal((200, 200)) * 10.0
    s = pairs.wiener_shrink(z, 0.0, 100.0)
    print('shrink on pure noise: sd out/in %.3f' % (s[8:-8, 8:-8].std() / z[8:-8, 8:-8].std()))
    bad += not (s[8:-8, 8:-8].std() < 0.6 * z[8:-8, 8:-8].std())
    r2 = np.random.default_rng(1)
    xa = 500.0 + np.sqrt(0.5 * 500 + 4.0) * r2.standard_normal((300, 300))
    xb = 500.0 + np.sqrt(2.0 * 500 + 30.0) * r2.standard_normal((300, 300))
    a = pairs.equalise_to(xa, (0.5, 4.0), 500.0, (2.0, 30.0), r2)
    b = pairs.equalise_to(xb, (2.0, 30.0), 500.0, (2.0, 30.0), r2)
    ab = (2.0, 30.0)
    va, vb = a.var(), b.var()
    print(
        f'equalise: var A {va:.0f}, var B {vb:.0f} (A started at {0.5 * 500 + 4:.0f}, target {ab[0] * 500 + ab[1]:.0f})'
    )
    bad += not (abs(va - vb) < 0.1 * vb)
    bad += check_registration()
    print('FAIL' if bad else 'OK')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
