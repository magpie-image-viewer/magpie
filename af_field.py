#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""AF behaviour in real-life Canon R5 II bursts (no screen, no ground truth).

usage: python3 af_field.py DIR_OR_FILE... --out field/<set> [-j N] [--jpg] [--gap 0.3]
                          [--fd-lag-cr3 K] [--fd-lag-jpg K] [--no-sheets] [--no-plots]
                          [--box-backend auto|cpp]

Input: CR3 raws (the full-size JPEG embedded in each is analysed) or in-camera
JPEGs; folders are searched recursively for CR3s (or JPGs with --jpg / when a
folder has no CR3). Raw files are only read.
Per-file results are cached in OUT/cache.json (key: path, size, mtime), so a
re-run only processes new files; burst grouping and verdicts are recomputed.
The box features come from the C++ sharpness library (field/boxbackend.py; libsharp is required, the program
exits with the build instructions when it is missing; each row records cpp in box_backend); cached rows of the
removed python / numpy backends, or of an older library model, are processed again.
The levels are box-only and work for any subject; the subject of a burst is selected in the viewer.

Per frame (OUT/frames.csv): capture time, burst id, ms since the burst's first
frame; Servo settings (case / TS / A-D / Case Auto), AF area, subject, eye,
WAT, drive, shutter, lens, focal length, aperture, shutter speed, ISO, camera
roll/pitch; AF box(es) in the frame's own image pixels, single / multi ('lost'), head
(square) or body box, box jumps, frozen box; lens focus distance (fd_mm, float
from maker-note tag 0x4058) and its depth of field, direction reversals;
marker-free focus score in the box (edge steepness `es`, `es_rel` = relative
to the burst's best frames), the same in a ring around the box (bg_ratio > 1 =
surroundings sharper than the box), motion-blur indicators, and a verdict:
sharp / soft / motion / bg / lost. Column meanings: field/burst.py, field/sharp.py.

Per burst (OUT/bursts.csv, OUT/summary.txt): settings, frames, share of
frames judged sharp (of all and of tracked ones), when sharpness first drops,
box losses / freezes / jumps, head-box share and head<->body flip rate, focus
distance start/end/slope and reversals.
Plots: OUT/overview.png (verdict per frame, one row per burst),
OUT/timelines/burst_N.png (score, ring/box ratio, focus distance),
OUT/sheets/burst_N.jpg (contact sheet per burst of >= 3 frames: frame + full-res box crop,
verdict colour; plus OUT/sheets/folder_<dir>_NN.jpg when most bursts are single frames).
See AF-FIELD-TOOLS.md for validation on the screen raws and the limits.
"""

import argparse, json, os, signal, sys, time, warnings
from concurrent.futures import ProcessPoolExecutor

# numpy's BLAS (OpenBLAS / MKL) starts one busy-waiting thread per core in every process. The only BLAS
# call on the per-frame path, the small mask product in field/subject.py, gains nothing from them, and in
# a process pool they oversubscribe the CPU (about 2 s of CPU per frame). One thread gives the same results.
for _v in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_v, '1')
# OpenMP (LibRaw in rawpy: the CR3 decode when crxfast is missing, the ORF demosaic) starts one thread per core in
# each pool worker, so the pool ran up to cores x cores threads. The worker processes (this file imported as
# __mp_main__ by the forkserver or by spawn, before any OpenMP library loads) get one thread, like BLAS above; this
# process keeps its own default for the decodes it runs itself. Same results; on 300 R5 II frames without crxfast
# (-j 14) it saves about 15 % of the CPU time at the same wall time. OMP_NUM_THREADS set by the user wins.
if __name__ == '__mp_main__':
    os.environ.setdefault('OMP_NUM_THREADS', '1')
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from field import boxbackend, burst as B, cpus, fastmeta, report  # noqa: E402
from field import paths as mounts  # noqa: E402  (camera mount check)

CACHE_V = (
    'c8' + ('+gx2' if os.environ.get('MAGPIE_RAW_GATED_CROSS', '') == '1' else '')
)  # the Edge Gated Cross switch (field/rawgate.py GATED_CROSS) changes the stored RAW sums, so it is part of every cache key; c8: + the RAW Edge Width reading (columns raw_ew_*, field/rawedge.py), read in the analysis pass with the frame's own noise slope; c7: the RAW features are the ungated v1 sums again (Edge Gated Cross left the rating pass), rows from 768284c to here held gated sums (GATE_V g7); c6: the library applies no grain cap (no camera table), the grain energies are the frame's own flat-block estimates, + fa_p, fa_tile75 and es_n50 of capped frames move (sharplib grain-folder); c5: the Noise Anchor transfers at equal RAW noise (GATE_V g6), a setting's threshold can move; c4: the Frame Noise gates are measured (texture reading contam >= 0.97), not ISO numbers, + column raw_contam; c3: the RAW features use the frame's own noise slope (Frame Noise), + columns raw_a*, raw_sums; c2: Diffraction Correction in the stored fa_p, fa_level and lum_r2post, + columns diff*
# (field/diffraction.py). Frame-row cache version: bump (c2, c3, ...) when a row's contents change. The 'c' series replaced
# the 'f' series (f4 to f22) on 2026-10-05; the prefix differs so no old row can match a new key.
DROP = ('gdesc', 'bdesc', 'focus_pts', 'path', 'box_es_dirs')

# box feature columns that burst.analyse reads and a frame without an AF box does not have: added (empty) only
# when no frame of the folder has them (af_viewer.py applies the same set)
NOBOX_COLS = dict(
    mbox='',
    **{
        k: float('nan')
        for k in (
            'box_es25',
            'box_es40',
            'box_es60',
            'ring_es25',
            'ring_es40',
            'ring_es60',
            'box_mb',
            'box_lapn',
            'ring_lapn',
        )
    },
)


def find(inputs, jpg=False):
    out = []
    for p in inputs:
        if not os.path.isdir(p):
            out.append(p)
            continue
        for root, dirs, files in os.walk(p):
            dirs.sort()
            cr3 = [] if jpg else [f for f in files if f.upper().endswith(('.CR3', '.ORF'))]
            use = cr3 or [f for f in files if f.lower().endswith(('.jpg', '.jpeg'))]
            out += [os.path.join(root, f) for f in sorted(use)]
    return out


_TILES = None
_BACKEND = 'cpp'  # box backend of this worker process (resolved once in the main process)


def _init(tiles, backend=None):
    global _TILES, _BACKEND
    _TILES = tiles
    if backend:
        _BACKEND = backend
    boxbackend.worker_init(_BACKEND)  # cpp: load libsharp once per worker, not per frame
    # one onnxruntime thread per pool worker (the pool already fills the cores); MAGPIE_ORT_THREADS overrides
    os.environ.setdefault('MAGPIE_ORT_THREADS', '1')


def _work(p, raw=True):
    try:
        return boxbackend.analyse(p, _TILES, _BACKEND, raw)
    except Exception as e:  # keep going; the row records the error
        return dict(
            file=os.path.basename(p),
            dir=os.path.basename(os.path.dirname(os.path.abspath(p))),
            path=os.path.abspath(p),
            error=f'{type(e).__name__}: {e}',
        )


def first_pass(pool, work, todo, folder, jobs, on_cal=None, cancelled=None):
    """generator over the first pass of the files todo: yields (index into todo, finished row) in the order the
    rows are done. work(path, raw) is the pool worker (_work, or cr3compat.work); pool the process pool; jobs its
    worker count. The Noise Anchor calibration (rawgate.calibrate_plan / calibrate_finish) overlaps the analysis
    instead of preceding it: the headers are read as pool tasks, the frames to measure go to the front of the
    queue, and their fa_sn comes from their own analysis rows (rawgate.row_measure, bit-identical to the
    separate measurement of rawgate.calibrate); their relative RAW noise comes from one more pool task per
    frame once its row is in (rawgate.cal_raw, a RAW read of the AF window and the Dark Strip). The gate needs the threshold, so a frame analysed before the
    calibration is done runs without its RAW step (raw False) and gets it as a second pool task
    (rawgate.add_to_row) after the calibration; every later frame runs analysis and RAW step as one task. A row
    equals the row of the one-task analysis. Only about jobs + 2 analyses are queued at a time, so the
    calibration frames start at once and the first rows are finished early. on_cal(summary, error) is called
    once, when the calibration is done (summary None: calibration off; error the exception when it failed, and
    the anchor threshold gates). cancelled() true stops the pass (the queued tasks are dropped; CancelledError
    is raised)."""
    from collections import deque
    from concurrent.futures import CancelledError, FIRST_COMPLETED, wait

    from field import rawgate

    n = len(todo)
    window = max(2, jobs) + 2
    queue = deque(range(n))  # indices not yet submitted; the calibration frames move to the front
    sent = set()
    futs = {}  # future -> (kind: 'h' header, 'a' analysis with its RAW step, 'b' analysis alone, 'r' RAW step alone, 'c' calibration RAW read; index)
    files = rawgate.cal_files(todo) if rawgate.calib_path() is not None else []
    heads, nheads = {}, 0
    for k, f in enumerate(files):
        futs[pool.submit(rawgate.cal_head, f)] = ('h', k)
        nheads += 1
    plan = need = None
    meas = {}  # index -> (ISO, fa_sn, srel) of the calibration frames (rawgate.cal_raw)
    brow = {}  # index -> analysis row, kept until the calibration frame's RAW read is submitted
    csent = set()  # calibration frames whose RAW read is submitted
    calibrated = rawgate.calib_path() is None  # off: the anchor rule alone, the RAW steps may start at once
    if calibrated and on_cal is not None:
        on_cal(None, None)
    held = []  # (index, row) of analysed single-box frames waiting for the calibration
    path_of = {p: i for i, p in enumerate(todo)}
    n_an = 0  # analysis tasks in flight

    def calibrate_done(res_err):
        nonlocal calibrated
        calibrated = True
        if on_cal is not None:
            on_cal(*res_err)

    def submit_cal():
        for i in need or ():
            if i in brow and i not in csent:
                csent.add(i)
                futs[pool.submit(rawgate.cal_raw, todo[i], brow.pop(i))] = ('c', i)

    def try_finish():
        if need is None or calibrated or any(i not in meas for i in need):
            return
        try:
            out = (rawgate.calibrate_finish(plan, {todo[i]: meas[i] for i in need}), None)
        except Exception as e:
            out = (None, e)
        calibrate_done(out)

    try:
        while True:
            if cancelled is not None and cancelled():
                raise CancelledError
            if plan is None and not calibrated and len(heads) == nheads:
                try:
                    plan = rawgate.calibrate_plan(todo, folder=folder, heads=[heads[k] for k in range(nheads)])
                except Exception as e:
                    plan = False
                    calibrate_done((None, e))
                if plan:
                    need = [path_of[x] for x in plan['frames']]
                    for i in reversed(need):
                        if i not in sent:
                            queue.appendleft(i)
                    submit_cal()
                    try_finish()
            while queue and n_an < window and (calibrated or plan is not None):  # frames wait for the planned set
                i = queue.popleft()
                if i in sent:
                    continue
                sent.add(i)
                futs[pool.submit(work, todo[i], calibrated)] = ('a' if calibrated else 'b', i)
                n_an += 1
            if calibrated and held:
                for i, row in held:
                    futs[pool.submit(rawgate.add_to_row, todo[i], row)] = ('r', i)
                held = []
            if not futs:
                if queue:
                    continue
                break
            done, _ = wait(list(futs), timeout=0.1, return_when=FIRST_COMPLETED)
            for f in done:
                kind, i = futs.pop(f)
                r = f.result()
                if kind == 'h':
                    heads[i] = r
                elif kind == 'r':
                    yield i, r
                elif kind == 'c':
                    meas[i] = r
                else:
                    n_an -= 1
                    if not calibrated and (need is None or i in need):
                        brow[i] = r
                        submit_cal()
                    if kind == 'b' and r.get('af_mode') == 'single' and 'error' not in r:
                        held.append((i, r))  # analysed before the calibration was done: the RAW step follows
                    else:
                        yield i, r
            try_finish()
    finally:
        for f in futs:
            f.cancel()


def warm():
    """pool task of the viewer's warm start: import in this worker what the first pass uses on its first frame
    (the initializer loads only libsharp), so that the first folder opened does not pay for the imports"""
    from field import (
        blurmeter,
        cppmodel,
        cr3,
        cr3compat,
        fastframe,
        fastmeta,
        precap,
        rawcrop,
        rawfeat,
        rawfeat_cpp,
        rawgate,
    )  # noqa: F401

    return os.getpid()


def rescore_merged(fr):
    """the merged model's P(sharp) of the cpp rows (field/rawgate.py score_frames, after B.analyse: it needs the
    burst focus score es) and the levels from it: fa_p / fa_level of every cpp single-box row again through
    cppmodel.classify_row (the merged level, the subject stage as a veto), then B.verdicts (level). Rows of the
    rows of the removed python / numpy backends (old caches, until they are re-analysed) keep their fa4 level; mg_why
    says why they have no merged p."""
    from field import cppmodel, rawgate

    rawgate.score_frames(fr)
    if 'box_backend' in fr:
        cpp = ((fr['box_backend'] == 'cpp') & (fr['af_mode'] == 'single')).to_numpy()
        if cpp.any():
            idx = fr.index[cpp]
            pb = [cppmodel.classify_row(r) for r in fr.loc[idx].to_dict('records')]
            fr.loc[idx, 'fa_p'] = [p for p, _ in pb]
            fr.loc[idx, 'fa_level'] = [b for _, b in pb]
    B.verdicts(fr)
    return fr


def init_no_sigint(init, *args):
    """pool initializer for the viewer's pools: ignore SIGINT, then run init(*args). Ctrl-C in a terminal
    reaches the whole process group; the viewer shuts its pools down itself, so a worker that got the signal
    would only print a KeyboardInterrupt traceback"""
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    init(*args)


def end_processes(procs, grace=0.5):
    """end the worker processes procs (multiprocessing.Process objects) of a pool that was shut down: SIGTERM, wait
    up to grace seconds in total, SIGKILL for any that is left. Never raises. A worker in a long frame would
    otherwise hold the exit until the frame is done"""
    for p in procs:
        try:
            p.terminate()
        except Exception:
            pass
    end = time.time() + grace
    for p in procs:
        try:
            p.join(max(0.0, end - time.time()))
            if p.is_alive():
                p.kill()
                p.join(1)
        except Exception:
            pass


def _init_box(tiles, backend=None):
    """pool initializer of the viewer's first pass: the box backend's analyse (AF box only; the subject of a
    burst is measured later, on request, by the viewer's burst tracker)"""
    _init(tiles, backend)


DETECTOR = ('on', 'off')


def detector_setting(cli=None):
    """-> (on, reason): the subject detector stage is wanted. --detector wins, else MAGPIE_DETECTOR (on/off),
    else on; MAGPIE_SUBJECT=0 (the older switch) also turns it off. 'on' only means the stage is tried: without
    onnxruntime / ncnn or the model it stays off on its own."""
    v = (cli or os.environ.get('MAGPIE_DETECTOR') or '').strip().lower()
    if v and v not in DETECTOR + ('1', '0'):
        raise ValueError(f'unknown detector setting {v!r} (on or off)')
    if v in ('off', '0'):
        return False, '--detector off' if cli else 'MAGPIE_DETECTOR=off'
    if os.environ.get('MAGPIE_SUBJECT') == '0':
        return False, 'MAGPIE_SUBJECT=0'
    return True, '--detector on' if cli else 'default' if not v else 'MAGPIE_DETECTOR=on'


DET_MODES = ('exact', 'fast')  # subject.DET_MODES
FAST_CPU_MODEL = 'yolo11m-seg_int8_mmx.onnx'  # subject.FAST_CPU_MODEL: fast mode without an ncnn GPU, INT8 on the CPU


def det_open(mode):
    """open the process's detector session for mode ('exact': fp32; 'fast': ncnn fp16 on the GPU, or the INT8
    model on onnxruntime when there is no ncnn GPU) -> subject.session() or None. Sets MAGPIE_DET_MODE, which
    field/subject.py and field/det_backend.py read (also in worker and server processes started afterwards, which
    inherit the environment), and drops a session of another mode. Explicit MAGPIE_NCNN_FP16 / MAGPIE_SUBJECT_MODEL
    settings win."""
    from field import det_backend, subject

    if mode not in DET_MODES:
        raise ValueError(f'unknown detector mode {mode!r} (one of {", ".join(DET_MODES)})')
    if os.environ.get('MAGPIE_DET_MODE') != mode:
        os.environ['MAGPIE_DET_MODE'] = mode
        det_backend.stop_serving()  # a shared session of the old mode
        subject._sess = subject._sess1 = None
        subject._failed = False
        subject._info.clear()
    return subject.session()


def main():
    warnings.filterwarnings('ignore', category=RuntimeWarning)
    if signal.getsignal(signal.SIGINT) == signal.SIG_IGN:  # started from a background job: Ctrl-C must still work
        signal.signal(signal.SIGINT, signal.default_int_handler)
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('inputs', nargs='+')
    ap.add_argument('--out', required=True, help='output folder, e.g. field/<set>')
    ap.add_argument('-j', type=int, default=cpus.usable())
    ap.add_argument('--jpg', action='store_true', help='read JPGs even where there are CR3s (RAW+JPEG)')
    ap.add_argument('--gap', type=float, default=B.GAP, help='burst gap in s (default %(default)s)')
    ap.add_argument(
        '--fd-lag-cr3',
        type=float,
        default=B.FD_LAG['cr3'],
        help='stills by which the lens focus distance tag lags the image in CR3s (default %(default)s)',
    )
    ap.add_argument(
        '--fd-lag-jpg', type=float, default=B.FD_LAG['jpg'], help='same for in-camera JPGs (default %(default)s)'
    )
    ap.add_argument('--no-sheets', action='store_true')
    ap.add_argument('--no-plots', action='store_true')
    ap.add_argument(
        '--box-backend',
        help='box features: auto or cpp (the C++ sharpness library, required); python and numpy were removed '
        'and mean cpp with a warning; env MAGPIE_BOX_BACKEND',
    )
    a = ap.parse_args()
    for p in a.inputs:
        if mounts.camera_mount(p):
            sys.exit(f'error: {p}: {mounts.CAMERA_MOUNT_MSG}')
    box = boxbackend.require(a.box_backend)
    fastmeta.require()  # exits when crxfast (the CR3 metadata reader and decoder) is missing
    print(boxbackend.describe(box), file=sys.stderr)
    B.FD_LAG.update(cr3=a.fd_lag_cr3, jpg=a.fd_lag_jpg)
    paths = find(a.inputs, a.jpg)
    if not paths:
        sys.exit('no CR3 or JPG files')
    os.makedirs(a.out, exist_ok=True)
    tiles = os.path.join(a.out, 'tiles')
    os.makedirs(tiles, exist_ok=True)
    cache_path = os.path.join(a.out, 'cache.json')
    try:
        cache = json.load(open(cache_path))
    except (OSError, ValueError):
        cache = {}
    sig = lambda p: f'{CACHE_V}:{os.path.abspath(p)}:{os.path.getsize(p)}:{int(os.path.getmtime(p))}'
    from field import cachematch

    idx = cachematch.Index()  # a moved or remounted folder is matched by name, size and time
    for k, r in cache.items():
        idx.add(k, cachematch.upgrade_row(r))
    moved = 0
    for p in paths:
        s = sig(p)
        if s not in cache:
            r = idx.adopt(s)
            if r is not None:
                cache[s] = r
                moved += 1
    if moved:
        print(f'{moved} cached rows reused from another folder (same name, size and time)', file=sys.stderr)
    # rows cached before the R5 Mark II tags existed: add the tags from the metadata head (no re-analysis)
    t_bf, nbf = time.time(), 0
    for p in paths:
        r = cache.get(sig(p))
        if r is not None and fastmeta.lacks_extra(r) and p.lower().endswith('.cr3'):
            x = fastmeta.extra_values(p)
            if x is not None:
                r.update(x)
                nbf += 1
    if nbf:
        print(
            f'{nbf} cached rows got the R5 Mark II tags ({(time.time() - t_bf) * 1e3 / nbf:.1f} ms per frame)',
            file=sys.stderr,
        )
    todo = [p for p in paths if sig(p) not in cache]
    stale = [p for p in paths if sig(p) in cache and not boxbackend.compatible(cache[sig(p)])]
    todo += stale
    t0 = time.time()
    from field import rawgate

    # the noise gate's calibration file (Noise Anchor), inherited by the pool workers; the environment variable,
    # when set, names another file or turns the calibration off
    os.environ.setdefault(rawgate.CAL_ENV, os.path.join(a.out, 'gate_calib.json'))
    if todo:
        print(
            f'processing {len(todo) - len(stale)} new files and {len(stale)} rows of a removed box backend or an older library model again '
            f'({len(paths) - len(todo)} cached) with -j {a.j}',
            file=sys.stderr,
        )
        pool = ProcessPoolExecutor(a.j, initializer=_init, initargs=(tiles, box['name']))
        try:

            def on_cal(cal, err):
                if err is not None:  # the anchor threshold gates the frames
                    print(f'noise gate calibration failed: {type(err).__name__}: {err}', file=sys.stderr)
                if cal is not None:
                    print(
                        f"noise gate calibration: {cal['headers']} headers, {cal['measured']} frames measured, "
                        f"{cal['ms'] / 1e3:.1f} s",
                        file=sys.stderr,
                    )
                for line in rawgate.describe_calibration(cal):
                    print(f'  {line}', file=sys.stderr)

            got = [None] * len(todo)
            for n_done, (k, r) in enumerate(first_pass(pool, _work, todo, a.inputs[0], a.j, on_cal=on_cal), 1):
                got[k] = r
                if n_done % 500 == 0:
                    print(f'  {n_done}/{len(todo)}  {n_done / (time.time() - t0):.1f} files/s', file=sys.stderr)
            for p, r in zip(todo, got):
                cache[sig(p)] = r
            pool.shutdown()
        except BaseException:  # Ctrl-C or an error: drop the queued frames and end the workers at once
            procs = list((getattr(pool, '_processes', None) or {}).values())
            pool.shutdown(wait=False, cancel_futures=True)
            end_processes(procs)
            raise
        print(
            f'decoded {len(todo)} files in {time.time() - t0:.1f} s ({len(todo) / (time.time() - t0):.1f} files/s)',
            file=sys.stderr,
        )
    if todo or moved or nbf:
        tmp = cache_path + '.tmp'
        json.dump(cache, open(tmp, 'w'))
        os.replace(tmp, cache_path)
    rows = [cache[sig(p)] for p in paths]
    bad = [r for r in rows if 'error' in r]
    for r in bad[:10]:
        print(f"error: {r['dir']}/{r['file']}: {r['error']}", file=sys.stderr)
    df = pd.DataFrame([r for r in rows if 'error' not in r])
    if not len(df):
        sys.exit('nothing decoded')
    for c, v in NOBOX_COLS.items():  # a folder where no frame has an AF box (manual focus, bodies
        if c not in df.columns:  # that record no AF area) lacks the box feature columns
            df[c] = v
    fr = B.analyse(df, a.gap)
    rescore_merged(fr)
    bu = B.summarise(fr)
    cols = [c for c in fr.columns if c not in DROP]
    fr[cols].to_csv(os.path.join(a.out, 'frames.csv'), index=False)
    bu.to_csv(os.path.join(a.out, 'bursts.csv'), index=False)
    s = report.summary_text(fr, bu)
    open(os.path.join(a.out, 'summary.txt'), 'w').write(s + '\n')
    print(s)
    if not a.no_plots:
        report.overview_plot(fr, os.path.join(a.out, 'overview.png'))
        os.makedirs(os.path.join(a.out, 'timelines'), exist_ok=True)
        for bid, g in fr.groupby('burst'):
            if len(g) >= 3:
                report.burst_plot(g, os.path.join(a.out, 'timelines', f'burst_{bid:04d}.png'))
    if not a.no_sheets:
        os.makedirs(os.path.join(a.out, 'sheets'), exist_ok=True)
        for bid, g in fr.groupby('burst'):
            if len(g) >= 3:
                report.contact_sheet(g, tiles, os.path.join(a.out, 'sheets', f'burst_{bid:04d}.jpg'))
        if fr.groupby('burst').size().median() < 3:  # selected frames rather than whole bursts
            report.folder_sheets(fr, tiles, os.path.join(a.out, 'sheets'))
    print(f'total {time.time() - t0:.1f} s', file=sys.stderr)


if __name__ == '__main__':
    main()
