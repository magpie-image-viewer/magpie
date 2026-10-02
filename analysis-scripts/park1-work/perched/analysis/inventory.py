"""Perched baseline §6.1: inventory of the rated sample (no outcome by group).
Settings per frame come from the maker notes (field/park1/frames.csv, exiftool; checked == key in integrity.py).
Usage: python3 inventory.py > inventory.txt
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys
import numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.RAWS}/park1-work/perched/analysis')
import common as C

pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 40)
L, kb = C.load()
ki = pd.read_csv(C.PER + 'key_images.csv', dtype={'id': str})
f = pd.read_csv(
    f'{PATHS.REPO}/field/park1/frames.csv',
    low_memory=False,
    usecols=[
        'dir',
        'file',
        'AFTrackingSensitivity',
        'AFAccelDecelTracking',
        'ServoAFCharacteristics',
        'WholeAreaTracking',
        'AFAreaMode',
        'SubjectToDetect',
        'EyeDetection',
        'LensModel',
        'fnum',
        'fl',
    ],
)
x = ki.merge(f, on=['dir', 'file']).merge(kb[['id', 'set', 'run']], on='id')
print('== settings of the 620 sampled frames, read from the maker notes (frames.csv) ==')
print(
    x.groupby(
        [
            'AFTrackingSensitivity',
            'AFAccelDecelTracking',
            'ServoAFCharacteristics',
            'WholeAreaTracking',
            'SubjectToDetect',
            'EyeDetection',
        ]
    )
    .size()
    .to_string()
)
print('\nAF area (first acquisition only; not a confound with WAT on):', x.AFAreaMode.value_counts().to_dict())

print('\n== per setting (bursts = the §1.1 sample) ==')
g = kb.groupby('set')
T = pd.DataFrame(
    {
        'bursts': g.size(),
        'runs': g.run.nunique(),
        'run list': g.run.apply(lambda v: ','.join(map(str, sorted(v.unique())))),
        'blocks': g.block.apply(lambda v: ','.join(map(str, sorted(v.unique())))),
        'fd_m med': g.fd_m.median().round(1),
        'fd IQR': g.fd_m.apply(lambda v: f'{v.quantile(0.25):.1f}-{v.quantile(0.75):.1f}'),
        'DOF mm med': g.dof_mm.median().round(0),
        '1.4x': g.ext.apply(lambda v: int((v == '1.4x').sum())),
        'dark/light/jay/bw': g.tone.apply(
            lambda v: '/'.join(str(int((v == t).sum())) for t in ['dark', 'light', 'jay', 'bw'])
        ),
        'clear/some/dense': g.clutter.apply(
            lambda v: '/'.join(str(int((v == t).sum())) for t in ['clear', 'some', 'dense'])
        ),
        'ground/foliage/branch/open': g.scene.apply(
            lambda v: '/'.join(str(int((v == t).sum())) for t in ['ground', 'foliage', 'branch', 'open'])
        ),
        'bands <8/8-16/16-40/>40': g.band.apply(lambda v: '/'.join(str(int((v == t).sum())) for t in C.BAND4_LAB)),
    }
)
print(T.to_string())
bs = L[L.ps == 'A'].drop_duplicates(['id', 'img']).groupby(['set', 'box_state']).size().unstack(fill_value=0)
print('\nsampled pass-A images by box state (as built: head = |w-h| <= 2 %):\n' + bs.to_string())
bq = L[L.ps == 'A'].drop_duplicates(['id', 'img']).groupby(['box_state', 'box_sq']).size()
print('as built x exact-square rule (head = w == h):\n' + bq.to_string())
print('\n== runs in time order ==')
r = kb.groupby('run').agg(
    set=('set', 'first'),
    block=('block', 'first'),
    bursts=('id', 'size'),
    fd_m=('fd_m', 'median'),
    dof_mm=('dof_mm', 'median'),
    ext=('ext', lambda v: ','.join(sorted(set(v)))),
    species=('species', lambda v: ', '.join(f'{k} {n}' for k, n in v.value_counts().head(3).items())),
)
print(r.round(1).to_string())
print('\n== ratings (no grouping) ==')
print(
    'pass A rows by rater x rating:\n'
    + L[L.ps == 'A'].groupby(['rater', 'rating']).size().unstack(fill_value=0).to_string()
)
print(
    'pass B rows by kind x rating:\n'
    + L[L.ps == 'B'].groupby(['kind', 'rating']).size().unstack(fill_value=0).to_string()
)
print(
    'pass-A cant_judge reasons by box state:\n'
    + L[(L.ps == 'A') & (L.rating == 'cant_judge')]
    .groupby(['box_state', 'reason'])
    .size()
    .unstack(fill_value=0)
    .to_string()
)
print(
    '\nrater-session split: pass-A order-1 bursts (first session):',
    L[(L.ps == 'A') & (L.order == 1)].groupby('rater').id.nunique().to_dict(),
    '; of which calibration:',
    L[(L.ps == 'A') & (L.order == 1) & (L.cal == 1)].groupby('rater').id.nunique().to_dict(),
)
