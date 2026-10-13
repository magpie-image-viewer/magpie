# PROTOTYPE, not runtime code. eagle, 2026-10-12. numpy only. HUMAN grades (854 set rating scale v1; near-miss v2).
"""Sharpest Region readings against the user's grades and against merged11.

Readings (sharper = higher score):
  sr     -log2 s of the whole-frame sharpest region (held-out blocks)
  sr_all -log2 s of the same region, all blocks
  br     -log2 s of the sharpest region inside the AF box grown by one tile
  m11    the merged11 logit (854: leave-one-burst-out; near-miss: shipped constants), strict_z.npz of the burst-46 work
Metrics: within-burst binary pair accuracy (sharp vs not sharp, ties 0.5) with a burst-bootstrap 95 % CI, pooled AUC,
coverage (rows with a reading); per ISO band; paired difference against m11 on the rows where both exist.
Usage: py.sh 2026-10-12-sharpest-region-eval.py ALL.jsonl STRICT_Z.npz AF_NM_DIR"""

import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('st', os.path.join(HERE, '2026-10-12-b46-strictness.py'))
ST = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ST)
import m1_models as M1  # noqa: E402


def pairs_acc(score, y, grp, rows):
    """within-burst binary pair accuracy over rows (bool), sharp (y 1) against not sharp (y 0)"""
    num, den, per = 0.0, 0, {}
    for g in np.unique(grp[rows]):
        m = rows & (grp == g)
        s, t = score[m], y[m]
        hi, lo = s[t == 1], s[t == 0]
        if len(hi) and len(lo):
            d = hi[:, None] - lo[None, :]
            c = float(np.sum(d > 0) + 0.5 * np.sum(d == 0))
            per[g] = (c, d.size)
    return per


def acc_ci(per, n_boot=2000, seed=7):
    keys = list(per)
    if not keys:
        return math.nan, math.nan, math.nan, 0
    c = np.array([per[k][0] for k in keys])
    n = np.array([per[k][1] for k in keys])
    rng = np.random.default_rng(seed)
    bs = []
    for _ in range(n_boot):
        i = rng.integers(0, len(keys), len(keys))
        bs.append(c[i].sum() / n[i].sum())
    return c.sum() / n.sum(), np.percentile(bs, 2.5), np.percentile(bs, 97.5), int(n.sum())


def paired(perA, perB, n_boot=2000, seed=7):
    keys = [k for k in perA if k in perB and perA[k][1] == perB[k][1]]
    if not keys:
        return math.nan, math.nan, math.nan
    ca = np.array([perA[k][0] for k in keys])
    cb = np.array([perB[k][0] for k in keys])
    n = np.array([perA[k][1] for k in keys])
    rng = np.random.default_rng(seed)
    bs = []
    for _ in range(n_boot):
        i = rng.integers(0, len(keys), len(keys))
        bs.append((ca[i].sum() - cb[i].sum()) / n[i].sum())
    return (ca.sum() - cb.sum()) / n.sum(), np.percentile(bs, 2.5), np.percentile(bs, 97.5)


def auc(score, y):
    ok = np.isfinite(score)
    s, t = score[ok], y[ok]
    hi, lo = s[t == 1], s[t == 0]
    if not len(hi) or not len(lo):
        return math.nan
    d = hi[:, None] - lo[None, :]
    return float((np.sum(d > 0) + 0.5 * np.sum(d == 0)) / d.size)


def report(name, paths, y, grp, iso, m11, R, bands):
    print(f'\n== {name}: {len(paths)} graded rows, sharp {int(y.sum())}')
    sc = {}
    for key, fld in (('sr', 'region'), ('sr_all', 'region'), ('br', 'box_region')):
        v = np.full(len(paths), np.nan)
        for i, p in enumerate(paths):
            r = R.get(p)
            if r and r.get(fld):
                val = r[fld]['y_all' if key == 'sr_all' else 'y']
                if val is not None and math.isfinite(val):
                    v[i] = -val
        sc[key] = v
    sc['m11'] = m11
    for bname, bm in bands:
        print(f'  ISO {bname}:')
        base = None
        for key in ('m11', 'sr', 'sr_all', 'br'):
            s = sc[key]
            rows = bm & np.isfinite(s)
            per = pairs_acc(np.nan_to_num(s, nan=-99), y, grp, rows)
            a, lo, hi, n = acc_ci(per)
            cov = float(np.mean(np.isfinite(s[bm]))) if bm.any() else math.nan
            extra = ''
            if key != 'm11':
                both = bm & np.isfinite(s) & np.isfinite(sc['m11'])
                pa = pairs_acc(np.nan_to_num(s, nan=-99), y, grp, both)
                pb = pairs_acc(sc['m11'], y, grp, both)
                d, dl, dh = paired(pa, pb)
                extra = f'  vs m11 on same rows {d:+.3f} [{dl:+.3f}, {dh:+.3f}]'
            print(
                f'    {key:6s} pair acc {a:.3f} [{lo:.3f}, {hi:.3f}] ({n} pairs), AUC {auc(s[bm], y[bm]):.3f}, coverage {cov:.2f}{extra}'
            )
    return sc


def main():
    allj, strict, af_nm = sys.argv[1], sys.argv[2], sys.argv[3]
    R = {}
    for line in open(allj):
        r = json.loads(line)
        R[os.path.realpath(r['path'])] = r
    Z = np.load(strict, allow_pickle=True)
    # 854 set
    S, _, _ = M1.load()
    paths = np.array([os.path.realpath(p) for p in S['path']])
    zmap = dict(zip([os.path.realpath(p) for p in Z['path854']], Z['z854_base']))
    m11 = np.array([zmap.get(p, np.nan) for p in paths])
    y, grp, iso = S['y_a'].astype(int), np.array(S['grp']), np.asarray(S['iso'], float)
    bands = [
        ('all', np.ones(len(y), bool)),
        ('<1600', iso < 1600),
        ('1600-5000', (iso >= 1600) & (iso < 6400)),
        ('>=6400', iso >= 6400),
    ]
    report('854 set (human, v1 grades)', paths, y, grp, iso, m11, R, bands)
    # near-miss set
    NM = ST.near_miss(af_nm)
    pathsN = np.array([r['path'] for r in NM])
    yN = np.array([1 if r['g'] == 3 else 0 for r in NM])
    grpN = np.array([r['burst'] for r in NM])
    isoN = np.array([r['iso'] for r in NM])
    m11N = np.asarray(Z['zNM_base'], float)
    bandsN = [('all', np.ones(len(yN), bool)), ('<10000', isoN < 10000), ('>=10000', isoN >= 10000)]
    scN = report('near-miss set (human, v2 grades)', pathsN, yN, grpN, isoN, m11N, R, bandsN)
    # absolute px against the v2 grades: the region width by grade (sharp / slight / soft)
    print('\n  near-miss region s (sensor px, held-out) by grade: median [q25, q75]')
    gN = np.array([r['g'] for r in NM])
    for key in ('sr', 'br'):
        for g, nm in ((3, 'sharp'), (2, 'slight'), (1, 'soft')):
            v = 2 ** (-scN[key][(gN == g) & np.isfinite(scN[key])])
            if len(v):
                print(
                    f'    {key} {nm:6s} n {len(v):3d}: {np.median(v):.2f} [{np.percentile(v, 25):.2f}, {np.percentile(v, 75):.2f}]'
                )
    # where the region lies: share of frames whose whole-frame region touches the AF box (grown by one tile)
    touch, n = 0, 0
    for p in list(paths) + list(pathsN):
        r = R.get(p)
        if not r or not r.get('region'):
            continue
        x0, y0, x1, y1 = r['af_tiles']
        n += 1
        touch += any(y0 - 1 <= ty <= y1 + 1 and x0 - 1 <= tx <= x1 + 1 for ty, tx in r['region']['tiles'])
    print(f'\n  whole-frame region touches the AF box (+1 tile): {touch} of {n}')
    ms = np.array([[r['ms'][k] for k in ('decode', 'map', 'pick')] for r in R.values() if 'ms' in r])
    if len(ms):
        print(
            f'  timing median ms (numpy, one thread per frame): decode {np.median(ms[:, 0]):.0f}, map {np.median(ms[:, 1]):.0f}, pick {np.median(ms[:, 2]):.0f}'
        )


if __name__ == '__main__':
    main()
