"""Own stall labels, V13 definition + edge-handling variants; per-takeoff table -> tk14.pkl"""

import sys, pickle

sys.path.insert(0, '.')
from core import *

d = takeoffs(merge={'47': '45'})
# sessions / blocks from time order: new session when rep resets after a gap > 30 s
g = (
    d.groupby('takeoff')
    .agg(t0=('ts', 'min'), t1=('ts', 'max'), rep=('rep', 'first'), ad=('AFAccelDecelTracking', 'first'))
    .sort_values('t0')
    .reset_index()
)
sess = 0
pr = -1
S = []
P = []
for i, r in g.iterrows():
    if i > 0 and r.rep == 0 and g.rep[i - 1] != 31 and (r.t0 - g.t1[i - 1]).total_seconds() > 30:
        sess += 1
        pr = -1
    pr += 1
    assert pr % 32 == r.rep
    S.append(sess)
    P.append(pr)
g['sess'] = S
g['prep'] = P
g['blk'] = g.prep // 5
g['bpair'] = g.blk // 2
g['path'] = g.bpair * 5 + g.prep % 5
g['gblk'] = g.groupby(['sess', 'blk']).ngroup()
g['pos'] = g.prep % 5
g['order'] = range(len(g))
g['tmin'] = (g.t0 - g.t0.min()).dt.total_seconds() / 60
# EXIF fd fit on ok stills
ok = d[(d.focus_state == 'ok') & d.fd_lo.notna()]
cfd = np.polyfit(ok.z_focus_mm, (ok.fd_lo + ok.fd_hi) / 2 * 1000, 1)
rows = []
for tk, s in d.groupby('takeoff'):
    s = s.sort_values(['ts', 'file'])
    fl = flight(s)
    x = dict(takeoff=tk, nall=len(s), nfly=len(fl))
    x['tms_bad'] = int((np.diff(s[(s.t_ms >= 0)].t_ms.values) <= 0).sum())
    x['tms_jump'] = int((np.diff(s[(s.t_ms >= 0)].t_ms.values) > 120).sum())
    x['t_last'] = s.t_ms.max()
    x['t_first'] = s.t_ms.min()
    pre = s[s.t_ms < 0]
    x['npre'] = len(pre)
    x['on_t0'] = (
        float(s[(s.t_ms >= -100) & (s.t_ms < 100)].af_overlap.fillna(0).ge(0.25).mean())
        if len(s[(s.t_ms >= -100) & (s.t_ms < 100)])
        else np.nan
    )
    if len(fl) < 8:
        rows.append(x)
        continue
    t = fl.t_ms.values / 1000.0
    zh = fl.z_head_mm.values
    okh = np.isfinite(zh)
    zhi = np.interp(t, t[okh], zh[okh])
    v = vel2(t, zhi)
    zf = fl.z_focus_mm.values
    u = fl.focus_u.values
    e = np.sign(v) * (zf - zhi)
    fs = fl.focus_state.values
    on = (fl.af_overlap.fillna(0).values >= 0.25) & (fl.af_frozen.values != 1)
    mv = np.abs(v) > 50
    okS = fs == 'ok'
    edge = fs == 'edge'
    near = edge & (u > 0.5)
    far = edge & (u <= 0.5)
    floor = (near & (v > 0)) | (far & (v < 0))
    base = on & mv & (e <= -40)
    V = {
        'P': base & okS,
        'floor': base & (okS | floor),
        'anyedge': base & (okS | edge),
    }
    for k, m in V.items():
        b = runs(m)
        x[k + '_len'] = len(b)
        x[k] = len(b) >= 5
        if k == 'P' and b:
            x['P_t0'] = t[b[0]] * 1000
            x['P_dur'] = (t[b[-1]] - t[b[0]]) * 1000 + 33
            x['P_mean'] = np.nanmean(e[b])
            x['P_min'] = np.nanmin(e[b])
            x['P_files'] = fl.file.values[b[0]] + '-' + fl.file.values[b[-1]]
            fdo = ((fl.fd_lo + fl.fd_hi) / 2 * 1000).values[b]
            x['P_exif'] = np.mean(np.abs(fdo - np.polyval(cfd, zf[b])) < np.abs(fdo - np.polyval(cfd, zhi[b])))
    # edge 'skip': edge stills neither count nor break; also non-ok non-edge? keep V13 (break)
    b = runs(V['P'], skip=edge)
    x['skip_len'] = len(b)
    x['skip'] = len(b) >= 5
    # skip all non-ok strip stills (edge + missing)
    b = runs(V['P'], skip=~okS)
    x['skipall_len'] = len(b)
    x['skipall'] = len(b) >= 5
    # opportunity: flight stills with |v|>50 & box on & t>=0.8s
    x['n_on_mv'] = int((on & mv).sum())
    x['n_near'] = int(near.sum())
    x['n_far'] = int(far.sum())
    x['n_edge_on'] = int((edge & on).sum())
    x['n_near_rec'] = int((near & (v > 0) & on).sum())
    x['zh'] = np.nanmedian(zh)
    x['dof'] = np.nanmedian(fl.dof_mm)
    x['vmax'] = np.nanmax(np.abs(v))
    x['turn'] = np.nanmedian(fl.screen_turn)
    x['on_share'] = np.mean(fl.af_overlap.fillna(0) >= 0.25)
    x['tfly_end'] = t[-1] * 1000
    rows.append(x)
T = pd.DataFrame(rows).merge(
    g[['takeoff', 'ad', 'sess', 'prep', 'blk', 'gblk', 'bpair', 'path', 'pos', 'order', 'tmin']], on='takeoff'
)
T = T.sort_values('order')
T.to_pickle('tk14.pkl')
pd.set_option('display.width', 250)
pd.set_option('display.max_rows', 200)
print('fd fit', cfd.round(3))
print(
    T[
        [
            'takeoff',
            'ad',
            'sess',
            'gblk',
            'blk',
            'path',
            'pos',
            'nfly',
            'tms_bad',
            'tms_jump',
            't_first',
            't_last',
            'P_len',
            'P',
            'floor',
            'anyedge',
            'skip',
            'skipall',
            'n_near',
            'P_exif',
        ]
    ].to_string()
)
