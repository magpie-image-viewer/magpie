#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-12-19). Runs analysis-scripts/pairval/validate.py of a tree UNCHANGED on the owner's
# H, C, P picks (recomputed from the RAWs into --out), with one addition: each crop's level inputs (pairscore's merged feats) are
# copied into the stored frame under '_feat', so the sub-limit uncertainty of level v3 can be read afterwards. S, e, ranks: validate's.
# usage: python 2026-12-19-sublimit-run.py --tree TREE --out DIR
import argparse
import math
import os
import sys

ap = argparse.ArgumentParser()
ap.add_argument('--tree', required=True)
ap.add_argument('--out', required=True)
a = ap.parse_args()
sys.path.insert(0, os.path.join(a.tree, '.claude', 'skills', 'magpie-harness', 'scripts'))
import _mh  # noqa: E402

_mh.load_env()
tree = _mh.use_tree(a.tree)
os.chdir(tree)
from field import pairscore  # noqa: E402

_orig = pairscore._fusion_terms


def _scalar(v):
    if v is None or isinstance(v, (bool, str)):
        return v
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _fusion_terms(out, ok, feats, reg=None):
    _orig(out, ok, feats, reg=reg)
    for k in range(len(out)):
        if feats[k] is not None:
            out[k]['_feat'] = {key: _scalar(v) for key, v in feats[k].items() if not isinstance(v, (list, tuple, dict))}


pairscore._fusion_terms = _fusion_terms
import validate  # noqa: E402

d = _mh.data_dir()
argv = ['validate.py']
for p in ('H=pairs-hiiso-state4/picks.csv', 'C=pairs-card1017-state/picks.csv', 'P=pairs-afpulse-state/picks.csv'):
    k, v = p.split('=')
    argv += ['--set', f'{k}={os.path.join(d, v)}']
for k in ('H', 'C', 'P'):
    argv += os.environ.get(f'MAGPIE_ROOTS_{k}', '').split()
argv += ['--out', a.out]
os.makedirs(a.out, exist_ok=True)
_mh.write_json(os.path.join(a.out, 'manifest.json'), _mh.run_manifest(tree))
sys.argv = argv
validate.main()
