# THROWAWAY spike code (motion into Fusion, 2026-10-11). Not runtime. numpy only. Human labels only (user's own grades + Motion tag).
"""Option B: multiplicative motion penalty p' = p * f(m) on the shipped merged9 p, fitted leave one burst out.
f(m) = exp(-max(0, m_eff - m1) / m0), m_eff = reading * (exp_s / T0)^gamma when the Blur Meter reading is reliable (tiles >= 3, not
saturated -> still used as at least), else 0. Parameters picked on the training bursts by pooled AUC of p' against y (sharp and not
motion-tagged); the held-out burst gets p' with those parameters. Also (a) stacked logistic with blur inputs, as short comparison rows.
Outputs the tables to stdout."""

import itertools, sys
import numpy as np
from mlib import *
from mlib import _midrank

d = load()
d = sub(d, d['ok'])
n = len(d['y'])
y = d['y']
p = d['mg_p']
grp = d['bgroup']
iso = d['iso']
T0 = 1 / 500
rel = np.isfinite(d['blur_px']) & (d['blur_tiles'] >= 3)
M0 = np.where(rel, d['blur_px'], 0.0)
GR = d['grade'].astype(int)
mo = d['motion'] == 1
print(
    'rows with p',
    n,
    ' sharp(non-motion) y=1:',
    int(y.sum()),
    ' motion-tagged',
    int(mo.sum()),
    ' bursts',
    len(np.unique(grp)),
)

M1 = [0, 4, 6, 8, 10, 12, 15, 20, 25]
M0S = [4, 6, 8, 12, 20, 30, 60, 1e9]
GAM = [0.0, 0.25, 0.5]
GRID = list(itertools.product(M1, M0S, GAM))


def pen(prm, m=None, exp_s=None):
    m1, m0, g = prm
    m = M0 if m is None else m
    e = d['exp_s'] if exp_s is None else exp_s
    me = m * (np.maximum(e, 1e-5) / T0) ** g
    return np.exp(-np.maximum(0.0, me - m1) / m0)


P = np.array([p * pen(g) for g in GRID])  # (G, n)
ub = np.unique(grp)
oof = np.zeros(n)
chosen = []
for b in ub:
    te = grp == b
    tr = ~te
    sc = [auc(P[i][tr], y[tr]) for i in range(len(GRID))]
    # tie-break toward the milder penalty: highest AUC, then the largest m0 and gamma 0
    best = max(range(len(GRID)), key=lambda i: (round(sc[i], 5), GRID[i][1], -GRID[i][2], GRID[i][0]))
    oof[te] = P[best][te]
    chosen.append(GRID[best])
full = [auc(P[i], y) for i in range(len(GRID))]
bi = max(range(len(GRID)), key=lambda i: (round(full[i], 5), GRID[i][1], -GRID[i][2], GRID[i][0]))
print('in-sample best (all rows):', GRID[bi], 'AUC %.4f vs base %.4f' % (full[bi], auc(p, y)))
from collections import Counter

print('LOBO chosen parameter sets (m1, m0, gamma), top 6:', Counter(chosen).most_common(6))
print('grid top 8 in-sample:', [(GRID[i], round(full[i], 4)) for i in np.argsort(full)[::-1][:8]])
np.savez(S + '/oof_B.npz', oof=oof, best=np.array(GRID[bi]))


# ---- (a) stacked logistic: logit(p), log blur, la/lc, flags, Ln interaction -------------------------------------------------
def fitlog(X, yy, lam=1.0):
    w = np.zeros(X.shape[1])
    Xa = np.hstack([np.ones((len(X), 1)), X])
    w = np.zeros(Xa.shape[1])
    R = lam * np.eye(Xa.shape[1])
    R[0, 0] = 0
    for _ in range(30):
        z = Xa @ w
        pr = 1 / (1 + np.exp(-np.clip(z, -30, 30)))
        g = Xa.T @ (pr - yy) + R @ w
        H = (Xa * (pr * (1 - pr))[:, None]).T @ Xa + R + 1e-9 * np.eye(len(w))
        w = w - np.linalg.solve(H, g)
    return w


def predlog(w, X):
    return np.hstack([np.ones((len(X), 1)), X]) @ w


lp = np.log(np.clip(p, 1e-4, 1 - 1e-4) / (1 - np.clip(p, 1e-4, 1 - 1e-4)))
lb = np.log(np.maximum(M0, 1.0)) * rel
ratio = np.where(rel, np.log(np.maximum(d['blur_la'], 0.5) / np.maximum(d['blur_lc'], 0.5)), 0.0)
sat = (rel & (d['blur_px'] >= 0.95 * d['blur_max'])).astype(float)
cap = (rel & (d['blur_meas'] > d['blur_cap'] + 1e-6)).astype(float)
Ln = np.clip(np.log2(np.maximum(d['fa_sn'], 1e-3) / 2.658925771713257), -0.4918, 1.274)
Ln = np.nan_to_num(Ln)
XA = np.stack([lp, lb, ratio, sat, cap, lb * Ln, np.log10(np.maximum(d['exp_s'], 1e-5)) * lb], 1)
oofA = np.zeros(n)
for b in ub:
    te = grp == b
    tr = ~te
    w = fitlog(XA[tr], y[tr])
    oofA[te] = predlog(w, XA[te])
wA = fitlog(XA, y)
print(
    '(a) stacked weights all rows [b, logit p, log blur, log la/lc, sat, cap, logblur*Ln, logblur*log10 exp]:',
    wA.round(3).tolist(),
)
pA = 1 / (1 + np.exp(-oofA))
np.savez(S + '/oof_A.npz', pA=pA)

# ---- metrics -------------------------------------------------------------------------------------------------------------------
arms = {'merged9 p (shipped)': p, 'B: p * f(blur) LOBO': oof, '(a) stacked LOBO': pA}


def paired(sa, sb, mask, label):
    g = grp[mask]
    ea = boot(g, lambda w: wauc(sa[mask], y[mask], w))
    eb = boot(g, lambda w: wauc(sb[mask], y[mask], w))
    ed = boot(g, lambda w: wauc(sb[mask], y[mask], w) - wauc(sa[mask], y[mask], w))
    print(
        f'  {label}: n {int(mask.sum())} pos {int(y[mask].sum())} bursts {len(np.unique(g))} | base {fmt(ea)} | new {fmt(eb)} | diff {fmt(ed)}'
    )


print('\n## AUC sharp (non-motion) vs rest; motion-tagged counted as not sharp')
for nm in ['B: p * f(blur) LOBO', '(a) stacked LOBO']:
    print(nm)
    paired(p, arms[nm], np.ones(n, bool), 'pooled')
    for bn, f in BANDS:
        paired(p, arms[nm], f(iso), bn)
    for sn, sel in [
        ('854 table frames (merged9 in-sample)', d['in854'] == 1),
        ('frames outside the 854 table', d['in854'] == 0),
    ]:
        paired(p, arms[nm], sel, sn)
print('\n## motion-tagged subset: AUC of graded-sharp(non-motion) vs motion-tagged only (negatives = motion-tagged)')
sel = (y == 1) | mo
for nm, s in arms.items():
    print(' ', nm, fmt(boot(grp[sel], lambda w: wauc(s[sel], y[sel], w))), 'n', int(sel.sum()), 'motion', int(mo.sum()))
print('  paired B - base', fmt(boot(grp[sel], lambda w: wauc(oof[sel], y[sel], w) - wauc(p[sel], y[sel], w))))
print('  paired (a) - base', fmt(boot(grp[sel], lambda w: wauc(pA[sel], y[sel], w) - wauc(p[sel], y[sel], w))))
for bn, f in BANDS:
    s2 = sel & f(iso)
    print(
        f'  {bn}: n {int(s2.sum())} motion {int((s2 & mo).sum())}: base {auc(p[s2], y[s2]):.3f} B {auc(oof[s2], y[s2]):.3f} (a) {auc(pA[s2], y[s2]):.3f}'
    )

print(
    '\n## levels (cuts 0.78/0.31/0.14) vs the user grades (graded frames; motion-tagged keep their grade, a motion grade sharp counts as slight)'
)
gg = GR.copy()
gg[mo & (gg == 3)] = 2
gm = gg >= 0


def ba(lv):
    return float(np.mean([(lv[gm & (gg == k)] == k).mean() for k in range(4) if (gm & (gg == k)).any()]))


lvb, lvB, lvA = level(p), level(oof), level(pA)
for nm, lv in [('base', lvb), ('B', lvB), ('(a)', lvA)]:
    print(
        f'  {nm}: balanced accuracy {ba(lv):.3f}, sharp-level precision (share y=1) {y[lv == 3].mean():.3f} n {int((lv == 3).sum())}, recall of y=1 {(lv[y == 1] == 3).mean():.3f}; likely+sharp precision {y[lv >= 2].mean():.3f} n {int((lv >= 2).sum())}'
    )
mv = (lvb >= 2) & (lvB < lvb)
print(f'\n## frames moved down from sharp/likely by B: {int(mv.sum())} of {int((lvb >= 2).sum())} sharp/likely frames')
for nm, sel2 in [
    ('motion-tagged', mv & mo),
    ('graded sharp non-motion (cost)', mv & (y == 1)),
    ('graded slight/soft/verysoft non-motion', mv & ~mo & (GR >= 0) & (GR < 3)),
    ('no grade, no motion', mv & ~mo & (GR < 0)),
]:
    print(f'   {nm}: {int(sel2.sum())}')
print(
    f'   precision of the penalty (moved frames that are not y=1): {1 - y[mv].mean():.3f}; moved frames motion-tagged {mo[mv].mean():.3f}'
)
mvs = (lvb == 3) & (lvB < 3)
print(
    f'   from sharp level only: {int(mvs.sum())}; motion {int((mvs & mo).sum())}, graded sharp non-motion {int((mvs & (y == 1)).sum())}, other not-sharp {int((mvs & (y == 0) & ~mo).sum())}'
)
print(
    f'   motion-tagged frames at sharp/likely level before: {int((mo & (lvb >= 2)).sum())} of {int(mo.sum())}; after B: {int((mo & (lvB >= 2)).sum())}'
)
print(
    f'   mean p of motion-tagged before {p[mo].mean():.3f}, after {oof[mo].mean():.3f}; of y=1 frames {p[y == 1].mean():.3f} -> {oof[y == 1].mean():.3f}'
)
for nm, lv in [('(a)', lvA)]:
    mv2 = (lvb >= 2) & (lv < lvb)
    print(
        f'   (a) moved down {int(mv2.sum())}; motion {int((mv2 & mo).sum())}, sharp-graded {int((mv2 & (y == 1)).sum())}'
    )

print('\n## grade order: Spearman of score with ordinal grade (graded frames, motion keeps grade)')


def spear(s, m):
    a = _midrank(s[m])
    b = _midrank(gg[m].astype(float))
    a -= a.mean()
    b -= b.mean()
    return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum()))


for nm, s in arms.items():
    print(' ', nm, 'rho %.3f' % spear(s, gm), ' ISO bands', [round(spear(s, gm & f(iso)), 3) for _, f in BANDS])


# ---- within-burst --------------------------------------------------------------------------------------------------------------
def per_burst(s, ordinal=False):
    ids = np.unique(grp)
    pc = np.zeros(len(ids))
    pt = np.zeros(len(ids))
    t1 = np.full(len(ids), np.nan)
    for k, b in enumerate(ids):
        ix = np.where(grp == b)[0]
        lab = gg[ix].astype(float) if ordinal else y[ix]
        okk = (gg[ix] >= 0) if ordinal else np.ones(len(ix), bool)
        ix2 = ix[okk]
        l2 = lab[okk]
        if len(ix2) < 2:
            continue
        a = s[ix2][:, None] - s[ix2][None, :]
        dl = l2[:, None] - l2[None, :]
        m = dl > 0
        pt[k] = m.sum()
        pc[k] = (a[m] > 0).sum() + 0.5 * (a[m] == 0).sum()
        if not ordinal and 0 < y[ix].sum() < len(ix):
            t1[k] = float(y[ix][np.argmax(s[ix])] == 1)
    return ids, pc, pt, t1


ids = np.unique(grp)
print('\n## within-burst (bursts of the viewer folder; ties count half)')
for ordinal in (False, True):
    res = {nm: per_burst(s, ordinal) for nm, s in arms.items()}
    lab = 'ordinal grade pairs (graded frames)' if ordinal else 'sharp(non-motion) vs not pairs'
    for nm in arms:
        _, pc, pt, t1 = res[nm]
        e = boot(ids, lambda w: (w * pc).sum() / (w * pt).sum())
        print(
            f'  {lab} | {nm}: pair accuracy {fmt(e)} (pairs {int(pt.sum())})'
            + (
                ''
                if ordinal
                else f'; top-1 {fmt(boot(ids, lambda w: np.nansum(w * t1) / (w * ~np.isnan(t1)).sum()))} over {int((~np.isnan(t1)).sum())} bursts'
            )
        )
    b0 = res['merged9 p (shipped)']
    for nm in ['B: p * f(blur) LOBO', '(a) stacked LOBO']:
        r = res[nm]
        print(
            f'   paired {nm} - base pair accuracy:',
            fmt(boot(ids, lambda w: (w * r[1]).sum() / (w * r[2]).sum() - (w * b0[1]).sum() / (w * b0[2]).sum())),
            end='',
        )
        if not ordinal:
            print(
                '; top-1',
                fmt(
                    boot(
                        ids,
                        lambda w: (
                            np.nansum(w * r[3]) / (w * ~np.isnan(r[3])).sum()
                            - np.nansum(w * b0[3]) / (w * ~np.isnan(b0[3])).sum()
                        ),
                    )
                ),
            )
        else:
            print()

# ---- burst 705 before / after ---------------------------------------------------------------------------------------------------
print('\n## burst 705 (full-data best parameters %s; LOBO value for the burst shown too)' % (GRID[bi],))
pf = p * pen(GRID[bi])
sel705 = np.where(d['burst'] == 705)[0]
for i in sel705[np.argsort(d['path'][sel705])]:
    print(
        f"  {str(d['path'][i])[-12:]} grade {GR[i]} motion {int(mo[i])} px {d['blur_px'][i]:.1f} tiles {int(d['blur_tiles'][i])} exp 1/{1 / max(d['exp_s'][i], 1e-9):.0f} p {p[i]:.3f} -> full-fit {pf[i]:.3f} / LOBO {oof[i]:.3f}  level {LEV[level(p[i : i + 1])[0]] if 'LEV' in globals() else ''} -> {LEV[level(pf[i : i + 1])[0]] if 'LEV' in globals() else ''}"
    )
for prm in [
    (6, 60, 0.0),
    (6, 30, 0.0),
    (6, 20, 0.0),
    (10, 20, 0.0),
    (10, 30, 0.0),
    (12, 30, 0.0),
    (10, 12, 0.0),
    (15, 20, 0.0),
]:
    pp = p * pen(prm)
    a = auc(pp, y)
    st = 'AUC %.4f' % a
    mvx = (level(p) >= 2) & (level(pp) < level(p))
    print(
        f'  alt {prm}: {st}; f(17.1)/f(7.2) = {pen(prm, np.array([17.1]), np.array([T0]))[0] / pen(prm, np.array([7.2]), np.array([T0]))[0]:.3f}; moved down {int(mvx.sum())}, motion {int((mvx & mo).sum())}, graded sharp {int((mvx & (y == 1)).sum())}'
    )
