#!/usr/bin/env python3
"""Score the human-rated park1 frames with focus measures, for field_ratings_eval.py (FIELD-SHARPNESS-GT.md).

Reads only the joined, key-free frame table $MAGPIE_RAWS/park1-work/sharp_audit/frames_rated.csv (dir, file,
mbox) - never the blind keys. Per rated frame with an af_field measured box (mbox): decode the full-size embedded JPEG
of $MAGPIE_RAWS/park1/<dir>/<file> with af_bird.read_cr3, take field/sharp.py region(mbox) as a grey crop via
field/tjdec.py (the same path as field_check.py and af_field.py), and run the candidates on (crop, box in crop pixels).

Candidates (--cands REGEX over the names): 'old' (sharp.measures box_es25/40/60: a sanity check, box_es60 must reproduce
frames.csv), every entry of evalset.grid(--grid), and 'sharp2' = analysis-scripts/fieldlib/sharp2.py focus() when that file exists.
Output: one row per frame (dir, file) with one column per candidate x returned numeric value, named
'<cand>.<key>' (e.g. old.box_es60, sharp2.w). Width-type values (w, w25, w10, wamp: lower = sharper) need --flip in
field_ratings_eval.py.

usage: python3 analysis-scripts/sharp2/field_ratings_score.py --out SCORES.csv [--cands REGEX] [--grid r2|all|dev]
                                                               [--set main|all] [-j N] [--limit N]
then:  python3 analysis-scripts/sharp2/field_ratings_eval.py --scores SCORES.csv --cols old.box_es60,sharp2.w --flip sharp2.w
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, re, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = PATHS.REPO
sys.path.insert(0, HERE)
sys.path.insert(0, REPO)
sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/fieldlib')  # research modules (sharp2, validate_screen)
from core import af_bird  # noqa: E402
from field import sharp, tjdec  # noqa: E402

FR = f'{PATHS.RAWS}/park1-work/sharp_audit/frames_rated.csv'
RAW = f'{PATHS.RAWS}/shoots/park1'
_G = None


def cand_list(rx, grid):
    g = []
    if re.search(rx, 'old'):
        g.append(('old', lambda y, b: sharp.measures(y, b), {}))
    try:
        import evalset

        g += [c for c in evalset.grid(grid) if re.search(rx, c[0]) and c[0] != 'old']
    except Exception as e:  # the candidate module is another analyst's work in progress
        print('evalset.grid unavailable:', repr(e), file=sys.stderr)
    if os.path.exists(os.path.join(REPO, 'field', 'sharp2.py')) and re.search(rx, 'sharp2'):
        import sharp2 as S2

        g.append(('sharp2', S2.focus, {}))
    return g


def _init(rx, grid):
    global _G
    _G = cand_list(rx, grid)


def work(a):
    d, f, mbox = a
    jpg = af_bird.read_cr3(os.path.join(RAW, str(d), f))[1]
    W, H, _ = tjdec.header(jpg)
    box = tuple(float(v) for v in mbox.split(','))
    R, b = sharp.region(box, W, H)
    y = tjdec.decode_gray(jpg, R).astype(np.float32)
    cb = (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1])
    row = dict(dir=str(d), file=f)
    for name, fn, kw in _G:
        try:
            o = fn(y, cb, **kw)
        except Exception as e:
            row[f'{name}.error'] = repr(e)[:80]
            continue
        for k, v in o.items():
            if (
                not k.startswith('_')
                and isinstance(v, (int, float, np.floating, np.integer))
                and not isinstance(v, bool)
            ):
                row[f'{name}.{k}'] = float(v)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--cands', default='^old$|^sharp2$')
    ap.add_argument('--grid', default='r2')
    ap.add_argument('--set', default='all', choices=['main', 'all'])
    ap.add_argument('--frames', default=FR)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('-j', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = ap.parse_args()
    F = pd.read_csv(a.frames, low_memory=False)
    F = F[F[f'n_{a.set}'].notna() & F.mbox.notna()]
    if a.limit:
        F = F.head(a.limit)
    names = [c[0] for c in cand_list(a.cands, a.grid)]
    print(f'{len(F)} rated frames with a measured box; candidates: {names}', file=sys.stderr)
    jobs = [(r.dir, r.file, r.mbox) for r in F.itertuples()]
    with ProcessPoolExecutor(a.j, initializer=_init, initargs=(a.cands, a.grid)) as ex:
        rows = list(ex.map(work, jobs, chunksize=4))
    out = pd.DataFrame(rows)
    out.to_csv(a.out, index=False)
    if 'old.box_es60' in out:
        m = out.merge(F[['dir', 'file', 'box_es60']].astype({'dir': str}), on=['dir', 'file'])
        ok = np.isfinite(m.box_es60) & np.isfinite(m['old.box_es60'])
        dev = np.abs(m['old.box_es60'][ok] - m.box_es60[ok])
        print(
            f'sanity: old.box_es60 vs frames.csv box_es60: n {int(ok.sum())}, max |diff| {dev.max():.2e}, '
            f'finite mismatch {int((np.isfinite(m.box_es60) != np.isfinite(m["old.box_es60"])).sum())}',
            file=sys.stderr,
        )
    print(f'{len(out)} frames -> {a.out}', file=sys.stderr)


if __name__ == '__main__':
    main()
