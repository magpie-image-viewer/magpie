#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Stage 1 of the probabilistic-score study: tables from the merged14 harness.
"""Runs the merged14 harness (arm 'jpeg' of 2026-10-20-et-eval.py: term set T8+td, JPEG box below ISO 1600, scene-held-out
stage A / stage B fits, V1 / V2 with the all-rows fit) and writes, as JSON, what the later stages need:

  frames[ck]  per burst: names, iso, set, scene, and per scored frame: file number, held-out u_hat (log2 px, merged14), Ln, the
              readings (fa_p, es_n50, x_E, sn_ref), EXIF from the file (iso, fnum, fl, exp_s, fd_mm), the pair-fit u (R only,
              HUMAN-derived) and u_geo (HUMAN-derived, stacks), the merged14 level index
  pairs       every decided AND cannot-tell pick of the owner (HUMAN): set, ck, a, b (frame positions), y (1 a sharper,
              0 b sharper, -1 cannot tell), iso, scene, kind
  conf        merged14 reference: m14 pair verdicts are recomputed by the callers from frames[].uhat

usage: prob-extract.py --scores S --picks-dir D --live D --frames-u F --rate-set F --ugeo F --out F"""

import argparse
import importlib.util
import json
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
os.environ.setdefault('MAGPIE_REPO', REPO)
os.environ.setdefault('M14_WEIGHT', 'sqrt')
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


EE = _load('eteval', os.path.join(HERE, '2026-10-20-et-eval.py'))
E, L = EE.E, EE.L
NAMES = EE.NAMES


def all_pairs(D, a):
    """like Data.recs but cannot-tell picks kept (y = -1)"""
    paths = {s: os.path.join(a.picks_dir, s, 'picks.csv') for s in ('H', 'R')}
    paths.update({s: os.path.join(a.live, f'{s}.csv') for s in ('C', 'P', 'V1', 'V2')})
    out = []
    for sname in E.EVAL_SETS:
        for (key, crop), g in E.V.read_picks(paths[sname], sname).items():
            ck = f'{sname}|{key}|{crop}'
            e = D.cache.get(ck)
            if not e:
                continue
            idx = {n: i for i, n in enumerate(e['names'])}
            for a_, b_, pick, kind in g['rows'].values():
                out.append(
                    dict(
                        set=sname,
                        ck=ck,
                        a=idx[a_],
                        b=idx[b_],
                        y={'L': 1, 'R': 0, 'T': -1}[pick],
                        iso=e['iso'] if e['iso'] is not None else -1,
                        scene=E.scene_of(sname, key),
                        kind=kind,
                    )
                )
    return out


def main():
    ap = argparse.ArgumentParser()
    for k in ('scores', 'picks-dir', 'live', 'frames-u', 'rate-set', 'ugeo', 'out'):
        ap.add_argument('--' + k, required=True)
    a = ap.parse_args()
    a.prune = None
    D = E.Data(a)
    rule = E.src_rule(EE.CUT, 'jpg')
    arm = E.Arm(D, NAMES, rule)
    U, S, FIT, _W = arm.loso()
    frames = {}
    for ck, e in D.cache.items():
        B = arm.B[ck]
        _uh, _ua, _e, _S, lv, _c = B.levels(FIT[0], FIT[1]) if B.n else (None,) * 6
        it = D.item_of.get(ck)
        ug = (D.ugeo.get(ck) or {}).get('u', {})
        rows = []
        for j, k in enumerate(B.idx):
            fr = e['frames'][k]
            nm = e['names'][k]
            d = B.d[j]
            num = re.findall(r'\d+', nm)
            fu = D.fu.get((it, nm)) if it is not None else None
            rows.append(
                dict(
                    k=k,
                    name=nm,
                    num=int(num[-1]) if num else k,
                    uhat=U[ck][k],
                    Ln=float(B.L[j]),
                    fa_p=d.get('fa_p'),
                    es_n50=d.get('es_n50'),
                    x_E=d.get('x_E'),
                    sn_ref=d.get('sn_ref'),
                    airy=d.get('airy'),
                    exif=fr.get('exif'),
                    fu=None if fu is None else list(fu),
                    ugeo=ug.get(nm),
                    level=int(lv[j]) if lv is not None else None,
                )
            )
        frames[ck] = dict(
            iso=e['iso'],
            set=ck.split('|')[0],
            scene=D.scene_ck[ck],
            rows=rows,
            n_cached=len(e['names']),
        )
    pairs = all_pairs(D, a)
    json.dump(dict(frames=frames, pairs=pairs, names=list(NAMES)), open(a.out, 'w'))
    n_t = sum(p['y'] == -1 for p in pairs)
    print(
        f'bursts {len(frames)}, scored frames {sum(len(f["rows"]) for f in frames.values())}, pairs {len(pairs)} ({n_t} cannot-tell)'
    )
    # the merged14 stage-A scores per frame, for the cross-stack table of stage 3
    json.dump({ck: [None if x is None else list(x) for x in s] for ck, s in S.items()}, open(a.out + '.S.json', 'w'))
    np.save(a.out + '.w.npy', np.array(FIT[0]))


if __name__ == '__main__':
    main()
