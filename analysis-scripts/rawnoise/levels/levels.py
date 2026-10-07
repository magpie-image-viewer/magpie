# THROWAWAY research code (level cuts spike, 2026-10-07). Not runtime. numpy only.
"""Level cuts spike: does a level assignment other than the shipped LEVELS put the user's in-between frames in the middle
levels without hurting the ranking? Candidates A (current), B (cuts refitted), C (ordinal logistic), D (two logistics), E
(noise-tertile best reader); see levmodels.py. Everything is leave-one-burst-out; bootstrap over bursts, 2000 resamples, seed
20261006 (v3lib.resamples), percentile 95 % CI, paired differences share the draws.

Labels: the user's own HUMAN grades (verysoft / soft / slight / sharp). Headline label set 'fresh' (the scratch copy of the
ratings file of 2026-10-07), secondary '854' (the study table). Inputs: levdata.py (merged7 inputs, 835 rows).
Output: $LEVELS_OUT/results_levels.md (both sets), $LEVELS_OUT/scores_<set>.npz.
Usage: levels.py"""

import os
import time

import numpy as np

import dlib as DL
import levdata as LD
import levmodels as M
import v3lib as L

NB = int(os.environ.get('LEVELS_NB', '2000'))
NAMES = ['exact4', 'ba4', 'agree3_m1', 'agree3_m2', 'slight_mid', 'mae', 'sh0', 'sh1', 'sh2', 'sh3', 'purity', 'reach']
LV_NAME = ('soft', 'unsure', 'likely', 'sharp')
G_NAME = ('verysoft', 'soft', 'slight', 'sharp')
G3 = np.array([0, 0, 1, 2])  # grade -> 3-class (soft+verysoft, slight, sharp)
M1 = np.array([0, 1, 1, 2])  # level -> 3-class: sharp -> sharp, likely + unsure -> mid
M2 = np.array([0, 1, 2, 2])  # sharp + likely -> sharp, unsure -> mid
LINES = []


def say(s=''):
    LINES.append(s)
    print(s, flush=True)


def stat(lv, gi, w):
    """metric vector (NAMES) of the levels lv against the grades gi with row weights w (zero = not used)"""
    ok = gi >= 0
    conf = np.bincount((lv * 4 + gi)[ok], weights=w[ok], minlength=16).reshape(4, 4)  # [level, grade]
    n = conf.sum()
    col = conf.sum(0)
    pres = col > 0
    ba = (np.diag(conf)[pres] / col[pres]).mean()
    c3 = np.zeros((3, 3))
    c3b = np.zeros((3, 3))
    for l in range(4):
        for g in range(4):
            c3[M1[l], G3[g]] += conf[l, g]
            c3b[M2[l], G3[g]] += conf[l, g]
    lvd = np.abs(np.arange(4)[:, None] - np.arange(4)[None, :])
    return np.concatenate(
        [
            [np.trace(conf) / n, ba, np.trace(c3) / n, np.trace(c3b) / n, (conf[1, 2] + conf[2, 2]) / col[2],
             (conf * lvd).sum() / n],
            conf.sum(1) / n,
            [conf[3, 3] / max(conf[3].sum(), 1e-9), conf[3, 3] / col[3]],
        ]
    )  # fmt: skip


def pairs(gi, grp, lab):
    """within-burst pairs (sharp row, not sharp row), labelled rows only -> index arrays and burst index"""
    ub, inv = np.unique(grp, return_inverse=True)
    pi, pj, pb = [], [], []
    for b in range(len(ub)):
        ix = np.where((inv == b) & lab)[0]
        s, o = ix[gi[ix] == 3], ix[gi[ix] != 3]
        if len(s) and len(o):
            a = np.repeat(s, len(o))
            c = np.tile(o, len(s))
            pi.append(a)
            pj.append(c)
            pb.append(np.full(len(a), b))
    return np.concatenate(pi), np.concatenate(pj), np.concatenate(pb), len(ub), inv


def pair_acc_cols(s, P):
    pi, pj, pb, nb, _ = P
    c = (s[pi] > s[pj]) + 0.5 * (s[pi] == s[pj])
    return np.bincount(pb, c, nb)


def ci(v):
    return np.percentile(v, [2.5, 97.5])


def f3(o, lo, hi):
    return f'{o:.3f} [{lo:.3f}, {hi:.3f}]'


def f3d(o, lo, hi):
    return f'{o:+.3f} [{lo:+.3f}, {hi:+.3f}]'


def run(d, label):
    t0 = time.time()
    g_name = d['grade854'] if label == '854' else d['gradefresh']
    gi = LD.grade_index(g_name)
    lab = gi >= 0
    n = len(gi)
    grp, iso, snr = d['group'], d['iso'], d['snr']
    fitrows = iso >= 1600
    ya = (gi == 3).astype(float)
    yb = (gi >= 2).astype(float)
    say(f'\n# Label set: {label}\n')
    say(f'rows {n}, graded {int(lab.sum())}, bursts {len(np.unique(grp[lab]))}; grades ' + ', '.join(
        f'{G_NAME[k]} {int((gi == k).sum())}' for k in (3, 2, 1, 0)))  # fmt: skip
    la = M.fusion_lobo(d, ya, lab, fitrows)
    lb = M.fusion_lobo(d, yb, lab, fitrows)
    pa = DL.sigmoid(la)
    say(f'LOBO Fusion pooled AUC sharp vs rest {L.auc(pa[lab], ya[lab]):.4f}')
    C = {}
    C['A'] = M.cand_A(la, gi)
    C['B'] = M.cand_B(la, gi, grp, 'ba')
    C['B-mae'] = M.cand_B(la, gi, grp, 'mae')
    C['C-arg'] = M.cand_C(d, gi, lab, fitrows, 'arg')
    C['C-cut'] = M.cand_C(d, gi, lab, fitrows, 'cut')
    C['D'] = M.cand_D(la, lb, gi, grp)
    cols20 = list(range(len(d['readers'])))
    cols4 = [list(d['readers']).index(r) for r in ('fa_p', 'fa_tile75', 'v1_post', 'v1_z')]
    lvE, scE, chE = M.cand_E(d, gi, lab, cols20)
    C['E'] = (lvE, scE)
    C['E4'] = M.cand_E(d, gi, lab, cols4)[:2]
    say(f'candidates fitted in {time.time() - t0:.0f} s')
    np.savez(
        os.path.join(LD.OUT, f'scores_{label}.npz'),
        gi=gi, la=la, lb=lb, **{f'{k}_lv': v[0] for k, v in C.items()}, **{f'{k}_sc': v[1] for k, v in C.items()},
    )  # fmt: skip
    names = list(C)
    lv = {k: np.asarray(C[k][0], int) for k in names}
    sc = {k: C[k][1] for k in names}
    # ---- Step 0 -------------------------------------------------------------------------------------------------
    say('\n## Step 0: the problem on the current levels (A)\n')
    edges = [0, 0.1, 0.4, 0.7, 0.9, 0.97, 1.01]
    say('LOBO merged7 p per grade (counts; p bins): ' + ' | '.join(f'[{edges[i]}, {edges[i + 1]})' for i in range(6)))
    for k in (3, 2, 1, 0):
        h = np.histogram(pa[gi == k], edges)[0]
        say(f'- {G_NAME[k]} (n {int((gi == k).sum())}): ' + ' | '.join(str(x) for x in h))
    w1 = lab.astype(float)
    ca = np.bincount((lv['A'] * 4 + gi)[lab], minlength=16).reshape(4, 4)
    say('\nLevel share of graded frames (A) against grade share:')
    for l in (3, 2, 1, 0):
        say(f'- level {LV_NAME[l]}: {ca[l].sum()} ({ca[l].sum() / ca.sum():.3f}); grade {G_NAME[l]}: {ca[:, l].sum()} ({ca[:, l].sum() / ca.sum():.3f})')  # fmt: skip
    say('\n4 x 4 confusion A (rows = level, columns = user grade):')
    say('level \\ grade | ' + ' | '.join(G_NAME[g] for g in (3, 2, 1, 0)))
    for l in (3, 2, 1, 0):
        say(f'{LV_NAME[l]} | ' + ' | '.join(str(ca[l, g]) for g in (3, 2, 1, 0)))
    say(f'\nslight frames: {ca[:, 2].sum()}; in likely + unsure {ca[1, 2] + ca[2, 2]}; likely {ca[2, 2]}; unsure {ca[1, 2]}; sharp {ca[3, 2]}; soft {ca[0, 2]}')  # fmt: skip
    # ---- bootstrap ------------------------------------------------------------------------------------------------
    RS = L.resamples(grp, NB)
    P = pairs(gi, grp, lab)
    sizes = np.bincount(P[4])
    obs = {k: stat(lv[k], gi, w1) for k in names}
    B = {k: np.zeros((NB, len(NAMES))) for k in names}
    BA_, BP = {k: np.zeros(NB) for k in names}, {k: np.zeros(NB) for k in names}
    ao = {k: L.auc(sc[k][lab], ya[lab]) for k in names}
    pcs = {k: pair_acc_cols(sc[k], P) for k in names}
    pc = np.bincount(P[2], minlength=P[3]).astype(float)
    po = {k: pcs[k].sum() / pc.sum() for k in names}
    for r, idx in enumerate(RS):
        w = np.bincount(idx, minlength=n) * w1
        mult = np.bincount(P[4][idx], minlength=P[3]) / sizes
        il = idx[lab[idx]]
        for k in names:
            B[k][r] = stat(lv[k], gi, w)
            BA_[k][r] = L.auc(sc[k][il], ya[il])
            BP[k][r] = (mult * pcs[k]).sum() / max((mult * pc).sum(), 1e-9)
    say(
        f'\n## Candidates ({NB} burst resamples, seed 20261006; observed [95 % CI]; paired = candidate minus A, same draws)\n'
    )
    say('Levels: A current; B cuts refitted (balanced accuracy); B-mae cuts refitted (mean absolute ordinal error); C-arg ordinal logistic, argmax class; C-cut ordinal logistic, cuts on the latent score; D two logistics; E noise-tertile best reader (20 readers); E4 the same with the four Fusion inputs only.')  # fmt: skip
    lab_of = dict(zip(NAMES, ['exact 4-class', 'balanced accuracy', '3-class agreement (likely+unsure = mid)', '3-class agreement (likely = sharp)', 'slight in likely+unsure', 'mean abs ordinal error']))  # fmt: skip
    for k in names:
        say(f'### {k}')
        for j in range(6):
            o, lo, hi = obs[k][j], *ci(B[k][:, j])
            s = f'- {lab_of[NAMES[j]]}: {f3(o, lo, hi)}'
            if k != 'A':
                d_ = B[k][:, j] - B['A'][:, j]
                s += f'; paired {f3d(obs[k][j] - obs["A"][j], *ci(d_))}'
            say(s)
        say('- level shares soft / unsure / likely / sharp: ' + ' / '.join(f'{obs[k][6 + l]:.3f}' for l in range(4)))
        pu = [f3(obs[k][10 + j], *ci(B[k][:, 10 + j])) for j in (0, 1)]
        say(f'- sharp level: share graded sharp (purity) {pu[0]}; share of graded-sharp frames reaching it {pu[1]}')
        s = f'- guard: AUC sharp vs rest {f3(ao[k], *ci(BA_[k]))}; within-burst pairwise accuracy {f3(po[k], *ci(BP[k]))}'
        if k != 'A':
            s += f'; paired AUC {f3d(ao[k] - ao["A"], *ci(BA_[k] - BA_["A"]))}, paired pairwise {f3d(po[k] - po["A"], *ci(BP[k] - BP["A"]))}'  # fmt: skip
        say(s)
    say(f'\nUser grade shares (graded): ' + ', '.join(f'{G_NAME[k]} {np.mean(gi[lab] == k):.3f}' for k in (3, 2, 1, 0)))
    # confusion of every candidate
    say('\n## 4 x 4 confusion per candidate (rows = level sharp / likely / unsure / soft, columns = grade sharp / slight / soft / verysoft)\n')  # fmt: skip
    for k in names:
        c = np.bincount((lv[k] * 4 + gi)[lab], minlength=16).reshape(4, 4)
        say(
            f'- {k}: '
            + '; '.join(f'{LV_NAME[l]} ' + ' '.join(str(c[l, g]) for g in (3, 2, 1, 0)) for l in (3, 2, 1, 0))
        )
    # ---- splits ---------------------------------------------------------------------------------------------------
    q = np.quantile(snr[lab], [1 / 3, 2 / 3])
    cl = np.digitize(snr, q)
    splits = [(f'zone SNR tertile {t + 1} (1 = noisiest)', cl == 2 - t) for t in range(3)]
    splits += [(lab_, fn(iso)) for lab_, fn in L.BANDS]
    say('\n## Splits (zone SNR tertiles of the graded rows; ISO bands as the final cross-check); exact 4-class / balanced accuracy / 3-class agreement (likely+unsure = mid), observed [CI], paired vs A\n')  # fmt: skip
    for sname, mk in splits:
        mk = mk & lab
        wk = mk.astype(float)
        say(f'### {sname}: rows {int(mk.sum())}, bursts {len(np.unique(grp[mk]))}; grades ' + ', '.join(f'{G_NAME[g]} {int((gi[mk] == g).sum())}' for g in (3, 2, 1, 0)))  # fmt: skip
        if len(np.unique(grp[mk])) < 3 or (gi[mk] != 3).sum() < 5:
            say('- skipped (nearly all sharp)')
            continue
        o = {k: stat(lv[k], gi, wk) for k in names}
        Bk = {k: np.zeros((NB, 3)) for k in names}
        for r, idx in enumerate(RS):
            w = np.bincount(idx, minlength=n) * wk
            if w.sum() == 0:
                continue
            for k in names:
                Bk[k][r] = stat(lv[k], gi, w)[[0, 1, 2]]
        for k in names:
            s = f'- {k}: ' + ' / '.join(f3(o[k][j], *ci(Bk[k][:, j])) for j in range(3))
            if k != 'A':
                s += '; paired ' + ' / '.join(
                    f3d(o[k][j] - o['A'][j], *ci(Bk[k][:, j] - Bk['A'][:, j])) for j in range(3)
                )
            say(s)
    # ---- fitted cuts on all graded rows --------------------------------------------------------------------------
    say('\n## Fitted values on all graded rows (full-data fits; the LOBO scores are what the numbers above use)\n')
    for kind in ('ba', 'mae'):
        c = M.fit_cuts(la, gi, kind)
        say(f'- B ({kind}) cuts on the LOBO Fusion logit: ' + ', '.join(f'logit {x:+.3f} (p {DL.sigmoid(x):.3f})' for x in c[::-1]) + '  [sharp, likely, unsure thresholds]')  # fmt: skip
    t = M.fit_d(la, lb, gi)
    say(f'- D thresholds: sharp if p_a >= {DL.sigmoid(t[0]):.3f}; soft if p_b < {DL.sigmoid(t[2]):.3f}; likely if p_a >= {DL.sigmoid(t[1]):.3f}')  # fmt: skip
    fo = M.OrdFus(d['X'], d['sn'], d['iso'], gi, fitrows & lab)
    p = len(fo.theta) - 3
    c1, e1, e2 = fo.theta[p], np.exp(fo.theta[p + 1]), np.exp(fo.theta[p + 2])
    say(f'- C ordinal cutpoints (latent scale): {c1:.3f}, {c1 + e1:.3f}, {c1 + e1 + e2:.3f}; weights ' + ' '.join(f'{x:+.3f}' for x in fo.theta[:p]))  # fmt: skip
    cc = M.fit_cuts(fo.eta(d['X'][lab], d['sn'][lab]), gi[lab], 'ba')
    say('- C-cut cuts on the in-sample latent score: ' + ', '.join(f'{x:+.3f}' for x in cc[::-1]))
    from collections import Counter

    for t_, nm in enumerate(('tertile 1 (noisiest)', 'tertile 2', 'tertile 3')):
        cnt = Counter(c[t_] for c in chE)
        say(
            f'- E reader chosen in {nm} over the {len(chE)} folds: '
            + ', '.join(f'{r} {v}' for r, v in cnt.most_common(4))
        )
    say(f'\nruntime of this label set: {time.time() - t0:.0f} s')


def main():
    os.makedirs(LD.OUT, exist_ok=True)
    d = LD.load()
    say('# Level cuts spike: numbers, no verdict (throwaway research; labels are the user\'s HUMAN grades)')
    for label in os.environ.get('LEVELS_SETS', 'fresh,854').split(','):
        run(d, label)
    with open(os.path.join(LD.OUT, 'results_levels.md'), 'w') as f:
        f.write('\n'.join(LINES) + '\n')


if __name__ == '__main__':
    main()
