# THROWAWAY spike code (motion into Fusion, 2026-10-11). Not runtime. Labels and Blur Meter quality. Human labels only.
import numpy as np
from mlib import *

d = load()
n = len(d['y'])
print('labelled frames with a viewer row', n, ' with p', int(d['ok'].sum()))
print('by folder:', {f: int((d['folder'] == f).sum()) for f in np.unique(d['folder'])})
print('in 854 table', int(d['in854'].sum()))
mo = d['motion'] == 1
print(
    'motion-tagged',
    int(mo.sum()),
    ' with grade',
    int((mo & (d['grade'] >= 0)).sum()),
    ' grade dist (v,s,sl,sh):',
    np.bincount(d['grade'][mo & (d['grade'] >= 0)].astype(int), minlength=4).tolist(),
    ' without grade',
    int((mo & (d['grade'] < 0)).sum()),
)
print('motion-tagged in 854 table:', int((mo & (d['in854'] == 1)).sum()))
for nm, f in BANDS:
    m = f(d['iso'])
    print(
        f'{nm}: frames {int(m.sum())}, motion {int((m & mo).sum())} ({(m & mo).sum() / max(1, m.sum()):.3f}), graded sharp(non-motion) {int((m & (d["y"] == 1)).sum())}'
    )
iso = d['iso']
for lo, hi in [(0, 1000), (1000, 2000), (2000, 4000), (4000, 8000), (8000, 20000), (20000, 1e9)]:
    m = (iso >= lo) & (iso < hi)
    print(f'ISO {lo}-{hi}: n {int(m.sum())}, motion {int((m & mo).sum())}')
print(
    'shutter of motion-tagged (s):',
    np.percentile(d['exp_s'][mo], [0, 25, 50, 75, 100]).round(5).tolist(),
    ' others:',
    np.percentile(d['exp_s'][~mo], [0, 25, 50, 75, 100]).round(5).tolist(),
)
print('1/shutter bins motion share:')
for lo, hi in [
    (0, 1 / 2000),
    (1 / 2000, 1 / 1000),
    (1 / 1000, 1 / 500),
    (1 / 500, 1 / 250),
    (1 / 250, 1 / 60),
    (1 / 60, 100),
]:
    m = (d['exp_s'] >= lo) & (d['exp_s'] < hi)
    print(f'  exp {lo:.5f}-{hi:.5f}: n {int(m.sum())}, motion {int((m & mo).sum())}')
# Blur Meter quality
b = d['blur_px']
have = np.isfinite(b)
print(
    '\nBlur Meter: reading present',
    int(have.sum()),
    'of',
    n,
    '; tiles>=3',
    int((d['blur_tiles'] >= 3).sum()),
    ' tiles 1-2',
    int(((d['blur_tiles'] > 0) & (d['blur_tiles'] < 3)).sum()),
    ' tiles 0',
    int((d['blur_tiles'] == 0).sum()),
    ' nan tiles',
    int(np.isnan(d['blur_tiles']).sum()),
)
rel = have & (d['blur_tiles'] >= 3)
mot_gt = mo.astype(float)
print('AUC blur px vs motion tag (all readings):', fmt(boot(d['bgroup'], lambda w: wauc(np.nan_to_num(b), mot_gt, w))))
print(
    'AUC blur px vs motion tag (tiles>=3 only, n %d, motion %d):' % (rel.sum(), (rel & mo).sum()),
    fmt(boot(d['bgroup'][rel], lambda w: wauc(b[rel], mot_gt[rel], w))),
)
# vs sharp-not-motion
neg = rel & ((mo) | (d['y'] == 1))
print(
    'AUC blur px: motion-tagged vs graded-sharp non-motion (tiles>=3), n %d:' % neg.sum(),
    fmt(boot(d['bgroup'][neg], lambda w: wauc(b[neg], mot_gt[neg], w))),
)
print('\nunsure share (tiles<3 or no reading) by ISO band:')
for nm, f in BANDS:
    m = f(d['iso'])
    u = (~rel) & m
    print(
        f'  {nm}: {int(u.sum())}/{int(m.sum())} = {u.sum() / max(1, m.sum()):.3f}; among motion-tagged {int((u & mo).sum())}/{int((m & mo).sum())}'
    )
print('by box size (px, embedded jpeg frame):')
bs = d['box_size']
for lo, hi in [(0, 250), (250, 400), (400, 600), (600, 1000), (1000, 1e9)]:
    m = (bs >= lo) & (bs < hi)
    u = (~rel) & m
    print(
        f'  box {lo}-{hi}: n {int(m.sum())}, unsure {u.sum() / max(1, m.sum()):.3f}, median blur px {np.nanmedian(b[m & rel]) if (m & rel).any() else np.nan:.1f}, motion-tag {int((m & mo).sum())}'
    )
print('blur px percentiles by group (tiles>=3): sharp-nonmotion, motion-tagged, grade soft/verysoft non-motion')
for nm, m in [
    ('sharp', rel & (d['y'] == 1)),
    ('motion', rel & mo),
    ('soft/vsoft', rel & ~mo & (d['grade'] >= 0) & (d['grade'] <= 1)),
    ('slight', rel & ~mo & (d['grade'] == 2)),
]:
    print(f'  {nm}: n {int(m.sum())}, p10/50/90/99 {np.percentile(b[m], [10, 50, 90, 99]).round(1).tolist()}')
for nm, f in BANDS:
    m = rel & f(d['iso'])
    s1 = m & (d['y'] == 1)
    print(
        f'  {nm} sharp: median blur {np.median(b[s1]):.1f}, p90 {np.percentile(b[s1], 90):.1f} (n {int(s1.sum())}); motion median {np.median(b[m & mo]) if (m & mo).any() else np.nan:.1f} (n {int((m & mo).sum())})'
    )
    mm = m & ((d['y'] == 1) | mo)
    if (mm & mo).sum() > 3:
        print(
            '     AUC vs motion within band',
            fmt(boot(d['bgroup'][mm], lambda w: wauc(b[mm], mot_gt[mm], w))),
            'n',
            int(mm.sum()),
        )
print(
    'saturated (blur_px >= 0.95 blur_max):',
    int((rel & (b >= 0.95 * d['blur_max'])).sum()),
    ' capped (meas > cap):',
    int((rel & (d['blur_meas'] > d['blur_cap'] + 1e-6)).sum()),
)
print(
    '\nfailure candidates: graded sharp non-motion with blur >= 30 px (tiles>=3):',
    int((rel & (d['y'] == 1) & (b >= 30)).sum()),
    'of',
    int((rel & (d['y'] == 1)).sum()),
)
print('motion-tagged with blur < 15 px (miss):', int((rel & mo & (b < 15)).sum()), 'of', int((rel & mo).sum()))
