#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, Box Edges A/B): print the box columns the runtime reads for CR3 files, on the box the
caller gives or (default) the frame's AF zone, with the runtime function track.measure (the call pairscore._read makes). Used to check
that the default sharplib build is bit-identical to the main build and to see which ro keys carry es_q50, es_q75, tiles, edge_px.

usage: MAGPIE_SHARPLIB=<build> [MAGPIE_ES_LEGACY_OFFSET0=1] $MAGPIE_PY analysis-scripts/boxedges_ab/probe_box.py FILE.CR3 [FILE ...] [--json OUT]"""

import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

SHOW = ('es_q50', 'es_q75', 'es_max', 'tiles', 'tiles_total', 'edge_px', 'es_n50', 'es_c50')


def box_columns(path):
    """-> dict of the AF box reading of one file: m's in_fa_p / in_fa_tile75 / box_src and every ro key with a box-edge name"""
    from field import pairscore

    row, jpg, af, _ = pairscore.frame_row(path)
    ro = {}
    m = pairscore._read(path, jpg, row, af, ro)
    out = dict(path=path, af=None if af is None else [float(v) for v in af])
    if m is not None:
        out.update(
            in_fa_p=m.get('in_fa_p'),
            in_fa_tile75=m.get('in_fa_tile75'),
            box_src=m.get('box_src'),
            es_n50=m.get('es_n50'),
        )
    for k, v in ro.items():
        if any(s in k for s in SHOW) or k in ('fa_tiles', 'fa_tile75'):
            out['ro_' + k] = v if not isinstance(v, float) or math.isfinite(v) else None
    return out


def main():
    a = sys.argv[1:]
    js = None
    if '--json' in a:
        i = a.index('--json')
        js = a[i + 1]
        del a[i : i + 2]
    res = []
    for p in a:
        if not os.path.isfile(p):
            raise SystemExit(f'missing input {p}')
        r = box_columns(p)
        res.append(r)
        print(json.dumps(r, sort_keys=True, default=str))
    if js:
        json.dump(res, open(js, 'w'), indent=1, default=str)


if __name__ == '__main__':
    main()
