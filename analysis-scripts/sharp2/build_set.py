#!/usr/bin/env python3
"""Build the ground-truth dev/test set for the sharpness v2 work and cache the grey crops.

usage: python3 analysis-scripts/sharp2/build_set.py [-j N]

Stills: af_field.py blind validation output (frames.csv per batch: single/multi box, AF box,
box kind, ISO) joined with af_bird.py ground truth (bird_edgefix_frames.csv or bird_frames.csv)
through analysis-scripts/fieldlib/validate_screen.load. Kept: GT status ok, focus strip ok, single AF box,
box on the bird (af_overlap >= 0.25). Ground truth = error at the box centre,
err_box_dof = (z_focus - z_box) / (DOF/2), as in validate_screen.py.

Sampling by takeoff and |err| bin (0-0.5, 0.5-1, 1-1.5, 1.5-2, 2-3, 3-5, >5): at most CAP[bin]
stills per takeoff and bin, evenly spread in time. Split: every takeoff goes to dev or test
(hash of the takeoff id, 50/50), stratified per batch. Batch 15 (in-camera M JPEG) is its own
group (it is split too; it is reported separately).

Cache (external SSD, never in a raw folder): CACHE/crops/<id>.npy = uint8 grey of the af_field
decode region (field/sharp.region: box + ring margin), CACHE/set.pkl = metadata with the box in
crop pixels (cbox).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, hashlib, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd

REPO = PATHS.REPO
sys.path.insert(0, REPO)
sys.path.insert(0, REPO + '/analysis-scripts/fieldlib')  # research modules (sharp2, validate_screen)
from core import af_bird  # noqa: E402
from field import sharp, tjdec  # noqa: E402
import validate_screen as vs  # noqa: E402

SSD = PATHS.DATA
CACHE = os.path.join(SSD, '_sharp2_cache')
VALDIR = f'{PATHS.SCRATCH}/field/val'
BATCHES = ['batch4', 'batch5', 'batch6', 'batch7', 'batch10', 'batch11', 'batch12', 'batch13', 'batch14', 'batch15']
BINS = [0, 0.5, 1, 1.5, 2, 3, 5, 1e9]
CAP = [3, 3, 3, 4, 6, 8, 8]


def one(a):
    i, batch, f, mbox = a
    p = os.path.join(SSD, batch, f)
    jpg = open(p, 'rb').read() if f.upper().endswith('.JPG') else af_bird.read_cr3(p)[1]
    W, H, _ = tjdec.header(jpg)
    box = tuple(float(v) for v in mbox.split(','))
    R, b = sharp.region(box, W, H)
    g = tjdec.decode_gray(jpg, R)
    np.save(os.path.join(CACHE, 'crops', f'{i}.npy'), np.ascontiguousarray(g, np.uint8))
    return (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]), R, g.shape


def spread(g, k):
    if len(g) <= k:
        return g
    g = g.sort_values('gt_t_ms')
    return g.iloc[np.linspace(0, len(g) - 1, k).round().astype(int)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-j', type=int, default=max(1, os.cpu_count() - 2))
    a = ap.parse_args()
    d = vs.load(VALDIR, BATCHES)
    s = d[
        (d.gt_status == 'ok') & (d.gt_focus_state == 'ok') & (d.af_mode == 'single') & (d.gt_af_overlap >= 0.25)
    ].copy()
    s['aerr'] = s.err_box_dof.abs()
    s['bin'] = pd.cut(s.aerr, BINS, labels=False, include_lowest=True)
    s = s[s.bin.notna()]
    print(f'pool: {len(s)} stills, {s.takeoff.nunique()} takeoffs')
    parts = []
    for (tk, b), g in s.groupby(['takeoff', 'bin']):
        parts.append(spread(g, CAP[int(b)]))
    t = pd.concat(parts).reset_index(drop=True)
    t['split'] = ['dev' if int(hashlib.md5(k.encode()).hexdigest(), 16) % 2 == 0 else 'test' for k in t.takeoff]
    t['group'] = np.where(t.batch == 'batch15', 'jpg15', 'cr3')
    t['id'] = np.arange(len(t))
    keep = [
        'id',
        'batch',
        'file',
        'takeoff',
        'split',
        'group',
        'mbox',
        'box_kind',
        'box_w',
        'box_h',
        'iso',
        'fnum',
        'err_box_dof',
        'aerr',
        'bin',
        'gt_focus_err_dof',
        'gt_focus_err_mm',
        'gt_z_box_mm',
        'gt_z_focus_mm',
        'gt_dof_mm',
        'gt_t_ms',
        'gt_scen',
        'box_es25',
        'box_es40',
        'box_es60',
    ]
    t = t[keep]
    print(
        t.groupby(['group', 'split']).agg(
            stills=('id', 'size'),
            takeoffs=('takeoff', 'nunique'),
            n_in=('aerr', lambda v: int((v <= 1).sum())),
            n_out=('aerr', lambda v: int((v > 2).sum())),
        )
    )
    print(t.groupby('bin').size())
    os.makedirs(os.path.join(CACHE, 'crops'), exist_ok=True)
    with ProcessPoolExecutor(a.j) as ex:
        res = list(ex.map(one, [(r.id, r.batch, r.file, r.mbox) for r in t.itertuples()], chunksize=8))
    t['cbox'] = [r[0] for r in res]
    t['region'] = [r[1] for r in res]
    t['crop_shape'] = [r[2] for r in res]
    t.to_pickle(os.path.join(CACHE, 'set.pkl'))
    print('cached', len(t), 'crops;', sum(np.prod(r[2]) for r in res) / 1e9, 'GB')


if __name__ == '__main__':
    main()
