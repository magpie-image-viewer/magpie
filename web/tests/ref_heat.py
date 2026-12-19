# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_heat.py - the native heat of the algorithm rows (field/libheat.py build) of frames, for
web/tests/heat_check.mjs.

    SHARP_ISA=scalar python web/tests/ref_heat.py [--frames LIBROWS.jsonl] ROWS.jsonl OUT.jsonl [N]

ROWS.jsonl: the stored rows of the frames (the browser's first pass, which frame_check holds equal to native's: path,
af_mode, af_boxes, iso and the raw_* columns). Up to N rows (every k-th). Per row and row id (afbox, edgewidth,
rawnoise) one line: path, rid, a (the slope given to the Edge Width heat: rawgate.noise_of of the row, the frame's own
slope when it passes step 1; the check gives the engine the same) and out (libheat.build's reply without its timings).
--frames: web/tests/ref_librows.py's output for the same rows: each frame's scored row fr is merged in as
af_viewer.get_libview_heat does ({**fr, **row, raw_a_used, raw_step}), so the Edge Width heat gets the Frame Noise
chain's slope (a pooled or reference slope where the frame's own fails), the one the browser's route passes (fx.a,
which librows_check holds equal to native's noise_a). Without it the bare row (the frame's own slope only).
Run from the repository root with SHARP_ISA=scalar for a comparison with a SHARP_WASM_SIMD=OFF build."""

import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

from field import libheat, rawgate


def main():
    args = sys.argv[1:]
    frs = {}
    if args[0] == '--frames':
        with open(args[1]) as f:
            for line in f:
                x = json.loads(line)
                frs[x['path']] = x['fr']
        args = args[2:]
    with open(args[0]) as f:
        rows = [json.loads(line) for line in f]
    n = int(args[2]) if len(args) > 2 else len(rows)
    k = max(1, len(rows) // max(n, 1))
    ok, why = libheat.available()
    if not ok:
        sys.exit('libheat unavailable: ' + why)
    with open(args[1], 'w') as out:
        for row in rows[::k][:n]:
            p = row['path']
            fr = frs.get(p)
            if fr is not None:  # af_viewer.get_libview_heat's row
                row = {**fr, **row, 'raw_a_used': fr.get('raw_a_used'), 'raw_step': fr.get('raw_step')}
            a, _ = rawgate.noise_of(row)
            for rid in ('afbox', 'edgewidth', 'rawnoise'):
                r = libheat.build(rid, p + '|ref', p, row)
                r = {k_: v for k_, v in r.items() if k_ not in ('ms', 'total_ms')}
                out.write(json.dumps({'path': p, 'rid': rid, 'a': a if math.isfinite(a) else None, 'out': r}) + '\n')


if __name__ == '__main__':
    main()
