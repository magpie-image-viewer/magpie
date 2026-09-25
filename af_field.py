#!/usr/bin/env python3
"""AF behaviour in real-life Canon R5 II bursts (no screen, no ground truth).

usage: python3 af_field.py DIR_OR_FILE... --out field/<set> [-j N] [--jpg] [--gap 0.3]
                          [--fd-lag-cr3 K] [--fd-lag-jpg K] [--no-sheets] [--no-plots]

Input: CR3 raws (the full-size JPEG embedded in each is analysed) or in-camera
JPEGs; folders are searched recursively for CR3s (or JPGs with --jpg / when a
folder has no CR3). Raw files are only read.
Per-file results are cached in OUT/cache.json (key: path, size, mtime), so a
re-run only processes new files; burst grouping and verdicts are recomputed.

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
import argparse, glob, json, os, sys, time, warnings
from concurrent.futures import ProcessPoolExecutor
# numpy's BLAS (OpenBLAS / MKL) starts one busy-waiting thread per core in every process. The only BLAS
# call on the per-frame path, the small mask product in field/subject.py, gains nothing from them, and in
# a process pool they oversubscribe the CPU (about 2 s of CPU per frame). One thread gives the same results.
for _v in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_v, '1')
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from field import burst as B, frame, report   # noqa: E402

CACHE_V = 'f7'     # f4: frame rows carry the focus_abs features (fa_*); f5: + outline blur fa_ob, fa_obn;
                   # f6: + subject context (subj_box, fa_s_*, fa_z_*; NaN without the detector);
                   # f7: + bird boundary edge fit fa_s_bf25, fa_s_bfn (fa4)
DROP = ('gdesc', 'bdesc', 'focus_pts', 'path', 'box_es_dirs')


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


def _init(tiles):
    global _TILES
    _TILES = tiles
    # one onnxruntime thread per pool worker (the pool already fills the cores); R52_ORT_THREADS overrides
    os.environ.setdefault('R52_ORT_THREADS', '1')


def _work(p):
    try:
        return frame.analyse(p, _TILES)
    except Exception as e:  # keep going; the row records the error
        return dict(file=os.path.basename(p), dir=os.path.basename(os.path.dirname(os.path.abspath(p))),
                    path=os.path.abspath(p), error=f'{type(e).__name__}: {e}')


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
    a = ap.parse_args()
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
    t0 = time.time()
    if todo:
        print(f'processing {len(todo)} new files ({len(paths) - len(todo)} cached) with -j {a.j}', file=sys.stderr)
        with ProcessPoolExecutor(a.j, initializer=_init, initargs=(tiles,)) as pool:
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
    bad = [r for r in rows if 'error' in r]
    for r in bad[:10]:
        print(f"error: {r['dir']}/{r['file']}: {r['error']}", file=sys.stderr)
    df = pd.DataFrame([r for r in rows if 'error' not in r])
    if not len(df):
        sys.exit('nothing decoded')
    fr = B.analyse(df, a.gap)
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
