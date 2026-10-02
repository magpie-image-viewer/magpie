"""A/D 0 vs A/D +2 at TS -2: box metrics, descriptive only (A/D 0 = one run, run 12, woodpecker on pines).

usage: python3 bx2_ad.py > ad2.txt   (reads box/phase_metrics.csv, box/fate_takeoffs.csv)
Perched phases = no-takeoff bursts + pre-t0 of takeoff bursts. Also the same metrics for woodpecker bursts only
(A/D 0) vs the other bw bursts at A/D +2, to show species = A/D here.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd

BOX = f'{PATHS.RAWS}/park1-work/box/'
ph = pd.read_csv(BOX + 'phase_metrics.csv')
P = ph[
    (((ph.bset == 'no_takeoff') & (ph.phase == 'all')) | ((ph.bset == 'takeoff') & (ph.phase == 'pre')))
    & ~ph.jay_watoff.astype(bool)
]
for s in ['TS-2 AD+0', 'TS-2 AD+2']:
    g = P[P.set == s]
    gp = g[g.t_ss > 0]
    print(
        '%s perched: bursts %d runs %d | single %.3f multi %.3f head(of single) %.2f flips/s %.2f jumps/s %.2f | species %s'
        % (
            s,
            len(g),
            g.run.nunique(),
            g.p_single.mean(),
            g.p_multi.mean(),
            g[g.n_single > 0].p_head.mean(),
            gp.flips.sum() / gp.t_ss.sum(),
            gp.jumps.sum() / gp.t_ss.sum(),
            g.species.value_counts().head(4).to_dict(),
        )
    )
tk = pd.read_csv(BOX + 'fate_takeoffs.csv', index_col=0)
for s in ['TS-2 AD+0', 'TS-2 AD+2']:
    g = tk[tk.set == s]
    print(
        '%s takeoffs: n %d runs %d share_on %.2f fates %s'
        % (s, len(g), g.run.nunique(), g.share_on.mean(), g.fate.value_counts().to_dict())
    )
