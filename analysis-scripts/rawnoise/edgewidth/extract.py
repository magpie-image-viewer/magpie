# THROWAWAY spike code (RAW Edge Width, proposed; 2026-10-10). Not runtime. Raw files are opened read only.
"""RAW Edge Width readings of real zones: the 854 graded AF boxes, the round-2 tiles (296), the 2010 reference tiles of
the egc-fb protocol and the round-6 items. Per zone: ew.reading on the black-subtracted planes of the window with the
frame's own a (a_frame), per-plane read variances (obv), black levels and the saturation rule; the window and zone are the
ones of feat_egc.py (the zone is the window less 8 half px each side).

Usage: extract.py <854|tiles|ref|r6> [workers]   Env: EW_OUT, EW_LIMIT (first jobs only), EW_TAG, MAGPIE_SCRATCH.
Output $EW_OUT/ew_<mode><tag>.csv (one row per zone)."""

import csv
import math
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (
    HERE,
    os.path.join(HERE, '..'),
    os.path.join(HERE, '..', 'picker'),
    os.path.join(HERE, '..', 'v3n'),
    os.path.join(HERE, '..', '..', '..'),
):
    sys.path.insert(0, p)

import ew  # noqa: E402

SC = os.environ.get('MAGPIE_SCRATCH', '.')
RN = os.path.join(SC, 'rawnoise')
V3 = os.environ.get('V3_OUT', os.path.join(RN, 'v3'))
V3N = os.path.join(RN, 'v3n')
OUT = os.environ.get('EW_OUT', os.path.join(SC, 'edgewidth'))


def planes_of(b, box, keep=False):
    """bundle b of rawdetail_v2.prepare and a box (embedded-JPEG px) -> (planes, off, a, bdict, wmb, window)"""
    from field import rawcrop, rawfeat_cpp

    (sx0, sy0, sx1, sy1), _ = rawfeat_cpp.box_window(box, b['crop'][0], b['crop'][1], b['sensor'][0], b['sensor'][1])
    win = np.asarray(rawcrop.sensor(b['path'], sx0, sy0, sx1, sy1), dtype=float)
    offs = rawfeat_cpp.plane_offsets(b['ph'], (sx0, sy0))
    H2, W2 = win.shape[0] // 2, win.shape[1] // 2
    planes = {
        nm: win[offs[q][0] : 2 * H2 : 2, offs[q][1] : 2 * W2 : 2][: H2 - 1, : W2 - 1] - float(b['black'][q])
        for q, nm in enumerate(ew.NAMES)
    }
    off = ew.offsets_from_plane_offsets(offs)
    a = float(b['a_frame'])
    bd = {nm: float(b['obv'][q]) for q, nm in enumerate(ew.NAMES)}
    wmb = {nm: float(b['white']) - float(b['black'][q]) for q, nm in enumerate(ew.NAMES)}
    return planes, off, a, bd, wmb, win


def zone_row(b, box, mu0=ew.MU0, tau0=ew.TAU0):
    """one zone -> flat dict of the reading"""
    t0 = time.perf_counter()
    planes, off, a, bd, wmb, win = planes_of(b, box)
    excl = ew.sat_mask(planes, wmb, a, bd)
    r = ew.reading(planes, a, bd, mu0=mu0, tau0=tau0, off=off, excl=excl)
    d = dict(
        a_frame=a, win_h=win.shape[0], win_w=win.shape[1], zone_px=r['zone_px'], sat_px=int(excl.sum()),
        state=r['state'], t=-1.0 if r['t'] is None else r['t'], n_core=r['n_core'], n_op=r['n_op'], fdr=r['fdr'],
        share=r['share'], y=r['y'], se=r['se'], p=r['p'], nb=r['nb'], y_post=r['y_post'],
        off_ok=int(all(abs(off[k][0] - ew.OFFSET[k][0]) < 1e-9 and abs(off[k][1] - ew.OFFSET[k][1]) < 1e-9 for k in off)),
        ms=1e3 * (time.perf_counter() - t0),
    )  # fmt: skip
    for i, v in enumerate(r['ang']):
        d[f'ang{i}'] = int(v)
    for t, al, op in r['counts']:
        d[f'al{t}'] = al
        d[f'op{t}'] = op
    return d


def job854(j):
    import rawdetail_v2 as R

    path, box = j
    try:
        return dict(path=path, **zone_row(R.prepare(path, box), box))
    except Exception as e:  # noqa
        return dict(path=path, err=repr(e))


def job_tile(r):
    try:
        import feat_v3n as F

        p = F.measurer().prep(r['rel'])
        box = tuple(int(float(v)) for v in r['box'].split(','))
        return dict(rel=r['rel'], **zone_row(p['bundle'], box))
    except Exception as e:  # noqa
        return dict(rel=r['rel'], err=repr(e))


def job_frame(j):
    import rawdetail_v2 as R

    fm, tl = j
    out = []
    try:
        af = tuple(int(float(v)) for v in fm['af_box'].split(','))
        b = R.prepare(fm['path'], af)
        for t in tl:
            try:
                box = (int(t['x0']), int(t['y0']), int(t['x1']), int(t['y1']))
                out.append(dict(rel=t['rel'], cell=t['cell'], **zone_row(b, box)))
            except Exception as e:  # noqa
                out.append(dict(rel=t['rel'], cell=t['cell'], err=repr(e)))
    except Exception as e:  # noqa
        out.append(dict(rel=fm['rel'], err='frame ' + repr(e)))
    return out


def jobr6(j):
    import rawdetail_v2 as R

    idx, path, box = j
    try:
        return dict(idx=idx, path=path, **zone_row(R.prepare(path, box), box))
    except Exception as e:  # noqa
        return dict(idx=idx, err=repr(e))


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
    nw = min(int(sys.argv[2]) if len(sys.argv) > 2 else 12, 12)
    os.nice(10)
    lim = int(os.environ.get('EW_LIMIT', '0'))
    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    if mode == 'tiles':
        jobs = list(csv.DictReader(open(os.path.join(V3, 'tiles_feat.csv'))))
        fn = job_tile
    elif mode == '854':
        src = list(csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv'))))
        jobs = [(r['path'], tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))) for r in src]
        fn = job854
    elif mode == 'r6':
        src = list(csv.DictReader(open(os.path.join(SC, 'rater6', 'strata.csv'))))
        lk = os.path.join(SC, 'rater6', 'work', 'links')
        jobs = [
            (int(r['idx']), os.path.join(lk, r['tag'], r['file']), tuple(int(v) for v in r['box'].split(',')))
            for r in src
        ]
        fn = jobr6
    else:
        fm = {r['rel']: r for r in csv.DictReader(open(os.path.join(V3N, 'ref_frames.csv')))}
        by = {}
        for t in csv.DictReader(open(os.path.join(V3N, 'ref_tiles.csv'))):
            by.setdefault(t['rel'], []).append(t)
        jobs = [(fm[k], v) for k, v in by.items()]
        fn = job_frame
    jobs = jobs[:lim] if lim else jobs
    rows = []
    with Pool(nw) as pool:
        for i, o in enumerate(pool.imap(fn, jobs, chunksize=1)):
            for x in o if isinstance(o, list) else [o]:
                if 'err' in x:
                    print('FAIL', x, flush=True)
                else:
                    rows.append(x)
            if i % 25 == 0:
                print(mode, i, len(jobs), '%.0f s' % (time.time() - t0), flush=True)
    write(rows, os.path.join(OUT, f'ew_{mode}{os.environ.get("EW_TAG", "")}.csv'))
    print('done', len(rows), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
