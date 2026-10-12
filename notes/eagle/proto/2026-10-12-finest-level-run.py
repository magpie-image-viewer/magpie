# PROTOTYPE, not runtime code. eagle 2026-10-12. Finest CRX level (L0) as the detail signal of the AF box: per-frame
# runner of finest_level_features (2026-10-12-raw-signal.py, section F) on real CR3 frames, opened read only.
"""Per frame: the AF box (clipped to the crop) plus 16 sensor px, decoded in full; black, read variances and the frame's
shot slope from rawdetail_v2.prepare; the C-RAW step of each L0 sub-band of G1 and G2 from the coefficient comb of a
512 x 512 window at the box centre; finest_level_features on the box planes. For the near-miss set also the RAW Box
library features on the pruned and the shrink greys and the shipped RAW Detail cross spectrum, for comparison.

Usage: py.sh 2026-10-12-finest-level-run.py <854|nearmiss16> OUT.csv [workers]
"""

import csv
import importlib.util
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, fn):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


RS = _load('rs', '2026-10-12-raw-signal.py')
RUN = _load('run', '2026-10-12-raw-signal-run.py')
M = 16  # sensor px around the box


def qsteps_at(path, cx, cy, W, H):
    from field import rawcrop

    x0 = max(0, min(W - 512, cx - 256)) & ~3
    y0 = max(0, min(H - 512, cy - 256)) & ~3
    win = rawcrop.sensor(path, x0, y0, x0 + 512, y0 + 512).astype(float)
    inf = rawcrop.info(path, measure=False)
    from field import rawfeat

    offs = rawfeat.plane_offsets(inf['ph'], (x0, y0))
    out = {}
    for nm, q in (('G1', 1), ('G2', 2)):
        r, c = offs[q]
        b = RS.dwt53(win[r::2, c::2][:256, :256])
        for k in ('HL', 'LH', 'HH'):
            out[(nm, k)] = RS.detect_q(b[k])
    return out


def frame_row(job):
    path, box, tag, extra = job
    import rawdetail_v2 as R

    from field import rawcrop, rawedge

    t0 = time.perf_counter()
    try:
        b = R.prepare(path, box)
        inf = rawcrop.info(path, measure=True)
        cl, ct, cw, ch = inf['crop']
        W, H = inf['sensor']
        x0, y0 = max(0, box[0]), max(0, box[1])
        x1, y1 = min(cw, box[2]), min(ch, box[3])
        X0, Y0 = max(0, x0 + cl - M) & ~3, max(0, y0 + ct - M) & ~3
        X1, Y1 = min(W, (x1 + cl + M + 3) & ~3), min(H, (y1 + ct + M + 3) & ~3)
        t1 = time.perf_counter()
        win = rawcrop.sensor(path, X0, Y0, X1, Y1)
        t_dec = time.perf_counter() - t1
        t1 = time.perf_counter()
        winp = rawcrop.sensor(path, X0, Y0, X1, Y1, plane_mask=15 | rawcrop.PRUNE_HF)
        t_decp = time.perf_counter() - t1
        q = qsteps_at(path, (X0 + X1) // 2, (Y0 + Y1) // 2, W, H)
        planes, off = rawedge.planes_of(win, inf['ph'], (X0, Y0), b['black'])
        bd = {nm: float(b['obv'][k]) for k, nm in enumerate(rawedge.NAMES)}
        t1 = time.perf_counter()
        f = RS.finest_level_features(planes, off, float(b['a_frame']), bd, qsteps=q)
        t_feat = time.perf_counter() - t1
        row = dict(
            path=path, tag=tag, iso=b['iso'], a=b['a_frame'], box=','.join(map(str, box)), win=f'{X1 - X0}x{Y1 - Y0}'
        )
        row.update({f'fl_{k}': v for k, v in f.items()})
        row.update(q_HL=q[('G1', 'HL')], q_LH=q[('G1', 'LH')], q_HH=q[('G1', 'HH')])
        row.update(ms_full=1e3 * t_dec, ms_pruned=1e3 * t_decp, ms_feat=1e3 * t_feat)
        if extra:  # near-miss: comparison readings
            row.update(RUN.box_greys(path, box, b, inf))
            s = RS.cross_sums(b['win'], b['ph'], b['origin'], b['black'], None)
            row['GRB_r2post'] = RS.features_from_sums(s, 'GRB', float(b['a_frame']), list(b['obv']))['r2post']
        row['ms_total'] = 1e3 * (time.perf_counter() - t0)
        return row
    except Exception as e:  # noqa: BLE001
        return dict(path=path, tag=tag, err=repr(e))


def jobs_854():
    return [(p, bx, t, False) for p, bx, t in RUN.jobs_854()]


def jobs_nearmiss16():
    sys.path.insert(0, os.path.join(HERE, '..', '..', '..', 'analysis-scripts', 'fieldlib'))
    import testsets

    base = '/home/yaro/personal-repos/r52-viewer/magpie-data/_scratch/rawnoise/base/af'
    out = []
    for bu in testsets.near_miss():
        fr = {r['file']: r for r in csv.DictReader(open(os.path.join(base, bu['testset'], 'frames.csv')))}
        for p, tg in zip(bu['paths'], bu['tags']):
            r = fr.get(os.path.basename(p))
            if r is None or not r.get('af_boxes') or ';' in r['af_boxes']:
                continue
            out.append((p, tuple(int(v) for v in r['af_boxes'].split(',')), f"{bu['id']}|{tg}", True))
    return out


def main():
    which, dst = sys.argv[1], sys.argv[2]
    nw = int(sys.argv[3]) if len(sys.argv) > 3 else 12
    os.nice(10)
    jobs = jobs_854() if which == '854' else jobs_nearmiss16()
    lim = int(os.environ.get('RS_LIMIT', '0'))
    jobs = jobs[:lim] if lim else jobs
    t0 = time.time()
    rows = []
    with Pool(nw) as pool:
        for i, r in enumerate(pool.imap_unordered(frame_row, jobs, chunksize=1)):
            if 'err' in r:
                print('FAIL', r['path'], r['err'], flush=True)
            rows.append(r)
            if i % 100 == 0:
                print(which, i, len(jobs), '%.0f s' % (time.time() - t0), flush=True)
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(dst, 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)
    print('done', len(rows), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
