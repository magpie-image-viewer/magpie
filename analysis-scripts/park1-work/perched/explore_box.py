"""Exploration (metadata only, no pixels, no ratings of sharpness): how often is the AF box absent / far from the
local track in the candidate bursts, and does a continuity rule agree with the stage-1 raters' box_on_bird calls on
perched (pre-t0) frames of takeoff bursts? Used to fix the box-state rule of the perched material before building.
Usage: python3 explore_box.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys
import numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/park1')
import blind as BL
from load import load, P

SP = f'{PATHS.RAWS}/park1-work/'


def state(g, W=8, thr=2.0):
    """per frame: 'none' (no subject box), 'on', 'off' (subject box far from the local track)"""
    cs = BL.centres(g)
    subj = np.array([c[4] == 'subj' for c in cs])
    cx = np.array([c[0] for c in cs])
    cy = np.array([c[1] for c in cs])
    sz = np.array([c[2] for c in cs])
    hs = [c[2] for c, s in zip(cs, subj) if s]
    ref = np.median(hs) if hs else 192
    out, dist = [], []
    n = len(cs)
    for k in range(n):
        if not subj[k]:
            out.append('none')
            dist.append(np.nan)
            continue
        nb = [q for q in range(max(0, k - W), min(n, k + W + 1)) if q != k and subj[q]]
        if len(nb) < 2:
            out.append('on')
            dist.append(np.nan)
            continue
        mx, my = np.median(cx[nb]), np.median(cy[nb])
        d = np.hypot(cx[k] - mx, cy[k] - my) / max(ref, 150)
        dist.append(d)
        out.append('off' if d > thr else 'on')
    return out, dist


def main():
    f = load()
    f = f[f.nB >= 10]
    B = []
    for r in range(1, 5):
        b = pd.read_csv(SP + f'park_blind/ratings_bursts_R{r}.csv', dtype={'id': str})
        b['rater'] = f'R{r}'
        B.append(b)
    B = pd.concat(B, ignore_index=True)
    F = []
    for r in range(1, 5):
        q = pd.read_csv(SP + f'park_blind/ratings_frames_R{r}.csv', dtype={'id': str})
        q['rater'] = f'R{r}'
        F.append(q)
    F = pd.concat(F, ignore_index=True)
    key = pd.read_csv(P + 'blind_key.csv')
    B = B.merge(key[['id', 'B']], on='id')
    per = B[(B.takeoff == 'no') & (B.bird_judgeable == 'yes')]
    rows = []
    for Bq, g in f.groupby('B'):
        g = g.sort_values('j').reset_index(drop=True)
        st, d = state(g)
        for k in range(len(g)):
            rows.append(dict(B=Bq, j=k, st=st[k], d=d[k], af_mode=g.af_mode[k], kind=g.box_kind[k]))
    S = pd.DataFrame(rows)
    Sp = S[S.B.isin(per.B)]
    print('perched candidate bursts:', Sp.B.nunique(), 'frames', len(Sp))
    print(Sp.st.value_counts().to_dict())
    print('bursts with >=1 off:', Sp[Sp.st == 'off'].B.nunique(), ' with >=1 none:', Sp[Sp.st == 'none'].B.nunique())
    print(
        'd quantiles (on-track distance, head sizes):', Sp.d.quantile([0.5, 0.9, 0.95, 0.98, 0.99]).round(2).to_dict()
    )
    # validation on pre-t0 perched frames of takeoff bursts (stage-1 main rater box_on_bird)
    tk = B[B.t0.notna()].copy()
    tk['t0'] = tk.t0.astype(int)
    F = F.merge(tk[['id', 'B', 't0', 'rater']], on=['id', 'rater'])
    pre = F[F.frame < F.t0].merge(S, left_on=['B', 'frame'], right_on=['B', 'j'])
    print('pre-t0 frames with box_on_bird call:', len(pre))
    print(pd.crosstab(pre.st, pre.box_on_bird.astype(str)))
    for thr in (1.0, 1.5, 2.0, 3.0):
        x = pre[pre.st != 'none']
        off = x.d > thr
        print(
            thr,
            'off by rule:',
            int(off.sum()),
            ' of which rater no:',
            int((off & (x.box_on_bird == 'no')).sum()),
            ' rater no total:',
            int((x.box_on_bird == 'no').sum()),
        )


if __name__ == '__main__':
    main()
