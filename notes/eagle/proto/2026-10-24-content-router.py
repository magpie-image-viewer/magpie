#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-24). Content Router (proposed): edges / texture / unreadable / empty, one frame.
"""Content Router: which kind of structure carries the measurable signal of ONE target (box or mask), from that frame only.

Input: the RAW tile class map of the target (notes/eagle/proto/2026-10-20-pp-lib.py, class_map; 32 sensor px tiles, G1 x G2
cross-gradient energies at sigma 0.6 / 1.5 / 3.0 half px, each divided by its own noise-only SD from the frame's noise line
var = a m + b; so every number below is a detection SNR and needs no ISO table) and the Empty Target state of the same target
(field/emptytarget.py: '' detail, 'empty', 'noisy').

Per usable tile t (inside the target, not saturated) the class map gives z_f, z_m (fine, mid detection SNR) and a class:
FLAT (nothing shared), COARSE (coarse scale only), DEFOCUS (detected and proven wide), EDGE (>= 8 confirmed edge-core px with
orientation coherence >= 0.6), TEXTURE (fine or mid detection, not an edge).

Decision (all thresholds are noise statistics, none fitted):
  1. empty      the Empty Target rule says 'empty' or 'noisy' (no shared structure above 1 % modulation, or cannot tell):
                unrated, as today (the runtime's rule; the router does not change it).
  2. readable   n_E + n_T >= k(n): more EDGE + TEXTURE tiles than noise alone can make. k(n) = max(4, 0.01 n + 3.1 sqrt(0.01 n)
                + 1) (5ba: a 1 % per-tile false rate, 3.1 SD; the class map's own false rate on pure noise is 1-2 of 224 tiles).
  3. unreadable otherwise: there is structure (Empty Target found detail) but it sits only at the coarse scale, in saturated
                tiles, or in DEFOCUS tiles. Two kinds:
                'blurred'  n_D >= k(n): structure proven wide (the sharpest blur compatible with it is >= 3 px) -> soft is physics;
                'faint'    the rest: coarse-only or too few tiles; soft here is a policy choice (owner decision).
  4. path of a readable target: the edge share of the measurable signal,
                share_E = I_E / (I_E + I_T),  I_c = sum over tiles of class c of max(z_f, z_m, 0),
                edges when share_E >= 0.5, texture otherwise. 0.5 is the definition of "dominates", not a fitted cut.
  Soft form (recommended for the score): blend the two per-path estimates with w = share_E instead of switching at 0.5, so a
  stack whose share drifts across 0.5 with focus does not jump between models.
Units: tiles (32 sensor px), SNR (dimensionless). numpy only."""

import math

CLASSES = ('outside', 'flat', 'defocus', 'coarse', 'edge', 'texture', 'sat')  # pp-lib order


def k_noise(n):
    """the largest number of tiles of n that noise alone may put in a detected class (1 % rate + 3.1 SD, floor 4)"""
    return max(4.0, 0.01 * n + 3.1 * math.sqrt(0.01 * n) + 1.0)


def route(counts, info, tg_state=''):
    """counts: tiles per class name (n_<class> of pp-lib summary, without the n_ prefix); info: I_c per class (sum of max(z_f,
    z_m, 0)); tg_state: the Empty Target state. -> dict(path in {'empty', 'unreadable', 'edges', 'texture'}, kind ('blurred',
    'faint' or ''), share_E (NaN unless readable), n (usable tiles), k)"""
    if tg_state in ('empty', 'noisy'):
        return dict(path='empty', kind=tg_state, share_E=math.nan, n=0, k=0.0)
    n = sum(counts.get(c, 0) for c in ('flat', 'defocus', 'coarse', 'edge', 'texture'))
    k = k_noise(n)
    nE, nT, nD = counts.get('edge', 0), counts.get('texture', 0), counts.get('defocus', 0)
    if nE + nT < k:
        return dict(path='unreadable', kind='blurred' if nD >= k else 'faint', share_E=math.nan, n=n, k=k)
    iE, iT = info.get('edge', 0.0), info.get('texture', 0.0)
    share = iE / (iE + iT) if iE + iT > 0 else 0.0
    return dict(path='edges' if share >= 0.5 else 'texture', kind='', share_E=share, n=n, k=k)


def _selftest():
    """three toy targets: an outline box, a plumage box, a coarse-only box, and an empty one"""
    a = route(dict(flat=100, edge=30, texture=10), dict(edge=900.0, texture=60.0))
    b = route(dict(flat=20, edge=5, texture=150), dict(edge=80.0, texture=1500.0))
    c = route(dict(flat=150, coarse=60, defocus=2), dict())
    d = route(dict(flat=200), dict(), tg_state='empty')
    e = route(dict(flat=100, defocus=40, texture=2), dict(texture=8.0))
    assert a['path'] == 'edges' and b['path'] == 'texture', (a, b)
    assert c['path'] == 'unreadable' and c['kind'] == 'faint', c
    assert d['path'] == 'empty' and e['kind'] == 'blurred', (d, e)
    print('selftest ok:', a['path'], round(a['share_E'], 2), b['path'], round(b['share_E'], 2), c['path'], c['kind'], d['path'],
          e['path'], e['kind'])  # fmt: skip


if __name__ == '__main__':
    _selftest()
