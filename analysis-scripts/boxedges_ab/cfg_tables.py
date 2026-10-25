#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, Box Edges round 2): tables of the tile-configuration comparison from the outputs of
cfg_run.py (one directory per configuration of gen_configs.sh, card/scores and old/scores). Per configuration, on the card stacks, the old
clean stacks and both pooled: in-focus coverage, falloff statistics of fa_tile75 (the z input of the Fusion Score) and es_n50 (Edge
Steepness, which uses the same grids) with a stack bootstrap (400 draws, the same stack draws for every configuration) and the paired
difference to the default configuration on the frames where both read; tiles per frame, effective independent tiles, ms per frame (from the
interleaved timing runs, timing.sh), the diag frames as a check. Selection rule (fixed before the numbers were looked at): rank the
configurations on the CARD set by within1 (in-focus coverage breaks ties), take the one with the fewest tiles per frame whose within1 CI
intersects the best one's, then report it on the old stacks. The old stacks and the diag frames never choose. No verdict is given.
Labels: the owner's Burst Octaves reference (card, labels.json) and the owner's old-stack peak (u_geo), not per-frame human ratings.
Pooled within1 / rho_med mix the card definition (reading peak within 1 frame of the label group) and the old one (peak within 1 step);
AUC is not pooled (different definitions).

usage: $MAGPIE_PY analysis-scripts/boxedges_ab/cfg_tables.py --root CFGS --stacks stacks.csv --geo ugeo.json [--timing DIR] [--diag-dir DIR]
           [--default t160_o4_ind] [--detail OUT.md]"""

import argparse
import copy
import csv
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'stackcard'))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'stackfalloff'))
import ab_tables as T  # noqa: E402
import falloff as F  # noqa: E402
import falloff_card as C  # noqa: E402
import xzero_card as X  # noqa: E402

KEYS = ('fa_tile75', 'es_n50')
DIAG_PAIRS = (
    ('R52_0609', 'R52_0608'),
    ('R52_1262', 'R52_1261'),
    ('R52_1969', 'R52_1966'),
)  # a > b expected (CASES.txt)
CSTAT = ('peak_in', 'within1', 'rho_med', 'auc')
OSTAT = ('peak_med', 'within1', 'rho_med', 'thr_auc')


def draws(n, seed):
    """the bootstrap stack indices of a set of n stacks: the same draws for every configuration"""
    rng = np.random.default_rng(seed)
    return [rng.integers(0, n, n) for _ in range(T.DRAWS)]


def boot(statfn, ps, dr, keys):
    """-> {k: (point, (lo, hi), draws array)} of statfn over per-stack items under the stack draws dr"""
    pt = statfn(ps)
    rows = [statfn([ps[j] for j in i]) for i in dr]
    return {k: (pt[k], T.ci([r[k] for r in rows]), np.array([r[k] for r in rows], float)) for k in keys}


def diff(a, b):
    """paired difference b - a of two boot() results (same draws) -> {k: (d, ci)}"""
    return {k: (b[k][0] - a[k][0], T.ci(b[k][2] - a[k][2])) for k in a}


def pooled_stat(items):
    """items: (within1 or nan, [rho ...]) of card and old stacks -> dict(within1, rho_med)"""
    w = np.array([i[0] for i in items if i[0] == i[0]], float)
    r = np.array([x for i in items for x in i[1] if x == x], float)
    return dict(within1=float(w.mean()) if len(w) else math.nan, rho_med=float(np.median(r)) if len(r) else math.nan)


def npk(ps, kind):
    """stacks with a readable peak (the denominator of within1)"""
    if kind == 'c':
        return sum(p['tie_in'] is not None for p in ps)
    return sum(p['peak_steps'] == p['peak_steps'] for p in ps)


def in_band(s, lo, hi):
    return lo <= (s['iso'] or 0) < hi


def coverage(stacks, g_x0, key, lo, hi, card):
    """finite readings / frames within the in-focus frames (card |i - x0| <= 1, old |D| <= 1) of the stacks in the ISO band"""
    m = n = 0
    for s in stacks:
        if not in_band(s, lo, hi):
            continue
        for f in s['frames']:
            near = abs(f['i'] - g_x0[s['si']]) <= 1 if card else abs(f['D']) <= 1.0
            if near:
                n += 1
                m += f['raw'][key] == f['raw'][key]
    return m, n


def spk_rows(root, name, kind, keep):
    """-> list of (tiles, effective tiles, ms of the box call, summed ms of the frame's calls) per frame of the kept stacks of one run;
    the box call is the second call of a frame (RAW box) for box_src raw, the first (JPEG box) for jpeg"""
    out = []
    d = os.path.join(root, name, kind, 'scores')
    for fn in sorted(os.listdir(d)):
        s = json.load(open(os.path.join(d, fn)))
        k = s['stack'] if kind == 'card' else s['group']
        if k not in keep:
            continue
        for fr in s['frames']:
            cl = fr['spk']['calls']
            src = fr['pair'].get('box_src')
            if not cl or src is None:
                continue
            c = cl[0] if (src == 'jpeg' or len(cl) < 2) else cl[-1]
            out.append((c['tiles'], c['eff'], c['ms'], sum(x['ms'] for x in cl)))
    return np.array(out, float).reshape(-1, 4)


def timing_ms(tdir, name):
    """median over the timing reps of the mean summed ms per frame and of the mean steepness-stage ms; (nan, nan) without timing runs"""
    a, b = [], []
    if tdir:
        for rep in sorted(os.listdir(tdir)):
            ms = []
            for kind in ('card', 'old'):
                d = os.path.join(tdir, rep, name, kind, 'scores')
                if not os.path.isdir(d):
                    continue
                for fn in os.listdir(d):
                    for fr in json.load(open(os.path.join(d, fn)))['frames']:
                        cl = fr['spk']['calls']
                        if cl:
                            ms.append((sum(x['ms'] for x in cl), sum(x['ms2'] for x in cl)))
            if ms:
                a.append(np.mean([m[0] for m in ms]))
                b.append(np.mean([m[1] for m in ms]))
    return (float(np.median(a)), float(np.median(b))) if a else (math.nan, math.nan)


def diag_rows(root, name):
    """-> {basename: in_fa_tile75} of <name>/diag.json, {} when missing"""
    p = os.path.join(root, name, 'diag.json')
    if not os.path.isfile(p):
        return {}
    return {os.path.basename(r['path'])[:-4]: r.get('in_fa_tile75') for r in json.load(open(p))}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--root', required=True)
    ap.add_argument('--stacks', required=True)
    ap.add_argument('--geo', required=True)
    ap.add_argument('--timing', default='')
    ap.add_argument('--default', default='t160_o4_ind')
    ap.add_argument('--detail', default='')
    ap.add_argument('--names', default='', help='comma list (default: every directory of --root with both runs done)')
    a = ap.parse_args()

    lab = json.load(open(X.LABELS))['x0_bl_rel']['stacks']
    gmap = {int(k): v['frames'] for k, v in lab.items()}
    g_x0 = {int(k): v['x0'] for k, v in lab.items()}
    srows = [r for r in csv.DictReader(open(a.stacks)) if int(r['stack']) != 4]
    geo = json.load(open(a.geo))
    exc = {e['group'] for e in json.load(open(F.EXCLUDED_DEFAULT))['stacks']}
    names = (
        a.names.split(',')
        if a.names
        else sorted(
            n
            for n in os.listdir(a.root)
            if os.path.isfile(os.path.join(a.root, n, '.done_card'))
            and os.path.isfile(os.path.join(a.root, n, '.done_old'))
        )
    )
    assert a.default in names, f'default configuration {a.default} not done'
    names = [a.default] + [n for n in names if n != a.default]

    cfg = {}
    for n in names:
        sc = [s for s in C.load_card(os.path.join(a.root, n, 'card', 'scores'), srows) if s['si'] in gmap]
        so = [s for s in F.load(os.path.join(a.root, n, 'old'), geo) if s['gk'] not in exc]
        cfg[n] = (sc, so)
    d_sc, d_so = cfg[a.default]
    for n, (sc, so) in cfg.items():
        assert [s['si'] for s in sc] == [s['si'] for s in d_sc] and [s['gk'] for s in so] == [s['gk'] for s in d_so], n
    keep_c = {s['si'] for s in d_sc}
    keep_o = {s['gk'] for s in d_so}
    print(f'# Box Edges round 2: tile configurations; {len(d_sc)} card stacks, {len(d_so)} old stacks; default {a.default}; '
          f'{len(names)} configurations; stack bootstrap {T.DRAWS} draws, 95 % CI\n')  # fmt: skip

    res = {}  # name -> key -> band -> dict
    for n in names:
        sc, so = cfg[n]
        res[n] = {}
        for key in KEYS:
            res[n][key] = {}
            ca, cb = T.common(d_sc, sc, key)
            oa, ob = T.common(d_so, so, key)
            for bn, lo, hi in F.BANDS:
                r = {}
                ic = [i for i, s in enumerate(sc) if in_band(s, lo, hi)]
                io = [i for i, s in enumerate(so) if in_band(s, lo, hi)]
                r['cov_c'] = coverage(sc, g_x0, key, lo, hi, True)
                r['cov_o'] = coverage(so, g_x0, key, lo, hi, False)
                if len(ic) >= X.MIN_N:
                    dc = draws(len(ic), T.SEED)
                    pc = [X.per_stack_x0(sc[i], key, gmap[sc[i]['si']]) for i in ic]
                    r['card'] = boot(X.stat_x0, pc, dc, CSTAT)
                    pa = [X.per_stack_x0(ca[i], key, gmap[ca[i]['si']]) for i in ic]
                    pb = [X.per_stack_x0(cb[i], key, gmap[cb[i]['si']]) for i in ic]
                    r['card_d'] = diff(boot(X.stat_x0, pa, dc, CSTAT), boot(X.stat_x0, pb, dc, CSTAT))
                    r['card_ps'] = pc
                if len(io) >= 3:
                    do = draws(len(io), T.SEED)
                    po = [F.per_stack(so[i], key) for i in io]
                    r['old'] = boot(F.stat_set, po, do, OSTAT)
                    pa = [F.per_stack(oa[i], key) for i in io]
                    pb = [F.per_stack(ob[i], key) for i in io]
                    r['old_d'] = diff(boot(F.stat_set, pa, do, OSTAT), boot(F.stat_set, pb, do, OSTAT))
                    r['old_ps'] = po
                    if bn == 'all' and 'card_ps' in r:
                        wc = lambda ps: [
                            (float(p['tie_dist'] <= 1) if p['tie_in'] is not None else math.nan, [p['rho']]) for p in ps
                        ]
                        wo = lambda ps: [
                            (
                                float(p['peak_steps'] <= 1.0) if p['peak_steps'] == p['peak_steps'] else math.nan,
                                list(p['rho']),
                            )
                            for p in ps
                        ]
                        mine = wc(r['card_ps']) + wo(r['old_ps'])
                        dp = draws(len(mine), T.SEED)
                        r['pool'] = boot(lambda it: pooled_stat(it), mine, dp, ('within1', 'rho_med'))
                        r['pool_items'] = mine
                res[n][key][bn] = r
        # paired pooled difference to the default
    for n in names:
        for key in KEYS:
            r, d = res[n][key]['all'], res[a.default][key]['all']
            if 'pool' in r:
                dp = draws(len(r['pool_items']), T.SEED)
                r['pool_d'] = diff(d['pool'], r['pool'])

    tile = {}
    for n in names:
        rc = spk_rows(a.root, n, 'card', keep_c)
        ro = spk_rows(a.root, n, 'old', keep_o)
        tile[n] = (rc, ro, np.vstack([rc, ro]))
    tms = {n: timing_ms(a.timing, n) for n in names}
    diag = {n: diag_rows(a.root, n) for n in names}

    # ---------------- summary table
    print(
        '## summary (fa_tile75; tiles and effective tiles over the frames of the card and old stacks with a box reading)\n'
    )
    print('config | tiles/frame mean (median) | effective tiles mean | ms/frame (2 calls) | card within1 [95 % CI] | card stacks with a peak | card in-focus coverage | '
          'old within1 | old stacks with a peak | old AUC | old in-focus coverage')  # fmt: skip
    print('---|---|---|---|---|---|---|---|---|---|---')
    for n in names:
        r = res[n]['fa_tile75']['all']
        tl = tile[n][2]
        cm, cn = r['cov_c']
        om, on = r['cov_o']
        w = r['card']['within1']
        print(f'{n} | {tl[:, 0].mean():.1f} ({np.median(tl[:, 0]):.0f}) | {tl[:, 1].mean():.1f} | {tms[n][0]:.1f} | {T.fmt(w[0], w[1])} | '
              f'{npk(r["card_ps"], "c")} | {cm}/{cn} ({100 * cm / max(cn, 1):.1f}%) | {r["old"]["within1"][0]:.3f} | {npk(r["old_ps"], "o")} | '
              f'{r["old"]["thr_auc"][0]:.3f} | '
              f'{om}/{on} ({100 * om / max(on, 1):.1f}%)')  # fmt: skip

    # ---------------- selection
    print('\n## selection rule (card set only, fixed in advance)\n')
    for key in KEYS:
        order = sorted(names, key=lambda n: (-res[n][key]['all']['card']['within1'][0],
                                             -res[n][key]['all']['cov_c'][0] / max(res[n][key]['all']['cov_c'][1], 1)))  # fmt: skip
        best = order[0]
        bc = res[best][key]['all']['card']['within1'][1]
        elig = [
            n
            for n in names
            if res[n][key]['all']['card']['within1'][1][1] >= bc[0]
            and res[n][key]['all']['card']['within1'][1][0] <= bc[1]
        ]
        pick = min(elig, key=lambda n: (tile[n][2][:, 0].mean(), n))
        print(f'{key}: best on the card by within1 = {best} ({T.fmt(*res[best][key]["all"]["card"]["within1"][:2])}); '
              f'{len(elig)} configurations have an overlapping CI; fewest tiles per frame among them = {pick} '
              f'({tile[pick][2][:, 0].mean():.1f} tiles/frame, card within1 {T.fmt(*res[pick][key]["all"]["card"]["within1"][:2])})')  # fmt: skip
        ro = res[pick][key]['all']['old']
        print(f'  confirmation on the old stacks: within1 {T.fmt(*ro["within1"][:2])}, thr_auc {T.fmt(*ro["thr_auc"][:2])}, '
              f'rho_med {T.fmt(*ro["rho_med"][:2])}, peak_med {T.fmt(*ro["peak_med"][:2])}')  # fmt: skip
        print(
            '  card ranking (top 8): '
            + '; '.join(f'{n} {res[n][key]["all"]["card"]["within1"][0]:.3f}' for n in order[:8])
        )
    print()

    # ---------------- full table, all bands 'all'
    def cell(t, st):
        return T.fmt(t[st][0], t[st][1])

    def dcell(d, st):
        return T.fmt(d[st][0], d[st][1])

    for key in KEYS:
        print(
            f'\n## {key}: all ISO bands, per configuration (paired difference = config - {a.default} on the frames where both read)\n'
        )
        print('config | set | stacks | peak_in or peak_med | within1 | rho_med | AUC | d within1 | d rho_med | d AUC')
        print('---|---|---|---|---|---|---|---|---|---')
        for n in names:
            r = res[n][key]['all']
            c, d = r['card'], r['card_d']
            print(f'{n} | card | {len(r["card_ps"])} (peak n={npk(r["card_ps"], "c")}) | {cell(c, "peak_in")} | {cell(c, "within1")} | {cell(c, "rho_med")} | {cell(c, "auc")} | '
                  f'{dcell(d, "within1")} | {dcell(d, "rho_med")} | {dcell(d, "auc")}')  # fmt: skip
            c, d = r['old'], r['old_d']
            print(f'{n} | old | {len(r["old_ps"])} (peak n={npk(r["old_ps"], "o")}) | {cell(c, "peak_med")} | {cell(c, "within1")} | {cell(c, "rho_med")} | {cell(c, "thr_auc")} | '
                  f'{dcell(d, "within1")} | {dcell(d, "rho_med")} | {dcell(d, "thr_auc")}')  # fmt: skip
            c, d = r['pool'], r['pool_d']
            print(f'{n} | pooled | {len(r["pool_items"])} | - | {cell(c, "within1")} | {cell(c, "rho_med")} | - | {dcell(d, "within1")} | '
                  f'{dcell(d, "rho_med")} | -')  # fmt: skip

    print('\n## tiles per frame, effective independent tiles, ms (timing runs), per configuration\n')
    print('config | card frames | card tiles mean/median | card eff mean | old frames | old tiles mean/median | old eff mean | '
          'ms/frame (2 calls) | steepness-stage ms/frame')  # fmt: skip
    print('---|---|---|---|---|---|---|---|---')
    for n in names:
        rc, ro, _ = tile[n]
        print(f'{n} | {len(rc)} | {rc[:, 0].mean():.1f}/{np.median(rc[:, 0]):.0f} | {rc[:, 1].mean():.1f} | {len(ro)} | '
              f'{ro[:, 0].mean():.1f}/{np.median(ro[:, 0]):.0f} | {ro[:, 1].mean():.1f} | {tms[n][0]:.1f} | {tms[n][1]:.1f}')  # fmt: skip

    print(
        '\n## diag frames (check only, nothing tuned): AF-box in_fa_tile75 and the order of the owner pairs (expected a > b)\n'
    )
    fr = sorted({k for n in names for k in diag[n]})
    if fr:
        print('config | ' + ' | '.join(fr) + ' | ' + ' | '.join(f'{x[-4:]}>{y[-4:]}' for x, y in DIAG_PAIRS))
        print('---|' + '---|' * (len(fr) + len(DIAG_PAIRS)))
        for n in names:
            d = diag[n]
            if not d:
                continue
            ok = []
            for x, y in DIAG_PAIRS:
                vx, vy = d.get(x), d.get(y)
                ok.append(
                    'MISSING'
                    if x not in d or y not in d
                    else ('n/a' if vx is None or vy is None else ('yes' if vx > vy else 'NO'))
                )
            print(
                f'{n} | ' + ' | '.join('-' if d.get(k) is None else f'{d[k]:.3f}' for k in fr) + ' | ' + ' | '.join(ok)
            )

    if a.detail:
        sys.stdout.flush()
        with open(a.detail, 'w') as fh:
            fh.write(
                '# Box Edges round 2, per ISO band (fa_tile75 and es_n50), card and old stacks; paired d = config - default\n\n'
            )
            for key in KEYS:
                fh.write(
                    f'\n## {key}\n\nconfig | band | set | stacks | in-focus coverage | within1 | rho_med | AUC | d within1 | d AUC\n---|---|---|---|---|---|---|---|---|---\n'
                )
                for n in names:
                    for bn, lo, hi in F.BANDS:
                        r = res[n][key][bn]
                        if 'card' in r:
                            m, k = r['cov_c']
                            fh.write(f'{n} | {bn} | card | {len(r["card_ps"])} (peak n={npk(r["card_ps"], "c")}) | {m}/{k} | {cell(r["card"], "within1")} | {cell(r["card"], "rho_med")} | '
                                     f'{cell(r["card"], "auc")} | {dcell(r["card_d"], "within1")} | {dcell(r["card_d"], "auc")}\n')  # fmt: skip
                        if 'old' in r:
                            m, k = r['cov_o']
                            fh.write(f'{n} | {bn} | old | {len(r["old_ps"])} (peak n={npk(r["old_ps"], "o")}) | {m}/{k} | {cell(r["old"], "within1")} | {cell(r["old"], "rho_med")} | '
                                     f'{cell(r["old"], "thr_auc")} | {dcell(r["old_d"], "within1")} | {dcell(r["old_d"], "thr_auc")}\n')  # fmt: skip


if __name__ == '__main__':
    main()
