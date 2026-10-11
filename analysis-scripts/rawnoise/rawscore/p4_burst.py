# THROWAWAY (raw-scoring, 2026-10-11). Not runtime. numpy only. HUMAN labels (the 854 set, scratch copy via m1_models.load).
"""p4: within-burst pair accuracy of the merged10 RAW model (LOBO logits of p1_fit.npz: RN_PDM) against merged9n (SHIP) on
the 854 set. Pairs are two frames of one burst with different grades; the model must put the sharper one higher.
binary: sharp (grade 3) against not sharp; ordinal: every pair with a different 4-level grade. Also top-1: the frame the model
puts first is a frame with the burst's best grade (bursts with both a sharp and a not sharp frame). Bootstrap over bursts (1000, seed 20261006).
Usage: p4_burst.py  Output: stdout"""

import os

import numpy as np

import m1_models as M1

OUT = os.environ['FUSCAL_OUT']
S, X, _ = M1.load()
z = np.load(os.path.join(OUT, 'p1_fit.npz'))
grp, g, iso = S['grp'], S['ord'], S['iso']
M = {'merged10 (RN_PDM)': z['RN_PDM'], 'merged9n (SHIP)': z['SHIP']}
ub = np.unique(grp)


def stats(sel):
    """per burst: [binary correct, binary pairs, ordinal correct (ties 0.5), ordinal pairs, top1 hit, top1 eligible] per model"""
    out = {k: [] for k in M}
    for b in ub:
        m = (grp == b) & sel
        gg = g[m]
        for k, v in M.items():
            s = v[m]
            bc = bp = oc = op = 0
            for i in range(len(gg)):
                for j in range(len(gg)):
                    if gg[i] > gg[j]:
                        r = 1.0 if s[i] > s[j] else 0.5 if s[i] == s[j] else 0.0
                        oc += r
                        op += 1
                        if gg[i] == 3:
                            bc += r
                            bp += 1
            t1 = th = 0
            if (gg == 3).any() and (gg < 3).any():
                t1 = 1
                th = int(gg[int(np.argmax(s))] == 3)
            out[k].append([bc, bp, oc, op, th, t1])
    return {k: np.array(v) for k, v in out.items()}


def tab(sel, name, rng):
    st = stats(sel)
    keys = list(M)

    def val(a, idx):
        t = a[idx]
        return [
            t[:, 0].sum() / max(t[:, 1].sum(), 1),
            t[:, 2].sum() / max(t[:, 3].sum(), 1),
            t[:, 4].sum() / max(t[:, 5].sum(), 1),
        ]

    n = len(ub)
    base = {k: val(st[k], np.arange(n)) for k in keys}
    bs = []
    for _ in range(1000):
        idx = rng.integers(0, n, n)
        bs.append({k: val(st[k], idx) for k in keys})
    print(
        f'\n## {name}: bursts with pairs {int((st[keys[0]][:, 3] > 0).sum())}, binary pairs {int(st[keys[0]][:, 1].sum())}, ordinal pairs {int(st[keys[0]][:, 3].sum())}, top-1 bursts {int(st[keys[0]][:, 5].sum())}'
    )
    for j, mn in enumerate(('binary pair acc', 'ordinal pair acc', 'top-1 (best-grade frame first)')):
        for k in keys:
            a = np.array([b[k][j] for b in bs])
            lo, hi = np.percentile(a, [2.5, 97.5])
            print(f'  {mn:32s} {k:20s} {base[k][j]:.3f} [{lo:.3f}, {hi:.3f}]')
        d = np.array([b[keys[0]][j] - b[keys[1]][j] for b in bs])
        lo, hi = np.percentile(d, [2.5, 97.5])
        print(
            f'  {mn:32s} paired merged10 - merged9n {base[keys[0]][j] - base[keys[1]][j]:+.3f} [{lo:+.3f}, {hi:+.3f}]'
        )


rng = np.random.default_rng(20261006)
tab(np.ones(len(g), bool), 'all', rng)
tab(iso >= 6400, 'ISO >= 6400', np.random.default_rng(20261006))
tab((iso >= 1600) & (iso < 6400), 'ISO 1600-5000', np.random.default_rng(20261006))
