# THROWAWAY spike code (RAW edge width, 2026-10-07). Not runtime. Raw files are opened read only.
"""Features of the rawedge spike (edge.measure: e0, e1, e2 at k 4/6/8, e3) at

  854   the AF box of each of the 854 graded frames   -> $EDGE_OUT/feat854_edge.csv, key path
  tiles the 296 round-2 pick tiles                    -> $EDGE_OUT/tiles_edge.csv, key rel
  ref   the common reference tiles                    -> $EDGE_OUT/ref_edge.csv, key rel + cell

Usage: feat_edge.py <854|tiles|ref> [workers]  (<= 8, nice 10). Env: EDGE_OUT, EDGE_LIMIT, EDGE_VARS (default e0,e1,e2,e3)."""

import csv
import os
import sys
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (
    HERE,
    os.path.join(HERE, '..'),
    os.path.join(HERE, '..', 'v3n'),
    os.path.join(HERE, '..', 'picker'),
    os.path.join(HERE, '..', '..', '..'),
):
    sys.path.insert(0, p)

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')
V3 = os.environ.get('V3_OUT', os.path.join(RN, 'v3'))
V3N = os.environ.get('V3N_OUT', os.path.join(RN, 'v3n'))
OUT = os.environ.get('EDGE_OUT', os.path.join(RN, 'edge'))
VARS = tuple(os.environ.get('EDGE_VARS', 'e0,e1,e2,e3').split(','))


def run_box(path, box):
    import edge as E

    t0 = time.perf_counter()
    b = E.prepare_edge(path, box)
    o = E.measure(b, path, box, VARS)
    o['ms_prep_edge'] = b['ms_edge_prep']
    o['ms_total'] = 1e3 * (time.perf_counter() - t0)
    o['iso_edge'] = b['iso']
    o['a_edge'], o['bgr_edge'] = b['a'], b['bgr']
    return o


def job854(j):
    path, box = j
    try:
        return dict(path=path, **run_box(path, box))
    except Exception as e:  # noqa
        return dict(path=path, err=repr(e))


_M = None


def measurer():
    global _M
    if _M is None:
        import measure

        _M = measure.Measurer(os.path.join(RN, 'pick'), os.path.join(RN, 'base'))
    return _M


def job_tile(r):
    try:
        p = measurer().prep(r['rel'])
        box = tuple(int(float(v)) for v in r['box'].split(','))
        return dict(rel=r['rel'], **run_box(p['path'], box))
    except Exception as e:  # noqa
        return dict(rel=r['rel'], err=repr(e))


def job_ref(j):
    fm, t = j
    try:
        box = (int(t['x0']), int(t['y0']), int(t['x1']), int(t['y1']))
        return dict(rel=t['rel'], cell=t['cell'], **run_box(fm['path'], box))
    except Exception as e:  # noqa
        return dict(rel=t['rel'], cell=t['cell'], err=repr(e))


def write(rows, dst):
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(dst, 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)


def main():
    mode = sys.argv[1]
    nw = min(int(sys.argv[2]) if len(sys.argv) > 2 else 8, 8)
    os.nice(10)
    lim = int(os.environ.get('EDGE_LIMIT', '0'))
    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    rows = []
    if mode == '854':
        src = list(csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv'))))
        src = src[:lim] if lim else src
        jobs = [(r['path'], tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))) for r in src]
        fn, dst = job854, 'feat854_edge.csv'
    elif mode == 'tiles':
        src = list(csv.DictReader(open(os.path.join(V3, 'tiles_feat.csv'))))
        jobs = src[:lim] if lim else src
        fn, dst = job_tile, 'tiles_edge.csv'
    else:
        fm = {r['rel']: r for r in csv.DictReader(open(os.path.join(V3N, 'ref_frames.csv')))}
        jobs = [(fm[t['rel']], t) for t in csv.DictReader(open(os.path.join(V3N, 'ref_tiles.csv')))]
        jobs = jobs[:lim] if lim else jobs
        fn, dst = job_ref, 'ref_edge.csv'
    with Pool(nw) as pool:
        for i, x in enumerate(pool.imap(fn, jobs, chunksize=2)):
            if 'err' in x:
                print('FAIL', x, flush=True)
            else:
                rows.append(x)
            if i % 50 == 0:
                print(mode, i, len(jobs), '%.0f s' % (time.time() - t0), flush=True)
    write(rows, os.path.join(OUT, dst))
    print('done', len(rows), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
