"""Perched baseline (FIELD-PARK1-PERCHED.md §6): integrity checks, run BEFORE any outcome is joined to the key.

Checks (prints ALL INTEGRITY CHECKS PASSED or the failures):
  1. working pass-A / pass-B rating files == frozen copies (sha256 vs SHA256SUMS, and byte equality);
  2. rater material hashes (ASSIGNMENT.csv, RATING-INSTRUCTIONS.md) and key hashes (key_bursts, key_images) == §2.2;
     key backups in park1-blindkey/perched/ identical to the working keys;
  3. completeness and validity of every rating row (levels, conditional fields, one row per image, order/ID = list);
  4. pass B: ASSIGNMENT_B == key_passB (rater, id, image), 62 image files present, rescue candidates re-derived from the
     frozen pass-A files with build_b.py's rule == key_passB's rescues;
  5. time order: pass-A files last written before the pass-A freeze, pass B built after it, pass-B files before theirs;
  6. settings of every sampled frame re-read from field/park1/frames.csv (exiftool maker-note fields) == key `set`;
  1b (added for C1): stage-2 rating files and stage-1/stage-2 keys == their frozen copies / backups.
Reads only; writes nothing except its stdout.  Usage: python3 integrity.py > integrity.txt
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import hashlib, os, sys
import numpy as np, pandas as pd

W = f'{PATHS.RAWS}/park1-work/'
P2 = W + 'park_blind2/'
PER = W + 'perched/'
FROZ = f'{PATHS.RAWS}/park1-blindkey/'
FAIL = []


def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def check(ok, msg):
    print(('ok    ' if ok else 'FAIL  ') + msg)
    if not ok:
        FAIL.append(msg)


# 1. frozen copies
for sub, names in [
    ('perched_passA_final', [f'perched_ratings_Q{k}.csv' for k in range(1, 5)]),
    ('perched_passB_final', [f'passB_ratings_Q{k}.csv' for k in range(1, 5)] + ['ASSIGNMENT_B.csv']),
]:
    sums = dict(l.split()[::-1] for l in open(FROZ + sub + '/SHA256SUMS') if l.strip())
    print(f'{sub}: FROZEN_AT {open(FROZ + sub + "/FROZEN_AT").read().strip()}')
    for n in names:
        work = P2 + ('passB/' if n == 'ASSIGNMENT_B.csv' else '') + n
        h = sha(work)
        check(
            h == sums[n] and open(work, 'rb').read() == open(FROZ + sub + '/' + n, 'rb').read(),
            f'{n}: working sha256 {h[:12]}… == SHA256SUMS and byte-identical to the frozen copy',
        )

# 1b. stage-2 ratings used by C1 == their frozen copy (added after the first run and the first C1 run; c1.py re-run after)
sums2 = dict(l.split()[::-1] for l in open(FROZ + 'stage2_ratings_final/SHA256SUMS') if l.strip())
for k in range(1, 5):
    n = f'stage2_ratings_S{k}.csv'
    work = W + 'park_blind/stage2/' + n
    check(
        sha(work) == sums2[n] and open(work, 'rb').read() == open(FROZ + 'stage2_ratings_final/' + n, 'rb').read(),
        f'{n}: working == stage2_ratings_final (sha256 {sha(work)[:12]}…)',
    )
for n in ['stage2_key.csv', 'blind_key.csv', 'blind_key_frames.csv']:
    check(open(W + 'park/' + n, 'rb').read() == open(FROZ + n, 'rb').read(), f'park/{n} == park1-blindkey/{n}')

# 2. material and key hashes (§2.2)
exp = {
    P2 + 'ASSIGNMENT.csv': '4f70448119e4bd2da01c0b17918bc5092acb3f02b8c4d408d0446413ba64a8a7',
    P2 + 'RATING-INSTRUCTIONS.md': '1ceedce9662f6ec6fd314a713cbef04d59ecddf6d1fdc1ef882f26c8b60daa3b',
    PER + 'key_bursts.csv': 'b2e6cc99c30a1635319474c5e98389769514acb971ea23503e47fd65240e2d86',
    PER + 'key_images.csv': 'a7508f76c44b23278e11607df3500d654113f2c089f926d96ab08eddb1e252fd',
}
for p, h in exp.items():
    check(sha(p) == h, f'{os.path.basename(p)} sha256 == §2.2 ({h[:12]}…)')
for n in ['key_bursts.csv', 'key_images.csv', 'key_passB.csv', 'check_blind.txt']:
    check(
        open(PER + n, 'rb').read() == open(FROZ + 'perched/' + n, 'rb').read(),
        f'{n}: backup in park1-blindkey/perched identical',
    )
print('key_passB.csv sha256', sha(PER + 'key_passB.csv'))

# 3. pass-A completeness and validity
kb = pd.read_csv(PER + 'key_bursts.csv', dtype={'id': str})
ki = pd.read_csv(PER + 'key_images.csv', dtype={'id': str})
kp = pd.read_csv(PER + 'key_passB.csv', dtype={'id': str})
asg = pd.read_csv(P2 + 'ASSIGNMENT.csv', dtype={'id': str})
RAT = ['sharp', 'soft', 'cant_judge']
BLUR = ['defocus', 'motion', 'unclear']
REAS = ['not_in_crop', 'other_bird', 'which_bird', 'cut_off', 'hidden', 'from_behind', 'too_small', 'other']
ZON = ['TL', 'T', 'TR', 'L', 'R', 'BL', 'B', 'BR', 'out']
ZREAS = ['not_in_crop', 'other_bird', 'which_bird', 'cut_off']


def validate(q, label, passB=False):
    bad = []
    for r in q.itertuples():
        if r.rating not in RAT:
            bad.append((r.id, r.image, 'rating'))
            continue
        if r.rating == 'sharp' and (r.blur or r.clutter_sharp or r.reason):
            bad.append((r.id, r.image, 'sharp with blur/clutter/reason'))
        if r.rating == 'soft' and (r.blur not in BLUR or r.clutter_sharp not in ('yes', 'no') or r.reason):
            bad.append((r.id, r.image, 'soft fields'))
        if r.rating == 'cant_judge':
            if r.reason not in REAS or r.blur or r.clutter_sharp not in ('', 'yes', 'no'):
                bad.append((r.id, r.image, 'cant_judge fields'))
        if not passB:
            if r.rating == 'cant_judge' and r.reason in ZREAS:
                if r.target_zone not in ZON:
                    bad.append((r.id, r.image, 'zone missing'))
            elif r.target_zone:
                bad.append((r.id, r.image, 'zone given where not asked'))
        elif r.target_zone:
            bad.append((r.id, r.image, 'pass-B zone not empty'))
    check(
        not bad,
        f'{label}: every row has valid levels and conditional fields'
        + (f' ({len(bad)} bad: {bad[:6]})' if bad else ''),
    )
    return bad


RA = []
for k in range(1, 5):
    q = pd.read_csv(P2 + f'perched_ratings_Q{k}.csv', dtype=str).fillna('')
    check(
        list(q.columns)
        == ['rater', 'order', 'id', 'image', 'rating', 'blur', 'clutter_sharp', 'reason', 'target_zone', 'notes'],
        f'Q{k} pass A: header',
    )
    for c in q.columns:
        q[c] = q[c].str.strip()
    a = asg[asg.rater == f'Q{k}']
    check((q.rater == f'Q{k}').all(), f'Q{k} pass A: rater column')
    exp_rows = {(int(o), i, im) for o, i in zip(a.order, a.id) for im in range(1, 6)}
    got = [(int(o), i, int(im)) for o, i, im in zip(q.order, q.id, q.image)]
    check(
        len(got) == len(set(got)) and set(got) == exp_rows,
        f'Q{k} pass A: {len(q)} rows == 5 x {len(a)} listed bursts, (order, id, image) = list, no duplicates, none missing',
    )
    validate(q, f'Q{k} pass A')
    RA.append(q)
RA = pd.concat(RA, ignore_index=True)
check(set(RA.id) == set(kb.id), 'pass A covers exactly the 124 key IDs')

# 4. pass B
ab = pd.read_csv(P2 + 'passB/ASSIGNMENT_B.csv', dtype={'id': str})
RB = []
for k in range(1, 5):
    q = pd.read_csv(P2 + f'passB_ratings_Q{k}.csv', dtype=str).fillna('')
    for c in q.columns:
        q[c] = q[c].str.strip()
    a = ab[ab.rater == f'Q{k}']
    got = [(int(o), i, im) for o, i, im in zip(q.order, q.id, q.image)]
    check(
        len(got) == len(set(got)) and set(got) == {(int(o), i, im) for o, i, im in zip(a.order, a.id, a.image)},
        f'Q{k} pass B: {len(q)} rows == {len(a)} assigned, (order, id, image) = ASSIGNMENT_B',
    )
    validate(q, f'Q{k} pass B', passB=True)
    RB.append(q)
RB = pd.concat(RB, ignore_index=True)
m = ab.merge(kp[['id', 'image', 'passB', 'kind']], on=['id', 'image'], how='outer', indicator=True)
check(
    (m._merge == 'both').all() and (m.rater == m.passB).all() and len(m) == 62,
    f'ASSIGNMENT_B (rater, id, image) == key_passB for all {len(m)} images; kinds {kp.kind.value_counts().to_dict()}',
)
files = sorted(f for f in os.listdir(P2 + 'passB') if f.endswith('.jpg'))
check(
    files == sorted(f'{i}_{im}.jpg' for i, im in zip(kp.id, kp.image)),
    f'passB/ holds exactly the {len(files)} keyed images',
)
# re-derive the rescue candidates with build_b.py's rule from the frozen pass-A files
cal = set(kb[kb.calibration == 1].id)
lst = dict(zip(kb.id, kb.rater))
R = RA.copy()
R['image'] = R.image.astype(int)
Z = ['TL', 'T', 'TR', 'L', 'R', 'BL', 'B', 'BR']
cand = set()
for (aid, img), g in R.groupby(['id', 'image']):
    z = g[(g.rating == 'cant_judge') & g.reason.isin(ZREAS) & g.target_zone.isin(Z)]
    if aid in cal:
        if len(z) >= 2:
            cand.add((aid, img))
    elif (z.rater == lst[aid]).any():
        cand.add((aid, img))
kr = set(zip(kp[kp.kind == 'rescue'].id, kp[kp.kind == 'rescue'].src_image.astype(int)))
check(cand == kr, f'rescues re-derived from frozen pass A ({len(cand)}) == key_passB rescues ({len(kr)})')
ctl = kp[kp.kind == 'control']
ctl_ok = all(
    ((R.id == i) & (R.image == int(s)) & R.rating.isin(['sharp', 'soft'])).any() for i, s in zip(ctl.id, ctl.src_image)
)
check(ctl_ok, f'every control ({len(ctl)}) is a pass-A image judged sharp/soft')
check(not (set(zip(ctl.id, ctl.src_image.astype(int))) & kr), 'no control is also a rescue')
# pass-B rater differs from the pass-A list rater (non-calibration)
nc = kp[~kp.id.isin(cal)]
check((nc.passB != nc.id.map(lst)).all(), 'pass-B rater != pass-A list rater for every non-calibration pass-B image')

# 5. time order
t = lambda p: os.stat(p).st_mtime
fa = pd.Timestamp(open(FROZ + 'perched_passA_final/FROZEN_AT').read().strip()).timestamp()
fb = pd.Timestamp(open(FROZ + 'perched_passB_final/FROZEN_AT').read().strip()).timestamp()
ta = max(t(P2 + f'perched_ratings_Q{k}.csv') for k in range(1, 5))
tb = max(t(P2 + f'passB_ratings_Q{k}.csv') for k in range(1, 5))
tk = t(PER + 'key_passB.csv')
fmt = lambda s: pd.Timestamp(s, unit='s', tz='Europe/Helsinki').strftime('%H:%M:%S')
check(
    ta <= fa < tk <= min(t(P2 + f'passB_ratings_Q{k}.csv') for k in range(1, 5)) and tb <= fb,
    f'time order: last pass-A write {fmt(ta)} <= pass-A freeze {fmt(fa)} < pass-B key {fmt(tk)} <= pass-B writes; '
    f'last pass-B write {fmt(tb)} <= pass-B freeze {fmt(fb)}',
)

# 6. settings from the frames' maker notes
f = pd.read_csv(
    f'{PATHS.REPO}/field/park1/frames.csv',
    low_memory=False,
    usecols=['dir', 'file', 'AFTrackingSensitivity', 'AFAccelDecelTracking', 'WholeAreaTracking'],
)
f['set_exif'] = (
    'TS'
    + f.AFTrackingSensitivity.astype(int).map('{:+d}'.format)
    + ' AD'
    + f.AFAccelDecelTracking.astype(int).map('{:+d}'.format)
)
x = ki.merge(f, on=['dir', 'file'], how='left').merge(kb[['id', 'set']], on='id')
check(
    x.set_exif.notna().all() and (x.set_exif == x.set).all(),
    f'all {len(x)} sampled frames: exiftool TS/A-D in frames.csv == key set',
)
check((x.WholeAreaTracking != 'Off').all(), 'no sampled frame has whole-area tracking off')
xp = kp.merge(f, on=['dir', 'file'], how='left').merge(kb[['id', 'set']], on='id')
check((xp.set_exif == xp.set).all(), f'all {len(xp)} pass-B frames: exiftool setting == key set')

print()
print(
    'pass-A rows per rater:',
    RA.groupby('rater').size().to_dict(),
    ' pass-B rows:',
    RB.groupby('rater').size().to_dict(),
)
print('ALL INTEGRITY CHECKS PASSED' if not FAIL else f'{len(FAIL)} CHECKS FAILED')
sys.exit(1 if FAIL else 0)
