# THROWAWAY spike (Content Map, 2026-10-17). Not runtime.
"""The 835-frame study set (user HUMAN grades): paired AUC (sharp vs rest) of V0, V1T, V1, V1B on the same rows.

Scores: the merged8 form (T4.Fus, 4 inputs fa_p, fa_tile75, lum_r2post, lum_z2_log10 + fa_sn interaction) fitted LOBO on the
ISO >= 1600 rows with the V0 inputs. 'frozen' = the V0 fit scores the held-out burst's variant inputs (the coefficients are
unchanged, as the brief says); 'refit' = each variant is refitted on its own inputs (secondary, needed for the B variants).
Frames without a chain slope are scored by J5 as in the runtime (common.with_j5), the same under every variant.
V2 = V1 values with the coverage rule: notarget frames are left out of the V2 AUC (V0 / V1 shown on the same rows).
Bootstrap: bursts of the set resampled 1000 times (L.resamples, seed L.SEED). Usage: analyse_set.py -> results_set.md
"""

import os
import pickle

import env
import numpy as np

import cmap
import common as C
import dlib as DL
import t4_fusion as T4
import v3lib as L
import variants as V
from field import framenoise

NB = 1000
OUT = os.path.join(env.SCR, 'results_set.md')
_lines = []


def say(s=''):
    print(s, flush=True)
    _lines.append(s)


def chain_a(S):
    """the folder-chain slope a of every row of S (common.load_set does the same inside; it does not keep it)"""
    D = S['D']
    fr = {
        o['path']: o for o in pickle.load(open(os.path.join(C.NOISE_OUT, 'refit_frames.pkl'), 'rb')) if 'err' not in o
    }
    recs = []
    for i, p in enumerate(D['path']):
        f = fr[p]
        recs.append(dict(dict(f['noise']), iso=float(D['iso'][i]), model=f['model'], shutter=f['shutter']))
        recs[-1].setdefault('contam', 1.0)
    a_used = np.full(len(recs), np.nan)
    folders = np.array([os.path.dirname(p) for p in D['path']])
    for fo in np.unique(folders):
        ix = np.where(folders == fo)[0]
        a_u, _ = framenoise.resolve([recs[i] for i in ix])
        a_used[ix] = a_u
    return a_used


def main():
    S = C.load_set()
    D = S['D']
    n = S['n']
    a_used = chain_a(S)
    res = {r['key']: r for r in pickle.load(open(os.path.join(env.SCR, 'extract_set.pkl'), 'rb'))}
    shift = np.asarray(D['delta_r2'], float)
    names = ('V1T', 'V1', 'V1B')
    X = {'V0': S['Xn'].copy()}
    for k in names:
        X[k] = S['Xn'].copy()
    cov = []
    for i, p in enumerate(S['path']):
        v = V.lum_variants(res[p].get('ex'), a_used[i], shift[i] if np.isfinite(shift[i]) else 0.0)
        for k in names:
            X[k][i, 2], X[k][i, 3] = v[k]['lum_r2post'], v[k]['lum_z2_log10']
        cov.append(v['cov'])
    share = np.array([c['share'] for c in cov])
    area = np.array([c['area'] for c in cov])
    nota = np.array([c['notarget'] for c in cov]) & np.isfinite(a_used)
    y = S['y_a']
    ysh = (S['grade'] == 'sharp').astype(int)
    iso, sn, grp = S['iso'], S['sn'], S['grp']
    say('# Content Map spike: the 835-frame study set (user HUMAN grades)')
    say()
    say(
        f'Rows {n}, bursts {len(np.unique(grp))}; frames with a chain slope {int(np.isfinite(a_used).sum())} '
        f'(the rest J5, identical under every variant). y_a == sharp grade: mismatches {int((y != ysh).sum())}. '
        f'Bootstrap {NB} burst resamples, seed {L.SEED}. Fusion: merged8 form, LOBO, frozen V0 coefficients.'
    )
    say()
    ok = np.isfinite(a_used)
    say('## Content share of the boxes (V1 map, the chain slope)')
    for t in (0.15, 0.30, 0.5):
        say(f'- share < {t}: {int((ok & (share < t)).sum())} frames of {int(ok.sum())}')
    say(f'- share median {np.nanmedian(share):.3f}, 10th percentile {np.nanpercentile(share, 10):.3f}')
    say(f'- content area < {cmap.A_MIN} map tiles: {int((ok & (area < cmap.A_MIN)).sum())}')
    say(
        f'- box sizes (map tiles ny x nx), median ntiles {np.median([c["ntiles"] for c in cov]):.0f} RAW tiles; frames with no RAW tile: {int(sum(c["ntiles"] == 0 for c in cov))}'
    )
    say(f'- frames with no tile kept (V1 reading missing): {int(sum(c["nkept"] == 0 for c in cov if c["ntiles"]))}')
    say()
    say('## notarget under V2 (share < %.2f or area < %d), by grade' % (cmap.S_MIN, cmap.A_MIN))
    say(f'- notarget frames: {int(nota.sum())} of {n}')
    for g in ('sharp', 'slight', 'soft', 'verysoft'):
        say(f'- {g}: {int((nota & (S["grade"] == g)).sum())} of {int((S["grade"] == g).sum())}')
    say()
    # LOBO scores
    fitrows = iso >= 1600
    none = np.zeros((n, 0))
    sc = {k: np.full(n, np.nan) for k in ('V0',) + names}
    rf = {k: np.full(n, np.nan) for k in ('V0',) + names}
    for g in np.unique(grp):
        te = grp == g
        tr = fitrows & ~te
        f0 = T4.fit_fus(X['V0'], none, sn, iso, y, tr)
        for k in sc:
            sc[k][te] = f0.logit(X[k][te], sn[te])
        for k in rf:
            fk = T4.fit_fus(X[k], none, sn, iso, y, tr)
            rf[k][te] = fk.logit(X[k][te], sn[te])
    P = {}
    for tag, src in (('frozen', sc), ('refit', rf)):
        for k in src:
            pp = DL.sigmoid(src[k])
            pp[S['nr']] = S['j5'][S['nr']]
            P[(tag, k)] = pp
    RS = L.resamples(grp, NB)
    subsets = [('pooled', np.ones(n, bool))]
    for nm, f in L.BANDS:
        subsets.append((nm, f(iso)))
    subsets.append(('share < 0.30 (V1 map)', ok & (share < 0.30)))
    subsets.append(('coverage-passing (not notarget)', ~nota))
    subsets.append(('notarget only', nota))

    def auc_boot(vs, mask, tag):
        base = np.where(mask)[0]
        obs = {k: L.auc(P[(tag, k)][base], ysh[base]) for k in vs}
        bs = {k: [] for k in vs}
        for idx in RS:
            ii = idx[mask[idx]]
            for k in vs:
                bs[k].append(L.auc(P[(tag, k)][ii], ysh[ii]))
        return obs, bs, len(base), int(ysh[base].sum())

    for tag in ('frozen', 'refit'):
        say(f'## AUC sharp vs rest, {tag} coefficients (paired differences against V0, 95 % burst-bootstrap CI)')
        say()
        say('| subset | n (sharp) | V0 | V1T | V1 | V1B | V1T-V0 | V1-V0 | V1B-V0 |')
        say('|---|---|---|---|---|---|---|---|---|')
        vs = ('V0',) + names
        for nm, mask in subsets:
            if mask.sum() < 5:
                say(f'| {nm} | {int(mask.sum())} | n/a |')
                continue
            obs, bs, nn, ns = auc_boot(vs, mask, tag)
            cells = [L.f3(obs[k], *L.pct(bs[k])) for k in vs]
            ds = []
            for k in names:
                d = np.array(bs[k]) - np.array(bs['V0'])
                ds.append(L.f3(obs[k] - obs['V0'], *L.pct(d)))
            say(f'| {nm} | {nn} ({ns}) | ' + ' | '.join(cells + ds) + ' |')
        say()
    # V2 = V1 on the coverage-passing rows; the table row 'coverage-passing' above is V0 / V1 / V1B on exactly those rows
    say(
        'V2 and V2B differ from V1 and V1B only by withholding the notarget frames, so their AUC is the V1 / V1B column of the'
    )
    say(
        "'coverage-passing' row (the notarget frames carry no level and drop out); V0 on the same rows is the V0 column of it."
    )
    say()
    # level counts: sharp-level purity (p >= 0.82 = LEVELS[0]) of V0 vs V1 vs V2
    from field import merged

    say(
        '## Sharp level (p >= %.2f) of the frozen scores: frames, and those graded not sharp (impure)'
        % merged.LEVELS[0]
    )
    for k in ('V0',) + names:
        pp = P[('frozen', k)]
        lv = pp >= merged.LEVELS[0]
        for tagv, mk in (('', np.ones(n, bool)), (' (V2: notarget removed)', ~nota)):
            if k in ('V1', 'V1B') or tagv == '':
                say(
                    f'- {k}{tagv}: {int((lv & mk).sum())} at sharp level, {int((lv & mk & (ysh == 0)).sum())} graded not sharp'
                )
    with open(OUT, 'w') as f:
        f.write('\n'.join(_lines) + '\n')
    pickle.dump(
        dict(path=S['path'], share=share, area=area, nota=nota, a=a_used, grade=S['grade'], iso=iso),
        open(os.path.join(env.SCR, 'set_cov.pkl'), 'wb'),
    )


if __name__ == '__main__':
    main()
