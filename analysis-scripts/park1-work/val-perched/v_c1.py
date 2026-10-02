"""C1 re-derived: stage-2 pre-t0 (t0-2, t0-1 'frame' images) vs perched E1 subject-box images; plus REF-copy
split, t0-1 vs t0-2, distance. Own loader for stage 1/2 (frozen stage-2 copies)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
from vcommon import *

S2F = f'{PATHS.RAWS}/park1-blindkey/stage2_ratings_final'
RANGES = {'R1': (1, 62), 'R2': (63, 124), 'R3': (125, 185), 'R4': (186, 238)}
bk = {(int(r['order']), r['id']): r for r in rd(f'{W}/park/blind_key.csv')}
s1 = {}
for R, (lo, hi) in RANGES.items():
    for r in rd(f'{W}/park_blind/ratings_bursts_{R}.csv'):
        o = int(r['order'])
        if lo <= o <= hi:
            k = bk[(o, r['id'])]
            r['B'] = int(k['B'])
            r['run'] = int(k['run'])
            r['fd_m'] = float(k['fd_m'])
            r['set'] = k['set']
            s1[r['B']] = r
assert len(s1) == 238
k2 = {r['id']: r for r in rd(f'{W}/park/stage2_key.csv')}
S2 = [r for s in '1234' for r in rd(f'{S2F}/stage2_ratings_S{s}.csv')]
for r in S2:
    r['B'] = int(k2[r['id']]['B'])
    r['cal2'] = k2[r['id']]['calibration'] == '1'
    r['frame'] = int(r['frame'])
# REF frame per (burst, rater)
ref = {}
for r in S2:
    if r['kind'] == 'ref':
        ref[(r['B'], r['rater'])] = r['frame']
refB = defaultdict(set)
for (b, q), f in ref.items():
    refB[b].add(f)
pre = []
for r in S2:
    if r['kind'] != 'frame':
        continue
    t0 = s1[r['B']]['t0']
    if t0 in ('', None):
        continue
    t0 = int(float(t0))
    if r['frame'] in (t0 - 2, t0 - 1):
        r['rel'] = r['frame'] - t0
        r['isref'] = r['frame'] in refB[r['B']]
        pre.append(r)
imgs = defaultdict(list)
for r in pre:
    imgs[(r['B'], r['frame'])].append(r)
print(
    'stage-2 bursts with frames',
    len({r['B'] for r in S2 if r['kind'] == 'frame'}),
    '; pre-t0 bursts',
    len({b for b, f in imgs}),
    'images',
    len(imgs),
    'rater rows',
    len(pre),
)
J = {
    k: np.mean([x['rating'] == 'sharp' for x in v if x['rating'] in ('sharp', 'soft')])
    for k, v in imgs.items()
    if any(x['rating'] in ('sharp', 'soft') for x in v)
}
print(
    'judged images',
    len(J),
    'bursts',
    len({b for b, f in J}),
    'runs',
    len({s1[b]['run'] for b, f in J}),
    'rows',
    Counter(x['rating'] for x in pre),
)
print(
    'af_on_bird_pre',
    Counter(s1[b]['af_on_bird_pre'] for b in {b for b, f in imgs}),
    'takeoff',
    Counter(s1[b]['takeoff'] for b in {b for b, f in imgs}),
)
E1rows = [r for r in A if r['box'] in ('head', 'body')]
P = image_share(E1rows)
perB = defaultdict(list)
for (i, im), v in P.items():
    perB[i].append(v)


def two_group(Jd, label, perched=perB, nb=10000, seed=13):
    g2 = defaultdict(list)
    for (b, f), v in Jd.items():
        g2[b].append(v)
    s2s = np.array([sum(v) for v in g2.values()])
    s2n = np.array([len(v) for v in g2.values()])
    pps = np.array([sum(v) for v in perched.values()])
    ppn = np.array([len(v) for v in perched.values()])
    rng = np.random.default_rng(seed)
    i2 = rng.integers(0, len(s2s), (nb, len(s2s)))
    ip = rng.integers(0, len(pps), (nb, len(pps)))
    bd = s2s[i2].sum(1) / s2n[i2].sum(1) - pps[ip].sum(1) / ppn[ip].sum(1)
    m2 = s2s.sum() / s2n.sum()
    mp = pps.sum() / ppn.sum()
    print(
        f'{label}: stage2 {m2:.3f} ({s2n.sum()} img, {len(s2s)} bursts) perched {mp:.3f} ({ppn.sum()}, {len(pps)}) '
        f'diff {m2 - mp:+.3f} [{np.percentile(bd, 2.5):+.3f},{np.percentile(bd, 97.5):+.3f}]'
    )
    return m2 - mp


two_group(J, 'C1 main')
isref = {k: any(x['isref'] for x in imgs[k]) for k in imgs}
print(
    'pre-t0 images that are a REF frame:',
    sum(isref.values()),
    'of',
    len(imgs),
    ' at t0-1:',
    sum(v for k, v in isref.items() if k[1] - int(float(s1[k[0]]['t0'])) == -1),
)
two_group({k: v for k, v in J.items() if not isref[k]}, 'C1 REF copies dropped')
two_group({k: v for k, v in J.items() if isref[k]}, 'C1 REF copies only')
rel = {k: k[1] - int(float(s1[k[0]]['t0'])) for k in imgs}
for d in (-1, -2):
    two_group({k: v for k, v in J.items() if rel[k] == d}, f'C1 t0{d} only')
    two_group({k: v for k, v in J.items() if rel[k] == d and not isref[k]}, f'C1 t0{d} only, REF dropped')
# REF-copy rate by position
for d in (-1, -2):
    ks = [k for k in imgs if rel[k] == d]
    print(
        f' t0{d}: images {len(ks)}, REF copies {sum(isref[k] for k in ks)}, sharp share REF copies {np.mean([J[k] for k in ks if isref[k] and k in J]):.3f}, non-REF {np.mean([J[k] for k in ks if not isref[k] and k in J]):.3f}'
    )
# within stage 2: t0-1 vs t0-2 paired over bursts
pb1 = defaultdict(dict)
for k, v in J.items():
    pb1[k[0]][rel[k]] = v
both = [b for b, d in pb1.items() if -1 in d and -2 in d]
w = np.array([pb1[b][-1] - pb1[b][-2] for b in both])
rng = np.random.default_rng(3)
sf = rng.choice([-1, 1], (20000, len(w)))
p = np.mean(np.abs((sf * w).mean(1)) >= abs(w.mean()) - 1e-12)
bw = w[rng.integers(0, len(w), (10000, len(w)))].mean(1)
print(
    f't0-1 minus t0-2 within burst: {w.mean():+.3f} [{np.percentile(bw, 2.5):+.3f},{np.percentile(bw, 97.5):+.3f}] n {len(w)} p {p:.4f}'
)
# same without any REF copy
pb2 = defaultdict(dict)
for k, v in J.items():
    if not isref[k]:
        pb2[k[0]][rel[k]] = v
both2 = [b for b, d in pb2.items() if -1 in d and -2 in d]
w2 = np.array([pb2[b][-1] - pb2[b][-2] for b in both2])
sf = rng.choice([-1, 1], (20000, len(w2)))
print(
    f'  REF dropped: {w2.mean():+.3f} n {len(w2)} p {np.mean(np.abs((sf * w2).mean(1)) >= abs(w2.mean()) - 1e-12):.4f}'
)
# discordance: bursts where exactly one of t0-1/t0-2 is the REF
one = [b for b in both if isref.get((b, int(float(s1[b]['t0'])) - 1)) != isref.get((b, int(float(s1[b]['t0'])) - 2))]
print(
    '  bursts with both, where exactly one of the two is a REF copy:',
    len(one),
    'of',
    len(both),
    ' of which REF is t0-1:',
    sum(isref.get((b, int(float(s1[b]['t0'])) - 1)) for b in one),
)
w3 = np.array([pb1[b][-1] - pb1[b][-2] for b in both if b not in one])
sf = rng.choice([-1, 1], (20000, len(w3)))
print(
    f'  bursts with REF status equal on both frames: {w3.mean():+.3f} n {len(w3)} p {np.mean(np.abs((sf * w3).mean(1)) >= abs(w3.mean()) - 1e-12):.4f}'
)
w4 = np.array(
    [
        pb1[b][-1] - pb1[b][-2]
        for b in both
        if not isref.get((b, int(float(s1[b]['t0'])) - 1)) and not isref.get((b, int(float(s1[b]['t0'])) - 2))
    ]
)
sf = rng.choice([-1, 1], (20000, len(w4)))
print(
    f'  bursts where neither is a REF copy: {w4.mean():+.3f} n {len(w4)} p {np.mean(np.abs((sf * w4).mean(1)) >= abs(w4.mean()) - 1e-12):.4f}'
)
# REF chooser: stage-1 main rater 'latest sharp frame in t0-8..t0-1' => REF at t0-1 when t0-1 rated sharp by stage-1
# distance
d2 = [s1[b]['fd_m'] for b in {k[0] for k in J}]
d1 = [float(KB[i]['fd_m']) for i in perB]
print(f'distance median: pre-t0 bursts {np.median(d2):.1f} m, perched {np.median(d1):.1f} m')
