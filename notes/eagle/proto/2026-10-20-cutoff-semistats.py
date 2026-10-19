#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Spectral-cutoff research: statistics of the semi-synthetic runs.
"""Tables for questions 2-5 from sims.json (2026-10-20-cutoff-semisynth.py) and, for the motion null, the real stack
frames of readings.json. Truth is the ADDED blur (no labels).

  ordering accuracy  pairs (source i, added d1) vs (source j, added d2), d1 < d2: the share where the reading calls the
                     d2 frame blurrier (ties count half). 'same' uses i = j (same content: the relative use), 'cross' uses
                     i != j (different content: the absolute use). The gap between the two is the content effect.
  repeatability      sd of (seed 1 - seed 2) / sqrt 2: the noise-only SD of a reading at a fixed scene and blur
  boot SE            the parametric bootstrap SE of x_cut against that repeatability (is the per-frame uncertainty honest?)
  anisotropy         A = (max - min) / mean of the four sector cutoffs (as blur, 1.22 / f): AUC of A for line vs disc

usage: cutoff-semistats.py --sims sims.json --readings readings.json"""

import argparse
import json
import math
from collections import defaultdict

import numpy as np

READ = ('cut_run', 'cut_pool', 'fit')


def order_acc(vals, same):
    """vals: {(src, d): x}; pairs with d1 < d2 -> share ordered right (x2 > x1), ties half"""
    keys = list(vals)
    g = t = 0.0
    for i, (s1, d1) in enumerate(keys):
        for s2, d2 in keys[i + 1 :]:
            if d1 == d2 or (s1 == s2) != same:
                continue
            x1, x2 = vals[(s1, d1)], vals[(s2, d2)]
            if not (math.isfinite(x1) and math.isfinite(x2)):
                continue
            if d1 > d2:
                x1, x2 = x2, x1
            g += 1.0 if x2 > x1 else 0.5 if x2 == x1 else 0.0
            t += 1
    return 100 * g / t if t else math.nan


def auc(pos, neg):
    pos, neg = np.asarray(pos), np.asarray(neg)
    g = (pos[:, None] > neg[None, :]).sum() + 0.5 * (pos[:, None] == neg[None, :]).sum()
    return g / (len(pos) * len(neg))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sims', required=True)
    ap.add_argument('--readings', required=True)
    a = ap.parse_args()
    rows = json.load(open(a.sims))
    disc = [r for r in rows if r['kind'] == 'disc']
    isos = sorted({r['iso'] for r in rows})
    srcs = sorted({r['src'] for r in rows})
    print(f'{len(srcs)} sources (in-focus frames of the ISO <= 800 card sweeps), {len(rows)} simulations\n')

    print('### Q2: content. Mean (across-source sd) of each reading, 240 plane px, by added disc d (sensor px)\n')
    for iso in (100, 1600, 12800):
        print(f'ISO {iso}:\n')
        print('| reading | ' + ' | '.join(f'd {d:g}' for d in sorted({r["size"] for r in disc})) + ' |')
        print('|---|' + '---|' * len({r['size'] for r in disc}))
        for k in READ:
            cells = []
            for d in sorted({r['size'] for r in disc}):
                v = [r['r']['240'][k] for r in disc if r['iso'] == iso and r['size'] == d]
                cells.append(f'{np.mean(v):.2f} ({np.std(v):.2f})')
            print(f'| {k} | ' + ' | '.join(cells) + ' |')
        print()

    print('### Q2/Q3: ordering accuracy %, same content (relative) vs different content (absolute), 240 plane px\n')
    gaps = ((0.0, 2.5), (2.5, 5.0), (0.0, 5.0), (5.0, 8.0), (8.0, 20.0))
    print('| ISO | reading | ' + ' | '.join(f'{g[0]:g} vs {g[1]:g} same / cross' for g in gaps) + ' |')
    print('|---|---|' + '---|' * len(gaps))
    for iso in isos:
        for k in READ:
            cells = []
            for g in gaps:
                vals = {(r['src'], r['size']): r['r']['240'][k] for r in disc if r['iso'] == iso and r['size'] in g}
                cells.append(f'{order_acc(vals, True):.0f} / {order_acc(vals, False):.0f}')
            print(f'| {iso} | {k} | ' + ' | '.join(cells) + ' |')
    print()

    print(
        '### Q3: noise. Repeatability sd (log2) of x_cut (cut_run) and the bootstrap SE, 240 plane px, by ISO and added d\n'
    )
    print('| ISO | ' + ' | '.join(f'd {d:g} rep / boot' for d in (0.0, 2.5, 5.0, 8.0, 20.0)) + ' |')
    print('|---|' + '---|' * 5)
    for iso in isos:
        cells = []
        for d in (0.0, 2.5, 5.0, 8.0, 20.0):
            v = [r for r in disc if r['iso'] == iso and r['size'] == d]
            rep = np.std([r['r']['240']['cut_run'] - r['r2']['240']['cut_run'] for r in v]) / math.sqrt(2)
            bs = np.median([r['r']['240']['se_boot'] for r in v])
            cells.append(f'{rep:.2f} / {bs:.2f}')
        print(f'| {iso} | ' + ' | '.join(cells) + ' |')
    print()

    print(
        '### Q4: ROI size. Same-content ordering accuracy % (d 0 vs 2.5 / 2.5 vs 5 / 5 vs 8) and repeatability sd of cut_run at d 2.5\n'
    )
    print('| ISO | ' + ' | '.join(f'{w} plane px ({2 * w} sensor)' for w in (240, 160, 120, 80)) + ' |')
    print('|---|' + '---|' * 4)
    for iso in isos:
        cells = []
        for w in ('240', '160', '120', '80'):
            accs = []
            for g in ((0.0, 2.5), (2.5, 5.0), (5.0, 8.0)):
                vals = {(r['src'], r['size']): r['r'][w]['cut_run'] for r in disc if r['iso'] == iso and r['size'] in g}
                accs.append(order_acc(vals, True))
            v = [r for r in disc if r['iso'] == iso and r['size'] == 2.5]
            rep = np.std([r['r'][w]['cut_run'] - r['r2'][w]['cut_run'] for r in v]) / math.sqrt(2)
            cells.append(' / '.join(f'{x:.0f}' for x in accs) + f'; sd {rep:.2f}')
        print(f'| {iso} | ' + ' | '.join(cells) + ' |')
    print()

    print(
        '### Q5: motion vs defocus. Anisotropy A of the sector cutoffs; AUC line vs disc (all disc sizes) by ISO and L\n'
    )
    print(
        '| ISO | disc A median | '
        + ' | '.join(f'line L {L:g}: A median, AUC' for L in (3.0, 5.0, 8.0, 12.0))
        + ' | direction right (L >= 8) |'
    )
    print('|---|---|' + '---|' * 5)
    for iso in isos:
        dA = [r['r']['240']['aniso'] for r in disc if r['iso'] == iso]
        cells = []
        for L in (3.0, 5.0, 8.0, 12.0):
            lA = [r['r']['240']['aniso'] for r in rows if r['kind'] == 'line' and r['iso'] == iso and r['size'] == L]
            cells.append(f'{np.median(lA):.2f}, {auc(lA, dA):.2f}')
        # direction: the sector whose frequency vector lies along the motion has the lowest cutoff = the largest blur
        ok = []
        for r in rows:
            if r['kind'] == 'line' and r['iso'] == iso and r['size'] >= 8:
                sec = np.array(r['r']['240']['sec'])
                want = int(round(r['ang'] / (math.pi / 4))) % 4
                ok.append(int(np.argmax(sec)) == want)
        print(f'| {iso} | {np.median(dA):.2f} | ' + ' | '.join(cells) + f' | {100 * np.mean(ok):.0f} % |')
    print()

    # the real null: static defocus on real stacks, the same anisotropy index from readings.json sectors (cut_pool)
    real = json.load(open(a.readings))
    byband = defaultdict(list)
    for r in real:
        sec = np.array([1.22 / s['cut_pool'] for s in r['sec']])
        band = '<=1600' if r['iso'] <= 1600 else '2000-12800' if r['iso'] <= 12800 else '>=25600'
        near = 'u<=3' if r['u'] <= 3 else 'u>3'
        byband[(band, near)].append((sec.max() - sec.min()) / sec.mean())
    print('Real static stacks (defocus only, AGENT and HUMAN-derived u): anisotropy A, median and 90th percentile\n')
    print('| ISO | near focus u <= 3 | u > 3 |')
    print('|---|---|---|')
    for band in ('<=1600', '2000-12800', '>=25600'):
        c = []
        for near in ('u<=3', 'u>3'):
            v = byband.get((band, near), [])
            c.append(f'{np.median(v):.2f}, p90 {np.percentile(v, 90):.2f} (n {len(v)})' if v else '-')
        print(f'| {band} | ' + ' | '.join(c) + ' |')


if __name__ == '__main__':
    main()
