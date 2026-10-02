#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# THROWAWAY spike (flat-detail, 2026-09-30): prototype code, not part of the runtime.
"""Per-frame model inputs of focus-stack folders, from af_field.py first-pass caches, for fitcand.py / evalstacks.py.

Does what analysis-scripts/stacks/score_stacks.py does (burst.analyse, the Fusion Score through
rawgate.score_frames on the current runtime code, stack split by time gap and ISO / f-number / focal length
change), but writes the model inputs instead of the scores: the J5 features of field/merged.py (fa_p = the library
p, es, fa_tile75, fa_hf, fa_ob), fa_sn, the stored RAW features (lum_r2post, lum_z2_log10, raw_gate), the library
area numbers (lib_es_c50, lib_es_n50, lib_tiles_c, lib_tiles_total), and the baseline mg_p / mg_model (merged3 as
the runtime computes it). The caches may be older than the model; only the stored first-pass rows are read.

usage: stackfeat.py --set NAME=cache.json [--set ...] --out frames_in.csv [--gap-stack 10]
"""

import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..', 'stacks'))
from field import burst as B, cppmodel, focus_abs, merged  # noqa: E402
import af_field  # noqa: E402
import score_stacks as SS  # noqa: E402

KEEP = (
    'lum_r2post',
    'lum_z2_log10',
    'raw_gate',
    'raw_why',
    'fa_tile75',
    'fa_hf',
    'fa_ob',
    'fa_sn',
    'fa_tiles',
    'lib_es_c50',
    'lib_es_n50',
    'lib_tiles_c',
    'lib_tiles_total',
    'lib_hf_n',
    'lib_ob_med',
    'lib_ob_n',
    'lib_noise_sigma',
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', action='append', required=True, help='NAME=cache.json')
    ap.add_argument('--out', required=True)
    ap.add_argument('--gap', type=float, default=B.GAP)
    ap.add_argument('--gap-stack', type=float, default=10.0)
    a = ap.parse_args()
    out = []
    for spec in a.set:
        name, path = spec.split('=', 1)
        rows = [r for r in json.load(open(path)).values() if 'error' not in r]
        df = pd.DataFrame(rows)
        for c, v in af_field.NOBOX_COLS.items():
            if c not in df.columns:
                df[c] = v
        fr = B.analyse(df, a.gap)
        af_field.rescore_merged(fr)
        fr = fr.sort_values('ts', kind='stable').reset_index(drop=True)
        fr['stack'] = SS.split_stacks(fr, a.gap_stack)
        recs = fr.to_dict('records')
        o = pd.DataFrame(
            dict(
                set=name,
                stack=fr['stack'],
                file=fr['file'],
                iso=fr['iso'],
                fnum=fr['fnum'],
                fl=fr['fl'],
                box=fr['af_boxes'],
                img_w=fr['img_w'],
                img_h=fr['img_h'],
                mg_p=fr['mg_p'],
                mg_model=fr['mg_model'],
                es=fr['es'],
                fa_p=[cppmodel.lib_band(r)[0] for r in recs],
                j5_p=[SS.j5_p(r) if math.isfinite(cppmodel.lib_band(r)[0]) else math.nan for r in recs],
                dc_p=[cppmodel.lib_band(r)[0] for r in recs],
            )
        )
        for k in KEEP:
            o[k] = fr[k] if k in fr else np.nan
        o['idx'] = o.groupby('stack').cumcount()
        out.append(o)
    res = pd.concat(out, ignore_index=True)
    res.to_csv(a.out, index=False)
    print(len(res), 'frames,', res.groupby(['set', 'stack']).ngroups, 'stacks ->', a.out)
    print(
        res.groupby(['set', 'stack'])
        .agg(
            n=('file', 'size'),
            iso=('iso', 'first'),
            first=('file', 'first'),
            last=('file', 'last'),
            main=('mg_model', lambda s: int((s == 'main').sum())),
        )
        .to_string()
    )


if __name__ == '__main__':
    main()
