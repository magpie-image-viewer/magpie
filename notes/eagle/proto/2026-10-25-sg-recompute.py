# PROTOTYPE, not runtime code (eagle 2026-10-25, signal gate)
"""Recompute RAW Edge Width on card frames with the confirmation mask detected on planes whose noise does not enter the energy.

Why (proto 2026-10-25-sg-diag.py, stack 25): the shipped mask selects the px where BOTH green planes' detection-scale gradients
pass z >= t and agree in direction, then sums the G1 x G2 cross-gradient products over those px (and a 5 px band around them).
Conditioned on that selection the noise products are no longer zero-mean: the selected noise is aligned in both planes, and the
fine-scale gradient is correlated with the detection-scale one (overlapping kernels), so E_f gains a positive bias of order
noise^2 on every selected px. On a featureless frame the core is a few hundred threshold-level px and that bias dominates:
L1 = ln(E_f / E_m) runs past the end of the step table (0.844) and s pins at 0.40 px; every leave-one-out solve pins too, so the
jackknife se collapses to MIN_SE (0.03): maximal confidence on a pure artefact (stack 25 frame 19: core-only L1 1.43, E_f z 29).

Variant x: the core is detected on the R and B planes (the shipped edge_mask with R in the G1 role and B in the G2 role: per-plane
z against the frame's noise line, both planes, direction agreement, the FDR threshold rule), the energies are G1 x G2 over that
band, unchanged otherwise. The G1 and G2 noise is then not selected, so the energies are noise-unbiased again (green-pair rule 1)
and their noise-only SD can be simulated on the frame's noise line (zEf: the band's own fine-energy SNR, a reading-level gate).
Cost: needs colour contrast in R and B (a grey card has it; a green leaf on green may not); that is a coverage question.

Per frame stored: EW (shipped replay, -log2 s), EWx (variant x, -log2 s), s / se / p / pinned / state for both, rb_core, zEf_x.
Output: --out/<stack>.json, resumable. RAWs are read only (decoded through rawgate._noise_read).
usage: taskset -c 0-3 .venv/bin/python notes/eagle/proto/2026-10-25-sg-recompute.py --scores DIR --stacks 25,6 --out DIR"""

import argparse
import importlib.util
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(HERE))))

from field import rawedge  # noqa: E402

_spec = importlib.util.spec_from_file_location('sgdiag', os.path.join(HERE, '2026-10-25-sg-diag.py'))
sgdiag = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sgdiag)


def solve_full(B):
    """(s sensor px, se, p, pinned) of block sums B, or None (energies out of order); pinned: L1 past the step-table end, where
    s_from_step_L1 clips (the reading is then only an upper bound, s <= 0.40 px)"""
    est = rawedge.estimate_from_blocks(B)
    if est is None:
        return None
    E = B.sum(0)
    y, p = rawedge.solve(E)
    L1 = math.log(E[0] / E[1]) * 0.5 / p
    pinned = L1 >= rawedge._L1_SORTED[-1]
    return 2**y, est[1], p, bool(pinned)


def one_frame(path, box, n_sim):
    F = sgdiag.load_window(path, box)
    planes, off, a = F['planes'], F['off'], F['a']
    bd = {nm: float(F['obv'][q]) for q, nm in enumerate(rawedge.NAMES)}
    wmb = {nm: F['white'] - float(F['black'][q]) for q, nm in enumerate(rawedge.NAMES)}
    excl = rawedge.sat_mask(planes, wmb, a, bd)
    out = {}
    # shipped replay
    mk = rawedge.edge_mask(planes, a, bd, off, excl, None)
    out['state'] = mk['state']
    if mk['state'] != 'none':
        B = rawedge.band_sums(rawedge.cross_energy_maps(planes, off, mk['band'], mk['grad']), mk['band'])
        r = solve_full(B) if B.shape[0] >= rawedge.MIN_BLOCKS else None
        if r:
            out.update(EW=-math.log2(r[0]), s=r[0], se=r[1], p=r[2], pinned=r[3])
    # variant x: detection on R / B
    det = {'G1': planes['R'], 'G2': planes['B']}
    offd = dict(off, G1=off['R'], G2=off['B'])
    bdd = dict(bd, G1=bd['R'], G2=bd['B'])
    mk2 = rawedge.edge_mask(det, a, bdd, offd, excl, None)
    out['state_x'] = mk2['state']
    out['rb_core'] = mk2['n_core']
    if mk2['state'] != 'none':
        B = rawedge.band_sums(rawedge.cross_energy_maps(planes, off, mk2['band'], None), mk2['band'])
        if B.shape[0] >= rawedge.MIN_BLOCKS:
            E = B.sum(0)
            sd = sgdiag.energy_null_sd(planes, off, mk2['band'], a, bd, n_sim=n_sim)
            out['zE_x'] = [float(e / s) for e, s in zip(E, sd)]
            r = solve_full(B)
            if r:
                out.update(EWx=-math.log2(r[0]), s_x=r[0], se_x=r[1], p_x=r[2], pinned_x=r[3])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--stacks', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--n-sim', type=int, default=6)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for st in a.stacks.split(','):
        fp = os.path.join(a.out, f'{int(st):03d}.json')
        if os.path.isfile(fp):
            continue
        d = json.load(open(os.path.join(a.scores, f'{int(st):03d}.json')))
        t0 = time.perf_counter()
        res = {}
        for f in d['frames']:
            try:
                res[str(f['i'])] = one_frame(f['path'], d['box'], a.n_sim)
            except Exception as e:  # noqa: BLE001 - a failed frame is recorded, not hidden
                res[str(f['i'])] = dict(error=str(e))
        json.dump(dict(stack=int(st), iso=d['iso'], frames=res), open(fp, 'w'))
        print(f'stack {st} iso {d["iso"]} {len(res)} frames {time.perf_counter() - t0:.0f} s', flush=True)


if __name__ == '__main__':
    main()
