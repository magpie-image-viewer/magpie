#!/usr/bin/env python3
"""Subject-context features (field/subject.py + focus_abs.measure_subject) for every
single-box park1 frame, for the viewer cache migrations (f5 -> f6: migrate_cache_f6.py; f6 -> f7:
migrate_cache_f7.py, which wants a run with fa4's fa_s_bf25, e.g. --out park1_subject_f7.csv).

Run it with a Python that has onnxruntime (the detector is optional everywhere else):

    R52_ORT_THREADS=2 $R52_DATA/_venv_det/bin/python \
        subject_park1.py [-j 8] [--files LIST] [--out CSV] [--limit N] [--cache CACHE_JSON] [--raw ROOT]

The AF box, the previous frame's box (same burst, <= 100 ms) and the frozen flag come
from the park1 frame cache (field/park1/cache.json) through field.burst.analyse, the
same geometry the viewer uses. Rows are appended to park1_subject.csv (or --out) as
frames finish, so a restart resumes; progress with an ETA goes to stdout every 50
frames (run with nohup and tail the log). --files: a text file of CR3 paths (or
dir/file names) to limit the run, e.g. for a timing test.

Environment: R52_REPO (default <repo>), R52_MODELS,
R52_SUBJECT_MODEL, R52_ORT_PROVIDERS, R52_ORT_THREADS (see field/subject.py);
R52_DET_BACKEND, R52_DET_SHARE for the ncnn GPU backend (see field/det_backend.py and
docs/INSTALL.md section 6). With ncnn the workers share the main process's GPU session.
"""
import argparse, csv, glob, json, os, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed
# numpy's BLAS (OpenBLAS / MKL) starts one busy-waiting thread per core in every process. The only BLAS
# call on the per-frame path, the small mask product in field/subject.py, gains nothing from them, and in
# a process pool they oversubscribe the CPU (about 2 s of CPU per frame). One thread gives the same results.
for _v in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_v, '1')

REPO = os.environ.get('R52_REPO', '<repo>')
sys.path.insert(0, REPO)
import numpy as np                              # noqa: E402
import pandas as pd                             # noqa: E402
from core import af_bird                        # noqa: E402
from field import burst, focus_abs, frame, subject, tjdec   # noqa: E402

RAW = $R52_RAWS/park1'
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'park1_subject.csv')
CACHE = '<repo>/field/park1/cache.json'      # read only
COLS = ['dir', 'file', 'subj_box'] + list(focus_abs.SUBJECT_KEYS) + ['s_model', 'error']


def _box(s):
    try:
        b = [float(v) for v in str(s).split(',')]
    except ValueError:
        return None
    return b if len(b) == 4 and b[2] > b[0] and b[3] > b[1] else None


def geometry(cache=CACHE, raw=RAW):
    """single-box frames under raw (default park1) with box, previous box and frozen flag (burst.analyse on the cache)"""
    c = json.load(open(cache))
    rows = [r for k, r in c.items() if 'error' not in r and k.split(':', 1)[1].startswith(raw.rstrip('/') + '/')]
    for r in rows:
        for k in ('gdesc', 'bdesc'):
            if isinstance(r.get(k), list):
                r[k] = np.asarray(r[k], np.float32)
    df = burst.analyse(pd.DataFrame(rows))
    df = df.sort_values(['burst', 'i'])
    out = []
    prev = {}
    for r in df.itertuples():
        key = (r.dir, r.burst)
        p = prev.get(key)
        prev[key] = r
        if r.af_mode != 'single' or _box(r.af_boxes) is None:
            continue
        pb = None
        if p is not None and p.i == r.i - 1 and np.isfinite(r.dt_ms) and r.dt_ms <= 100 and p.af_mode == 'single':
            pb = _box(p.af_boxes)
        out.append(dict(path=r.path, dir=r.dir, file=r.file, box=_box(r.af_boxes), prev=pb, frozen=bool(r.frozen)))
    return out


def job(f):
    row = dict(dir=f['dir'], file=f['file'], s_model=subject.MODEL_V, error='')
    try:
        head, jpg = af_bird.read_cr3(f['path'])
        W, H, _ = tjdec.header(jpg)
        d = frame.subject_features(jpg, f['box'], f['prev'], W, H, f['frozen'])
        if not d:
            return dict(row, error='no detector')
        return dict(row, **{k: d.get(k, '') for k in ['subj_box'] + list(focus_abs.SUBJECT_KEYS)})
    except Exception as e:
        return dict(row, error=type(e).__name__)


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
    except ImportError:                         # R52_REPO checkout without det_backend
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
