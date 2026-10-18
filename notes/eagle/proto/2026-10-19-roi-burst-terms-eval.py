# PROTOTYPE, not runtime code (eagle 2026-10-19). Paths: MAGPIE_SCRATCH holds eagle-roi/ (this run) and eagle-plevel/ (validate.py score
# cache hcp_scores.json and the stack geometry ugeo.json of 2026-10-18); MAGPIE_REPO is the magpie checkout or worktree.
import os as _os
import json, math, sys
import numpy as np

W = _os.environ['MAGPIE_REPO']
sys.path.insert(0, W)
sys.path.insert(0, W + '/analysis-scripts/pairval')
import validate as V
from field import merged

S = _os.environ['MAGPIE_SCRATCH'] + '/eagle-roi/'
RT = json.load(open(S + 'roi/roi_terms.json'))
HC = json.load(open(_os.environ['MAGPIE_SCRATCH'] + '/eagle-plevel/hcp_scores.json'))
rng = np.random.default_rng(3)
VARS = ['crop480', 'roi240', 'jit24', 'jit48', 'afbox', 'ref1', 'ref2', 'ref3']


def xrel(g):
    return np.array([math.log(max(v, 0.0) + 0.1) if v is not None and math.isfinite(v) else np.nan for v in g])


def cen(x):
    x = np.asarray(x, float)
    f = np.isfinite(x)
    return x - np.median(x[f]) if f.sum() >= 2 else np.full(len(x), np.nan)


def sp(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 4:
        return np.nan
    return np.corrcoef(np.argsort(np.argsort(a[ok])), np.argsort(np.argsort(b[ok])))[0, 1]


recs = []  # one per decided pair: set, burst, iso, pick, per-score (sa, sb)
inv = {v: dict(sx=[], sb=[], rx=[], rb=[]) for v in VARS}
for sname in ('H', 'C', 'P'):
    groups = V.read_picks(S + f'picks/{sname}.csv', sname)
    for (key, crop), g in groups.items():
        ck = f'{sname}|{key}|{crop}'
        e = RT.get(ck)
        if not e:
            continue
        names = e['names']
        idx = {n: i for i, n in enumerate(names)}
        sc = {}
        base = e['var']['crop480']
        for v in VARS:
            d = e['var'].get(v)
            if not d or 'gd' not in d:
                continue
            xr = xrel(d['gd'])
            bo = cen(d.get('bx'))
            rx = cen(d['rx']) if 'rx' in d else cen(d.get('bx'))
            sc[f'gd:{v}'] = xr
            sc[f'bo:{v}'] = bo
            sc[f'rb:{v}'] = rx
            if v != 'crop480' and len(names) >= 4:
                inv[v]['sx'].append(sp(xr, xrel(base['gd'])))
                inv[v]['sb'].append(sp(bo, cen(base['bx'])))
                for k_, a_, b_ in (('rx', xr, xrel(base['gd'])), ('rb', bo, cen(base['bx']))):
                    ok = np.isfinite(a_) & np.isfinite(b_)
                    if ok.sum() >= 4 and np.std(b_[ok]) > 0:
                        inv[v][k_].append(np.std(a_[ok] - b_[ok]) / np.std(b_[ok]))
        # Fusion with the variant's terms (other inputs from the validate.py cache of the same crop)
        h = HC.get(ck)
        if h:
            hi = {n: i for i, n in enumerate(h['names'])}
            have = [n for n in names if n in hi and h['frames'][hi[n]].get('logit_crop') is not None]
            for v in VARS + ['none']:
                if v != 'none' and f'gd:{v}' not in sc:
                    continue
                feats = []
                for n in have:
                    f = h['frames'][hi[n]]
                    gd = None if v == 'none' else e['var'][v]['gd'][idx[n]]
                    feats.append(
                        dict(
                            fa_p=f['fa_p'],
                            fa_tile75=f['fa_tile75'],
                            sn_ref=f['sn_ref'],
                            es_n50=f['es_n50'],
                            x_E=f['x_E'],
                            gd_z=gd,
                            bl_rel=None,
                            airy=0.0,
                        )
                    )
                if v != 'none':
                    b = e['var'][v]['rx' if v in ('crop480', 'jit24', 'jit48') else 'bx']
                    bb = np.array([b[idx[n]] if b[idx[n]] is not None else np.nan for n in have], float)
                    bb = cen(bb)
                    for f_, x_ in zip(feats, bb):
                        f_['bl_rel'] = None if not np.isfinite(x_) else float(x_)
                res = merged.burst_explain(feats)
                arr = np.full(len(names), np.nan)
                for n, r in zip(have, res):
                    arr[idx[n]] = r['logit']
                sc[f'fu:{v}'] = arr
            arr = np.full(len(names), np.nan)
            for n in have:
                arr[idx[n]] = h['frames'][hi[n]]['logit_crop']
            sc['fu:shipped'] = arr
        for a, b, pick, kind in g['rows'].values():
            if pick == 'T' or a not in idx or b not in idx:
                continue
            recs.append(
                dict(
                    set=sname,
                    burst=ck,
                    pick=1 if pick == 'L' else -1,
                    s={k: (x[idx[a]], x[idx[b]]) for k, x in sc.items()},
                )
            )


def agree(rs, k):
    v = np.full(len(rs), np.nan)
    for i, r in enumerate(rs):
        if k not in r['s']:
            continue
        sa, sb = r['s'][k]
        if not (np.isfinite(sa) and np.isfinite(sb)) or sa == sb:
            continue
        v[i] = 1.0 if (sa > sb) == (r['pick'] > 0) else 0.0
    return v


def rep(rs, keys, ref):
    bu = {b: i for i, b in enumerate(sorted({r['burst'] for r in rs}))}
    bi = np.array([bu[r['burst']] for r in rs])
    av = agree(rs, ref)
    for k in keys:
        v = agree(rs, k)
        m = ~np.isnan(v)
        if m.sum() == 0:
            continue
        a = V.boot(bi[m], v[m], np.ones(m.sum()), 2000, rng)
        both = m & ~np.isnan(av)
        d = V.boot(bi[both], v[both] - av[both], np.ones(both.sum()), 2000, rng) if k != ref and both.sum() else None
        print(f'   {k:14s} {V.fmt(a):34s} vs {ref}: {V.fmt_d(d)}')


for grp, rs in [
    ('H', [r for r in recs if r['set'] == 'H']),
    ('C+P', [r for r in recs if r['set'] != 'H']),
    ('all', recs),
]:
    print(f'## {grp}: {len(rs)} decided pairs, {len({r["burst"] for r in rs})} bursts')
    print('  Green Detail xrel')
    rep(rs, [f'gd:{v}' for v in VARS], 'gd:crop480')
    print('  Burst Octaves on the ROI tiling (bx)')
    rep(rs, [f'bo:{v}' for v in VARS], 'bo:crop480')
    print('  Burst Octaves runtime 2x2/288 (rx)')
    rep(rs, [f'rb:{v}' for v in ('crop480', 'jit24', 'jit48', 'ref1', 'ref2', 'ref3')], 'rb:crop480')
    print('  Fusion logit with the variant terms (other inputs on the crop)')
    rep(rs, ['fu:shipped', 'fu:none'] + [f'fu:{v}' for v in VARS], 'fu:crop480')
print('## invariance: median within-burst Spearman with crop480 [and median sd(diff)/sd(crop480)]')
for v in VARS[1:]:
    d = inv[v]
    if d['sx']:
        print(
            f'   {v:8s} GD rho {np.nanmedian(d["sx"]):.2f} ratio {np.nanmedian(d["rx"]):.2f} | BO rho {np.nanmedian(d["sb"]):.2f} ratio {np.nanmedian(d["rb"]):.2f}  (bursts {len(d["sx"])})'
        )
