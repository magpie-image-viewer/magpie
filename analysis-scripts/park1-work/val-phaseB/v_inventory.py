"""Check the key's burst / setting / run / extender / frame mapping against my own EXIF inventory."""

import numpy as np, pandas as pd
from vcommon import *

f, bur, cand = inventory()
print('frames', len(f), 'bursts (1-s gap)', len(bur), 'WAT-off frames', int((f.WholeAreaTracking == 'Off').sum()))
print(
    'bursts partly WAT-off:',
    int(((bur.wat_off > 0) & (bur.wat_off < bur.n)).sum()),
    ' mixed-setting bursts:',
    int((bur.nset > 1).sum()),
)
print('candidates (>=10 fr, WAT on):', len(cand), 'frames', int(cand.n.sum()))
print(cand.groupby('sett').agg(bursts=('n', 'size'), runs=('run', 'nunique')).to_string())
key = pd.read_csv(KEY + 'blind_key.csv', dtype={'id': str})
m = key.merge(cand, left_on='B', right_on='Bm', how='outer', indicator=True)
print('key vs my candidates:', m._merge.value_counts().to_dict())
m = m[m._merge == 'both']
print(
    'set mismatch',
    int((m.set != m.sett).sum()),
    ' run mismatch',
    int((m['run_x'] != m['run_y']).sum()),
    ' n mismatch',
    int((m.n_x != m.n_y).sum()),
    ' ext mismatch',
    int(((m.ext_x == '1.4x') != (m.ext_y > 0.5)).sum()),
    ' mixed-ext bursts',
    int(((m.ext_y > 0) & (m.ext_y < 1)).sum()),
)
print('fd_m (key) vs my median fd: max |diff| m', float(np.nanmax(np.abs(m.fd_m - m.fd_med))))
kf = pd.read_csv(KEY + 'blind_key_frames.csv', dtype={'id': str})
x = kf.merge(f[['dir', 'file', 'Bm', 'j', 'sett']], on=['dir', 'file'], how='left', validate='1:1')
print(
    'key frames',
    len(kf),
    ' B mismatch',
    int((x.B != x.Bm).sum()),
    ' frame-index mismatch',
    int((x.frame != x.j).sum()),
    ' set mismatch',
    int((x.set != x.sett).sum()),
)
# run table
rt = (
    cand.groupby('run')
    .agg(
        sett=('sett', 'first'),
        bursts=('n', 'size'),
        fd=('fd_med', 'median'),
        ext=('ext', 'mean'),
        B0=('Bm', 'min'),
        B1=('Bm', 'max'),
    )
    .reset_index()
)
print(rt.to_string(index=False))
