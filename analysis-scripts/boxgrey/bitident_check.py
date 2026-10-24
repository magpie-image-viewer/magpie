# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY check script (branch sparrow-boxgrey-display), not part of the runtime. Bit-identity of the scoring grey: on
five frames it calls rawcrop.box_grey with the default arguments (the pruned decode, and the Box Shrink plan the score pass
builds) and rawgate.features, and either dumps the arrays and readings or compares two dumps.

usage:
  python analysis-scripts/boxgrey/bitident_check.py dump REPO_ROOT OUT.pkl FRAME.CR3 [FRAME.CR3 ...]
  python analysis-scripts/boxgrey/bitident_check.py compare A.pkl B.pkl
dump imports field/ from REPO_ROOT (the main checkout for the baseline, the worktree for the branch). Needs
MAGPIE_SHARPLIB and MAGPIE_CANON_CRXFAST (source magpie-data/agent-env.sh)."""

import math
import os
import pickle
import sys

import numpy as np


def dump(root, out, files):
    sys.path.insert(0, root)
    from field import cr3, fastmeta, meta, rawcrop, rawgate

    res = {}
    for p in files:
        head, _ = cr3.read_cr3(p)
        e, _ = fastmeta.get(None, os.path.basename(p), head, extra=True, path=p)
        boxes = meta.af_boxes(e, e.get('AFImageWidth'), e.get('AFImageHeight'))
        if len(boxes) != 1:
            raise SystemExit(f'{p}: not a single AF box')
        box = tuple(int(round(v)) for v in boxes[0])
        row = dict(af_mode='single', af_boxes='%d,%d,%d,%d' % box, iso=e.get('ISO'))
        rd = rawgate._noise_read(p, row, box_read=True)
        inf = rd['inf']
        reg = rawgate.box_region(box, inf['crop'][2], inf['crop'][3])
        Rd = reg[0]
        plan = rawgate.shrink_plan(rd['est'], rd['obv'], rd['box_read'])
        g_plan = rawcrop.box_grey(p, Rd, black=inf['black'], shrink=plan)
        g_pruned = rawcrop.box_grey(p, Rd)
        feat = rawgate.features(p, row)
        rb = {k: v for k, v in feat['rb'].items() if k != 'rb_ms'}
        skip = ('rb', 'ms', 'backend', 'decoder')
        edge = {k: v for k, v in feat.items() if k not in skip and isinstance(v, (int, float, str, type(None)))}
        res[p] = dict(g_plan=g_plan, g_pruned=g_pruned, rb=rb, edge=edge)
        print(p, g_plan.shape, g_plan.dtype, 'plan' if plan else 'no plan', rb.get('rb_rc'))
    pickle.dump(res, open(out, 'wb'))


def same(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return (math.isnan(a) and math.isnan(b)) or a == b
    return a == b


def compare(fa, fb):
    A, B = pickle.load(open(fa, 'rb')), pickle.load(open(fb, 'rb'))
    ok = A.keys() == B.keys()
    for p in A:
        a, b = A[p], B[p]
        r = []
        for k in ('g_plan', 'g_pruned'):
            r.append((k, a[k].shape == b[k].shape and np.array_equal(a[k], b[k])))
        for k in ('rb', 'edge'):
            r.append((k, a[k].keys() == b[k].keys() and all(same(a[k][x], b[k][x]) for x in a[k])))
        ok &= all(v for _, v in r)
        print(os.path.basename(p), ' '.join(f'{k}={"same" if v else "DIFF"}' for k, v in r))
    print('BIT-IDENTICAL' if ok else 'MISMATCH')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    if sys.argv[1] == 'dump':
        dump(sys.argv[2], sys.argv[3], sys.argv[4:])
    else:
        compare(sys.argv[2], sys.argv[3])
