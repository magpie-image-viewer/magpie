"""Stage-2 file consistency: ratings vs manifest vs assignment vs key; stage-2 build vs stage-1 (t0 window, locatable)."""

import numpy as np, pandas as pd
from vcommon import *

r, asg, man, k2 = stage2()
b, fr = stage1()
print('ratings rows', len(r), r.groupby('rater').size().to_dict())
print('rating levels', r.rating.value_counts(dropna=False).to_dict(), ' kind', r.kind.value_counts().to_dict())
print('blur', r.blur.value_counts(dropna=False).to_dict())
print('reason', r.reason.value_counts(dropna=False).to_dict())
# each rater x assigned id x manifest image exactly once
exp = asg[['rater', 'order', 'id']].merge(man, on='id')
got = r[['rater', 'order', 'id', 'frame', 'kind']]
mm = exp.merge(got, on=['rater', 'order', 'id', 'frame', 'kind'], how='outer', indicator=True)
print('expected vs rated:', mm._merge.value_counts().to_dict(), ' dup rated', int(got.duplicated().sum()))
# REF frame numbers that also appear as ordinary frames
refs = man[man.kind == 'ref'][['id', 'frame']].rename(columns={'frame': 'ref_fr'})
print('REF per id', man[man.kind == 'ref'].groupby('id').size().value_counts().to_dict())
# key consistency
kb = b[['id', 'B', 'set', 'r1', 't0i', 'af_on_bird_pre', 'takeoff']]
kk = k2.merge(kb, on='id', how='left')
print(
    'stage2_key B / set agree with blind_key:',
    int((kk.B_x == kk.B_y).sum()),
    int((kk.set_x == kk.set_y).sum()),
    'of',
    len(kk),
)
print('stage2_key stage1_rater == main rater:', int((kk.stage1_rater == kk.r1).sum()), 'of', len(kk))
print(
    'stage-2 scope: takeoff',
    kk.takeoff.value_counts().to_dict(),
    ' af_pre',
    kk.af_on_bird_pre.value_counts().to_dict(),
    ' t0 min',
    kk.t0i.min(),
)
# should-be scope: t0 given & af_pre yes, any setting
scope = b[b.t0i.notna() & (b.af_on_bird_pre == 'yes')]
print('bursts with t0 & af_pre yes:', len(scope), ' in stage2 key:', int(scope.id.isin(k2.id).sum()))
# stage-2 rater never = own stage-1 rater
a2 = asg.merge(k2[['id', 'stage1_rater']], on='id')
print(
    'S_k rated a burst R_k handled:',
    int((a2.rater.str[1] == a2.stage1_rater.str[1]).sum()),
    '(calibration bursts included)',
)
print('   non-calibration only:', int(((a2.rater.str[1] == a2.stage1_rater.str[1]) & (a2.calibration == 0)).sum()))
# ordinary-frame manifest frames lie in t0-2..t0+14 of the MAIN rater's t0?
mf = man[man.kind == 'frame'].merge(kb, on='id')
out = mf[(mf.frame < mf.t0i - 2) | (mf.frame > mf.t0i + 14)]
print('manifest frames outside main-rater t0-2..t0+14:', len(out))
rf = man[man.kind == 'ref'].merge(kb, on='id')
print('REF frame offset from t0:', (rf.frame - rf.t0i).value_counts().sort_index().to_dict())
# locatable per stage 1: head_zone given or source 1to1 by ANY stage-1 rater (main + overlap + repeat?)
allf = []
for rr in ['R1', 'R2', 'R3', 'R4']:
    x = pd.read_csv(PB + f'ratings_frames_{rr}.csv', dtype={'id': str})
    x['who'] = rr + 'main'
    allf.append(x)
for rr in ['R2', 'R3', 'R4']:
    x = pd.read_csv(PB + f'overlap_frames_{rr}.csv', dtype={'id': str})
    x['who'] = rr + 'ovl'
    allf.append(x)
x = pd.read_csv(PB + 'repeat_frames_R1.csv', dtype={'id': str})
x['who'] = 'R1rep'
allf.append(x)
allf = pd.concat(allf, ignore_index=True)
allf['loc'] = allf.head_zone.notna() | (allf.source == '1to1')
locany = allf[allf['loc']].groupby(['id', 'frame']).who.apply(lambda s: ';'.join(sorted(s))).reset_index()
locmain = fr[fr.head_zone.notna() | (fr.source == '1to1')][['id', 'frame']]
mfr = man[man.kind == 'frame'][['id', 'frame']]
z = mfr.merge(locany, on=['id', 'frame'], how='outer', indicator=True)
print('manifest frames vs any-rater locatable (within the 87):', z[z.id.isin(k2.id)]._merge.value_counts().to_dict())
z2 = mfr.merge(locmain, on=['id', 'frame'], how='outer', indicator=True)
z2 = z2[z2.id.isin(k2.id)]
print('manifest frames vs MAIN-rater locatable:', z2._merge.value_counts().to_dict())
lo = z[(z._merge == 'right_only') & z.id.isin(k2.id)]
idB = b.set_index('id').B
print(
    '  any-rater-locatable frames missing from manifest (B, frame, raters, main-rater t0):',
    [(int(idB[i]), int(f_), w_, int(b.set_index('id').t0i[i])) for i, f_, w_ in zip(lo.id, lo.frame, lo.who)],
)
# frames the main rater marked locatable but which are a 'seq' or reason etc. -- just counts by source
print('main-rater window rows by source for 87:', fr[fr.id.isin(k2.id)].source.value_counts().to_dict())
# kind label check: a rater's 'ref' row must be at the manifest REF frame
rr_ = r[r.kind == 'ref'].merge(refs, on='id')
print('rated REF rows at wrong frame:', int((rr_.frame != rr_.ref_fr).sum()))
