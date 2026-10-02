import pandas as pd, numpy as np
from rev import load

E = pd.read_pickle('rev14b.pkl')
df = load('batch14')
fl = df[(df.t_ms >= 0) & (df.bird_in == 1)]
g2 = dict(tuple(fl.groupby('takeoff')))
print('overall focus_state in flight:', fl.focus_state.value_counts().to_dict())
print(
    'edge stills focus_u range:',
    fl[fl.focus_state == 'edge'].focus_u.describe()[['min', '50%', 'max']].round(3).to_dict()
    if 'focus_u' in fl
    else '',
)
for kind in ['near', 'far']:
    for ad in (-2, 2):
        st = []
        for _, e in E[(E.kind == kind) & (E.AD == ad)].iterrows():
            g = g2[e.takeoff]
            dt = g.t_ms - e.t_turn
            w = g[(dt >= -100) & (dt <= 400)]
            st += list(w.focus_state)
        s = pd.Series(st).value_counts(normalize=True).round(3).to_dict()
        print(kind, ad, s)
# screen x of near turn points
print('near-turn z_head range', E[E.kind == 'near'].zh.describe()[['min', '50%', 'max']].round(0).to_dict())
ok = fl[fl.focus_state == 'ok']
print(
    'ok stills: z_focus min/1%:',
    ok.z_focus_mm.min(),
    ok.z_focus_mm.quantile(0.01),
    ' z_head 1%:',
    fl.z_head_mm.quantile(0.01),
)
