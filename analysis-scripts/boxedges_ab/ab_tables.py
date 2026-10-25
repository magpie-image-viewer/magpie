#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, Box Edges A/B): tables of the Box Edges steepness (fa_tile75, the z input of the Fusion
Score) between arm A (tiles of grid offset 0 only, MAGPIE_ES_LEGACY_OFFSET0=1) and arm B (tiles pooled over the 16 grids, the default since
sharplib a93b1e7), same sharplib build, same frames, same boxes. Reuses xzero_card.py (card stacks, label = Burst Octaves peak frames of
labels.json, flagged stacks left out; its main() is NOT called: it rewrites labels.json) and stackfalloff/falloff.py (old stacks).
No model output enters; the labels are the owner's / the Burst Octaves reference the owner endorsed. Statistics follow those scripts:
peak error = frames from the label group to the best reading, within 1, Spearman of the reading with minus the frame index from the
label group on, AUC = P(label-group reading > reading at frame >= 6) (card) or P(frame-0 reading > reading at 4 px) (old, thr_auc).
Bootstrap: 400 draws, unit the stack, the SAME stack indices for A, B and the paired difference B - A. Paired rows use only the frames
where both arms have a reading.

usage: $MAGPIE_PY analysis-scripts/boxedges_ab/ab_tables.py card --a DIR_A/scores --b DIR_B/scores --stacks stacks.csv [--boxa DIR --boxb DIR]
       $MAGPIE_PY analysis-scripts/boxedges_ab/ab_tables.py old --a DIR_A --b DIR_B --geo ugeo.json   (DIR holds scores/ of score_stacks.py)"""

import argparse
import copy
import csv
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'stackcard'))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'stackfalloff'))
import falloff as F  # noqa: E402
import falloff_card as C  # noqa: E402
import xzero_card as X  # noqa: E402

KEY = 'fa_tile75'
DRAWS = F.DRAWS
BANDS = F.BANDS
SEED = 1


def ci(a):
    """95 % percentile interval of an array with NaNs"""
    a = np.asarray(a, float)
    return tuple(np.nanpercentile(a, [2.5, 97.5])) if np.isfinite(a).any() else (math.nan, math.nan)


def fmt(v, c, d=3):
    """'v [lo, hi]'"""
    if v != v:
        return 'n/a'
    return f'{v:.{d}f} [{c[0]:.{d}f}, {c[1]:.{d}f}]'


def common(sa, sb, key):
    """copies of two stack lists with the reading of key set to NaN in a frame where either arm has none (the same frames in both)"""
    oa, ob = copy.deepcopy(sa), copy.deepcopy(sb)
    for x, y in zip(oa, ob):
        assert x['si'] == y['si'] and len(x['frames']) == len(y['frames'])
        for f, g in zip(x['frames'], y['frames']):
            if not (f['sig'][key] == f['sig'][key] and g['sig'][key] == g['sig'][key]):
                f['sig'][key] = g['sig'][key] = f['raw'][key] = g['raw'][key] = math.nan
    return oa, ob


def paired(statfn, pa, pb, keys, rng):
    """bootstrap of statfn(per-stack list) for A, B and B - A with shared stack indices -> {k: (a, ca, b, cb, d, cd)}"""
    n = len(pa)
    ra, rb = [], []
    ix = [rng.integers(0, n, n) for _ in range(DRAWS)]
    for i in ix:
        ra.append(statfn([pa[j] for j in i]))
        rb.append(statfn([pb[j] for j in i]))
    sa, sb = statfn(pa), statfn(pb)
    out = {}
    for k in keys:
        a = np.array([r[k] for r in ra], float)
        b = np.array([r[k] for r in rb], float)
        out[k] = (sa[k], ci(a), sb[k], ci(b), sb[k] - sa[k], ci(b - a))
    return out


def coverage(stacks, g_x0, lo, hi):
    """frames with a finite reading / frames, over all frames and over the in-focus ones (|i - x0| <= 1) of the stacks in the ISO band"""
    n = m = ni = mi = 0
    for s in stacks:
        if not lo <= s['iso'] < hi:
            continue
        for f in s['frames']:
            ok = f['raw'][KEY] == f['raw'][KEY]
            n += 1
            m += ok
            if abs(f['i'] - g_x0[s['si']]) <= 1:
                ni += 1
                mi += ok
    return m, n, mi, ni


def card(a):
    lb = json.load(open(X.LABELS))
    lab = lb['x0_bl_rel']['stacks']
    gmap = {int(k): v['frames'] for k, v in lab.items()}
    g_x0 = {int(k): v['x0'] for k, v in lab.items()}
    srows = [r for r in csv.DictReader(open(a.stacks)) if int(r['stack']) != 4]
    sa = [s for s in C.load_card(a.a, srows) if s['si'] in gmap]
    sb = [s for s in C.load_card(a.b, srows) if s['si'] in gmap]
    assert [s['si'] for s in sa] == [s['si'] for s in sb], 'the arms cover different stacks'
    print(f'# Box Edges A/B, card stacks: {len(sa)} stacks (label x0_bl_rel, flagged and ISO<800 out); versions A {sorted({s["ver"] for s in sa})}'
          f' B {sorted({s["ver"] for s in sb})}')  # fmt: skip
    print('\n## coverage (frames with a finite fa_tile75), arm A / arm B')
    print('band | stacks | all frames A | all frames B | in-focus (|i-x0|<=1) A | in-focus B')
    for bn, lo, hi in BANDS:
        ma, na, mia, nia = coverage(sa, g_x0, lo, hi)
        mb, nb, mib, nib = coverage(sb, g_x0, lo, hi)
        k = sum(lo <= s['iso'] < hi for s in sa)
        print(f'{bn} | {k} | {ma}/{na} ({100 * ma / max(na, 1):.1f}%) | {mb}/{nb} ({100 * mb / max(nb, 1):.1f}%) | '
              f'{mia}/{nia} ({100 * mia / max(nia, 1):.1f}%) | {mib}/{nib} ({100 * mib / max(nib, 1):.1f}%)')  # fmt: skip
    ca, cb = common(sa, sb, KEY)
    rng_seed = SEED
    for title, xa, xb in (('all frames of each arm', sa, sb), ('frames where both arms read (paired)', ca, cb)):
        print(f'\n## falloff of fa_tile75 on the card, {title}; stack bootstrap {DRAWS} draws, 95 % CI')
        print('band | stacks | stat | A | B | B - A')
        rng = np.random.default_rng(rng_seed)
        for bn, lo, hi in BANDS:
            idx = [i for i, s in enumerate(xa) if lo <= s['iso'] < hi]
            if len(idx) < X.MIN_N:
                continue
            pa = [X.per_stack_x0(xa[i], KEY, gmap[xa[i]['si']]) for i in idx]
            pb = [X.per_stack_x0(xb[i], KEY, gmap[xb[i]['si']]) for i in idx]

            def stat(ps):
                d = X.stat_x0(ps)
                d['dist_mean'] = float(np.mean([p['tie_dist'] for p in ps if p['tie_in'] is not None]))
                d['dist_med'] = float(np.median([p['tie_dist'] for p in ps if p['tie_in'] is not None]))
                return d

            res = paired(stat, pa, pb, ('n', 'peak_in', 'within1', 'dist_mean', 'dist_med', 'rho_med', 'auc'), rng)
            for k, (va, cia, vb, cib, d, cd) in res.items():
                print(f'{bn} | {len(idx)} | {k} | {fmt(va, cia)} | {fmt(vb, cib)} | {fmt(d, cd)}')
    if a.boxa and a.boxb:
        boxcols(a, sa, g_x0)


def boxcols(a, sa, g_x0):
    """tile counts and es_q50 from boxcols_card.py outputs: median counts per arm, the ratio, es_q50 falloff coverage"""
    print('\n## tile counts and es_q50 (boxcols_card.py, same box), medians over frames of the kept stacks')
    kept = {s['si'] for s in sa}
    rows = {}
    for tag, d in (('A', a.boxa), ('B', a.boxb)):
        for fn in sorted(os.listdir(d)):
            si = int(fn[:3])
            if si in kept:
                rows[(tag, si)] = json.load(open(os.path.join(d, fn)))['frames']
    for k in ('ro_fa_tiles', 'ro_rb_tiles', 'ro_lib_tiles', 'ro_fa_tile75', 'ro_rb_es_q50', 'ro_lib_es_q50'):
        va = [f[k] for (t, si), fr in rows.items() if t == 'A' for f in fr if f[k] is not None]
        vb = [f[k] for (t, si), fr in rows.items() if t == 'B' for f in fr if f[k] is not None]
        print(f'{k}: A n={len(va)} median {np.median(va) if va else math.nan:.4g} mean {np.mean(va) if va else math.nan:.4g}; '
              f'B n={len(vb)} median {np.median(vb) if vb else math.nan:.4g} mean {np.mean(vb) if vb else math.nan:.4g}')  # fmt: skip
    # es_q50 as a reading: log2 of the RAW box value (JPEG box when there is none), the falloff statistics on the same labels
    lb = json.load(open(X.LABELS))['x0_bl_rel']['stacks']
    gmap = {int(k): v['frames'] for k, v in lb.items()}
    arms = {}
    for tag in ('A', 'B'):
        st = []
        for si in sorted(kept):
            fr = rows[(tag, si)]
            frames = []
            for f in fr:
                v = f['ro_rb_es_q50'] if f['ro_rb_es_q50'] is not None else f['ro_lib_es_q50']
                s_ = math.log2(v) if v and v > 0 else math.nan
                frames.append(dict(i=f['i'], sig={'es_q50': s_}, raw={'es_q50': s_}))
            iso = next(s['iso'] for s in sa if s['si'] == si)
            st.append(dict(si=si, iso=iso, frames=frames))
        arms[tag] = st
    ca, cb = common(arms['A'], arms['B'], 'es_q50')
    rng = np.random.default_rng(SEED)
    print('\n## falloff of es_q50 (log2, RAW box else JPEG box), paired frames')
    print('band | stacks | stat | A | B | B - A')
    for bn, lo, hi in BANDS:
        idx = [i for i, s in enumerate(ca) if lo <= s['iso'] < hi]
        if len(idx) < X.MIN_N:
            continue
        pa = [X.per_stack_x0(ca[i], 'es_q50', gmap[ca[i]['si']]) for i in idx]
        pb = [X.per_stack_x0(cb[i], 'es_q50', gmap[cb[i]['si']]) for i in idx]
        res = paired(X.stat_x0, pa, pb, ('within1', 'rho_med', 'auc'), rng)
        for k, (va, cia, vb, cib, d, cd) in res.items():
            print(f'{bn} | {len(idx)} | {k} | {fmt(va, cia)} | {fmt(vb, cib)} | {fmt(d, cd)}')


def old(a):
    geo = json.load(open(a.geo))
    exc = {e['group'] for e in json.load(open(F.EXCLUDED_DEFAULT))['stacks']}
    sa = [s for s in F.load(a.a, geo) if s['gk'] not in exc]
    sb = [s for s in F.load(a.b, geo) if s['gk'] not in exc]
    assert [s['gk'] for s in sa] == [s['gk'] for s in sb], 'the arms cover different stacks'
    print(f'# Box Edges A/B, old clean u_geo stacks: {len(sa)} stacks')
    print('\n## coverage (frames with a finite fa_tile75)')
    print('band | stacks | all frames A | all frames B | frames at |D|<=1 A | B')
    for bn, lo, hi in BANDS:
        r = []
        for ss in (sa, sb):
            n = m = ni = mi = 0
            for s in ss:
                if not lo <= (s['iso'] or 0) < hi:
                    continue
                for f in s['frames']:
                    ok = f['raw'][KEY] == f['raw'][KEY]
                    n += 1
                    m += ok
                    if abs(f['D']) <= 1.0:
                        ni += 1
                        mi += ok
            r += [f'{m}/{n} ({100 * m / max(n, 1):.1f}%)', f'{mi}/{ni} ({100 * mi / max(ni, 1):.1f}%)']
        k = sum(lo <= (s['iso'] or 0) < hi for s in sa)
        print(f'{bn} | {k} | {r[0]} | {r[2]} | {r[1]} | {r[3]}')
    ca, cb = common(sa, sb, KEY)
    for title, xa, xb in (('all frames of each arm', sa, sb), ('frames where both arms read (paired)', ca, cb)):
        print(f'\n## falloff of fa_tile75, old stacks, {title}; stack bootstrap {DRAWS} draws, 95 % CI')
        print('band | stacks | stat | A | B | B - A')
        rng = np.random.default_rng(SEED)
        for bn, lo, hi in BANDS:
            idx = [i for i, s in enumerate(xa) if lo <= (s['iso'] or 0) < hi]
            if len(idx) < 3:
                continue
            pa = [F.per_stack(xa[i], KEY) for i in idx]
            pb = [F.per_stack(xb[i], KEY) for i in idx]
            res = paired(F.stat_set, pa, pb, ('peak_med', 'within1', 'rho_med', 'thr_auc'), rng)
            for k, (va, cia, vb, cib, d, cd) in res.items():
                print(f'{bn} | {len(idx)} | {k} | {fmt(va, cia)} | {fmt(vb, cib)} | {fmt(d, cd)}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sp = ap.add_subparsers(dest='cmd', required=True)
    c = sp.add_parser('card')
    c.add_argument('--a', required=True)
    c.add_argument('--b', required=True)
    c.add_argument('--stacks', required=True)
    c.add_argument('--boxa', default='')
    c.add_argument('--boxb', default='')
    o = sp.add_parser('old')
    o.add_argument('--a', required=True)
    o.add_argument('--b', required=True)
    o.add_argument('--geo', required=True)
    a = ap.parse_args()
    {'card': card, 'old': old}[a.cmd](a)


if __name__ == '__main__':
    main()
