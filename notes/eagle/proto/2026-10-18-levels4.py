#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). merged12 four-level calibration: sharp / likely / soft / very soft.
"""Levels from the merged12 score (stage A + stage B, coefficients in <scratch>/merged12_coef.json written by
2026-10-18-merged12-fit.py). Env REFIT_SCRATCH.

u_hat = stage-B predicted blur, log2 sensor px of the frame's own camera. Two rules, the frame gets the WORSE of the two:
  relative (the owner's rule, 2026-10-18: the top frame of a burst is sharp, the next ones within a margin too):
      du = u_hat - min over the burst of u_hat;  sharp du <= d1, likely <= d2, soft <= d3, else very soft
  absolute caps (the guard: a burst where the AF missed every frame must not get a sharp frame), in px of the frame's own
      sensor with the diffraction floor of its own aperture: cap_k = hypot(L_k, airy), L = (3, 6, 12) px for sharp / likely /
      soft; airy = 0.958 um x N / pitch (the R1 prototype's equal-disc diameter, 2.18 px at f/10 on 4.39 um).
      pitch = FocalPlaneDiagonal / hypot(width, height) from EXIF.
  no edge tile or noise above the stage-B range (rb_sn > p98 of the stage-B rows): ranked, level at most likely.
d1..d3 are tuned once, on the validation set (a field shoot), for the owner's target shares 5 / 15 / 35 / 45 %; then fixed.
Owner-assumption labels (NOT judgements): the same rules applied to the owner's pair-fit u of the set-R frames."""

import csv
import importlib.util
import json
import math
import os
from collections import Counter, defaultdict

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
CB = np.array(CO['stageB_coef'])
L_CAPS = (3.0, 6.0, 12.0)
LEVELS = ('sharp', 'likely', 'soft', 'verysoft')
TARGET = np.array([0.05, 0.15, 0.35, 0.45])
SN_MAX = 23.23  # p98 of rb_sn of the stage-B rows (merged12-fit output)


def airy_px(fnum, pitch_um):
    return 0.958 * float(fnum) / pitch_um if fnum and pitch_um else 0.0


def pitch_of(f):
    try:
        return float(f['sensor_diag']) * 1000.0 / math.hypot(float(f['img_w']), float(f['img_h']))
    except (TypeError, ValueError, KeyError):
        return None


_UH = {}


def burst_uhat(frames):
    """u_hat per frame of one burst (None where there is no RAW reading); memoised on the list object"""
    key = id(frames)
    if key in _UH and _UH[key][0] is frames:
        return _UH[key][1]
    _UH[key] = (frames, _burst_uhat(frames))
    return _UH[key][1]


def _burst_uhat(frames):
    C = M12.centred(frames, W)
    out = []
    for f, c in zip(frames, C):
        if A.num(f.get('rb_sn')) is None:
            out.append(None)
            continue
        ff = A.frame_feats(f)
        x = np.array([1.0, ff['Ln'], c, ff['z_fa_p'], ff['z_fa_tile75'], ff['z_x_E'], ff['les'] or 0.0])
        out.append(float(x @ CB))
    return out


def level_of(du, u, airy, d, capped=False):
    rel = 0 if du <= d[0] else (1 if du <= d[1] else (2 if du <= d[2] else 3))
    D = 2**u
    ab = (
        0
        if D <= math.hypot(L_CAPS[0], airy)
        else (1 if D <= math.hypot(L_CAPS[1], airy) else (2 if D <= math.hypot(L_CAPS[2], airy) else 3))
    )
    lv = max(rel, ab)
    if capped:
        lv = max(lv, 1)
    return lv


def levels(bursts, d):
    """bursts: list of (frames, airy per frame) -> list of (iso, level index or 'withheld')"""
    out = []
    for frames, airys in bursts:
        uh = burst_uhat(frames)
        ok = [x for x in uh if x is not None]
        if not ok:
            out += [(f.get('iso'), 'withheld') for f in frames]
            continue
        best = min(ok)
        for f, x, ai in zip(frames, uh, airys):
            if x is None:
                out.append((f.get('iso'), 'withheld'))
                continue
            capped = A.num(f.get('fa_tile75')) is None or (A.num(f.get('rb_sn')) or 0) > SN_MAX
            out.append((f.get('iso'), level_of(x - best, x, ai, d, capped)))
    return out


def shares(lv):
    c = Counter(lv)
    n = max(len(lv), 1)
    return [c[i] / n for i in range(4)] + [c['withheld'] / n]


def fmt(sh):
    return ' / '.join(f'{100 * x:.1f}' for x in sh)


def report(name, bursts, d):
    lv = levels(bursts, d)
    print(
        f'  {name} ({len(lv)} frames): sharp / likely / soft / very soft / withheld % = {fmt(shares([l for _, l in lv]))}'
    )
    for bn, lo, hi in A.BANDS:
        sub = [l for iso, l in lv if iso is not None and lo <= iso < hi]
        if sub:
            print(f'     ISO {bn} ({len(sub)}): {fmt(shares(sub))}')
    return lv


def main():
    # validation set (reference field shoot), AF box, bursts = folders; no Green Detail / Band Ladder there
    vr = {
        rel: dict(r, fa_p=r.get('lib_p'))
        for rel, r in json.load(open(os.path.join(S, 'valset', 'afbox3.json'))).items()
        if 'err' not in r
    }
    vb = defaultdict(list)
    for rel in sorted(vr):
        vb[os.path.dirname(rel)].append(vr[rel])
    val = [(fr, [airy_px(f.get('fnum'), pitch_of(f)) for f in fr]) for fr in vb.values()]
    # tune d1..d3 on the validation set
    best = None
    for d1 in (0.0, 0.05, 0.1, 0.15, 0.2, 0.3):
        for d2 in np.arange(0.1, 1.6, 0.05):
            for d3 in np.arange(0.3, 3.01, 0.1):
                if not d1 < d2 < d3:
                    continue
                sh = np.array(shares([l for _, l in levels(val, (d1, d2, d3))])[:4])
                err = np.abs(sh - TARGET).sum()
                if best is None or err < best[0]:
                    best = (err, (d1, float(d2), float(d3)))
    d = best[1]
    print(
        f'## tuned on the validation set: d1 {d[0]:.2f}, d2 {d[1]:.2f}, d3 {d[2]:.2f} log2 px (sum |share - target| {best[0]:.3f})'
    )
    print(
        f'   in px factors over the burst best: sharp within x{2 ** d[0]:.2f}, likely x{2 ** d[1]:.2f}, soft x{2 ** d[2]:.2f}'
    )
    report('validation set, AF box', val, d)
    print('  absolute caps alone (d = infinity; what the guard does by itself):')
    report('validation set, caps only', val, (99, 99, 99))

    # set R: judged crop, with Green Detail / Band Ladder; R5 Mark II, airy from frames_u (item fnum)
    fu = {}
    for r in csv.DictReader(open(os.path.join(os.path.dirname(S), 'r1-weights', 'frames_u.csv'))):
        fu[r['frame']] = (float(r['u_log2']), float(r['se_log2']), float(r['airy_px']), int(r['item']))
    cache = json.load(open(os.path.join(S, 'valR', 'scores.json')))
    item_airy = {}
    for n, v in fu.items():
        item_airy.setdefault(v[3], v[2])
    rb, pred, assume = [], {}, {}
    for ck, e in cache.items():
        ai = [fu[n][2] if n in fu else None for n in e['names']]
        a0 = next((x for x in ai if x is not None), 2.0)
        ai = [a0 if x is None else x for x in ai]
        rb.append((e['frames'], ai))
        lv = levels([(e['frames'], ai)], d)
        for n, (_, l) in zip(e['names'], lv):
            pred[(ck, n)] = l
        # owner-assumption labels from the pair-fit u (se < 1) of the same burst
        us = {n: fu[n] for n in e['names'] if n in fu and fu[n][1] < 1.0}
        if us:
            ub = min(v[0] for v in us.values())
            for n, v in us.items():
                assume[(ck, n)] = level_of(v[0] - ub, v[0], v[2], d)
    print('\n## set R (field pairs, judged crop)')
    report('R, merged12 levels', rb, d)
    keys = [k for k in assume if isinstance(pred.get(k), int)]
    pa = np.array([pred[k] for k in keys])
    la = np.array([assume[k] for k in keys])
    print(f'  owner-assumption labels from the pair-fit u (se < 1): {len(keys)} frames, shares {fmt(shares(list(la)))}')
    print(
        f'  merged12 vs assumption labels: exact {np.mean(pa == la):.3f}, within one level {np.mean(np.abs(pa - la) <= 1):.3f}; '
        f'assumed sharp called sharp {np.mean(pa[la == 0] == 0) if (la == 0).any() else float("nan"):.3f}, '
        f'called sharp that are assumed sharp {np.mean(la[pa == 0] == 0) if (pa == 0).any() else float("nan"):.3f}'
    )
    conf = np.zeros((4, 4), int)
    for a, b in zip(la, pa):
        conf[a, b] += 1
    print('  confusion (rows assumption sharp..very soft, columns merged12):')
    for i in range(4):
        print('    ' + ' '.join(f'{x:4d}' for x in conf[i]))

    # stacks H and C (focus sweeps on a tripod: every sweep passes through focus)
    vc = json.load(open(os.path.join(S, 'val', 'scores.json')))
    for sname, ai in (('H', 1.4), ('C', 2.0)):
        bs = [(e['frames'], [ai] * len(e['frames'])) for ck, e in vc.items() if ck.startswith(sname + '|')]
        report(f'stacks {sname} (airy assumed {ai} px: H f/2-5.6 at 50 mm-class, C f/5.6)', bs, d)

    # body samples: single frames of unrelated scenes, so each is the top of its own 'burst': only the absolute caps act
    br = json.load(open(os.path.join(S, 'valset', 'body.json')))
    by = defaultdict(list)
    for rel, r in br.items():
        if 'err' in r:
            continue
        by[r.get('model')].append(dict(r, fa_p=r.get('lib_p')))
    print('\n## body samples (single frames, absolute caps only; no labels)')
    for mdl, fr in sorted(by.items()):
        bs = [([f], [airy_px(f.get('fnum'), pitch_of(f))]) for f in fr]
        lv = [l for _, l in levels(bs, d)]
        pit = pitch_of(fr[0])
        print(
            f'  {mdl}: {len(fr)} frames, pitch {pit:.2f} um, ISO {sorted(f["iso"] for f in fr)}; shares {fmt(shares(lv))}; '
            f'u_hat px ' + ', '.join(f'{2 ** _burst_uhat([f])[0]:.1f}' for f in fr if _burst_uhat([f])[0] is not None)
        )
    json.dump(
        dict(d=d, caps_px=L_CAPS, airy_um_per_N=0.958, sn_max=SN_MAX),
        open(os.path.join(S, 'merged12_levels.json'), 'w'),
    )


if __name__ == '__main__':
    main()
