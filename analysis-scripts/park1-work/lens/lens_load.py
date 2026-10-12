"""Park1 lens analysis: shared loader. Frames of every WAT-on burst (>1 s gap bursts, load.py `B`) plus the two WAT-off
jay bursts B190/B191 (user re-admitted them; flagged `watoff`), joined with
  - the settings run (analysis-scripts/park1/phaseA/bursts_ge10.csv; short bursts < 10 frames get the run of the nearest
    candidate burst with the same setting, else NaN; B190/B191 sit inside run 11's span -> run 11),
  - the blind stage-1 burst ratings of each burst's MAIN rater (R1 orders 1-62, R2 63-124, R3 125-185, R4 186-238;
    park_blind/ratings_bursts_R{1..4}.csv read only, mapped to B via park/blind_key.csv),
  - the main rater's per-frame box_on_bird (t0-2 .. t0+14 of takeoff bursts; ratings_frames_R*.csv, via
    blind_key_frames.csv; frame index == load.py `j`, checked 6477/6477),
  - species / tone (analysis-scripts/park1/phaseA2/species.csv, by-eye, unblinded),
  - MeasuredEV (park/h3/exif_h3.tsv) and whole-frame grey mean (park/h3/frame_lum.csv).
Set label per burst (`cls`):
  NT     takeoff = no and bird_judgeable = yes (perched / walking bird, no takeoff)
  NTnj   takeoff = no, bird_judgeable = no
  TO     takeoff = yes, t0 given, in_air_at_start = 0          (phases: pre = frames j < t0, post = j >= t0)
  TOair  takeoff = yes, in_air_at_start = 1 (no perched phase)
  UNC    takeoff = unclear
  SHORT  < 10 frames (never rated)
  JAY    B190 / B191 (WAT off, not in the blind set; classified by the analyst by eye, see lens_jay.py)
Lens trace: fd2 = tag 0x4058 two stills later inside a gap-free segment (load.py; integer lag 2), DOF = dof2
(2 N c s^2 / f^2 at s = fd2, c = 0.03 mm). Box state per frame: kind = head / body / lost (multi-point frame, or the
degenerate 0,0,0,0 box)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys
import numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/park1')
from load import load  # noqa: E402

REPO = f'{PATHS.REPO}/'
SP = f'{PATHS.RAWS}/park1-work/'
OUT = SP + 'lens/'
RAW = f'{PATHS.RAWS}/shoots/park1/'
MAIN = {1: (1, 62), 2: (63, 124), 3: (125, 185), 4: (186, 238)}
JAY = (190, 191)


def ratings():
    L, F = [], []
    for k, (a, b) in MAIN.items():
        r = pd.read_csv(SP + f'park_blind/ratings_bursts_R{k}.csv')
        r = r[r.order.between(a, b)].copy()
        r['rater'] = k
        L.append(r)
        fr = pd.read_csv(SP + f'park_blind/ratings_frames_R{k}.csv')
        fr = fr[fr.id.isin(r.id)].copy()
        fr['rater'] = k
        F.append(fr)
    r = pd.concat(L, ignore_index=True)
    key = pd.read_csv(SP + 'park/blind_key.csv')[['order', 'id', 'B']]
    r = r.merge(key, on=['order', 'id'], how='left')
    assert r.B.notna().all() and r.B.is_unique and len(r) == 238
    fr = pd.concat(F, ignore_index=True).drop_duplicates(['id', 'frame'], keep='last')
    fr = fr.merge(r[['id', 'B']], on='id')
    return r, fr


def jay_labels():
    """analyst's by-eye takeoff call for the two WAT-off jay bursts (lens_jay.py writes it)."""
    try:
        return pd.read_csv(OUT + 'jay_labels.csv')
    except FileNotFoundError:
        return pd.DataFrame(columns=['B', 'takeoff', 't0', 'scene', 'clutter'])


def frames():
    f = load(keep=JAY)
    f.loc[f.af_boxes.astype(str) == '0,0,0,0', ['box_kind']] = 'lost'
    f['kind'] = np.where(f.af_mode == 'single', f.box_kind, 'lost')
    f.loc[f.af_boxes.astype(str) == '0,0,0,0', 'kind'] = 'lost'
    b0 = pd.read_csv(REPO + 'analysis-scripts/park1/phaseA/bursts_ge10.csv')
    bt = (
        f.groupby('B')
        .agg(
            n=('file', 'size'),
            ts0=('ts', 'min'),
            set=('set', 'first'),
            watoff=('watoff', 'first'),
            first=('file', 'first'),
            last=('file', 'last'),
            dir0=('dir', 'first'),
            dir1=('dir', 'last'),
            start=('time', 'first'),
        )
        .reset_index()
    )
    bt = bt.merge(b0[['B', 'run']], on='B', how='left')
    cand = bt[bt.run.notna()].sort_values('ts0')
    for i, r in bt[bt.run.isna()].iterrows():
        if r.B in JAY:
            bt.loc[i, 'run'] = 11
            continue
        c = cand[cand.set == r.set].copy()
        c['d'] = (c.ts0 - r.ts0).abs()
        c = c.sort_values('d')
        # nearest same-setting candidate burst, but only if no other-setting candidate lies between them
        if len(c):
            n0 = c.iloc[0]
            lo, hi = sorted([n0.ts0, r.ts0])
            between = cand[(cand.ts0 > lo) & (cand.ts0 < hi) & (cand.set != r.set)]
            bt.loc[i, 'run'] = n0.run if len(between) == 0 else np.nan
    r, fr = ratings()
    bt = bt.merge(r.drop(columns=['order', 'id']).rename(columns={'notes': 'rnotes'}), on='B', how='left')
    jl = jay_labels()
    for _, q in jl.iterrows():
        m = bt.B == q.B
        for c in ('takeoff', 't0', 'scene', 'clutter'):
            bt.loc[m, c] = q[c]
        bt.loc[m, 'in_air_at_start'] = 0
        bt.loc[m, 'bird_judgeable'] = 'yes'
        bt.loc[m, 'af_on_bird_pre'] = 'yes' if q.takeoff == 'yes' else 'na'
    cls = np.where(bt.n < 10, 'SHORT', '')
    cls = np.where(bt.B.isin(JAY), 'JAY', cls)
    rated = cls == ''
    cls = np.where(rated & (bt.takeoff == 'no') & (bt.bird_judgeable == 'yes'), 'NT', cls)
    cls = np.where(rated & (bt.takeoff == 'no') & (bt.bird_judgeable == 'no'), 'NTnj', cls)
    cls = np.where(rated & (bt.takeoff == 'yes') & (bt.in_air_at_start == 1), 'TOair', cls)
    cls = np.where(rated & (bt.takeoff == 'yes') & (bt.in_air_at_start == 0) & bt.t0.notna(), 'TO', cls)
    cls = np.where(rated & (bt.takeoff == 'unclear'), 'UNC', cls)
    bt['cls'] = cls
    assert (bt.cls != '').all(), bt[bt.cls == ''][['B', 'takeoff', 't0', 'in_air_at_start']]
    # species / tone
    sp = pd.read_csv(REPO + 'analysis-scripts/park1/phaseA2/species.csv')[['B', 'species', 'tone']]
    bt = bt.merge(sp, on='B', how='left')
    f = f.merge(
        bt[
            [
                'B',
                'run',
                'cls',
                't0',
                'takeoff',
                'takeoff_type',
                'scene',
                'clutter',
                'af_on_bird_pre',
                'bird_judgeable',
                'tone',
                'species',
            ]
        ],
        on='B',
        how='left',
    )
    f['phase'] = np.where(
        f.cls.isin(['TO', 'JAY']) & f.t0.notna(),
        np.where(f.j < f.t0, 'pre', 'post'),
        np.where(f.cls.isin(['NT', 'JAY']), 'perch', f.cls.str.lower()),
    )
    # box_on_bird from the main rater (TO bursts, t0-2 .. t0+14)
    fr = fr.rename(columns={'frame': 'j'})[['B', 'j', 'box_on_bird', 'rating', 'source']]
    f = f.merge(fr, on=['B', 'j'], how='left')
    ex = pd.read_csv(
        SP + 'park/h3/exif_h3.tsv',
        sep='\t',
        header=None,
        dtype=str,
        names=[
            'dir',
            'file',
            'lensdrive',
            'autoiso',
            'baseiso',
            'mev',
            'mev2',
            'expcomp',
            'cameraiso',
            'metering',
            'targetexp',
            'expmode',
            'assist',
            'eye',
            'subj',
        ],
    )
    ex['dir'] = ex.dir.str.replace('./', '', regex=False)
    ex['mev'] = pd.to_numeric(ex.mev, errors='coerce')
    lum = pd.read_csv(SP + 'park/h3/frame_lum.csv')[['dir', 'file', 'frame_mean']]
    f = f.merge(ex[['dir', 'file', 'mev', 'lensdrive', 'expmode']], on=['dir', 'file'], how='left')
    f = f.merge(lum, on=['dir', 'file'], how='left')
    f['iso'] = pd.to_numeric(f.iso, errors='coerce')
    f['D'] = 1000.0 / f.fd2  # dioptres (1/m) at the image
    f['dofD'] = f.dof2 / f.fd2**2 * 1000.0  # DOF in dioptres = 2 N c / f^2 (x1000 for 1/m)
    f = f.sort_values(['B', 'j']).reset_index(drop=True)
    return f, bt


if __name__ == '__main__':
    f, bt = frames()
    print(bt.cls.value_counts().to_dict())
    print(bt.groupby('cls').n.agg(['size', 'sum', 'median']))
