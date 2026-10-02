import pandas as pd, numpy as np
from rev import load, events
from fb import metrics

for b in ['batch10', 'batch11', 'batch12', 'batch13', 'batch14']:
    df = load(b)
    E = events(df)
    ntk = df[df.t_ms >= 0].groupby('scen').takeoff.nunique()
    ne = E[E.kind == 'near'].groupby('scen').size()
    turn = df.screen_turn.median()
    print(
        b,
        f'turn {turn:.1f}',
        'near-turn events per takeoff by type:',
        {int(s): f'{ne.get(s, 0)}/{ntk[s]}={ne.get(s, 0) / ntk[s]:.2f}' for s in ntk.index},
    )
M = metrics('batch14')
print(
    'batch14 per-event SD fh_100_400:',
    M.fh_100_400.std().round(1),
    ' per-takeoff SD:',
    M.groupby('takeoff').fh_100_400.mean().std().round(1),
)
# within-takeoff correlation for takeoffs with >=2 events
g = M.groupby('takeoff').fh_100_400
print('takeoffs with >=2 near events:', (g.size() >= 2).sum())
