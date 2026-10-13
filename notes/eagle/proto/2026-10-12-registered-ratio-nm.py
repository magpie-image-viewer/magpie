# PROTOTYPE, not runtime code. eagle, 2026-10-12. numpy only. Read only on every CR3. HUMAN grades (near-miss, v2).
"""Registered Spectral Ratio inside the near-miss bursts: every frame against every other frame of its burst on the
AF-box patch (the camera's box follows the subject, so the box centre is a proxy for 'the same part'), all pairs whose
registration NCC >= NCC_MIN. Frame softness = mean over its measured partners of the signed relative disc
(D of this frame relative to the partner minus D of the partner relative to this frame). No reference frame is chosen,
so no machine reading enters. Within-burst binary pair accuracy (sharp vs not sharp, human v2 grades) against merged11.
Usage: py.sh 2026-10-12-registered-ratio-nm.py AF_NM_DIR STRICT_Z.npz OUT.json"""

import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


RR = load('rr', '2026-10-12-registered-ratio.py')
ST = load('st', '2026-10-12-b46-strictness.py')
EV = load('ev', '2026-10-12-sharpest-region-eval.py')
NCC_MIN = 0.8
N = 192  # patch side, half px (384 sensor px)


def main():
    af_nm, strict, out = sys.argv[1], sys.argv[2], sys.argv[3]
    import pandas as pd

    df = pd.read_csv(os.path.join(af_nm, 'frames.csv'), low_memory=False)
    rv = os.path.realpath(os.path.join(af_nm, '..', '..', 'rate-viewer', 'raws'))
    box = {}
    for r in df.to_dict('records'):
        box[os.path.realpath(os.path.join(rv, str(r['dir']), str(r['file'])))] = str(r['af_boxes'])
    NM = ST.near_miss(af_nm)
    Z = np.load(strict, allow_pickle=True)
    m11 = np.asarray(Z['zNM_base'], float)
    paths = [r['path'] for r in NM]
    grp = np.array([r['burst'] for r in NM])
    y = np.array([1 if r['g'] == 3 else 0 for r in NM])
    soft = np.full(len(NM), np.nan)
    npart = np.zeros(len(NM), int)
    for g in np.unique(grp):
        idx = np.flatnonzero(grp == g)
        P, off2 = {}, None
        for i in idx:
            b = [int(v) for v in box[paths[i]].split(';')[0].split(',')]
            cx, cy = (b[0] + b[2]) // 2, (b[1] + b[3]) // 2
            pb = (cx - N, cy - N, cx + N, cy + N)  # JPEG px, N half px = 2N sensor px wide
            try:
                P[i], off2, _ = RR.planes_of_patch(paths[i], pb, pad=96)
            except Exception as e:  # noqa: BLE001
                print('skip', paths[i], e, flush=True)
        S = {i: [] for i in P}
        for a in P:
            for b in P:
                if a >= b:
                    continue
                A, B = P[a], P[b]
                h = min(A['G1'].shape[0], B['G1'].shape[0]) & ~1
                w = min(A['G1'].shape[1], B['G1'].shape[1]) & ~1
                dy, dx, ncc = RR.register(A['G1'][:h, :w], B['G1'][:h, :w])
                if ncc < NCC_MIN:
                    continue
                c0, c1 = (h - N) // 2, (w - N) // 2
                if not (0 <= c0 + dy and c0 + dy + N <= h and 0 <= c1 + dx and c1 + dx + N <= w):
                    continue
                ca = RR.cross_radial(A['G1'][c0 : c0 + N, c1 : c1 + N], A['G2'][c0 : c0 + N, c1 : c1 + N], off2)
                cb = RR.cross_radial(
                    B['G1'][c0 + dy : c0 + dy + N, c1 + dx : c1 + dx + N],
                    B['G2'][c0 + dy : c0 + dy + N, c1 + dx : c1 + dx + N],
                    off2,
                )
                rb = RR.fit_relative_disc(ca[0], cb[1], cb[2], ca[1], ca[2])  # b relative to a
                ra = RR.fit_relative_disc(ca[0], ca[1], ca[2], cb[1], cb[2])  # a relative to b
                if rb is None or ra is None:
                    continue
                d = rb['D'] - ra['D']  # > 0: b softer than a
                S[b].append(d)
                S[a].append(-d)
        for i, v in S.items():
            if v:
                soft[i] = float(np.mean(v))
                npart[i] = len(v)
        print(g, 'frames', len(idx), 'measured', int(np.sum(np.isfinite(soft[idx]))), flush=True)
    score = -soft
    rows = np.isfinite(score)
    res = {}
    for name, s in (('rsr', score), ('m11', m11)):
        per = EV.pairs_acc(np.nan_to_num(s, nan=-99), y, grp, rows)
        res[name] = EV.acc_ci(per)
        print(name, 'pair acc %.3f [%.3f, %.3f] pairs %d' % res[name])
    pa = EV.pairs_acc(np.nan_to_num(score, nan=-99), y, grp, rows)
    pb = EV.pairs_acc(m11, y, grp, rows)
    d = EV.paired(pa, pb)
    print('rsr - m11 on the same rows %+.3f [%+.3f, %+.3f]' % d)
    print('coverage', float(rows.mean()), 'median partners', float(np.median(npart[rows])) if rows.any() else 0)
    for gname, gv in ((3, 'sharp'), (2, 'slight'), (1, 'soft')):
        v = soft[(np.array([r['g'] for r in NM]) == gname) & rows]
        if len(v):
            print(
                f'  softness (mean signed D, px) {gv}: median {np.median(v):+.2f} [{np.percentile(v, 25):+.2f}, {np.percentile(v, 75):+.2f}] n {len(v)}'
            )
    json.dump(dict(paths=paths, soft=soft.tolist(), npart=npart.tolist(), res=res, paired=d), open(out, 'w'))


if __name__ == '__main__':
    main()
