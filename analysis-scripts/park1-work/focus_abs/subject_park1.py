#!/usr/bin/env python3
"""Subject-context features (field/subject.py + focus_abs.measure_subject) for every
single-box park1 frame, for the viewer cache migrations (f5 -> f6: migrate_cache_f6.py; f6 -> f7:
migrate_cache_f7.py, which wants a run with fa4's fa_s_bf25, e.g. --out park1_subject_f7.csv).

Run it with a Python that has onnxruntime (the detector is optional everywhere else):

    MAGPIE_ORT_THREADS=2 $MAGPIE_DATA/_venv_det/bin/python \
        subject_park1.py [-j 8] [--files LIST] [--out CSV] [--limit N] [--cache CACHE_JSON] [--raw ROOT]

The AF box, the previous frame's box (same burst, <= 100 ms) and the frozen flag come
from the park1 frame cache (field/park1/cache.json) through field.burst.analyse, the
same geometry the viewer uses. Rows are appended to park1_subject.csv (or --out) as
frames finish, so a restart resumes; progress with an ETA goes to stdout every 50
frames (run with nohup and tail the log). --files: a text file of CR3 paths (or
dir/file names) to limit the run, e.g. for a timing test.

Environment: MAGPIE_REPO (default <repo>), MAGPIE_MODELS,
MAGPIE_SUBJECT_MODEL, MAGPIE_ORT_PROVIDERS, MAGPIE_ORT_THREADS (see field/subject.py);
MAGPIE_DET_BACKEND, MAGPIE_DET_SHARE for the ncnn GPU backend (see field/det_backend.py and
docs/INSTALL.md section 6). With ncnn the workers share the main process's GPU session.
"""
import os as _os, sys as _sys
_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, csv, glob, json, os, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed
# numpy's BLAS (OpenBLAS / MKL) starts one busy-waiting thread per core in every process. The only BLAS
# call on the per-frame path, the small mask product in field/subject.py, gains nothing from them, and in
# a process pool they oversubscribe the CPU (about 2 s of CPU per frame). One thread gives the same results.
for _v in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_v, '1')

REPO = os.environ.get('MAGPIE_REPO', PATHS.REPO)
sys.path.insert(0, REPO)
import numpy as np                              # noqa: E402
import pandas as pd                             # noqa: E402
import af_field                                 # noqa: E402
from field import burst, focus_abs, subject      # noqa: E402

RAW = f'{PATHS.RAWS}/park1'
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'park1_subject.csv')
CACHE = f'{PATHS.REPO}/field/park1/cache.json'      # read only
COLS = ['dir', 'file', 'subj_box'] + list(focus_abs.SUBJECT_KEYS) + ['s_model', 'error']


def geometry(cache=CACHE, raw=RAW):
    """single-box frames under raw (default park1) with box, previous box and frozen flag (burst.analyse on the cache)"""
    c = json.load(open(cache))
    rows = [r for k, r in c.items() if 'error' not in r and k.split(':', 1)[1].startswith(raw.rstrip('/') + '/')]
    for r in rows:
        for k in ('gdesc', 'bdesc'):
            if isinstance(r.get(k), list):
                r[k] = np.asarray(r[k], np.float32)
    return af_field.det_geometry(burst.analyse(pd.DataFrame(rows)))


def job(f):
    return af_field.subject_work(f)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('-j', type=int, default=max(1, (os.cpu_count() or 2) // 2))
    ap.add_argument('--files')
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--limit', type=int)
    ap.add_argument('--cache', default=CACHE, help='frame cache with the box geometry (read only)')
    ap.add_argument('--raw', default=RAW, help='root folder of the frames to run (default park1); another shoot '
                    'needs its own --cache and --out, and migrate_cache_f7.py the same --raw')
    a = ap.parse_args()
    if not subject.available():
        sys.exit('no detector: onnxruntime or the model is missing (see field/subject.py)')
    try:                                        # ncnn GPU session: the workers share this one
        from field import det_backend
        det_backend.serve_in_thread(subject.session())
    except ImportError:                         # MAGPIE_REPO checkout without det_backend
        pass
    print(f'detector {subject._info}', flush=True)
    t0 = time.time()
    frames = geometry(a.cache, a.raw)
    print(f'{len(frames)} single-box frames from the cache in {time.time() - t0:.0f} s', flush=True)
    if a.files:
        want = {'/'.join(l.strip().split('/')[-2:]) for l in open(a.files) if l.strip()}
        frames = [f for f in frames if f"{f['dir']}/{f['file']}" in want]
    done = set()
    if os.path.exists(a.out):
        with open(a.out, newline='') as fh:
            rd = csv.DictReader(fh)
            if rd.fieldnames != COLS:     # e.g. a pre-fa4 CSV without fa_s_bf25: appending would misalign columns
                sys.exit(f'{a.out} has other columns than this version writes; use a new --out')
            done = {(r['dir'], r['file']) for r in rd if not r.get('error')}
    todo = [f for f in frames if (f['dir'], f['file']) not in done][:a.limit]
    print(f'{len(frames)} frames, {len(done)} done, {len(todo)} to go, -j {a.j}', flush=True)
    new = not os.path.exists(a.out)
    t0 = time.time()
    with open(a.out, 'a', newline='') as fh, ProcessPoolExecutor(a.j) as ex:
        w = csv.DictWriter(fh, fieldnames=COLS)
        if new:
            w.writeheader()
        futs = [ex.submit(job, f) for f in todo]
        for n, fu in enumerate(as_completed(futs), 1):
            w.writerow(fu.result())
            if n % 50 == 0 or n == len(todo):
                fh.flush()
                el = time.time() - t0
                print(f'{n}/{len(todo)}  {el / 60:.1f} min  {el / n:.2f} s/frame  eta {el / n * (len(todo) - n) / 60:.1f} min',
                      flush=True)
    print('DONE', flush=True)


if __name__ == '__main__':
    main()
