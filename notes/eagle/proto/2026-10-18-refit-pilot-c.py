#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). Absolute-level pilot on the focus stacks (sets H and C).
"""Per-frame blur u = log2 D (sensor px) from the owner's own picks and the anchor pairs of each burst (the runtime pair
fit: field/pairs.fit_bt + anchor_scale_d0, through the R1 prototype's replay / solve), then: how well does each score place
frames ACROSS bursts on that px scale (HUMAN labels; no agent label).

Scores: shipped logit_crop; the two-part score of part B (burst median of the shipped base logit + the burst-centred F4
term, weights from the pair fit of part A on all sets); a calibration u ~ c0 + c . score + c_L Ln, leave one SCENE out.
Report: Spearman(u_hat, u) with a scene bootstrap, and the sharp-level purity / reach at D < 3 px (the owner's sharp /
slight line, 2026-10-14) for the shipped cut p_crop >= 0.82 and for u_hat < log2 3.
"""

import csv
import importlib.util
import json
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


A = _load('pilot', '2026-10-18-refit-pilot.py')
B = _load('pilotb', '2026-10-18-refit-pilot-b.py')
R1 = _load('r1', '2026-10-13-r1-weights.py')


def frame_u(sname):
    """{(key, frame name): (u, se)} for the bursts of one set (owner exclusions applied)"""
    rows = list(csv.DictReader(open(os.path.join(A.S, sname, 'picks.csv'), newline='', encoding='utf-8')))
    cache = json.load(open(os.path.join(A.S, 'val', 'scores.json')))
    out = {}
    for ck, e in cache.items():
        s, key, crop = ck.split('|')
        if s != sname or A.excluded(sname, key):
            continue
        rs = [r for r in rows if r['burst'] == key]
        rp = R1.replay(rs, key, e['names'])
        if rp is None:
            continue
        sol = R1.solve(rp, len(e['names']))
        if sol['u'] is None:
            continue
        for n, uu, se, c in zip(e['names'], sol['u'], sol['se'], sol['cnt']):
            if c > 0:
                out[(ck, n)] = (float(uu), float(se))
    return out, cache


def main():
    recs, _ = A.load()
    dec = [r for r in recs if r['y'] is not None]
    _d, wH = B.hybrid(dec, B.F4, 1.0)
    wH = wH[:-1]
    for sets in (('H',), ('C',), ('H', 'C')):
        fr = []
        for sname in sets:
            fu, cache = frame_u(sname)
            for ck, e in cache.items():
                if not ck.startswith(sname + '|'):
                    continue
                okf = [f for f in e['frames'] if A.num(f.get('logit_base')) is not None]
                if not okf:
                    continue
                medb = float(np.median([f['logit_base'] for f in okf]))
                rel = [B.strength(f, B.F4, wH) for f in okf]
                medr = float(np.median(rel))
                sc, _t = A.scene_of(sname, ck.split('|')[1])
                for n, f in zip(e['names'], e['frames']):
                    if (ck, n) not in fu or A.num(f.get('logit_crop')) is None:
                        continue
                    u, se = fu[(ck, n)]
                    if se >= 1.0:
                        continue
                    fr.append(
                        dict(
                            u=u,
                            scene=sc,
                            ln=A.frame_feats(f)['Ln'],
                            ship=f['logit_crop'],
                            p=f.get('p_crop') or 0,
                            medb=medb,
                            rel=B.strength(f, B.F4, wH) - medr,
                            iso=e['iso'],
                        )
                    )
        if not fr:
            continue
        u = np.array([x['u'] for x in fr])
        scn = np.array([x['scene'] for x in fr])
        ln = np.array([x['ln'] for x in fr])
        sharp = u < math.log2(3.0)
        print(
            f'\n## {"+".join(sets)}: {len(fr)} frames with u (se < 1 log2), {len(set(scn))} scenes; D < 3 px: {sharp.sum()}'
        )
        call = np.array([x['p'] for x in fr]) >= 0.82
        print(
            f'  shipped cut p_crop >= 0.82: {call.sum()} called sharp, purity {sharp[call].mean() if call.any() else float("nan"):.3f}, '
            f'reach {call[sharp].mean() if sharp.any() else float("nan"):.3f}'
        )
        for lab, S2 in (
            ('shipped logit_crop', np.array([[x['ship']] for x in fr])),
            ('two-part (burst-median base, centred F4)', np.array([[x['medb'], x['rel']] for x in fr])),
            ('centred F4 term only', np.array([[x['rel']] for x in fr])),
        ):
            uh = np.zeros(len(u))
            for s in np.unique(scn):
                tr, te = scn != s, scn == s
                X = np.concatenate([np.ones((tr.sum(), 1)), S2[tr], ln[tr, None]], 1)
                c = np.linalg.lstsq(X, u[tr], rcond=None)[0]
                uh[te] = np.concatenate([np.ones((te.sum(), 1)), S2[te], ln[te, None]], 1) @ c
            rho = B.spearman(uh, u)
            rng = np.random.default_rng(5)
            us = np.unique(scn)
            rr = []
            for _ in range(1000):
                pick = rng.choice(us, len(us))
                sel = np.concatenate([np.where(scn == q)[0] for q in pick])
                rr.append(B.spearman(uh[sel], u[sel]))
            c2 = uh < math.log2(3.0)
            print(
                f'  {lab}: LOSO Spearman {rho:.3f} [{np.percentile(rr, 2.5):.3f}, {np.percentile(rr, 97.5):.3f}], rmse '
                f'{np.sqrt(np.mean((uh - u) ** 2)):.2f} log2; u_hat < log2 3: {c2.sum()} called, purity '
                f'{sharp[c2].mean() if c2.any() else float("nan"):.3f}, reach {c2[sharp].mean() if sharp.any() else float("nan"):.3f}'
            )


if __name__ == '__main__':
    main()
