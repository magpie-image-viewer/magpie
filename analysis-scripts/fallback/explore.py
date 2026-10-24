"""THROWAWAY prototype code (research spike, branch sparrow-fallback-recal): which own-frame readings exist on edge-path rows and on
fallback rows, and how the rows split by ISO band and box size. usage: python explore.py OUTDIR [OUTDIR ...] (records.json each)."""

import json
import os
import sys

import numpy as np

KEYS = (
    'fa_p',
    'fa_tile75',
    'es_n50',
    'fa_tiles',
    'tdm',
    'tdf',
    'raw_cut',
    'sn_ref',
    'box_mb',
    'blur_px',
    'lum_z2_log10',
    'lum_r2post',
)
EX = ('fa_hf', 'fa_sn', 'lib_hf_snr', 'box_size', 'iso', 'rb_noise_sigma')

rows = []
for o in sys.argv[1:]:
    for r in json.load(open(os.path.join(o, 'records.json'))):
        r['src'] = os.path.basename(o)
        rows.append(r)
rated = [r for r in rows if r['rated']]
print(len(rows), 'frames', len(rated), 'rated')
for name, sel in (('edge', [r for r in rated if r['has_edge']]), ('fallback', [r for r in rated if not r['has_edge']])):
    print(name, len(sel))
    for k in KEYS:
        v = [r['feats'].get(k) for r in sel]
        a = np.array([x for x in v if isinstance(x, (int, float))], float)
        print(
            f'  {k:14s} n={len(a):5d}',
            'median %.3f p10 %.3f p90 %.3f' % tuple(np.percentile(a, [50, 10, 90])) if len(a) else '',
        )
    for k in EX:
        v = [r['extra'].get(k) for r in sel]
        a = np.array([x for x in v if isinstance(x, (int, float))], float)
        print(
            f'  {k:14s} n={len(a):5d}',
            'median %.3f p10 %.3f p90 %.3f' % tuple(np.percentile(a, [50, 10, 90])) if len(a) else '',
        )
