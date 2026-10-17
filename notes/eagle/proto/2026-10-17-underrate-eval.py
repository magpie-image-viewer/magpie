# PROTOTYPE, not runtime code. eagle 2026-10-17. HUMAN grades (854 set, 835 usable rows) and the user's ordinal labels of
# burst R52_0012..0024. Which Fusion inputs carry the ranking; does dropping or correcting lum_r2post help?
"""Usage: .venv/bin/python notes/eagle/proto/2026-10-17-underrate-eval.py <f854.csv> <burst_inputs.json> <outdir>

Protocol (as 2026-10-12-shrink-refit-fit.py, model 'new' = runtime RAW Box shrink inputs): merged form (T4.fit_fus, ridge,
ISO >= 1600 fit rows, Ln interactions), leave one burst out; AUC sharp vs rest and within-burst ordinal pair accuracy;
burst bootstrap 1000, paired differences vs M5 (all five inputs). The all-row fit of each model is applied to the burst."""

import importlib.util
import json
import math
import os
import pickle
import sys

sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[3] / 'analysis-scripts' / 'contentmap'))
import env  # noqa: F401,E402  (paths)

sys.path.insert(0, os.path.join(env.R, 'calib'))
import numpy as np  # noqa: E402

import common as C  # noqa: E402
import m1_models as M1  # noqa: E402
import t4_fusion as T4  # noqa: E402
import v3lib as L  # noqa: E402
from field import framenoise, rawfeat  # noqa: E402

spec = importlib.util.spec_from_file_location(
    'sr', os.path.join(os.path.dirname(__file__), '2026-10-12-shrink-refit-fit.py')
)
SR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SR)

KAPPA = 1.94
Z_GATE = 5.0  # corrected z_REF below which lum_r2post is treated as missing (gate variant)
LAB = {12: 0, 13: 0, 14: 0, 15: 1, 16: 3, 17: 2, 18: 1, 19: 1, 20: 1, 21: 1, 22: 1, 23: 1, 24: 1}


def kappa_lum(S):
    """lum_r2post / lum_z2_log10 with the band-sum sd corrected by KAPPA (z / KAPPA), same sums and slope chain"""
    D = S['D']
    fr = {
        o['path']: o for o in pickle.load(open(os.path.join(C.NOISE_OUT, 'refit_frames.pkl'), 'rb')) if 'err' not in o
    }
    n = len(D['path'])
    recs = []
    for i, p in enumerate(D['path']):
        f = fr[p]
        recs.append(dict(dict(f['noise']), iso=float(D['iso'][i]), model=f['model'], shutter=f['shutter']))
        recs[-1].setdefault('contam', 1.0)
    a_used = np.full(n, np.nan)
    folders = np.array([os.path.dirname(p) for p in D['path']])
    for fo in np.unique(folders):
        ix = np.where(folders == fo)[0]
        a_u, _ = framenoise.resolve([recs[i] for i in ix])
        a_used[ix] = a_u
    r2k, z2k, zrk = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    for i, p in enumerate(D['path']):
        if np.isfinite(a_used[i]):
            lum = rawfeat.lum_from_sums(fr[p]['sums'], a_used[i], 0.0)
            z2, zr, r2 = lum['z_B2'] / KAPPA, lum['z_REF'] / KAPPA, lum['r2']
            r2k[i] = rawfeat.posterior(r2, z2, zr, float(D['delta_r2'][i]) if np.isfinite(D['delta_r2'][i]) else 0.0)
            z2k[i] = math.log10(max(z2, rawfeat.Z_FLOOR)) + math.log10(KAPPA)
            zrk[i] = zr
    return r2k, z2k, zrk


def pair_acc(score, ordg, grp, idx=None):
    idx = np.arange(len(score)) if idx is None else idx
    good = tot = 0.0
    g = grp[idx]
    for b in np.unique(g):
        ii = idx[g == b]
        s, o = score[ii], ordg[ii]
        d_o = o[:, None] - o[None, :]
        d_s = s[:, None] - s[None, :]
        m = d_o > 0
        tot += m.sum()
        good += (d_s[m] > 0).sum() + 0.5 * (d_s[m] == 0).sum()
    return good / tot if tot else np.nan


def main():
    src, bjson, out = sys.argv[1:4]
    os.makedirs(out, exist_ok=True)
    S, X, _ = M1.load()
    Xv, sg = SR.inputs(S, X, SR.rows_of(src, 'rb1_'))
    sn = np.where(np.isfinite(sg), sg, np.nanmedian(sg))
    r2k, z2k, zrk = kappa_lum(S)
    Xg = Xv.copy()
    gate = ~(zrk >= Z_GATE)
    Xg[gate, 2] = np.nan  # no coarse-band detection: the ratio is undefined, the model's median stands in
    Xk = Xv.copy()
    Xk[:, 2], Xk[:, 3] = r2k, z2k
    iso, y, grp, ordg = S['iso'], S['y_a'], S['grp'], S['ord']
    fr = iso >= 1600
    models = {
        'M5 all five': (Xv, [0, 1, 2, 3, 4]),
        'M5k KAPPA lum': (Xk, [0, 1, 2, 3, 4]),
        'M5 gate (r2post missing when z_REF/KAPPA < 5)': (Xg, [0, 1, 2, 3, 4]),
        'no lum_r2post': (Xv, [0, 1, 3, 4]),
        'edges only (fa_p, fa_tile75, x_E)': (Xv, [0, 1, 4]),
        'lum pair only': (Xv, [2, 3]),
    }
    none = lambda m: np.zeros((m, 0))
    oof, full = {}, {}
    for nm, (XX, cols) in models.items():
        o = np.full(len(y), np.nan)
        for g in np.unique(grp):
            te = grp == g
            f = T4.fit_fus(XX[:, cols], none(len(y)), sn, iso, y, fr & ~te)
            o[te] = f.logit(XX[te][:, cols], sn[te])
        oof[nm] = o
        full[nm] = (T4.fit_fus(XX[:, cols], none(len(y)), sn, iso, y, fr), cols)
    RS = L.resamples(grp, 1000)
    ysh = y.astype(int)
    lines = []
    say = lambda s='': (print(s, flush=True), lines.append(s))
    say('# Under-rating check on the 854 set (835 rows, HUMAN grades), LOBO, runtime RAW Box shrink inputs')
    say()
    ref = 'M5 all five'
    for band, bm in [
        ('pooled', np.ones(len(y), bool)),
        ('ISO 1600-5000', (iso >= 1600) & (iso < 6400)),
        ('ISO >= 6400', iso >= 6400),
    ]:
        say(f'## {band} (n {int(bm.sum())}, sharp {int(ysh[bm].sum())})')
        say('| model | AUC | d AUC vs M5 [95 %] | pair acc | d pair vs M5 [95 %] |')
        say('|---|---|---|---|---|')
        base = np.where(bm)[0]
        for nm in models:
            a = L.auc(oof[nm][base], ysh[base])
            pa = pair_acc(oof[nm], ordg, grp, base)
            da, dp = [], []
            for idx in RS:
                ii = idx[bm[idx]]
                da.append(L.auc(oof[nm][ii], ysh[ii]) - L.auc(oof[ref][ii], ysh[ii]))
                dp.append(pair_acc(oof[nm], ordg, grp, ii) - pair_acc(oof[ref], ordg, grp, ii))
            a0 = L.auc(oof[ref][base], ysh[base])
            p0 = pair_acc(oof[ref], ordg, grp, base)
            q = lambda v: np.nanpercentile(v, [2.5, 97.5])
            say(
                f'| {nm} | {a:.3f} | {a - a0:+.3f} [{q(da)[0]:+.3f}, {q(da)[1]:+.3f}] | {pa:.3f} | {pa - p0:+.3f} [{q(dp)[0]:+.3f}, {q(dp)[1]:+.3f}] |'
            )
        say()
    say(f'Gate rows on the 835 set: {int(gate.sum())} (sharp {int(ysh[gate].sum())})')
    say()
    # univariate inputs on the 835 set, by grade
    say('## Inputs by grade (835 rows, medians)')
    names = ['fa_p', 'fa_tile75', 'lum_r2post', 'lum_z2_log10', 'x_E']
    for j, nm in enumerate(names):
        s = ' '.join(
            f'{g} {np.nanmedian(Xv[S["grade"] == g, j]):+.3f}' for g in ('sharp', 'slight', 'soft', 'verysoft')
        )
        say(
            f'- {nm}: {s}; univariate AUC sharp vs rest {L.auc(np.where(np.isfinite(Xv[:, j]), Xv[:, j], np.nanmedian(Xv[:, j])), ysh):.3f}'
        )
    say()
    # the burst
    B = json.load(open(bjson))
    say('## Burst R52_0012..0024 (HUMAN ordinal labels), all-row fit of each model applied to the runtime inputs')
    say('| model | p per frame 12..24 | pair order | soft-vs-rest AUC | frames >= 0.45 among 15-24 |')
    say('|---|---|---|---|---|')
    keys = sorted(int(k) for k in B)
    for nm, (f, cols) in full.items():
        Xb = np.array(
            [[B[str(k)].get(c) if B[str(k)].get(c) is not None else np.nan for c in names] for k in keys], float
        )
        if nm == 'M5k KAPPA lum':
            Xb[:, 2] = [B[str(k)].get('lum_kappa', np.nan) for k in keys]
            Xb[:, 3] = [
                math.log10(max(B[str(k)]['zb2'] / KAPPA, 0.3)) + math.log10(KAPPA) if B[str(k)].get('zb2') else np.nan
                for k in keys
            ]
        if nm.startswith('M5 gate'):
            zr = np.array([B[str(k)]['zref'] / KAPPA if B[str(k)].get('zref') is not None else np.nan for k in keys])
            Xb[~(zr >= Z_GATE), 2] = np.nan
        snb = np.array([B[str(k)]['rb_sn'] for k in keys], float)
        p = 1 / (1 + np.exp(-f.logit(Xb[:, cols], snb)))
        lab = np.array([LAB[k] for k in keys])
        tot = good = 0
        for i in range(len(keys)):
            for j in range(len(keys)):
                if lab[i] > lab[j]:
                    tot += 1
                    good += 1 if p[i] > p[j] else 0.5 if p[i] == p[j] else 0
        auc = np.mean(
            [1 if p[b] > p[a] else 0 for a in range(len(keys)) if lab[a] == 0 for b in range(len(keys)) if lab[b] > 0]
        )
        hi = sum(1 for k, pp in zip(keys, p) if k >= 15 and pp >= 0.45)
        say(f'| {nm} | {" ".join(f"{pp:.2f}" for pp in p)} | {good / tot:.3f} | {auc:.3f} | {hi} of 10 |')
    open(os.path.join(out, 'results.md'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
