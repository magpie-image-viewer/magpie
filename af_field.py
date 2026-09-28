#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""AF behaviour in real-life Canon R5 II bursts (no screen, no ground truth).

usage: python3 af_field.py DIR_OR_FILE... --out field/<set> [-j N] [--jpg] [--gap 0.3]
                          [--fd-lag-cr3 K] [--fd-lag-jpg K] [--no-sheets] [--no-plots]
                          [--box-backend auto|cpp|python|numpy] [--detector on|off]

Input: CR3 raws (the full-size JPEG embedded in each is analysed) or in-camera
JPEGs; folders are searched recursively for CR3s (or JPGs with --jpg / when a
folder has no CR3). Raw files are only read.
Per-file results are cached in OUT/cache.json (key: path, size, mtime), so a
re-run only processes new files; burst grouping and verdicts are recomputed.
The box features come from the backend chosen with --box-backend (field/boxbackend.py; each row
records it in box_backend); cached rows of an incompatible backend are processed again.
The subject detector is optional (--detector off, or R52_SUBJECT=0): without it the focus
bands are box-only and work for any subject.

Per frame (OUT/frames.csv): capture time, burst id, ms since the burst's first
frame; Servo settings (case / TS / A-D / Case Auto), AF area, subject, eye,
WAT, drive, shutter, lens, focal length, aperture, shutter speed, ISO, camera
roll/pitch; AF box(es) in 8192 px image pixels, single / multi ('lost'), head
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
import argparse, glob, json, os, signal, sys, time, warnings
from concurrent.futures import ProcessPoolExecutor
# numpy's BLAS (OpenBLAS / MKL) starts one busy-waiting thread per core in every process. The only BLAS
# call on the per-frame path, the small mask product in field/subject.py, gains nothing from them, and in
# a process pool they oversubscribe the CPU (about 2 s of CPU per frame). One thread gives the same results.
for _v in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_v, '1')
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from field import boxbackend, burst as B, frame, report   # noqa: E402

CACHE_V = 'f10'    # f4: frame rows carry the focus_abs features (fa_*); f5: + outline blur fa_ob, fa_obn;
                   # f6: + subject context (subj_box, fa_s_*, fa_z_*; NaN without the detector);
                   # f7: + bird boundary edge fit fa_s_bf25, fa_s_bfn (fa4);
                   # f8: focus_abs.noise_sigma leaves clipped 16 px blocks out (fa_sn and everything scaled by it);
                   # f9: cpp rows carry the merged model's RAW features and noise-gate result (rawgate.RAW_COLS,
                   #     GATE_V g1); Subject-mode occluder rejection off by default
                   # f10: the noise-gate threshold calibrated per camera setting (Noise Anchor, GATE_V g2)
DROP = ('gdesc', 'bdesc', 'focus_pts', 'path', 'box_es_dirs')

# box feature columns that burst.analyse reads and a frame without an AF box does not have: added (empty) only
# when no frame of the folder has them (af_viewer.py applies the same set)
NOBOX_COLS = dict(mbox='', **{k: float('nan') for k in ('box_es25', 'box_es40', 'box_es60', 'ring_es25', 'ring_es40',
                                                        'ring_es60', 'box_mb', 'box_lapn', 'ring_lapn')})


def find(inputs, jpg=False):
    out = []
    for p in inputs:
        if not os.path.isdir(p):
            out.append(p)
            continue
        for root, dirs, files in os.walk(p):
            dirs.sort()
            cr3 = [] if jpg else [f for f in files if f.upper().endswith('.CR3')]
            use = cr3 or [f for f in files if f.lower().endswith(('.jpg', '.jpeg'))]
            out += [os.path.join(root, f) for f in sorted(use)]
    return out


_TILES = None
_BACKEND = 'numpy'      # box backend of this worker process (resolved once in the main process)


def _init(tiles, backend=None):
    global _TILES, _BACKEND
    _TILES = tiles
    if backend:
        _BACKEND = backend
    boxbackend.worker_init(_BACKEND)        # cpp: load libsharp once per worker, not per frame
    # one onnxruntime thread per pool worker (the pool already fills the cores); R52_ORT_THREADS overrides
    os.environ.setdefault('R52_ORT_THREADS', '1')


def _work(p):
    try:
        return boxbackend.analyse(p, _TILES, _BACKEND)
    except Exception as e:  # keep going; the row records the error
        return dict(file=os.path.basename(p), dir=os.path.basename(os.path.dirname(os.path.abspath(p))),
                    path=os.path.abspath(p), error=f'{type(e).__name__}: {e}')


def rescore_merged(fr):
    """the merged model's P(sharp) of the cpp rows (field/rawgate.py score_frames, after B.analyse: it needs the
    burst focus score es) and the bands from it: fa_p / fa_band of every cpp single-box row again through
    cppmodel.classify_row (the merged band, the subject stage as a veto), then B.verdicts (band). Rows of the
    python / numpy backends keep their fa4 band; mg_why says why they have no merged p."""
    from field import cppmodel, rawgate
    rawgate.score_frames(fr)
    if 'box_backend' in fr:
        cpp = ((fr['box_backend'] == 'cpp') & (fr['af_mode'] == 'single')).to_numpy()
        if cpp.any():
            idx = fr.index[cpp]
            pb = [cppmodel.classify_row(r) for r in fr.loc[idx].to_dict('records')]
            fr.loc[idx, 'fa_p'] = [p for p, _ in pb]
            fr.loc[idx, 'fa_band'] = [b for _, b in pb]
    B.verdicts(fr)
    return fr


def init_no_sigint(init, *args):
    """pool initializer for the viewer's pools: ignore SIGINT, then run init(*args). Ctrl-C in a terminal
    reaches the whole process group; the viewer shuts its pools down itself, so a worker that got the signal
    would only print a KeyboardInterrupt traceback"""
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    init(*args)


def _init_box(tiles, backend=None):
    """pool initializer for a box-only pass: the box backend's analyse without the subject detector
    (fa_s_conf NaN = 'not run'); the detector features come later from a separate pass (subject_work)"""
    _init(tiles, backend)
    os.environ['R52_SUBJECT'] = '0'


# ---- subject detector pass (the viewer's background pass and subject_park1.py share this) ----

def det_box(s):
    """'x0,y0,x1,y1' -> [x0, y0, x1, y1] floats, or None when it is not one valid box"""
    try:
        b = [float(v) for v in str(s).split(',')]
    except ValueError:
        return None
    return b if len(b) == 4 and b[2] > b[0] and b[3] > b[1] else None


def det_geometry(df):
    """detector search geometry of the single-box frames of a burst.analyse frame table: dicts with
    path, dir, file, box, prev (the previous frame's box: same burst, next-lower index, <= 100 ms, single
    box; else None), frozen and iso (NaN when unknown)"""
    df = df.sort_values(['burst', 'i'])
    out = []
    prev = {}
    for r in df.itertuples():
        key = (r.dir, r.burst)
        p = prev.get(key)
        prev[key] = r
        if r.af_mode != 'single' or det_box(r.af_boxes) is None:
            continue
        pb = None
        if p is not None and p.i == r.i - 1 and np.isfinite(r.dt_ms) and r.dt_ms <= 100 and p.af_mode == 'single':
            pb = det_box(p.af_boxes)
        try:
            iso = float(getattr(r, 'iso', float('nan')))
        except (TypeError, ValueError):
            iso = float('nan')
        out.append(dict(path=r.path, dir=r.dir, file=r.file, box=det_box(r.af_boxes), prev=pb, frozen=bool(r.frozen),
                        iso=iso))
    return out


def subject_work(f, tag=False, sources=None):
    """subject features of one frame from det_geometry: dict with dir, file, s_model, error ('' when fine),
    subj_box and focus_abs.SUBJECT_KEYS ('' where missing); with tag, also 'backend' (the detector's
    providers, e.g. 'ncnn-vulkan-fp16+shared', and model file).
    sources (a subset of focus_abs.SOURCES): every requested source that can run here, through
    frame.subject_sources (per-source AF-box and Subject-mode features, packed masks, sources, src_v, ms);
    error 'no subject source' when none can run. None: the YOLO features only, as before.
    'parts' in sources: also the subject parts (field/parts.py pt_* columns, src_v['parts']); a parts-only
    job passes the frame's stored YOLO result as f['yolo_prior'] (frame.subject_sources)."""
    from field import cr3, focus_abs, subject, tjdec
    row = dict(dir=f['dir'], file=f['file'], s_model=subject.MODEL_V, error='')
    if tag:
        row['backend'] = ''
    try:
        if 'occ_reject' in f:           # the viewer's occluder-rejection setting (subject_cpu.REJECT)
            from field import subject_cpu
            subject_cpu.REJECT = bool(f['occ_reject'])
        if 'dfx_cue' in f:              # the viewer's Defocus Cue setting (subject_cpu.DEFOCUS_CUE)
            from field import subject_cpu
            subject_cpu.DEFOCUS_CUE = bool(f['dfx_cue'])
        head, jpg = cr3.read_cr3(f['path'])
        W, H, _ = tjdec.header(jpg)
        if sources is not None:
            d = frame.subject_sources(jpg, f['box'], f['prev'], W, H, f['frozen'], sources, f.get('iso', float('nan')),
                                      cam_mask=f.get('cam_mask'), yolo_prior=f.get('yolo_prior'))
            if tag and 'yolo' in d['sources']:
                row['backend'] = '+'.join(subject._info.get('providers') or []) + ':' + str(subject._info.get('model', ''))
            if not d['sources'] and not d['src_v']:
                return dict(row, error='no subject source', **d)
            return dict(row, **d)
        d = frame.subject_features(jpg, f['box'], f['prev'], W, H, f['frozen'])
        if tag:
            row['backend'] = '+'.join(subject._info.get('providers') or []) + ':' + str(subject._info.get('model', ''))
        if not d:
            return dict(row, error='no detector')
        return dict(row, **{k: d.get(k, '') for k in ['subj_box'] + list(focus_abs.SUBJECT_KEYS)})
    except Exception as e:
        return dict(row, error=type(e).__name__)


DETECTOR = ('on', 'off')


def box_only(r):
    """copy of frame row r without subject features, its focus band recomputed from the box features alone
    (--detector off on rows that were analysed with the detector)"""
    from field import focus_abs
    r = dict(r)
    had = any(k in r for k in focus_abs.SUBJECT_KEYS)
    for k in focus_abs.SUBJECT_KEYS:
        if k in r:
            r[k] = float('nan')
    if 'subj_box' in r:
        r['subj_box'] = ''
    if had and r.get('af_mode') == 'single' and boxbackend.row_backend(r) == 'cpp':
        r['fa_p'], r['fa_band'] = boxbackend.rescore_row(r)        # the contrast band (field/cppmodel.py)
    elif had and r.get('af_mode') == 'single' and r.get('fa_hf') is not None:
        f = lambda k, d=float('nan'): d if r.get(k) is None or r.get(k) == '' else float(r[k])
        obn = f('fa_obn', 0)
        r['fa_p'], r['fa_band'] = focus_abs.classify(f('fa_tile75'), f('fa_tiles', 0), f('fa_hf'), f('iso'),
                                                     f('fa_ob'), 0 if obn != obn else obn)
    return r


def detector_setting(cli=None):
    """-> (on, reason): the subject detector stage is wanted. --detector wins, else R52_DETECTOR (on/off),
    else on; R52_SUBJECT=0 (the older switch) also turns it off. 'on' only means the stage is tried: without
    onnxruntime / ncnn or the model it stays off on its own."""
    v = (cli or os.environ.get('R52_DETECTOR') or '').strip().lower()
    if v and v not in DETECTOR + ('1', '0'):
        raise ValueError(f'unknown detector setting {v!r} (on or off)')
    if v in ('off', '0'):
        return False, '--detector off' if cli else 'R52_DETECTOR=off'
    if os.environ.get('R52_SUBJECT') == '0':
        return False, 'R52_SUBJECT=0'
    return True, '--detector on' if cli else 'default' if not v else 'R52_DETECTOR=on'


DET_MODES = ('exact', 'fast')
FAST_CPU_MODEL = 'yolo11m-seg_int8_mmx.onnx'    # fast mode without an ncnn GPU: the INT8 QDQ model on the CPU


def det_open(mode):
    """open the process's detector session for mode ('exact': fp32, the backfill's results; 'fast': ncnn fp16
    on the GPU, or the INT8 model on onnxruntime when there is no ncnn GPU) -> subject.session() or None.
    Call it in the main process before any worker pool, so that serve_in_thread can share an ncnn session
    and the workers inherit the environment. Explicit R52_NCNN_FP16 / R52_SUBJECT_MODEL settings win."""
    from field import subject
    if mode == 'fast':
        os.environ.setdefault('R52_NCNN_FP16', '1')
    sess = subject.session()
    if mode == 'fast' and sess is not None and not str(subject._info.get('providers', [''])[0]).startswith('ncnn') \
            and not os.environ.get('R52_SUBJECT_MODEL'):
        d = os.environ.get('R52_MODELS') or str(subject.DEFAULT_MODEL_DIR)
        if os.path.isfile(os.path.join(d, FAST_CPU_MODEL)):
            os.environ['R52_SUBJECT_MODEL'] = FAST_CPU_MODEL
            subject._sess = subject._sess1 = None
            subject._failed = False
            subject._info.clear()
            sess = subject.session()
    return sess


def main():
    warnings.filterwarnings('ignore', category=RuntimeWarning)
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('inputs', nargs='+')
    ap.add_argument('--out', required=True, help='output folder, e.g. field/<set>')
    ap.add_argument('-j', type=int, default=os.cpu_count())
    ap.add_argument('--jpg', action='store_true', help='read JPGs even where there are CR3s (RAW+JPEG)')
    ap.add_argument('--gap', type=float, default=B.GAP, help='burst gap in s (default %(default)s)')
    ap.add_argument('--fd-lag-cr3', type=float, default=B.FD_LAG['cr3'],
                    help='stills by which the lens focus distance tag lags the image in CR3s (default %(default)s)')
    ap.add_argument('--fd-lag-jpg', type=float, default=B.FD_LAG['jpg'], help='same for in-camera JPGs (default %(default)s)')
    ap.add_argument('--no-sheets', action='store_true')
    ap.add_argument('--no-plots', action='store_true')
    ap.add_argument('--box-backend', choices=boxbackend.BACKENDS,
                    help='box features: auto (default: cpp when libsharp loads, else python when the r52fb '
                         'library loads, else numpy), cpp (the C++ sharpness library and its contrast model), '
                         'python (fastframe + r52fb), numpy (frame.analyse, runs everywhere); env R52_BOX_BACKEND')
    ap.add_argument('--detector', choices=DETECTOR,
                    help='subject detector stage (default on when onnxruntime/ncnn and the model are there; off = '
                         'box-only bands for any subject); env R52_DETECTOR, R52_SUBJECT=0 also turns it off')
    a = ap.parse_args()
    try:
        box = boxbackend.resolve(boxbackend.requested(a.box_backend))
        det_on, det_why = detector_setting(a.detector)
    except ValueError as e:
        sys.exit(str(e))
    print(boxbackend.describe(box), file=sys.stderr)
    if not det_on:
        os.environ['R52_SUBJECT'] = '0'             # the worker processes inherit it
    print(f"subject detector: {'on, when available' if det_on else 'off'} ({det_why})", file=sys.stderr)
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
    todo = [p for p in paths if sig(p) not in cache]
    stale = [p for p in paths if sig(p) in cache and not boxbackend.compatible(cache[sig(p)], box['name'])]
    todo += stale
    t0 = time.time()
    from field import rawgate
    # the noise gate's calibration file (Noise Anchor), inherited by the pool workers; the environment variable,
    # when set, names another file or turns the calibration off
    os.environ.setdefault(rawgate.CAL_ENV, os.path.join(a.out, 'gate_calib.json'))
    if todo:
        print(f'processing {len(todo) - len(stale)} new files and {len(stale)} rows of another box backend again '
              f'({len(paths) - len(todo)} cached) with -j {a.j}', file=sys.stderr)
        with ProcessPoolExecutor(a.j, initializer=_init, initargs=(tiles, box['name'])) as pool:
            if box['name'] == 'cpp':                # the RAW step runs on cpp rows only
                cal = rawgate.calibrate(todo, lambda f, xs: pool.map(f, xs, chunksize=4), a.inputs[0])
                if cal is not None:
                    print(f"noise gate calibration: {cal['headers']} headers, {cal['measured']} frames measured, "
                          f"{cal['ms'] / 1e3:.1f} s", file=sys.stderr)
                for line in rawgate.describe_calibration(cal):
                    print(f'  {line}', file=sys.stderr)
            for k, (p, r) in enumerate(zip(todo, pool.map(_work, todo, chunksize=4))):
                cache[sig(p)] = r
                if (k + 1) % 500 == 0:
                    print(f'  {k + 1}/{len(todo)}  {(k + 1) / (time.time() - t0):.1f} files/s', file=sys.stderr)
        tmp = cache_path + '.tmp'
        json.dump(cache, open(tmp, 'w'))
        os.replace(tmp, cache_path)
        print(f'decoded {len(todo)} files in {time.time() - t0:.1f} s ({len(todo) / (time.time() - t0):.1f} files/s)',
              file=sys.stderr)
    rows = [cache[sig(p)] for p in paths]
    if not det_on:                                  # cached rows may carry detector results: box-only bands
        rows = [box_only(r) if 'error' not in r else r for r in rows]
    bad = [r for r in rows if 'error' in r]
    for r in bad[:10]:
        print(f"error: {r['dir']}/{r['file']}: {r['error']}", file=sys.stderr)
    df = pd.DataFrame([r for r in rows if 'error' not in r])
    if not len(df):
        sys.exit('nothing decoded')
    for c, v in NOBOX_COLS.items():                 # a folder where no frame has an AF box (manual focus, bodies
        if c not in df.columns:                     # that record no AF area) lacks the box feature columns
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
        if fr.groupby('burst').size().median() < 3:      # selected frames rather than whole bursts
            report.folder_sheets(fr, tiles, os.path.join(a.out, 'sheets'))
    print(f'total {time.time() - t0:.1f} s', file=sys.stderr)


if __name__ == '__main__':
    main()
