#!/usr/bin/env python3
"""THROWAWAY: sanity check, the stack recompute of collect.py vs the stage-1 stack-card scores (largest absolute difference of
bl_rel, gd_z, fa_p, es_n50, tdm on the same frames). A check of reproducibility only; no number of this spike comes from the old files."""

import glob
import os
import json

import numpy as np

D = os.environ['MAGPIE_DATA'].rstrip('/') + '/'
new = {(r['stack'], r['i']): r for r in json.load(open(D + 'sparrow-eye-algos/stack.json'))['rows']}
old = {}
for f in glob.glob(D + 'sparrow-stackcard-falloff/scores/*.json'):
    d = json.load(open(f))
    for fr in d['frames']:
        old[(d['stack'], fr['i'])] = fr
for key, getn, geto in (
    ('bl_rel', lambda r: r.get('bl_rel'), lambda f: f['pair'].get('bl_rel')),
    ('gd_z', lambda r: r.get('gd_z'), lambda f: f['pair'].get('gd_z')),
    ('fa_p', lambda r: (r.get('feats') or {}).get('fa_p'), lambda f: f['pair'].get('fa_p')),
    ('es_n50', lambda r: (r.get('feats') or {}).get('es_n50'), lambda f: f['pair'].get('es_n50')),
    ('tdm', lambda r: (r.get('feats') or {}).get('tdm'), lambda f: f['pair'].get('tdm')),
):
    a = [(getn(new[k]), geto(old[k])) for k in new if k in old]
    both = [(x, y) for x, y in a if x is not None and y is not None]
    d = np.array([abs(x - y) for x, y in both])
    print(key, 'frames', len(a), 'both', len(both), 'max abs diff', d.max() if len(d) else None)
