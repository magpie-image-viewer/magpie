"""Why batch 7 (F13) and batch 15 differ.  Batch 7 TS twig series = takeoffs 1-14 (TS -2), 66-81 (TS 0 with twigs),
93-107 (TS +2), A/D 0, all five takeoff types, shot in TS order.  Batch 15 = flights 5-84 (TS -2 / +2 interleaved,
slow + medium only).  Same definitions (lib15) for both.
usage: python3 b7cmp15.py > b7cmp15.txt"""

import sys, json
import numpy as np, pandas as pd

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *

B7_TWIG = set(range(1, 15)) | set(range(66, 82)) | set(range(93, 108))


def cache_bs(batch):
    c = json.load(open(f'{BASE}/cr3/{batch}/bird_cache.json'))
    out = {}
    for v in c.values():
        dd = v.get('_d') or {}
        out[v['file']] = dd.get('bs', np.nan)
    return out


def per_takeoff(d, t, label):
    R = []
    bs = cache_bs(d.batch.iloc[0])
    for _, r in t.iterrows():
        S0 = d[d.takeoff == r.takeoff]
        s = flight(S0)
        per = S0[S0.t_ms < 0].sort_values('t_ms')
        cs = crossings(S0)
        c = next((x for x in cs if x['eligible']), None)
        rec = dict(
            set=label,
            flight=r.flight,
            takeoff=r.takeoff,
            TS=r.TS,
            scen=r.scen,
            zh=r.zh,
            dof=r.dof,
            turn=r.turn,
            asp=r.asp,
            speed=r.speed,
            ncross=len(cs),
            elig=c is not None,
            bs=np.nanmedian([bs.get(f, np.nan) for f in S0.file]),
            bird_px_rel=(s[(s.t_ms >= 0) & (s.t_ms < 150)].bird_px / s.img_w).median() * 1000 if len(s) else np.nan,
        )
        # perched state (pre-capture stills)
        pc = per[per.bird == 1]
        rec['per_n'] = len(pc)
        rec['per_head'] = pc[pc.on_s]['head'].mean() if pc.on_s.any() else np.nan
        rec['per_multi'] = (pc.af_mode == 'multi').mean() if len(pc) else np.nan
        rec['per_on'] = pc.on_s.mean() if len(pc) else np.nan
        # perched box jitter (centre movement per still, in body heights), single boxes only
        sb = pc[pc.af_mode == 'single'].copy()
        if len(sb) >= 3:
            xy = np.array(
                [
                    [(float(a) + float(c_)) / 2 for a, c_ in [(b.split(',')[0], b.split(',')[2])]]
                    + [(float(b.split(',')[1]) + float(b.split(',')[3])) / 2]
                    for b in sb.af_boxes
                ]
            )
            rec['per_jit'] = np.median(np.hypot(*np.diff(xy, axis=0).T) / sb.bird_px.values[1:])
        else:
            rec['per_jit'] = np.nan
        if c is not None:
            i, j = c['i'], c['j']
            pre, clr = s.iloc[i - 1], s.iloc[j]
            after = s.iloc[j:]
            rec.update(
                t_start=c['t_start'],
                t_clear=c['t_clear'],
                n_occ=c['n_occ'],
                max_occl=c['max_occl'],
                mean_occl=c['mean_occl'],
                during_on=c['during_on'],
                held=float(c['held']),
                k=c['k'],
                pre_lag=pre.af_lag_ms,
                pre_rel=pre.af_box_rel,
                pre_head=float(pre['head']),
                pre_ov=pre.af_overlap,
                clr_frozen=float(clr.af_frozen == 1),
                clr_multi=float(clr.af_mode == 'multi'),
                clr_ov=clr.af_overlap,
                clr_rel=clr.af_box_rel,
                lost_for_good=float(not after.on_s.any()),
                back2=float(after.iloc[:3].on_s.any()),  # on at the clear still or one of the next two
                frozen_after=float((after.iloc[:4].af_frozen == 1).any()),
            )
            # head-box share of on-bird stills before the crossing (flight stills) and 0-150 ms after clearing
            b4 = s.iloc[:i]
            af = s[(s.t_ms >= c['t_clear']) & (s.t_ms < c['t_clear'] + 150)]
            rec['head_before'] = b4[b4.on_s]['head'].mean() if b4.on_s.any() else np.nan
            rec['head_after'] = af[af.on_s]['head'].mean() if af.on_s.any() else np.nan
            rec['on_after'] = af.on_s.mean() if len(af) else np.nan
            rec['lag_before'] = b4[(b4.t_ms >= 100) & b4.on_s].af_lag_ms.median()
        R.append(rec)
    return pd.DataFrame(R)


d7 = load('batch7')
t7 = takeoff_table(d7)
t7 = t7[t7.takeoff.isin(B7_TWIG)]
T7 = per_takeoff(d7, t7, 'b7')
d15 = load('batch15')
t15 = takeoff_table(d15)
t15 = t15[t15.flight > 4]
T15 = per_takeoff(d15, t15, 'b15')
T = pd.concat([T7, T15])
T.to_csv(f'{SP}/b7cmp15.csv', index=False)

# reproduce af_compare's batch-7 all-crossing numbers with the loose definition
print('=== check: batch 7 all eligible crossings, af_compare definition (overlap only) ===')
for ts in (-2, 0, 2):
    n = k = 0
    for tk in t7[t7.TS == ts].takeoff:
        for c in crossings(d7[d7.takeoff == tk], on='on_l'):
            if c['eligible']:
                n += 1
                k += c['held']
    print(f'  TS {ts:+d}: kept {k}/{n}')

print('\n=== first eligible crossing per takeoff, strict definition ===')
for (st, ts), g in T.groupby(['set', 'TS']):
    E = g[g.elig]
    parts = []
    for sc in sorted(g.scen.unique()):
        e = E[E.scen == sc]
        parts.append(f'{TYPE[sc]} {int(e.held.sum())}/{len(e)} (of {int((g.scen == sc).sum())})')
    print(f'  {st:3} TS {ts:+.0f}: all {int(E.held.sum())}/{len(E)}   ' + ';  '.join(parts))

cols = [
    't_start',
    't_clear',
    'n_occ',
    'max_occl',
    'mean_occl',
    'during_on',
    'pre_lag',
    'pre_rel',
    'pre_head',
    'pre_ov',
    'lag_before',
    'head_before',
    'head_after',
    'on_after',
    'held',
    'lost_for_good',
    'back2',
    'clr_frozen',
    'frozen_after',
    'zh',
    'dof',
    'turn',
    'asp',
    'speed',
    'bs',
    'bird_px_rel',
    'per_n',
    'per_head',
    'per_multi',
    'per_jit',
]
print('\n=== first eligible crossing, slow + medium only: medians (shares as means) per set x TS x type ===')
pd.set_option('display.width', 300)
pd.set_option('display.max_columns', 60)
S = T[T.elig & T.scen.isin([1, 2])]
agg = {
    c: (
        'mean'
        if c in ('held', 'lost_for_good', 'back2', 'clr_frozen', 'frozen_after', 'pre_head', 'during_on')
        else 'median'
    )
    for c in cols
}
G = S.groupby(['set', 'scen', 'TS']).agg({**agg, 'flight': 'size'}).rename(columns={'flight': 'n'})
print(G.T.round(3).to_string())
print('\n=== all types, first eligible crossing (batch 7 incl. fast / looks-away): per set x TS ===')
G2 = T[T.elig].groupby(['set', 'TS']).agg({**agg, 'flight': 'size'}).rename(columns={'flight': 'n'})
print(G2.T.round(3).to_string())

print('\n=== batch 7 TS series takeoff by takeoff (time order) ===')
for x in T7.sort_values('flight').itertuples():
    print(
        f'  tk {x.takeoff:3d} TS {x.TS:+.0f} {TYPE[x.scen]:10} z {x.zh:5.0f} turn {x.turn:6.1f} bs {x.bs:.3f} '
        + (
            f'cross {x.t_start:.0f}-{x.t_clear:.0f} occ {x.max_occl:.2f} n {x.n_occ:.0f} pre lag {x.pre_lag} rel {x.pre_rel:.2f} '
            f'held {x.held:.0f} lost4good {x.lost_for_good:.0f} clr_frozen {x.clr_frozen:.0f} head b/a {x.head_before:.2f}/{x.head_after}'
            if x.elig
            else 'no eligible crossing'
        )
        + f'  perched head {x.per_head:.2f} multi {x.per_multi:.2f} jit {x.per_jit:.3f}'
    )
