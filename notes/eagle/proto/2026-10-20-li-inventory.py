#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Low-ISO interim: inventory of the owner's frame grades on the local disk.
"""Section 1 of notes/eagle/2026-10-20-lowiso-interim.md.

For the graded tables G (the retired 854 set, revived as supplementary labels) and N (near-miss grades), copied into the work
folder: per ISO band the frame count, the burst count, the grades, how many frames resolve on the local disk, how many sit in
a pick set's crops, and the within-burst pairs of different grades. Writes graded_rows.json (the rows with their local path
and the pick sets that name the frame, plus the stack level words W) for 2026-10-20-li-pairs.py.

Identity: file names repeat across shoots (one camera numbering per shoot), so a frame resolves only to a local file of the
same shoot (park1, park30sep, cam0929-card1). The four field0925 rows of G have namesakes only on the 2026-10-16 card copy:
another shoot, left unresolved.

Labels: the owner's grades (HUMAN), counted here, not scored.
usage: li-inventory.py WORK   (WORK holds G.csv, N.csv, picks/*.csv copies and allcr3.txt, a list of the local CR3 paths)"""

import collections
import csv
import json
import os
import sys

GRADE = dict(sharp=0, slight=1, soft=2, verysoft=3)
FIT = {'H', 'C', 'P', 'R'}


def family(p):
    for f in ('park1', 'park30sep', 'cam0929-card1'):
        if '/' + f + '/' in p or '/' + f + '-b' in p or p.startswith(f):
            return f
    return 'other'


def main():
    work = sys.argv[1]
    idx = collections.defaultdict(list)
    for p in open(os.path.join(work, 'allcr3.txt')).read().split():
        idx[os.path.basename(p)].append(p)

    def local(path):
        if os.path.isfile(path):
            return path
        n, f = os.path.basename(path), family(path)
        c = [p for p in idx.get(n, []) if family(p) == f and f != 'other']
        return c[0] if c else None

    used = collections.defaultdict(set)  # (shoot, name) -> pick sets naming the frame
    files = (('H', 'H.csv'), ('C', 'C.csv'), ('P', 'P.csv'), ('R', 'R5.csv'), ('V1', 'V1.csv'), ('V2', 'V2.csv'))
    for s, fn in files + (('Rj', 'R.csv'),):
        for r in csv.DictReader(open(os.path.join(work, 'picks', fn))):
            folder = r['burst'].split('/')[0]
            f = family(folder)
            if f == 'other' and s == 'R' and folder in ('100EOSR5', '101EOSR5'):
                f = 'park1'  # set R's park1 keys name the camera folder only
            for n in (r['a'], r['b'], r['burst'].split('/')[-1].split('+')[0]):
                if n and n.endswith('.CR3'):
                    used[(f, n)].add(s)
    out = {}
    bands = (
        ('<1600', lambda i: i < 1600),
        ('1600-3200', lambda i: 1600 <= i <= 3200),
        ('>3200', lambda i: i > 3200),
    )
    for t in ('G', 'N'):
        rows = list(csv.DictReader(open(os.path.join(work, t + '.csv'))))
        bursts = collections.defaultdict(list)
        for r in rows:
            r['local'] = None if '/run/media/' in r['path'] else local(r['path'])
            r['fam'] = family(r['path'])
            r['in'] = sorted(used.get((r['fam'], os.path.basename(r['path'])), ()))
            bursts[r['burst']].append(r)
        for band, f in bands:
            rs = [r for r in rows if f(float(r['iso']))]
            loc = [r for r in rs if r['local']]
            n_fit = sum(bool(set(r['in']) & FIT) for r in loc)
            n_all = n_loc = 0
            for g in bursts.values():
                g2 = [r for r in g if f(float(r['iso']))]
                for i in range(len(g2)):
                    for j in range(i + 1, len(g2)):
                        if GRADE[g2[i]['grade']] != GRADE[g2[j]['grade']]:
                            n_all += 1
                            n_loc += bool(g2[i]['local'] and g2[j]['local'])
            print(
                t, band, 'frames', len(rs), 'bursts', len({r['burst'] for r in rs}),
                'grades', dict(collections.Counter(r['grade'] for r in rs)),
                '| local', len(loc), 'in fit-set crops', n_fit,
                '| different-grade pairs in a burst: all', n_all, 'both local', n_loc,
            )  # fmt: skip
        out[t] = rows
    # W: the owner's level words on the reference stack 9641-9670 (HUMAN, relayed by magpie; 2026-10-18-stack-refit.md). The
    # stack is set C's b118 window (100EOSR5/R52_9650+12, card 2026-10-16, ISO 2000, f/5.6); its file names also exist in
    # park1, cam0929-card1 and a validation copy, which are other shoots
    card = os.path.join(os.environ.get('MAGPIE_RAWS', ''), 'shoots', '2026-October-16-card', '100EOSR5')
    words = dict(R52_9655='sharp', R52_9656='sharp', R52_9654='likely', R52_9657='soft', R52_9653='verysoft')
    words['R52_9658'] = 'verysoft'
    out['W'] = [
        dict(path=os.path.join(card, n + '.CR3'), local=os.path.join(card, n + '.CR3'), burst='stack9641-9670',
             iso='2000', grade=g, fam='card', **{'in': ['C']})
        for n, g in words.items()
    ]  # fmt: skip
    json.dump(out, open(os.path.join(work, 'graded_rows.json'), 'w'), indent=0)


if __name__ == '__main__':
    main()
