#!/usr/bin/env python3
"""Run candidate focus measures on field frames (no labels): the park1 burst R52_6464-6484 and the
gdrive keepers. Boxes = af_field.py's measured box (mbox) from field/<set>/frames.csv.

usage: python3 analysis-scripts/sharp2/field_check.py --set park1|gdrive --cands REGEX --out FILE.csv
                                                      [--from R52_6464 --to R52_6484] [-j N]
Candidates by name from evalset.grid('all') plus 'sharp2' (analysis-scripts/fieldlib/sharp2.py focus()).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, glob, os, re, sys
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
import evalset  # noqa: E402

SSD = PATHS.DATA
SETS = {
    'park1': ('field/park1/frames.csv', f'{PATHS.RAWS}/shoots/park1'),
    'gdrive': ('field/gdrive0924/frames.csv', f'{SSD}/field_gdrive0924'),
}
_G = None


def cand_list(rx):
    g = [c for nm in ('all', 'r3') for c in evalset.grid(nm) if re.search(rx, c[0])]
    g = list({c[0]: c for c in g}.values())
    if re.search(rx, 'sharp2'):
        import sharp2 as S2

        g.append(('sharp2', S2.focus, {}))
    return g


def _init(rx):
    global _G
    _G = cand_list(rx)


def work(a):
    path, mbox, meta = a
    jpg = af_bird.read_cr3(path)[1]
    W, H, _ = tjdec.header(jpg)
    box = tuple(float(v) for v in mbox.split(','))
    R, b = sharp.region(box, W, H)
    y = tjdec.decode_gray(jpg, R).astype(np.float32)
    cb = (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1])
    rows = []
    for name, fn, kw in _G:
        o = fn(y, cb, **kw)
        o = {k: v for k, v in o.items() if not k.startswith('_') and not isinstance(v, (list, np.ndarray))}
        o.update(meta, cand=name)
        rows.append(o)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', required=True)
    ap.add_argument('--cands', default='.')
    ap.add_argument('--out', required=True)
    ap.add_argument('--from', dest='f0')
    ap.add_argument('--to', dest='f1')
    ap.add_argument('--dir')
    ap.add_argument('-j', type=int, default=max(1, os.cpu_count() - 2))
    a = ap.parse_args()
    csv, root = SETS[a.set]
    f = pd.read_csv(os.path.join(REPO, csv), low_memory=False)
    f = f[f.mbox.notna()]
    if a.f0:
        f = f[(f.file >= a.f0 + '.CR3') & (f.file <= a.f1 + '.CR3')]
    if a.dir:
        f = f[f.dir.astype(str) == a.dir]
    jobs = []
    for r in f.itertuples():
        p = os.path.join(root, str(r.dir), r.file)
        if not os.path.exists(p):
            hits = glob.glob(os.path.join(root, '**', r.file), recursive=True)
            if not hits:
                continue
            p = hits[0]
        meta = dict(
            file=r.file,
            dir=str(r.dir),
            iso=r.iso,
            fnum=r.fnum,
            fl=r.fl,
            lens=r.RFLensType,
            style=r.PictureStyle,
            af_mode=r.af_mode,
            box_kind=r.box_kind,
            es60=r.box_es60,
            es_old=r.es,
            verdict_old=r.verdict,
            burst=r.burst,
            box_w=r.box_w,
        )
        jobs.append((p, r.mbox, meta))
    rows = []
    with ProcessPoolExecutor(a.j, initializer=_init, initargs=(a.cands,)) as ex:
        for r in ex.map(work, jobs, chunksize=2):
            rows += r
    pd.DataFrame(rows).to_csv(a.out, index=False)
    print(f'{len(jobs)} frames -> {a.out}')


if __name__ == '__main__':
    main()
