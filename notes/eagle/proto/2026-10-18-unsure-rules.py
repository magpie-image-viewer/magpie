#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). Candidate rules for the merged12 'unsure' (can't judge) state.
"""Unsure = the score cannot judge the frame (not a sharpness band). Candidate flags per frame:
  U1 errored      no RAW reading (rb_sn missing: decode failure, no box, no noise line)
  U2 disagree(X)  Edges and Detail parts of the burst-centred term C disagree: |du_E - du_D| > X log2 px, du = -b_C x C_part
                  (b_C = stage-B slope of C), C_E from z_fa_p, z_fa_tile75, z_x_E (+ Ln x) and les (+ Ln x), C_D from xrel,
                  bl (+ Ln x bl); needs Green Detail / Band Ladder (pair crops, not the validation AF box)
  U5 flat         no edge tile (fa_tile75 missing) and no Green Detail above the noise (gd_z <= 0 or missing)
  U6 overnoise    rb_sn above the stage-B range (23.2)
  U7 noedge       fa_tile75 missing (today's No-Edge Rule), for comparison
Per rule: flagged share per ISO band (pair-set frames: judged crop; validation set: AF box where computable); on the owner's
pairs (HUMAN) with at least one flagged frame: merged12 LOSO agreement and the owner's cannot-tell share, against the
unflagged pairs. An honest flag: agreement near chance and / or a high cannot-tell share. Env REFIT_SCRATCH."""

import importlib.util
import json
import os
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


A = _load('pilot', '2026-10-18-refit-pilot.py')
M12 = _load('m12', '2026-10-18-merged12-fit.py')
S = A.S
CO = json.load(open(os.path.join(S, 'merged12_coef.json')))
W = np.array([CO['w_stageA'][n] for n in M12.PHI])
B_C = CO['stageB_coef'][2]
EDGE_IDX = [i for i, n in enumerate(M12.PHI) if any(k in n for k in ('fa_p', 'fa_tile75', 'x_E', 'les'))]
DET_IDX = [i for i, n in enumerate(M12.PHI) if any(k in n for k in ('xrel', 'bl'))]


def parts(frames):
    """per frame (du_E, du_D) of one burst: the Edges / Detail parts of C, in log2 px (stage-B slope)"""
    P = np.array([M12.phi(f) for f in frames])
    med = np.nanmedian(np.where(np.isfinite(P), P, np.nan), 0)
    D = np.nan_to_num(np.where(np.isfinite(P), P - med, 0.0))
    cE = D[:, EDGE_IDX] @ W[EDGE_IDX]
    cD = D[:, DET_IDX] @ W[DET_IDX]
    return -B_C * cE, -B_C * cD


def flags_of(f, duE=None, duD=None, X=1.0):
    sn = A.num(f.get('rb_sn'))
    ne = A.num(f.get('fa_tile75')) is None
    g = A.num(f.get('gd_z'))
    return dict(
        U1=sn is None,
        U2=duE is not None and abs(duE - duD) > X,
        U5=ne and (g is None or g <= 0),
        U6=sn is not None and sn > 23.2,
        U7=ne,
    )


def main():
    import warnings

    warnings.simplefilter('ignore')
    cache = {}
    for f in ('val/scores.json', 'valR/scores.json'):
        cache.update(json.load(open(os.path.join(S, f))))
    for X in (0.5, 1.0, 1.5):
        fl = {}
        for ck, e in cache.items():
            duE, duD = parts(e['frames'])
            for n, f, a, b in zip(e['names'], e['frames'], duE, duD):
                fl[(ck, n)] = (e['iso'], ck.split('|')[0], flags_of(f, a, b, X))
        print(f'\n## pair-set frames (judged crop), U2 threshold X = {X} log2 px: flagged share %')
        for rule in ('U1', 'U2', 'U5', 'U6', 'U7'):
            cells = []
            for bn, lo, hi in A.BANDS:
                v = [x[2][rule] for x in fl.values() if x[0] is not None and lo <= x[0] < hi]
                cells.append(f'ISO {bn} {100 * np.mean(v):.1f} (n {len(v)})')
            vR = [x[2][rule] for x in fl.values() if x[1] == 'R']
            print(f'  {rule}: ' + '; '.join(cells) + f'; set R {100 * np.mean(vR):.1f}')
        if X != 1.0:
            continue
        # pairs
        recs, _ = A.load()
        dec = [r for r in recs if r['y'] is not None]
        v = A.agree(dec, A.loso(dec, M12.PHI, 1.0))
        name_of = {}
        for ck, e in cache.items():
            for n, f in zip(e['names'], e['frames']):
                name_of[(ck.split('|')[1], json.dumps(f, sort_keys=True))] = (ck, n)

        def fpair(r, rule):
            out = []
            for f in (r['fa'], r['fb']):
                k = name_of.get((r['key'], json.dumps(f, sort_keys=True)))
                out.append(bool(k and fl[k][2][rule]))
            return any(out)

        print('\n## owner pairs (human) with a flagged frame: merged12 LOSO agreement and cannot-tell share')
        for rule in ('U2', 'U5', 'U6', 'U7'):
            m = np.array([fpair(r, rule) for r in dec])
            mt = [fpair(r, rule) for r in recs]
            t_f = np.mean([r['y'] is None for r, k in zip(recs, mt) if k]) if any(mt) else float('nan')
            t_u = np.mean([r['y'] is None for r, k in zip(recs, mt) if not k])
            rf = A.boot(A.sub(dec, m), v[m]) if m.any() else None
            ru = A.boot(A.sub(dec, ~m), v[~m])
            print(
                f'  {rule}: flagged pairs {m.sum()} agreement {A.fmt(rf)}, cannot-tell {100 * t_f:.1f} %; unflagged {A.fmt(ru)}, '
                f'cannot-tell {100 * t_u:.1f} %'
            )
    # validation set AF box: U1, U5 (gd missing there: U5 = noedge), U6, U7
    vr = json.load(open(os.path.join(S, 'valset', 'afbox3.json')))
    print(
        '\n## validation set (AF box, 697 frames): flagged share % (U5 = noedge here: no Green Detail on the AF box pass)'
    )
    for rule in ('U1', 'U6', 'U7'):
        cells = []
        for bn, lo, hi in A.BANDS:
            vv = [flags_of(r)[rule] for r in vr.values() if 'err' not in r and r.get('iso') and lo <= r['iso'] < hi]
            cells.append(f'ISO {bn} {100 * np.mean(vv):.1f} (n {len(vv)})')
        print(f'  {rule}: ' + '; '.join(cells))
    print(f'  errored (scoring error): {sum("err" in r for r in vr.values())} of {len(vr)}')


if __name__ == '__main__':
    main()
