"""Validator: run-cluster bootstrap CIs for KM points; t0 +-1 sensitivity; per-run spread."""

import numpy as np, pandas as pd
import v_load as V

rng = np.random.default_rng(13)
b, rf, m = V.load()
t = V.fate_sample(b)


def fl_for(t, shift=0):
    tt = t.copy()
    tt['t0'] = tt.t0 + shift
    return V.first_loss(V.window(tt, rf)).merge(t[['id', 'run', 'takeoff_type']], on='id')


def med(S):
    return next((k for k, s in enumerate(S) if s <= 0.5), 99)


fl = fl_for(t)
runs = fl.run.unique()
for name, sel in [('all', slice(None)), ('fly', fl.takeoff_type == 'fly'), ('hop', fl.takeoff_type == 'hop')]:
    g = fl[sel] if name != 'all' else fl
    S = V.km(g.lost, g.tfl)
    BS = []
    MD = []
    for _ in range(3000):
        rs = rng.choice(g.run.unique(), g.run.nunique())
        q = pd.concat([g[g.run == r] for r in rs])
        s = V.km(q.lost, q.tfl)
        BS.append(s)
        MD.append(med(s))
    BS = np.array(BS)
    ci = lambda k: np.percentile(BS[:, k], [2.5, 97.5])
    print(
        '%-3s n %d runs %d: S3 %.2f %s  S5 %.2f %s  S10 %.2f %s  S14 %.2f %s  median frame %s [%s, %s]'
        % (
            name,
            len(g),
            g.run.nunique(),
            S[3],
            ci(3).round(2),
            S[5],
            ci(5).round(2),
            S[10],
            ci(10).round(2),
            S[14],
            ci(14).round(2),
            med(S),
            *np.percentile(MD, [2.5, 97.5]),
        )
    )
print('\nt0 shift sensitivity (same 85 takeoffs, origin moved):')
for sh in [-1, 0, 1]:
    f = fl_for(t, sh)
    for ty in ['all', 'fly']:
        g = f if ty == 'all' else f[f.takeoff_type == 'fly']
        S = V.km(g.lost, g.tfl)
        print('  shift %+d %-3s S0 %.2f S3 %.2f S5 %.2f S10 %.2f median %s' % (sh, ty, S[0], S[3], S[5], S[10], med(S)))
# per-run KM medians / shares
print('\nper run: n, share mean, lost in window')
print(
    fl.merge(t[['id', 'set']], on='id')
    .groupby('run')
    .agg(
        n=('id', 'size'),
        share=('share', 'mean'),
        lost=('lost', 'mean'),
        fly=('takeoff_type', lambda x: (x == 'fly').mean()),
    )
    .round(2)
    .to_string()
)
