import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys

sys.path.insert(0, '.')
sys.path.insert(0, PATHS.REPO)
from core import af_bird as A
from tk import *


def binw(Hm, aspect):
    a = A.MARK / aspect
    x0, x1 = 1.5 * a, 1 - 1.5 * a
    y0, y1 = A.RULER[0] + 0.004, A.RULER[1] - 0.004
    e = np.linspace(x0, x1, A.RULER_BINS + 1)
    w = []
    for u0, u1 in zip(e[:-1], e[1:]):
        q = A.apply(Hm, [(u0, y0), (u1, y0), (u0, y1), (u1, y1)])
        w.append(min(q[1, 0], q[3, 0]) - max(q[0, 0], q[2, 0]))
    return np.array(w)


def peak(u, v, method='auth'):
    v = np.asarray(v, float)
    if not np.isfinite(v).all() or v.max() <= 0:
        return None
    if method == 'auth':
        return A.focus_on_ruler(list(zip(u, v)))[0]
    vs = np.convolve(v, np.ones(3) / 3, mode='same')
    vs[0], vs[-1] = vs[1], vs[-2]
    k = int(np.argmax(vs))
    if vs[k] < 1.4 * np.median(vs) or k in (0, len(v) - 1):
        return None
    if method == 'centroid':  # centroid of the part above half-way between median and peak, contiguous around k
        thr = np.median(vs) + 0.5 * (vs[k] - np.median(vs))
        i = k
        while i > 0 and vs[i - 1] > thr:
            i -= 1
        j = k
        while j < len(v) - 1 and vs[j + 1] > thr:
            j += 1
        w = vs[i : j + 1] - thr
        return float((u[i : j + 1] * w).sum() / w.sum())
