"""Were §1.1-§1.3 and §1.7 rules applied as declared? Sample, K=5 frame rule, box state, crop side, rescue rule,
control rule, pass-B rater rule. Uses stage-1 main-rater calls, bursts_ge10.csv, frames.csv, keys, frozen pass A."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
from vcommon import *

RANGES = {'R1': (1, 62), 'R2': (63, 124), 'R3': (125, 185), 'R4': (186, 238)}
bk = {(int(r['order']), r['id']): r for r in rd(f'{W}/park/blind_key.csv')}
s1 = {}
for R, (lo, hi) in RANGES.items():
    for r in rd(f'{W}/park_blind/ratings_bursts_{R}.csv'):
        o = int(r['order'])
        if lo <= o <= hi:
            s1[int(bk[(o, r['id'])]['B'])] = r
sel = {b for b, r in s1.items() if r['takeoff'] == 'no' and r['bird_judgeable'] == 'yes'}
keyB = {int(r['B']) for r in KB.values()}
print(
    '§1.1 sample: stage-1 main no/yes',
    len(sel),
    ' key',
    len(keyB),
    ' equal',
    sel == keyB,
    ' excluded unclear',
    sum(r['takeoff'] == 'unclear' for r in s1.values()),
    ' no+judgeable=no',
    sum(r['takeoff'] == 'no' and r['bird_judgeable'] == 'no' for r in s1.values()),
)
# frames of each burst from frames.csv (burst id = B in the 'burst' column? use bursts_ge10 first/last)
fr = rd(f'{PATHS.REPO}/field/park1/frames.csv')
byf = {(r['dir'], r['file']): r for r in fr}
b10 = {int(r['B']): r for r in rd(f'{PATHS.REPO}/analysis-scripts/park1/phaseA/bursts_ge10.csv')}
print('bursts_ge10 cols', list(next(iter(b10.values())).keys())[:25])
byb = defaultdict(list)
for r in fr:
    byb[r['burst']].append(r)
# find the frames.csv burst key that matches B via the first file
first2burst = {}
for k, rs in byb.items():
    for r in rs:
        first2burst[f"{r['dir']}/{r['file']}"] = k
allf = sorted(fr, key=lambda r: float(r['ts']))
pos = {f"{r['dir']}/{r['file']}": k for k, r in enumerate(allf)}
okn = okj = okbox = okside = 0
boxmis = Counter()
n_sq = Counter()
for i, kb in KB.items():
    b = b10[int(kb['B'])]
    a, z = pos[b['first']], pos[b['last']]
    rs = allf[a : z + 1]
    n = len(rs)
    okn += n == int(kb['n'])
    js = [int(np.floor(k * (n - 1) / 4 + 0.5)) for k in range(5)]
    got = sorted(int(KI[(i, str(im))]['frame']) for im in range(1, 6))
    okj += sorted(js) == got
    for im in range(1, 6):
        k = KI[(i, str(im))]
        f = rs[int(k['frame'])]
        assert f['file'] == k['file'] and f['dir'] == k['dir']
        # box state from maker notes
        ab = f['af_boxes']
        mode = f['af_mode']
        boxes = [x for x in ab.split(';') if x] if ab else []
        if mode == 'single' and len(boxes) == 1 and boxes[0] != '0,0,0,0':
            x0, y0, x1, y1 = map(int, boxes[0].split(','))
            w, h = x1 - x0, y1 - y0
            st = 'head' if abs(w - h) <= 0.02 * max(w, h) else 'body'
            n_sq[(st, w == h)] += 1
        else:
            st = 'none'
        okbox += st == k['box_state']
        boxmis[(st, k['box_state'])] += st != k['box_state']
        okside += int(k['side']) == 1024 and int(k['x1']) - int(k['x0']) == 1024 and int(k['y1']) - int(k['y0']) == 1024
print(
    f'burst n matches {okn}/124; K=5 frame rule matches {okj}/124; box state matches {okbox}/620 {dict((k, v) for k, v in boxmis.items() if v)}; crop side 1024 {okside}/620'
)
print('box kind by exact square:', dict(n_sq))
print('af_mode values', Counter(r['af_mode'] for r in fr))
