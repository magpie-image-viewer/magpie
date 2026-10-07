# THROWAWAY research code (regime vote spike, 2026-10-07). Not runtime. numpy only.
"""Tables of the regime-vote spike from the saved leave-one-burst-out scores (compute_scores.py): pooled AUC with burst
bootstrap CI and paired differences vs the Fusion refit and v1, per noise regime, the per-regime reader map, within-burst
pairwise accuracy, the three-class agreement, the decision-rule flags and the ISO cross-check. Labels are the user's own
HUMAN grades. Usage: report.py [854|fresh] [resamples]  -> $VOTE_OUT/results_vote[_fresh].md"""

import os
import sys
import time

import numpy as np

import votelib as V
import voting as W
import v3lib as L

LABELS = sys.argv[1] if len(sys.argv) > 1 else '854'
NB = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
FORMS = ('best', 'maj3', 'maj5', 'wvote', 'rglm')
FORM_NAME = {
    'best': 'F1 best reader',
    'maj3': 'F2 majority k3',
    'maj5': 'F2 majority k5',
    'wvote': 'F3 weighted rank vote',
    'rglm': 'X per-regime logistic (extra)',
}
CFGS = ('N1K1', 'N3K1', 'N1K3', 'N3K3', 'N2K3', 'N3aK1', 'N3aK3', 'N3fK1')
CFG_NAME = {
    'N1K1': 'no regime (control)', 'N3K1': 'noise 3 (snr_zone)', 'N1K3': 'content 3', 'N3K3': 'noise 3 x content 3 = 9 (PRIMARY)',
    'N2K3': 'noise 2 x content 3 = 6', 'N3aK1': 'noise 3 by gain a', 'N3aK3': 'noise 3 by gain a x content 3', 'N3fK1': 'noise 3 by fa_sn',
}  # fmt: skip
LINES = []


def say(s=''):
    LINES.append(s)
    print(s, flush=True)


def scoreset(D, S, tg):
    """name -> score array (higher = sharper) for target tg"""
    out = {
        'v1': D['v1_post'],
        'Fusion': S[f'{tg}|fusion|M_v1'],
        'JPEG-only': S[f'{tg}|fusion|JPEGonly'],
        'F4 logistic all readers': S[f'{tg}|glm|all_readers'],
    }
    if LABELS == '854':
        z = np.load(os.path.join(V.RN, 'rank', 'oof_854.npz'))
        out['Fusion7'] = z[f'{tg}_M_v1']
    for c in CFGS:
        for f in FORMS:
            out[f'{c}:{f}'] = S[f'{tg}|{c}|{f}']
    return out


def label(n):
    if ':' not in n:
        return n
    c, f = n.split(':')
    return f'{FORM_NAME[f]} / {c}'


def burst_pairs(score, y, G, ub):
    """per burst (concordant pairs, pairs) of positive vs negative rows of the same burst (ties count half)"""
    conc = np.zeros(len(ub))
    npr = np.zeros(len(ub))
    for i, g in enumerate(ub):
        m = G == g
        p, q = score[m][y[m] == 1], score[m][y[m] == 0]
        if len(p) and len(q):
            conc[i] = (p[:, None] > q[None, :]).sum() + 0.5 * (p[:, None] == q[None, :]).sum()
            npr[i] = len(p) * len(q)
    return conc, npr


def burst_counts(G, nb):
    """nb x bursts matrix of resample counts, the same draws as L.resamples"""
    rng = np.random.default_rng(L.SEED)
    nbur = len(np.unique(G))
    return np.stack([np.bincount(rng.integers(0, nbur, nbur), minlength=nbur) for _ in range(nb)]).astype(float)


def within_burst(SS, y, G, names, pairs):
    ub = np.unique(G)
    Cn = burst_counts(G, NB)
    cp = {n: burst_pairs(SS[n], y, G, ub) for n in names}
    obs, bs = {}, {}
    for n in names:
        c, p = cp[n]
        obs[n] = c.sum() / p.sum()
        den = Cn @ p
        bs[n] = (Cn @ c) / np.where(den > 0, den, np.nan)
    cis = {n: L.pct(bs[n]) for n in names}
    df = {(a, b): (obs[a] - obs[b],) + L.pct(bs[a] - bs[b]) for a, b in pairs}
    both = int((cp[names[0]][1] > 0).sum())
    return obs, cis, df, both, int(cp[names[0]][1].sum())


def fit_cuts(s, c):
    """pair of cuts (soft | mid | sharp) maximising the balanced accuracy of the three classes on (s, c)"""
    T = np.unique(np.percentile(s, np.linspace(2, 98, 49)))
    N = [(c == k).sum() for k in range(3)]
    cnt = [np.searchsorted(np.sort(s[c == k]), T, 'left') for k in range(3)]
    r0 = cnt[0] / N[0]
    r2 = 1.0 - cnt[2] / N[2]
    r1 = (cnt[1][None, :] - cnt[1][:, None]) / N[1]
    ba = (r0[:, None] + r1 + r2[None, :]) / 3.0
    ba = np.where(np.triu(np.ones_like(ba, bool), 1), ba, -1)
    i, j = np.unravel_index(np.argmax(ba), ba.shape)
    return T[i], T[j]


def three_class(s, cls, G):
    """LOBO predicted class (0 soft, 1 mid, 2 sharp) of the score s"""
    pred = np.zeros(len(s), int)
    for g in np.unique(G):
        te = G == g
        c1, c2 = fit_cuts(s[~te], cls[~te])
        pred[te] = np.where(s[te] >= c2, 2, np.where(s[te] >= c1, 1, 0))
    return pred


def boot_stats(correct, cls, RS):
    """bootstrap of agreement and balanced accuracy -> (agr obs, bal obs, agr samples, bal samples)"""

    def f(idx):
        c, k = correct[idx], cls[idx]
        return c.mean(), np.mean([c[k == j].mean() for j in range(3) if (k == j).any()])

    a0, b0 = f(np.arange(len(cls)))
    sm = np.array([f(i) for i in RS])
    return a0, b0, sm[:, 0], sm[:, 1]


def f3(a, lo, hi):
    return L.f3(a, lo, hi)


def sgn(d):
    """+ / - / 0: the paired difference CI clear above / below / around 0"""
    return '+' if d[1] > 0 else '-' if d[2] < 0 else '0'


def main():
    t0 = time.time()
    D = V.load(LABELS)
    fn = 'scores_vote.npz' if LABELS == '854' else f'scores_vote_{LABELS}.npz'
    S = np.load(os.path.join(V.OUT, fn))
    G = D['group']
    n = D['n']
    RS = L.resamples(G, NB)
    allm = np.ones(n, bool)
    say(
        f'# Regime vote: results ({"854 study-table grades" if LABELS == "854" else "FRESH ratings copy 2026-10-07 grades for the same rows"}; HUMAN grades, the user\'s own)'
    )
    say()
    say(
        f'rows {n}, bursts {len(np.unique(G))}; grades: '
        + ', '.join(f'{g} {int((D["grade"] == g).sum())}' for g in V.GRADES)
        + f'; bootstrap {NB} burst resamples, seed {L.SEED}, percentile 95 % CI; ridge lambda {W.LAM}; leave-one-burst-out (regime cuts, reader choice, weights, thresholds, calibrations all fitted on the training bursts only).'
    )
    say()
    res = {}
    SSt = {tg: scoreset(D, S, tg) for tg in 'ab'}
    # ---------- pooled
    for tg, tname in (('a', 'target a: sharp vs rest'), ('b', 'target b: sharp+slight vs soft+verysoft')):
        y = D['y_' + tg]
        SS = SSt[tg]
        names = list(SS)
        pairs = [(x, 'Fusion') for x in names if x != 'Fusion'] + [(x, 'v1') for x in names if x != 'v1']
        obs, cis, df = L.cond_stats(SS, y, allm, RS, names, pairs)
        res[tg] = dict(obs=obs, cis=cis, df=df)
        say(f'## Pooled AUC, {tname} (pos {int(y.sum())}, neg {int((1 - y).sum())})')
        say()
        say(
            'Fusion = shipped-form Fusion refit leave-one-burst-out on these rows (fa_p, fa_tile75, v1 reading, lum_z2_log10, each with a Ln interaction, plus Ln; ridge 5). Fusion7 = the rank spike\'s 7-input refit (JPEG five inputs), listed for reference only (target a 0.903).'
        )
        say()
        say('| score | AUC [95 % CI] | - Fusion [CI] | - v1 [CI] |')
        say('|---|---|---|---|')
        for x in names:
            say(
                f'| {label(x)} | {f3(obs[x], *cis[x])} | '
                + ('(ref)' if x == 'Fusion' else f3(*df[(x, "Fusion")]))
                + ' | '
                + ('(ref)' if x == 'v1' else f3(*df[(x, "v1")]))
                + ' |'
            )
        say()
    # ---------- within burst
    wb = {}
    for tg, tname in (('a', 'target a'), ('b', 'target b')):
        y = D['y_' + tg]
        SS = SSt[tg]
        names = list(SS)
        pairs = [(x, 'Fusion') for x in names if x != 'Fusion'] + [(x, 'v1') for x in names if x != 'v1']
        obs, cis, df, nbur, npr = within_burst(SS, y, G, names, pairs)
        wb[tg] = dict(obs=obs, cis=cis, df=df)
        say(f'## Within-burst pairwise accuracy, {tname}')
        say()
        say(
            f'Share of (positive, negative) row pairs of the same burst ordered right (ties half); {nbur} bursts hold both classes, {npr} pairs; burst bootstrap {NB}.'
        )
        say()
        say('| score | accuracy [95 % CI] | - Fusion [CI] | - v1 [CI] |')
        say('|---|---|---|---|')
        for x in names:
            say(
                f'| {label(x)} | {f3(obs[x], *cis[x])} | '
                + ('(ref)' if x == 'Fusion' else f3(*df[(x, "Fusion")]))
                + ' | '
                + ('(ref)' if x == 'v1' else f3(*df[(x, "v1")]))
                + ' |'
            )
        say()
    # ---------- decision flags
    say(
        '## Decision-rule flags (paired difference vs Fusion refit, target a; + = CI above 0, - = CI below 0, 0 = CI holds 0)'
    )
    say()
    say(
        '| vote form / regime config | AUC a diff | flag | within-burst a diff | flag | AUC b diff | flag | within-burst b diff | flag |'
    )
    say('|---|---|---|---|---|---|---|---|---|')
    for c in CFGS:
        for f in FORMS:
            x = f'{c}:{f}'
            cells = []
            for src in (res['a']['df'], wb['a']['df'], res['b']['df'], wb['b']['df']):
                d = src[(x, 'Fusion')]
                cells += [f3(*d), sgn(d)]
            say(f'| {label(x)} | ' + ' | '.join(cells) + ' |')
    x = 'F4 logistic all readers'
    say(
        '| '
        + x
        + ' | '
        + ' | '.join(
            f3(*src[(x, 'Fusion')]) + ' | ' + sgn(src[(x, 'Fusion')])
            for src in (res['a']['df'], wb['a']['df'], res['b']['df'], wb['b']['df'])
        )
        + ' |'
    )
    say()
    # ---------- per noise regime
    q = np.percentile(D['snr_zone'], [100 / 3, 200 / 3])
    nreg = np.digitize(D['snr_zone'], q)
    nname = [
        f'noise t{k} (snr_zone <{q[0]:.2f})'
        if k == 0
        else f'noise t{k} ({q[k - 1]:.2f}-{q[k]:.2f})'
        if k == 1
        else f'noise t{k} (>={q[1]:.2f})'
        for k in range(3)
    ]
    say(
        f'## Pooled AUC inside each noise regime (descriptive tertiles of snr_zone on all rows: cuts {q[0]:.2f} and {q[1]:.2f}; t0 = noisiest)'
    )
    say()
    for tg in 'ab':
        y = D['y_' + tg]
        SS = SSt[tg]
        keys = ['v1', 'Fusion', 'JPEG-only', 'F4 logistic all readers'] + [
            f'{c}:{f}' for c in ('N1K1', 'N3K1', 'N3K3') for f in FORMS
        ]
        masks = [(nname[k], nreg == k) for k in range(3)]
        say(f'### target {tg}')
        say()
        say(
            'Rows: '
            + '; '.join(
                f'{m} {int(mk.sum())} (pos {int(y[mk].sum())}, neg {int((1 - y[mk]).sum())}, bursts {len(np.unique(G[mk]))})'
                for m, mk in masks
            )
        )
        say()
        pairs = [(x, 'Fusion') for x in keys if x != 'Fusion']
        st = [L.cond_stats(SS, y, mk, RS, keys, pairs) for _, mk in masks]
        say('| score | ' + ' | '.join(f'{m} AUC | - Fusion' for m, _ in masks) + ' |')
        say('|' + '---|' * 7)
        for x in keys:
            cells = []
            for o, ci, d in st:
                cells.append(f3(o[x], *ci[x]))
                cells.append('(ref)' if x == 'Fusion' else f3(*d[(x, 'Fusion')]))
            say(f'| {label(x)} | ' + ' | '.join(cells) + ' |')
        say()
    # ---------- reader map
    yA = D['y_a']
    regd, _ = W.regimes(D, allm, 3, 3)
    cq = {}
    maskl = [('all', allm)] + [(nname[k].split(' (')[0], nreg == k) for k in range(3)]
    cdesc, _ = W.regimes(D, allm, 1, 3)
    cnames = ['flat-heavy', 'sparse edge', 'dense edge']
    maskl += [(cnames[k], cdesc == k) for k in range(3)]
    maskl += [(f'{nname[a].split(" (")[0]} / {cnames[c]}', regd == a * 3 + c) for a in range(3) for c in range(3)]
    say('## Per-regime reader map (target a, AUC [95 % CI]; descriptive cuts on all rows, no fitting involved)')
    say()
    nonedge = 1.0 - D['cls_edge']
    dens = D['e2_ncand'] / D['box_px']
    flat = nonedge > np.percentile(nonedge, 200 / 3)
    say(
        f'Content classes: flat-heavy = non-edge share of the window cells (1 - cls_edge) > {np.percentile(nonedge, 200 / 3):.3f} ({int(flat.sum())} rows); the rest split at the median of the edge-candidate density e2_ncand / box_px = {np.median(dens[~flat]):.4f} into sparse edge and dense edge.'
    )
    say()
    rd = list(V.READERS)
    stm = []
    for m, mk in maskl:
        o, ci, _ = L.cond_stats({r: D[r] for r in rd}, yA, mk, RS, rd, [])
        stm.append((o, ci))
    say('| regime | rows | pos / neg | bursts | best reader | worst reader |')
    say('|---|---|---|---|---|---|')
    for (m, mk), (o, ci) in zip(maskl, stm):
        ok = {r: o[r] for r in rd if np.isfinite(o[r])}
        b = max(ok, key=ok.get)
        w = min(ok, key=ok.get)
        say(
            f'| {m} | {int(mk.sum())} | {int(yA[mk].sum())} / {int((1 - yA[mk]).sum())} | {len(np.unique(G[mk]))} | {b} {ok[b]:.3f} | {w} {ok[w]:.3f} |'
        )
    say()
    for part, idxs in (('all, noise tertiles, content classes', range(0, 7)), ('noise x content cells', range(7, 16))):
        idxs = list(idxs)
        say(f'### reader AUC [CI]: {part}')
        say()
        say('| reader | ' + ' | '.join(maskl[i][0] for i in idxs) + ' |')
        say('|' + '---|' * (1 + len(idxs)))
        for r in rd:
            say(f'| {r} | ' + ' | '.join(f3(stm[i][0][r], *stm[i][1][r]) for i in idxs) + ' |')
        say()
    bests = {
        max(((r, stm[i][0][r]) for r in rd if np.isfinite(stm[i][0][r])), key=lambda t: t[1])[0] for i in range(7, 16)
    }
    say(
        f'Distinct best readers over the 9 cells: {len(bests)} ({", ".join(sorted(bests))}); over the 3 noise tertiles: '
        + ', '.join(
            max(((r, stm[i][0][r]) for r in rd if np.isfinite(stm[i][0][r])), key=lambda t: t[1])[0] for i in (1, 2, 3)
        )
        + '.'
    )
    say()
    ISO = D['iso']
    sp = lambda a, b: float(np.corrcoef(np.argsort(np.argsort(a)), np.argsort(np.argsort(b)))[0, 1])
    say(
        f'Axis check (Spearman, all rows): snr_zone vs ISO {sp(D["snr_zone"], ISO):+.2f}, vs a {sp(D["snr_zone"], D["a"]):+.2f}, vs fa_sn {sp(D["snr_zone"], D["fa_sn"]):+.2f}, vs non-edge share {sp(D["snr_zone"], nonedge):+.2f}, vs edge density {sp(D["snr_zone"], dens):+.2f}; non-edge share vs edge density {sp(nonedge, dens):+.2f}.'
    )
    say()
    # ---------- three class
    cls = np.where(np.isin(D['grade'], ('soft', 'verysoft')), 0, np.where(D['grade'] == 'slight', 1, 2))
    SA, SB = SSt['a'], SSt['b']
    ord_s = {k: SA[k] + SB[k] for k in SA if k != 'v1'}
    ord_s['v1'] = D['v1_post']
    ks = (
        ['v1', 'Fusion', 'JPEG-only', 'F4 logistic all readers']
        + (['Fusion7'] if 'Fusion7' in ord_s else [])
        + [f'{c}:{f}' for c in CFGS[:5] for f in FORMS]
    )
    out = {}
    for k in ks:
        pred = three_class(ord_s[k], cls, G)
        out[k] = boot_stats((pred == cls).astype(float), cls, RS)
    say('## Three-class agreement (soft / mid = slight / sharp), pooled')
    say()
    say(
        f'Class sizes: soft {int((cls == 0).sum())}, mid {int((cls == 1).sum())}, sharp {int((cls == 2).sum())}; chance of "always sharp" {np.mean(cls == 2):.3f}. Two cuts per score fitted leave-one-burst-out on the other bursts (maximum balanced accuracy); fitted forms use the sum of their target a and b scores, v1 the reading.'
    )
    say()
    say('| score | agreement [CI] | - Fusion | - v1 | balanced accuracy [CI] | - Fusion | - v1 |')
    say('|---|---|---|---|---|---|---|')
    ci = lambda v: L.pct(v)
    for k in ks:
        a0, b0, sa, sb = out[k]
        row = [f'| {label(k)} | {f3(a0, *ci(sa))}']
        for ref in ('Fusion', 'v1'):
            row.append('(ref)' if k == ref else f3(a0 - out[ref][0], *ci(sa - out[ref][2])))
        row.append(f3(b0, *ci(sb)))
        for ref in ('Fusion', 'v1'):
            row.append('(ref)' if k == ref else f3(b0 - out[ref][1], *ci(sb - out[ref][3])))
        say(' | '.join(row) + ' |')
    say()
    # ---------- ISO cross-check
    say('## Secondary cross-check: AUC by ISO band (ISO is NOT a regime variable here; bands as the rank spike)')
    say()
    for tg in 'ab':
        y = D['y_' + tg]
        SS = SSt[tg]
        keys = ['v1', 'Fusion', 'F4 logistic all readers'] + [
            f'{c}:{f}' for c in ('N1K1', 'N3K1', 'N3K3') for f in FORMS
        ]
        masks = [(nm, f(ISO)) for nm, f in L.BANDS[1:]]
        st = [L.cond_stats(SS, y, mk, RS, keys, [(x, 'Fusion') for x in keys if x != 'Fusion']) for _, mk in masks]
        say(
            f'### target {tg}: '
            + '; '.join(
                f'{m}: {int(mk.sum())} rows (pos {int(y[mk].sum())}, neg {int((1 - y[mk]).sum())}, bursts {len(np.unique(G[mk]))})'
                for m, mk in masks
            )
            + f'; ISO <1600: {int((ISO < 1600).sum())} rows, all sharp, no AUC'
        )
        say()
        say('| score | ' + ' | '.join(f'{m} AUC | - Fusion' for m, _ in masks) + ' |')
        say('|' + '---|' * 5)
        for x in keys:
            say(
                f'| {label(x)} | '
                + ' | '.join(
                    f3(o[x], *c[x]) + ' | ' + ('(ref)' if x == 'Fusion' else f3(*d[(x, 'Fusion')])) for o, c, d in st
                )
                + ' |'
            )
        say()
    say(f'(report runtime {time.time() - t0:.0f} s)')
    os.makedirs(V.OUT, exist_ok=True)
    open(os.path.join(V.OUT, 'results_vote.md' if LABELS == '854' else f'results_vote_{LABELS}.md'), 'w').write(
        '\n'.join(LINES) + '\n'
    )


if __name__ == '__main__':
    main()
