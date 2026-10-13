# PROTOTYPE, not runtime code. eagle, 2026-10-12. numpy only.
"""RAW Box shrink refit, step 1: the runtime RAW readings of a list of frames, computed by the shrink-box branch's own feature
path (field/rawgate.features, the function af_field.py's RAW step calls), once with the RAW Box shrink off (rawcrop.BOX_SHRINK
0, the pruned decode as shipped) and once on (k 1, crxfast_shrink_hf of the built library). Nothing else is emulated.

Usage (with the shrink-work py.sh environment: the shrink-box worktree on PYTHONPATH, MAGPIE_CANON_CRXFAST = shrink-build):
  run.py 854 OUT.csv [-j N]        the 835 rows of the merged10 fit (boxes of merged_v2.csv, rows of rb_feat.csv)
  run.py nearmiss OUT.csv [-j N]   the 255 near-miss frames (rows of the rate-viewer state cache: af_boxes, iso, af_mode)
Output: one row per frame: path, iso, err, shrunk (1 when the shrink changed the RAW Box), a (the frame's own slope),
rb0_<key> (shrink off), rb1_<key> (shrink on), lum_r2post, lum_z2_log10, x_E, ew_s (of the shrink-on call; they must not
depend on the switch, checked per row: same_other)."""

import csv
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor

SC = os.environ['MAGPIE_SCRATCH']


def rows_854():
    mv = {r['path']: r for r in csv.DictReader(open(os.path.join(SC, 'rawnoise', 'merged854', 'merged_v2.csv')))}
    have = [r['path'] for r in csv.DictReader(open(os.path.join(SC, 'merged10-fix', 'rb_feat.csv')))]
    out = []
    for p in have:
        r = mv[p]
        box = ','.join(str(int(float(r[k]))) for k in ('x0', 'y0', 'x1', 'y1'))
        out.append(dict(path=p, iso=r['iso'], af_mode='single', af_boxes=box))
    return out


def rows_nearmiss():
    c = json.load(open(os.path.join(SC, 'rate-viewer', 'state', 'cache.json')))
    out = []
    for k, r in c.items():
        p = os.path.realpath(r.get('path') or k.split(':', 1)[1].rsplit(':', 2)[0])
        out.append(dict(path=p, iso=r.get('iso'), af_mode=r.get('af_mode'), af_boxes=r.get('af_boxes'), key=k))
    return out


def _init():
    from field import cppbox, rawcrop

    rawcrop.THREADS = 1
    cppbox.load()


def one(row):
    from field import rawcrop, rawgate

    out = dict(path=row['path'], iso=row.get('iso'), key=row.get('key', ''), err='')
    res = {}
    try:
        for k in (0.0, 1.0):
            rawcrop.BOX_SHRINK = k
            res[k] = rawgate.features(row['path'], row, threads=1)
    except Exception as e:  # noqa: BLE001  (record and go on)
        out['err'] = f'{type(e).__name__}: {e}'
        return out
    f0, f1 = res[0.0], res[1.0]
    for k in rawgate.RB_KEYS + ('rc',):
        out['rb0_' + k] = f0['rb'].get('rb_' + k)
        out['rb1_' + k] = f1['rb'].get('rb_' + k)
    out['shrunk'] = int(
        any(
            not (
                out['rb0_' + k] == out['rb1_' + k]
                or (out['rb0_' + k] != out['rb0_' + k] and out['rb1_' + k] != out['rb1_' + k])
            )
            for k in rawgate.RB_KEYS
        )
    )
    out['a'] = f1['noise']['a']
    for k in ('lum_r2post', 'lum_z2_log10', 'x_E', 'ew_s', 'ew_se', 'ew_state'):
        out[k] = f1.get(k)

    def same(a, b):
        return a == b or (isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b))

    out['same_other'] = int(
        all(same(f0.get(k), f1.get(k)) for k in ('lum_r2post', 'lum_z2_log10', 'x_E', 'ew_s', 'ew_se'))
    )
    out['ms_box0'], out['ms_box1'] = f0['ms']['box'], f1['ms']['box']
    return out


def main():
    which, dst = sys.argv[1], sys.argv[2]
    j = int(sys.argv[sys.argv.index('-j') + 1]) if '-j' in sys.argv else 8
    rows = rows_854() if which == '854' else rows_nearmiss()
    print(f'{which}: {len(rows)} frames, {j} workers', flush=True)
    res = []
    with ProcessPoolExecutor(j, initializer=_init) as ex:
        for i, r in enumerate(ex.map(one, rows, chunksize=2), 1):
            res.append(r)
            if i % 50 == 0:
                print(f'  {i}/{len(rows)}', flush=True)
    keys = []
    for r in res:
        keys += [k for k in r if k not in keys]
    with open(dst, 'w', newline='') as fh:
        w = csv.DictWriter(fh, keys)
        w.writeheader()
        w.writerows(res)
    print('errors', sum(1 for r in res if r['err']), 'shrunk', sum(int(r.get('shrunk', 0)) for r in res), flush=True)


if __name__ == '__main__':
    main()
