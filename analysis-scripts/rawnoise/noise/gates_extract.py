# THROWAWAY spike code (Frame Noise gates, 2026-10-07). Not runtime. CR3 files read only.
"""Full per-frame Frame Noise readings (a, a_se, n_bins, n_tiles, resid, contam, b_g, m_lo, m_hi, m_w, ISO, bit depth,
camera model, shutter mode) of the 854 set (AF boxes of merged_v2.csv) and of the cross-body raw samples (a 300 x 300
crop-px box at the crop centre, standing in for an AF window). Runs field.rawgate.features with framenoise.estimate
wrapped to keep the whole result. Output $NOISE_OUT/gates_frames.pkl. Usage: gates_extract.py [workers]"""

import csv
import glob
import os
import pickle
import sys
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, HERE)
sys.path.insert(0, REPO)
SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
RN = os.path.join(SCRATCH, 'rawnoise')
OUT = os.environ.get('NOISE_OUT', os.path.join(RN, 'noise2'))
SAMPLES = os.environ.get('RAW_SAMPLES', os.path.expanduser('~/magpie-data/raw-samples'))


def one(job):
    import frames854 as F
    from field import framenoise, rawcrop, rawgate

    path, box, tag = job
    keep = {}
    orig = framenoise.estimate

    def spy(*a, **k):
        keep.update(orig(*a, **k))
        return keep

    framenoise.estimate = spy
    try:
        inf = rawcrop.info(path, measure=False)
        if box is None:
            cl, ct, cw, ch = inf['crop']
            box = (cw // 2 - 150, ch // 2 - 150, cw // 2 + 150, ch // 2 + 150)
        row = dict(af_mode='single', af_boxes='%d,%d,%d,%d' % tuple(box))
        f = rawgate.features(path, row, threads=1)
        model, shutter = F.meta_of(path)
        d = dict(keep)
        d.update(
            path=path, tag=tag, model=model, shutter=shutter, m_w=f['noise']['m_w'], nbits=f['noise']['nbits'],
            iso=float(inf['iso']),
        )  # fmt: skip
        return d
    except Exception as e:  # noqa: one failing frame must not stop the others
        return dict(path=path, tag=tag, err=repr(e))
    finally:
        framenoise.estimate = orig


def main():
    os.nice(10)
    os.makedirs(OUT, exist_ok=True)
    nw = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    jobs = []
    for r in csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv'))):
        if os.path.exists(r['path']):
            jobs.append((r['path'], tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1')), 's854'))
    for p in sorted(glob.glob(os.path.join(SAMPLES, '*', '*.cr3'))):
        jobs.append((p, None, 'sample'))
    t0 = time.time()
    out = []
    with Pool(nw) as p:
        for i, o in enumerate(p.imap(one, jobs, chunksize=2)):
            out.append(o)
            if 'err' in o:
                print('FAIL', o, flush=True)
            if i % 100 == 0:
                print('frames', i, '%.0f s' % (time.time() - t0), flush=True)
    pickle.dump(out, open(os.path.join(OUT, 'gates_frames.pkl'), 'wb'))
    print('done', sum('err' not in o for o in out), 'of', len(jobs), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
