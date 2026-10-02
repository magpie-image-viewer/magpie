"""Perched baseline §6.11: post hoc checks (NOT pre-declared; descriptive, labelled as such in the report).
  a. E3 without the two analyst-located bursts (crop_rule manual), and with only not_in_crop / other_bird rescues
     (cut_off rescues are often a big bird with the head at the crop edge, not a box on another object)
  b. why E3 moves without Q3: box-off and box-on shares by rater
  c. body-box vs head-box images: by crop rule, and the from-behind note share
  d. E2 by rater
  e. minimum detectable effects from the bootstrap SE (80 % power, two-sided 0.05: MDE = 2.80 x SE)
Usage: python3 posthoc.py > posthoc.txt
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys
import numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.RAWS}/park1-work/perched/analysis')
import common as C

pd.set_option('display.width', 250)
L, kb = C.load()
S1 = C.image_s(L[L.e1])
print('a. E3 variants (pooled box-off minus box-on, cluster bootstrap over bursts)')
for lab, m in (
    ('declared', L.off),
    ('without analyst-located crops (2 bursts)', L.off & (L.crop_rule != 'manual')),
    (
        'rescues: not_in_crop / other_bird only (+ pass-A none)',
        L.off & ~((L.kind == 'rescue') & (L.reasonA == 'cut_off')),
    ),
    ('pass-A none only, without analyst-located', L.off & (L.ps == 'A') & (L.crop_rule != 'manual')),
):
    s = C.image_s(L[m])
    print(
        f'  {lab}: box-off {s.s.mean():.3f} ({len(s)} images, {s.B.nunique()} bursts) - box-on {S1.s.mean():.3f} = '
        f'{s.s.mean() - S1.s.mean():+.3f} {C.ci(C.boot_pooled_diff(s, S1, paired=True))}'
    )
print('\nb. by rater (rater x image rows, judged): box-off vs box-on sharp share')
J = L[L.judged]
t = pd.DataFrame(
    {
        'on n': J[J.e1].groupby('rater').size(),
        'on sharp': J[J.e1].groupby('rater').sharp.mean(),
        'off n': J[J.off].groupby('rater').size(),
        'off sharp': J[J.off].groupby('rater').sharp.mean(),
        'off pass-A n': J[J.off & (J.ps == 'A')].groupby('rater').size(),
        'off pass-B n': J[J.off & (J.ps == 'B')].groupby('rater').size(),
    }
)
print(t.round(3).fillna(0).to_string())
t['d'] = t['off sharp'] - t['on sharp']
ws = (t['d'] * t['off n']).sum() / t['off n'].sum()
# bootstrap over bursts of the rater-stratified difference (rows keep their rater)
Jr = J[J.e1 | J.off][['B', 'rater', 'e1', 'off', 'sharp']]
agg = (
    Jr.groupby(['B', 'rater'])
    .apply(
        lambda g: pd.Series(
            {'on_s': g.sharp[g.e1].sum(), 'on_n': g.e1.sum(), 'off_s': g.sharp[g.off].sum(), 'off_n': g.off.sum()}
        ),
        include_groups=False,
    )
    .reset_index()
)
Bu = agg.B.unique()
idx = {b_: np.where(agg.B.values == b_)[0] for b_ in Bu}
rng0 = np.random.default_rng(92)


def rs_diff(a):
    g = a.groupby('rater')[['on_s', 'on_n', 'off_s', 'off_n']].sum()
    g = g[(g.on_n > 0) & (g.off_n > 0)]
    return ((g.off_s / g.off_n - g.on_s / g.on_n) * g.off_n).sum() / g.off_n.sum()


bt = [rs_diff(agg.iloc[np.concatenate([idx[b_] for b_ in rng0.choice(Bu, len(Bu))])]) for _ in range(2000)]
print(
    f'rater-stratified box-off - box-on (rows, weights = box-off rows per rater): {ws:+.3f} (check {rs_diff(agg):+.3f}); '
    f'bootstrap over bursts (2,000) {C.ci(np.nanpercentile(bt, [2.5, 97.5]))}'
)
print('\nc. head-box vs body-box E1 images, by crop rule (image level)')
S = S1.merge(L[L.ps == 'A'].drop_duplicates(['id', 'img'])[['id', 'img', 'crop_rule']], on=['id', 'img'])
print(S.groupby(['box_state', 'box_sq', 'crop_rule']).s.agg(['size', 'mean']).round(3).to_string())
for col in ('box_state', 'box_sq'):
    fb = L[L.e1 & L.judged].groupby(col).agg(fb1=('fb1', 'mean'), fb2=('fb2', 'mean'), n=('id', 'size'))
    print(f'from-behind note share among judged rows ({col}):', fb.round(3).to_dict('index'))
    cj = L[L.e1].groupby(col).apply(lambda g: (g.rating == 'cant_judge').mean(), include_groups=False)
    print(f'cant_judge share ({col}, E1 rows):', cj.round(3).to_dict())
print('\nd. E2 by rater (non-calibration images; soft & clutter-sharp among judged | among soft)')
Jn = J[J.e1 & (J.cal == 0)]
print(
    Jn.groupby('rater')
    .agg(judged=('id', 'size'), cs=('cs', 'mean'), soft=('soft', 'mean'))
    .assign(cs_among_soft=lambda d: d.cs / d.soft)
    .round(3)
    .to_string()
)
print('\ne. MDE (80 % power, alpha 0.05 two-sided) = 2.80 x bootstrap SE')
rng = np.random.default_rng(91)


def se_pooled_diff(Sx, Sy, paired, n=C.NB):
    if paired:
        U = np.union1d(Sx.B.unique(), Sy.B.unique())
        ax = Sx.groupby('B').s.agg(['sum', 'size']).reindex(U, fill_value=0).values
        ay = Sy.groupby('B').s.agg(['sum', 'size']).reindex(U, fill_value=0).values
        k = rng.integers(0, len(U), (n, len(U)))
        d = ax[k, 0].sum(1) / ax[k, 1].sum(1) - ay[k, 0].sum(1) / ay[k, 1].sum(1)
    else:
        ax = Sx.groupby('B').s.agg(['sum', 'size']).values
        ay = Sy.groupby('B').s.agg(['sum', 'size']).values
        kx = rng.integers(0, len(ax), (n, len(ax)))
        ky = rng.integers(0, len(ay), (n, len(ay)))
        d = ax[kx, 0].sum(1) / ax[kx, 1].sum(1) - ay[ky, 0].sum(1) / ay[ky, 1].sum(1)
    return np.nanstd(d)


se = se_pooled_diff(C.image_s(L[L.off]), S1, True)
print(f'  E3 pooled box-off vs box-on: SE {se:.3f} -> MDE {2.80 * se:.3f}')
b = C.burst_p(L[L.e1], kb)
print(
    f'  E1 mean p_b: SE {b.p.std(ddof=1) / np.sqrt(len(b)):.3f} -> 95 % CI half-width {1.96 * b.p.std(ddof=1) / np.sqrt(len(b)):.3f}'
)
for lab, n in (('C3/C4 Spearman, all E1 bursts', len(b)),):
    print(f'  {lab}: n {n}; detectable |rho| (Fisher z, 80 %) ~ {np.tanh(2.80 / np.sqrt(n - 3)):.3f}')

print('\nf. stability by time block and distance band (descriptive)')
b = C.burst_p(L[L.e1], kb)
t = b.groupby('block').p.agg(['size', 'mean'])
t['CI'] = [C.ci0(C.boot_mean(b[b.block == k].p)) for k in t.index]
t['runs'] = [b[b.block == k].run.nunique() for k in t.index]
print('E1 mean p_b by time block:\n' + t.round(3).to_string())
Soff = C.image_s(L[L.off])
po = Soff.groupby('B').s.mean()
pn = S1.groupby('B').s.mean()
both = po.index.intersection(pn.index)
d = pd.DataFrame({'B': both, 'd': (po[both] - pn[both]).values}).merge(kb[['B', 'block', 'band']], on='B')
print(
    'E3 within-burst paired (box-off - box-on) by block: '
    + str(d.groupby('block').d.agg(['size', 'mean']).round(3).to_dict('index'))
)
print(
    'E3 within-burst paired by distance band: '
    + str(d.groupby('band').d.agg(['size', 'mean']).round(3).to_dict('index'))
)
Sb = S1.merge(kb[['B', 'block', 'band']], on='B')
for col in ('box_state', 'box_sq'):
    hb = Sb.groupby(['B', col]).s.mean().unstack().dropna().reset_index().merge(kb[['B', 'block', 'band']], on='B')
    hb['d'] = hb['body'] - hb['head']
    print(
        f'body - head within burst by block ({col}): '
        + str(hb.groupby('block').d.agg(['size', 'mean']).round(3).to_dict('index'))
    )
    print(
        f'body - head within burst by band ({col}): '
        + str(hb.groupby('band').d.agg(['size', 'mean']).round(3).to_dict('index'))
    )
