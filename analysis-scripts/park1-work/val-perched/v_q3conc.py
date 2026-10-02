"""Q3's gradient measure vs Q3's own pass-A calls: within-burst concordance (pairs of one sharp and one soft image of the
same burst, measured at one position each in the same sh.py run). Prints counts only."""

import json, re
from vcommon import *

exec(open('v_q3grad.py').read().split("mask = lambda")[0])
Q3 = {(r['id'], r['image']): r['rating'] for r in A if r['rater'] == 'Q3'}
pairs = []
nimg = 0
nb = set()
allsets = []
for ts, i, n, inp in uses:
    if n != 'Bash':
        continue
    for m in re.finditer(r'python3 _Q3tmp/sh\.py ([A-Z]{5}) (\d+) ((?:\d:\d+,\d+ ?)+)', inp.get('command', '')):
        bid = m.group(1)
        specs = m.group(3).split()
        out = results.get(i, '')
        vals = re.findall(r'i(\d): grad=([\d.]+) p99=([\d.]+) blurredgrad p99=([\d.]+) ratio=([\d.]+)', out)
        imgs = [s.split(':')[0] for s in specs]
        if len(set(imgs)) != len(imgs):
            continue  # multiple positions per image: skip (not head-only)
        # take the output lines in order that match this call's images
        vv = {}
        for im, g, p, bp_, ra in vals:
            if im in imgs and im not in vv:
                vv[im] = (float(g), float(p), float(ra))
        rec = [(im, vv[im], Q3.get((bid, im))) for im in imgs if im in vv and Q3.get((bid, im)) in ('sharp', 'soft')]
        if len(rec) < 2:
            continue
        nb.add(bid)
        nimg += len(rec)
        allsets.append(rec)
        for a in rec:
            for b in rec:
                if a[2] == 'sharp' and b[2] == 'soft':
                    pairs.append((a[1], b[1]))
print(
    'bursts with a head-only sh.py run and >=2 judged Q3 calls:',
    len(nb),
    'images',
    nimg,
    'sharp-soft pairs',
    len(pairs),
)
for k, nm in enumerate(('grad mean', 'p99', 'ratio')):
    c = np.mean([1.0 if s[k] > t[k] else 0.5 if s[k] == t[k] else 0.0 for s, t in pairs]) if pairs else float('nan')
    print(f'  concordance P(sharp image has higher {nm} than soft image, same burst) = {c:.2f}')
# is the top-ratio image of each set always sharp? and does any soft image beat all sharp ones?
top = [max(rec, key=lambda x: x[1][2])[2] == 'sharp' for rec in allsets if any(x[2] == 'sharp' for x in rec)]
print('  sets where the highest-ratio image is called sharp:', sum(top), 'of', len(top))
# share of Q3's pass-A bursts that got a sh.py run at all
q3b = {r['id'] for r in A if r['rater'] == 'Q3'}
ran = set()
for ts, i, n, inp in uses:
    if n == 'Bash':
        ran |= set(re.findall(r'sh\.py ([A-Z]{5}) ', inp.get('command', '')))
print(
    'Q3 pass-A bursts with any sh.py run:',
    len(ran & q3b),
    'of',
    len(q3b),
    '; E1 judged Q3 rows in those bursts',
    sum(1 for r in A if r['rater'] == 'Q3' and r['id'] in ran and judged(r) and r['box'] in ('head', 'body')),
    'of',
    sum(1 for r in A if r['rater'] == 'Q3' and judged(r) and r['box'] in ('head', 'body')),
)
A3 = {i for (i, im), k in KI.items() if k['crop_rule'] == 'manual'}
print('A3 bursts measured with sh.py:', len(ran & A3))
# E1 sensitivity: Q3 rows in measured bursts dropped
E1rows = [r for r in A if r['box'] in ('head', 'body') and not (r['rater'] == 'Q3' and r['id'] in ran)]
pbx = burst_pb(E1rows)
print(f'E1 without Q3 rows of measured bursts: {len(pbx)} bursts, mean {np.mean(list(pbx.values())):.3f}')
