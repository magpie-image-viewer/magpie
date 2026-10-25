# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, branch sparrow-ew-rbmask). Not imported by the runtime.

The arms of arms.py (ship, A, B, C) on the owner's diagnostic frames (testsets/diag-2026-10, CASES.txt), each frame on its camera
AF box (the target the owner judged), whole bursts as listed in BURSTS. The per-frame measurement is the crop branch of
pairscore.score_burst with the AF box as the box (same track.measure call, same noise line rules, same merged inputs), with the
rawedge.read hook of run_arms.py capturing variants x and x5 on the same window. A check, never a tuning target: constants are not
touched; the explicit expectations of CASES.txt / AGENTS.md (order pairs, S >= 74 sharp, S < 28 soft) are reported pass / fail
per arm. A listed frame that is missing from the folder is a FAIL (Case 1, R52_0055, is retired 2026-10-25: file missing, owner).
usage: python diag_arms.py --diag DIR --out FILE"""

import argparse
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'pairval'))
import run_arms  # noqa: E402,F401  (installs the rawedge.read hook)
import arms as ARMS  # noqa: E402
from field import framenoise, pairscore, rawcrop, rawgate  # noqa: E402

BURSTS = (
    ('0001-0006', (1, 2, 3, 4, 5, 6)), ('0009-0010', (9, 10)), ('0031-0032', (31, 32)), ('0348', (348,)), ('0491', (491,)),
    ('0517-0524', tuple(range(517, 525))), ('0608-0609', (608, 609)), ('0798-0805', tuple(range(798, 806))),
    ('1144-1146', (1144, 1145, 1146)), ('1261-1263', (1261, 1262, 1263)), ('1342-1345', (1342, 1343, 1344, 1345)),
    ('1966-1969', (1966, 1967, 1968, 1969)), ('2190-2191', (2190, 2191)), ('2192-2195', (2192, 2193, 2194, 2195)),
)  # fmt: skip
ORDER = ((609, 608), (1262, 1261), (1969, 1966))  # (should be sharper, other)
SHARP = (31, 32, 348, 491, 10, 608, 609, 1145, 1343, 1966, 1969, 2191, 2193)  # S >= 74
SOFT = (805,)  # S < 28
MISSING_LISTED = ()  # Case 1 (R52_0055) retired 2026-10-25, file missing, owner
ARMS_ = ('ship', 'A', 'B', 'C')


def num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def measure_burst(paths):
    """per frame: (out dict, feats dict or None, var or None) on the AF box, as score_burst's crop branch"""
    own = []
    for p in paths:
        try:
            r = framenoise.measure_file(p, rawcrop.info(p))
            own.append((float(r['a']), float(r['b_g'])) if r['status'] == 0 and math.isfinite(r['a']) else None)
        except Exception:  # noqa: BLE001
            own.append(None)
    got = [v for v in own if v]
    fill = (float(np.median([v[0] for v in got])), float(np.median([v[1] for v in got]))) if got else None
    noise = [v or fill for v in own]
    res = []
    for k, p in enumerate(paths):
        out = dict.fromkeys(pairscore.KEYS)
        ft = None
        run_arms._CAP.pop(p, None)
        row, jpg, af, _ = pairscore.frame_row(p)
        ro = {}
        m = run_arms._read_wrap(p, jpg, row, af, ro)
        if m is not None:
            es = num(ro.get('rb_es_n50'))
            sn_ref = num(m.get('sn_ref'))
            if sn_ref is None and noise[k] is not None:
                b_g = num(ro.get('raw_bg'))
                sn_ref = num(rawgate.sn_ref_of(noise[k][0], noise[k][1] if b_g is None else b_g, ro.get('raw_full')))
            tg, tl, tu = m.get('tg_state') or '', num(m.get('tg_l')), num(m.get('tg_u'))
            if tl is None and noise[k] is not None:
                tg, tl, tu = rawgate.target_state(ro, noise[k][0])
            jpeg = m.get('box_src') == 'jpeg'
            es_in = num(ro.get('lib_es_n50')) if jpeg else num(m.get('es_n50'))
            nz = noise[k] if noise[k] is not None else (None, None)
            tdm, tdf = (num(v) for v in rawgate.detail_snr_of(ro, nz[0], nz[1]))
            ft = dict(
                fa_p=num(m.get('in_fa_p')), fa_tile75=num(m.get('in_fa_tile75')), sn_ref=sn_ref, es_n50=es_in, x_E=num(m.get('x_E')),
                tdm=tdm, tdf=tdf, box_src=m.get('box_src') or 'raw', airy=num(m.get('airy')) or 0.0, box_mb=num(ro.get('box_mb')),
                box_mb_dir=num(ro.get('box_mb_dir')), box_es_dirs=ro.get('box_es_dirs'),
            )  # fmt: skip
            ft.update(rawgate.parity_inputs(ro))
            out.update(
                tg_state=tg,
                sn_ref=sn_ref,
                tdf=tdf,
                tdm=tdm,
                es_n50=es_in if jpeg else (es if es is not None else num(ro.get('lib_es_n50'))),
            )
        res.append((out, ft, run_arms._CAP.get(p)))
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--diag', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    table, checks = {}, []
    for bname, nums in BURSTS:
        names = [f'R52_{n:04d}.CR3' for n in nums]
        paths = [os.path.join(a.diag, n) for n in names]
        miss = [n for n, p in zip(names, paths) if not os.path.isfile(p)]
        if miss:
            checks.append(('FAIL', f'burst {bname}: missing file {miss}'))
            continue
        meas = measure_burst(paths)
        raw = {
            f'D|{bname}|x': dict(
                names=names,
                iso=None,
                dtf=None,
                frames=[m[0] for m in meas],
                feats=[m[1] for m in meas],
                var=[m[2] for m in meas],
            )
        }
        for arm in ARMS_:
            c = ARMS.build(raw, arm)[f'D|{bname}|x']
            for n, f, (o, ft, v) in zip(nums, c['frames'], meas):
                nm = f'R52_{n:04d}'
                e = table.setdefault(nm, dict(burst=bname))
                gate = None if ft is None else ARMS.gate_ok(ft)
                e.setdefault('gate_z_f_log10', None if ft is None else ft.get('tdf'))
                e[arm] = dict(S=f.get('s_crop'), level=f.get('level_crop'), logit=f.get('logit_crop'), x_E=f.get('ew_x'), nls=f.get('ew_nls'),
                              gate=gate, tg=f.get('tg_state'), var_state=None if v is None else v['state_x'])  # fmt: skip
    for n in MISSING_LISTED:
        if not os.path.isfile(os.path.join(a.diag, f'R52_{n:04d}.CR3')):
            checks.append(
                (
                    'FAIL',
                    f'R52_{n:04d}.CR3 is listed in the Ground Truth Edge Cases table and missing from the folder (pre-existing)',
                )
            )
    md = [
        '| frame | burst | z_f gate (tdf) | ' + ' | '.join(f'{x} x_E / S / level' for x in ARMS_) + ' |',
        '|---|---|---|---|---|---|---|',
    ]
    for nm in sorted(table):
        e = table[nm]
        row = [nm, e['burst'], 'None' if e['gate_z_f_log10'] is None else f'{e["gate_z_f_log10"]:.2f}']
        for arm in ARMS_:
            r = e[arm]
            xe = 'none' if r['x_E'] is None else f'{r["x_E"]:+.2f}'
            row.append(
                f'{xe} / {"-" if r["S"] is None else f"{r["S"]:.1f}"} / {r["level"]}'
                + ('' if r['gate'] in (True, None) or arm == 'ship' else ' (gated)')
            )
        md.append('| ' + ' | '.join(row) + ' |')
    md += ['', '| check | ' + ' | '.join(ARMS_) + ' |', '|---|---|---|---|---|']

    def S(nm, arm):
        r = table.get(f'R52_{nm:04d}')
        return None if r is None else r[arm]['S']

    for hi, lo in ORDER:
        row = [f'R52_{hi:04d} > R52_{lo:04d}']
        for arm in ARMS_:
            a_, b_ = S(hi, arm), S(lo, arm)
            row.append(
                'FAIL (missing)'
                if a_ is None or b_ is None
                else f'{"PASS" if a_ > b_ else ("TIE" if a_ == b_ else "FAIL")} ({a_:.1f} v {b_:.1f})'
            )
        md.append('| ' + ' | '.join(row) + ' |')
    for nm in SHARP:
        md.append(
            f'| R52_{nm:04d} sharp (S >= 74) | '
            + ' | '.join(
                ('FAIL (missing)' if S(nm, x) is None else f'{"PASS" if S(nm, x) >= 74 else "FAIL"} ({S(nm, x):.1f})')
                for x in ARMS_
            )
            + ' |'
        )
    for nm in SOFT:
        md.append(
            f'| R52_{nm:04d} soft (S < 28) | '
            + ' | '.join(
                ('FAIL (missing)' if S(nm, x) is None else f'{"PASS" if S(nm, x) < 28 else "FAIL"} ({S(nm, x):.1f})')
                for x in ARMS_
            )
            + ' |'
        )
    md += ['', *[f'- {k}: {v}' for k, v in checks]]
    json.dump(table, open(a.out + '.json', 'w'))
    open(a.out, 'w').write('\n'.join(md))
    print('\n'.join(md))


if __name__ == '__main__':
    main()
