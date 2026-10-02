"""Inventory of the park1 session from the caller's exiftool dump (exif_all.pkl).
Bursts = consecutive frames with capture-time gap <= GAP s (default 1.0), across the
100EOSR5 -> 101EOSR5 folder boundary. Prints settings x lens x area x WAT, burst length
distribution, and the run structure over time."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, pandas as pd, numpy as np

P = f'{PATHS.RAWS}/park1-work/park/'
GAP = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
d = pd.read_pickle(P + 'exif_all.pkl').sort_values('ts').reset_index(drop=True)
d['dir'] = d.dir.str.replace('./', '', regex=False)
d['gap_s'] = d.ts.diff().dt.total_seconds()
d['b'] = (d.gap_s.fillna(1e9) > GAP).cumsum() - 1
d['ext'] = np.where(d.lens.str.contains('1.4x'), '1.4x', 'bare')
d['set'] = 'TS' + d.TS.astype(int).map('{:+d}'.format) + ' AD' + d.AD.astype(int).map('{:+d}'.format)
d['fl_mm'] = d.fl.str.replace(' mm', '').astype(float)
d['fn'] = d.f.astype(float)
d.to_pickle(P + 'an/exif_bursts.pkl')
print(f'{len(d)} frames, {d.b.nunique()} bursts at gap {GAP}s; {d.ts.min()} .. {d.ts.max()}')
print('\nframes by setting x lens x area x WAT')
print(d.groupby(['set', 'ext', 'area', 'wat']).size().to_string())
# per burst
agg = d.groupby('b').agg(
    n=('file', 'size'),
    start=('ts', 'min'),
    end=('ts', 'max'),
    first=('file', 'first'),
    last=('file', 'last'),
    dir0=('dir', 'first'),
    nset=('set', 'nunique'),
    set=('set', 'first'),
    next=('ext', 'nunique'),
    ext=('ext', 'first'),
    narea=('area', 'nunique'),
    area=('area', 'first'),
    nwat=('wat', 'nunique'),
    wat=('wat', 'first'),
    fl=('fl_mm', 'median'),
    fn=('fn', 'median'),
    iso=('iso', lambda v: pd.to_numeric(v).median()),
    maxgap=('gap_s', lambda v: v.iloc[1:].max() if len(v) > 1 else np.nan),
)
agg['dur'] = (agg.end - agg.start).dt.total_seconds()
mixed = agg[(agg.nset > 1) | (agg.next > 1) | (agg.narea > 1) | (agg.nwat > 1)]
print(f'\nbursts with mixed settings/lens/area/WAT inside: {len(mixed)}')
print(mixed[['n', 'start', 'first', 'last', 'nset', 'next', 'narea', 'nwat']].to_string())
wat_any_off = d.groupby('b').wat.apply(lambda v: (v == 'Off').any())
print(
    f'\nbursts with any WAT Off frame: {wat_any_off.sum()} ({d[d.b.isin(wat_any_off[wat_any_off].index)].shape[0]} frames); '
    f'partly off: {(d.groupby("b").wat.nunique() > 1).sum()}'
)
agg['watoff'] = wat_any_off
print('\nburst length distribution (all bursts)')
print(pd.cut(agg.n, [0, 1, 2, 5, 9, 14, 16, 18, 22, 25, 30, 40, 60, 100, 1000]).value_counts().sort_index().to_string())
print('\nexact lengths 10..40:', agg.n[(agg.n >= 10) & (agg.n <= 40)].value_counts().sort_index().to_dict())
print('\nbursts by setting (all / >=10 frames / >=10 and WAT on)')
k = agg.n >= 10
print(
    pd.DataFrame(
        {
            'all': agg.groupby('set').size(),
            'ge10': agg[k].groupby('set').size(),
            'ge10_WATon': agg[k & ~agg.watoff].groupby('set').size(),
        }
    )
    .fillna(0)
    .astype(int)
    .to_string()
)
print('\n>=10 frames, WAT on: set x ext x area')
print(agg[k & ~agg.watoff].groupby(['set', 'ext', 'area']).size().to_string())
# runs over time: consecutive bursts (>=10 frames, WAT on) with the same setting
a = agg[k & ~agg.watoff].copy().sort_values('start')
a['run'] = (a.set != a.set.shift()).cumsum()
runs = a.groupby('run').agg(
    set=('set', 'first'),
    nb=('n', 'size'),
    frames=('n', 'sum'),
    t0=('start', 'min'),
    t1=('end', 'max'),
    ext=('ext', lambda v: '/'.join(sorted(set(v)))),
    area=('area', lambda v: '/'.join(sorted(set(v)))),
    fl=('fl', 'median'),
    fn=('fn', 'median'),
)
print(f'\nrun structure (bursts >= 10 frames, WAT on; run = consecutive same TS/AD): {len(runs)} runs')
print(runs.to_string())
agg.to_pickle(P + 'an/exif_burst_table.pkl')
a.to_pickle(P + 'an/exif_bursts_ge10_waton.pkl')
