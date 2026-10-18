#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Parity of the runtime merged12n (field/merged.py, field/rawgate.py sn_ref_of) with eagle's black-strip prototype.

usage: python tools/check_merged12_parity.py [<scores.json> [<pairs.json> [<frames_u.csv>]]]

The prototype is notes/eagle/proto/2026-10-18-blackstrip-eval.py (variant V4: the Ln input is sn_ref, the stage B refitted on the
R frames with a pair-fit u). The inputs are its scratch files: the cached crop frames (scores.json of the disagree scratch
folder), the collector's per-frame measurements (pairs.json: white, black, a, b, sn_pred) and the pair-fit u of the R frames
(frames_u.csv); each defaults to its place under ../magpie-data/_scratch beside the repository. Three checks, all bit-level:
(1) rawgate.sn_ref_of on the collector's a, b_G and (white - black_G1) equals the prototype's sn_ref (calibrated by the
prototype's own calib over every measured frame; the runtime's SN_REF_FRAC and SN_REF_K must be those two numbers);
(2) the stage B refit of the prototype (least squares over the R rows with the prototype's V4 inputs) gives merged.STAGE_B and
K_SLOPE (to 1e-9; the runtime keeps the full-precision numbers of that fit);
(3) merged.burst_explain over every cached burst, with the prototype's sn_ref as the noise input, gives the prototype's u_hat
(uhat_burst with the refitted coefficients) to below 1e-9, and the same level for every frame of a burst."""

import importlib.util
import json
import math
import os
import sys

import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, REPO)
from field import merged, rawgate  # noqa: E402

SCRATCH = os.path.join(os.path.dirname(REPO), 'magpie-data', '_scratch')
DEFAULTS = (
    os.path.join(SCRATCH, 'disagree-2026-10-18', 'scores.json'),
    os.path.join(SCRATCH, 'rawnoise-blackstrip', 'pairs.json'),
    os.path.join(SCRATCH, 'r1-weights', 'frames_u.csv'),
)
TOL = 1e-9  # largest accepted difference of a coefficient or u_hat (log2 sensor px)


def load_proto():
    """eagle's evaluation prototype as a module (it imports the pair validator and field.merged)"""
    f = os.path.join(REPO, 'notes', 'eagle', 'proto', '2026-10-18-blackstrip-eval.py')
    spec = importlib.util.spec_from_file_location('blackstrip_eval', f)
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    return ev


def main():
    paths = [sys.argv[1 + i] if len(sys.argv) > 1 + i else DEFAULTS[i] for i in range(3)]
    ev = load_proto()
    cache = json.load(open(paths[0]))
    meas = json.load(open(paths[1]))
    allm = [m for b in meas.values() for m in b.values()]
    f_ref, k_cal = ev.calib(allm)
    ok = True

    # (1) sn_ref of every measured frame
    d1 = n1 = miss = 0.0
    for m in allm:
        want = ev.sn_ref(m, f_ref, k_cal)
        got = rawgate.sn_ref_of(
            m.get('a'), m['b'][1] if 'b' in m else None, (m['white'] - m['black'][1]) if 'white' in m else None
        )
        if want is None or not math.isfinite(got):
            miss += (want is None) != (not math.isfinite(got))
            continue
        d1, n1 = max(d1, abs(got - want)), n1 + 1
    c1 = abs(rawgate.SN_REF_FRAC - f_ref) + abs(rawgate.SN_REF_K - k_cal)
    print(
        f'sn_ref: {int(n1)} frames; max |runtime - proto| {d1:.3g}; calibration |d(f_ref)| + |d(K)| {c1:.3g}; one-sided missing {int(miss)}'
    )
    ok &= d1 == 0.0 and c1 < TOL and miss == 0

    # (2) stage B refit with the prototype's V4 inputs
    import csv

    fu = {r['frame']: (float(r['u_log2']), float(r['se_log2'])) for r in csv.DictReader(open(paths[2]))}
    bursts = {}
    for ck, e in cache.items():
        if ck in meas:
            fe = [ev.feat(f) for f in e['frames']]
            ms = [meas[ck].get(n) for n in e['names']]
            vals = ev.variant_values(fe, ms, 'V4 sn_ref', f_ref, k_cal)
            bursts[ck] = (e, [dict(f, sn_ref=x) for f, x in zip(fe, vals)])
    rows = []
    for ck, (e, fv) in bursts.items():
        if ck.startswith('R|'):
            _u, X = ev.uhat_burst(fv, ev.SHIP_B)
            rows += [
                (X[i], fu[n][0]) for i, n in enumerate(e['names']) if n in fu and fu[n][1] < 1.0 and X[i] is not None
            ]
    Xm, u = np.array([r[0] for r in rows]), np.array([r[1] for r in rows])
    cB = np.linalg.lstsq(Xm, u, rcond=None)[0]
    run_b = np.array([merged.STAGE_B[i] for i in (0, 1, 2, 4, 5)])
    d2 = float(np.max(np.abs(cB - run_b)))
    # s (leave-one-burst-out residual sd) of the same fit, against K_SLOPE
    bk = np.array(
        [
            ck
            for ck, (e, fv) in bursts.items()
            if ck.startswith('R|')
            for i, n in enumerate(e['names'])
            if n in fu and fu[n][1] < 1.0 and ev.uhat_burst(fv, ev.SHIP_B)[1][i] is not None
        ]
    )
    uh = np.zeros(len(u))
    for b in np.unique(bk):
        tr = bk != b
        uh[bk == b] = Xm[bk == b] @ np.linalg.lstsq(Xm[tr], u[tr], rcond=None)[0]
    s = float(np.sqrt(np.mean((uh - u) ** 2)))
    d2k = abs(math.pi / (math.sqrt(3) * s) - merged.K_SLOPE)
    print(f'stage B: {len(u)} rows; max |coef - STAGE_B| {d2:.3g}; |k - K_SLOPE| {d2k:.3g}')
    ok &= d2 < TOL and d2k < TOL

    # (3) u_hat and levels of every cached burst
    du = bad = n3 = 0
    for ck, (e, fv) in bursts.items():
        want, _X = ev.uhat_burst(fv, cB)
        res = merged.burst_explain(fv)
        for w, r in zip(want, res):
            if w is None or r is None or r.get('uhat') is None:
                bad += (w is None) != (r is None or r.get('uhat') is None)
                continue
            du, n3 = max(du, abs(r['uhat'] - w)), n3 + 1
    print(f'u_hat: {n3} frames in {len(bursts)} bursts; max |runtime - proto| {du:.3g}; one-sided missing {bad}')
    ok &= du < TOL and bad == 0 and n3 > 0
    print('OK' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
