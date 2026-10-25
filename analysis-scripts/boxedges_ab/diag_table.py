#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, Box Edges A/B): the diag frames' AF-box Box Edges readings of the two arms side by side
(fa_tile75 as the runtime reads it, the library es_q75, the tile counts, box_src), from probe_box.py JSON files. Checks only: the owner
verdicts are in CASES.txt of the diag folder; nothing is tuned. usage: python diag_table.py DIAG_A.json DIAG_B.json"""

import json
import os
import sys


def f(v, n=4):
    return 'nan' if v is None else (f'{v:.{n}f}' if isinstance(v, float) else str(v))


def main():
    A = {r['path']: r for r in json.load(open(sys.argv[1]))}
    B = {r['path']: r for r in json.load(open(sys.argv[2]))}
    print('frame | box_src A/B | in_fa_tile75 A | B | B-A | lib_es_q75 A | B | fa_tiles A | B | rb_tiles A | B')
    for p in sorted(A):
        a, b = A[p], B[p]
        x, y = a.get('in_fa_tile75'), b.get('in_fa_tile75')
        d = None if x is None or y is None else y - x
        print(
            f"{os.path.basename(p)} | {a.get('box_src')}/{b.get('box_src')} | {f(x)} | {f(y)} | {f(d)} | {f(a.get('ro_lib_es_q75'))} | "
            f"{f(b.get('ro_lib_es_q75'))} | {f(a.get('ro_fa_tiles'), 0)} | {f(b.get('ro_fa_tiles'), 0)} | {f(a.get('ro_rb_tiles'), 0)} | "
            f"{f(b.get('ro_rb_tiles'), 0)}"
        )
    n = sum(1 for p in A if (A[p].get('in_fa_tile75') is None) != (B[p].get('in_fa_tile75') is None))
    print(f'\nframes: {len(A)}; finite in A only/B only: {n}')


if __name__ == '__main__':
    main()
