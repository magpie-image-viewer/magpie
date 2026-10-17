# THROWAWAY spike (under-rating of outline-dominated subjects, 2026-10-17). Not runtime.
"""Evaluates the candidates of the under-rating spike (V0 frozen reference, C1a, C1i, C2, C2b, C3, C3i) on the 854 set
(HUMAN grades, 835 usable rows), the burst R52_0012..0024 (the user's ordinal labels) and the Pair Rating picks (HUMAN).
All fits: the merged Fusion form (T4.fit_fus: ridge logistic, lambda 5, ISO >= 1600 fit rows, Ln interactions), leave one
burst out on the set; the burst and the picks are scored with the fit of all set rows. Bootstrap: bursts 1000 draws (set),
stacks 2000 draws (picks), seed L.SEED, paired differences against V0 on the same rows.
Run: python data.py, then python evaluate.py (writes OUT/results.md)"""

import os
import pickle
import sys
import time

import ulib as U

env = U.env
sys.path.insert(0, os.path.join(env.R, 'calib'))
sys.path.insert(0, os.path.join(env.REPO, 'analysis-scripts', 'hiiso_rank'))
import numpy as np  # noqa: E402

import picks_util as PU  # noqa: E402
import t4_fusion as T4  # noqa: E402
import v3lib as L  # noqa: E402
from field import merged  # noqa: E402

LAB = {
    12: 0,
    13: 0,
    14: 0,
    15: 1,
    16: 3,
    17: 2,
    18: 1,
    19: 1,
    20: 1,
    21: 1,
    22: 1,
    23: 1,
    24: 1,
}  # the user's ordinal labels
MODELS = ['V0', 'C1a', 'C1i', 'C2', 'C2b', 'C3', 'C3i']
LOWB = (
    1,
    2,
)  # C2b: the slope from bins 1 and 2 (bin 0 holds the window's DC leakage) - an extra variant, not in the brief
COLS = ['fa_p', 'fa_tile75', 'lum_r2post', 'lum_z2_log10', 'x_E']
lines = []


def say(s=''):
    print(s, flush=True)
    lines.append(s)


def c2_feature(sums, a, n_eff, pitch, low, prior):
    """C2 posterior per frame (NaN when the frame has no chain slope) and beta"""
    out, beta = np.full(len(sums), np.nan), np.full(len(sums), np.nan)
    raw = []
    for i, s in enumerate(sums):
        if not np.isfinite(a[i]):
            raw.append(None)
            continue
        o = U.c2_raw(s, a[i], n_eff[i], pitch[i], low)
        raw.append(o)
        beta[i] = o['beta']
    if prior is None:  # the prior of the set: median and sd of the defined r2c
        r = np.array([o['r2c'] for o in raw if o is not None and np.isfinite(o['r2c'])])
        prior = (float(np.median(r)), float(np.std(r)) ** 2)
    for i, o in enumerate(raw):
        if o is not None:
            out[i] = U.c2_post(o, *prior)
    return out, beta, prior


def design(X5, esn, c2, c2b, name):
    """the Xz columns of a model (always fa_p-slot, fa_tile75, lum_r2post-slot, lum_z2_log10, x_E, plus extras)"""
    X = X5.copy()
    if name in ('C1a', 'C1i', 'C3', 'C3i'):
        X[:, 0] = esn
    if name in ('C2', 'C3', 'C3i'):
        X[:, 2] = c2
    if name == 'C2b':
        X[:, 2] = c2b
    if name in ('C1i', 'C3i'):
        X = np.hstack([X, (esn * X5[:, 1])[:, None]])  # es_n50 x fa_tile75
    return X


def pair_acc(score, ordg, grp, idx):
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
    d = pickle.load(open(os.path.join(U.OUT, 'data.pkl'), 'rb'))
    S = d['set']
    n = len(S['y'])
    iso, y, grp, ordg = S['iso'], S['y'].astype(int), S['grp'], S['ord']
    sn = np.where(np.isfinite(S['sn']), S['sn'], np.nanmedian(S['sn']))
    fr = iso >= 1600
    # ---- C2 features (set first: the prior is the set's)
    c2s, beta, prior = c2_feature(S['sums'], S['a'], S['n_eff'], S['pitch'], U.LOW, None)
    c2bs, betab, priorb = c2_feature(S['sums'], S['a'], S['n_eff'], S['pitch'], LOWB, None)
    say('# Under-rating spike: candidates against V0 (main), merged Fusion form, lambda 5, ISO >= 1600 fit rows, LOBO')
    say()
    say(f'Set rows {n} (HUMAN grades, sharp {int(y.sum())}), bursts {len(np.unique(grp))}.')
    say(
        f'C2 prior (set median, variance of r2c): mean {prior[0]:+.3f}, var {prior[1]:.3f}; C2b: {priorb[0]:+.3f}, {priorb[1]:.3f}.'
    )
    say(
        f'beta (bins 0,1) quantiles 5/25/50/75/95: {np.nanpercentile(beta, [5, 25, 50, 75, 95]).round(2)}; clipped at {U.BETA_CLIP}.'
    )
    say(f'beta (bins 1,2, C2b) quantiles: {np.nanpercentile(betab, [5, 25, 50, 75, 95]).round(2)}.')
    # ---- timing of the C2 feature (bins exist in the runtime)
    t0 = time.perf_counter()
    reps = 0
    for i in range(0, n, 3):
        if np.isfinite(S['a'][i]):
            U.c2_raw(S['sums'][i], S['a'][i], S['n_eff'][i], S['pitch'][i])
            reps += 1
    dt = (time.perf_counter() - t0) / reps
    say(
        f'C2 feature time (c2_raw incl. diffraction.band_mean_sq, from the bins): {dt * 1e3:.3f} ms per frame over {reps} frames.'
    )
    say()
    # ---- LOBO on the set
    Xs = {m: design(S['X5'], S['esn'], c2s, c2bs, m) for m in MODELS}
    oof, full = {}, {}
    for m in MODELS:
        o = np.full(n, np.nan)
        for g in np.unique(grp):
            te = grp == g
            f = T4.fit_fus(Xs[m], np.zeros((n, 0)), sn, iso, y, fr & ~te)
            o[te] = f.logit(Xs[m][te], sn[te])
        oof[m] = o
        full[m] = T4.fit_fus(Xs[m], np.zeros((n, 0)), sn, iso, y, fr)
    RS = L.resamples(grp, 1000)
    q = lambda v: np.nanpercentile(v, [2.5, 97.5]) if len(v) else np.array([np.nan, np.nan])  # noqa: E731
    bands = [
        ('pooled', np.ones(n, bool)),
        ('ISO < 1600', iso < 1600),
        ('ISO 1600-5000', (iso >= 1600) & (iso < 6400)),
        ('ISO >= 6400', iso >= 6400),
        ('beta >= 3 (bins 0,1)', np.nan_to_num(beta, nan=0) >= 3),
    ]
    stat = {}
    for band, bm in bands:
        say(f'## {band} (rows {int(bm.sum())}, sharp {int(y[bm].sum())}, bursts {len(np.unique(grp[bm]))})')
        say('| model | AUC sharp vs rest [95 %] | d AUC vs V0 [95 %] | pair acc (ordinal) | d pair acc vs V0 [95 %] |')
        say('|---|---|---|---|---|')
        base = np.where(bm)[0]
        if len(np.unique(y[base])) < 2:
            say('AUC undefined: one class only (all rows graded sharp).')
            say()
            continue
        a0 = L.auc(oof['V0'][base], y[base])
        p0 = pair_acc(oof['V0'], ordg, grp, base)
        for m in MODELS:
            a = L.auc(oof[m][base], y[base])
            pa = pair_acc(oof[m], ordg, grp, base)
            ba, da, dp = [], [], []
            for idx in RS:
                ii = idx[bm[idx]]
                if len(np.unique(y[ii])) < 2:
                    continue
                aa = L.auc(oof[m][ii], y[ii])
                ba.append(aa)
                da.append(aa - L.auc(oof['V0'][ii], y[ii]))
                dp.append(pair_acc(oof[m], ordg, grp, ii) - pair_acc(oof['V0'], ordg, grp, ii))
            stat[(band, m)] = (a - a0, q(da), pa - p0, q(dp))
            say(
                f'| {m} | {a:.3f} [{q(ba)[0]:.3f}, {q(ba)[1]:.3f}] | {a - a0:+.3f} [{q(da)[0]:+.3f}, {q(da)[1]:+.3f}] | {pa:.3f} | {pa - p0:+.3f} [{q(dp)[0]:+.3f}, {q(dp)[1]:+.3f}] |'
            )
        say()
    # ---- coefficients
    say('## Coefficients of the all-row fits (standardised inputs; w base, wl Ln interaction, w_noise, bias)')
    for m in MODELS:
        f = full[m]
        k = f.k
        nm = list(COLS) + (['es_n50*fa_tile75'] if m in ('C1i', 'C3i') else [])
        lab = list(nm)
        if m in ('C1a', 'C1i', 'C3', 'C3i'):
            lab[0] = 'es_n50'
        if m in ('C2', 'C3', 'C3i'):
            lab[2] = 'C2(r2c)'
        if m == 'C2b':
            lab[2] = 'C2b(r2c)'
        say(
            f'- {m}: bias {f.w[0]:+.3f}, w_noise {f.w[-1]:+.3f}; '
            + '; '.join(f'{lab[j]} w {f.w[1 + j]:+.3f} wl {f.w[1 + k + j]:+.3f}' for j in range(k))
        )
    say()
    # ---- burst
    keys = [k for k in sorted(d['burst']) if int(k[-4:]) in LAB]
    kn = np.array([int(k[-4:]) for k in keys])
    lab = np.array([LAB[v] for v in kn])
    B = [d['burst'][k] for k in keys]
    bs = [b['s'] for b in B]
    ba = np.array([b['a'] for b in B])
    bne = np.array([b['n_eff'] for b in B])
    bpi = np.array([b['pitch'] for b in B])
    c2bu, betab_u, _ = c2_feature(bs, ba, bne, bpi, U.LOW, prior)
    c2bb, betab_b, _ = c2_feature(bs, ba, bne, bpi, LOWB, priorb)
    XB5 = np.array([b['X5'] for b in B])
    esnb = np.array([b['esn'] for b in B])
    snb = np.array([b['sn'] for b in B], float)
    say(
        '## Burst R52_0012..0024 (HUMAN ordinal labels 12-14 soft 0, 15 and 18-24 mid 1, 17 = 2, 16 = 3), all-row fit applied; LEVELS 0.82 / 0.45'
    )
    say(f'beta (bins 0,1) per frame {" ".join(f"{int(v)}:{b:.2f}" for v, b in zip(kn, betab_u))}')
    say(f'beta (bins 1,2) per frame {" ".join(f"{int(v)}:{b:.2f}" for v, b in zip(kn, betab_b))}')
    say(
        f'C2 posterior per frame {" ".join(f"{int(v)}:{b:+.2f}" for v, b in zip(kn, c2bu))}; V0 lum_r2post {" ".join(f"{int(v)}:{b:+.2f}" for v, b in zip(kn, XB5[:, 2]))}'
    )
    say()
    say(
        '| model | p 12..24 | levels 12..24 (S sharp, L likely, u unsure) | pair order (47 pairs) | soft-vs-rest AUC | 16 and 17 above 15 and 18-24 | frames >= 0.45 among 15-24 |'
    )
    say('|---|---|---|---|---|---|---|')
    pb = {}
    for m in MODELS + [
        'V0e'
    ]:  # V0e: V0 with the lum pair of frame 12 missing, as in eagle's runtime json (here the chain slope defines it)
        XB = design(XB5, esnb, c2bu, c2bb, 'V0' if m == 'V0e' else m)
        if m == 'V0e':
            XB[kn == 12, 2:4] = np.nan
        p = 1 / (1 + np.exp(-full['V0' if m == 'V0e' else m].logit(XB, snb)))
        pb[m] = p
        tot = good = 0
        for i in range(len(p)):
            for j in range(len(p)):
                if lab[i] > lab[j] and kn[i] >= 12:
                    tot += 1
                    good += 1 if p[i] > p[j] else 0.5 if p[i] == p[j] else 0
        soft = lab == 0
        auc = np.mean(
            [
                1.0 if p[b] > p[a] else 0.5 if p[b] == p[a] else 0.0
                for a in np.where(soft)[0]
                for b in np.where(~soft)[0]
            ]
        )
        lv = ''.join({'sharp': 'S', 'likely': 'L', 'unsure': 'u'}[merged.level(v)] for v in p)
        mid = np.isin(kn, [15] + list(range(18, 25)))
        top = min(p[kn == 16][0], p[kn == 17][0]) > p[mid].max()
        say(
            f'| {m} | {" ".join(f"{v:.2f}" for v in p)} | {lv} | {good / tot:.3f} ({int(tot)}) | {auc:.3f} | {"yes" if top else "no"} | {int((p[kn >= 15] >= 0.45).sum())} of {int((kn >= 15).sum())} |'
        )
    say(f'(frames in order {" ".join(str(int(v)) for v in kn)}; the table counts pairs among the frames present)')
    say()
    # ---- picks
    P = d['picks']
    pk = list(P)
    ps = [P[k]['s'] for k in pk]
    pa_ = np.array([P[k]['a'] for k in pk])
    pne = np.array([P[k]['n_eff'] for k in pk])
    ppi = np.array([P[k]['pitch'] for k in pk])
    c2p, _, _ = c2_feature(ps, pa_, pne, ppi, U.LOW, prior)
    c2pb, _, _ = c2_feature(ps, pa_, pne, ppi, LOWB, priorb)
    XP5 = np.array([P[k]['X5'] for k in pk])
    esnp = np.array([P[k]['esn'] for k in pk])
    snp = np.array([P[k]['sn'] if P[k]['sn'] is not None else np.nanmedian(S['sn']) for k in pk], float)
    pp = {}
    for m in MODELS:
        XP = design(XP5, esnp, c2p, c2pb, m)
        pp[m] = dict(zip(pk, full[m].logit(XP, snp)))
    prs = [x for x in PU.pick_rows(os.path.join(env.SCR, 'picks.csv')) if x['a'] < PU.SERIES_N and x['b'] < PU.SERIES_N]
    dec = [
        ((x['series'], x['a']), (x['series'], x['b']), x['pick'], x['series'])
        for x in prs
        if x['pick'] in ('a', 'b') and (x['series'], x['a']) in P and (x['series'], x['b']) in P
    ]
    win = [x[0] if x[2] == 'a' else x[1] for x in dec]
    los = [x[1] if x[2] == 'a' else x[0] for x in dec]
    ser = np.array([x[3] for x in dec])
    us, inv = np.unique(ser, return_inverse=True)
    gi = [np.where(inv == i)[0] for i in range(len(us))]
    rng = np.random.default_rng(L.SEED)
    draws = [np.concatenate([gi[j] for j in rng.integers(0, len(gi), len(gi))]) for _ in range(2000)]
    acc = {
        m: np.array([1.0 if pp[m][w] > pp[m][l] else 0.5 if pp[m][w] == pp[m][l] else 0.0 for w, l in zip(win, los)])
        for m in MODELS
    }
    say(
        f'## Pair Rating picks (HUMAN picks): {len(dec)} decided pairs, {len(us)} stacks, frames {len(pk)}; all-row fit applied; stack bootstrap 2000, seed {L.SEED}'
    )
    say('| model | accuracy [95 %] | d vs V0 [95 %] |')
    say('|---|---|---|')
    for m in MODELS:
        b = np.array([acc[m][ix].mean() for ix in draws])
        db = np.array([acc[m][ix].mean() - acc['V0'][ix].mean() for ix in draws])
        stat[('picks', m)] = (acc[m].mean() - acc['V0'].mean(), q(db))
        say(
            f'| {m} | {acc[m].mean():.3f} [{q(b)[0]:.3f}, {q(b)[1]:.3f}] | {acc[m].mean() - acc["V0"].mean():+.4f} [{q(db)[0]:+.4f}, {q(db)[1]:+.4f}] |'
        )
    say()
    say('## Kill rules (raw readings)')
    for m in MODELS[1:]:
        d_p, ci_p, _, _ = stat[('pooled', m)]
        _, _, d_hi, ci_hi = stat[('ISO >= 6400', m)]
        d_pk, ci_pk = stat[('picks', m)]
        say(
            f'- {m}: pooled dAUC {d_p:+.3f} (CI upper {ci_p[1]:+.3f}, rule: upper < 0 kills: {"KILL" if ci_p[1] < 0 else "ok"}); '
            f'ISO >= 6400 pair-acc diff {d_hi:+.3f} (rule: point < -0.01: {"KILL" if d_hi < -0.01 else "ok"}); '
            f'picks diff {d_pk:+.4f} (CI upper {ci_pk[1]:+.4f}: {"KILL" if ci_pk[1] < 0 else "ok"})'
        )
    open(os.path.join(U.OUT, 'results.md'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
