# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, branch sparrow-ew-rbmask): RAW Edge Width variants x and x5 on a mosaic window.
Not imported by the runtime. numpy only.

Copies the estimator of eagle's prototypes notes/eagle/proto/2026-10-25-sg-recompute.py (one_frame, solve_full: variant x) and
2026-10-25-sg-extra.py (step_reading: variant x5) without changing it, on top of field/rawedge.py:
  x   the confirmation mask (edge_mask) is detected on the R and B planes (R in the G1 role, B in the G2 role), so the G1 and G2
      noise is not selected; the band energies, the table solve with the fitted profile exponent p and the jackknife are the
      shipped ones, on G1 x G2
  x5  the same x core, L1 recovered as the step reading with the exponent held at p = 0.5 (no texture correction)
variants(win, ph, origin, a, obv, black, white) takes the arguments of rawedge.read and returns dict(state_x, rb_core, and per
variant 'x' / 'x5': dict(s, se, y, x_E, state, pinned, p) or None (no core, too few blocks, lowsnr)). x_E = -rawedge.shrunk(y, se)
is the Fusion input (the shipped form); y = log2 s in sensor px."""

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from field import rawedge  # noqa: E402

LOGS = np.log(rawedge.S_GRID)
L1T = rawedge.CAL_L1  # falls as s grows


def solve_full(B):
    """(s sensor px, se, p, pinned) of block sums B, or None (energies out of order); pinned: L1 past the step-table end, where
    s_from_step_L1 clips (an upper bound, s <= 0.40 px). As eagle's sg-recompute solve_full"""
    est = rawedge.estimate_from_blocks(B)
    if est is None:
        return None
    E = B.sum(0)
    y, p = rawedge.solve(E)
    L1 = math.log(E[0] / E[1]) * 0.5 / p
    return 2**y, est[1], p, bool(L1 >= rawedge._L1_SORTED[-1])


def step_s(s, p, pinned):
    """sensor-px s of variant x5 from the x reading (s, p, pinned): L1_eff from the stored s, L1 = 2 p L1_eff, the step table
    (as eagle's sg-extra step_reading, which returns -log2 of this)"""
    if pinned:
        return float(rawedge.S_GRID[0])
    l1_eff = float(np.interp(math.log(s), LOGS, L1T))
    return rawedge.s_from_step_L1(l1_eff * 2 * p)


def variants(win, ph, origin, a, obv, black, white):
    """see the module docstring"""
    planes, off = rawedge.planes_of(win, ph, origin, black)
    bd = {nm: float(obv[q]) for q, nm in enumerate(rawedge.NAMES)}
    wmb = {nm: float(white) - float(black[q]) for q, nm in enumerate(rawedge.NAMES)}
    excl = rawedge.sat_mask(planes, wmb, a, bd)
    det = {'G1': planes['R'], 'G2': planes['B']}
    offd = dict(off, G1=off['R'], G2=off['B'])
    bdd = dict(bd, G1=bd['R'], G2=bd['B'])
    mk = rawedge.edge_mask(det, a, bdd, offd, excl, None)
    out = dict(state_x=mk['state'], rb_core=int(mk['n_core']), x=None, x5=None)
    if mk['state'] == 'none':
        return out
    B = rawedge.band_sums(rawedge.cross_energy_maps(planes, off, mk['band'], None), mk['band'])
    if B.shape[0] < rawedge.MIN_BLOCKS:
        out['state_x'] = 'none'
        return out
    r = solve_full(B)
    if r is None:
        out['state_x'] = 'lowsnr'
        return out
    s, se, p, pinned = r
    s5 = step_s(s, p, pinned)
    for k, sv in (('x', s), ('x5', s5)):
        y = math.log2(sv)
        out[k] = dict(s=sv, se=se, y=y, x_E=-rawedge.shrunk(y, se), state=mk['state'], pinned=bool(pinned), p=p)
    return out
