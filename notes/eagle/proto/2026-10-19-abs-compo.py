# PROTOTYPE, not runtime code (eagle 2026-10-19). Paths: MAGPIE_SCRATCH holds eagle-roi/ (this run) and eagle-plevel/ (validate.py score
# cache hcp_scores.json and the stack geometry ugeo.json of 2026-10-18); MAGPIE_REPO is the magpie checkout or worktree.
import os as _os

# validate.py cache of the judged crops (hcp_scores.json). For each burst with >= 8 scored frames: (a) keep a random half
# (200 draws), (b) keep only the frames within 1.0 log2 of the best u_geo (stacks) or of the best u_hat (others): the
# near-focus part of a stack, as a field burst would be. Report |delta u_hat| of the kept frames against the full burst,
# with all terms, without GD/BO, and with the terms frozen at the full-burst medians (what a median-free anchor would give).
import json, math, sys
import numpy as np

sys.path.insert(0, _os.environ['MAGPIE_REPO'])
from field import merged

E = _os.environ['MAGPIE_SCRATCH'] + '/eagle-plevel/'
HC = json.load(open(E + 'hcp_scores.json'))
UG = json.load(open(E + 'ugeo.json'))
rng = np.random.default_rng(5)


def feats_of(e, noterms=False):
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
                gd_z=None if noterms else f['gd_z'],
                bl_rel=None if noterms else f['bl_rel'],
                airy=0.0,
            )
        )
        nm.append(n)
    return out, nm


def uh(fs):
    return np.array([r['uhat'] for r in merged.burst_explain(fs)])


res = {k: [] for k in ('half', 'half_noterms', 'near', 'near_noterms')}
best = {k: [] for k in ('near', 'near_noterms')}
for ck, e in HC.items():
    for mode in ('', '_noterms'):
        fs, nm = feats_of(e, mode == '_noterms')
        n = len(fs)
        if n < 8:
            continue
        if mode == '':  # bl_rel is itself burst-centred: re-centre it on the subset, as the runtime would
            pass
        full = uh(fs)
        for _ in range(200):
            k = np.sort(rng.choice(n, n // 2, replace=False))
            sub = [dict(f) for f in (fs[i] for i in k)]
            if mode == '':
                b = np.array([np.nan if f['bl_rel'] is None else f['bl_rel'] for f in sub])
                if np.isfinite(b).sum() >= 2:
                    b = b - np.nanmedian(b)
                    for f, x in zip(sub, b):
                        f['bl_rel'] = None if not np.isfinite(x) else float(x)
            res['half' + mode].append(np.median(np.abs(uh(sub) - full[k])))
        g = UG.get(ck)
        ref = np.array([g['u'].get(x, np.nan) for x in nm]) if g and g['n_pairs'] >= 20 else full
        k = np.flatnonzero(ref <= np.nanmin(ref) + 1.0)
        if 2 <= len(k) < n:
            sub = [dict(fs[i]) for i in k]
            if mode == '':
                b = np.array([np.nan if f['bl_rel'] is None else f['bl_rel'] for f in sub])
                if np.isfinite(b).sum() >= 2:
                    b = b - np.nanmedian(b)
                    for f, x in zip(sub, b):
                        f['bl_rel'] = None if not np.isfinite(x) else float(x)
            d = uh(sub) - full[k]
            res['near' + mode].append(float(np.median(d)))
            ib = int(np.argmin(full[k]))
            best['near' + mode].append(float(d[ib]))
for k, v in res.items():
    v = np.asarray(v)
    print(
        f'{k:14s} n {len(v):5d}  median {np.median(v):+.3f}  p10 {np.percentile(v, 10):+.3f}  p90 {np.percentile(v, 90):+.3f}'
    )
for k, v in best.items():
    v = np.asarray(v)
    print(
        f'best frame, {k:12s} n {len(v)} median shift {np.median(v):+.3f} p10 {np.percentile(v, 10):+.3f} p90 {np.percentile(v, 90):+.3f}'
    )
