"""THROWAWAY: tables of the burst-68 runs against the AGENT reference (reference.json, not human labels):
frames placed / lost, IoU >= 0.5 hits, centre error (px), failing frames, mean detector confidence, ms per frame,
and the detector recall (whole frame / region detection with IoU >= 0.5 of the reference box). Writes OUT/report.txt."""

import glob
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c

ref = {int(k): v for k, v in json.load(open(c.OUT + '/reference.json')).items()}
out = []
P = lambda *a: out.append(' '.join(str(x) for x in a))
page = c.load_page_track()


def score(rows):
    hit, ce, fail, placed, ious = 0, [], [], 0, []
    for r in rows:
        b = r['box']
        if b is None:
            fail.append(f"{r['frame']}:{r['how']}")
            continue
        placed += 1
        i = c.iou(b, ref[r['frame']])
        ious.append(i)
        rb = ref[r['frame']]
        ce.append(math.hypot((b[0] + b[2]) / 2 - (rb[0] + rb[2]) / 2, (b[1] + b[3]) / 2 - (rb[1] + rb[3]) / 2))
        if i >= 0.5:
            hit += 1
        else:
            fail.append(f"{r['frame']}:{r['how']}:{i:.2f}")
    return placed, hit, np.median(ce) if ce else math.nan, np.mean(ious) if ious else math.nan, fail


P(
    'rows: placed/46, IoU>=0.5 hits/46, median centre error px, mean IoU, ms/frame (tracker only), failing frames (frame:how:IoU)'
)
rows = [
    (
        'page (Auto Seed + /api/track, m_fast, Seed Merge)',
        [dict(frame=n, box=f['box'], how=f['how']) for n, f in page.items()],
        None,
    )
]
for fn in sorted(glob.glob(c.OUT + '/run_*.json')):
    j = json.load(open(fn))
    if not j.get('track'):
        rows.append((os.path.basename(fn) + ' ERROR ' + str(j.get('error')), [], None))
        continue
    rows.append((os.path.basename(fn)[4:-5], j['track'], j['wall_ms'] / len(j['track'])))
for name, tr, ms in rows:
    pl, hit, ce, mi, fail = score(tr) if tr else (0, 0, math.nan, math.nan, [])
    P(
        f'{name}: placed {pl}/46 hits {hit}/46 centre {ce:.0f} px meanIoU {mi:.2f} ms/f {ms and round(ms)} fails {" ".join(fail)}'
    )
    hows = {}
    for r in tr:
        hows[r['how']] = hows.get(r['how'], 0) + 1
    confs = [r.get('conf') for r in tr if r.get('conf')]
    P(
        '    how',
        hows,
        'mean conf',
        round(float(np.mean(confs)), 3) if confs else None,
        'classes',
        sorted({r.get('cls') for r in tr if r.get('cls') is not None}),
    )
P(
    '\ndetector recall vs agent reference (best detection IoU >= 0.5 of the reference box; frames of 46); bird-class share'
)
for fn in sorted(glob.glob(c.OUT + '/run_*_combined.json')):
    j = json.load(open(fn))
    if 'whole' not in j:
        continue
    for key in ('whole', 'region'):
        hits, miss, bests = 0, [], []
        for n in range(c.FIRST, c.LAST + 1):
            ds = j[key][str(n)]
            b = max((c.iou(d['box'], ref[n]) for d in ds), default=0.0)
            bests.append(b)
            if b >= 0.5:
                hits += 1
            else:
                miss.append(f'{n}:{b:.2f}')
        P(f"{j['cond']} {key}: {hits}/46 mean best IoU {np.mean(bests):.2f} misses {' '.join(miss)}")
    P(f"    whole-frame call median {np.median(j['whole_ms']):.0f} ms")
open(c.OUT + '/report.txt', 'w').write('\n'.join(out))
print('\n'.join(out))
