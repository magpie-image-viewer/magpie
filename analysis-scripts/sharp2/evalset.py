#!/usr/bin/env python3
"""Run candidate focus measures on the cached screen crops, with and without injected real noise.

usage: python3 analysis-scripts/sharp2/evalset.py --cands GRID --out FILE.pkl [--split dev|test|all]
                                                   [--levels 0,3200,6400,12800] [-j N] [--limit N]

Noise injection: for still `id` and level L (ISO of the park1 noise pool), a noise field of the
crop's size is tiled from randomly chosen 256 x 256 px pool tiles (random flips / transposes,
seed = id * 100003 + L), added to the uint8 crop and rounded / clipped back to 0..255.
Level 0 = the crop as shot (ISO 800-2000 on the screen). The same field is used for every
candidate, so candidates are compared on identical pixels.
Output: long table, one row per (id, level, cand) with every value the candidate returns.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cands as C  # noqa: E402

CACHE = f'{PATHS.DATA}/_sharp2_cache'
T = 256
_POOL = {}


def pool(level):
    if level not in _POOL:
        _POOL[level] = np.load(os.path.join(CACHE, f'noise_iso{level}.npy')).astype(np.float32)
    return _POOL[level]


def noise_field(shape, level, seed):
    P = pool(level)
    rng = np.random.default_rng(seed)
    H, W = shape
    out = np.empty((-(-H // T) * T, -(-W // T) * T), np.float32)
    for yy in range(0, out.shape[0], T):
        for xx in range(0, out.shape[1], T):
            t = P[rng.integers(len(P))]
            if rng.random() < 0.5:
                t = t[::-1]
            if rng.random() < 0.5:
                t = t[:, ::-1]
            if rng.random() < 0.5:
                t = t.T
            out[yy : yy + T, xx : xx + T] = t
    return out[:H, :W]


CONTRAST = 0.35


def noisy(y8, level, sid):
    """level = ISO of the added noise; level >= 100000: contrast first scaled by CONTRAST about the
    crop mean (low-contrast stress: a dark bird in shade), then noise of ISO level - 100000"""
    y = y8.astype(np.float32)
    if level >= 100000:
        y = y.mean() + CONTRAST * (y - y.mean())
        level -= 100000
        if not level:
            return np.round(y)
    if not level:
        return y
    n = noise_field(y8.shape, level, sid * 100003 + level)
    return np.clip(np.round(y + n), 0, 255).astype(np.float32)


def grid(name):
    g = [('old', C.old, {})]
    if name in ('dev', 'all'):
        for ss in (1.0, 1.5, 2.0, 2.5):
            for gate in (3, 4, 5):
                g.append((f'ratio_s{ss}_g{gate}', C.ratio, dict(ss=ss, gate=gate)))
        for lvl in (1.0, 1.5):
            g.append((f'ratio_adapt_l{lvl}', C.ratio_adapt, dict(gate=4, lvl=lvl)))
        for sp in (0.0, 1.0, 1.5):
            for sref in (1.5, 2.5):
                g.append((f'fit_p{sp}_r{sref}_g4', C.fit, dict(sp=sp, sref=sref, gate=4)))
        for gate in (3, 6):
            g.append((f'fit_p1.0_r2.0_g{gate}', C.fit, dict(sp=1.0, sref=2.0, gate=gate)))
        g.append(('fit_p1.0_r2.0_g4', C.fit, dict(sp=1.0, sref=2.0, gate=4)))
        g.append(('fit_p1.0_r2.0_g4_q0.7', C.fit, dict(sp=1.0, sref=2.0, gate=4, r2min=0.7)))
        g.append(('fit_p1.0_r2.0_g4_q0.95', C.fit, dict(sp=1.0, sref=2.0, gate=4, r2min=0.95)))
        g.append(('fit_p1.0_r2.0_g4_R14', C.fit, dict(sp=1.0, sref=2.0, gate=4, R=14)))
        g.append(('scale_a', C.scale, dict(ladder=(1.0, 1.5, 2.0, 3.0, 4.0))))
        g.append(('scale_b', C.scale, dict(ladder=(1.5, 2.0, 3.0, 4.0, 6.0))))
    if name == 'r2':
        for ss in (1.5, 2.0):
            g.append((f'ratio_s{ss}_g3', C.ratio, dict(ss=ss, gate=3)))
        g.append(('scale_a', C.scale, dict(ladder=(1.0, 1.5, 2.0, 3.0, 4.0))))
        for sref in (2.0, 2.5, 3.5, (2.0, 4.0)):
            for q in (0.9, 0.95):
                nm = 'x'.join(str(v) for v in sref) if isinstance(sref, tuple) else sref
                g.append((f'fitr_p1.0_r{nm}_g4_q{q}', C.fit, dict(sp=1.0, sref=sref, gate=4, r2min=q)))
        g.append(('fitr_p1.0_r2.5_g3_q0.95', C.fit, dict(sp=1.0, sref=2.5, gate=3, r2min=0.95)))
        g.append(('fitr_p1.0_r2.5_g6_q0.95', C.fit, dict(sp=1.0, sref=2.5, gate=6, r2min=0.95)))
        g.append(('fitr_p1.5_r2.5_g4_q0.95', C.fit, dict(sp=1.5, sref=2.5, gate=4, r2min=0.95)))
        g.append(('fitr_p0.7_r2.5_g4_q0.95', C.fit, dict(sp=0.7, sref=2.5, gate=4, r2min=0.95)))
    if name == 'r3':
        g.append(('ratio_s1.5_g3', C.ratio, dict(ss=1.5, gate=3)))
        g.append(('scale_a', C.scale, dict(ladder=(1.0, 1.5, 2.0, 3.0, 4.0))))
        base = dict(sp=1.0, sref=(2.0, 4.0), gate=4, r2min=0.95, R=14)
        for nm, kw in (
            ('fitt_t4_m24_R14', dict(tang=4)),
            ('fitt_t6_m24_R14', dict(tang=6)),
            ('fitt_t6_m24_R14_q0.9', dict(tang=6, r2min=0.9)),
            ('fitt_t6_m24_R14_p0.7', dict(tang=6, sp=0.7)),
            ('fitt_t6_m246_R14', dict(tang=6, sref=(2.0, 4.0, 6.0))),
            ('fitt_t6_r2.5_R14', dict(tang=6, sref=2.5)),
            ('fitt_t6_m24_R14_g3', dict(tang=6, gate=3)),
            ('fitt_t8_m24_R14', dict(tang=8)),
            ('fitt_t6_m24_R10', dict(tang=6, R=10)),
        ):
            g.append((nm, C.fit, {**base, **kw}))
    return g


_G = None


def _init(name):
    global _G
    _G = grid(name)


def work(a):
    sid, cbox, levels = a
    y8 = np.load(os.path.join(CACHE, 'crops', f'{sid}.npy'))
    rows = []
    for L in levels:
        if L >= 200000:  # clutter stress, see evalpts.py
            import evalpts

            y = evalpts.stressed(y8, cbox, L, sid)
        else:
            y = noisy(y8, L, sid)
        for name, fn, kw in _G:
            t0 = time.perf_counter()
            try:
                o = fn(y, cbox, **kw)
            except Exception as e:
                o = dict(err=f'{type(e).__name__}: {e}')
            o = {k: v for k, v in o.items() if not k.startswith('_')}
            o.update(id=sid, level=L, cand=name, ms=1e3 * (time.perf_counter() - t0))
            rows.append(o)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cands', default='dev')
    ap.add_argument('--out', required=True)
    ap.add_argument('--split', default='dev')
    ap.add_argument('--levels', default='0,3200,6400,12800')
    ap.add_argument('-j', type=int, default=max(1, os.cpu_count() - 2))
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    t = pd.read_pickle(os.path.join(CACHE, 'set.pkl'))
    if a.split != 'all':
        t = t[t.split == a.split]
    if a.limit:
        t = t.sample(a.limit, random_state=0)
    levels = [int(v) for v in a.levels.split(',')]
    jobs = [(r.id, r.cbox, levels) for r in t.itertuples()]
    rows, t0 = [], time.time()
    with ProcessPoolExecutor(a.j, initializer=_init, initargs=(a.cands,)) as ex:
        for k, r in enumerate(ex.map(work, jobs, chunksize=4)):
            rows += r
            if (k + 1) % 500 == 0:
                print(f'{k + 1}/{len(jobs)} {time.time() - t0:.0f} s', flush=True)
    pd.DataFrame(rows).to_pickle(a.out)
    print(f'done {len(jobs)} stills x {len(levels)} levels in {time.time() - t0:.0f} s -> {a.out}')


if __name__ == '__main__':
    main()
