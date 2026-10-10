# THROWAWAY spike code (Smear Ellipse evaluation, 2026-10-11). Steps 2 and 3. Human labels only (the user's grades and Motion tags,
# scratch copy via the motionfuse join); numpy only. Env: MFUSE (motionfuse scratch), SMEAR (this spike's scratch).
"""Step 2: reading quality (AUC of the gated smear length against the Motion tag, paired with the Blur Meter).
Step 3: gated penalty p' = p * exp(-max(0, L_db - m1) / m0) when identified and z_R >= z*, leave one burst out.
Usage: a_quality.py DROP_ENDS(0|1) Z_STAR"""

import itertools, os, pickle, sys
from collections import Counter

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'motionfuse'))

from mlib import BANDS, LEV, _midrank, auc, boot, fmt, level, load, wauc  # noqa: E402

import smearlib as sl  # noqa: E402

S = sl.SCR
DROP = bool(int(sys.argv[1]))
ZS = float(sys.argv[2])
d = load()
res = {r['path']: r for r in pickle.load(open(S + '/res_lab.pkl', 'rb'))}
n0 = len(d['y'])
Ldb = np.zeros(n0)
Z = np.zeros(n0)
ident = np.zeros(n0, bool)
smaj = np.full(n0, np.nan)
spool = np.full(n0, np.nan)
for i, pth in enumerate(d['path']):
    r = res.get(str(pth))
    if r is None or 's2' not in r:
        continue
    f = sl.refit(r['s2'], r['var'], DROP)
    if f is None:
        continue
    ident[i] = True
    Ldb[i], Z[i], smaj[i] = f['L_db'], f['z_R'], f['s_major']
    spool[i] = r['s_pooled']
print(
    f'DROP_ENDS={DROP} z*={ZS}: frames {n0}, readings found {sum(1 for p in d["path"] if str(p) in res and "s2" in res[str(p)])}, identified {int(ident.sum())}'
)
gate = ident & (Z >= ZS)
Lg = np.where(gate, Ldb, 0.0)
mo = d['motion'] == 1
GR = d['grade'].astype(int)
sharp = (GR == 3) & ~mo
soft = (GR <= 1) & (GR >= 0) & ~mo
slight = (GR == 2) & ~mo
grp = d['bgroup']
iso = d['iso']
rel = np.isfinite(d['blur_px']) & (d['blur_tiles'] >= 3)
BM = np.where(rel, d['blur_px'], 0.0)
print(
    'counts: motion',
    int(mo.sum()),
    'graded sharp (non-motion)',
    int(sharp.sum()),
    'graded soft/verysoft non-motion',
    int(soft.sum()),
    'slight',
    int(slight.sum()),
    ' | gated reading nonzero',
    int((Lg > 0).sum()),
    'gate passes',
    int(gate.sum()),
    'of motion',
    int((gate & mo).sum()),
)

# ---------------- step 2 ----------------
print('\n## STEP 2: AUC of the gated reading, motion-tagged (positive) vs negatives; burst bootstrap 95 % CI (2000)')


def a2(score, neg, rows, label):
    sel = rows & (mo | neg)
    yy = mo.astype(float)
    e = boot(grp[sel], lambda w: wauc(score[sel], yy[sel], w))
    return e, int(sel.sum()), int((sel & mo).sum())


def paired2(neg, rows, label):
    sel = rows & (mo | neg)
    yy = mo.astype(float)
    e1 = boot(grp[sel], lambda w: wauc(Lg[sel], yy[sel], w))
    e2 = boot(grp[sel], lambda w: wauc(BM[sel], yy[sel], w))
    ed = boot(grp[sel], lambda w: wauc(Lg[sel], yy[sel], w) - wauc(BM[sel], yy[sel], w))
    print(
        f'  {label}: n {int(sel.sum())} motion {int((sel & mo).sum())} bursts {len(np.unique(grp[sel]))} | Smear gated {fmt(e1)} | Blur Meter {fmt(e2)} | paired diff {fmt(ed)}'
    )


for rn, rows in (
    ('rows with Blur Meter tiles>=3 (the Blur Meter rows)', rel),
    ('all rows (Blur Meter missing = 0)', np.ones(n0, bool)),
):
    print(rn)
    paired2(sharp, rows, 'vs graded sharp non-motion')
    paired2(soft, rows, 'vs graded soft/very soft non-motion')
    paired2(slight, rows, 'vs graded slight non-motion')
    paired2(sharp | soft | slight, rows, 'vs all graded non-motion')
    for bn, f in BANDS:
        paired2(sharp, rows & f(iso), f'vs sharp, {bn}')
print('raw L_db (no gate, identified only, 0 otherwise) vs sharp, all rows:', end=' ')
Lraw = np.where(ident, Ldb, 0.0)
sel = mo | sharp
print(fmt(boot(grp[sel], lambda w: wauc(Lraw[sel], mo[sel].astype(float), w))))
print(
    'medians L_db when gate passes: motion',
    np.median(Ldb[gate & mo]) if (gate & mo).any() else None,
    ' sharp',
    np.median(Ldb[gate & sharp]) if (gate & sharp).any() else None,
    ' soft',
    np.median(Ldb[gate & soft]) if (gate & soft).any() else None,
)
print(
    'gate pass share: motion %.3f sharp %.3f soft %.3f slight %.3f'
    % tuple(gate[m].mean() for m in (mo, sharp, soft, slight))
)
print('identified share: motion %.3f sharp %.3f soft %.3f' % tuple(ident[m].mean() for m in (mo, sharp, soft)))

# ---------------- step 3 ----------------
okp = np.isfinite(d['mg_p'])
print('\n## STEP 3: gated penalty on p, leave one burst out; rows with p', int(okp.sum()))
sub = lambda a: a[okp]  # noqa: E731
p, y, g, iso_, mo_, GR_, L_, Z_, gate_, bm = (sub(a) for a in (d['mg_p'], d['y'], grp, iso, mo, GR, Lg, Z, gate, BM))
n = len(p)
M1 = [0, 2, 4, 6, 8, 10, 12, 15, 20, 30]
M0S = [4, 6, 8, 12, 20, 30, 60, 1e9]
GRID = list(itertools.product(M1, M0S))
P = np.array([p * np.where(gate_, np.exp(-np.maximum(0.0, L_ - m1) / m0), 1.0) for m1, m0 in GRID])
ub = np.unique(g)
oof = np.zeros(n)
chosen = []
w_all = np.ones(n)
for b in ub:
    te = g == b
    w = (~te).astype(float)
    sc = [wauc(P[i], y, w) for i in range(len(GRID))]
    best = max(range(len(GRID)), key=lambda i: (round(sc[i], 5), GRID[i][1], GRID[i][0]))
    oof[te] = P[best][te]
    chosen.append(GRID[best])
full = [wauc(P[i], y, w_all) for i in range(len(GRID))]
bi = max(range(len(GRID)), key=lambda i: (round(full[i], 5), GRID[i][1], GRID[i][0]))
print('full-data best (m1, m0):', GRID[bi], 'AUC %.4f vs base %.4f' % (full[bi], auc(p, y)))
print('LOBO chosen top 6:', Counter(chosen).most_common(6))
print('grid top 6 in-sample:', [(GRID[i], round(full[i], 4)) for i in np.argsort(full)[::-1][:6]])
ob = np.load(S + '/../motionfuse/oof_B.npz')['oof']
assert len(ob) == n
arms = {'merged9 p': p, 'Blur Meter B (LOBO, sparrow)': ob, 'Smear gated (LOBO)': oof}


def paired(sa, sb, mask, label):
    gg = g[mask]
    ea = boot(gg, lambda w: wauc(sa[mask], y[mask], w))
    eb = boot(gg, lambda w: wauc(sb[mask], y[mask], w))
    ed = boot(gg, lambda w: wauc(sb[mask], y[mask], w) - wauc(sa[mask], y[mask], w))
    print(f'  {label}: n {int(mask.sum())} | base {fmt(ea)} | new {fmt(eb)} | diff {fmt(ed)}')


for nm in list(arms)[1:]:
    print(nm)
    paired(p, arms[nm], np.ones(n, bool), 'pooled AUC sharp(non-motion) vs rest')
    for bn, f in BANDS:
        paired(p, arms[nm], f(iso_), bn)
sel = (y == 1) | mo_
print('motion subset (sharp vs motion-tagged):')
for nm, s in arms.items():
    print('  ', nm, fmt(boot(g[sel], lambda w: wauc(s[sel], y[sel], w))))
print('  paired Smear - base', fmt(boot(g[sel], lambda w: wauc(oof[sel], y[sel], w) - wauc(p[sel], y[sel], w))))
lvb = level(p)
for nm, s in list(arms.items())[1:]:
    lv = level(s)
    mv = (lvb >= 2) & (lv < lvb)
    print(
        f'{nm}: moved down from sharp/likely {int(mv.sum())}; motion-tagged {int((mv & mo_).sum())}, graded sharp non-motion {int((mv & (y == 1)).sum())}, graded slight/soft non-motion {int((mv & ~mo_ & (GR_ >= 0) & (GR_ < 3)).sum())}, ungraded no motion {int((mv & ~mo_ & (GR_ < 0)).sum())}; precision (moved frames not y=1) {1 - y[mv].mean() if mv.any() else float("nan"):.3f}'
    )
    print(
        f'   mean p: motion {p[mo_].mean():.3f} -> {s[mo_].mean():.3f}; y=1 {p[y == 1].mean():.3f} -> {s[y == 1].mean():.3f}'
    )
gg_ = GR_.copy()
gg_[mo_ & (gg_ == 3)] = 2
gm = gg_ >= 0


def spear(s, m):
    a = _midrank(s[m])
    b = _midrank(gg_[m].astype(float))
    a -= a.mean()
    b -= b.mean()
    return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum()))


for nm, s in arms.items():
    print(' Spearman with grade', nm, round(spear(s, gm), 3))


def per_burst(s):
    ids = np.unique(g)
    pc = np.zeros(len(ids))
    pt = np.zeros(len(ids))
    t1 = np.full(len(ids), np.nan)
    for k, b in enumerate(ids):
        ix = np.where(g == b)[0]
        a = s[ix][:, None] - s[ix][None, :]
        dl = y[ix][:, None] - y[ix][None, :]
        m = dl > 0
        pt[k] = m.sum()
        pc[k] = (a[m] > 0).sum() + 0.5 * (a[m] == 0).sum()
        if 0 < y[ix].sum() < len(ix):
            t1[k] = float(y[ix][np.argmax(s[ix])] == 1)
    return pc, pt, t1


ids = np.unique(g)
pb = {nm: per_burst(s) for nm, s in arms.items()}
for nm in arms:
    pc, pt, t1 = pb[nm]
    print(
        f' within burst {nm}: pair accuracy {fmt(boot(ids, lambda w: (w * pc).sum() / (w * pt).sum()))} pairs {int(pt.sum())}; top-1 {fmt(boot(ids, lambda w: np.nansum(w * t1) / (w * ~np.isnan(t1)).sum()))}'
    )
b0 = pb['merged9 p']
r = pb['Smear gated (LOBO)']
print(
    ' paired Smear - base pair accuracy',
    fmt(boot(ids, lambda w: (w * r[0]).sum() / (w * r[1]).sum() - (w * b0[0]).sum() / (w * b0[1]).sum())),
    '; top-1',
    fmt(
        boot(
            ids,
            lambda w: (
                np.nansum(w * r[2]) / (w * ~np.isnan(r[2])).sum() - np.nansum(w * b0[2]) / (w * ~np.isnan(b0[2])).sum()
            ),
        )
    ),
)
# full-data parameters moved-down counts (the 705-fixing setting analogue)
for prm in [GRID[bi], (6, 20), (10, 20), (10, 30), (4, 12)]:
    i = GRID.index(prm) if prm in GRID else None
    if i is None:
        continue
    pp = P[i]
    lv = level(pp)
    mv = (lvb >= 2) & (lv < lvb)
    print(
        f' full-data setting {prm}: AUC {auc(pp, y):.4f}; moved down {int(mv.sum())}, motion {int((mv & mo_).sum())}, graded sharp {int((mv & (y == 1)).sum())}, precision {1 - y[mv].mean() if mv.any() else float("nan"):.3f}'
    )
np.savez(f'{S}/oof_smear_d{int(DROP)}_z{ZS}.npz', oof=oof, best=np.array(GRID[bi]), chosen=np.array(chosen))
