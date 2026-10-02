"""Perched baseline §6.3-6.6: E1 (perched head-sharp share), E2 (clutter-sharp share), E3 (box-off frames, pass-B
rescues, control agreement) and the calibration agreement, as pre-declared in FIELD-PARK1-PERCHED.md §1.5 / §1.7.
Usage: python3 endpoints.py > endpoints.txt
Writes bursts_e1.csv / bursts_e1_all.csv (per burst, keyed by B only: no blind ID, no rater, no calibration marker;
n_judged rounded) here and
analysis_keyed/bursts_e1_keyed.csv (with ID, rater, calibration) outside the repo.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys
import numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.RAWS}/park1-work/perched/analysis')
import common as C

pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 40)
L, kb = C.load()


def e1_block(rows, label, min_j=2, cal_rule='mean_n', write=None):
    """E1 on the given rows: mean p_b with burst and run bootstrap CIs, pooled image share, 0 / all sharp."""
    b = C.burst_p(rows, kb, min_j=min_j, cal_rule=cal_rule)
    S = C.image_s(rows)
    num, den, _ = C.pooled_by_burst(S)
    rs = S.groupby('run').s.agg(['sum', 'size'])
    print(f'\n--- {label} ---')
    print(
        f'bursts with >= {min_j} judged: {len(b)} of {rows.id.nunique()} (runs {b.run.nunique()}); judged images '
        f'{len(S)}; judged per burst median {b.n_judged.median():.1f}'
    )
    print(
        f'  mean p_b = {b.p.mean():.3f}  bursts CI {C.ci0(C.boot_mean(b.p))}  runs CI {C.ci0(C.boot_cluster_mean(b.p, b.run))}'
        f'  (SD {b.p.std(ddof=1):.3f}, median {b.p.median():.3f})'
    )
    print(
        f'  pooled image share = {S.s.mean():.3f}  bursts CI {C.ci0(C.boot_ratio(num, den))}  runs CI '
        f'{C.ci0(C.boot_ratio(rs["sum"].values, rs["size"].values))}'
    )
    z, a = (b.p == 0).astype(float), (b.p == 1).astype(float)
    print(
        f'  bursts with 0 sharp: {int(z.sum())} ({z.mean():.3f} {C.ci0(C.boot_mean(z))});  all sharp: {int(a.sum())} '
        f'({a.mean():.3f} {C.ci0(C.boot_mean(a))})'
    )
    if write:
        b.to_csv(C.KEYED + write + '_keyed.csv', index=False)
        # repo copy: no blind ID, no rater, no calibration marker (n_raters, fractional n_judged would reveal it)
        b.drop(columns=['id', 'lrater', 'cal', 'n_raters', 'ok']).assign(
            n_judged=b.n_judged.round().astype(int)
        ).sort_values('B').to_csv(C.OUT + write + '.csv', index=False)
    return b, S


print('=' * 100)
print('E1: perched head-sharp share')
print('=' * 100)
b1, S1 = e1_block(L[L.e1], 'E1 main (A5): pass-A images with a subject box, judged', write='bursts_e1')
ex = C.burst_p(L[L.e1], kb, min_j=2, keep_all=True)
print(
    '  bursts dropped by the >= 2 judged rule:',
    int((~ex.ok).sum()),
    '; judged count of those:',
    ex[~ex.ok].n_judged.round(2).tolist(),
)
print('  judged per burst distribution:', b1.n_judged.round(2).value_counts().sort_index().to_dict())
e1_block(L[L.e1], "E1 main, calibration rule 'each' (only raters with >= 2 judged)", cal_rule='each')
bA, SA = e1_block(
    L[L['all']], 'E1 sensitivity: all judged images (pass A all box states + pass-B rescues)', write='bursts_e1_all'
)
e1_block(L[(L.ps == 'A')], 'E1 descriptive: all pass-A images (no pass-B rescues)')
print('\ncant_judge share among pass-A E1 rows (rater x image), by reason:')
e = L[L.e1]
print(
    e[e.rating == 'cant_judge'].reason.value_counts().to_dict(),
    f'of {len(e)} rows;',
    f'cant_judge {int((e.rating == "cant_judge").sum())} ({(e.rating == "cant_judge").mean():.3f})',
)
print('\nE1 by list rater (non-calibration bursts only, descriptive):')
bb = b1[b1.cal == 0].groupby('lrater').p.agg(['size', 'mean', 'median'])
print(bb.round(3).to_string())
print(
    'pooled share by rater (non-calibration images):',
    S1[S1.B.isin(b1[b1.cal == 0].B)].merge(kb[['id', 'lrater']], on='id').groupby('lrater').s.mean().round(3).to_dict(),
)

print('\n' + '=' * 100)
print('E2: clutter-sharp share (soft with clutter_sharp = yes)')
print('=' * 100)
for lab, rows in (('E1-main images', L[L.e1]), ('all images (pass A + rescues)', L[L['all']])):
    S = C.image_s(rows)
    num, den, _ = C.pooled_by_burst(S, 'cs')
    rs = S.groupby('run').cs.agg(['sum', 'size'])
    print(f'\n--- {lab}: {len(S)} judged images ---')
    print(
        f'  soft & clutter-sharp among judged: {S.cs.mean():.3f}  bursts CI {C.ci0(C.boot_ratio(num, den))}  '
        f'runs CI {C.ci0(C.boot_ratio(rs["sum"].values, rs["size"].values))}'
    )
    Ss = S[S.soft > 0]
    g = S.groupby('B').agg(cs=('cs', 'sum'), soft=('soft', 'sum'))
    gr = S.groupby('run').agg(cs=('cs', 'sum'), soft=('soft', 'sum'))
    print(
        f'  clutter-sharp among soft (soft-weighted): {S.cs.sum() / S.soft.sum():.3f}  bursts CI '
        f'{C.ci0(C.boot_ratio(g.cs.values, g.soft.values))}  runs CI {C.ci0(C.boot_ratio(gr.cs.values, gr.soft.values))}'
        f'  (soft-image equivalents {S.soft.sum():.1f})'
    )
    bc = C.burst_p(rows, kb, min_j=2, val='cs')
    print(
        f'  per-burst sensitivity: mean share soft&clutter-sharp over bursts {bc.p.mean():.3f} '
        f'{C.ci0(C.boot_mean(bc.p))} runs {C.ci0(C.boot_cluster_mean(bc.p, bc.run))} (n {len(bc)})'
    )
    bs = C.burst_p(rows, kb, min_j=1, val='cs', den='soft')
    print(f'  per-burst among soft (bursts with >= 1 soft): {bs.p.mean():.3f} {C.ci0(C.boot_mean(bs.p))} (n {len(bs)})')
soft = L[L.e1 & (L.rating == 'soft')]
print(
    '\nblur type among E1 soft rows (rater x image):',
    soft.blur.value_counts().to_dict(),
    '; clutter_sharp:',
    soft.clutter_sharp.value_counts().to_dict(),
)

print('\n' + '=' * 100)
print('E3: box off the bird')
print('=' * 100)
Soff = C.image_s(L[L.off])
Son = S1
comp = {
    'pass-A none frames': L.off & (L.ps == 'A'),
    'pass-B rescues of none frames': L.off & (L.ps == 'B') & (L.box_state == 'none'),
    'pass-B rescues of subject-box frames': L.off & (L.ps == 'B') & (L.box_state != 'none'),
}
print('box-off components (judged images / all images):')
for k, m in comp.items():
    s = C.image_s(L[m])
    print(
        f'  {k}: judged {len(s)} of {L[m].drop_duplicates(["id", "img"]).shape[0]} images, bursts {s.B.nunique()}, '
        f'pooled sharp {s.s.mean():.3f}'
        if len(s)
        else f'  {k}: none judged'
    )
d = Soff.s.mean() - Son.s.mean()
print(
    f'\npooled: box-off {Soff.s.mean():.3f} ({len(Soff)} images, {Soff.B.nunique()} bursts) vs box-on (E1 main) '
    f'{Son.s.mean():.3f} ({len(Son)} images, {Son.B.nunique()} bursts): diff {d:+.3f}  cluster bootstrap over bursts '
    f'{C.ci(C.boot_pooled_diff(Soff, Son, paired=True))}'
)
for k, m in comp.items():
    s = C.image_s(L[m])
    if len(s) >= 3:
        print(
            f'  {k} - box-on: {s.s.mean() - Son.s.mean():+.3f} {C.ci(C.boot_pooled_diff(s, Son, paired=True))} (n {len(s)})'
        )
# within-burst paired
po = Soff.groupby('B').s.mean()
pn = Son.groupby('B').s.mean()
both = po.index.intersection(pn.index)
dd = (po[both] - pn[both]).values
rng = np.random.default_rng(31)
null = np.array([np.mean(dd * rng.choice([-1, 1], len(dd))) for _ in range(C.NP)])
pp = (np.sum(np.abs(null) >= abs(dd.mean()) - 1e-12) + 1) / (C.NP + 1)
print(
    f'within-burst paired (bursts with both, image-mean shares): n {len(dd)}, mean diff {dd.mean():+.3f} '
    f'{C.ci(C.boot_mean(dd))}, sign-flip p {pp:.3f}; diffs: {np.round(np.sort(dd), 2).tolist()}'
)
# head vs body (descriptive), both box rules: as built (|w - h| <= 2 %) and head = exactly square (w == h)
for col, lab in (('box_state', 'as built, |w-h| <= 2 %'), ('box_sq', 'head = exactly square')):
    Sh, Sb = Son[Son[col] == 'head'], Son[Son[col] == 'body']
    print(
        f'\nhead vs body box ({lab}): head {Sh.s.mean():.3f} (n {len(Sh)}) vs body {Sb.s.mean():.3f} (n {len(Sb)}): '
        f'body - head {Sb.s.mean() - Sh.s.mean():+.3f} {C.ci(C.boot_pooled_diff(Sb, Sh, paired=True))} (descriptive)'
    )
    ph, pb_ = Sh.groupby('B').s.mean(), Sb.groupby('B').s.mean()
    bh = ph.index.intersection(pb_.index)
    dhb = (pb_[bh] - ph[bh]).values
    print(f'  within burst body - head: n {len(dhb)}, {dhb.mean():+.3f} {C.ci(C.boot_mean(dhb))}')
mv = Son[(Son.box_state == 'head') & (Son.box_sq == 'body')]
print(f'  images that move from head to body under the exact rule: {len(mv)} judged, sharp {mv.s.mean():.3f}')
# subject-box images whose crop shows something other than the target (upper bound for box on another object)
A = L[L.e1]
img = (
    A.groupby(['id', 'img'])
    .agg(
        cal=('cal', 'first'),
        n=('rater', 'size'),
        off=('reason', lambda v: v.isin(['not_in_crop', 'which_bird', 'other_bird']).sum()),
        cut=('reason', lambda v: (v == 'cut_off').sum()),
        box=('box_state', 'first'),
    )
    .reset_index()
)
img['off_img'] = np.where(img.cal == 1, img.off >= 2, img.off >= 1)
img['cut_img'] = np.where(img.cal == 1, img.cut >= 2, img.cut >= 1)
img = img.merge(L[L.e1].drop_duplicates(['id', 'img'])[['id', 'img', 'box_sq']], on=['id', 'img'])
print(
    f'\nsubject-box images (pass A) marked not_in_crop / which_bird / other_bird (calibration: >= 2 raters): '
    f'{int(img.off_img.sum())} of {len(img)} ({img.off_img.mean():.3f}); by box as built: '
    f'{img.groupby("box").off_img.agg(["sum", "size"]).to_dict("index")}; exact-square rule: '
    f'{img.groupby("box_sq").off_img.agg(["sum", "size"]).to_dict("index")}'
)
print(
    f'  plus cut_off: {int(img.cut_img.sum())} ({img.cut_img.mean():.3f}); rater-row counts: '
    f'{A[A.reason.isin(["not_in_crop", "which_bird", "other_bird", "cut_off"])].reason.value_counts().to_dict()}'
)

print('\n--- pass B: rescues and controls ---')
Bp = L[L.ps == 'B']
print(
    'rescues by pass-A reason x box state:\n'
    + Bp[Bp.kind == 'rescue'].groupby(['reasonA', 'box_state']).size().unstack(fill_value=0).to_string()
)
print(
    'rescue outcome (pass-B rating):',
    Bp[Bp.kind == 'rescue'].rating.value_counts().to_dict(),
    '; cant_judge reasons:',
    Bp[(Bp.kind == 'rescue') & (Bp.rating == 'cant_judge')].reason.value_counts().to_dict(),
)
print(
    'rescue sharp share among judged, by pass-A reason:',
    Bp[(Bp.kind == 'rescue') & Bp.judged].groupby('reasonA').sharp.agg(['mean', 'size']).round(3).to_dict('index'),
)
# controls: pass B vs pass A on the same frame
ctl = Bp[Bp.kind == 'control'].copy()
PA = L[L.ps == 'A'][['id', 'image', 'rater', 'rating']].rename(columns={'rater': 'raterA', 'rating': 'ratingA'})
ctl['src_image'] = ctl.src_image.astype(int)
m = ctl.merge(PA, left_on=['id', 'src_image'], right_on=['id', 'image'], suffixes=('', '_A'))
m = m[(m.cal == 1) | (m.raterA == m.lrater)]
m['jA'] = m.ratingA.isin(['sharp', 'soft'])
cc = []
for (i, im), g in m.groupby(['id', 'img']):
    gA = g[g.jA]
    rB = g.rating.iloc[0]
    maj = gA.ratingA.value_counts()
    cc.append(
        dict(
            id=i,
            img=im,
            cal=int(g.cal.iloc[0]),
            ratingB=rB,
            nA=len(gA),
            agreeA=(gA.ratingA == rB).mean() if len(gA) else np.nan,
            majA=(maj.index[0] if len(maj) and (len(maj) == 1 or maj.iloc[0] > maj.iloc[1]) else 'tie'),
            sA=(gA.ratingA == 'sharp').mean() if len(gA) else np.nan,
        )
    )
cc = pd.DataFrame(cc)
print(
    f'\ncontrols: {len(cc)}; pass-B rating: {cc.ratingB.value_counts().to_dict()}; calibration-burst controls {int(cc.cal.sum())}'
)
cj = cc[cc.ratingB.isin(['sharp', 'soft'])]
agr = cj.agreeA.mean()
kk = cj[cj.majA != 'tie']
k = C.cohen(kk.majA.values, kk.ratingB.values, ['sharp', 'soft'])
rng = np.random.default_rng(32)
bt = [cj.agreeA.values[rng.integers(0, len(cj), len(cj))].mean() for _ in range(C.NB)]
print(
    f'  judged in both passes: {len(cj)}; agreement on sharp vs soft (calibration controls: mean over pass-A raters) '
    f'= {agr:.3f} {C.ci0(np.percentile(bt, [2.5, 97.5]))}; Cohen kappa (pass-A majority) {k:.3f}'
)
print('  cross-tab pass A (majority) x pass B:\n' + pd.crosstab(cj.majA, cj.ratingB).to_string())
print(
    '  THRESHOLD 0.7 (§1.7 A2):',
    'agreement >= 0.7 -> rescued part of E3 not flagged'
    if agr >= 0.7
    else 'agreement < 0.7 -> RESCUED PART OF E3 FLAGGED UNRELIABLE',
)
sA_mean, sB_mean = cj.sA.mean(), (cj.ratingB == 'sharp').mean()
print(
    f'  sharp share on the judged controls: pass A {sA_mean:.3f}, pass B {sB_mean:.3f} (shift {sB_mean - sA_mean:+.3f})'
)
cc.to_csv(C.KEYED + 'controls_keyed.csv', index=False)

print('\n' + '=' * 100)
print('Calibration agreement (6 bursts x 5 images, all four Q raters, pass A)')
print('=' * 100)
K = L[(L.ps == 'A') & (L.cal == 1)]
cats = ['sharp', 'soft', 'cant_judge']
P = K.pivot_table(index=['id', 'image'], columns='rater', values='rating', aggfunc='first')
assert P.notna().all().all() and len(P) == 30
tab = np.stack([(P.values == c).sum(1) for c in cats], 1)
kap = C.fleiss(tab)
rng = np.random.default_rng(33)
bk = [C.fleiss(tab[rng.integers(0, 30, 30)]) for _ in range(C.NB)]
allagree = (P.nunique(1) == 1).mean()
pair = [(a, b) for i, a in enumerate(C.RATERS) for b in C.RATERS[i + 1 :]]
pa = np.mean([(P[a] == P[b]).mean() for a, b in pair])
print(
    f'images {len(P)}; Fleiss kappa sharp/soft/cant_judge = {kap:.3f} {C.ci0(np.nanpercentile(bk, [2.5, 97.5]))} '
    f'(bootstrap over images); all four agree {allagree:.3f}; mean pairwise agreement {pa:.3f}'
)
J4 = P[P.isin(['sharp', 'soft']).all(1)]
t2 = np.stack([(J4.values == c).sum(1) for c in ['sharp', 'soft']], 1)
bk2 = [C.fleiss(t2[rng.integers(0, len(t2), len(t2))]) for _ in range(C.NB)]
print(
    f'sharp vs soft among images all four judged: n {len(J4)}, Fleiss kappa {C.fleiss(t2):.3f} '
    f'{C.ci0(np.nanpercentile(bk2, [2.5, 97.5]))}, all four agree {(J4.nunique(1) == 1).mean():.3f}'
)
print('pairwise Cohen kappa (3 categories | sharp vs soft where both judged):')
for a, b in pair:
    j = P[[a, b]][P[[a, b]].isin(['sharp', 'soft']).all(1)]
    print(f'  {a}-{b}: {C.cohen(P[a], P[b], cats):+.3f} | {C.cohen(j[a], j[b], ["sharp", "soft"]):+.3f} (n {len(j)})')
print('per-rater counts on the 30 images:\n' + K.groupby(['rater', 'rating']).size().unstack(fill_value=0).to_string())
# spread of per-burst shares across raters (E1-main rows and all pass-A rows); printed without IDs
for lab, rows in (('E1-main rows', L[L.e1 & (L.cal == 1)]), ('all pass-A rows', K)):
    sp = rows[rows.judged].groupby(['id', 'rater']).sharp.mean().unstack()
    sp['range'] = sp[C.RATERS].max(1) - sp[C.RATERS].min(1)
    sp['sd'] = sp[C.RATERS].std(1, ddof=1)
    sp.to_csv(C.KEYED + f'calib_spread_{lab.split()[0]}_keyed.csv')
    print(f'\nper-burst share by rater ({lab}; rows sorted by range, no IDs):')
    print(sp.sort_values('range').reset_index(drop=True).round(2).to_string())
    print(f'  median range {sp["range"].median():.2f}, max {sp["range"].max():.2f}, mean SD {sp.sd.mean():.2f}')
