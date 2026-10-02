"""Validator's own loader for the park1 lens analysis (independent of lens_load.py / load.py).

Frames: field/park1/frames.csv (af_field, raw tag 0x4058 in fd_mm). Bursts = capture-time gap > 1 s.
Segments = gap > 0.075 s inside a burst (a 0.05-0.07 s gap = one skipped frame is flagged separately: `skip`).
Lens position of image j = raw tag of image j+2 in the same segment (lag 2). DOF = 2 N c s^2 / f^2, c = 0.03 mm, with
the exact thin-lens total DOF also computed (dof_exact) to check the approximation.
WAT-off bursts dropped, except the jay bursts 101EOSR5/R52_1170-1220 (flag jay=True).
Burst labels: main stage-1 rater (R1 orders 1-62, R2 63-124, R3 125-185, R4 186-238) via park/blind_key.csv.
Run: from analysis-scripts/park1/phaseA/bursts_ge10.csv, matched by first file (not by B index).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd

REPO = f'{PATHS.REPO}/'
W = f'{PATHS.RAWS}/park1-work/'
V = W + 'val-lens/'
C = 0.03
MAIN = {1: (1, 62), 2: (63, 124), 3: (125, 185), 4: (186, 238)}


def raw_frames(seg_gap=0.075):
    f = pd.read_csv(REPO + 'field/park1/frames.csv', low_memory=False)
    f = f.sort_values(['ts', 'dir', 'file']).reset_index(drop=True)
    f['key'] = f.dir + '/' + f.file
    dt = f.ts.diff()
    f['B'] = (dt.fillna(99) > 1.0).cumsum() - 1
    f['j'] = f.groupby('B').cumcount()
    f['dtB'] = f.groupby('B').ts.diff()
    f['seg'] = (f.dtB.isna() | (f.dtB > seg_gap)).cumsum()
    f['skip'] = f.dtB.between(0.045, seg_gap)  # one frame missing before this frame
    f['fd2'] = f.groupby('seg').fd_mm.shift(-2)
    # same with lag 3 / lag 1 for alignment checks
    f['fd1'] = f.groupby('seg').fd_mm.shift(-1)
    f['fd3'] = f.groupby('seg').fd_mm.shift(-3)
    f['fl'] = pd.to_numeric(f.fl, errors='coerce')
    f['fnum'] = pd.to_numeric(f.fnum, errors='coerce')
    s = f.fd2
    f['dof'] = 2 * f.fnum * C * s**2 / f.fl**2
    H = f.fl**2 / (f.fnum * C)
    f['dof_exact'] = np.where(s < H, 2 * H * s**2 / (H**2 - s**2), np.inf)
    f['ts_set'] = f.AFTrackingSensitivity.astype(int)
    f['ad_set'] = f.AFAccelDecelTracking.astype(int)
    f['ext14'] = f.LensModel.str.contains('1.4x')
    f['jay'] = (f.dir == '101EOSR5') & f.file.str.slice(4, 8).astype(int).between(1170, 1220)
    f['watoff_b'] = f.groupby('B').WholeAreaTracking.transform(lambda v: (v == 'Off').any())
    f['nB'] = f.groupby('B').file.transform('size')
    # box state (own definition): single box -> head if square else body; degenerate 0,0,0,0 -> lost
    deg = f.af_boxes.astype(str).eq('0,0,0,0')
    f['kind'] = np.where((f.af_mode == 'single') & ~deg, f.box_kind, 'lost')
    return f


def ratings():
    key = pd.read_csv(W + 'park/blind_key.csv')
    out = []
    for k, (a, b) in MAIN.items():
        r = pd.read_csv(W + f'park_blind/ratings_bursts_R{k}.csv')
        r = r[r.order.between(a, b)].copy()
        r['rater'] = k
        out.append(r)
    r = pd.concat(out, ignore_index=True)
    r = r.merge(key[['order', 'id', 'B', 'first', 'n', 'set']], on=['order', 'id'], how='left', suffixes=('', '_key'))
    assert len(r) == 238 and r.B.notna().all() and r.id.is_unique
    fr = []
    for k, (a, b) in MAIN.items():
        x = pd.read_csv(W + f'park_blind/ratings_frames_R{k}.csv')
        ids = r[r.rater == k].id
        x = x[x.id.isin(ids)].copy()
        x['rater'] = k
        fr.append(x)
    fr = pd.concat(fr, ignore_index=True)
    return r, fr


def load():
    f = raw_frames()
    keep = (~f.watoff_b) | f.jay
    f = f[keep].copy()
    # a burst that is partly jay/partly not would be odd; check
    r, fr = ratings()
    b = (
        f.groupby('B')
        .agg(
            first=('key', 'first'),
            n=('key', 'size'),
            t=('ts', 'min'),
            jay=('jay', 'max'),
            ts_set=('ts_set', 'first'),
            ad_set=('ad_set', 'first'),
            area=('AFAreaMode', 'first'),
            ext14=('ext14', 'max'),
            fl=('fl', 'median'),
            fnum=('fnum', 'median'),
            iso=('iso', 'median'),
            ev=('ev', 'median'),
        )
        .reset_index()
    )
    b0 = pd.read_csv(REPO + 'analysis-scripts/park1/phaseA/bursts_ge10.csv')
    b = b.merge(b0[['first', 'run', 'B']].rename(columns={'B': 'B_phaseA'}), on='first', how='left')
    rr = r.rename(columns={'B': 'B_key'})
    b = b.merge(rr.drop(columns=['n', 'set']), on='first', how='left')
    sp = pd.read_csv(REPO + 'analysis-scripts/park1/phaseA2/species.csv')
    b = b.merge(sp[['first', 'species', 'tone']], on='first', how='left')
    # set label
    cls = np.full(len(b), '', dtype=object)
    cls[b.n < 10] = 'SHORT'
    rated = b.takeoff.notna()
    cls[rated & (b.takeoff == 'no') & (b.bird_judgeable == 'yes')] = 'NT'
    cls[rated & (b.takeoff == 'no') & (b.bird_judgeable != 'yes')] = 'NTnj'
    cls[rated & (b.takeoff == 'yes') & (b.in_air_at_start == 1)] = 'TOair'
    cls[rated & (b.takeoff == 'yes') & (b.in_air_at_start == 0) & b.t0.notna()] = 'TO'
    cls[rated & (b.takeoff == 'unclear')] = 'UNC'
    cls[b.jay.values.astype(bool)] = 'JAY'
    b['cls'] = cls
    # jay bursts sit in run 11's time span
    b.loc[b.cls == 'JAY', 'run'] = 11
    f = f.merge(
        b[
            [
                'B',
                'cls',
                'run',
                't0',
                'scene',
                'clutter',
                'takeoff_type',
                'af_on_bird_pre',
                'rater',
                'id',
                'species',
                'tone',
            ]
        ],
        on='B',
        how='left',
    )
    f['phase'] = np.where(
        f.cls == 'TO',
        np.where(f.j < f.t0, 'pre', 'post'),
        np.where(f.cls.isin(['NT', 'JAY']), 'perch', f.cls.str.lower()),
    )
    fr2 = fr.merge(b[['id', 'B']], on='id', how='left').rename(columns={'frame': 'j'})
    f = f.merge(fr2[['B', 'j', 'box_on_bird', 'rating', 'source']], on=['B', 'j'], how='left')
    return f.sort_values(['B', 'j']).reset_index(drop=True), b


if __name__ == '__main__':
    f, b = load()
    print(b.cls.value_counts())
    print(
        'B==B_phaseA for candidates:',
        (b.dropna(subset=['B_phaseA']).B == b.dropna(subset=['B_phaseA']).B_phaseA).mean(),
        ' B==B_key:',
        (b.dropna(subset=['B_key']).B == b.dropna(subset=['B_key']).B_key).mean(),
    )
    print('runs:', b.run.notna().sum(), 'of', len(b), ' frames', len(f))
    print(b[b.cls == 'JAY'][['B', 'first', 'n', 'ts_set', 'ad_set', 'area']])
