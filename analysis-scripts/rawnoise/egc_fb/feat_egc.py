# THROWAWAY spike code (Edge Gated Cross on flat-background tiles, 2026-10-10). Not runtime. Raw files are opened read only.
"""Readings of the box windows for the EGC-FB spike: per box the ungated RAW Detail sums (lum_features) and Edge Gated Cross
(rawgate.detect_edge_mask + rawfeat_cpp.raw_gated_cross) with the frame's own noise slope a (a_frame of rawdetail_v2.prepare),
the zone the rating pass uses (the window less 16 sensor px each side) and the python mask share of the zone.

Run with the library whose kGammaFloor is 0 (FLOOR=0 in py.sh): then raw_gated is 1 whenever a mask has >= 16 support pixels
and gamma is the true mask weight share; the floors 0.01, 0.02, 0.05 are read from gamma offline (eval_egc.py).

Usage: feat_egc.py <tiles|ref|854> [workers]   Env: EGC_OUT, EGC_LIMIT (first rows only), MAGPIE_SCRATCH.
Output $EGC_OUT/egc_<mode>.csv"""

import csv
import math
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.join(HERE, '..'), os.path.join(HERE, '..', 'picker'), os.path.join(HERE, '..', '..', '..')):
    sys.path.insert(0, p)

SC = os.environ.get('MAGPIE_SCRATCH', '.')
RN = os.path.join(SC, 'rawnoise')
V3 = os.environ.get('V3_OUT', os.path.join(RN, 'v3'))
V3N = os.path.join(RN, 'v3n')
OUT = os.environ.get('EGC_OUT', os.path.join(SC, 'egc-fb'))
ZM = 16  # zone margin inside the window, sensor px (rawgate.features)


def readings(b, box):
    """b: rawdetail_v2.prepare bundle of the frame; box: embedded-JPEG px -> dict of the ungated and gated readings"""
    from field import rawcrop, rawfeat_cpp, rawgate

    (sx0, sy0, sx1, sy1), _ = rawfeat_cpp.box_window(box, b['crop'][0], b['crop'][1], b['sensor'][0], b['sensor'][1])
    win = np.ascontiguousarray(rawcrop.sensor(b['path'], sx0, sy0, sx1, sy1))
    a = float(b['a_frame'])
    ph, black, obv, org = b['ph'], b['black'], b['obv'], (sx0, sy0)
    t0 = time.perf_counter()
    u = rawfeat_cpp.lum_features(win, ph, black, obv, a, origin=org, threads=1)
    mask = rawgate.detect_edge_mask(win, ph, org, a, obv, black)
    H, W = win.shape
    zone = (ZM, ZM, W - ZM, H - ZM)
    g = rawfeat_cpp.raw_gated_cross(win, ph, black, obv, a, origin=org, zone=zone, mask=mask)
    z = rawfeat_cpp.raw_gated_cross(
        win, ph, black, obv, a, origin=org, zone=zone, mask=None
    )  # the library's fallback: ungated on the zone
    t1 = time.perf_counter()
    zm = mask[ZM // 2 : (H - ZM) // 2, ZM // 2 : (W - ZM) // 2]
    return dict(
        win_h=H, win_w=W, a_frame=a, zone_px=(W - 2 * ZM) * (H - 2 * ZM),
        u_r2post=float(u['lum_r2post']), u_z2log=float(u['lum_z2_log10']), u_r2=float(u['r2']),
        z_r2post=float(z['lum_r2post']), z_z2log=float(z['lum_z2_log10']),
        g_r2post=float(g['lum_r2post']), g_z2log=float(g['lum_z2_log10']), g_r2=float(g['r2']),
        g_gated=int(bool(g['raw_gated'])), g_gamma=float(g['raw_gamma']), g_mask_px=int(g['raw_mask_px']),
        mask_frac=float(zm.mean()), ms=1e3 * (t1 - t0),
    )  # fmt: skip


def job_tile(r):
    """tiles_feat.csv row -> readings of its tile"""
    try:
        import feat_v3n as F

        p = F.measurer().prep(r['rel'])
        box = tuple(int(float(v)) for v in r['box'].split(','))
        return dict(rel=r['rel'], **readings(p['bundle'], box))
    except Exception as e:  # noqa
        return dict(rel=r['rel'], err=repr(e))


def job_frame(j):
    """one reference frame: j = (frame row, [tile rows]) -> list of dicts"""
    import rawdetail_v2 as R

    fm, tl = j
    out = []
    try:
        af = tuple(int(float(v)) for v in fm['af_box'].split(','))
        b = R.prepare(fm['path'], af)
        for t in tl:
            try:
                box = (int(t['x0']), int(t['y0']), int(t['x1']), int(t['y1']))
                out.append(dict(rel=t['rel'], cell=t['cell'], **readings(b, box)))
            except Exception as e:  # noqa
                out.append(dict(rel=t['rel'], cell=t['cell'], err=repr(e)))
    except Exception as e:  # noqa
        out.append(dict(rel=fm['rel'], err='frame ' + repr(e)))
    return out


def job854(j):
    """(path, AF box) -> readings of the AF box"""
    import rawdetail_v2 as R

    path, box = j
    try:
        b = R.prepare(path, box)
        return dict(path=path, **readings(b, box))
    except Exception as e:  # noqa
        return dict(path=path, err=repr(e))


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
    lim = int(os.environ.get('EGC_LIMIT', '0'))
    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    if mode == 'tiles':
        jobs = list(csv.DictReader(open(os.path.join(V3, 'tiles_feat.csv'))))
        fn = job_tile
    elif mode == '854':
        src = list(csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv'))))
        jobs = [(r['path'], tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))) for r in src]
        fn = job854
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
    tag = os.environ.get('EGC_TAG', '')
    write(rows, os.path.join(OUT, f'egc_{mode}{tag}.csv'))
    print('done', len(rows), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
