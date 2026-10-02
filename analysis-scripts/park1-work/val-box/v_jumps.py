"""Validator: jumps at first loss and in flight, pixel-identical boxes after loss, af_field frozen vs rater (F-B4, F-B5 of the report)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd
import v_load as V

b, rf, m = V.load()
m = m.sort_values(['B', 'j']).copy()
m['seg'] = (m.groupby('B').ts.diff().fillna(0) > 0.07).groupby(m.B).cumsum()
g = m.groupby(['B', 'seg'])
for c in ['cx', 'cy', 'bsz', 'has_box', 'af_boxes', 'j']:
    m['p_' + c] = g[c].shift()
pair = m.has_box & (m.p_has_box == True)
d = np.hypot(m.cx - m.p_cx, m.cy - m.p_cy)
m['pair'] = pair
m['jump'] = pair & (d > 0.5 * (m.bsz + m.p_bsz))
m['jump1'] = pair & (d > m.p_bsz)  # alternative: moved more than one previous box size
m['same'] = pair & (m.af_boxes == m.p_af_boxes)
m['ratio'] = np.where(pair, m.bsz / m.p_bsz, np.nan)
t = V.fate_sample(b)
x = m.merge(t[['B', 't0', 'run']], on='B')
x['rel'] = x.j - x.t0
x = x.merge(rf[['id', 'j', 'bob', 'box_on_bird']], on=['id', 'j'], how='left')
x = x.sort_values(['B', 'j'])
x['p_bob'] = x.groupby('B').bob.shift()
fl = pd.read_csv('keyed/v_fate_takeoffs.csv')
lab = pd.read_csv(f'{PATHS.RAWS}/park1-work/box/eye/labels_S3.csv')
key = pd.read_csv(f'{PATHS.RAWS}/park1-work/box/eye/key_S3.csv')[['pid', 'B', 'rel']]
lab = lab.merge(key, on='pid')
first = x.merge(fl[fl.lost == 1][['id', 'tfl']], on='id')
first = first[first.rel == first.tfl]
print(
    'first-loss frames: %d (single box %d, none %d)'
    % (len(first), first.has_box.sum(), (first.box_on_bird == 'none').sum())
)
s = first[first.has_box]
print(
    '  S3 census rows %d; key rel == my first-loss rel for %d/%d'
    % (len(lab), int((lab.merge(s[['B', 'rel']], on=['B', 'rel']).shape[0])), len(lab))
)
print(
    '  reached by a jump (0.5 x sum of sizes): %d/%d; by jump1 (> 1 previous box size): %d; pair with previous frame exists: %d'
    % (s.jump.sum(), len(s), s.jump1.sum(), s.pair.sum())
)
print(
    '  size ratio at loss frame: median %.2f IQR %s'
    % (np.nanmedian(s.ratio), np.nanpercentile(s.ratio, [25, 75]).round(2))
)
print('  jumps at first loss:', s[s.jump][['B', 'rel', 'bsz', 'p_bsz']].to_dict('records'))
# first-loss frame vs t0-1: displacement
r0 = x[x.rel == -1][['B', 'cx', 'cy', 'bsz']].rename(columns={'cx': 'cx0', 'cy': 'cy0', 'bsz': 'bsz0'})
s = s.merge(r0, on='B')
s['disp0'] = np.hypot(s.cx - s.cx0, s.cy - s.cy0) / s.bsz0
print(
    '  first-loss box displacement from t0-1 (in t0-1 box sizes): median %.2f IQR %s; > 1: %d/%d'
    % (s.disp0.median(), s.disp0.quantile([0.25, 0.75]).round(2).values, (s.disp0 > 1).sum(), len(s))
)
# in-window jumps
wv = x[(x.rel >= 0) & (x.rel <= 14) & x.pair & (x.rel - 1 >= -1)]
jj = wv[wv.jump]
print('\nwindow t0-1..t0+14 single-box pairs %d, jumps %d' % (len(wv), len(jj)))
print('  rater before -> after:', pd.crosstab(jj.p_bob.fillna(-1), jj.bob.fillna(-1)).to_dict())
# pixel-identical after first loss, by S3 class
after = x.merge(fl[fl.lost == 1][['id', 'tfl']], on='id')
after = after[(after.rel > after.tfl) & (after.rel <= 14) & after.has_box & (after.bob == 0)]
after = after.merge(lab[['B', 'at_loss']], on='B', how='left')
print(
    '\nafter first loss, single-box frames rated off-bird: %d; pixel-identical to previous %.2f; af_field frozen %.2f'
    % (len(after), after.same.mean(), after.frozen.mean())
)
print(
    after.groupby('at_loss')
    .agg(n=('same', 'size'), same=('same', 'mean'), frozen=('frozen', 'mean'))
    .round(2)
    .to_string()
)
# perched reference: pixel-identical share on still perched birds (pre-t0, box on bird at t0-1)
pre = x[(x.rel < 0) & x.pair]
print('perched pre-t0 single-box pairs %d: pixel-identical %.2f' % (len(pre), pre.same.mean()))
# box step size after a perch loss vs perched
dd = np.hypot(after.cx - after.p_cx, after.cy - after.p_cy) / after.bsz
pdd = np.hypot(pre.cx - pre.p_cx, pre.cy - pre.p_cy) / pre.bsz
print('box step (box sizes) after loss median %.3f vs perched %.3f' % (np.nanmedian(dd), np.nanmedian(pdd)))
# frozen vs rater in window
q = x[(x.rel >= 0) & (x.rel <= 14) & x.has_box & x.bob.notna()]
tp = ((q.frozen == 1) & (q.bob == 0)).sum()
fp = ((q.frozen == 1) & (q.bob == 1)).sum()
fn = ((q.frozen == 0) & (q.bob == 0)).sum()
print(
    '\naf_field frozen vs rater off-bird (single-box, t0..t0+14): TP %d FP %d FN %d precision %.2f recall %.2f'
    % (tp, fp, fn, tp / (tp + fp), tp / (tp + fn))
)
# moved from the t0-1 spot
mv = x[(x.rel >= 0) & (x.rel <= 14) & x.has_box].merge(r0, on='B')
mv['d0'] = np.hypot(mv.cx - mv.cx0, mv.cy - mv.cy0) / mv.bsz0
print(
    'box > 0.5 t0-1 box sizes from its t0-1 spot within window: %d/%d takeoffs; at t0: %d'
    % (mv[mv.d0 > 0.5].B.nunique(), t.B.nunique(), mv[(mv.rel == 0) & (mv.d0 > 0.5)].B.nunique())
)
# step sizes in px after loss vs perched; displacement at first loss in units of the larger box
stp = np.hypot(after.cx - after.p_cx, after.cy - after.p_cy)
pst = np.hypot(pre.cx - pre.p_cx, pre.cy - pre.p_cy)
print(
    '\nstep px after loss: median %.1f, share <= 4 px %.2f, share > 0.1 box %.2f | perched: median %.1f, <= 4 px %.2f, > 0.1 box %.2f'
    % (
        np.nanmedian(stp),
        np.mean(stp <= 4),
        np.mean(dd > 0.1),
        np.nanmedian(pst),
        np.mean(pst <= 4),
        np.mean(pdd > 0.1),
    )
)
s['disp_big'] = np.hypot(s.cx - s.cx0, s.cy - s.cy0) / np.maximum(s.bsz0, s.bsz)
print(
    'first-loss displacement from t0-1 in units of the larger of the two boxes: median %.2f; > 1: %d/%d; > 0.5: %d/%d'
    % (s.disp_big.median(), (s.disp_big > 1).sum(), len(s), (s.disp_big > 0.5).sum(), len(s))
)
s = s.merge(lab[['B', 'at_loss']], on='B')
print(s.groupby('at_loss').disp_big.agg(['median', 'size']).round(2).to_string())
# geometric rule vs eye class: moved = centre > 0.5 x the larger of the two boxes from the t0-1 box
s['geo'] = np.where(s.disp_big > 0.5, 'moved', 'at_spot')
print('\ngeometric rule (0.5 x larger box) vs analyst eye class at first loss:')
print(pd.crosstab(s.geo, s.at_loss).to_string())
# rater 'none' vs metadata multi
q = x[x.box_on_bird == 'none']
print(
    "rater 'none' frames %d: metadata multi %d, single %d"
    % (len(q), (q.af_mode == 'multi').sum(), (q.af_mode == 'single').sum())
)
# jump-rule sensitivity at the first-loss frame: the 0.5 x (sum of sizes) rule is loose when the box size changes
s2 = first[first.has_box & first.pair].copy()
dd = np.hypot(s2.cx - s2.p_cx, s2.cy - s2.p_cy)
print('\nfirst-loss frames with a previous single box: %d' % len(s2))
for nm, thr in [
    ('0.5 x (sum of sizes) [report]', 0.5 * (s2.bsz + s2.p_bsz)),
    ('> previous box size', s2.p_bsz),
    ('> current box size', s2.bsz),
    ('> smaller of the two', np.minimum(s2.bsz, s2.p_bsz)),
]:
    print('  jump rule %-32s: %d' % (nm, int((dd > thr).sum())))
print('  size change > 2x at the loss frame: %d' % int(((s2.bsz / s2.p_bsz > 2) | (s2.p_bsz / s2.bsz > 2)).sum()))
