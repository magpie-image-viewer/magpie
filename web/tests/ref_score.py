# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_score.py - the native reference of the browser's scoring (step 3 of notes/2026-12-07-browser-port-spike.md
section 13; never imported at runtime). Reads the first-pass rows of web/tests/ref_frame.py (FRAME.jsonl), groups them
into bursts (burst.analyse) and scores them (rawgate.score_frames), recording on the way every call of
levelv3.level_of (its input dict f, smear and result) and of merged.burst_explain (the frames' features and results).
Prints one JSON line a frame: path, the scored columns (mg_*, tg_*, rb_sn_ref, raw_a_used, raw_step, burst), lv (the
level_of calls of the frame, in order) and bx (its burst_explain input and result, the big explain parts left out),
NaN as null. Run from the repository root, ideally with SHARP_ISA=scalar:
    python web/tests/ref_score.py [--mutate] FRAME.jsonl [ROWS_OUT.jsonl] > SCORE.jsonl
--mutate scores mutate(rows) (the scoring paths the test frames do not reach) and ROWS_OUT keeps the rows it scored
"""

import json
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.getcwd())
from field import burst, levelv3, merged, rawgate


def clean(v):
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, dict):
        return {str(k): clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if isinstance(v, np.ndarray):
        return [clean(x) for x in v.tolist()]
    if hasattr(v, 'item'):  # numpy scalar
        return clean(v.item())
    return v


calls = []  # (f, smear, out) of every level_of call, in order
_level_of = levelv3.level_of


def level_of_spy(f, smear):
    out = _level_of(f, smear)
    calls.append((dict(f), smear, dict(out)))
    return out


if __name__ == '__main__':
    levelv3.level_of = level_of_spy
bx = []  # (feats, result) of every frame given to burst_explain
_be = merged.burst_explain


def be_spy(feats):
    i0 = len(calls)
    res = _be(feats)
    for f, m in zip(feats, res):
        bx.append((dict(f), m, i0))
    return res


if __name__ == '__main__':
    merged.burst_explain = be_spy


def mutate(rows):
    """the rows with every sixth one changed to reach the scoring paths the test frames do not: J5 for a failed RAW step (j5raw)
    and for a missing Dark Strip variance (j5noise), an Empty Target (the band sums scaled down), no box data (es_c50 missing),
    and a frame without its own noise slope (raw_bins 0: the pool, the scaled pool or the ISO slope)"""
    out = []
    for i, r in enumerate(rows):
        r = dict(r)
        k = i % 6
        if k == 1:
            # the JPEG box measured instead (the first pass measures it only for a frame with no RAW Box): the RAW Box's values
            r.update(
                {
                    'lib_' + k: r.get('rb_' + k)
                    for k in (
                        'es_c50',
                        'es_n50',
                        'ob_q25',
                        'ob_med',
                        'ob_n',
                        'tiles_c',
                        'hf_n',
                        'tx_ok',
                        'p_tex',
                        'es_q75_2p',
                    )
                }
            )
            r.update(rb_rc=None, raw_gate='fail', raw_why='no RAW reading: test')
        elif k == 2:
            r.update(raw_bg=None)
        elif k == 3 and r.get('raw_td'):
            v = r['raw_td'].split(',')
            r['raw_td'] = ','.join([repr(float(x) * 1e-7) for x in v[:3]] + v[3:])
        elif k == 4:
            r.update(rb_es_c50=None, lib_es_c50=None)
        elif k == 5:
            r.update(raw_bins=0)
        out.append(r)
    return out


def main(argv):
    mut = '--mutate' in argv
    argv = [a for a in argv if a != '--mutate']
    with open(argv[0]) as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    rows = [r for r in rows if 'error' not in r]
    if mut:
        rows = mutate(rows)
    if len(argv) > 1:  # the rows scored, for the browser's check (web/tests/score_js_check.mjs)
        with open(argv[1], 'w') as fh:
            fh.writelines(json.dumps(r, default=str) + '\n' for r in rows)
    df = pd.DataFrame(rows)
    df = burst.analyse(df)
    rawgate.score_frames(df)
    for r in df.to_dict('records'):
        out = {'path': r.get('path')}
        out.update({c: clean(r.get(c)) for c in COLS})
        m = r.get('mg_ex')
        if isinstance(m, dict):
            out['ex'] = clean(
                {k: v for k, v in m.items() if k not in SKIP and not isinstance(v, (dict, list)) or k == 'v3'}
            )
        print(json.dumps(out, sort_keys=True, default=str))
    # the level_of calls in order, for the port's unit check of levelv3 (one line each, kind 'lv')
    for f, smear, o in calls:
        print(
            json.dumps(
                {'kind': 'lv', 'f': clean(f), 'smear': clean(smear), 'out': clean(o)}, sort_keys=True, default=str
            )
        )


COLS = [
    'mg_p',
    'mg_model',
    'mg_why',
    'mg_rank',
    'mg_p_lvl',
    'mg_e',
    'mg_uabs',
    'mg_level',
    'mg_cap',
    'mg_airy',
    'mg_box_src',
    'mg_tile75',
    'tg_state',
    'tg_l',
    'tg_u',
    'rb_sn_ref',
    'raw_a_used',
    'raw_step',
    'burst',
    'diff',
    'diff_neff',
    'diff_sa',
    'diff_dr2',
]
SKIP = ('rows', 'explain', 'parts', 'breakdown')

if __name__ == '__main__':
    main(sys.argv[1:])
