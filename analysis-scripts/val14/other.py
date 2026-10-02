"""V13 rule (own code) on batches 10-13: stall by order in batch (warm-up?) and darts by A/D."""

import sys

sys.path.insert(0, '.')
from core import *

out = []
for b in ['batch10', 'batch11', 'batch12', 'batch13']:
    d = takeoffs(b)
    for tk, s in d.groupby('takeoff'):
        s = s.sort_values(['ts', 'file'])
        fl = flight(s)
        x = dict(
            b=b,
            tk=tk,
            t0=s.ts.min(),
            ad=s.AFAccelDecelTracking.iloc[0],
            sc=int(s.scen.iloc[0]),
            ts_=s.AFTrackingSensitivity.iloc[0],
            case=s.ServoAFCharacteristics.iloc[0],
            fn=s.fnum.iloc[0],
        )
        if len(fl) < 8:
            continue
        t = fl.t_ms.values / 1000
        zh = fl.z_head_mm.values
        ok = np.isfinite(zh)
        if ok.sum() < 5:
            continue
        zhi = np.interp(t, t[ok], zh[ok])
        v = vel2(t, zhi)
        e = np.sign(v) * (fl.z_focus_mm.values - zhi)
        on = (fl.af_overlap.fillna(0).values >= 0.25) & (fl.af_frozen.values != 1)
        m = on & (np.abs(v) > 50) & (e <= -40) & (fl.focus_state.values == 'ok')
        u = fl.focus_u.values
        m2 = m & ~(u >= 0.94)  # strict: exclude near-clipped 'ok' (bug) stills
        x['len'] = len(runs(m))
        x['len_strict'] = len(runs(m2))
        out.append(x)
O = pd.DataFrame(out).sort_values(['b', 't0'])
O['ord'] = O.groupby('b').cumcount()
O['y'] = O.len >= 5
O['ys'] = O.len_strict >= 5
O.to_pickle('b10_13.pkl')
print(O.groupby('b').agg(n=('y', 'size'), stalls=('y', 'sum'), strict=('ys', 'sum')))
print('first 5 of batch:', O[O.ord < 5].groupby('b').y.agg(['sum', 'size']).to_dict())
print(
    'first 5 overall %d/%d, rest %d/%d'
    % (O[O.ord < 5].y.sum(), (O.ord < 5).sum(), O[O.ord >= 5].y.sum(), (O.ord >= 5).sum())
)
print(
    'first 10 overall %d/%d, rest %d/%d'
    % (O[O.ord < 10].y.sum(), (O.ord < 10).sum(), O[O.ord >= 10].y.sum(), (O.ord >= 10).sum())
)
print(O[O.ord < 6][['b', 'tk', 'ad', 'sc', 'fn', 'len', 'y']].to_string())
dd = O[O.sc == 14]
print('darts by batch x ad:')
print(dd.groupby(['b', 'ad']).y.agg(['sum', 'size']))
print('b13 strict vs loose:', O[O.b == 'batch13'].groupby('ad')[['y', 'ys']].sum())
print(O[O.b == 'batch13'].groupby(['ts_', 'case']).size())
