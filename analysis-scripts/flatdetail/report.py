#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# THROWAWAY spike (flat-detail, 2026-09-30): prototype code, not part of the runtime.
"""Spider and cats-card tables from evalstacks.py's frames_p.csv. STACK LABELS ARE AGENT LABELS (RAW band-pass curves
on the AF box, or on the user-named white-cat head region); the spider pair 14 > 25 is the user's statement.

Prints: (1) the spider stack, p of frames 13-16 and 24-26, argmax, p14 > p25, per scorer; (2) per cats stack S1..S6
and condition (a camera box, b injected head box): the head-label peak frame, the frame each scorer picks, its error,
the spread of picks over the same-scene stacks S3..S6 (ISO 100, 500, 1600, 12800), and for condition a in S3..S6
whether the pick sits on the black cat's plane (within --tol frames of the camera-box label peak) or the white cat's
(within --tol of the head-label peak).

usage: report.py --frames-p frames_p.csv --curves curves.csv [--tol 2] [--out report.md]
"""

import argparse

import numpy as np
import pandas as pd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames-p', required=True)
    ap.add_argument('--curves', required=True)
    ap.add_argument('--tol', type=int, default=2)
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    f = pd.read_csv(a.frames_p)
    cv = pd.read_csv(a.curves)
    sc = [c for c in f.columns if c not in ('cond', 'set', 'stack', 'idx', 'file', 'cp', 'ce')]
    L = []
    sp = f[(f['set'] == 'olympus') & (f['cond'] == 'a')].sort_values('idx').reset_index(drop=True)
    L += [
        '## Spider stack (olympus, 30 frames, ORF so always the J5 form); frame numbers 0-based',
        '',
        'area-curve AGENT LABEL peak: %d, mean-curve peak: %d' % (int(sp['cp'].idxmax()), int(sp['ce'].idxmax())),
        '',
        'scorer | ' + ' | '.join('p%d' % i for i in (13, 14, 15, 16, 24, 25, 26)) + ' | argmax | 14>25 | argmax-14',
    ]
    for s in sc:
        v = sp[s].to_numpy(float)
        am = int(np.nanargmax(v)) if np.isfinite(v).any() else -1
        L.append(
            '%s | ' % s
            + ' | '.join('%.3f' % v[i] for i in (13, 14, 15, 16, 24, 25, 26))
            + ' | %d | %s | %d' % (am, 'yes' if v[14] > v[25] else 'no', am - 14)
        )
    ct = f[f['set'] == 'cats']
    sfx = {1: 'S1', 2: 'S2', 3: 'S3', 4: 'S4', 5: 'S5', 6: 'S6'}
    box = cv[cv['set'] == 'cats_box'].groupby('stack')['cp'].apply(lambda s: int(np.argmax(s.to_numpy())))
    head = cv[cv['set'] == 'cats_head'].groupby('stack')['cp'].apply(lambda s: int(np.argmax(s.to_numpy())))
    iso = {1: 400, 2: 100, 3: 100, 4: 12800, 5: 1600, 6: 500}
    L += [
        '',
        '## Cats card: white-cat head label (AGENT LABEL on a user-named region) peak, picks and frame errors',
        '',
        'picks are 0-based frame numbers in the stack; err = |pick - head peak|',
        '',
    ]
    for cond in ('a', 'b'):
        L += [
            '### condition %s (%s)'
            % (cond, 'camera box as the product runs today' if cond == 'a' else 'injected white-cat head box'),
            '',
            'scorer | '
            + ' | '.join('%s(ISO %d) pick/err' % (sfx[k], iso[k]) for k in range(1, 7))
            + ' | S3-S6 pick spread | mean err',
        ]
        L.append(
            'label head peak | '
            + ' | '.join('%d' % head[k] for k in range(1, 7))
            + ' | '
            + '%d' % (max(head[k] for k in range(3, 7)) - min(head[k] for k in range(3, 7)))
            + ' | -'
        )
        for s in sc:
            picks, errs = [], []
            for k in range(1, 7):
                g = ct[(ct['cond'] == cond) & (ct['stack'] == k)].sort_values('idx')
                v = g[s].to_numpy(float)
                if not np.isfinite(v).any():
                    picks.append(-1)
                    errs.append(np.nan)
                    continue
                vv = np.where(np.isfinite(v), v, np.nanmin(v) - 1)
                picks.append(int(np.argmax(vv)))
                errs.append(abs(picks[-1] - head[k]))
            sp34 = max(picks[2:]) - min(picks[2:])
            L.append(
                '%s | ' % s
                + ' | '.join('%d/%d' % (p, e) if np.isfinite(e) else 'n/a' for p, e in zip(picks, errs))
                + ' | %d | %.1f' % (sp34, np.nanmean(errs))
            )
        L.append('')
    L += [
        '### condition a, S3..S6: which plane does the pick land on (tol %d frames)' % a.tol,
        '',
        'black = within tol of the camera-box label peak (frames %s), white = within tol of the head label peak (%s), else neither'
        % (','.join(str(box[k]) for k in range(3, 7)), ','.join(str(head[k]) for k in range(3, 7))),
        '',
        'scorer | ' + ' | '.join('S%d' % k for k in range(3, 7)),
    ]
    for s in sc:
        cells = []
        for k in range(3, 7):
            g = ct[(ct['cond'] == 'a') & (ct['stack'] == k)].sort_values('idx')
            v = g[s].to_numpy(float)
            if not np.isfinite(v).any():
                cells.append('n/a')
                continue
            p = int(np.argmax(np.where(np.isfinite(v), v, np.nanmin(v) - 1)))
            wb, bb = abs(p - head[k]) <= a.tol, abs(p - box[k]) <= a.tol
            cells.append(
                '%d %s' % (p, 'white' if wb and not bb else 'black' if bb and not wb else 'both' if wb else 'neither')
            )
        L.append('%s | ' % s + ' | '.join(cells))
    txt = '\n'.join(L)
    print(txt)
    if a.out:
        open(a.out, 'w').write(txt)


if __name__ == '__main__':
    main()
