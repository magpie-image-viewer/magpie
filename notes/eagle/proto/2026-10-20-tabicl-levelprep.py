#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Level target: lay out the owner-graded frames (HUMAN grades) for scoring.
"""Reads N.csv (the 2026-10-12 near-miss grades, human) and G.csv (the revived 854-frame graded set, park1 era, human), resolves
each frame to a local file (the path as written, then under shoots/, then a unique basename with the EXIF ISO equal to the csv's),
links the files of each burst into a scratch folder (symlinks to read-only raws; nothing is written into a raw folder) and
writes synthetic pick files whose rows only list the frames (pick T, never read as labels) with the crop of the graded box:
a 480 px square centred on the box centre of the burst's first frame, each frame shifted to its own box centre (even sensor px).
Only the frame lists are used by the scorer: 2026-10-20-cgd-score.py --set N=... --set G=... --root N=<out>/N --root G=<out>/G.

usage: levelprep.py --tables DIR --raws DIR --out DIR"""

import argparse
import csv
import json
import os
import sys
from collections import defaultdict

REPO = os.environ.get('MAGPIE_REPO')
sys.path.insert(0, REPO)

GRADE = {'verysoft': 0, 'soft': 1, 'slight': 2, 'sharp': 3}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tables', required=True)
    ap.add_argument('--raws', required=True)
    ap.add_argument('--index', required=True, help='lines "basename path" of the local CR3 files (find -printf)')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    from field import pairscore

    idx = defaultdict(list)
    for line in open(a.index):
        b, p = line.split(' ', 1)
        idx[b].append(os.path.join(a.raws, p.strip()[2:]))
    meta, picks = [], {}
    for sname in ('N', 'G'):
        rows = list(csv.DictReader(open(os.path.join(a.tables, sname + '.csv'))))
        bursts = defaultdict(list)
        stats = defaultdict(int)
        for r in rows:
            rest = os.path.relpath(r['path'], a.raws)
            cands = [os.path.join(a.raws, rest), os.path.join(a.raws, 'shoots', rest)]
            p = next((c for c in cands if os.path.isfile(c)), None)
            how = 'direct'
            if p is None:
                cs = idx.get(os.path.basename(rest), [])
                ok = []
                for c in cs:
                    try:
                        if int(pairscore.frame_row(c)[0].get('iso') or -1) == int(float(r['iso'])):
                            ok.append(c)
                    except Exception:
                        pass
                if len(ok) == 1:
                    p, how = ok[0], 'iso-matched'
                elif len(ok) > 1:
                    stats['ambiguous'] += 1
                    continue
                else:
                    stats['absent'] += 1
                    continue
            stats[how] += 1
            bursts[r['burst']].append((os.path.basename(p), p, r))
        print(sname, dict(stats), flush=True)
        for bid, fr in bursts.items():
            fr.sort(key=lambda t: t[0])
            if len(fr) < 3:
                continue  # a burst-relative reading needs company
            safe = bid.replace('/', '_')
            d = os.path.join(a.out, sname, safe)
            os.makedirs(d, exist_ok=True)
            for n, p, _r in fr:
                if not os.path.lexists(os.path.join(d, n)):
                    os.symlink(p, os.path.join(d, n))
            cx0, cy0 = float(fr[0][2]['box_cx']), float(fr[0][2]['box_cy'])
            x0, y0 = int(round(cx0 / 2) * 2) - 240, int(round(cy0 / 2) * 2) - 240
            crop = f'{x0},{y0},480'
            key = f'{safe}/{fr[0][0]}+{len(fr) - 1}'
            regs = [
                (int(round((float(r['box_cy']) - cy0) / 4) * 2), int(round((float(r['box_cx']) - cx0) / 4) * 2))
                for _n, _p, r in fr
            ]
            lines = []
            for i in range(len(fr) - 1):
                (ya, xa), (yb, xb) = regs[i], regs[i + 1]
                lines.append(
                    dict(
                        time='',
                        burst=key,
                        a=fr[i][0],
                        b=fr[i + 1][0],
                        pick='T',
                        crop=crop,
                        part='',
                        reg=f'{ya},{xa}/{yb},{xb}',
                        ms='',
                        pipeline='',
                        note='',
                        mode='',
                    )
                )
            picks.setdefault(sname, []).extend(lines)
            for n, p, r in fr:
                meta.append(
                    dict(
                        set=sname,
                        ck=f'{sname}|{key}|{crop}',
                        name=n,
                        grade=r['grade'],
                        level=GRADE[r['grade']],
                        iso=r['iso'],
                        box_w=r['box_w'],
                        box_h=r['box_h'],
                        p=r['p'],
                    )
                )
    for sname, lines in picks.items():
        with open(os.path.join(a.out, sname + '.csv'), 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(lines[0]))
            w.writeheader()
            w.writerows(lines)
    json.dump(meta, open(os.path.join(a.out, 'levels.json'), 'w'))
    print('graded frames laid out:', len(meta), 'bursts', len({m['ck'] for m in meta}))


if __name__ == '__main__':
    main()
