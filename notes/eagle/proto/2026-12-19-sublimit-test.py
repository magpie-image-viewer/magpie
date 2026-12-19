#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-12-19). The pre-registered kill test of notes/eagle/2026-12-19-sublimit-spread.md:
# do the owner's picks (human) among pairs whose two frames both read S = 100 agree with the order of the sub-limit reading
# e = u - u_lim (log2 sensor px, lower = sharper)? Reads the scores.json of 2026-12-19-sublimit-run.py (recomputed from the RAWs).
# usage: python 2026-12-19-sublimit-test.py --tree TREE --scores DIR/scores.json [--json OUT.json]
import argparse
import json
import math
import os
import sys

import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument('--tree', required=True)
ap.add_argument('--scores', required=True)
ap.add_argument('--json')
a = ap.parse_args()
sys.path.insert(0, os.path.join(a.tree, '.claude', 'skills', 'magpie-harness', 'scripts'))
import _mh  # noqa: E402

_mh.load_env()
_mh.use_tree(a.tree)
import validate as V  # noqa: E402
from field import levelv3 as L3, merged  # noqa: E402

SEED, DRAWS, MIN_N, MIN_SC = 20261219, 10000, 20, 3


def post_sd(f):
    """(u, sd_u, binding) of one frame: the level v3 u (log2 sensor px) and the sd of the reading that sets it. Replicates
    levelv3.level_of: u = min(u2, max(ue, u_floor)) (or the floor-censored posterior at ew_s <= 0.40). sd: the grid posterior's sd
    when the posterior binds; sigma_EW(Ln) / b_EW when the RAW Edge Width bound binds (its own line scatter in u)"""
    g = L3.gate(f)[0]
    ln = math.log2(g['sn_ref'] / L3.S0)
    r = L3.level_of(f, bool(merged.motion_smear(f)))

    def grid(floor=None):
        logp = np.zeros_like(L3.U_GRID)
        used = False
        for x, k, is_cut in ((L3._lg(g.get('fa_tile75')), L3.BE, False), (L3._lg(g.get('raw_cut')), L3.CUT2, True)):
            if x is None:
                continue
            if is_cut and g.get('c_zc') is None:
                continue
            logp = logp + L3._line_ll(k, x, ln, g, 'cut' if is_cut else 'be', L3.U_GRID)
            used = True
        if floor is not None:
            logp = logp + L3._line_ll(L3.EW, floor, ln, g, 'floor', L3.U_GRID)
        xr = L3.rd_x(g)[0]
        if xr is not None and used:
            logp = logp + L3._line_ll(L3.RD, xr, ln, g, 'rd', L3.U_GRID)
        if not used:
            return None, None
        p = np.exp(logp - logp.max())
        p /= p.sum()
        med = float(np.interp(0.5, np.cumsum(p), L3.U_GRID))
        mu = float((p * L3.U_GRID).sum())
        return med, float(math.sqrt((p * (L3.U_GRID - mu) ** 2).sum()))

    sd_ew = L3._sigma(L3.EW['sg'], ln) / L3.EW['b']
    ue = r['ue']
    if ue is None:
        m, s = grid()
        return r, s, 'posterior'
    floor = L3.u_floor(g.get('airy')) if g['ew_s'] <= 0.40 + 1e-9 else None
    m, s = grid(floor)
    if m is None or ue < m - 1e-9:
        return r, sd_ew, 'edge width' if ue > L3.u_floor(g.get('airy')) + 1e-9 else 'edge width at u_floor'
    return r, s, 'posterior' + (' (floor term)' if floor is not None else '')


sets = {
    p.split('=')[0]: V.read_picks(os.path.join(_mh.data_dir(), p.split('=')[1]), p.split('=')[0])
    for p in ('H=pairs-hiiso-state4/picks.csv', 'C=pairs-card1017-state/picks.csv', 'P=pairs-afpulse-state/picks.csv')
}
cache = json.load(open(a.scores))
recs = V.pair_table(sets, cache)
V.assign_scenes(recs)
# attach e, u, sd per frame (from the stored crop readings, level v3 replicated: parity checked against s_crop / e_crop)
parity_bad, fr_cache = 0, {}


def frame(burst, nm):
    if (burst, nm) in fr_cache:
        return fr_cache[(burst, nm)]
    e = cache[burst]
    f = e['frames'][e['names'].index(nm)]
    out = dict(S=f.get('s_crop'), e=f.get('e_crop'), u=None, ul=None, sd=None, bind=None)
    ft = f.get('_feat')
    if ft is not None and f.get('s_crop') is not None:
        r, sd, bind = post_sd(ft)
        out.update(u=r['u'], ul=r['u_lim'], sd=sd, bind=bind, S3=r['S'])
        global parity_bad
        if r['S'] is None or abs(r['S'] - f['s_crop']) > 1e-6 or abs((r['u'] - r['u_lim']) - f['e_crop']) > 1e-6:
            parity_bad += 1
    fr_cache[(burst, nm)] = out
    return out


T = []
T_parity_bad = []
n_all = 0
for r in recs:
    n_all += 1
    nm = r['pid'].split('|')[-2:]
    # pid names are sorted; recover the pick orientation from the picks rows
    key, crop = r['burst'].split('|', 1)[1].rsplit('|', 1)
    g = sets[r['set']][(key, crop)]
    row = next(x for x in g['rows'].values() if sorted(x[:2]) == sorted(nm))
    fa, fb = frame(r['burst'], row[0]), frame(r['burst'], row[1])
    if r.get('unr') or fa['S'] is None or fb['S'] is None:
        continue
    if not (fa['S'] == 100.0 and fb['S'] == 100.0):
        continue
    win, lose = (fa, fb) if r['pick'] > 0 else (fb, fa)
    de = lose['e'] - win['e']  # > 0: the owner's pick has the lower e (agrees)
    du = (lose['u'] - win['u']) if None not in (lose['u'], win['u']) else None
    ag = 0.5 if (abs(de) < 1e-6 or (du is not None and abs(du) < 1e-6)) else float(de > 0)  # amendment 1a: clamp ties
    agu = None if du is None else (0.5 if abs(du) < 1e-6 else float(du > 0))
    sdc = math.hypot(win['sd'], lose['sd']) if None not in (win['sd'], lose['sd']) else None
    if fa['u'] is not None and (
        abs(fa['S3'] - fa['S']) > 1e-6
        or abs(fa['u'] - fa['ul'] - fa['e']) > 1e-6
        or abs(fb['S3'] - fb['S']) > 1e-6
        or abs(fb['u'] - fb['ul'] - fb['e']) > 1e-6
    ):
        T_parity_bad.append(r['pid'])
    if fa['u'] is None or fb['u'] is None:
        T_parity_bad.append(r['pid'] + ' (no _feat)')
    T.append(
        dict(
            set=('C-gap' if r['kind'] == 'gap' else 'C-full') if r['set'] == 'C' else r['set'],
            iso=r['iso'],
            scene=r['scene'],
            burst=r['burst'],
            ag=ag,
            agu=agu,
            de=de,
            sdc=sdc,
            ew=win['e'],
            el=lose['e'],
            zw=None if not win['sd'] else win['e'] / win['sd'],
            zl=None if not lose['sd'] else lose['e'] / lose['sd'],
            bw=win['bind'],
            bl=lose['bind'],
        )
    )


def boot(rows, key, unit):
    rows = [x for x in rows if x[key] is not None]
    if not rows:
        return None
    us = sorted({x[unit] for x in rows})
    ix = {u: i for i, u in enumerate(us)}
    ui = np.array([ix[x[unit]] for x in rows])
    v = np.array([x[key] for x in rows], float)
    n = np.bincount(ui, minlength=len(us)).astype(float)
    k = np.bincount(ui, weights=v, minlength=len(us))
    rng = np.random.default_rng(SEED)
    draw = rng.integers(0, len(us), size=(DRAWS, len(us)))
    ns, ks = n[draw].sum(1), k[draw].sum(1)
    q = np.percentile(ks / ns, [2.5, 97.5])
    return dict(
        n=len(rows),
        units=len(us),
        pt=float(v.mean()),
        lo=float(q[0]),
        hi=float(q[1]),
        ties=int(sum(1 for x in rows if x[key] == 0.5)),
    )


def band(iso):
    for nm, lo, hi in V.BANDS:
        if iso is not None and lo <= iso < hi:
            return nm
    return '?'


cells = (
    [('all', T)]
    + [(s, [x for x in T if x['set'] == s]) for s in ('H', 'C-full', 'C-gap', 'P')]
    + [('ISO ' + b, [x for x in T if band(x['iso']) == b]) for b, _, _ in V.BANDS]
)
res = dict(n_pairs_all=n_all, n_T=len(T), parity_bad_all_frames=parity_bad, T_parity_bad=T_parity_bad, cells={})
cls = lambda x: sum(1 for b in (x['bw'], x['bl']) if b == 'edge width at u_floor')  # noqa: E731
res['T_by_floor_class'] = {k: sum(1 for x in T if cls(x) == k) for k in (2, 1, 0)}
res['T_u_ties'] = sum(1 for x in T if x['agu'] == 0.5)
verdict = len(T) >= MIN_N
for name, rows in cells:
    sc = boot(rows, 'ag', 'scene')
    bu = boot(rows, 'ag', 'burst')
    su = boot(rows, 'agu', 'scene')
    testable = sc is not None and sc['n'] >= MIN_N and sc['units'] >= MIN_SC
    passed = testable and sc['lo'] > 0.5
    # amendment 1a: leave-one-scene-out
    loso = None
    if sc is not None:
        scn = sorted({x['scene'] for x in rows})
        per = {s_: [x['ag'] for x in rows if x['scene'] == s_] for s_ in scn}
        loso = {s_: float(np.mean([x['ag'] for x in rows if x['scene'] != s_])) if len(scn) > 1 else None for s_ in scn}
        per = {s_: (len(v), float(np.mean(v))) for s_, v in per.items()}
        if testable and any(v is not None and v <= 0.5 for v in loso.values()):
            passed = False
    if testable and not passed:
        verdict = False
    if name == 'all' and not (sc and sc['lo'] > 0.5):
        verdict = False
    res['cells'][name] = dict(
        per_scene=per if sc else None,
        loso_min=min([v for v in loso.values() if v is not None], default=None) if loso else None,
        scene=sc,
        burst=bu,
        u_only_scene=su,
        testable=testable,
        passed=passed,
        harm=bool(sc and sc['pt'] < 0.5),
    )
res['verdict'] = 'PASS' if verdict else ('STOP: too few tied pairs' if len(T) < MIN_N else 'FAIL')
# secondary (descriptive): resolvability split and the margin order
res_rows = [x for x in T if x['sdc']]
big = [x for x in res_rows if abs(x['de']) > x['sdc']]
small = [x for x in res_rows if abs(x['de']) <= x['sdc']]
for x in T:
    x['agz'] = (
        None
        if (x['zw'] is None or x['zl'] is None)
        else (0.5 if abs(x['zl'] - x['zw']) < 1e-9 else float(x['zl'] > x['zw']))
    )
res['secondary'] = dict(
    resolvable=boot(big, 'ag', 'scene'),
    unresolvable=boot(small, 'ag', 'scene'),
    margin_z=boot(T, 'agz', 'scene'),
    de_abs_q=[float(np.percentile([abs(x['de']) for x in T], q)) for q in (10, 25, 50, 75, 90)] if T else None,
    sdc_q=[float(np.percentile([x['sdc'] for x in res_rows], q)) for q in (10, 25, 50, 75, 90)] if res_rows else None,
    e_q=[float(np.percentile([v for x in T for v in (x['ew'], x['el'])], q)) for q in (0, 10, 25, 50, 75, 90, 100)]
    if T
    else None,
    binding={
        b: sum(1 for x in T for v in (x['bw'], x['bl']) if v == b) for b in {v for x in T for v in (x['bw'], x['bl'])}
    },
)
for name, rows in cells[1:]:
    res['cells'][name]['n_scenes_list'] = sorted({x['scene'] for x in rows})
print(json.dumps(res, indent=1))
if a.json:
    json.dump(dict(res=res, T=T), open(a.json, 'w'), indent=1)
