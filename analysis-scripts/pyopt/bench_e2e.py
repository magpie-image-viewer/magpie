#!/usr/bin/env python3
"""End-to-end per-frame benchmark of the box-only analysis: original Python, optimised Python,
hybrid (optimised Python with the C++ sharp library's box features) and the C++ library alone.

usage: bench_e2e.py MANIFEST.csv single [--every K] [--modes base,fast,hybrid,cpp]
       bench_e2e.py MANIFEST.csv pool --workers 14 [--chunk 2] [--modes ...] [--start forkserver]
       bench_e2e.py MANIFEST.csv cppbatch --workers 16

Modes (all with MAGPIE_SUBJECT=0, no tiles, as the viewer's first pass):
  base    field.frame.analyse (exiftool maker notes, numpy measures)
  fast    field.fastframe.analyse (fastmeta, boxkern kernels, luma preview)
  hybrid  fastframe.analyse with box_measure = sharplib.measure_u8 (C++ fa-like features)
  cpp     fastmeta for the AF box + sharplib.measure_cr3 (the library reads and decodes the CR3
          itself; no sharp.measures / ring / preview descriptors: box features only)
single: one process (pin it with taskset), modes interleaved per frame in rotating order after an
untimed warm-up pass; prints mean / median ms per frame per mode.
pool: a ProcessPoolExecutor like the viewer's (chunksize, start method), wall time over the frames
after the workers are warm; prints ms per frame (wall / frames) and frames per second.
cppbatch: sharplib.measure_cr3_batch with the library's own thread pool (boxes from the manifest).
The C++ library is found through SHARPLIB_PY (directory of sharplib.py), default
$MAGPIE_SHARPLIB/python, else <repo>/../sharplib/python.
"""

import argparse, csv, multiprocessing as mp, os, sys, time

os.environ['MAGPIE_SUBJECT'] = '0'
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(
    0,
    os.environ.get('SHARPLIB_PY')
    or os.path.join(os.environ.get('MAGPIE_SHARPLIB') or os.path.join(os.path.dirname(ROOT), 'sharplib'), 'python'),
)
import numpy as np  # noqa: E402

_SL = None


def _sl():
    global _SL
    if _SL is None:
        import sharplib

        sharplib.load()
        _SL = sharplib
    return _SL


def _cx(crop, box, iso):
    d = _sl().measure_u8(np.ascontiguousarray(crop), box, iso if np.isfinite(iso) else 0.0).as_dict()
    return {'cx_' + k: v for k, v in d.items()}


def run(mode, path):
    if mode == 'base':
        from field import frame

        return frame.analyse(path)
    from field import fastframe

    if mode == 'fast':
        return fastframe.analyse(path)
    if mode == 'hybrid':
        return fastframe.analyse(path, box_measure=_cx)
    if mode == 'cpp':
        from core import af_bird
        from field import fastmeta, meta, tjdec

        head, jpg = af_bird.read_cr3(path)  # header + embedded-JPEG offsets only (the library re-reads the JPEG)
        e, _ = fastmeta.get(None, os.path.basename(path), head)
        W, H, _ = tjdec.header(jpg)
        boxes = meta.af_boxes(e, W, H)
        if len(boxes) != 1:
            return {}
        try:
            return _sl().measure_cr3(path, boxes[0], float(e.get('ISO') or 0)).as_dict()
        except _sl().SharpError:  # box too small etc.: the Python paths return a row without fa_*
            return {}
    raise ValueError(mode)


def _init(mallopt=False):
    os.environ['MAGPIE_SUBJECT'] = '0'
    if mallopt:
        from field import fastframe

        fastframe.tune_malloc()
    from field import frame, fastframe  # noqa: F401  (imports + library load before timing)

    _sl()


def _job(a):
    mode, path = a
    run(mode, path)
    return 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('manifest')
    ap.add_argument('what', choices=('single', 'pool', 'cppbatch'))
    ap.add_argument('--every', type=int, default=1)
    ap.add_argument('--n', type=int, default=0)
    ap.add_argument('--modes', default='base,fast,hybrid,cpp')
    ap.add_argument('--workers', type=int, default=14)
    ap.add_argument('--chunk', type=int, default=2)
    ap.add_argument('--start', default='forkserver')
    ap.add_argument('--mallopt', action='store_true', help='fastframe.tune_malloc() in every worker')
    a = ap.parse_args()
    rows = list(csv.DictReader(open(a.manifest)))[:: a.every]
    if a.n:
        rows = rows[: a.n]
    paths = [r['path'] for r in rows]
    modes = a.modes.split(',')
    print(f'{len(paths)} frames, load {os.getloadavg()}', flush=True)
    if a.what == 'single':
        _init()
        for p in paths:  # warm-up: page cache, imports, exiftool start
            for m in modes:
                run(m, p)
            break
        for p in paths:
            with open(p, 'rb') as f:
                f.read(1 << 16)
        T = {m: [] for m in modes}
        for i, p in enumerate(paths):
            for j in range(len(modes)):
                m = modes[(i + j) % len(modes)]
                t0 = time.perf_counter()
                run(m, p)
                T[m].append(time.perf_counter() - t0)
        for m in modes:
            v = 1e3 * np.array(T[m])
            print(f'{m:8s} mean {v.mean():7.2f} ms  median {np.median(v):7.2f}  p90 {np.percentile(v, 90):7.2f}')
    elif a.what == 'pool':
        from concurrent.futures import ProcessPoolExecutor

        ctx = mp.get_context(a.start)
        with ProcessPoolExecutor(a.workers, mp_context=ctx, initializer=_init, initargs=(a.mallopt,)) as ex:
            list(ex.map(_job, [(m, paths[i % len(paths)]) for m in modes for i in range(2 * a.workers)]))  # warm
            for m in modes:
                t0 = time.perf_counter()
                list(ex.map(_job, [(m, p) for p in paths], chunksize=a.chunk))
                dt = time.perf_counter() - t0
                print(
                    f'{m:8s} workers {a.workers} chunk {a.chunk} {a.start}{" mallopt" if a.mallopt else ""}: {1e3 * dt / len(paths):6.2f} ms/frame wall, '
                    f'{len(paths) / dt:6.1f} frames/s, load {os.getloadavg()[0]:.2f}',
                    flush=True,
                )
    else:
        sl = _sl()
        boxes = [[float(v) for v in r['af_box'].split(',')] for r in rows]
        isos = [float(r['iso'] or 0) for r in rows]
        sl.measure_cr3_batch(paths[:32], boxes[:32], isos[:32], a.workers)
        t0 = time.perf_counter()
        res = sl.measure_cr3_batch(paths, boxes, isos, a.workers)
        dt = time.perf_counter() - t0
        print(
            f'cppbatch threads {a.workers}: {1e3 * dt / len(paths):6.2f} ms/frame wall, {len(paths) / dt:6.1f} frames/s, '
            f'errors {sum(1 for rc, _ in res if rc)}, load {os.getloadavg()[0]:.2f}'
        )


if __name__ == '__main__':
    main()
