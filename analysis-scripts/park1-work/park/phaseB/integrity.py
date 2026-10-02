"""Phase B integrity checks, run BEFORE any outcome by setting is computed.
1. working stage-2 rating files == frozen pre-unblind copy (sha256 vs SHA256SUMS, and byte compare);
2. key / assignment / manifest hashes against the values recorded in FIELD-PARK1-ANALYSIS.md §4 / §4.1;
3. completeness: every assigned stage-2 image rated exactly once by its rater, valid levels only;
4. stage2_key consistent with ASSIGNMENT.csv and blind_key.csv; file mtimes (stage-1 ratings predate the stage-2 build).
Usage: python3 integrity.py > integrity.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import filecmp, hashlib, os, time
import pandas as pd
from common import PB, S2, KEY

FROZEN = f'{PATHS.RAWS}/park1-blindkey/stage2_ratings_final/'


def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def mt(p):
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(os.path.getmtime(p)))


ok = True
print('== 1. working stage-2 ratings vs frozen copy', FROZEN)
print('FROZEN_AT', open(FROZEN + 'FROZEN_AT').read().strip())
sums = dict(l.split()[::-1] for l in open(FROZEN + 'SHA256SUMS') if l.strip())
for s in range(1, 5):
    fn = f'stage2_ratings_S{s}.csv'
    w, fz = sha(S2 + fn), sha(FROZEN + fn)
    same = filecmp.cmp(S2 + fn, FROZEN + fn, shallow=False)
    good = w == fz == sums[fn] and same
    ok &= good
    print(
        f'{fn}: working {w[:16]} frozen {fz[:16]} SHA256SUMS {sums[fn][:16]} bytes-equal {same} mtime {mt(S2 + fn)} -> {"OK" if good else "MISMATCH"}'
    )

print('\n== 2. key / manifest hashes (expected prefixes from §4, §4.1)')
exp = {
    KEY + 'stage2_key.csv': '07dc777b',
    S2 + 'ASSIGNMENT.csv': '935c195e',
    S2 + 'manifest_stage2.csv': '0eed8d5c',
    KEY + 'blind_key.csv': '7171b49b',
    KEY + 'blind_key_frames.csv': 'b0ac8add',
    PB + 'manifest.csv': '509b1ca5',
}
for p, e in exp.items():
    h = sha(p)
    good = h.startswith(e)
    ok &= good
    print(f'{p}: {h[:16]} expected {e} -> {"OK" if good else "MISMATCH"}')
bk = f'{PATHS.RAWS}/park1-blindkey/'
for fn in ('stage2_key.csv', 'blind_key.csv', 'blind_key_frames.csv'):
    good = filecmp.cmp(KEY + fn, bk + fn, shallow=False)
    ok &= good
    print(f'backup {bk + fn} identical to working key: {good}')

print('\n== 3. completeness of stage-2 ratings')
man = pd.read_csv(S2 + 'manifest_stage2.csv', dtype={'id': str})
asg = pd.read_csv(S2 + 'ASSIGNMENT.csv', dtype={'id': str})
for s in range(1, 5):
    d = pd.read_csv(S2 + f'stage2_ratings_S{s}.csv', dtype={'id': str})
    a = asg[asg.rater == f'S{s}']
    e = man[man.id.isin(a.id)][['id', 'frame', 'kind']]
    m = e.merge(d[['id', 'frame', 'kind']], how='outer', indicator=True)
    dup = d.duplicated(['id', 'frame', 'kind']).sum()
    lev = d.rating.isin(['sharp', 'soft', 'cant_judge']).all()
    oid = d[['order', 'id']].drop_duplicates().merge(a[['order', 'id']], how='left', indicator=True)
    good = (
        (m._merge == 'both').all() and dup == 0 and lev and (oid._merge == 'both').all() and len(d) == a.n_images.sum()
    )
    ok &= good
    print(
        f'S{s}: rows {len(d)} expected {len(e)} (ASSIGNMENT n_images {a.n_images.sum()}), missing {(m._merge == "left_only").sum()}, '
        f'extra {(m._merge == "right_only").sum()}, duplicates {dup}, levels valid {lev}, order/id match {(oid._merge == "both").all()} -> {"OK" if good else "FAIL"}'
    )

print('\n== 4. key consistency and file times')
k2 = pd.read_csv(KEY + 'stage2_key.csv', dtype={'id': str})
key = pd.read_csv(KEY + 'blind_key.csv', dtype={'id': str})
own = asg[asg.calibration == 0].groupby('id').rater.first()
calids = set(asg[asg.calibration == 1].id)
c1 = (
    all(own.get(i, 'all') == r for i, r in zip(k2.id, k2.stage2_rater) if i not in calids)
    and set(k2[k2.stage2_rater == 'all'].id) == calids
)
m = k2.merge(key[['id', 'B', 'set']], on='id', suffixes=('', '_k'))
c2 = len(m) == len(k2) and (m.B == m.B_k).all() and (m.set == m.set_k).all()
c3 = set(k2.id) == set(man.id) == set(asg.id)
ok &= c1 and c2 and c3
print(f'stage2_key.stage2_rater == ASSIGNMENT (own bursts; calibration = "all"): {c1}')
print(f'stage2_key (B, set) == blind_key: {c2}; same 87 IDs in key, manifest, ASSIGNMENT: {c3} ({len(k2)} bursts)')
print('mtimes: stage-2 build (manifest_stage2.csv)', mt(S2 + 'manifest_stage2.csv'))
for r in range(1, 5):
    print(
        f'  ratings_bursts_R{r}.csv {mt(PB + f"ratings_bursts_R{r}.csv")}  ratings_frames_R{r}.csv {mt(PB + f"ratings_frames_R{r}.csv")}'
    )
late = [
    r
    for r in range(1, 5)
    for p in (f'ratings_bursts_R{r}.csv', f'ratings_frames_R{r}.csv')
    if os.path.getmtime(PB + p) > os.path.getmtime(S2 + 'manifest_stage2.csv')
]
print('stage-1 files modified after the stage-2 build:', late or 'none')
print('\nALL INTEGRITY CHECKS', 'PASSED' if ok and not late else 'FAILED')
