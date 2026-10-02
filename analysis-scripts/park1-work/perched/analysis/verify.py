"""Perched baseline §6.10: independent re-derivation of the headline numbers without common.py / ctests.py
(plain csv + dict code, no numpy/pandas): E1 main mean p_b, E1 pooled, E3 pooled difference, calibration Fleiss kappa,
control agreement, C4 Spearman, C5 exact run-level permutation. E1 is compared with bursts_e1.csv (mismatch > 1e-9
flagged); the other values are printed for comparison with endpoints.txt / compare.txt.
Usage: python3 verify.py > verify.txt
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import csv, itertools, math
from collections import defaultdict

W = f'{PATHS.RAWS}/park1-work/'
rd = lambda p: list(csv.DictReader(open(p)))
kb = {r['id']: r for r in rd(W + 'perched/key_bursts.csv')}
ki = {(r['id'], r['image']): r for r in rd(W + 'perched/key_images.csv')}
kp = {(r['id'], r['image']): r for r in rd(W + 'perched/key_passB.csv')}
A = [r for q in range(1, 5) for r in rd(W + f'park_blind2/perched_ratings_Q{q}.csv')]
B = [r for q in range(1, 5) for r in rd(W + f'park_blind2/passB_ratings_Q{q}.csv')]
cal = {i for i, r in kb.items() if r['calibration'] == '1'}
bad = []


def same(lab, a, b):
    ok = abs(a - b) < 1e-9
    print(f'{"ok  " if ok else "DIFF"} {lab}: independent {a:.6f}  analysis {b:.6f}')
    if not ok:
        bad.append(lab)


# E1 main: pass-A rows with head/body box, judged
per = defaultdict(lambda: defaultdict(lambda: [0, 0]))  # id -> rater -> [sharp, judged]
img = defaultdict(list)  # (id, image) -> sharp indicators
for r in A:
    st = ki[(r['id'], r['image'])]['box_state']
    if st in ('head', 'body') and r['rating'] in ('sharp', 'soft'):
        s = int(r['rating'] == 'sharp')
        per[r['id']][r['rater']][0] += s
        per[r['id']][r['rater']][1] += 1
        img[(r['id'], r['image'])].append(s)
pb = {}
for i, d in per.items():
    if i in cal:
        nj = sum(v[1] for v in d.values()) / 4.0  # raters with 0 judged count as 0 in the mean
        if nj >= 2:
            pb[i] = sum(v[0] / v[1] for v in d.values()) / len(d)
    else:
        (v,) = d.values()
        if v[1] >= 2:
            pb[i] = v[0] / v[1]
e1 = sum(pb.values()) / len(pb)
pooled = sum(sum(v) / len(v) for v in img.values()) / len(img)
print(f'E1 main bursts {len(pb)}')
ana = [float(r['p']) for r in rd(W + 'perched/analysis/bursts_e1.csv')]  # analysis output, for the comparison
same('E1 main mean p_b (vs bursts_e1.csv)', e1, sum(ana) / len(ana))
same('E1 main n bursts', len(pb), len(ana))
print(f'     E1 pooled image share: independent {pooled:.4f}')

# E3: box-off images = pass-A none (judged) + pass-B rescues (judged)
off = defaultdict(list)
for r in A:
    if ki[(r['id'], r['image'])]['box_state'] == 'none' and r['rating'] in ('sharp', 'soft'):
        off[(r['id'], 'A' + r['image'])].append(int(r['rating'] == 'sharp'))
for r in B:
    if kp[(r['id'], r['image'])]['kind'] == 'rescue' and r['rating'] in ('sharp', 'soft'):
        off[(r['id'], r['image'])].append(int(r['rating'] == 'sharp'))
po = sum(sum(v) / len(v) for v in off.values()) / len(off)
print(f'     E3 pooled: box-off {po:.4f} ({len(off)} images) - box-on {pooled:.4f} = {po - pooled:+.4f}')

# calibration Fleiss kappa (3 categories) on the 30 shared images
cats = ['sharp', 'soft', 'cant_judge']
tab = defaultdict(lambda: [0, 0, 0])
for r in A:
    if r['id'] in cal:
        tab[(r['id'], r['image'])][cats.index(r['rating'])] += 1
N, n = len(tab), 4
pj = [sum(t[j] for t in tab.values()) / (N * n) for j in range(3)]
Pi = [(sum(c * c for c in t) - n) / (n * (n - 1)) for t in tab.values()]
kap = (sum(Pi) / N - sum(p * p for p in pj)) / (1 - sum(p * p for p in pj))
print(f'     calibration Fleiss kappa (3 cat, {N} images): {kap:.4f}')

# control agreement: pass-B rating vs pass-A rating(s) of the same frame, both judged
agree = []
for (i, im), k in kp.items():
    if k['kind'] != 'control':
        continue
    rb = [r for r in B if r['id'] == i and r['image'] == im][0]['rating']
    if rb not in ('sharp', 'soft'):
        continue
    ra = [
        r['rating']
        for r in A
        if r['id'] == i
        and r['image'] == k['src_image']
        and r['rating'] in ('sharp', 'soft')
        and (i in cal or r['rater'] == kb[i]['rater'])
    ]
    agree.append(sum(a == rb for a in ra) / len(ra))
print(f'     control agreement sharp vs soft: {sum(agree) / len(agree):.4f} over {len(agree)} controls')


# C4 Spearman(log distance, p_b) and C5 exact run permutation
def ranks(v):
    o = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[o[j + 1]] == v[o[i]]:
            j += 1
        for k in range(i, j + 1):
            r[o[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


ids = sorted(pb)
x = ranks([math.log(float(kb[i]['fd_m'])) for i in ids])
y = ranks([pb[i] for i in ids])
mx, my = sum(x) / len(x), sum(y) / len(y)
rho = sum((a - mx) * (b - my) for a, b in zip(x, y)) / math.sqrt(
    sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y)
)
print(f'     C4 Spearman rho(log distance, p_b): {rho:+.4f}')
runs = defaultdict(list)
for i in ids:
    if kb[i]['set'] in ('TS-2 AD+2', 'TS+2 AD+2'):
        runs[(int(kb[i]['run']), kb[i]['set'])].append(pb[i])
rm = [(sum(v) / len(v), s == 'TS+2 AD+2') for (rn, s), v in sorted(runs.items())]
ys = [a for a, _ in rm]
g = [b for _, b in rm]
obs = sum(a for a, b in rm if b) / sum(g) - sum(a for a, b in rm if not b) / (len(g) - sum(g))
cnt = tot = 0
for c in itertools.combinations(range(len(ys)), sum(g)):
    s1 = sum(ys[i] for i in c) / len(c)
    s0 = (sum(ys) - sum(ys[i] for i in c)) / (len(ys) - len(c))
    tot += 1
    cnt += abs(s1 - s0) >= abs(obs) - 1e-12
print(
    f'     C5 run level: {sum(g)} TS+2 vs {len(g) - sum(g)} TS-2 runs, diff {obs:+.4f}, exact p {cnt / tot:.4f} over {tot} splits'
)
print('VERIFY: all compared values equal' if not bad else f'VERIFY: MISMATCH {bad}')
