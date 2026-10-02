"""Perched baseline §6.8: sensitivities of E1, E3 and the four main tests.
Variants (rules fixed in rules.py before any outcome by group; rater notes from the coordinator):
  cal 'each'   calibration bursts: only raters with >= 2 judged enter the mean
  S-sess       drop pass-A order 1 of every rater (rated by a first agent session; orders 2+ and pass B by a second)
  S-noQ3       drop Q3 (pass A; Q3 said it cross-checked with a gradient-sharpness measure); calibration = Q1, Q2, Q4.
               S-noQ3-all also drops Q3's pass-B ratings
  S-amb        drop the 4 target-ambiguous bursts (rules.py rule 1)
  S-fb1/S-fb2  judged heads seen from behind (strict / broad note patterns) become cant_judge
Usage: python3 sens.py > sens.txt
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys
import numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.RAWS}/park1-work/perched/analysis')
import common as C
import ctests as T

pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 40)
L0, kb = C.load()
V = {
    'declared': (L0, 'mean_n'),
    "cal 'each'": (L0, 'each'),
    'S-sess (drop order 1)': (L0[L0.session == 2], 'mean_n'),
    'S-noQ3 (pass A)': (L0[~((L0.rater == 'Q3') & (L0.ps == 'A'))], 'mean_n'),
    'S-noQ3-all (A + B)': (L0[L0.rater != 'Q3'], 'mean_n'),
    'S-amb (drop 4 bursts)': (L0[~L0.ambig], 'mean_n'),
    'S-fb1 (strict)': (C.as_cant(L0, 'fb1'), 'mean_n'),
    'S-fb2 (broad)': (C.as_cant(L0, 'fb2'), 'mean_n'),
}
rows = []
for lab, (L, rule) in V.items():
    b = C.burst_p(L[L.e1], kb, cal_rule=rule)
    ba = C.burst_p(L[L['all']], kb, cal_rule=rule)
    S1, Soff = C.image_s(L[L.e1]), C.image_s(L[L.off])
    R = T.tests(b)
    rows.append(
        {
            'variant': lab,
            'bursts': len(b),
            'runs': b.run.nunique(),
            'E1 mean p_b': b.p.mean(),
            'E1 CI': C.ci0(C.boot_mean(b.p)),
            'E1 pooled': S1.s.mean(),
            'E1-all mean': ba.p.mean(),
            'E3 off-on': Soff.s.mean() - S1.s.mean(),
            'E3 CI': C.ci(C.boot_pooled_diff(Soff, S1, paired=True)),
            'C2 est': R['C2']['est'],
            'C2 p': R['C2']['p'],
            'C3 rho': R['C3']['est'],
            'C3 p': R['C3']['p'],
            'C4 rho': R['C4']['est'],
            'C4 p': R['C4']['p'],
            'C5 run': R['C5']['run_diff'],
            'C5 p': R['C5']['p'],
            'C5 burst': R['C5']['est'],
            'Holm min': min(R[k]['holm'] for k in ('C2', 'C3', 'C4', 'C5')),
        }
    )
    print(f'done {lab}', file=sys.stderr)
Tt = pd.DataFrame(rows).set_index('variant')
print('Sensitivities (E1 = pass-A subject-box images; tests on E1 per-burst shares; p = declared tests)')
print(Tt.round(3).to_string())

# what the from-behind reclassification removes, by rater
print('\nJudged pass-A E1 rows flagged as seen from behind, by rater (share of that rater\'s judged E1 rows):')
e = L0[L0.e1 & L0.judged]
t = e.groupby('rater').agg(
    judged=('id', 'size'),
    fb1=('fb1', 'sum'),
    fb2=('fb2', 'sum'),
    sharp_fb1=('sharp', lambda v: v[e.loc[v.index, 'fb1']].mean()),
    sharp_fb2=('sharp', lambda v: v[e.loc[v.index, 'fb2']].mean()),
    sharp_rest=('sharp', lambda v: v[~e.loc[v.index, 'fb2']].mean()),
)
t['fb1 share'] = t.fb1 / t.judged
t['fb2 share'] = t.fb2 / t.judged
print(t.round(3).to_string())
print(
    f'all raters: FB1 {int(e.fb1.sum())} rows sharp {e[e.fb1].sharp.mean():.3f}; FB2 {int(e.fb2.sum())} rows sharp '
    f'{e[e.fb2].sharp.mean():.3f}; unflagged sharp {e[~e.fb2].sharp.mean():.3f}'
)
print(
    'pass-A cant_judge/from_behind rows by rater (E1 rows):',
    L0[L0.e1 & (L0.reason == 'from_behind')].groupby('rater').size().to_dict(),
)
# E1 by rater under the from-behind variants (non-calibration bursts)
for lab in ['declared', 'S-fb1 (strict)', 'S-fb2 (broad)']:
    L, _ = V[lab]
    b = C.burst_p(L[L.e1], kb)
    print(f'  {lab}: E1 by list rater (non-cal) ' + str(b[b.cal == 0].groupby('lrater').p.mean().round(3).to_dict()))
# ambiguity: what the 4 bursts contribute (no per-burst values printed)
b = C.burst_p(L0[L0.e1], kb, keep_all=True)
q = b[b.id.isin(C.AMBIG)]
print(
    f'\nS-amb: the 4 flagged bursts: {int(q.ok.sum())} enter E1 main (>= 2 judged), '
    f'{int(C.image_s(L0[L0.e1 & L0.ambig]).shape[0])} judged E1 images; pass-B rescues among them: '
    f'{int(((L0.kind == "rescue") & L0.ambig).sum())}'
)
# rater sessions: which bursts are order 1 (non-calibration?)
o1 = L0[(L0.ps == 'A') & (L0.order == 1)]
print(
    f'S-sess: order-1 bursts {o1.id.nunique()} (calibration among them: {int(o1.drop_duplicates("id").cal.sum())}); '
    f'their E1 judged images {int(C.image_s(o1[o1.e1]).shape[0])}'
)
