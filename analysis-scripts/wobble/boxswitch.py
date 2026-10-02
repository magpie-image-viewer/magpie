"""Head <-> body box switches: how far the box depth jumps and whether the lens follows (flight, box on bird, strip ok).
Step k = still k-1 -> k in camera order (validator drop rule). Lens response measured over the same step and the next one.
python3 boxswitch.py [af|cen] > boxswitch_<est>.txt"""

import sys
from lib import *

EST = sys.argv[1] if len(sys.argv) > 1 else 'af'
S = pd.read_pickle(f'{W}/stills.pkl').merge(pd.read_pickle(f'{W}/refocus.pkl'), on=['batch', 'file'], how='left')
S = S.sort_values(['batch', 'tk', 'ts', 'file']).reset_index(drop=True)
S['zf'] = S.zf_ok if EST == 'af' else np.where(S['st_' + EST] == 'ok', S['z_' + EST], np.nan)
rows = []
for tk, h in S[S.phase == 'fly'].groupby('tk', sort=False):
    keep = []
    last = -1
    for idx, t in zip(h.index, h.t_ms.values):
        if t > last:
            keep.append(idx)
            last = t
    F = h.loc[keep]
    on = F.on.values
    rel = F.af_box_rel.values
    zb = F.z_box_mm.values.astype(float)
    zf = F.zf.values.astype(float)
    zh = F.z_head_mm.values.astype(float)
    for k in range(1, len(F) - 1):
        if not (on[k] and on[k - 1]) or not np.isfinite(rel[k]) or not np.isfinite(rel[k - 1]):
            continue
        sw = (rel[k] < 0.8) != (rel[k - 1] < 0.8)
        rows.append(
            dict(
                batch=F.batch.iloc[0],
                tk=tk,
                sw=sw,
                to_head=rel[k] < 0.8,
                dzb=zb[k] - zb[k - 1] - (zh[k] - zh[k - 1]),
                dzf=zf[k] - zf[k - 1] - (zh[k] - zh[k - 1]),
                dzf2=(zf[k + 1] - zf[k - 1] - (zh[k + 1] - zh[k - 1])) if on[k + 1] else np.nan,
                fb_before=zf[k - 1] - zb[k - 1],
                fb_after=zf[k] - zb[k],
                fb_next=(zf[k + 1] - zb[k + 1]) if on[k + 1] else np.nan,
            )
        )
D = pd.DataFrame(rows)
pd.set_option('display.width', 200)
print(
    f'estimator {EST}. Steps between consecutive box-on flight stills; dz* are relative to the head motion over the step (mm).'
)
print('share of steps that are head<->body switches, per batch:')
print(D.groupby('batch').sw.agg(['size', 'sum', 'mean']).round(3).to_string())
for b, g in D.groupby('batch'):
    s = g[g.sw]
    n = g[~g.sw]
    ok = s.dzb.abs() >= 10
    c = (
        np.corrcoef(s.dzb[ok & s.dzf.notna()], s.dzf[ok & s.dzf.notna()])[0, 1]
        if (ok & s.dzf.notna()).sum() > 5
        else np.nan
    )
    c2 = (
        np.corrcoef(s.dzb[ok & s.dzf2.notna()], s.dzf2[ok & s.dzf2.notna()])[0, 1]
        if (ok & s.dzf2.notna()).sum() > 5
        else np.nan
    )
    same = (np.sign(s.dzb[ok]) == np.sign(s.dzf[ok])).mean()
    print(
        f"{b}: switch |dzb| median {s.dzb.abs().median():.1f} mm (non-switch {n.dzb.abs().median():.1f}); switches with |dzb|>=10: {ok.sum()}; "
        f"lens step same sign {same:.2f}; corr(dzb, dzf) {c:.2f}, over 2 stills {c2:.2f}; |dzf| at switch {s.dzf.abs().median():.1f} vs non-switch {n.dzf.abs().median():.1f}; "
        f"slope dzf/dzb {np.polyfit(s.dzb[ok & s.dzf2.notna()], s.dzf2[ok & s.dzf2.notna()], 1)[0]:.2f}"
    )
print('\nswitch rate per takeoff (switches per box-on second), per batch:')
r = D.groupby(['batch', 'tk']).sw.agg(['sum', 'size'])
r['per_s'] = r['sum'] / (r['size'] / 30)
print(r.groupby('batch').per_s.describe()[['count', '50%', 'mean', 'max']].round(2).to_string())
D.to_pickle(f'{W}/boxswitch_{EST}.pkl')
