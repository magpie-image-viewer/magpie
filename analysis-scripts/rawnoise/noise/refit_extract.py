# THROWAWAY spike code (Frame Noise refit, 2026-10-07). Not runtime. CR3 files read only.
"""Per-frame Frame Noise readings of the 854 set for the Fusion refit: runs field/rawgate.features on every frame of
merged_v2.csv (the AF box of the table) and keeps the frame's own noise estimate (a, a_se, bins, m_w, b_g), the
a-independent RAW sums, the decode bit depth, the camera model and shutter mode. Output $NOISE_OUT/refit_frames.pkl.
Usage: refit_extract.py [workers]"""

import csv
import os
import pickle
import sys
import time
from multiprocessing import Pool

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
RN = os.path.join(SCRATCH, 'rawnoise')
OUT = os.environ.get('NOISE_OUT', os.path.join(RN, 'noise', 'refit'))


def one(job):
    import frames854 as F
    from field import rawgate

    path, box = job
    try:
        row = dict(af_mode='single', af_boxes='%d,%d,%d,%d' % box)
        f = rawgate.features(path, row, threads=1)
        model, shutter = F.meta_of(path)
        return dict(
            path=path,
            noise=f['noise'],
            sums=f['sums'],
            model=model,
            shutter=shutter,
            r2=f['lum_r2post'],
            z2=f['lum_z2_log10'],
        )
    except Exception as e:  # noqa: one failing frame must not stop the others
        return dict(path=path, err=repr(e))


def main():
    os.nice(10)
    nw = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    jobs = []
    for r in csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv'))):
        if os.path.exists(r['path']):
            jobs.append((r['path'], tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))))
    t0 = time.time()
    out = []
    with Pool(nw) as p:
        for i, o in enumerate(p.imap(one, jobs, chunksize=2)):
            out.append(o)
            if 'err' in o:
                print('FAIL', o, flush=True)
            if i % 100 == 0:
                print('frames', i, '%.0f s' % (time.time() - t0), flush=True)
    pickle.dump(out, open(os.path.join(OUT, 'refit_frames.pkl'), 'wb'))
    print('done', sum('err' not in o for o in out), 'of', len(jobs), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
