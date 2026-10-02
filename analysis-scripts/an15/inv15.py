"""Batch 15 inventory: settings per file from exiftool (exif_full.tsv, all 2,484 JPEGs), series sizes, type mix,
mirror, page format, time order of flights and runs of same-TS flights, per-series median z_head / DOF / turn.
usage: python3 inv15.py > inv15.txt"""

import sys, collections
import numpy as np, pandas as pd

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *

cols = [
    'file',
    'time',
    'ShutterMode',
    'FocusMode',
    'Servo',
    'TS',
    'AD',
    'FNumber',
    'Exposure',
    'ISO',
    'AFArea',
    'Subject',
    'Eye',
    'WAT',
    'Drive',
    'ImageSize',
    'Quality',
    'AFImageWidth',
    'AFImageHeight',
    'W',
    'H',
    'bytes',
    'FL',
    'Lens',
    'SubjSwitch',
    'Servo1st',
    'Servo2nd',
]
e = pd.read_csv(f'{SP}/exif_full.tsv', sep='\t', names=cols, dtype=str)
print(f'exiftool rows: {len(e)}  (files on SSD batch15: see ls)')
print('\n== settings actually recorded (exiftool, every file) ==')
for c in cols[2:]:
    if c in ('file', 'time', 'bytes'):
        continue
    vc = e[c].value_counts()
    print(f'  {c:13} ' + ';  '.join(f'{k}: {v}' for k, v in vc.items()))
b = e.bytes.astype(float)
print(
    f'  file size MB: median {b.median() / 1e6:.2f}, mean {b.mean() / 1e6:.2f}, min {b.min() / 1e6:.2f}, max {b.max() / 1e6:.2f}, total {b.sum() / 1e9:.2f} GB'
)

d = load('batch15')
print(
    f'\nbird_frames.csv: {len(d)} ok stills; code_fmt {d.code_fmt.value_counts().to_dict()}; mirror {d.mirror.value_counts().to_dict()}'
)
m = d.merge(e[['file', 'TS', 'AD']], on='file', suffixes=('', '_exif'))
print(
    f'  CSV TS/AD vs exiftool TS/AD mismatches: {((m.TS != m.TS_exif.astype(float)) | (m.AD != m.AD_exif.astype(float))).sum()} of {len(m)}'
)
print(
    f'  stills with occl > 0: {(d.occl > 0).sum()};  with bird drawn: {(d.bird == 1).sum()};  bird_in: {(d.bird_in == 1).sum()}'
)

t = takeoff_table(d)
print(f'\n== takeoffs: {len(t)};  one rep and one type per takeoff: {(t.nrep == 1).all() and (t.nscen == 1).all()} ==')
# page rep continuity (barcode rep = page takeoff counter mod 32)
gap = [(a, b) for a, b in zip(t.rep[:-1], t.rep[1:]) if b != (a + 1) % 32]
print(
    f'  rep sequence gaps (missing / restarted flights): {gap if gap else "none"}  -> every page flight in the session was shot'
)
alt = (t.scen.values[1:] != t.scen.values[:-1]).all()
print(f'  type alternates slow/medium every flight: {alt}; first flight type {t.type.iloc[0]}')

print('\n== per series ==')
print(
    f"{'TS':>3} {'files':>5} {'takeoffs':>8} {'slow':>4} {'med':>4} {'z_head med [IQR]':>18} {'DOF mm':>6} {'turn':>6} {'aspect':>6} {'speed':>5} {'stills/tk':>9} {'first':>10} {'last':>10}"
)
for ts, g in t.groupby('TS'):
    ds = d[d.TS == ts]
    zh = ds[(ds.t_ms >= 0) & (ds.bird_in == 1)].groupby('takeoff').z_head_mm.median()
    print(
        f'{ts:+3.0f} {len(ds):5d} {len(g):8d} {(g.scen == 1).sum():4d} {(g.scen == 2).sum():4d} '
        f'{g.zh.median():6.0f} [{g.zh.quantile(0.25):4.0f}-{g.zh.quantile(0.75):4.0f}] {g.dof.median():6.1f} {g.turn.median():6.1f} '
        f'{g.asp.median():6.3f} {g.speed.median():5.2f} {g.n.median():9.0f} {str(g.t0.min().time())[:8]:>10} {str(g.t1.max().time())[:8]:>10}'
    )
print('  (z_head / DOF / turn / aspect: median over takeoffs of per-takeoff medians, all stills)')
print('\n  per series and type, median z_head of flight stills 0-300 ms and DOF:')
for (ts, sc), g in d[(d.t_ms >= 0) & (d.t_ms < 300) & (d.bird_in == 1)].groupby(['TS', 'scen']):
    pt = g.groupby('takeoff').agg(zh=('z_head_mm', 'median'), dof=('dof_mm', 'median'))
    print(f'  TS {ts:+.0f} {TYPE[sc]:7} n={len(pt):2d}  z_head {pt.zh.median():5.0f} mm  DOF {pt.dof.median():4.1f} mm')

print('\n== time order (flight = order of capture; takeoff = af_bird id) ==')
print(
    f"{'flt':>3} {'tk':>3} {'rep':>3} {'type':>6} {'TS':>3} {'run':>3} {'len':>3} {'time':>12} {'files':>23} {'n':>3} {'occ':>3} {'z_head':>6} {'turn':>6}"
)
for _, r in t.iterrows():
    print(
        f'{r.flight:3d} {r.takeoff:3d} {r.rep:3d} {r.type:>6} {r.TS:+3.0f} {r.run:3d} {r.runlen:3d} {str(r.t0.time())[:12]:>12} '
        f'{r.f0[:8]}-{r.f1[:8]} {r.n:3d} {r.nocc:3d} {r.zh:6.0f} {r.turn:6.1f}'
    )
rl = t.drop_duplicates('run')
print(f'\nruns of same-TS flights: {len(rl)};  run lengths: {collections.Counter(rl.runlen)}')
print(
    'run sequence: '
    + ' '.join(f'{"A" if r.TS < 0 else "B"}{r.runlen}' for _, r in rl.iterrows())
    + '   (A = TS -2, B = TS +2)'
)
# phase: which type opens each run
op = rl.groupby('TS').type.value_counts()
print('type of the first flight of each run:', op.to_dict())
# the intended plan: flip every second flight starting at TS -2, pairs (slow, medium)
plan = np.where(((t.flight - 1) // 2) % 2 == 0, -2, 2)
print(f'flights shot with the planned TS (flip every 2nd flight, start -2): {(plan == t.TS.values).sum()} of {len(t)}')
# balance by time: TS x type by thirds of the session
t['third'] = pd.cut(t.flight, [0, 28, 56, 84], labels=['1-28', '29-56', '57-84'])
print('\nTS x type by session third (flights):')
print(pd.crosstab([t.third, t.TS], t.type).to_string())
# long bursts
print('\nlong takeoffs (> 40 stills):')
for _, r in t[t.n > 40].iterrows():
    ds = d[d.takeoff == r.takeoff].sort_values('ts')
    print(
        f'  tk {r.takeoff} flight {r.flight} TS {r.TS:+.0f} {r.type}: {r.n} stills {r.f0}-{r.f1}, t_ms {ds.t_ms.min()}..{ds.t_ms.max()}, '
        f'camera span {(ds.ts.max() - ds.ts.min()).total_seconds():.2f} s, stills with t_ms>=0: {(ds.t_ms >= 0).sum()}'
    )
t.to_csv(f'{SP}/takeoffs15.csv', index=False)
