# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/numpy_order_check.py - canary for the float32 summation order web/engine/frame.cpp reproduces (never
imported at runtime). fastsharp.measures takes box_mean and box_std as yb.mean() and yb.std() of a strided float32 view;
frame.cpp's np_mean_std sums blocks of max(1, 8192 // w) whole rows, each pairwise as numpy's loops_utils, into a
float32 accumulator, and the squared deviations pairwise in one run (numpy 2.5). This script checks that the installed
numpy still does exactly that on random views; a numpy that changed its order fails here (then the browser's columns
and the native ones part). Exit 1 on a mismatch. Run from anywhere: python web/tests/numpy_order_check.py
"""

import sys

import numpy as np

f32 = np.float32


def pairwise(a):
    n = len(a)
    if n < 8:
        r = f32(0)
        for v in a:
            r = f32(r + v)
        return r
    if n <= 128:
        r = [f32(v) for v in a[:8]]
        i = 8
        while i < n - n % 8:
            for j in range(8):
                r[j] = f32(r[j] + a[i + j])
            i += 8
        res = f32(f32(f32(r[0] + r[1]) + f32(r[2] + r[3])) + f32(f32(r[4] + r[5]) + f32(r[6] + r[7])))
        while i < n:
            res = f32(res + a[i])
            i += 1
        return res
    n2 = n // 2
    n2 -= n2 % 8
    return f32(pairwise(a[:n2]) + pairwise(a[n2:]))


def mean_std(yb):
    h, w = yb.shape
    k = max(1, 8192 // w)
    acc = f32(0)
    for r in range(0, h, k):
        acc = f32(acc + pairwise(np.ascontiguousarray(yb[r : r + k]).ravel()))
    m = f32(acc / f32(yb.size))
    d = yb - m
    d = d * d
    return m, np.sqrt(f32(pairwise(d.ravel()) / f32(yb.size)))


bad = 0
rng = np.random.default_rng(2026)
for i in range(12):
    y = (rng.random((int(rng.integers(200, 900)), int(rng.integers(200, 1300)))) * 255).round().astype(np.float32)
    a, b = int(rng.integers(1, 80)), int(rng.integers(1, 80))
    c, e = int(rng.integers(a + 16, y.shape[0] - 1)), int(rng.integers(b + 16, y.shape[1] - 1))
    yb = y[a:c, b:e]
    m, s = mean_std(yb)
    ok = m == yb.mean() and s == yb.std()
    bad += not ok
    print(f'{yb.shape}: {"same" if ok else "DIFFERENT"}')
print(f'numpy {np.__version__}: {12 - bad}/12 views summed in the order frame.cpp reproduces')
sys.exit(1 if bad else 0)
