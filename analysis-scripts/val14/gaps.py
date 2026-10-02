"""Do stall runs bridge dropped stills? Variants: camera-time axis keeping all stills; dropped/bird-out stills break runs."""

import sys

sys.path.insert(0, '.')
from core import *
from st import *

d = takeoffs(merge={'47': '45'})
T = pd.read_pickle('tk14.pkl').set_index('takeoff')
res = []
for tk, s in d.groupby('takeoff'):
    if tk == '11':
        continue
    s = s.sort_values(['ts', 'file']).reset_index(drop=True)
    s = s[s.t_ms >= 0].reset_index(drop=True)
    x = dict(takeoff=tk)
    for mode in ['drop_brk', 'cam', 'cam_brk']:
        if mode == 'drop_brk':
            keep = []
            last = -1
            for t_ in s.t_ms.values:
                keep.append(t_ > last)
                last = t_ if t_ > last else last
            keep = np.array(keep) & (s.bird_in.values == 1)
            fl = s
            tt = s.t_ms.values / 1000.0
            valid = keep
        else:
            fl = s
            tt = (s.ts - s.ts.iloc[0]).dt.total_seconds().values + s.t_ms.iloc[0] / 1000
            valid = s.bird_in.values == 1
        zh = fl.z_head_mm.values
        ok = np.isfinite(zh) & valid
        # interpolate using valid stills; for drop mode, time of dropped stills unknown -> they break
        if mode == 'drop_brk':
            ti = tt.copy()
            ti[~valid] = np.nan
            zhi = np.full(len(fl), np.nan)
            vv = np.full(len(fl), np.nan)
            idx = np.where(valid)[0]
            zz = np.interp(tt[idx], tt[idx][np.isfinite(zh[idx])], zh[idx][np.isfinite(zh[idx])])
            zhi[idx] = zz
            vv[idx] = vel2(tt[idx], zz)
        else:
            idx = np.where(valid)[0]
            zhi = np.full(len(fl), np.nan)
            vv = np.full(len(fl), np.nan)
            zz = np.interp(tt[idx], tt[idx][np.isfinite(zh[idx])], zh[idx][np.isfinite(zh[idx])])
            zhi[idx] = zz
            vv[idx] = vel2(tt[idx], zz)
        e = np.sign(vv) * (fl.z_focus_mm.values - zhi)
        on = (fl.af_overlap.fillna(0).values >= 0.25) & (fl.af_frozen.values != 1)
        fs = fl.focus_state.values
        u = fl.focus_u.values
        near = (fs == 'edge') & (u > 0.5)
        far = (fs == 'edge') & (u <= 0.5)
        base = on & (np.abs(vv) > 50) & (e <= -40) & valid
        mP = base & (fs == 'ok')
        mF = base & ((fs == 'ok') | (near & (vv > 0)) | (far & (vv < 0)))
        if mode == 'cam':  # bird-out stills skipped (V13 behaviour)
            sk = ~valid
            x[mode + '_P'] = len(runs(mP, skip=sk))
            x[mode + '_F'] = len(runs(mF, skip=sk))
        else:
            x[mode + '_P'] = len(runs(mP))
            x[mode + '_F'] = len(runs(mF))
    res.append(x)
R = pd.DataFrame(res).set_index('takeoff').join(T[['ad', 'P_len', 'floor_len', 'gblk']])
for c in ['P_len', 'drop_brk_P', 'cam_P', 'cam_brk_P', 'floor_len', 'drop_brk_F', 'cam_F', 'cam_brk_F']:
    y = R[c] >= 5
    a = y[R.ad == -2].sum()
    b = y[R.ad == 2].sum()
    print(f'{c:11s} -2 {a}/44 +2 {b}/45 Fisher p {fisher(a, 44, b, 45):.3f}')
ch = R[
    ((R.P_len >= 5) != (R.drop_brk_P >= 5))
    | ((R.P_len >= 5) != (R.cam_P >= 5))
    | ((R.floor_len >= 5) != (R.cam_F >= 5))
    | ((R.floor_len >= 5) != (R.drop_brk_F >= 5))
]
print(ch)
R.to_pickle('gaps.pkl')
