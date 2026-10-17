# THROWAWAY spike (Content Map, round 2, 2026-10-17). Not runtime.
"""Round 2 on the 835-frame study set (user HUMAN grades), same protocol as analyse_set.py (frozen V0 coefficients, LOBO
merged8 Fusion, paired AUC sharp vs rest, 1000 burst resamples, seed L.SEED, J5 for frames without a chain slope).

V3  = V0 inputs, coverage rule only: frames with content share < S_MIN or area < A_MIN are withheld (notarget).
V4  = the RAW Detail pair from ONE Hann window times the smoothed content map (v4.py), V0's coefficients.
V4c = V4 plus the coverage rule.
A frame whose V4 reading is NaN (no content weight at all, or no map grid) keeps its V0 values in the score (counted).
Rows: 'withheld' frames drop out of V3 / V4c; V0 is shown on all rows and on the same rows.
Usage: analyse_r2_set.py -> results_r2_set.md
"""

import os
import pickle

import env
import numpy as np

import analyse_set as AS
import cmap
import common as C
import dlib as DL
import t4_fusion as T4
import v3lib as L
import v4 as W4
import variants as V

NB = 1000
_lines = []


def say(s=''):
    print(s, flush=True)
    _lines.append(s)


def main():
    S = C.load_set()
    D = S['D']
    n = S['n']
    a_used = AS.chain_a(S)
    res = {r['key']: r for r in pickle.load(open(os.path.join(env.SCR, 'extract_setwin.pkl'), 'rb'))}
    shift = np.asarray(D['delta_r2'], float)
    X0 = S['Xn'].copy()
    X4 = S['Xn'].copy()
    cov = []
    nan4 = np.zeros(n, bool)
    wsum = np.full(n, np.nan)
    for i, p in enumerate(S['path']):
        ex = res[p]['ex']
        sh = shift[i] if np.isfinite(shift[i]) else 0.0
        cov.append(V.lum_variants(ex, a_used[i], sh)['cov'])
        o = W4.lum_v4(ex, a_used[i], sh)
        wsum[i] = o['wsum']
        if np.isfinite(a_used[i]):
            if np.isfinite(o['lum_r2post']) and np.isfinite(o['lum_z2_log10']):
                X4[i, 2], X4[i, 3] = o['lum_r2post'], o['lum_z2_log10']
            else:
                nan4[i] = True
    share = np.array([c['share'] for c in cov])
    nota = np.array([c['notarget'] for c in cov]) & np.isfinite(a_used)
    y = S['y_a']
    ysh = (S['grade'] == 'sharp').astype(int)
    iso, sn, grp = S['iso'], S['sn'], S['grp']
    say('# Content Map spike round 2: the 835-frame study set (user HUMAN grades), V3 and V4')
    say()
    say(
        f'Rows {n}, bursts {len(np.unique(grp))}; frames with a chain slope {int(np.isfinite(a_used).sum())}. Bootstrap {NB} burst resamples, seed {L.SEED}. Frozen V0 coefficients.'
    )
    say(
        f'V4 reading NaN (kept V0 values): {int(nan4.sum())} frames. V4 kept Hann energy share: median {np.nanmedian(wsum):.3f}, 10th percentile {np.nanpercentile(wsum, 10):.3f}.'
    )
    say()
    say(f'## Withheld (notarget: share < {cmap.S_MIN} or area < {cmap.A_MIN}) by grade')
    say(f'- withheld {int(nota.sum())} of {n}')
    for g in ('sharp', 'slight', 'soft', 'verysoft'):
        say(f'- {g}: {int((nota & (S["grade"] == g)).sum())} of {int((S["grade"] == g).sum())}')
    none = np.zeros((n, 0))
    sc0 = np.full(n, np.nan)
    sc4 = np.full(n, np.nan)
    fitrows = iso >= 1600
    for g in np.unique(grp):
        te = grp == g
        f0 = T4.fit_fus(X0, none, sn, iso, y, fitrows & ~te)
        sc0[te] = f0.logit(X0[te], sn[te])
        sc4[te] = f0.logit(X4[te], sn[te])
    P = {}
    for k, v in (('V0', sc0), ('V4', sc4)):
        pp = DL.sigmoid(v)
        pp[S['nr']] = S['j5'][S['nr']]
        P[k] = pp
    RS = L.resamples(grp, NB)
    ok = np.isfinite(a_used)
    subsets = (
        [('pooled', np.ones(n, bool))] + [(nm, f(iso)) for nm, f in L.BANDS] + [('share < 0.30', ok & (share < 0.30))]
    )

    def boot(terms, mask_all):
        """terms: list of (score key, row mask). AUC point and bootstrap draws of each term inside mask_all."""
        out = []
        for k, m in terms:
            mm = m & mask_all
            base = np.where(mm)[0]
            obs = L.auc(P[k][base], ysh[base])
            bs = []
            for idx in RS:
                ii = idx[mm[idx]]
                bs.append(L.auc(P[k][ii], ysh[ii]))
            out.append((obs, np.array(bs), len(base), int(ysh[base].sum())))
        return out

    allm = np.ones(n, bool)
    keep = ~nota
    say()
    say('## AUC sharp vs rest (95 % burst-bootstrap CI); differences paired')
    say()
    say(
        '| subset | n (sharp) | V0 all rows | V4 all rows | V4 - V0 | V0 same rows (not withheld) | V3 = V0 same rows; V3 - V0 all rows | V4c (V4 not withheld) | V4c - V0 all rows | V4c - V0 same rows |'
    )
    say('|---|---|---|---|---|---|---|---|---|---|')
    for nm, mask in subsets:
        if mask.sum() < 5:
            say(f'| {nm} | {int(mask.sum())} | n/a |')
            continue
        r = boot([('V0', allm), ('V4', allm), ('V0', keep), ('V4', keep)], mask)
        (a0, b0, nn, ns), (a4, b4, _, _), (a0k, b0k, nk, _), (a4k, b4k, _, _) = r
        if ns in (0, nn):
            say(f'| {nm} | {nn} ({ns}) | AUC undefined |')
            continue
        d = lambda x, y_: L.f3(x[0] - y_[0], *L.pct(x[1] - y_[1]))
        say(
            f'| {nm} | {nn} ({ns}) | {L.f3(a0, *L.pct(b0))} | {L.f3(a4, *L.pct(b4))} | {d(r[1], r[0])} | {L.f3(a0k, *L.pct(b0k))} (n {nk}) | '
            f'{d(r[2], r[0])} | {L.f3(a4k, *L.pct(b4k))} | {d(r[3], r[0])} | {d(r[3], r[2])} |'
        )
    say()
    say(
        'V3 scores equal V0 scores on the rows it keeps, so V3 AUC = "V0 same rows"; the difference to V0 on all rows is the effect of withholding.'
    )
    say()
    lv = lambda k: P[k] >= 0.82
    say('## Sharp level (p >= 0.82)')
    for k in ('V0', 'V4'):
        say(f'- {k}: {int(lv(k).sum())} frames at sharp level, {int((lv(k) & (ysh == 0)).sum())} graded not sharp')
    say(
        f'- V3 / V4c (not withheld): V0 {int((lv("V0") & keep).sum())} ({int((lv("V0") & keep & (ysh == 0)).sum())} not sharp), V4 {int((lv("V4") & keep).sum())} ({int((lv("V4") & keep & (ysh == 0)).sum())} not sharp)'
    )
    with open(os.path.join(env.SCR, 'results_r2_set.md'), 'w') as f:
        f.write('\n'.join(_lines) + '\n')
    pickle.dump(
        dict(P=P, nota=nota, share=share, path=S['path'], grade=S['grade'], a=a_used),
        open(os.path.join(env.SCR, 'r2_set.pkl'), 'wb'),
    )


if __name__ == '__main__':
    main()
