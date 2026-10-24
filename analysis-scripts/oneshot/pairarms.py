#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research tool 2026-10-25 (one-shot refit spike) -- the pair-set evaluation of the arms of arms.py.

Reads the collect.json of collect.py (H, C, P: the runtime's scores and merged inputs of every judged pair crop, recomputed from the
RAWs at the commit under test), scores each arm from the stored inputs, builds a synthetic validate.py cache per arm (logit_crop = the
arm's one-shot rank, s_crop = the arm's S) and calls validate.compare against A0 (the stored runtime scores): the Ground Truth Fusion
Order Stability table, per set and ISO band with burst and scene bootstrap CIs. Also lists the top-5 flips and the level-change counts.
The arm's rank is -u_fb (the fallback model's blur of every frame, one-shot; --rank uone uses the level's own blur u_one instead).

usage: pairarms.py --collect collect.json --coefs coefs.json --arm A1|A2 [--sw SWITCH] [--rank ufb|uone] [--draws N] --out FILE.md
  needs MAGPIE_DATA for the picks of H, C, P (state folders, read only)."""

import argparse
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'pairval'))
sys.path.insert(0, HERE)
import arms  # noqa: E402
import validate  # noqa: E402

DATA = os.environ.get('MAGPIE_DATA', '')
PICKS = dict(
    H='pairs-hiiso-state4/picks.csv', C='pairs-card1017-state/picks.csv', P='pairs-afpulse-state/picks.csv'
)  # under MAGPIE_DATA
LEVELS = ('sharp', 'likely', 'soft', 'verysoft')  # merged.LEVELS names, as level_crop stores them


def arm_cache(cache, arm, coef=None, fill=None, sw=None, rank='ufb'):
    """a validate.py cache of the arm: per burst the frames list with logit_crop and s_crop of the arm (None where the runtime gave none)"""
    out = {}
    for ck, e in cache.items():
        fr = []
        feats = []
        for k, f in enumerate(e['feats']):
            x = e['frames'][k]
            has = f is not None and x.get('logit_crop') is not None
            feats.append(dict(f, gd_z=x.get('gd_z'), bl_rel=x.get('bl_rel')) if has else None)
        lv = arms.levels(feats, arm, coef, fill, sw)
        for k, x in enumerate(e['frames']):
            u = lv['u_fb'][k] if rank == 'ufb' else lv['u_one'][k]
            ok = np.isfinite(u)
            fr.append(dict(x, logit_crop=float(-u) if ok else None, s_crop=float(lv['S'][k]) if ok else None))
        out[ck] = dict(e, frames=fr)
    return out


def check_a0(cache):
    """frames where arms.a0_levels differs from the runtime's stored s_crop / level_crop -> (n frames, n differing)"""
    n = bad = 0
    for e in cache.values():
        feats = []
        for k, f in enumerate(e['feats']):
            x = e['frames'][k]
            ok = f is not None and x.get('logit_crop') is not None
            feats.append(dict(f, gd_z=x.get('gd_z'), bl_rel=x.get('bl_rel')) if ok else None)
        # the runtime scores the frames of the burst that are not withheld; the same list here
        a = arms.a0_levels(feats)
        for k, x in enumerate(e['frames']):
            if feats[k] is None or x.get('s_crop') is None:
                continue
            n += 1
            if abs(a['S'][k] - x['s_crop']) > 1e-6 or LEVELS[a['lv'][k]] != x.get('level_crop'):
                bad += 1
    return n, bad


def top5_flips(r1, r0):
    """the pairs whose two frames are both in the baseline's top 5 and whose order differs between arm and baseline, by logit_crop"""
    out = []
    for a, b in zip(r1, r0):
        if max(b['rk']) >= 5:
            continue
        d1 = a['s']['logit_crop'][0] - a['s']['logit_crop'][1] if None not in a['s']['logit_crop'] else None
        d0 = b['s']['logit_crop'][0] - b['s']['logit_crop'][1] if None not in b['s']['logit_crop'] else None
        if d1 is None or d0 is None or np.sign(d1) == np.sign(d0):
            continue
        out.append((a['pid'], 'better' if (d1 > 0) == (a['pick'] > 0) else 'worse'))
    return out


def level_moves(cache, cache1):
    """frame counts: level of A0 (runtime) against the arm, a matrix 4x4 over the frames both score"""
    m = np.zeros((4, 4), int)
    for ck, e in cache.items():
        feats = []
        for k, f in enumerate(e['feats']):
            x = e['frames'][k]
            ok = f is not None and x.get('logit_crop') is not None
            feats.append(dict(f, gd_z=x.get('gd_z'), bl_rel=x.get('bl_rel')) if ok else None)
        for k, x in enumerate(e['frames']):
            if x.get('level_crop') is None or cache1[ck]['frames'][k].get('s_crop') is None:
                continue
            m[LEVELS.index(x['level_crop'])][_lv(cache1[ck]['frames'][k]['s_crop'])] += 1
    return m


def _lv(s):
    """level index of a score (bands 74/45/28; capped frames are already below 74)"""
    from field import merged

    return int(merged.level_index(np.array([s]), np.array([False]))[0])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--collect', required=True)
    ap.add_argument('--coefs')
    ap.add_argument('--arm', required=True, choices=('A1', 'A2'))
    ap.add_argument('--sw')
    ap.add_argument('--rank', default='ufb', choices=('ufb', 'uone'))
    ap.add_argument('--draws', type=int, default=2000)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    with open(a.collect, encoding='utf-8') as f:
        cache = json.load(f)
    coef = fill = None
    if a.arm == 'A2':
        with open(a.coefs, encoding='utf-8') as f:
            c = json.load(f)[a.sw or 'none']
        coef, fill = np.array(c['coef']), tuple(c['fill'])
    sets = {n: validate.read_picks(os.path.join(DATA, p), n) for n, p in PICKS.items()}
    n, bad = check_a0(cache)
    md = [
        f'# arm {a.arm} switch-off {a.sw} rank {a.rank}',
        '',
        f'A0 recompute check: {bad} of {n} frames differ from the stored runtime score/level',
        '',
    ]
    c1 = arm_cache(cache, a.arm, coef, fill, a.sw, a.rank)
    recs1, recs0 = validate.pair_table(sets, c1), validate.pair_table(sets, cache)
    rng = np.random.default_rng(a.seed)
    md += validate.compare(recs1, recs0, a.arm, 'A0', a.draws, rng)
    m0 = {r['pid']: r for r in recs0}
    pr = [(r, m0[r['pid']]) for r in recs1 if r['pid'] in m0]
    fl = top5_flips([p[0] for p in pr], [p[1] for p in pr])
    md += ['', f'### top-5 flips (logit_crop order, baseline top 5): {len(fl)}', ''] + [f'- {p} {w}' for p, w in fl]
    mv = level_moves(cache, c1)
    md += [
        '',
        '### level moves A0 (rows) -> arm (columns), frames of the pair crops',
        '',
        '| | ' + ' | '.join(LEVELS) + ' |',
        '|---|---|---|---|---|',
    ]
    md += [f'| {LEVELS[i]} | ' + ' | '.join(str(x) for x in mv[i]) + ' |' for i in range(4)]
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(md))
    print('\n'.join(md))


if __name__ == '__main__':
    main()
