"""Inventory of the lens-analysis sets (lens_load.py): per set / phase the bursts, runs, frames, species/tone, scene,
clutter (blind raters; SHORT bursts have none), lens distance, DOF, focal length / extender, f-number, ISO, MeasuredEV,
box class shares (head / body / lost per frame), AF area, settings. Distances etc. are medians [IQR] over bursts of the
per-burst (per-phase) median. Usage: python3 lens_inv.py > inv.txt"""

import numpy as np, pandas as pd
from lens_load import frames, OUT

f, bt = frames()
f['grp'] = np.select(
    [f.cls.isin(['NT']), f.cls.eq('JAY'), (f.cls == 'TO') & (f.phase == 'pre'), (f.cls == 'TO') & (f.phase == 'post')],
    ['NT', 'JAY', 'TO-pre', 'TO-post'],
    f.cls,
)
q = lambda v: (
    f'{np.nanmedian(v):.3g} [{np.nanquantile(v, 0.25):.3g}-{np.nanquantile(v, 0.75):.3g}]'
    if np.isfinite(v).any()
    else '-'
)
pb = (
    f.groupby(['grp', 'B'])
    .agg(
        frames=('file', 'size'),
        run=('run', 'first'),
        fd_m=('fd2', lambda v: np.nanmedian(v) / 1000),
        dof=('dof2', 'median'),
        fl=('fl', 'median'),
        fnum=('fnum', 'median'),
        iso=('iso', 'median'),
        mev=('mev', 'median'),
        ext=('ext', 'first'),
        area=('AFAreaMode', 'first'),
        set=('set', 'first'),
        head=('kind', lambda v: (v == 'head').mean()),
        body=('kind', lambda v: (v == 'body').mean()),
        lost=('kind', lambda v: (v == 'lost').mean()),
        tone=('tone', 'first'),
        scene=('scene', 'first'),
        clutter=('clutter', 'first'),
        hpx=('box_size', 'median'),
    )
    .reset_index()
)
order = ['NT', 'JAY', 'TO-pre', 'TO-post', 'TOair', 'UNC', 'NTnj', 'SHORT']
rows = []
for g in order:
    d = pb[pb.grp == g]
    if not len(d):
        continue
    rows.append(
        dict(
            set=g,
            bursts=len(d),
            runs=d.run.nunique(),
            frames=int(d.frames.sum()),
            fr_per_burst=q(d.frames.values.astype(float)),
            dist_m=q(d.fd_m.values),
            dof_mm=q(d.dof.values),
            fl=q(d.fl.values),
            f=q(d.fnum.values),
            ext14=int((d.ext == '1.4x').sum()),
            iso=q(d.iso.values),
            mev=q(d.mev.values),
            head=f'{d["head"].mean():.2f}',
            body=f'{d.body.mean():.2f}',
            lost=f'{d.lost.mean():.2f}',
        )
    )
print('== sets (bursts; medians [IQR] over bursts; head/body/lost = mean over bursts of the frame share)')
print(pd.DataFrame(rows).to_string(index=False))
for c in ('tone', 'scene', 'clutter', 'set', 'area'):
    print(f'\n== {c} x set (bursts)')
    print(pd.crosstab(pb[c].fillna('-'), pb.grp)[[o for o in order if o in pb.grp.unique()]].to_string())
print('\n== species (bursts) by set')
sp = f.groupby(['grp', 'B']).species.first().reset_index()
print(pd.crosstab(sp.species.fillna('-'), sp.grp)[[o for o in order if o in sp.grp.unique()]].to_string())
print('\n== run x set (bursts)')
print(pd.crosstab(pb.run.fillna(-1).astype(int), pb.grp)[[o for o in order if o in pb.grp.unique()]].to_string())
to = bt[bt.cls == 'TO']
print(
    f'\n== TO bursts: t0 median {to.t0.median():.0f} [IQR {to.t0.quantile(0.25):.0f}-{to.t0.quantile(0.75):.0f}], '
    f't0 < 3: {int((to.t0 < 3).sum())}, t0 >= 6: {int((to.t0 >= 6).sum())}; type {to.takeoff_type.value_counts().to_dict()}; '
    f'af_on_bird_pre {to.af_on_bird_pre.value_counts().to_dict()}; bird_judgeable {to.bird_judgeable.value_counts().to_dict()}'
)
print(
    f'   post frames per burst median {(to.n - to.t0).median():.0f}; pre frames with fd2 per burst: '
    f'{q(f[(f.cls == "TO") & (f.phase == "pre")].groupby("B").fd2.count().values.astype(float))}'
)
sh = bt[bt.cls == 'SHORT']
print(
    f'\n== SHORT bursts (< 10 frames): {len(sh)} bursts, {int(sh.n.sum())} frames, n {sh.n.value_counts().sort_index().to_dict()}, '
    f'setting {sh.set.value_counts().to_dict()}'
)
print(sh[['B', 'start', 'dir0', 'first', 'last', 'n', 'set', 'run', 'species', 'tone']].to_string(index=False))
pb.to_csv(OUT + 'inv_bursts.csv', index=False)
bt.to_csv(OUT + 'bursts_all.csv', index=False)
