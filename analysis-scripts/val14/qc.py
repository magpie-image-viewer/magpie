import sys

sys.path.insert(0, '.')
from core import *

d = takeoffs(merge={'47': '45'})
s = d[d.takeoff == '11'].sort_values(['ts', 'file'])
print('tk11 t_ms seq:', s.t_ms.astype(int).tolist())
print('tk11 z_head:', s.z_head_mm.round().tolist()[:60])
# camera-time axis evaluation of tk11
fl = s[(s.bird_in == 1)]
t = (fl.ts - fl.ts.iloc[0]).dt.total_seconds().values
zh = fl.z_head_mm.values
ok = np.isfinite(zh)
zhi = np.interp(t, t[ok], zh[ok])
v = vel2(t, zhi)
e = np.sign(v) * (fl.z_focus_mm.values - zhi)
on = (fl.af_overlap.fillna(0).values >= 0.25) & (fl.af_frozen.values != 1)
m = on & (np.abs(v) > 50) & (e <= -40) & (fl.focus_state.values == 'ok')
print('tk11 cam-time longest run', len(runs(m)), 'n', len(fl), ' e:', np.round(e).tolist())
# merged 45: t_ms continuity
s = d[d.takeoff == '45'].sort_values(['ts', 'file'])
print('tk45 merged t_ms around join:', s.t_ms.astype(int).tolist()[30:45], s.file.tolist()[36:42])
r = raw()
print(
    r[r.file.isin(['R52_3918.CR3', 'R52_3919.CR3', 'R52_3920.CR3'])][
        ['file', 'status', 'code_fmt', 't_ms', 'takeoff', 'rep', 'scen']
    ]
)
