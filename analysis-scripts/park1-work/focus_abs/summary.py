#!/usr/bin/env python3
"""Summary of park1_focus_abs.csv: new band mix by ISO band / box kind, and how
the old burst-relative verdict maps onto the new bands."""

import os
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
d = pd.read_csv(os.path.join(HERE, 'park1_focus_abs.csv'))
# rows written before the 'noedge' band existed
d.loc[(d.fa_band == 'nodata') & (d.fa_tiles == 0) & d.fa_hf.notna(), 'fa_band'] = 'noedge'
d['iso_band'] = pd.cut(d.iso, [0, 1600, 3200, 6399, 1e9], labels=['<=1600', '1601-3200', '3201-6399', '>=6400'])
order = ['sharp', 'likely', 'unsure', 'soft', 'noedge', 'nodata', 'lost']
print(len(d), 'frames')
print(
    d.fa_band.value_counts().reindex(order + sorted(set(d.fa_band) - set(order))).dropna().astype(int).to_string(), '\n'
)
s = d[d.af_mode == 'single']
print('share of single-box frames per band (%)')
print(
    (pd.crosstab(s.iso_band, s.fa_band, normalize='index') * 100).reindex(columns=order[:6]).round(1).to_string(), '\n'
)
print(
    (pd.crosstab(s.box_kind, s.fa_band, normalize='index') * 100).reindex(columns=order[:6]).round(1).to_string(), '\n'
)
print('old verdict (rows) vs new band (cols), counts')
print(pd.crosstab(s.verdict, s.fa_band).reindex(columns=order[:6]).fillna(0).astype(int).to_string(), '\n')
print('old es_rel >= 0.99 ("100 %" frames): new band mix (%)')
print((s[s.es_rel >= 0.99].fa_band.value_counts(normalize=True) * 100).round(1).to_string(), '\n')
b = s.groupby(['dir', 'burst']).agg(
    n=('file', 'size'), any_sharp=('fa_band', lambda x: (x == 'sharp').any()), p_max=('fa_p', 'max')
)
print(
    'bursts: %d, with >= 1 sharp frame: %d (%.0f %%), with none sharp or likely: %d'
    % (len(b), b.any_sharp.sum(), 100 * b.any_sharp.mean(), (b.p_max < 0.6).sum())
)
for f in ('R52_6466.CR3',):
    print(
        d[d.file == f][
            ['dir', 'file', 'iso', 'es', 'es_rel', 'verdict', 'fa_tile75', 'fa_hf', 'fa_p', 'fa_band']
        ].to_string(index=False)
    )
