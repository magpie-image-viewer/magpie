# PROTOTYPE, not runtime code (eagle 2026-10-19). Paths: MAGPIE_SCRATCH holds eagle-roi/ (this run) and eagle-plevel/ (validate.py score
# cache hcp_scores.json and the stack geometry ugeo.json of 2026-10-18); MAGPIE_REPO is the magpie checkout or worktree.
import os as _os
import sys, math
import numpy as np, pandas as pd

sys.path.insert(0, _os.environ['MAGPIE_REPO'])
from field import merged, rawgate

S = _os.environ['MAGPIE_SCRATCH'] + '/eagle-roi/'
for name in sys.argv[1:]:
    f = pd.read_csv(S + f'af-{name}/frames.csv', low_memory=False)
    ok = np.isfinite(f['mg_uhat'].to_numpy(float))
    bk = rawgate.burst_keys(f)
    recs = f.to_dict('records')
    out = []
    for b in np.unique(bk[ok]):
        idx = [i for i in np.flatnonzero((bk == b) & ok)]
        fs = []
        for i in idx:
            ft, _, _ = rawgate.merged_inputs(recs[i])
            fs.append(ft)
        rf = merged.burst_explain(fs)
        rn = merged.burst_explain([dict(x, gd_z=None, bl_rel=None) for x in fs])
        uf = np.array([r['uhat'] if r['uhat'] is not None else np.nan for r in rf])
        un = np.array([r['uhat'] if r['uhat'] is not None else np.nan for r in rn])
        if not np.isfinite(uf).any():
            continue
        j = int(np.nanargmin(uf))
        us = un[j] + (uf - uf[j])
        e1 = merged.explain(dict(fs[j], gd_z=None, bl_rel=None))['uhat']
        u1s = (e1 if e1 is not None else np.nan) + (uf - uf[j])
        for k, i in enumerate(idx):
            r = recs[i]
            out.append(
                dict(
                    dir=r['dir'],
                    file=r['file'],
                    burst=b,
                    iso=r['iso'],
                    fnum=r['fnum'],
                    Model=r.get('Model'),
                    uf=uf[k],
                    mg_uhat=r['mg_uhat'],
                    un=un[k],
                    us=us[k],
                    u1s=u1s[k],
                    ln=rf[k]['noise']['ln'] if rf[k]['noise'] else np.nan,
                    airy=rf[k]['airy'],
                    capped=rf[k]['capped'],
                    level=r['mg_level'],
                    n=len(idx),
                    gd=r.get('mg_gd'),
                    bl=r.get('bl_rel'),
                )
            )
    o = pd.DataFrame(out)
    print(name, len(o), 'frames; max |uf - mg_uhat|', np.nanmax(np.abs(o.uf - o.mg_uhat)))
    o.to_csv(S + f'ana/{name}_us.csv', index=False)
