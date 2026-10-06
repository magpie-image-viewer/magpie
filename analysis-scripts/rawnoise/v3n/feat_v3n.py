# THROWAWAY spike code (RAW v3n, 2026-10-06). Not runtime. Raw files are opened read only.
"""Features of the v3n spike: the five variants (v3n.compute_v3n) at

  854   the AF box of each of the 854 graded frames (merged_v2.csv rows)        -> $V3N_OUT/feat854_v3n.csv, key path
  tiles the 296 round-2 pick tiles (tiles_feat.csv rel and box)                -> $V3N_OUT/tiles_v3n.csv, key rel
  ref   the common reference tiles (select_ref.py), with the J5, RAW v1 and RAW v2 readings of each tile
                                                                              -> $V3N_OUT/ref_v3n.csv, key rel + cell

Usage: feat_v3n.py <854|tiles|ref> [workers]  (<= 12, nice 10). Env: V3N_OUT, V3N_LIMIT (first rows only), MAGPIE_SCRATCH."""

import csv
import io
import math
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.join(HERE, '..'), os.path.join(HERE, '..', 'picker'), os.path.join(HERE, '..', '..', '..')):
    sys.path.insert(0, p)

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')
V3 = os.environ.get('V3_OUT', os.path.join(RN, 'v3'))
OUT = os.environ.get('V3N_OUT', os.path.join(RN, 'v3n'))
VARS = tuple(os.environ.get('V3N_VARS', 'n0,n1,n2,n3,n4').split(','))  # V3N_VARS=n4: only that variant


def fnum(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return float('nan')
    return v if math.isfinite(v) else float('nan')


def columns(b, o, ms):
    """flat dict of the variants' columns: <v>_post, <v>_r2, <v>_z2log, <v>_zr (n4 also n_sub_sel, n_sub), the noise and
    pattern numbers and the timings"""
    out = {}
    for v in VARS:
        r = o[v]
        out[v + '_post'] = r['post']
        out[v + '_r2'] = r['r2']
        out[v + '_z2log'] = r['z2log']
        out[v + '_zr'] = r['zr']
        out[v + '_sr'] = r['sr']
        out[v + '_s2'] = r['s2']
    out['n4_post_window'] = o['n4']['post_window']
    out['n4_nsel'] = o['n4']['n_sub_sel']
    out['n4_nsub'] = o['n4']['n_sub']
    i = o.get('info', {})
    out['row_g'], out['col_g'], out['col_src'] = i.get('row_g'), i.get('col_g'), i.get('col_src')
    out['a_frame'], out['nf_frame'] = b['a_frame'], b['nf_frame']
    if 'n1' in o:
        out['a1'], out['nf1'] = o['n1']['a_used'], o['n1']['nf_used']
    out['win_h'], out['win_w'] = b['win'].shape
    out.update(ms)
    return out


def run_box(path, box):
    """prepare and compute the five variants of one box -> columns"""
    import v3n as V

    t0 = time.perf_counter()
    b = V.prepare_v3n(path, box)
    t1 = time.perf_counter()
    o = V.compute_v3n(b, VARS, b['top'])
    t2 = time.perf_counter()
    return columns(b, o, dict(ms_prep=1e3 * (t1 - t0), ms_compute=1e3 * (t2 - t1)))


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
    """r: tiles_feat.csv row -> columns for its tile"""
    try:
        M = measurer()
        p = M.prep(r['rel'])
        box = tuple(int(float(v)) for v in r['box'].split(','))
        return dict(rel=r['rel'], **run_box(p['path'], box))
    except Exception as e:  # noqa
        return dict(rel=r['rel'], err=repr(e))


def job_frame(j):
    """one reference frame: j = (frame row, [tile rows]) -> list of tile dicts with J5, v1, v2 and the variants"""
    from field import cppbox, cppmodel, tjdec, rawcrop, rawfeat_cpp, cr3
    import rawdetail_v2 as R
    import readings as RD

    fm, tl = j
    out = []
    try:
        path = fm['path']
        _, jpg = cr3.read_cr3(path)
        W, H = int(fm['W']), int(fm['H'])
        af = tuple(int(float(v)) for v in fm['af_box'].split(','))
        b = R.prepare(path, af)
        for t in tl:
            try:
                box = (int(t['x0']), int(t['y0']), int(t['x1']), int(t['y1']))
                iso = float(fm['iso'])
                Rd = (max(0, box[0] - 32) & ~1, max(0, box[1] - 32) & ~1, min(W, box[2] + 32), min(H, box[3] + 32))
                crop = cppbox.jpeg_luma_u8(jpg, Rd)
                if crop is None:
                    crop = tjdec.decode_gray(jpg, Rd)
                rc, f = cppbox.measure_u8(crop, (box[0] - Rd[0], box[1] - Rd[1], box[2] - Rd[0], box[3] - Rd[1]), iso)
                row = cppmodel.row_features(f.as_dict() if rc == 0 else {})
                row['fa_p'], _ = cppmodel.lib_level(row)
                feat = dict(fa_p=row['fa_p'], es=fnum(fm['es']), fa_tile75=row['fa_tile75'], fa_hf=row['fa_hf'], fa_ob=row['fa_ob'], fa_sn=row['fa_sn'])  # fmt: skip
                j5, _ = RD.j5(feat, approx=('es',))
                (sx0, sy0, sx1, sy1), _ = rawfeat_cpp.box_window(
                    box, b['crop'][0], b['crop'][1], b['sensor'][0], b['sensor'][1]
                )
                win = np.ascontiguousarray(rawcrop.sensor(path, sx0, sy0, sx1, sy1))
                lf = rawfeat_cpp.lum_features(
                    win, b['ph'], b['black'], b['obv'], b['iso'], origin=(sx0, sy0), threads=1
                )
                f1 = dict(feat, lum_r2post=float(lf['lum_r2post']), lum_z2_log10=float(lf['lum_z2_log10']))
                v1tot, _, _ = RD.v1(f1)
                sb = dict(b)
                sb.update(win=win, origin=(sx0, sy0))
                o2 = R.compute(sb, a=float(fm['noise_a']), nf=float(fm['noise_nf']))
                d = dict(rel=t['rel'], cell=t['cell'], isoband=t['isoband'], iso=t['iso'], burst=fm['burst'], x0=box[0], y0=box[1],
                         j5_tot=j5, v1_tot=v1tot, lum_r2post=f1['lum_r2post'], lum_z2_log10=f1['lum_z2_log10'],
                         r2post_v2=o2.get('r2post_v2'), v2_state=o2.get('state'), fa_sn=feat['fa_sn'], fa_tile75=feat['fa_tile75'])  # fmt: skip
                d.update(run_box(path, box))
                out.append(d)
            except Exception as e:  # noqa
                out.append(dict(rel=t['rel'], cell=t['cell'], err=repr(e)))
    except Exception as e:  # noqa
        out.append(dict(rel=fm['rel'], err='frame ' + repr(e)))
    return out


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
    lim = int(os.environ.get('V3N_LIMIT', '0'))
    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    rows = []
    if mode == '854':
        src = list(csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv'))))
        if lim:
            src = src[:lim]
        jobs = [(r['path'], tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))) for r in src]
        fn, ch, dst = job854, 2, 'feat854_v3n.csv'
    elif mode == 'tiles':
        src = list(csv.DictReader(open(os.path.join(V3, 'tiles_feat.csv'))))
        jobs = src[:lim] if lim else src
        fn, ch, dst = job_tile, 1, 'tiles_v3n.csv'
    else:
        fm = {r['rel']: r for r in csv.DictReader(open(os.path.join(OUT, 'ref_frames.csv')))}
        by = {}
        for t in csv.DictReader(open(os.path.join(OUT, 'ref_tiles.csv'))):
            by.setdefault(t['rel'], []).append(t)
        jobs = [(fm[k], v) for k, v in by.items()]
        jobs = jobs[:lim] if lim else jobs
        fn, ch, dst = job_frame, 1, 'ref_v3n.csv'
    with Pool(nw) as pool:
        for i, o in enumerate(pool.imap(fn, jobs, chunksize=ch)):
            for x in o if isinstance(o, list) else [o]:
                if 'err' in x:
                    print('FAIL', x, flush=True)
                else:
                    rows.append(x)
            if i % 25 == 0:
                print(mode, i, len(jobs), '%.0f s' % (time.time() - t0), flush=True)
    write(rows, os.path.join(OUT, dst))
    print('done', len(rows), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
