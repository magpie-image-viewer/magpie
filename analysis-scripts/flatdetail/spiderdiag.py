#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# THROWAWAY spike (flat-detail, 2026-09-30): prototype code, not part of the runtime.
"""Why the candidates keep spider frame 25 above frame 14: per feature, the raw value, the standardised value and the
contribution w*z to the logit of each frame, for the J5-form candidates (ORF frames always use the J5 form), and the
contribution difference frame 14 minus frame 25 (positive = favours frame 14).

usage: spiderdiag.py --table merged_v2.csv --feats feats_full.csv --frames frames_in.csv --frames-b frames_in_b.csv
                     --head feats_head.csv --curves curves.csv [--out diag.md]
"""
import argparse

import numpy as np

import flatlib as L


def main():
    ap = argparse.ArgumentParser()
    for k in ('table', 'feats', 'frames', 'frames_b', 'head', 'curves'):
        ap.add_argument('--' + k.replace('_', '-'), required=True)
    ap.add_argument('--out')
    a = ap.parse_args()
    dr = L.load_rated(a.table, a.feats, 'table')
    y = dr['y'].to_numpy()
    stk = L.load_stacks(a.frames, a.feats, a.curves, a.frames_b, a.head)['a']
    sp = stk[(stk['set'] == 'olympus') & (stk['stack'] == 1)].set_index('idx')
    specs = dict(L.CANDS)
    specs['M3(J5 form)'] = (L.BASE['M3'][0], L.BASE['M3'][1], {})
    out = []
    for name, spec in specs.items():
        j5 = L.fit_pair(spec, dr, y)[1]
        X = sp.loc[[14, 25], list(j5.feats)].to_numpy(float)
        Z = j5.st(X)
        c = Z * j5.w[1:1 + len(j5.feats)]
        out.append('### %s (J5 form): bias %+.3f' % (name, j5.w[0]))
        out.append('feature | raw 14 | raw 25 | z 14 | z 25 | w | contrib 14 | contrib 25 | 14 minus 25')
        for i, f in enumerate(j5.feats):
            out.append('%s | %.4g | %.4g | %+.2f | %+.2f | %+.3f | %+.3f | %+.3f | %+.3f' % (
                f, X[0, i], X[1, i], Z[0, i], Z[1, i], j5.w[1 + i], c[0, i], c[1, i], c[0, i] - c[1, i]))
        out.append('logit 14 %+.3f  logit 25 %+.3f  (p %.3f, %.3f)' % (c[0].sum() + j5.w[0], c[1].sum() + j5.w[0],
                                                                        L.sig(c[0].sum() + j5.w[0]), L.sig(c[1].sum() + j5.w[0])))
        out.append('')
    txt = '\n'.join(out)
    print(txt)
    if a.out:
        open(a.out, 'w').write(txt)


if __name__ == '__main__':
    main()
