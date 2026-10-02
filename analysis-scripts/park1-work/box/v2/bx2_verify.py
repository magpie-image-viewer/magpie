import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import warnings

warnings.filterwarnings('ignore')
"""Independent re-computation of key box numbers (FIELD-PARK1-BOX.md, validator pass 2026-09-24).

usage: python3 bx2_verify.py > verify.txt
Does not import bx_*.py: reads field/park1/frames.csv via analysis-scripts/park1/load.py, the stage-1 ratings and
the blind key directly, maps ratings by (dir, file) through blind_key_frames.csv (not by frame index), and recomputes
set sizes, the fate-sample per-frame box_on_bird curve, KM first loss, the TS endpoint means and the flicker rates.
"""
import sys, numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/park1')
from load import load

SP = f'{PATHS.RAWS}/park1-work/'
f = load(drop_watoff=True, keep=(190, 191))
kf = pd.read_csv(SP + 'park/blind_key_frames.csv')
kb = pd.read_csv(SP + 'park/blind_key.csv')[['order', 'id', 'B']]
rb = pd.concat([pd.read_csv(SP + f'park_blind/ratings_bursts_R{k}.csv').assign(rater=k) for k in range(1, 5)])
rf = pd.concat([pd.read_csv(SP + f'park_blind/ratings_frames_R{k}.csv').assign(rater=k) for k in range(1, 5)])
main = lambda o: 1 if o <= 62 else 2 if o <= 124 else 3 if o <= 185 else 4
rb = rb[rb.rater == rb.order.map(main)].merge(kb, on=['order', 'id'])
print('bursts rated by main rater:', len(rb), '| takeoff calls:', rb.takeoff.value_counts().to_dict())
rf = rf.merge(rb[['id', 'rater']], on=['id', 'rater'])  # main rater's frames only
rf = rf.merge(kf[['id', 'frame', 'dir', 'file']], on=['id', 'frame'], how='left')
assert rf.file.notna().all()
rf = rf.drop_duplicates(['id', 'frame'], keep='last')
f = f.merge(rf[['dir', 'file', 'box_on_bird']], on=['dir', 'file'], how='left')
f = f.merge(rb[['B', 'takeoff', 't0', 'af_on_bird_pre', 'takeoff_type']], on='B', how='left')
deg = (f.af_mode == 'single') & (f.af_boxes.astype(str) == '0,0,0,0')
f['sgl'] = (f.af_mode == 'single') & ~deg
f['hd'] = f.sgl & (f.box_kind == 'head')
nB = f.groupby('B').file.transform('size')
print(
    'bursts WAT-on + jay:', f.B.nunique(), '| >= 10 frames:', f[nB >= 10].B.nunique(), '| < 10:', f[nB < 10].B.nunique()
)
S = rb[(rb.takeoff == 'yes') & (rb.af_on_bird_pre == 'yes') & (rb.t0 >= 1)].B
print('fate sample:', len(S))
t = f[f.B.isin(S)].copy()
t['rel'] = t.j - t.t0
w = t[(t.rel >= 0) & (t.rel <= 14)].copy()
w['bob'] = w.box_on_bird.map({'yes': 1, 'no': 0, 'none': 0})
print('rated frames in window:', int(w.bob.notna().sum()))
print('per-frame on-bird share by rel:', ' '.join('%d:%.2f' % (k, v) for k, v in w.groupby('rel').bob.mean().items()))
# KM
fo = w[w.bob == 0].groupby('B').rel.min()
last = w.groupby('B').rel.max()
S_ = 1.0
out = []
for k in range(15):
    risk = sum(1 for B in S if (B in fo.index and fo[B] >= k) or (B not in fo.index and last[B] >= k))
    ev = int((fo == k).sum())
    S_ *= 1 - ev / risk if risk else 1
    out.append('%d:%.3f' % (k, S_))
print('KM S(k):', ' '.join(out))
share = w.groupby('B').bob.mean()
nr = w.groupby('B').bob.count()
st = (
    f.groupby('B').AFTrackingSensitivity.first().astype(int).astype(str)
    + '/'
    + f.groupby('B').AFAccelDecelTracking.first().astype(int).astype(str)
)
d = pd.DataFrame(dict(share=share, nr=nr, set=st.reindex(share.index)))
d = d[(d.nr >= 5) & (d.index != 1)]
for s in ['-2/2', '2/2']:
    x = d[d.set == s].share
    print('TS endpoint %s: n=%d mean %.3f' % (s, len(x), x.mean()))
# flicker: head<->body per s over single-box 30 fps pairs
f = f.sort_values(['B', 'j'])
p = f.groupby('B').shift(1)
ok = (p.seg == f.seg) & f.sgl & p.sgl.fillna(False).astype(bool)
fl = ok & (f.hd != p.hd.fillna(False).astype(bool))
nt = f.B.isin(rb[rb.takeoff == 'no'].B)
print('no-takeoff pooled flips/s: %.2f (pairs %d)' % (30 * fl[nt].sum() / ok[nt].sum(), ok[nt].sum()))
pre = f.B.isin(rb[rb.takeoff == 'yes'].B) & (f.j < f.t0)
print('takeoff pre-t0 pooled flips/s: %.2f (pairs %d)' % (30 * fl[pre].sum() / ok[pre].sum(), ok[pre].sum()))
# constant AF settings across all 7,389 files (guide check c)
fa = pd.read_csv(f'{PATHS.REPO}/field/park1/frames.csv', low_memory=False)
print('files:', len(fa))
for c in [
    'SubjectSwitching',
    'InitialAFPointInServo',
    'ServoAFCharacteristics',
    'SubjectToDetect',
    'EyeDetection',
    'ActionPriority',
    'AIServoFirstImage',
    'AIServoSecondImage',
    'ContinuousDrive',
    'ShutterMode',
]:
    print('  %-22s %s' % (c, fa[c].value_counts(dropna=False).to_dict()))
# blind sheet frame index vs load.py j (the bx_load merge relies on frame == j)
kk = kf.merge(load(drop_watoff=True)[['dir', 'file', 'B', 'j']], on=['dir', 'file'], how='left')
print(
    'blind key frames %d, unmatched %d, B mismatch %d, frame != j %d'
    % (len(kk), kk.j.isna().sum(), (kk.B_x != kk.B_y).sum(), (kk.frame != kk.j).sum())
)
