"""Validator: fate sample, per-frame box-on-bird curve, KM (all / fly / hop), per-takeoff shares, run bootstrap."""

import numpy as np, pandas as pd
import v_load as V

rng = np.random.default_rng(7)
b, rf, m = V.load()
t = V.fate_sample(b)
w = V.window(t, rf)
fl = V.first_loss(w).merge(
    t[['id', 'B', 'run', 'takeoff_type', 'TS', 'AD', 'ext14', 'spot', 'clutter', 'scene', 'tone', 'fd_m', 'n', 't0']],
    on='id',
)
print('fate sample', len(t), 'runs', t.run.nunique(), 'frames in window', len(w), 'called', int(w.bob.notna().sum()))
print(
    't0 (fate sample) median %.1f IQR %s; frames after t0 incl t0: median %.1f IQR %s'
    % (
        t.t0.median(),
        t.t0.quantile([0.25, 0.75]).values,
        (t.n - t.t0).median(),
        (t.n - t.t0).quantile([0.25, 0.75]).values,
    )
)
cur = w.groupby('rel').bob.agg(['mean', 'count'])
print('per-frame on-bird share by rel:\n', cur.T.round(2).to_string())
for name, sel in [('all', fl.index == fl.index), ('fly', fl.takeoff_type == 'fly'), ('hop', fl.takeoff_type == 'hop')]:
    g = fl[sel]
    S = V.km(g.lost, g.tfl)
    med = next((k for k, s in enumerate(S) if s <= 0.5), None)
    print(
        'KM %-4s n %2d: ' % (name, len(g))
        + ' '.join('S%d=%.2f' % (k, S[k]) for k in [0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 14])
        + '  median first loss frame %s; lost in window %d' % (med, g.lost.sum())
    )
print(
    'never lost in window: %d (fly %d, hop %d, unclear-type %d)'
    % (
        (fl.lost == 0).sum(),
        ((fl.lost == 0) & (fl.takeoff_type == 'fly')).sum(),
        ((fl.lost == 0) & (fl.takeoff_type == 'hop')).sum(),
        ((fl.lost == 0) & (fl.takeoff_type == 'unclear')).sum(),
    )
)
print(
    'hops never lost: %d/%d = %.2f; hops never lost with >= 10 called frames: %d/%d'
    % (
        ((fl.lost == 0) & (fl.takeoff_type == 'hop')).sum(),
        (fl.takeoff_type == 'hop').sum(),
        ((fl.lost == 0) & (fl.takeoff_type == 'hop')).sum() / (fl.takeoff_type == 'hop').sum(),
        ((fl.lost == 0) & (fl.takeoff_type == 'hop') & (fl.ncall >= 10)).sum(),
        ((fl.takeoff_type == 'hop') & (fl.ncall >= 10)).sum(),
    )
)
print(
    'censoring: called frames per takeoff median %.0f IQR %s; never-lost takeoffs: called frames median %.0f, min %d'
    % (
        fl.ncall.median(),
        fl.ncall.quantile([0.25, 0.75]).values,
        fl[fl.lost == 0].ncall.median(),
        fl[fl.lost == 0].ncall.min(),
    )
)


def runboot(df, col, n=4000):
    runs = df.run.unique()
    v = []
    for _ in range(n):
        rs = rng.choice(runs, len(runs))
        v.append(pd.concat([df[df.run == r] for r in rs])[col].mean())
    return np.percentile(v, [2.5, 97.5])


print(
    'per-takeoff share: mean %.3f %s (run bootstrap), median %.2f, at 1.0: %d, <= 0.2: %d'
    % (
        fl.share.mean(),
        runboot(fl, 'share').round(2),
        fl.share.median(),
        (fl.share == 1).sum(),
        (fl.share <= 0.2).sum(),
    )
)
for ty in ['fly', 'hop']:
    g = fl[fl.takeoff_type == ty]
    print('  %s n %d share %.2f %s' % (ty, len(g), g.share.mean(), runboot(g, 'share').round(2)))
# sensitivity: unclear takeoffs with t0 and pre yes
t2 = b[(b.takeoff.isin(['yes', 'unclear'])) & (b.t0 >= 1) & (b.af_on_bird_pre == 'yes')].copy()
t2['t0'] = t2.t0.astype(int)
f2 = V.first_loss(V.window(t2, rf))
print('with unclear takeoffs: n %d share %.2f S14 %.2f' % (len(f2), f2.share.mean(), V.km(f2.lost, f2.tfl)[14]))
t3 = b[(b.takeoff == 'yes') & (b.t0 >= 1)].copy()
t3['t0'] = t3.t0.astype(int)
f3 = V.first_loss(V.window(t3, rf))
print('all t0>=1 regardless of pre: n %d share %.2f S14 %.2f' % (len(f3), f3.share.mean(), V.km(f3.lost, f3.tfl)[14]))
# recovery after the first loss
rec = []
for i, g in w.groupby('id'):
    r = fl[fl.id == i].iloc[0]
    if not r.lost:
        continue
    after = g[(g.rel > r.tfl) & g.bob.notna()]
    rec.append(
        dict(
            id=i,
            any_back=int((after.bob == 1).any()),
            last_on=int(len(after) > 0 and after.sort_values('rel').bob.iloc[-1] == 1),
            at14=int(((after.rel == 14) & (after.bob == 1)).any()),
            has14=int((after.rel == 14).any()),
            nafter=len(after),
        )
    )
rec = pd.DataFrame(rec)
print(
    'lost takeoffs %d: later on-bird frame %d; last called frame on bird %d; on bird at t0+14 %d (of %d with a t0+14 call)'
    % (len(rec), rec.any_back.sum(), rec.last_on.sum(), rec.at14.sum(), rec.has14.sum())
)
fl.to_csv('keyed/v_fate_takeoffs.csv', index=False)
