"""Unblinding of the by-eye excursion check (lens_eyecheck.py sample, lens_eyecheck_labels.py labels).
verdict per episode:
  AWAY   the bird is sharper in the REF frame (lens at the phase median) than at the excursion PEAK: the lens left the bird
  SAME   equally sharp (within what 1:1 shows): the move stayed within tolerance, or the bird moved with the lens
  REFOFF the bird is sharper at the PEAK: the phase median was off the bird and the excursion was the lens reaching it
  UNJ    can't judge (no bird / no head or body in either crop, box moved to another object or bird)
'other' = what is sharp in the blurrier frame (FG in front / BG behind / none). Direction check: for AWAY the peak's sign
should match (FG -> peak < 0 = nearer, BG -> peak > 0); for REFOFF the reverse (the REF frame sat in front / behind).
Population estimate for perched exc1 episodes: S0 (|peak| >= 3 DOF) is a census, S1 a random sample of the rest; the
share = (S0 count + S1 share x N_rest) / N_all, CI by bootstrap of S1 (4000; S0 fixed).
Usage: python3 lens_eyecheck_eval.py > eyecheck_eval.txt"""

import numpy as np, pandas as pd
from lens_load import OUT

k = pd.read_csv(OUT + 'eyecheck_key.csv')
lab = pd.read_csv(OUT + 'eyecheck_labels.csv')
d = k.merge(lab, on='E')
assert len(d) == len(k) == len(lab)
ref_is = np.where(d.peak_is == 'A', 'B', 'A')
d['verdict'] = np.select(
    [d.sharper == 'cant', d.sharper == 'same', d.sharper == ref_is, d.sharper == d.peak_is],
    ['UNJ', 'SAME', 'AWAY', 'REFOFF'],
    'UNJ',
)
d['dir'] = np.where(d.peak < 0, 'near', 'far')
exp = np.select(
    [
        (d.verdict == 'AWAY') & (d.other == 'FG'),
        (d.verdict == 'AWAY') & (d.other == 'BG'),
        (d.verdict == 'REFOFF') & (d.other == 'FG'),
        (d.verdict == 'REFOFF') & (d.other == 'BG'),
    ],
    ['near', 'far', 'far', 'near'],
    '',
)
d['dir_expected'] = exp
d['dir_ok'] = np.where(exp == '', np.nan, (exp == d.dir).astype(float))
# the object the lens went to (AWAY) or sat on (REFOFF), relative to the bird
d['clutter_obj'] = np.where(d.verdict.isin(['AWAY', 'REFOFF']) & d.other.isin(['FG', 'BG']), d.other, '')
pd.set_option('display.width', 250)
print(
    '== verdict by stratum (S0 census |peak| >= 3 DOF perched; S1 random perched exc1 < 3 DOF; S2 random perched 0.5-1 DOF; S3 random post-takeoff exc1)'
)
print(pd.crosstab(d.stratum, d.verdict, margins=True).to_string())
print('\n== what was sharp in the blurrier frame, by verdict')
print(pd.crosstab(d.verdict, d.other, margins=True).to_string())
print(
    '\n== direction check (tool sign of the peak vs FG / BG by eye):',
    d.dir_ok.value_counts().to_dict(),
    f'-> agreement {np.nanmean(d.dir_ok):.2f} (n {int(d.dir_ok.notna().sum())})',
)
print(
    '\n== tool evidence by verdict (median es_ratio = box es at peak / at ref frames; ring_ratio; bg_rel; held share)'
)
print(
    d.groupby('verdict')
    .agg(
        n=('E', 'size'),
        es_ratio=('es_ratio', 'median'),
        ring_ratio=('ring_ratio', 'median'),
        bg_rel=('bg_rel', 'median'),
        held=('held', 'mean'),
        peak_abs=('peak', lambda v: v.abs().median()),
        bird_moved=('move', lambda v: np.mean(v == 'y')),
    )
    .round(2)
    .to_string()
)
# tool rule: AWAY if es_ratio < 0.9
jd = d[d.verdict.isin(['AWAY', 'SAME', 'REFOFF'])]
tp = ((jd.es_ratio < 0.9) & (jd.verdict == 'AWAY')).sum()
fn_ = ((jd.es_ratio >= 0.9) & (jd.verdict == 'AWAY')).sum()
fp = ((jd.es_ratio < 0.9) & (jd.verdict != 'AWAY')).sum()
tn = ((jd.es_ratio >= 0.9) & (jd.verdict != 'AWAY')).sum()
print(f'\n tool rule es_ratio < 0.9 as "lens left the bird" vs eye AWAY: TP {tp} FN {fn_} FP {fp} TN {tn}')
# population estimate perched exc1
ep = pd.read_csv(OUT + 'episodes.csv')
per = ep.cls.isin(['NT', 'JAY']) | ((ep.cls == 'TO') & (ep.phase == 'pre'))
Nall = int((per & (ep.kind == 'exc1')).sum())
N0 = int((per & (ep.kind == 'exc1') & (ep.peak.abs() >= 3)).sum())
s0 = d[d.stratum == 'S0']
s1 = d[d.stratum == 'S1']
rng = np.random.default_rng(7)
print(
    f'\n== perched exc1 population: {Nall} episodes, {N0} with |peak| >= 3 DOF (census S0 = {len(s0)}), rest {Nall - N0} (sample S1 = {len(s1)})'
)
for v in ('AWAY', 'SAME', 'REFOFF', 'UNJ'):
    est = ((s0.verdict == v).sum() + (s1.verdict == v).mean() * (Nall - N0)) / Nall
    bs = [
        ((s0.verdict == v).sum() + (s1.verdict.values[rng.integers(0, len(s1), len(s1))] == v).mean() * (Nall - N0))
        / Nall
        for _ in range(4000)
    ]
    print(f'  {v:6s} {est:.2f} [{np.quantile(bs, 0.025):.2f}, {np.quantile(bs, 0.975):.2f}]')
jj = pd.concat([s0, s1])
jj = jj[jj.verdict.isin(['AWAY', 'REFOFF'])]
print(
    f'  of the judgeable AWAY / REFOFF perched exc1 episodes (S0 + S1, unweighted, n {len(jj)}): object sharp FG '
    f'{int((jj.other == "FG").sum())}, BG {int((jj.other == "BG").sum())}, none {int((jj.other == "none").sum())}, cant {int((jj.other == "cant").sum())}'
)
print(
    '\n== S0 census (|peak| >= 3 DOF, perched): search-sweep check = AWAY with nothing sharp anywhere in the 1200 px context'
)
print(
    s0[['E', 'B', 'cls', 'phase', 'species', 'peak', 'peak_mm', 'dof_mm', 'verdict', 'other', 'move', 'note']]
    .round(2)
    .to_string(index=False)
)
print('\n== all episodes')
print(
    d[
        [
            'E',
            'stratum',
            'B',
            'cls',
            'phase',
            'kind',
            'species',
            'clutter',
            'area',
            'set',
            'peak',
            'dur_ret' if 'dur_ret' in d else 'ret',
            'held',
            'es_ratio',
            'verdict',
            'other',
            'dir',
            'dir_ok',
            'move',
            'note',
        ]
    ]
    .round(2)
    .to_string(index=False)
)
d.to_csv(OUT + 'eyecheck_eval.csv', index=False)
