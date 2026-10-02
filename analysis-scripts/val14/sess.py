"""Own reconstruction: sessions from time gaps + rep resets, blocks by page rep, path check from trajectories."""

import sys

sys.path.insert(0, '.')
from core import *

d = takeoffs()
g = (
    d.groupby('takeoff')
    .agg(
        t0=('ts', 'min'),
        t1=('ts', 'max'),
        rep=('rep', 'first'),
        nrep=('rep', 'nunique'),
        ad=('AFAccelDecelTracking', 'first'),
        n=('file', 'size'),
        f0=('file', 'first'),
        f1=('file', 'last'),
        tmin=('t_ms', 'min'),
        tmax=('t_ms', 'max'),
    )
    .sort_values('t0')
)
g['gap'] = (g.t0 - g.t1.shift()).dt.total_seconds()
pd.set_option('display.width', 250)
pd.set_option('display.max_rows', 200)
print(g.to_string())
