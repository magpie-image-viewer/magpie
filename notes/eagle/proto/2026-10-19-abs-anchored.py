# PROTOTYPE, not runtime code (eagle 2026-10-19). Paths: MAGPIE_SCRATCH holds eagle-roi/ (this run) and eagle-plevel/ (validate.py score
# cache hcp_scores.json and the stack geometry ugeo.json of 2026-10-18); MAGPIE_REPO is the magpie checkout or worktree.
import os as _os

# cross-stack agreement with u_geo (HUMAN-derived) for u_full, u_nt, u_s, and the shipped p_lvl as the c43ddaa reference.
import json, math, sys
import numpy as np

sys.path.insert(0, _os.environ['MAGPIE_REPO'])
from field import merged

E = _os.environ['MAGPIE_SCRATCH'] + '/eagle-plevel/'
HC = json.load(open(E + 'hcp_scores.json'))
UG = json.load(open(E + 'ugeo.json'))
rng = np.random.default_rng(5)
B1 = merged.STAGE_B[1]


def feats(e, airy):
    out, nm = [], []
    for n, f in zip(e['names'], e['frames']):
        if f.get('logit_crop') is None or f.get('sn_ref') is None:
            continue
        out.append(
            dict(
                fa_p=f['fa_p'],
                fa_tile75=f['fa_tile75'],
                sn_ref=f['sn_ref'],
                es_n50=f['es_n50'],
                x_E=f['x_E'],
                gd_z=f['gd_z'],
                bl_rel=f['bl_rel'],
                airy=airy.get(n, 0.0),
            )
        )
        nm.append(n)
    return out, nm


def recentre(fs):
    b = np.array([np.nan if f['bl_rel'] is None else f['bl_rel'] for f in fs])
    if np.isfinite(b).sum() >= 2:
        b = b - np.nanmedian(b)
    for f, x in zip(fs, b):
        f['bl_rel'] = None if not np.isfinite(x) else float(x)
    return fs


def scores(fs):
    rf = merged.burst_explain(fs)
    rn = merged.burst_explain([dict(f, gd_z=None, bl_rel=None) for f in fs])
    uf = np.array([r['uhat'] for r in rf])
    un = np.array([r['uhat'] for r in rn])
    ln = np.array([r['noise']['ln'] for r in rf])
    b = int(np.argmin(uf))
    us = un[b] + (uf - uf[b])
    u1 = merged.explain(dict(fs[b], gd_z=None, bl_rel=None))['uhat']
    u1s = u1 + (uf - uf[b])
    pl = np.array([r['p'] for r in rf])
    return dict(uf=uf, un=un, us=us, u1s=u1s, ln=ln, pl=pl)


# composition: near-focus subsets and random halves
sh = {k: [] for k in ('uf', 'un', 'us', 'u1s')}
hv = {k: [] for k in ('uf', 'un', 'us', 'u1s')}
rows = []
for ck, e in HC.items():
    g = UG.get(ck)
    airy = g['airy'] if g else {}
    fs, nm = feats(e, airy)
    if len(fs) < 2:
        continue
    full = scores([dict(f) for f in fs])
    if g and g['n_pairs'] >= 20:
        for i, n in enumerate(nm):
            if n in g['u']:
                rows.append(
                    dict(
                        ck=ck,
                        set=g['set'],
                        ug=g['u'][n],
                        F=g['F'],
                        airy=fs[i]['airy'],
                        ln=full['ln'][i],
                        **{k: full[k][i] for k in ('uf', 'un', 'us', 'u1s', 'pl')},
                    )
                )
    if len(fs) < 8:
        continue
    ref = np.array([g['u'].get(x, np.nan) for x in nm]) if g and g['n_pairs'] >= 20 else full['uf']
    k = np.flatnonzero(ref <= np.nanmin(ref) + 1.0)
    bfull = int(np.argmin(full['uf']))
    if 2 <= len(k) < len(fs) and bfull in k:
        sub = scores(recentre([dict(fs[i]) for i in k]))
        j = list(k).index(bfull)
        for kk in sh:
            sh[kk].append(sub[kk][j] - full[kk][bfull])
    for _ in range(100):
        k = np.sort(rng.choice(len(fs), len(fs) // 2, replace=False))
        if bfull not in k:
            continue
        sub = scores(recentre([dict(fs[i]) for i in k]))
        j = list(k).index(bfull)
        for kk in hv:
            hv[kk].append(sub[kk][j] - full[kk][bfull])
print('best frame shift, near-focus subset (stacks: within 1 log2 of the best u_geo):')
for k, v in sh.items():
    v = np.array(v)
    print(
        f'   {k}: n {len(v)} median {np.median(v):+.3f} p10 {np.percentile(v, 10):+.3f} p90 {np.percentile(v, 90):+.3f}'
    )
print('best frame shift, random halves that keep it:')
for k, v in hv.items():
    v = np.array(v)
    print(f'   {k}: n {len(v)} median |d| {np.median(np.abs(v)):.3f} p90 |d| {np.percentile(np.abs(v), 90):.3f}')
json.dump(rows, open('anch_rows.json', 'w'))
# cross-stack agreement vs u_geo (pairs of frames from different stacks, |du_geo| >= 0.5), stack bootstrap
st = sorted({r['ck'] for r in rows})
si = {s: i for i, s in enumerate(st)}
S_ = np.array([si[r['ck']] for r in rows])
U = np.array([r['ug'] for r in rows])
I, J = np.triu_indices(len(rows), 1)
keep = (S_[I] != S_[J]) & (np.abs(U[I] - U[J]) >= 0.5)
I, J = I[keep], J[keep]
sharpI = U[I] < U[J]


def lim(r):
    return math.log2(math.hypot(0.9, r['airy']))


cols = {
    'p_lvl (c43ddaa)': np.array([r['pl'] for r in rows]),
    '-u_full': -np.array([r['uf'] for r in rows]),
    '-u_nt': -np.array([r['un'] for r in rows]),
    '-u_s': -np.array([r['us'] for r in rows]),
    '-u1s': -np.array([r['u1s'] for r in rows]),
    '-e(u1s, beta 0.25)': -np.array([r['u1s'] - 0.25 * r['ln'] - lim(r) for r in rows]),
    '-e(u_s, noise cancelled)': -np.array([r['us'] - B1 * r['ln'] - lim(r) for r in rows]),
    '-e(u_full, noise cancelled)': -np.array([r['uf'] - B1 * r['ln'] - lim(r) for r in rows]),
}


def agree_w(x, w):
    d = x[I] - x[J]
    dec = d != 0
    ok = (d > 0) == sharpI
    ww = w[S_[I]] * w[S_[J]] * dec
    return 100 * (ww * ok).sum() / ww.sum()


ref = cols['p_lvl (c43ddaa)']
for name, x in cols.items():
    pt = agree_w(x, np.ones(len(st)))
    B = []
    for _ in range(1000):
        w = np.bincount(rng.integers(0, len(st), len(st)), minlength=len(st)).astype(float)
        B.append((agree_w(x, w), agree_w(x, w) - agree_w(ref, w)))
    B = np.array(B)
    print(
        f'{name:30s} cross-stack {pt:.1f} [{np.percentile(B[:, 0], 2.5):.1f}, {np.percentile(B[:, 0], 97.5):.1f}]  vs p_lvl {pt - agree_w(ref, np.ones(len(st))):+.1f} [{np.percentile(B[:, 1], 2.5):+.1f}, {np.percentile(B[:, 1], 97.5):+.1f}]  ({len(I)} pairs, {len(st)} stacks)'
    )
foc = [r for r in rows if r['ug'] <= min(q['ug'] for q in rows if q['ck'] == r['ck']) + 0.25 and r['F'] < 2]
for k in ('uf', 'us', 'u1s'):
    d = np.array([r[k] - 0.25 * r['ln'] - lim(r) for r in foc])
    print(
        f'in-focus frames of stacks that reach focus (F < 2): {len(foc)} frames, {len({r["ck"] for r in foc})} stacks; e0({k}) median {np.median(d):+.3f} sd {d.std():.3f}'
    )
