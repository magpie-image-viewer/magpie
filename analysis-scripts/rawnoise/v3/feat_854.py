# THROWAWAY spike code (RAW scorer v3, 2026-10-06). Not runtime. Raw files are opened read only.
"""Step 1 of the v3 spike on the 854 study frames: every intermediate of RAW v1 and v2 (v1_*, v2_*), the new columns
(signal level, flatness, edge measure, content classes) and the v2 pooled noise, at the AF box of each row of
merged_v2.csv, with the pooled noise (pool_a, pool_nf) of feat854.csv. Joined to the study rows by `path`.

Usage: feat_854.py [workers]  (<= 12). Env: MAGPIE_SCRATCH, V3_OUT, V3_LIMIT. Writes $V3_OUT/feat854_v3.csv.
"""

import csv
import os
import sys
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))
RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')
OUT = os.environ.get('V3_OUT', os.path.join(RN, 'v3'))


def job(j):
    """one frame: j = (path, box, a_pool, nf_pool) -> dict of columns (or with err)"""
    import rawdetail_v2 as R
    import v3comp as VC
    from field import cr3, fastmeta

    path, box, a, nf = j
    try:
        m = fastmeta.meta(cr3.read_head(path))
        b = R.prepare(path, box, fnum=m.get('FNumber'))
        comp, o = VC.all_columns(b, a, nf)
        comp['path'] = path
        comp['a_frame'] = b['a_frame']
        comp['nf_frame'] = b['nf_frame']
        return comp
    except Exception as e:  # noqa
        return dict(path=path, err=repr(e))


def main():
    nw = min(int(sys.argv[1]) if len(sys.argv) > 1 else 12, 12)
    os.nice(10)
    rows = list(csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv'))))
    ft = {r['key']: r for r in csv.DictReader(open(os.path.join(RN, 'merged854', 'feat854.csv')))}
    lim = int(os.environ.get('V3_LIMIT', '0'))
    if lim:
        rows = rows[:lim]
    jobs = []
    for r in rows:
        f = ft.get(r['path'])
        if f is None:
            print('no pooled noise for', r['path'], flush=True)
            continue
        jobs.append(
            (
                r['path'],
                tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1')),
                float(f['pool_a']),
                float(f['pool_nf']),
            )
        )
    t0 = time.time()
    out = []
    with Pool(nw) as p:
        for i, o in enumerate(p.imap(job, jobs, chunksize=2)):
            if 'err' in o:
                print('FAIL', o, flush=True)
            else:
                out.append(o)
            if i % 100 == 0:
                print('frames', i, '%.0f s' % (time.time() - t0), flush=True)
    cols = []
    for r in out:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(os.path.join(OUT, 'feat854_v3.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(out)
    print('done', len(out), 'of', len(jobs), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
