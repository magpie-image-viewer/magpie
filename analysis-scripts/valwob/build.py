"""Build S.pkl (all ok, takeoff-assigned stills of batches 7, 10-15; own loader in vlib.py). python3 build.py"""

import sys

sys.path.insert(0, '.')
from vlib import *

S = load_all()
S.to_pickle('S.pkl')
print(len(S), 'stills,', S.tk.nunique(), 'takeoffs')
print(
    S.groupby('batch')
    .agg(
        stills=('file', 'size'),
        takeoffs=('tk', 'nunique'),
        perched=('perch', 'sum'),
        z_head=('z_head_mm', 'median'),
        dof=('dof_mm', 'median'),
    )
    .round(1)
    .to_string()
)
