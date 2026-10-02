"""THROWAWAY measurement script (diag0930): cats focus stacks against the user's ratings (human labels A).

Usage: python measure_a.py <ratings.csv copy> <state dir copy> [<state dir copy> ...]
Reads tracked.json of every state copy (one per code version: base, each fix, all fixes) and a scratch copy of the
user's cats ratings (read only; human labels, sparse: a few rated frames per stack).
Stack to tracked burst: S1 burst 1, S2 burst 2, S3 burst 3, S4 burst 4, S5 burst 6, S6 burst 8.
Per state and stack: rank of the model (p descending, a frame with no p last) over all frames of the stack, the
top 3 frames with the user's rating when rated, the best rank reached by a frame the user rated sharp, and the
rated frames with p, band and rank. Pooled over stacks: AUC of p for user-sharp against the other rated frames with
a stack bootstrap 95 % CI; a frame with no p counts as p = -1 (ranked lowest). A frame rated twice keeps its last rating."""

import csv
import json
import os
import sys

import numpy as np

STACKS = [('S1', '1'), ('S2', '2'), ('S3', '3'), ('S4', '4'), ('S5', '6'), ('S6', '8')]


def auc(pos, neg):
    """Mann-Whitney AUC of positive scores over negative scores (ties count half); nan when either side is empty."""
    pos = np.asarray(pos, float)
    neg = np.asarray(neg, float)
    if not len(pos) or not len(neg):
        return float('nan')
    d = pos[:, None] - neg[None, :]
    return float(((d > 0).sum() + 0.5 * (d == 0).sum()) / d.size)


def main():
    rat = {}
    for r in csv.DictReader(open(sys.argv[1])):
        rat[r['file']] = r['rating']
    out = {}
    for st in sys.argv[2:]:
        t = list(json.load(open(os.path.join(st, 'tracked.json'))).values())[0]
        res = {}
        for name, b in STACKS:
            fr = t[b]['frames']
            rows = sorted((k, -1.0 if e[0] is None else float(e[0]), e[1]) for k, e in fr.items())
            order = sorted(rows, key=lambda r: -r[1])
            rank = {r[0]: i + 1 for i, r in enumerate(order)}
            res[name] = dict(
                rows={r[0]: (r[1], r[2]) for r in rows}, rank=rank, top=[r[0] for r in order[:3]], n=len(rows)
            )
        out[st] = res
        print('=== %s' % os.path.basename(st.rstrip('/')))
        pool = []
        for name, b in STACKS:
            r = res[name]
            rated = [k for k in r['rows'] if k in rat]
            sh = [k for k in rated if rat[k] == 'sharp']
            best = min([r['rank'][k] for k in sh]) if sh else None
            tops = ' '.join('%s%s' % (k[4:8], '(' + rat[k] + ')' if k in rat else '') for k in r['top'])
            print(
                '%s n=%d top3: %s | rated %d, sharp %d, best sharp rank %s'
                % (name, r['n'], tops, len(rated), len(sh), best)
            )
            for k in sorted(rated):
                p, band = r['rows'][k]
                print(
                    '   %s %-8s p=%s band=%-7s rank=%d'
                    % (k[4:8], rat[k], 'none' if p < 0 else '%.3f' % p, band, r['rank'][k])
                )
                pool.append((name, rat[k] == 'sharp', p))
        pa = np.array([(p, s) for _, s, p in pool])
        a = auc(pa[pa[:, 1] == 1, 0], pa[pa[:, 1] == 0, 0])
        rng = np.random.default_rng(7)
        names = sorted({n for n, _, _ in pool})
        bs = []
        for _ in range(2000):
            pick = rng.choice(names, len(names))
            sel = [x for n in pick for x in pool if x[0] == n]
            v = auc([x[2] for x in sel if x[1]], [x[2] for x in sel if not x[1]])
            if v == v:
                bs.append(v)
        print(
            'pooled AUC (user-sharp vs other rated, %d rows, %d sharp): %.3f  stack bootstrap 95%% CI %.3f-%.3f'
            % (len(pool), int(pa[:, 1].sum()), a, np.percentile(bs, 2.5), np.percentile(bs, 97.5))
        )
    base = sys.argv[2]
    for st in sys.argv[3:]:
        ch = []
        for name, b in STACKS:
            for k, (p, band) in out[st][name]['rows'].items():
                p0, b0 = out[base][name]['rows'][k]
                if band != b0 or abs(p - p0) > 1e-9:
                    ch.append((name, k[4:8], b0, '%.3f' % p0, band, '%.3f' % p, rat.get(k, '')))
        print(
            '=== frames changed, %s vs base: %d (of them rated %d)'
            % (os.path.basename(st.rstrip('/')), len(ch), sum(1 for c in ch if c[6]))
        )
        for c in ch:
            print('  ', *c)


main()
