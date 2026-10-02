import sys

sys.path.insert(0, '.')
from core import *
from st import *

d = takeoffs('batch13')
out = []
for tk, s in d.groupby('takeoff'):
    s = s.sort_values(['ts', 'file'])
    fl = flight(s)
    if len(fl) < 8:
        continue
    t = fl.t_ms.values / 1000
    zh = fl.z_head_mm.values
    ok = np.isfinite(zh)
    zhi = np.interp(t, t[ok], zh[ok])
    v = vel2(t, zhi)
    e = np.sign(v) * (fl.z_focus_mm.values - zhi)
    on = (fl.af_overlap.fillna(0).values >= 0.25) & (fl.af_frozen.values != 1)
    fs = fl.focus_state.values
    u = fl.focus_u.values
    near = (fs == 'ok') & (u >= 0.94)
    far = fs == 'edge'
    base = on & (np.abs(v) > 50) & (e <= -40)
    okS = (fs == 'ok') & ~near
    V = dict(v13=base & (fs == 'ok'), strict=base & okS, floor=base & (okS | (near & (v > 0)) | (far & (v < 0))))
    x = dict(tk=tk, file=fl.file.iloc[0], ad=int(s.AFAccelDecelTracking.iloc[0]), sc=int(s.scen.iloc[0]))
    for k, m in V.items():
        x[k] = len(runs(m))
    out.append(x)
O = pd.DataFrame(out)
for k in ['v13', 'strict', 'floor']:
    O['y'] = O[k] >= 5
    print(
        k,
        O.groupby('ad').y.agg(['sum', 'size']).to_dict(),
        'darts',
        O[O.sc == 14].groupby('ad').y.agg(['sum', 'size']).to_dict(),
    )
print(O[(O.v13 >= 5) | (O.floor >= 5)])
