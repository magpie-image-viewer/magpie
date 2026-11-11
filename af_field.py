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

import argparse, json, multiprocessing, os, signal, stat, sys, time, warnings, zlib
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
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:  # a bad MAGPIE_LEVEL / MAGPIE_LEVEL_PARTS is a configuration error: one clean line, exit 1, no traceback
    from field import levelv3  # noqa: E402,F401
except ValueError as _e:
    sys.exit(1 if print(_e, file=sys.stderr) is None else 1)
from field import begate, bordertaper, boxbackend, burst as B, cpus, fastmeta, rawcrop, report  # noqa: E402
from field import paths as mounts  # noqa: E402  (camera mount check)

CACHE_V = (
    'c32' + rawcrop.shrink_tag() + begate.tag() + bordertaper.tag()
)  # c32: GATE_V g27, the level moments of the Empty Target reading (raw_td holds 11 numbers; tdm, tdf and the target state read the noise variance where the level is); c31: GATE_V g26, the Noise Range Floor of the two-pass Box Edges (rb_es_q75_2p moves on dark or noisy boxes); c30: GATE_V g25, the JPEG path is retired (owner, 2026-10-27): every CR3 frame measures its RAW Box (no noise route, no raw_route column, MAGPIE_RAW_ROUTE is gone) and the JPEG box is measured only for a frame with no RAW Box (lib_* NaN with lib_skip 1 otherwise; the fa_* box columns are the RAW Box's); c29: the Blur Meter skips an exposure faster than 1/1000 s (blurmeter.fast_cols: blur_px NaN, blur_tiles 0, blur_cap set); c28: GATE_V g24, the noise route (a low-noise frame skips the RAW Box: rb_rc -100, rb_* NaN; column raw_route); '+noroute' marks MAGPIE_RAW_ROUTE=0; c27: GATE_V g23, rows store the two-pass Box Edges (lib_es_q75_2p, rb_es_q75_2p); c26: GATE_V g22, the JPEG box needs a tone range (rows store lib_jp_p1, lib_jp_med, lib_jp_p99); c25: GATE_V g21, Box Shrink k back to 1 at every ISO (rb_* of high-ISO rows move); c24: fast rows carry no fabricated blur_px, blur_lvl, blur_dir or blur_tiles (the anisotropy fallback is gone; GATE_V and the score rows are unchanged); c23: blurmeter straight-line rejection (structure tensor coherence, noise floor fallback, quadratic slope check); c22: GATE_V g21 (dynamic Wiener attenuation at high noise, relaxed contam tolerance for RAW Edge Width); c21: GATE_V g20, + columns raw_cx and raw_cut (Spectral Cutoff, field/cutofflib.py); c20: GATE_V g19, the Subject ROI (masked x_E, Empty Target and Detail SNR windows; rows of the Subject target carry roi_kind, roi_src, roi_mask); a RAW Box shrink strength other than the shipped one is part of every cache key (rawcrop.shrink_tag, MAGPIE_RAW_BOX_SHRINK); c17: GATE_V g17 (sn_ref own-slope last resort); c16: GATE_V g16, + columns raw_full and rb_sn_ref (the reference-exposure noise sn_ref the Fusion Score's Ln reads, MODEL_V merged12n); c15: GATE_V g15, no clustered AF zone mode (af_mode is 'single', 'multi' or 'none' again: a multi-point frame is measured on the union of its in-focus points but has no score without a selection); c14: GATE_V g14, no body-constant noise fallbacks (a frame with no noise line is measured from its own file or has no RAW reading), raw_step 4 is STEP_NONE again; c13: GATE_V g13, clustered AF zones (mbox); c12: RAW Edge Width is read only when the own noise slope passes own_ok, raw_ew_* of a frame that fails it are NaN (GATE_V g11); c11: the Frame Noise pool is keyed on the third-stop f-number and the compression, raw_a_used of a frame without a usable own a moves (GATE_V g10); c10: the RAW Box grey is the RAW Box shrink (rb_* values move; GATE_V g9, MODEL_V merged11); c9: RAW-only scoring, + the RAW Box columns rb_* (C++ library features of the RAW grey image, tone_m, rb_noise_sigma; GATE_V g8, no Noise Gate); c8: + the RAW Edge Width reading (columns raw_ew_*, field/rawedge.py), read in the analysis pass with the frame's own noise slope; c7: the RAW features are the ungated v1 sums again (Edge Gated Cross left the rating pass), rows from 768284c to here held gated sums (GATE_V g7); c6: the library applies no grain cap (no camera table), the grain energies are the frame's own flat-block estimates, + fa_p, fa_tile75 and es_n50 of capped frames move (sharplib grain-folder); c5: the Noise Anchor transfers at equal RAW noise (GATE_V g6), a setting's threshold can move; c4: the Frame Noise gates are measured (texture reading contam >= 0.97), not ISO numbers, + column raw_contam; c3: the RAW features use the frame's own noise slope (Frame Noise), + columns raw_a*, raw_sums; c2: Diffraction Correction in the stored fa_p, fa_level and lum_r2post, + columns diff*
# (field/diffraction.py). c19: a degenerate AF point (zero size or centre off the image, meta.box_ok) is no AF box, the frame has af_mode 'none'; c18: Empty Target (field/emptytarget.py): rows store raw_td, the target's shared green-pair structure. Frame-row cache version: bump (c2, c3, ...) when a row's contents change. The 'c' series replaced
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


TASK_TIMEOUT = 90.0  # seconds one frame may take in a pool worker before it is ended (MAGPIE_TASK_TIMEOUT overrides)
MAX_BREAKS = 6  # pool restarts in a row without a frame finishing between them, before the pass gives up


def task_timeout():
    """seconds a pool task may run: MAGPIE_TASK_TIMEOUT when it is a positive number, else TASK_TIMEOUT"""
    try:
        v = float(os.environ.get('MAGPIE_TASK_TIMEOUT', ''))
    except ValueError:
        return TASK_TIMEOUT
    return v if v > 0 else TASK_TIMEOUT


def error_row(p, msg, **extra):
    """the row of a frame that could not be read: file, dir, path and the error text; extra adds keys"""
    return dict(
        file=os.path.basename(p),
        dir=os.path.basename(os.path.dirname(os.path.abspath(p))),
        path=os.path.abspath(p),
        error=msg,
        **extra,
    )


def plain_error(e, p=None):
    """the error text of exception e for a frame row: the read failures of the operating system in words (a
    permission, a vanished file), anything else as type and message (p: the frame path, taken out of the message)"""
    if isinstance(e, PermissionError):
        return 'unreadable file: permission denied'
    if isinstance(e, FileNotFoundError):
        return 'unreadable file: it vanished or is a broken link'
    if isinstance(e, OSError):
        return f'unreadable file: {e.strerror or e}'
    msg = str(e)
    if p:  # the parsers name the file in their messages: the row already has the file name
        msg = msg.replace(os.path.abspath(p) + ': ', '')
    if msg in ('', 'No error'):  # libjpeg-turbo reports a failed decode without a message
        msg = 'the JPEG data is damaged'
    return f'{type(e).__name__}: {msg}'


def _test_hooks(p):
    """MAGPIE_TEST_CRASH_ON=<file name> ends this worker with SIGSEGV on that file (a native decoder crash) and
    MAGPIE_TEST_HANG_ON=<file name> sleeps forever on it (a read that never returns): the regression hooks of
    tools/check_bad_files.py. Unset: nothing happens"""
    name = os.path.basename(p)
    if name and name == os.environ.get('MAGPIE_TEST_CRASH_ON'):
        os.kill(os.getpid(), signal.SIGSEGV)
        time.sleep(60)
    if name and name == os.environ.get('MAGPIE_TEST_HANG_ON'):
        time.sleep(1e6)


def _work(p, raw=True, blur=True):
    try:
        if os.path.islink(p) and not os.path.exists(p):
            return error_row(p, 'unreadable file: broken link, the file it points to is missing')
        if not stat.S_ISREG(os.stat(p).st_mode):  # a pipe or device would block in open() for ever
            return error_row(p, 'unreadable file: not a regular file (a folder, pipe or device)')
        _test_hooks(p)
        return boxbackend.analyse(p, _TILES, _BACKEND, raw, blur)
    except Exception as e:  # keep going; the row records the error
        return error_row(p, plain_error(e, p))


class Tracker:
    """what each worker of one process pool is doing, in shared memory: per worker a slot with its pid, the start
    time (time.monotonic) and a key of the path of the frame it is on (0: idle). The main process reads it to find
    the frame that a hung or dead worker held (first_pass); each worker writes only its own slot"""

    def __init__(self, n):
        self.n = n
        self.pid = multiprocessing.Array('q', n, lock=False)
        self.t0 = multiprocessing.Array('d', n, lock=False)
        self.key = multiprocessing.Array('q', n, lock=False)
        self.next = multiprocessing.Value('i', 0)

    @staticmethod
    def key_of(p):
        return zlib.crc32(os.fsencode(os.path.abspath(p))) | (1 << 32)

    def busy(self):
        """-> list of (key, seconds on it, pid) of the workers on a frame now"""
        now = time.monotonic()
        return [(self.key[i], now - self.t0[i], self.pid[i]) for i in range(self.n) if self.key[i]]


_TRACK = None  # this worker's Tracker and slot (set by init_tracked)
_SLOT = 0


def init_tracked(tracker, init, *args):
    """pool initializer of a tracked pool (the viewer's box pool): claim a slot of tracker, then init_no_sigint(init, *args)"""
    global _TRACK, _SLOT
    _TRACK = tracker
    with tracker.next.get_lock():
        _SLOT = tracker.next.value % tracker.n
        tracker.next.value += 1
    init_no_sigint(init, *args)


def tracked_work(work, p, raw=True, blur=True):
    """pool task: work(p, raw, blur), with this worker's slot set to the frame while it runs, so that the main process
    knows which frame a worker that hangs or dies was on"""
    t = _TRACK
    if t is None:
        return work(p, raw, blur)
    t.pid[_SLOT], t.t0[_SLOT], t.key[_SLOT] = os.getpid(), time.monotonic(), Tracker.key_of(p)
    try:
        return work(p, raw, blur)
    finally:
        t.key[_SLOT] = 0


def timed_work(work, p, raw=True, blur=True):
    """pool task: tracked_work(work, p, raw, blur) -> (row, CPU seconds of this worker on it). The viewer's Auto
    worker count reads the CPU time (field/workload.AutoCap); it never goes into the row"""
    c0 = time.process_time()
    r = tracked_work(work, p, raw, blur)
    return r, time.process_time() - c0


def _stop_pid(pid):
    """end a hung worker (SIGKILL where it exists, else the platform's terminate); never raises"""
    try:
        os.kill(int(pid), getattr(signal, 'SIGKILL', signal.SIGTERM))
    except (OSError, ValueError):
        pass


def first_pass(pool, work, todo, folder, jobs, cancelled=None, blur=True, renew=None, on_cpu=None):
    """generator over the first pass of the files todo: yields (index into todo, finished row) in the order the
    rows are done. work(path, raw) is the pool worker (_work, or cr3compat.work); pool the process pool; jobs its
    worker count. Every frame runs its analysis and its RAW step as one task (work(path, True)): the RAW scoring
    needs no folder calibration, so the Noise Anchor pass that used to precede or overlap this one is gone. Only
    about jobs + 2 analyses are queued at a time (folder is kept for the callers). cancelled() true stops the pass (the queued tasks are dropped; CancelledError is
    raised). blur False leaves the Blur Meter out of every row (the viewer's Motion switch).
    One bad file never stops the pass. When the pool has a tracker (pool.magpie_tracker, set by the viewer), a frame
    that has run longer than task_timeout() gets its worker ended and becomes an error row ('timed out reading the
    file'); a worker that dies (a crash in a native decoder) breaks the whole pool, so renew(old pool) -> new pool
    is called, the frame the dead worker was on becomes an error row ('the decoder crashed on this file'), and
    the other frames run again. When several frames were in workers at the break, each of them is run alone
    first, so that only the one that crashes alone is blamed. Without renew a broken pool raises as before.
    jobs may be a callable read before every submit (the viewer's runtime worker count): the cap of frames in
    flight. A cap below the pool's live workers (pool.slots, else jobs) holds exactly cap frames in flight, so only
    cap workers run; at the pool's workers it is cap + 2 as before; 0 pauses (no new frame starts, the ones in flight finish). The cap
    changes only which frames run at once, never a row. on_cpu(seconds) gets each frame's worker CPU time
    (timed_work), which never enters the row."""
    from collections import deque
    from concurrent.futures import BrokenExecutor, CancelledError, FIRST_COMPLETED, wait

    queue = deque(range(len(todo)))

    def window():
        if not callable(jobs):
            return max(2, jobs) + 2
        cap = max(0, int(jobs()))
        return max(2, cap) + 2 if cap >= getattr(pool, 'slots', cap) else cap

    task = tracked_work if on_cpu is None else timed_work

    def result(f):
        r = f.result()
        if on_cpu is None:
            return r
        r, cpu = r
        try:
            on_cpu(cpu)
        except Exception:
            pass
        return r

    solo = deque()  # frames to run alone (after a break with several suspects)
    futs = {}  # future -> index
    timed_out = set()  # path keys whose worker was ended for taking too long
    breaks = 0
    limit = task_timeout()
    try:
        while True:
            if cancelled is not None and cancelled():
                raise CancelledError
            broken = False
            src = solo if solo else queue
            w = window()
            while src and len(futs) < (min(1, w) if solo else w):
                i = src.popleft()
                try:
                    futs[pool.submit(task, work, todo[i], True, blur)] = i
                except BrokenExecutor:
                    src.appendleft(i)
                    broken = True
                    break
            if not futs and not broken and not solo and not queue:
                break
            if not futs and not broken:
                time.sleep(0.1)  # paused (cap 0): nothing in flight
                continue
            if futs and not broken:
                done, _ = wait(list(futs), timeout=0.1, return_when=FIRST_COMPLETED)
                for f in done:
                    try:
                        r = result(f)
                    except BrokenExecutor:
                        broken = True
                        continue
                    yield futs.pop(f), r
                    breaks = 0
            tr = getattr(pool, 'magpie_tracker', None)
            if not broken:
                if tr is not None:
                    for key, age, pid in tr.busy():
                        if age > limit and key not in timed_out:
                            timed_out.add(key)
                            _stop_pid(pid)  # the pool breaks; the next round blames this frame
                continue
            breaks += 1
            if renew is None or breaks > MAX_BREAKS:
                raise BrokenExecutor('the worker pool broke' + ('' if renew is None else f' {breaks} times in a row'))
            busy = {k for k, _, _ in tr.busy()} if tr is not None else set()
            pending = []
            for f, i in list(futs.items()):
                if f.done() and not f.cancelled() and f.exception() is None:
                    yield i, result(f)  # finished before the break
                else:
                    pending.append(i)
            futs.clear()
            pool = renew(pool)
            for i in [i for i in pending if Tracker.key_of(todo[i]) in timed_out]:
                print(
                    f'{todo[i]}: no result in {round(limit)} s, worker ended, frame becomes an error row',
                    file=sys.stderr,
                )
                yield (
                    i,
                    error_row(
                        todo[i],
                        'timed out reading the file (no result in %d s)' % round(limit),
                        retry=True,
                        note='Unreadable file: it took too long to read (stalled storage or a damaged file)',
                    ),
                )
                pending.remove(i)
            suspects = [i for i in pending if Tracker.key_of(todo[i]) in busy]
            if len(suspects) == 1 or (len(pending) == 1 and not suspects):
                i = suspects[0] if suspects else pending[0]
                print(f'{todo[i]}: the worker died on this frame (decoder crash), pool restarted', file=sys.stderr)
                yield (
                    i,
                    error_row(
                        todo[i],
                        'the decoder crashed on this file',
                        note='Damaged file: the decoder crashed on it, so it is not scored',
                    ),
                )
                pending.remove(i)
            else:
                for i in suspects:
                    pending.remove(i)
                    solo.append(i)
            for i in reversed(pending):
                queue.appendleft(i)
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


def rescore_merged(fr, rgd=None):
    """the merged model's P(sharp) of the cpp rows (field/rawgate.py score_frames, after B.analyse: it needs the
    burst focus score es) and the levels from it: fa_p / fa_level of every cpp single-box row again through
    cppmodel.classify_row (the merged level, the subject stage as a veto), then B.verdicts (level). Rows of the
    rows of the removed python / numpy backends (old caches, until they are re-analysed) keep their fa4 level; mg_why
    says why they have no merged p. rgd: dict regdetail.key_of(path) -> Burst Registration entry, or None."""
    from field import cppmodel, rawgate, regdetail

    rawgate.score_frames(fr)
    regdetail.apply(fr, rgd)  # Burst Registration's term (field/regdetail.py), complete bursts only; rgd None: none
    if 'box_backend' in fr:
        cpp = ((fr['box_backend'] == 'cpp') & (fr['af_mode'] == 'single')).to_numpy() & ~B.unrated(
            fr
        )  # Empty Target frames stay unrated
        if cpp.any():
            idx = fr.index[cpp]
            pb = [cppmodel.classify_row(r) for r in fr.loc[idx].to_dict('records')]
            fr.loc[idx, 'fa_p'] = [p for p, _ in pb]
            fr.loc[idx, 'fa_level'] = [b for _, b in pb]
    nr = B.unrated(fr)
    fr.loc[nr, 'fa_p'], fr.loc[nr, 'fa_level'] = np.nan, 'nodata'  # no box-only score for a target with no detail
    B.verdicts(fr)
    return fr


def rgd_pass(fr, out, jobs):
    """Burst Registration (field/regdetail.py) of the bursts of the grouped table fr, after the first pass: scores fr once
    (rawgate.score_frames: the base mg_p that picks each burst's reference, and the noise line of every row), plans every
    burst that regdetail.json in the out folder does not hold complete, runs the frame tasks on a process pool of jobs
    workers, prunes and saves the cache, and prints the pass time and the registered share to stderr. Returns the reg
    dict that rescore_merged passes to regdetail.apply"""
    from field import rawgate, regdetail

    rawgate.score_frames(fr)
    sigs = [regdetail.file_sig(p) for p in fr['path']]
    cache = regdetail.Cache(os.path.join(out, regdetail.CACHE_FILE))
    cache.load()
    todo = regdetail.pass_jobs(fr, cache, sigs)
    t0 = time.time()
    if todo:
        n = sum(len(j['todo']) + (j['ref'] is None) for j in todo)
        print(f'registering {len(todo)} bursts ({n} tasks) with -j {jobs}', file=sys.stderr)
        pool = ProcessPoolExecutor(jobs, initializer=regdetail.worker_init)
        try:
            for n_done, j in enumerate(regdetail.run_pass(pool, todo, cache, jobs + 2), 1):
                if n_done % 100 == 0:
                    print(f'  {n_done}/{len(todo)} bursts', file=sys.stderr)
            pool.shutdown()
        except BaseException:  # Ctrl-C or an error: drop the queued tasks and end the workers at once
            procs = list((getattr(pool, '_processes', None) or {}).values())
            pool.shutdown(wait=False, cancel_futures=True)
            end_processes(procs)
            cache.save()  # the finished bursts are kept
            raise
        bad = [j for j in todo if j['plan'] and 'error' in j['plan']]
        for j in bad[:10]:
            print(f"error: burst {j['burst']}: {j['plan']['error']}", file=sys.stderr)
    cache.prune(set(sigs))
    cache.save()
    keys = {regdetail.key_of(p): s for p, s in zip(fr['path'], sigs)}
    reg = cache.registrations(keys)
    single = int((fr['af_mode'] == 'single').sum())
    ok = sum(1 for e in reg.values() if e['ok'])
    print(
        f'Burst Registration: {len(todo)} bursts in {time.time() - t0:.1f} s, {ok} of {single} single-box frames registered',
        file=sys.stderr,
    )
    return reg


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
    ap.add_argument(
        '--no-rgd',
        action='store_true',
        help='skip Burst Registration (the Registered Green Detail term of the Fusion Score; env MAGPIE_RGD=0 also does)',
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
    if todo:
        print(
            f'processing {len(todo) - len(stale)} new files and {len(stale)} rows of a removed box backend or an older library model again '
            f'({len(paths) - len(todo)} cached) with -j {a.j}',
            file=sys.stderr,
        )
        pool = ProcessPoolExecutor(a.j, initializer=_init, initargs=(tiles, box['name']))
        try:
            got = [None] * len(todo)
            for n_done, (k, r) in enumerate(first_pass(pool, _work, todo, a.inputs[0], a.j), 1):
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
    from field import regdetail

    if not a.no_rgd and not regdetail.enabled() and regdetail.why_off() != 'MAGPIE_RGD=0':
        print(f'Burst Registration is off: {regdetail.why_off()}', file=sys.stderr)
    rgd = None if a.no_rgd or not regdetail.enabled() else rgd_pass(fr, a.out, a.j)
    rescore_merged(fr, rgd)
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
