"""Phase A inventory from field/park1/frames.csv (af_field.py --fd-lag-cr3 2).
Per 1-s burst (>= 10 frames, WAT on): settings, lens config, AF area, focal length, f-number, ISO, frames,
duration, run (consecutive bursts with the same TS/AD), median lens distance (fd2, m), DOF (c=0.03 mm, mm),
head-box size (px at 8192 wide and % of width), share single box / head box.
Writes an/bursts_ge10.csv. Usage: python3 inv.py"""

import numpy as np, pandas as pd
from load import load, P

pd.set_option('display.width', 250)
f0 = load(drop_watoff=False)
print(
    f'all frames {len(f0)}, bursts {f0.B.nunique()}; WAT-off bursts dropped: {f0[f0.watoff].B.nunique()} '
    f'({int(f0.watoff.sum())} frames; settings {f0[f0.watoff].groupby("set").B.nunique().to_dict()})'
)
f = f0[~f0.watoff]
print(
    f'WAT on: {len(f)} frames in {f.B.nunique()} bursts; >=10 frames: {f[f.nB >= 10].B.nunique()} bursts, '
    f'{int((f.nB >= 10).sum())} frames'
)
deg = f.af_boxes == '0,0,0,0'
print(f'degenerate 0,0,0,0 boxes (af_field calls them head): {int(deg.sum())} frames -> treated as no box here')
f = f[f.nB >= 10].copy()
f.loc[deg, 'box_kind'] = 'lost'
sgl = f.af_mode.eq('single') & ~deg
rows = []
for B, g in f.groupby('B'):
    s = g[sgl[g.index]]
    h = s[s.box_kind == 'head']
    r0 = g.iloc[0]
    rows.append(
        dict(
            B=B,
            start=str(r0.time)[11:19],
            ts0=r0.ts,
            first=f'{r0.dir}/{r0.file}',
            last=f'{g.dir.iloc[-1]}/{g.file.iloc[-1]}',
            n=len(g),
            dur_s=g.ts.iloc[-1] - g.ts.iloc[0],
            nseg=g.seg.nunique(),
            set=r0.set,
            ext=r0.ext,
            area=r0.AFAreaMode,
            fl=g.fl.median(),
            fnum=g.fnum.median(),
            iso=pd.to_numeric(g.iso).median(),
            exp=1 / pd.to_numeric(g.exp_s).median(),
            fd_m=g.fd_mm.median() / 1000,
            dof_mm=g.dof2.median(),
            single=len(s) / len(g),
            head=len(h) / len(s) if len(s) else np.nan,
            head_px=h.box_size.median() if len(h) else np.nan,
            body_px=s[s.box_kind == 'body'].box_size.median(),
            head_pct=100 * h.box_size.median() / 8192 if len(h) else np.nan,
            frz=int(g.frozen.sum()),
            lost=int((~sgl[g.index]).sum()),
        )
    )
b = pd.DataFrame(rows).sort_values('ts0')
b['run'] = (b.set != b.set.shift()).cumsum()
b.to_csv(P + 'an/bursts_ge10.csv', index=False)
print('\n== bursts >= 10 frames, WAT on: settings x lens x AF area')
print(
    b.groupby(['set', 'ext', 'area'])
    .agg(bursts=('B', 'size'), frames=('n', 'sum'), runs=('run', 'nunique'))
    .to_string()
)
print('\n== per setting')
q = lambda v: f'{v.median():.1f} [{v.quantile(0.25):.1f}-{v.quantile(0.75):.1f}]'
print(
    b.groupby('set')
    .agg(
        bursts=('B', 'size'),
        runs=('run', 'nunique'),
        frames=('n', 'sum'),
        n_med=('n', 'median'),
        fd_m=('fd_m', q),
        dof_mm=('dof_mm', q),
        head_px=('head_px', q),
        head_share=('head', q),
        ext14=('ext', lambda v: int((v == '1.4x').sum())),
        fl=('fl', lambda v: '/'.join(map(str, sorted(set(v.astype(int)))))),
    )
    .to_string()
)
print('\n== run structure (time order)')
rt = b.groupby('run').agg(
    set=('set', 'first'),
    t0=('start', 'first'),
    t1=('start', 'last'),
    bursts=('B', 'size'),
    frames=('n', 'sum'),
    ext=('ext', lambda v: '/'.join(sorted(set(v)))),
    area=(
        'area',
        lambda v: '/'.join(sorted(set(a.replace('Flexible Zone AF 1', 'FZ1').replace('Spot AF', 'Spot') for a in v))),
    ),
    fl=('fl', 'median'),
    fnum=('fnum', 'median'),
    fd_m=('fd_m', 'median'),
    dof_mm=('dof_mm', 'median'),
    head_px=('head_px', 'median'),
    head=('head', 'median'),
)
print(rt.round(2).to_string())
print('\n== burst length (>=10, WAT on)')
print(pd.cut(b.n, [9, 14, 18, 22, 25, 30, 40, 60, 100, 1000]).value_counts().sort_index().to_string())
print(
    'by setting, median n and share 18-23 frames:',
    b.groupby('set').n.agg(['median', lambda v: ((v >= 18) & (v <= 23)).mean()]).round(2).to_dict(),
)
print('\n== bursts with within-burst gaps > 70 ms (segments > 1):', int((b.nseg > 1).sum()))
print('\n== distance bins x setting (bursts)')
b['fdbin'] = pd.cut(b.fd_m, [0, 8, 12, 16, 25, 40, 200])
print(pd.crosstab(b.fdbin, b.set).to_string())
print('\n== per-burst table')
print(
    b[
        [
            'B',
            'start',
            'first',
            'n',
            'set',
            'run',
            'ext',
            'area',
            'fl',
            'fnum',
            'iso',
            'fd_m',
            'dof_mm',
            'head_px',
            'head',
            'single',
        ]
    ]
    .round(2)
    .to_string(index=False)
)
