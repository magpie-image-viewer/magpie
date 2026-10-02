"""Validator's own loader + statistics for the perched baseline (independent of perched/analysis/common.py).
Reads only the frozen rating copies, the keys and field/park1/frames.csv. No blind ID is printed by any v_* script."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import csv, numpy as np
from collections import defaultdict, Counter

W = f'{PATHS.RAWS}/park1-work'
FA = f'{PATHS.RAWS}/park1-blindkey/perched_passA_final'
FB = f'{PATHS.RAWS}/park1-blindkey/perched_passB_final'
RATERS = ['Q1', 'Q2', 'Q3', 'Q4']


def rd(p):
    return list(csv.DictReader(open(p)))


KB = {r['id']: r for r in rd(f'{W}/perched/key_bursts.csv')}
KI = {(r['id'], r['image']): r for r in rd(f'{W}/perched/key_images.csv')}
KP = {(r['id'], r['image']): r for r in rd(f'{W}/perched/key_passB.csv')}
A = [r for q in RATERS for r in rd(f'{FA}/perched_ratings_{q}.csv')]
B = [r for q in RATERS for r in rd(f'{FB}/passB_ratings_{q}.csv')]
CAL = {i for i, r in KB.items() if r['calibration'] == '1'}
for r in A + B:
    r['B'] = int(KB[r['id']]['B'])
    r['run'] = int(KB[r['id']]['run'])
    r['cal'] = r['id'] in CAL
for r in A:
    k = KI[(r['id'], r['image'])]
    r['box'] = k['box_state']
    r['crop_rule'] = k['crop_rule']
    r['frame'] = int(k['frame'])
    r['af_boxes'] = k['af_boxes']
for r in B:
    k = KP[(r['id'], r['image'])]
    r['box'] = k['box_state']
    r['kind'] = k['kind']
    r['src'] = k['src_image']
    r['frame'] = int(k['frame'])
    r['reasonA'] = k['reason']


def judged(r):
    return r['rating'] in ('sharp', 'soft')


def square_exact(af):
    try:
        x0, y0, x1, y1 = map(int, af.split(','))
        return (x1 - x0) == (y1 - y0)
    except Exception:
        return None


# image-level aggregation: image key (id, image) -> list of rater rows
def images(rows):
    d = defaultdict(list)
    for r in rows:
        d[(r['id'], r['image'])].append(r)
    return d


def burst_pb(rows, min_judged=2):
    """rows: rater-image rows of one outcome set. Returns {id: p_b} with the declared calibration rule:
    non-cal: sharp/judged if judged >= 2; cal: mean over raters with >=1 judged of their p_r, burst kept if the mean
    judged count over the 4 raters is >= 2 (analyst's §9 choice; 'each' variant = raters with >= 2)."""
    by = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if judged(r):
            by[r['id']][r['rater']].append(r['rating'] == 'sharp')
    out = {}
    for i, d in by.items():
        if i in CAL:
            nj = np.mean([len(d.get(q, [])) for q in RATERS])
            ps = [np.mean(v) for v in d.values() if len(v) >= 1]
            if nj >= min_judged and ps:
                out[i] = float(np.mean(ps))
        else:
            v = sum(d.values(), [])
            if len(v) >= min_judged:
                out[i] = float(np.mean(v))
    return out


def image_share(rows, pred=lambda r: r['rating'] == 'sharp', denom=judged):
    """pooled per image: each image contributes mean over its judging raters (denom rows) of pred."""
    im = images(rows)
    out = {}
    for k, rs in im.items():
        j = [r for r in rs if denom(r)]
        if j:
            out[k] = float(np.mean([pred(r) for r in j]))
    return out


rng_default = 20260925


def boot_mean_bursts(pb, n=10000, seed=1):
    ids = list(pb)
    v = np.array([pb[i] for i in ids])
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(v), (n, len(v)))
    m = v[idx].mean(1)
    return float(v.mean()), np.percentile(m, [2.5, 97.5])


def boot_mean_runs(pb, n=10000, seed=2):
    runs = defaultdict(list)
    for i, p in pb.items():
        runs[int(KB[i]['run'])].append(p)
    R = list(runs)
    rng = np.random.default_rng(seed)
    ms = []
    for _ in range(n):
        s = rng.integers(0, len(R), len(R))
        vals = sum((runs[R[j]] for j in s), [])
        ms.append(np.mean(vals))
    return np.percentile(ms, [2.5, 97.5])


def boot_pooled(imgshare, cluster='burst', n=10000, seed=3):
    """imgshare: {(id,image): value}. Cluster bootstrap over bursts or runs of the pooled mean."""
    cl = defaultdict(list)
    for (i, im), v in imgshare.items():
        cl[i if cluster == 'burst' else int(KB[i]['run'])].append(v)
    C = list(cl)
    s_ = np.array([sum(cl[c]) for c in C])
    n_ = np.array([len(cl[c]) for c in C])
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(C), (n, len(C)))
    m = s_[idx].sum(1) / n_[idx].sum(1)
    return float(s_.sum() / n_.sum()), np.percentile(m, [2.5, 97.5])


def fleiss(tab):
    tab = np.asarray(tab, float)
    N, k = tab.shape
    n = tab.sum(1)[0]
    p = tab.sum(0) / (N * n)
    P = ((tab**2).sum(1) - n) / (n * (n - 1))
    Pb, Pe = P.mean(), (p**2).sum()
    return (Pb - Pe) / (1 - Pe)


def cohen(a, b, cats):
    a = list(a)
    b = list(b)
    n = len(a)
    po = np.mean([x == y for x, y in zip(a, b)])
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return (po - pe) / (1 - pe) if pe < 1 else float('nan')


def spearman(x, y):
    def rk(v):
        v = np.asarray(v, float)
        o = np.argsort(v, kind='mergesort')
        r = np.empty(len(v))
        r[o] = np.arange(len(v))
        for u in np.unique(v):
            m = v == u
            if m.sum() > 1:
                r[m] = r[m].mean()
        return r

    rx, ry = rk(x), rk(y)
    return float(np.corrcoef(rx, ry)[0, 1])


def band(d):
    return '<8' if d < 8 else '8-16' if d < 16 else '16-40' if d < 40 else '>40'
