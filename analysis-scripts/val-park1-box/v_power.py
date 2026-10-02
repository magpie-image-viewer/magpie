"""Validator: per-takeoff SD of the box share and takeoffs per arm for a strictly interleaved retest."""

import numpy as np, pandas as pd

f = pd.read_csv('keyed/v_fate_takeoffs.csv')
print(
    'per-takeoff SD of box share: all %.3f; fly %.3f; hop %.3f'
    % (f.share.std(), f[f.takeoff_type == 'fly'].share.std(), f[f.takeoff_type == 'hop'].share.std())
)
g = f[f.takeoff_type.isin(['fly', 'hop'])].copy()
g['res'] = g.share - g.groupby(['run', 'takeoff_type']).share.transform('mean')
print(
    'residual SD within run x type: %.3f'
    % (g.res.std() * np.sqrt(len(g) / (len(g) - g.groupby(['run', 'takeoff_type']).ngroups)))
)
for s in [0.27, 0.30, 0.35]:
    for d in [0.15, 0.20]:
        print(
            'SD %.2f, effect %.2f -> %.0f takeoffs per arm (80 %% power, two-sided 0.05)'
            % (s, d, 2 * (1.96 + 0.84) ** 2 * s**2 / d**2)
        )
