"""Shared loader for the park1 detection / AF-box analysis (FIELD-PARK1-BOX.md).

Builds one per-frame table (frames of all WAT-on bursts, plus the WAT-off jay bursts B190/B191, flagged `jay_watoff`)
with burst-level context and the blind stage-1 ratings of each burst's MAIN rater
(R1 orders 1-62, R2 63-124, R3 125-185, R4 186-238; FIELD-PARK1-ANALYSIS.md 4.1).

Sources (all read-only):
  field/park1/frames.csv                           af_field.py per-frame output (--fd-lag-cr3 2)
  analysis-scripts/park1/load.py                   B (bursts by > 1 s gap), j (frame index in B), seg, fd2 (fd lag 2), dof2
  analysis-scripts/park1/phaseA/bursts_ge10.csv    B -> run
  analysis-scripts/park1/phaseA2/species.csv       B -> species, tone
  scratchpad/park/blind_key.csv, blind_key_frames.csv    B <-> blind id / order, (id, frame) -> file
  scratchpad/park_blind/ratings_{bursts,frames}_R{1..4}.csv  main-rater calls (never written)

Frame-level box state `bs`:
  'head'  single subject box, square (Canon eye/head box)
  'body'  single subject box, not square
  'multi' many AF points listed = no subject box (orange in-focus points on the rating sheets)
  'none'  no AF data, or the degenerate 0,0,0,0 box (9 frames; af_field calls them 'head')
Degenerate boxes are also removed from box geometry, jump and flip columns.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/park1')
from load import load  # noqa: E402

REPO = f'{PATHS.REPO}/'
SP = f'{PATHS.RAWS}/park1-work/'
BLIND = SP + 'park_blind/'
KEY = SP + 'park/'
OUT = SP + 'box/'
JAY = (190, 191)
PITCH_MM = 36.0 / 8192  # R5 II pixel pitch at the 8192 px embedded JPEG

# typical body length (bill to tail, mm), field-guide values; only used for an approximate bird size in px
LEN_MM = {
    'blue tit': 115,
    'great tit': 140,
    'white wagtail': 180,
    'hooded crow': 480,
    'rook / carrion crow': 460,
    'rook': 450,
    'crow': 470,
    'corvid': 460,
    'great spotted woodpecker': 230,
    'jay': 340,
    'tree sparrow': 140,
    'leaf warbler': 110,
    'feral pigeon': 320,
    'robin': 140,
    'magpie': 450,
    'wood pigeon': 410,
    'brown thrush-sized bird': 220,
}


def species_len(s):
    if not isinstance(s, str):
        return np.nan
    for k in sorted(LEN_MM, key=len, reverse=True):
        if s.startswith(k):
            return LEN_MM[k]
    return np.nan


def main_rater(order):
    return 1 if order <= 62 else 2 if order <= 124 else 3 if order <= 185 else 4


def ratings():
    kb = pd.read_csv(KEY + 'blind_key.csv')[['order', 'id', 'B']]
    rb, rf = [], []
    for k in range(1, 5):
        b = pd.read_csv(BLIND + f'ratings_bursts_R{k}.csv')
        b['rater'] = k
        rb.append(b)
        f = pd.read_csv(BLIND + f'ratings_frames_R{k}.csv')
        f['rater'] = k
        rf.append(f)
    rb, rf = pd.concat(rb), pd.concat(rf)
    rb['main'] = rb.order.map(main_rater)
    rb = rb[rb.rater == rb.main].drop(columns=['main'])
    assert rb.order.is_unique and len(rb) == 238, len(rb)
    rb = rb.merge(kb, on=['order', 'id'], how='left')
    assert rb.B.notna().all()
    idr = rb.set_index('id').rater
    rf = rf[rf.id.map(idr) == rf.rater]  # main rater's frame calls only
    rf = rf.drop_duplicates(['id', 'frame'], keep='last')
    rf = rf.merge(rb[['id', 'B']], on='id')
    return rb, rf


def build(save=True):
    f = load(drop_watoff=True, keep=JAY)
    f['jay_watoff'] = f.B.isin(JAY)
    deg = (f.af_mode == 'single') & (f.af_boxes.astype(str) == '0,0,0,0')
    f['degenerate'] = deg
    f['bs'] = np.where(
        deg,
        'none',
        np.where(
            f.af_mode == 'multi',
            'multi',
            np.where(f.af_mode == 'single', np.where(f.box_kind == 'head', 'head', 'body'), 'none'),
        ),
    )
    for c in ['box_cx', 'box_cy', 'box_w', 'box_h', 'box_size']:
        f.loc[deg, c] = np.nan
    f.loc[deg, ['jump', 'kind_flip', 'frozen']] = 0
    f['single'] = f.bs.isin(['head', 'body'])
    # burst context
    bt = pd.read_csv(REPO + 'analysis-scripts/park1/phaseA/bursts_ge10.csv')[['B', 'run']]
    sp = pd.read_csv(REPO + 'analysis-scripts/park1/phaseA2/species.csv')[['B', 'species', 'tone', 'flight_sky']]
    f = f.merge(bt, on='B', how='left').merge(sp, on='B', how='left')
    f.loc[f.B.isin(JAY), 'run'] = 11  # the jay bursts sit inside run 11 in time (15:14, TS-2 AD+2)
    rb, rf = ratings()
    rbc = rb[
        [
            'B',
            'order',
            'id',
            'rater',
            'takeoff',
            'takeoff_type',
            't0',
            'in_air_at_start',
            'af_on_bird_pre',
            'bird_judgeable',
            'scene',
            'clutter',
            'notes',
        ]
    ].rename(columns={'notes': 'bnotes'})
    f = f.merge(rbc, on='B', how='left')
    rfc = rf[['B', 'frame', 'rating', 'reason', 'source', 'head_zone', 'box_on_bird', 'notes']].rename(
        columns={'frame': 'j', 'notes': 'fnotes'}
    )
    f = f.merge(rfc, on=['B', 'j'], how='left')
    f['rel'] = f.j - f.t0
    f['len_mm'] = f.species.map(species_len)
    f['bird_px'] = f.fl * f.len_mm / f.fd_mm / PITCH_MM  # approximate bird length in px (8192 wide)
    f = f.sort_values(['B', 'j']).reset_index(drop=True)
    # burst sets
    nB = f.groupby('B').file.transform('size')
    f['bset'] = np.where(
        f.B.isin(JAY),
        'jay_watoff',
        np.where(
            nB < 10,
            'short',
            np.where(f.takeoff == 'yes', 'takeoff', np.where(f.takeoff == 'no', 'no_takeoff', 'unclear')),
        ),
    )
    if save:
        f.to_pickle(OUT + 'frames_box.pkl')
    return f


if __name__ == '__main__':
    f = build()
    print(f.shape, f.B.nunique())
    print(f.groupby('bset').agg(bursts=('B', 'nunique'), frames=('file', 'size')))
    print(f.bs.value_counts())
