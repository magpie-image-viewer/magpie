#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# THROWAWAY spike (flat-detail, 2026-09-30): prototype code, not part of the runtime.
"""AGENT LABEL curves of the focus stacks: the area curve (p50 over 16 px cells of the contrast-normalised,
noise-subtracted band-pass energy, RAW half-resolution green plane, sigma 1 and 2) and the mean curve (the mean
of the same energy over the box, as analysis-scripts/stacks/rawcurve.py). Neither is a human rating.

Inputs: the stack table of stackfeat.py (frames_in.csv: set, stack, file, idx) and the per-frame feature table of
featpass.py (r_p50 = area curve, r_e = mean curve). The cats card has its labels on a user-named head region
(feats_head.csv, sets cats1..cats6 = stacks 1..6), and the camera-box labels for the same frames from the main table;
both go to the output as sets cats_head and cats_box.

Writes curves.csv (set, stack, file, idx, cp = area curve, ce = mean curve, both normalised to 0..1 per stack) and
prints per stack the peak frame of each curve, the peak difference, and the stacks whose peaks differ by more than
--tol frames.

usage: curves.py --frames frames_in.csv --feats feats_full.csv --head feats_head.csv --out curves.csv [--tol 2]
"""
import argparse

import numpy as np
import pandas as pd


def norm(v):
    """0..1 along a stack"""
    v = np.asarray(v, float)
    return (v - v.min()) / max(v.max() - v.min(), 1e-300)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', required=True)
    ap.add_argument('--feats', required=True)
    ap.add_argument('--head', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--tol', type=int, default=2)
    a = ap.parse_args()
    fr = pd.read_csv(a.frames)[['set', 'stack', 'file', 'idx', 'iso']]
    ft = pd.read_csv(a.feats)[['set', 'file', 'r_p50', 'r_e']]
    hd = pd.read_csv(a.head)[['file', 'r_p50', 'r_e']]
    ft = ft.drop_duplicates(['set', 'file'])       # file names repeat between card folders: the set is part of the key
    m = fr.merge(ft, on=['set', 'file'], how='left')
    h = m[m['set'] == 'cats'].drop(columns=['r_p50', 'r_e']).merge(hd, on='file', how='left')
    h['set'] = 'cats_head'
    b = m[m['set'] == 'cats'].copy()
    b['set'] = 'cats_box'
    allr = pd.concat([m[m['set'] != 'cats'], b, h], ignore_index=True)
    out = []
    lines = []
    for (s, k), g in allr.groupby(['set', 'stack'], sort=False):
        g = g.sort_values('idx')
        cp, ce = norm(g['r_p50']), norm(g['r_e'])
        pp, pe = int(np.argmax(cp)), int(np.argmax(ce))
        lines.append((s, k, len(g), pp, pe, abs(pp - pe)))
        out.append(pd.DataFrame(dict(set=s, stack=k, file=g['file'].values, idx=g['idx'].values, cp=cp, ce=ce)))
    pd.concat(out).to_csv(a.out, index=False)
    T = pd.DataFrame(lines, columns=['set', 'stack', 'n', 'peak_area', 'peak_mean', 'diff'])
    print(T.to_string(index=False))
    print('\nstacks whose area-curve and mean-curve peaks differ by more than %d frames:' % a.tol)
    print(T[T['diff'] > a.tol].to_string(index=False))


if __name__ == '__main__':
    main()
