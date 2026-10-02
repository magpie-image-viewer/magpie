"""Validator: detection (F-B1), frame-0 box, flicker (F-B7), perched phases; own burst split of all 7,389 frames."""

import numpy as np, pandas as pd
import v_load as V

rng = np.random.default_rng(5)
b, rf, m = V.load()
f = pd.read_csv(V.REPO + 'field/park1/frames.csv', low_memory=False).rename(columns={'File': 'file'})
f = f.sort_values('ts').reset_index(drop=True)
f['Ball'] = (f.ts.diff() > 1.0).cumsum()
g = f.groupby('Ball')
wat = g.WholeAreaTracking.agg(lambda x: set(x))
print(
    'bursts (gap > 1 s): %d; WAT-off-only %d; mixed %d'
    % (f.Ball.nunique(), sum(v == {'Off'} for v in wat), sum(len(v) > 1 for v in wat))
)
won = f[f.Ball.map(lambda x: wat[x] == {'On'})].copy()
won['hb'] = won.af_mode.eq('single') & won.af_boxes.map(V.parse_box).notna()
nb = won.groupby('Ball').size()
print('WAT-on bursts %d: >=10 frames %d, short %d' % (len(nb), (nb >= 10).sum(), (nb < 10).sum()))
first = won.groupby('Ball').hb.first()
print('subject box in first saved frame: %d/%d' % (first.sum(), len(first)))
# map rated bursts
km = m[['dir', 'file', 'B', 'j']]
x = m.merge(b[['B', 'takeoff', 't0', 'af_on_bird_pre', 'run']], on='B')
x['hb'] = x.has_box
x['phase'] = np.where(
    x.takeoff == 'no',
    'NT',
    np.where(
        x.t0.notna() & (x.j < x.t0),
        'pre',
        np.where(x.t0.notna() & (x.j <= x.t0 + 14), 'post', np.where(x.t0.notna(), 'late', 'other')),
    ),
)


def two_stage(d, col, n=3000):
    runs = d.run.unique()
    per = d.groupby(['run', 'B'])[col].mean().reset_index()
    v = []
    for _ in range(n):
        rs = rng.choice(runs, len(runs))
        vv = []
        for r in rs:
            q = per[per.run == r][col].values
            vv.append(rng.choice(q, len(q)))
        v.append(np.concatenate(vv).mean())
    return per[col].mean(), np.percentile(v, [2.5, 97.5])


nt = x[x.phase == 'NT']
print('no-takeoff bursts %d, frames %d: subject box %.3f %s' % (nt.B.nunique(), len(nt), *two_stage(nt, 'hb')))
fs = V.fate_sample(b)
pre = x[(x.phase == 'pre') & x.B.isin(fs.B)]
print(
    'pre-t0 (fate sample) bursts %d frames %d: subject box %.3f %s' % (pre.B.nunique(), len(pre), *two_stage(pre, 'hb'))
)
post = x[(x.phase == 'post') & x.B.isin(fs.B)]
print(
    't0..t0+14 (fate sample) bursts %d frames %d: subject box %.3f %s'
    % (post.B.nunique(), len(post), *two_stage(post, 'hb'))
)
# flicker: head<->body change between consecutive single-box frames <= 45 ms apart; pooled events / pair-seconds
x = x.sort_values(['B', 'j'])
x['dt'] = x.groupby('B').ts.diff()
x['prev_sq'] = x.groupby('B').square.shift()
x['prev_hb'] = x.groupby('B').hb.shift()
pair = x.hb & (x.prev_hb == True) & (x.dt <= 0.045)
x['flip'] = pair & (x.square != x.prev_sq)
x['pair'] = pair


def rate(d, n=3000):
    per = (
        d.groupby(['run', 'B'])
        .agg(ev=('flip', 'sum'), T=('dt', lambda s: s[d.loc[s.index, 'pair']].sum()))
        .reset_index()
    )
    obs = per.ev.sum() / per['T'].sum()
    runs = per.run.unique()
    v = []
    for _ in range(n):
        rs = rng.choice(runs, len(runs))
        q = pd.concat([per[per.run == r].sample(frac=1, replace=True, random_state=int(rng.integers(1e9))) for r in rs])
        v.append(q.ev.sum() / q['T'].sum())
    return obs, np.percentile(v, [2.5, 97.5]), int(per.ev.sum()), per['T'].sum()


print('flicker no-takeoff: %.2f/s %s (%d flips / %.1f s)' % rate(x[x.phase == 'NT']))
print('flicker pre-t0 (fate): %.2f/s %s (%d / %.1f s)' % rate(x[(x.phase == 'pre') & x.B.isin(fs.B)]))
# flight with box on bird in both frames (rater), t0..t0+14 of fate sample
y = rf.merge(fs[['id', 't0']], on='id')
y['rel'] = y.j - y.t0
x2 = x.merge(y[['B', 'j', 'bob', 'rel']], on=['B', 'j'], how='left')
x2['prev_bob'] = x2.groupby('B').bob.shift()
fl = x2[(x2.rel >= 0) & (x2.rel <= 14) & (x2.bob == 1) & (x2.prev_bob == 1)]
d = fl[fl.pair]
print(
    'flicker in flight, box on bird both frames: %.2f/s (%d flips / %.1f s, %d pairs, %d takeoffs)'
    % (d.flip.sum() / d.dt.sum(), d.flip.sum(), d.dt.sum(), len(d), d.B.nunique())
)
d2 = x2[(x2.rel >= 1) & (x2.rel <= 14) & (x2.bob == 1) & (x2.prev_bob == 1) & x2.pair]
print('  same, pairs fully after t0 (rel >= 1): %.2f/s' % (d2.flip.sum() / d2.dt.sum()))
print(
    'square share of single boxes: NT %.2f, pre %.2f, post %.2f (frame-pooled)'
    % (
        x[(x.phase == 'NT') & x.hb].square.mean(),
        x[(x.phase == 'pre') & x.hb & x.B.isin(fs.B)].square.mean(),
        x[(x.phase == 'post') & x.hb & x.B.isin(fs.B)].square.mean(),
    )
)
# dt distribution in the takeoff window (frame = 33 ms?)
w = x[(x.phase == 'post') & x.B.isin(fs.B)]
print(
    'dt in t0..t0+14 (ms): median %.0f; share <= 45 ms %.3f; > 70 ms (segment gaps) %d frames in %d takeoffs'
    % (w.dt.median() * 1000, (w.dt <= 0.045).mean(), (w.dt > 0.07).sum(), w[w.dt > 0.07].B.nunique())
)
x.to_pickle('keyed/v_frames.pkl')
