#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# THROWAWAY spike (flat-detail, 2026-09-30): prototype code, not part of the runtime.
"""Band changes on the cats card (6 focus-bracket stacks, 300 frames) between merged3 as the runtime gives it (M3pub)
and candidate scorers, from evalstacks.py's frames_p.csv. Bands are the runtime's Fusion Score cut points
(field/merged.py BANDS, p >= 0.90 band 3 ... p < 0.40 band 0; 0 = worst). Frames without a library p have no score
and are left out. Writes one csv of changed frames per scorer and condition and prints the counts, the band-to-band
matrix and the 10 largest |p change| frames as 'set:stack:idx' specs for crops.py.

usage: bands.py --frames-p frames_p.csv --scorers B,C2 --out-prefix PATH [--cond a]
"""

import argparse

import numpy as np
import pandas as pd

CUTS = (0.90, 0.70, 0.40)  # merged.BANDS: band 3 above the first cut ... band 0 below the last


def band(p):
    p = np.asarray(p, float)
    return np.where(np.isfinite(p), (p >= CUTS[2]).astype(int) + (p >= CUTS[1]) + (p >= CUTS[0]), -1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames-p', required=True)
    ap.add_argument('--scorers', required=True)
    ap.add_argument('--out-prefix', required=True)
    ap.add_argument('--cond', default='a')
    a = ap.parse_args()
    f = pd.read_csv(a.frames_p)
    f = f[(f['set'] == 'cats') & (f['cond'] == a.cond)].copy()
    f['b0'] = band(f['M3pub'])
    print('condition %s: %d frames, %d with a score' % (a.cond, len(f), int((f['b0'] >= 0).sum())))
    for s in a.scorers.split(','):
        f['b1'] = band(f[s])
        ok = (f['b0'] >= 0) & (f['b1'] >= 0)
        ch = f[ok & (f['b0'] != f['b1'])].copy()
        ch['dp'] = ch[s] - ch['M3pub']
        ch = ch.reindex(ch['dp'].abs().sort_values(ascending=False).index)
        ch[['set', 'stack', 'idx', 'file', 'M3pub', s, 'b0', 'b1', 'dp', 'cp', 'ce']].to_csv(
            '%s_%s_%s.csv' % (a.out_prefix, a.cond, s), index=False
        )
        print(
            '\n%s vs M3pub: %d of %d scored frames change band (%d up, %d down)'
            % (s, len(ch), int(ok.sum()), int((ch['b1'] > ch['b0']).sum()), int((ch['b1'] < ch['b0']).sum()))
        )
        print('band matrix (rows M3pub band 0..3, columns %s band 0..3):' % s)
        m = pd.crosstab(f.loc[ok, 'b0'], f.loc[ok, 'b1']).reindex(index=range(4), columns=range(4), fill_value=0)
        print(m.to_string())
        print('per stack changed frames:', ch.groupby('stack').size().to_dict())
        print(
            '10 largest |p change|:', ' '.join('cats:%d:%d' % (r['stack'], r['idx']) for i, r in ch.head(10).iterrows())
        )
        for i, r in ch.head(10).iterrows():
            print(
                '  stack %d idx %d %s  M3pub %.3f (band %d) -> %s %.3f (band %d)  head-label (AGENT LABEL) %.2f'
                % (r['stack'], r['idx'], r['file'], r['M3pub'], r['b0'], s, r[s], r['b1'], r['cp'])
            )


if __name__ == '__main__':
    main()
