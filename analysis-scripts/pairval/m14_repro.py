#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""reproduction check 2026-10-19 -- the runtime merged14 against eagle's prototype, frame by frame, on the owner's pair crops.

For each chosen burst of the pick sets the same frames are scored twice on the same judged 480 px crop:
  runtime   field/pairscore.score_burst (track.measure on the crop, rawgate.merged_inputs, merged.burst_explain): the columns
            uabs_crop, e_crop, s_crop and level_crop that Gap Pairs stores;
  prototype notes/eagle/proto/2026-10-19-m14-score.py (--lite readings: RAW Box, JPEG box, raw_td, noise line) formed into terms
            by 2026-10-19-m14-lib.py (the two-stage model over the 12 terms, the JPEG box inputs below ISO 1600) and
            2026-10-19-m14-eval.py (td_terms), with the constants of field/merged.py (STAGE_A, STAGE_B).
Both sides read the raws themselves, so the check covers the readings, the inputs plumbing (the JPEG box below EXIF ISO 1600,
the Detail SNR terms from the frame's noise line) and the model arithmetic. Prints the largest |difference| of u_abs, e and S,
the level mismatches, the frame count per set and per ISO band, and every frame above --tol. No labels are read: the picks files
are read only for their burst keys, crops and registration (validate.read_picks).

usage: python analysis-scripts/pairval/m14_repro.py --set H=picks.csv [--set C=...] --root DIR [--root DIR ...] [--per-set 4]
           [--low-iso 3] [--tol 1e-6] [--out repro.json]

Prototype code, throwaway in the sense of the project's research-tool rule.

RECORD ONLY since merged33 (2026-10-27, owner: "Alright, retire the JPEG path."): the runtime has no JPEG Box Switch any
more (merged.JPEG_ISO_MAX are removed), so this script cannot run on main; main() says so and exits. To rerun it, check out
ff16856 (merged32), the last commit with the switch."""

import argparse
import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)
PROTO = os.path.join(REPO, 'notes', 'eagle', 'proto')
import validate as V  # noqa: E402

from field import merged, pairscore  # noqa: E402


def load(name, fn):
    """a prototype module of notes/eagle/proto by its file name"""
    spec = importlib.util.spec_from_file_location(name, os.path.join(PROTO, fn))
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


def proto_scores(P, paths, crop, reg, iso):
    """the prototype's per-frame (u_hat, u_abs, e, S, level) of one burst, indexed by position in the burst (None where a frame
    is not scored): its cached readings formed into the merged14 terms, the JPEG box inputs below ISO 1600"""
    SC, L, EV = P
    fr = SC.score_burst(paths, crop, reg, True)
    src = 'jpg' if iso is not None and iso < merged.JPEG_ISO_MAX else 'raw'
    B = L.Burst(fr, list(merged.PHI), src, EV.extra_of)
    w = np.array(merged.STAGE_A, float)
    b = np.array([merged.STAGE_B[i] for i in (0, 1, 2, 4, 5)], float)
    out = [None] * len(paths)
    if not B.n:
        return out
    uh, ua, e, S, lv, _c = B.levels(w, b)
    for i, k in enumerate(B.idx):
        out[k] = dict(
            uhat=float(uh[i]), u_abs=float(ua[i]), e=float(e[i]), S=float(S[i]), level=merged.LEVELS[int(lv[i])]
        )
    return out


def main():
    from field import merged

    if not hasattr(merged, 'JPEG_ISO_MAX'):  # retired with merged33: record only
        sys.exit(
            'm14_repro.py: record only; the JPEG Box Switch it checks was retired in merged33 (run it at ff16856, merged32)'
        )
    ap = argparse.ArgumentParser()
    ap.add_argument(
        '--set', action='append', default=[], help='NAME=picks.csv (a copy of the owner picks, read for bursts only)'
    )
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--per-set', type=int, default=4, help='bursts taken per set')
    ap.add_argument(
        '--low-iso', type=int, default=3, help='at least this many bursts below EXIF ISO 1600 over all sets'
    )
    ap.add_argument('--tol', type=float, default=1e-6)
    ap.add_argument('--out')
    a = ap.parse_args()
    P = (
        load('m14score', '2026-10-19-m14-score.py'),
        load('m14lib', '2026-10-19-m14-lib.py'),
        load('m14eval', '2026-10-19-m14-eval.py'),
    )
    chosen, nlow = [], 0
    for spec in a.set:
        sname, path = spec.split('=', 1)
        taken = 0
        rest = []
        for (key, crop), g in V.read_picks(path, sname).items():
            paths = [V.find(a.root, key, n, sname) for n in g['names']]
            if any(p is None for p in paths):
                continue
            try:
                iso = pairscore.frame_row(paths[0])[0].get('iso')
            except Exception:
                continue
            item = (sname, key, crop, g, paths, iso)
            if iso is not None and iso < merged.JPEG_ISO_MAX and nlow < a.low_iso:
                chosen.append(item)
                nlow += 1
                taken += 1
            else:
                rest.append(item)
        for item in rest:  # the rest of the set: the first bursts in the file's order
            if taken >= a.per_set:
                break
            chosen.append(item)
            taken += 1
    rows, dmax, mism = [], dict(u_abs=0.0, e=0.0, S=0.0), 0
    for sname, key, crop, g, paths, iso in chosen:
        names = g['names']
        reg = [g['reg'][n] for n in names]
        rt = pairscore.score_burst(paths, crop, reg, [True] * len(names))['frames']
        pr = proto_scores(P, paths, crop, reg, iso)
        nf = 0
        for k, (r, p) in enumerate(zip(rt, pr)):
            if r.get('uabs_crop') is None or p is None:
                if (r.get('uabs_crop') is None) != (p is None):
                    rows.append(dict(set=sname, key=key, frame=names[k], iso=iso, note='scored on one side only'))
                continue
            d = dict(u_abs=abs(r['uabs_crop'] - p['u_abs']), e=abs(r['e_crop'] - p['e']), S=abs(r['s_crop'] - p['S']))
            same = r['level_crop'] == p['level']
            mism += not same
            nf += 1
            for kk in dmax:
                dmax[kk] = max(dmax[kk], d[kk])
            rows.append(
                dict(set=sname, key=key, frame=names[k], iso=iso, box_src=r.get('box_src'), same_level=same, **d)
            )
        print(f'{sname} {key} iso {iso}: {nf} frames compared', flush=True)
    cmp = [r for r in rows if 'u_abs' in r]
    print(f'\nframes compared {len(cmp)}; level mismatches {mism}')
    for sname in sorted({r['set'] for r in cmp}):
        sub = [r for r in cmp if r['set'] == sname]
        lo = [r for r in sub if r['iso'] is not None and r['iso'] < merged.JPEG_ISO_MAX]
        print(
            f'  {sname}: {len(sub)} frames, {len(lo)} below ISO {merged.JPEG_ISO_MAX}, box_src jpeg {sum(r["box_src"] == "jpeg" for r in sub)}'
        )
    print('max |d|: ' + ', '.join(f'{k} {v:.3g}' for k, v in dmax.items()))
    bad = [r for r in rows if 'note' in r or max(r.get('u_abs', 0), r.get('e', 0), r.get('S', 0)) > a.tol]
    print(f'frames above tol {a.tol:g} or scored on one side only: {len(bad)}')
    for r in bad:
        print('  ', r)
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump(rows, f)
    sys.exit(0 if not bad and not mism and math.isfinite(sum(dmax.values())) else 1)


if __name__ == '__main__':
    main()
