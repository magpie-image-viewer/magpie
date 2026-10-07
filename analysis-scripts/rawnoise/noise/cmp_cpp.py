# THROWAWAY spike code (Frame Noise C++ port check, 2026-10-07). Not runtime. CR3 files read only.
"""Compare sharp_raw_noise_frame (C++) with the numpy reference of nmodel.py (runtime form: one quincunx direction, no axial
passes, the Dark Strip variances as b) on the 854 set (merged_v2.csv, a_one of frames854.csv) and on the cross-body samples.

Per frame: the band and Dark Strip as frames854.band_of builds them, the C++ call timed (best of 3, time.perf_counter, decode
excluded) and the decode time (band_of, perf_counter). Output: $NOISE_OUT/cmp_cpp_<set>.csv and a summary on stdout: ratio
a_cpp / a_ref median, p5, p95, min, max, the share of frames within +-2 %, timings.
Usage: cmp_cpp.py 854 [workers]  |  cmp_cpp.py samples <folder> [<folder> ...]   (MAGPIE_SHARPLIB = the build to test)"""

import csv
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, HERE)
sys.path.insert(0, REPO)
SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
RN = os.path.join(SCRATCH, 'rawnoise')
OUT = os.environ.get('NOISE_OUT', os.path.join(RN, 'noise', 'spike'))


def cpp_call(band, ph, xa, by0, black, white, obv, ex):
    """(NoiseFrame, best-of-3 ms) of one band through python/sharplib.py of the library under test"""
    import nmodel as NM
    from field import framenoise

    offs = NM.plane_offsets(ph, xa, by0)
    cfa = (offs[0][0] << 1) | offs[0][1]
    best, res = 1e9, None
    band = np.ascontiguousarray(band)
    for _ in range(3):
        t0 = time.perf_counter()
        res = framenoise.estimate(band, cfa, black, white, obv, ex)
        best = min(best, 1e3 * (time.perf_counter() - t0))
    return res, best


def one(job):
    import frames854 as F
    from field import rawcrop

    path, box = job
    try:
        if box is not None:
            band, inf, xa, by0, black, obv, strip, so, ex, rows, ms_dec = F.band_of(path, box)
            ph = inf['ph']
        else:
            t0 = time.perf_counter()
            inf = rawcrop.info(path)
            cl, ct, cw, ch = inf['crop']
            o0, o1 = inf['ob']
            y0 = (ct + ch // 2 - 512) & ~1
            mfull = rawcrop.sensor(path, 0, y0, (cl + cw) & ~1, y0 + 1024)
            xa = (cl + 2) & ~1
            band, ph, by0, ex = mfull[:, xa:], inf['ph'], y0, None
            black = inf['black']
            from field import rawfeat

            obv = rawfeat.ob_variances(mfull[:, o0:o1], ph, (o0, y0))
            ms_dec = 1e3 * (time.perf_counter() - t0)
        res, ms = cpp_call(band, ph, xa, by0, black, float(inf['white']), obv, ex)
        return dict(path=path, a_cpp=res['a'], a_se_cpp=res['a_se'], n_tiles_cpp=res['n_tiles'], n_bins_cpp=res['n_bins'],
                    status=res['status'], ms_cpp=ms, ms_decode=ms_dec, iso=float(inf['iso']))  # fmt: skip
    except Exception as e:  # noqa: a decode failure on one file must not stop the others
        return dict(path=path, err=repr(e))


def summary(a_cpp, a_ref, label):
    ok = np.isfinite(a_cpp) & np.isfinite(a_ref) & (a_ref > 0)
    r = a_cpp[ok] / a_ref[ok]
    print(f'{label}: n={len(a_cpp)} both finite={ok.sum()} cpp NaN where ref finite={(~np.isfinite(a_cpp) & np.isfinite(a_ref)).sum()} '
          f'ref NaN where cpp finite={(np.isfinite(a_cpp) & ~np.isfinite(a_ref)).sum()}')  # fmt: skip
    print(f'  ratio median {np.median(r):.5f} p5 {np.percentile(r, 5):.5f} p95 {np.percentile(r, 95):.5f} min {r.min():.5f} '
          f'max {r.max():.5f}; within +-2% {100 * np.mean(np.abs(r - 1) <= 0.02):.2f}%; within +-0.1% {100 * np.mean(np.abs(r - 1) <= 0.001):.2f}%')  # fmt: skip


def main():
    os.nice(10)
    os.makedirs(OUT, exist_ok=True)
    mode = sys.argv[1]
    if mode == '854':
        nw = min(int(sys.argv[2]) if len(sys.argv) > 2 else 6, 8)
        ref = {r['path']: r for r in csv.DictReader(open(os.path.join(OUT, 'frames854.csv')))}
        boxes = {r['path']: tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))
                 for r in csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv')))}  # fmt: skip
        jobs = [(p, boxes[p]) for p in ref if p in boxes]
    else:
        nw = 1
        ref = {}
        bref = {(r['dir'], r['file']): r for r in csv.DictReader(open(os.path.join(OUT, 'bodies.csv')))}
        jobs = []
        for d in sys.argv[2:]:
            jobs += [(os.path.join(d, f), None) for f in sorted(os.listdir(d)) if f.lower().endswith('.cr3')]
    if mode != '854':
        ref = {p: bref[(os.path.basename(os.path.dirname(p)), os.path.basename(p))] for p, _ in jobs
               if (os.path.basename(os.path.dirname(p)), os.path.basename(p)) in bref}  # fmt: skip
    t0 = time.time()
    out = []
    with Pool(nw) as p:
        for i, o in enumerate(p.imap(one, jobs, chunksize=2)):
            if 'err' in o:
                print('FAIL', o, flush=True)
            else:
                out.append(o)
            if i % 100 == 0:
                print('frames', i, '%.0f s' % (time.time() - t0), flush=True)
    name = 'cmp_cpp_%s.csv' % mode
    with open(os.path.join(OUT, name), 'w', newline='') as f:
        w = csv.DictWriter(f, sorted({k for o in out for k in o}))
        w.writeheader()
        w.writerows(out)
    ms = np.array([o['ms_cpp'] for o in out])
    dec = np.array([o['ms_decode'] for o in out])
    print(
        f'C++ call ms (best of 3, decode excluded): median {np.median(ms):.2f} p95 {np.percentile(ms, 95):.2f} max {ms.max():.2f}'
    )
    print(f'decode ms median {np.median(dec):.1f}; decode + call median {np.median(dec + ms):.1f}')
    if ref:
        a_cpp = np.array([o['a_cpp'] for o in out])
        a_ref = np.array([float(ref[o['path']]['a_one'] or 'nan') for o in out])
        summary(a_cpp, a_ref, '854 set')
        iso = np.array([o['iso'] for o in out])
        for lo, hi in ((0, 1600), (1600, 6400), (6400, 1e9)):
            s = (iso >= lo) & (iso < hi)
            summary(a_cpp[s], a_ref[s], f'  ISO [{lo}, {hi})')
    print('done', len(out), 'of', len(jobs), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
