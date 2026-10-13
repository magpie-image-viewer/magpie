"""Off-by-one check of the stage-2 frame labels: for a random sample of stage-2 images, correlate the crop's pixels
with the same rectangle in raw frames f-1, f, f+1 of the keyed burst (full-size JPEG from the CR3 via exiftool).
The source frame must be f. Uses the analyst's crops_geometry.csv only for the rectangle position.
Keyed intermediates stay in keyed/; the printed output is keyed by B."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import io, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
from PIL import Image
from vcommon import *

RAW = f'{PATHS.RAWS}/shoots/park1/'
geo = pd.read_csv(W + 'park/phaseB/crops_geometry.csv')
kf = pd.read_csv(KEY + 'blind_key_frames.csv', dtype={'id': str})
man = pd.read_csv(S2D + 'manifest_stage2.csv', dtype={'id': str})
k2 = pd.read_csv(KEY + 'stage2_key.csv', dtype={'id': str})
man = man.merge(k2[['id', 'B']], on='id')
g = man.merge(geo, on=['B', 'frame', 'kind'], how='left', validate='1:1')
assert g.x0.notna().all()
rng = np.random.default_rng(int(sys.argv[1]) if len(sys.argv) > 1 else 7)
prim = pd.read_csv(V + 'v_bursts_primary.csv').B
pick = pd.concat(
    [
        g[g.B.isin(prim) & (g.kind == 'frame')].sample(16, random_state=rng.integers(1e9)),
        g[~g.B.isin(prim) & (g.kind == 'frame')].sample(6, random_state=rng.integers(1e9)),
        g[g.kind == 'ref'].sample(6, random_state=rng.integers(1e9)),
    ]
)
nB = kf.groupby('B').frame.max()


def full(dirn, fn):
    out = subprocess.run(['exiftool', '-b', '-JpgFromRaw', RAW + dirn + '/' + fn], capture_output=True).stdout
    return np.asarray(Image.open(io.BytesIO(out)).convert('L'), float)


def one(row):
    crop = np.asarray(Image.open(S2D + row.file).convert('L'), float)[20:, :]
    res = {}
    for d in (-1, 0, 1):
        f_ = row.frame + d
        if f_ < 0 or f_ > nB[row.B]:
            continue
        kk = kf[(kf.B == row.B) & (kf.frame == f_)].iloc[0]
        im = full(kk.dir, kk.file)
        x0, y0, x1, y1 = int(row.x0), int(row.y0), int(row.x1), int(row.y1)
        sub = im[max(y0, 0) : y1, max(x0, 0) : x1]
        h, w = min(sub.shape[0], crop.shape[0]), min(sub.shape[1], crop.shape[1])
        a, b_ = sub[:h, :w].ravel(), crop[:h, :w].ravel()
        res[d] = np.corrcoef(a, b_)[0, 1]
    return row.B, row.frame, row.kind, res


with ThreadPoolExecutor(8) as ex:
    out = list(ex.map(one, [r for _, r in pick.iterrows()]))
ok = 0
for B_, fr_, kind, res in out:
    best = max(res, key=res.get)
    ok += best == 0
    print(
        f'B{B_:3d} frame {fr_:2d} {kind:5s} r(f-1, f, f+1) = '
        + ', '.join(f'{d:+d}:{v:.4f}' for d, v in sorted(res.items()))
        + ('' if best == 0 else '   <-- best is not f')
    )
print(f'{ok}/{len(out)} images: source frame = labelled frame')
