# THROWAWAY spike code (RAW scorer v3, 2026-10-06). Not runtime: nothing under field/, the viewer or sharplib imports it.
# Raw files are opened read only.
"""Step 1 of the v3 spike: the tile feature table of the user's round-2 picks.

For the LAST row per `rel` of the round-2 picks file (pick in 1, 2, 3; HUMAN picks, the user's), at the pick's grid tile
(box = Measurer.box_around(pt_x, pt_y, pt_size), embedded-JPEG px) compute, as picker/measure.py measure_box does:
  JPEG   fa_p, es (the frame's AF-box value, approximate), fa_tile75, fa_hf, fa_ob, fa_sn and the J5 logit (j5_tot)
  RAW v1 lum_r2post, lum_z2_log10, z_B2 (v1_z_B2), z_REF (v1_z_REF), the merged4 RAW proxy (v1_tot; it uses the box's
         JPEG fa_sn through Ln, as the picker's v1 does)
  RAW v2 every output of rawdetail_v2.compute with the frame's pooled noise (a, nf of v2.csv) and a_frame
  every intermediate of v1 and v2 (v3comp: v1_*, v2_*) and v3comp.window_features (signal level, flatness, edge measure, content classes cls_*) and tile brightness relative to the frame's
         90th percentile (as lightiso/rel.py: (median(window) - black) / (p90 of the frame, every 8th px - black))
and the pick columns: pick, the label y (the chosen reading's tile rank >= 0.67 sharp 1, <= 0.33 soft 0, else mid, no
label), tile ranks, iso, isoband, burst, stratum.

With `refaf` as the first argument it instead computes the new columns only (signal level, flatness, edge measure,
a_frame) at the AF box of the v2.csv reference sample (role_v2 == ref), the per-stratum distribution used to rank v3.

Usage: feat_tiles.py [tiles|refaf] [workers]   (<= 12). Env: MAGPIE_SCRATCH, MAGPIE_RAWS (read only), V3_OUT.
"""

import csv
import glob
import math
import os
import sys
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')
OUT = os.environ.get('V3_OUT', os.path.join(RN, 'v3'))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', 'picker'))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))
import numpy as np

RAWS = os.environ.get('MAGPIE_RAWS', '.')
PICKS = sorted(glob.glob(os.path.join(RN, 'pick', 'picks-round2-final-*.csv')))[-1]
RANKCOL = {'1': 'tile_rank_j', '2': 'tile_rank_v1', '3': 'tile_rank_v2'}
_M = None


def fnum(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return float('nan')
    return v if math.isfinite(v) else float('nan')


def load_picks():
    last = {}
    for r in csv.DictReader(open(PICKS, newline='')):
        last[r['rel']] = r
    return [r for r in last.values() if r['pick'] in RANKCOL]


def label_of(r):
    v = fnum(r[RANKCOL[r['pick']]])
    if not math.isfinite(v):
        return ''
    return 1 if v >= 0.67 else (0 if v <= 0.33 else '')


def measurer():
    global _M
    if _M is None:
        import measure

        _M = measure.Measurer(os.path.join(RN, 'pick'), os.path.join(RN, 'base'))
    return _M


def frame_p90(path, bundle):
    """90th percentile DN above black of the whole frame, every 8th px (lightiso/rel.py)"""
    from field import rawcrop

    sx, sy = bundle['sensor']
    w = rawcrop.sensor(path, 0, 0, sx, sy)[::8, ::8].astype(np.float64)
    bl = float(np.mean(bundle['black']))
    return float(np.percentile(w, 90)) - bl, float(np.median(w)) - bl


def tile_job(r):
    """all columns of one pick's tile -> dict (or dict with err)"""
    try:
        return _tile_job(r)
    except Exception as e:  # noqa
        return dict(rel=r['rel'], err=repr(e))


def _tile_job(r):
    from field import cppbox, cppmodel, tjdec, rawcrop, rawfeat_cpp
    import rawdetail_v2 as R
    import readings as RD
    import v3comp as VC

    M = measurer()
    rel = r['rel']
    it = M.items[rel]
    p = M.prep(rel)
    b = p['bundle']
    box = M.box_around(rel, fnum(r['pt_x']), fnum(r['pt_y']), int(float(r['pt_size'])))
    base = M.frame[rel]
    t = {}
    out = dict(rel=rel, file=r['file'], pick=int(r['pick']), label=label_of(r), burst=it['burst'], iso=it['iso'], isoband=it['isoband'], stratum=it['stratum'], pt_x=r['pt_x'], pt_y=r['pt_y'], pt_size=r['pt_size'], box=','.join(map(str, box)), tile_rank_j=r['tile_rank_j'], tile_rank_v1=r['tile_rank_v1'], tile_rank_v2=r['tile_rank_v2'], tile_d=r['tile_d'], yolo_cov=r['yolo_cov'])  # fmt: skip
    # ---- JPEG (measure_box)
    t0 = time.perf_counter()
    W, H = p['W'], p['H']
    Rd = (max(0, box[0] - 32) & ~1, max(0, box[1] - 32) & ~1, min(W, box[2] + 32), min(H, box[3] + 32))
    crop = cppbox.jpeg_luma_u8(p['jpg'], Rd)
    if crop is None:
        crop = tjdec.decode_gray(p['jpg'], Rd)
    rc, f = cppbox.measure_u8(crop, (box[0] - Rd[0], box[1] - Rd[1], box[2] - Rd[0], box[3] - Rd[1]), it['iso'])
    row = cppmodel.row_features(f.as_dict() if rc == 0 else {})
    row['fa_p'], _ = cppmodel.lib_level(row)
    t['ms_jpeg'] = 1e3 * (time.perf_counter() - t0)
    feat = dict(fa_p=row['fa_p'], es=RD.fnum(base['es']), fa_tile75=row['fa_tile75'], fa_hf=row['fa_hf'], fa_ob=row['fa_ob'], fa_sn=row['fa_sn'])  # fmt: skip
    tot1, _ = RD.j5(feat, approx=('es',))
    out.update(feat)
    out['j5_tot'] = tot1
    # ---- RAW window
    (sx0, sy0, sx1, sy1), _ = rawfeat_cpp.box_window(box, b['crop'][0], b['crop'][1], b['sensor'][0], b['sensor'][1])
    win = np.ascontiguousarray(rawcrop.sensor(p['path'], sx0, sy0, sx1, sy1))
    t0 = time.perf_counter()
    lf = rawfeat_cpp.lum_features(win, b['ph'], b['black'], b['obv'], b['iso'], origin=(sx0, sy0), threads=1)
    f1 = dict(feat, lum_r2post=float(lf['lum_r2post']), lum_z2_log10=float(lf['lum_z2_log10']))
    tot2, L, _ = RD.v1(f1)
    out.update(lum_r2post=f1['lum_r2post'], lum_z2_log10=f1['lum_z2_log10'], cpp_z_B2=float(lf['z_B2']), cpp_z_REF=float(lf['z_REF']), v1_tot=tot2, v1_Ln=L if L is not None else float('nan'))  # fmt: skip
    t['ms_v1'] = 1e3 * (time.perf_counter() - t0)
    # ---- v2 (every intermediate), v1 replica intermediates and the new columns
    t0 = time.perf_counter()
    sb = dict(b)
    sb.update(win=win, origin=(sx0, sy0))
    pooled = M.v2[rel]
    comp, o = VC.all_columns(sb, float(pooled['noise_a']), float(pooled['noise_nf']))
    for k, v in o.items():
        if k in ('ms',) or k.startswith('_'):
            continue
        out['v2_' + k if k in ('z_REF', 'z_B2', 'r2') else k] = v
    out['a_frame'] = b['a_frame']
    out['nf_frame'] = b['nf_frame']
    out.update(comp)
    t['ms_v2_all'] = 1e3 * (time.perf_counter() - t0)
    p90, med = frame_p90(p['path'], b)
    bl = float(np.mean(b['black']))
    wmed = float(np.median(win)) - bl
    out.update(frame_p90_dn=p90, frame_med_dn=med, tile_dn=wmed, rel_p90=wmed / p90 if p90 > 0 else float('nan'))
    out.update(t)
    return out


def path_of(rel, folder, dire, file):
    for q in (os.path.join(RAWS, rel), os.path.join(RAWS, folder, file), os.path.join(RAWS, folder, dire, file)):
        if os.path.isfile(q):
            return q
    raise FileNotFoundError(rel)


def refaf_job(job):
    """new columns at the AF box of one reference row. job = (rel, folder, dir, file, box, a_pool, nf_pool)"""
    import rawdetail_v2 as R
    import v3comp as VC

    rel, folder, dire, file, box, a_pool, nf_pool = job
    try:
        path = path_of(rel, folder, dire, file)
        b = R.prepare(path, box)
        o = VC.window_features(b['win'], b['ph'], b['origin'], b['black'], b['obv'], b['a_frame'], a_pool)
        o.update(VC.v2m1_only(b, a_pool, nf_pool))
        o.update(rel=rel, a_frame=b['a_frame'])
        return o
    except Exception as e:  # noqa
        return dict(rel=rel, err=repr(e))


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
    mode = sys.argv[1] if len(sys.argv) > 1 else 'tiles'
    nw = min(int(sys.argv[2]) if len(sys.argv) > 2 else 12, 12)
    os.nice(10)
    t0 = time.time()
    if mode == 'tiles':
        picks = load_picks()
        lim = int(os.environ.get('V3_LIMIT', '0'))
        if lim:
            picks = picks[:lim]
        with Pool(nw) as pool:
            rows = []
            for i, o in enumerate(pool.imap(tile_job, picks, chunksize=1)):
                rows.append(o)
                if 'err' in o:
                    print('FAIL', o, flush=True)
                if i % 20 == 0:
                    print('tiles', i, '%.0f s' % (time.time() - t0), flush=True)
        write([r for r in rows if 'err' not in r], os.path.join(OUT, 'tiles_feat.csv'))
    else:
        v2 = list(csv.DictReader(open(os.path.join(RN, 'pick', 'v2.csv'))))
        fr = {r['rel']: r for r in csv.DictReader(open(os.path.join(RN, 'base', 'frames.csv')))}
        jobs = []
        for r in v2:
            if r['role_v2'] != 'ref' or r['rel'] not in fr:
                continue
            fb = fr[r['rel']]
            box = tuple(int(float(v)) for v in fb['af_boxes'].split(';')[0].split(','))
            jobs.append((r['rel'], fb['folder'], fb['dir'], fb['file'], box, float(r['noise_a']), float(r['noise_nf'])))
        with Pool(nw) as pool:
            rows = []
            for i, o in enumerate(pool.imap(refaf_job, jobs, chunksize=2)):
                rows.append(o)
                if 'err' in o:
                    print('FAIL', o, flush=True)
                if i % 50 == 0:
                    print('refaf', i, '%.0f s' % (time.time() - t0), flush=True)
        write([r for r in rows if 'err' not in r], os.path.join(OUT, 'refaf_feat.csv'))
    print('done', len(rows), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
