# PROTOTYPE, not runtime code. eagle 2026-10-11. numpy only. HUMAN grades (the 854 set).
"""Within-burst pair accuracy of the library box features measured on each luminance pipeline of
2026-10-11-demosaic-sharpen.py, against the JPEG grey (J) measured by the same library code.

Features: fa_p = library p with the Diffraction Correction (p1_fit.corrected, the runtime functions), tile75 = es_q75
corrected (a missing tile, no edge found, ranks lowest). Pair accuracy: binary (sharp vs not sharp, grade 3 vs < 3),
ordinal (every pair of different grade); ties count 0.5. Bootstrap over bursts (1000 draws, seed 20261006) for the
paired difference against J and against PMHC_none (the shipped merged10 RAW box input).
Pooled AUC (sharp vs rest) of fa_p is printed too, for the same rows.

Usage: py.sh 2026-10-11-demosaic-sharpen-eval.py rows.csv [band]      band: loss (the 6 bursts), 1600-3200, 1600-5000, all
"""

import csv
import sys

import numpy as np

import m1_models as M1
import p1_fit as P1
import v3lib as L

LOSS = ['100EOSR5/81', '100EOSR5/69', '100EOSR5/79', '100EOSR5/106', '100EOSR5/65', '100EOSR5/78']


def burst_counts(score, grp, grade, rows):
    """per burst: [binary correct, binary pairs, ordinal correct, ordinal pairs]"""
    ub = np.unique(grp[rows])
    T = np.zeros((len(ub), 4))
    for k, b in enumerate(ub):
        m = rows & (grp == b)
        s, g = score[m], grade[m]
        D = s[:, None] - s[None, :]
        R = np.where(D > 0, 1.0, np.where(D == 0, 0.5, 0.0))
        hi = g[:, None] > g[None, :]
        bh = hi & (g[:, None] == 3)
        T[k] = R[bh].sum(), bh.sum(), R[hi].sum(), hi.sum()
    return ub, T


def main():
    path = sys.argv[1]
    band = sys.argv[2] if len(sys.argv) > 2 else 'loss'
    S, _, _ = M1.load()
    D, grp, g, iso, y = S['D'], S['grp'], S['ord'], S['iso'], S['y_a']
    by = {}
    for r in csv.DictReader(open(path)):
        v = r.pop('variant')
        by.setdefault(v, {})[r['path']] = r
    have = np.isin(S['path'], list(by['J'].keys()))
    bmed = {b: np.median(iso[grp == b]) for b in np.unique(grp)}
    biso = np.array([bmed[b] for b in grp])
    sel = {
        'loss': np.isin(grp, LOSS),
        '1600-3200': (biso >= 1600) & (biso <= 3200),
        '1600-5000': (biso >= 1600) & (biso <= 5000),
        'all': np.ones(len(grp), bool),
        '6400+': biso >= 6400,
    }[band]
    rows = sel & have & (g >= 0)
    names = list(by.keys())
    feats = {}
    for v in names:
        fap, t75, _ = P1.corrected(D, by[v], 1.0)
        feats[v] = dict(
            fa_p=np.where(np.isfinite(fap), fap, -1.0),
            tile75=np.where(np.isfinite(t75), t75, -1.0),
            miss=int((~np.isfinite(t75) & rows).sum()),
        )
    ub = np.unique(grp[rows])
    rng = np.random.default_rng(L.SEED)
    cnt = np.zeros((1000, len(ub)))
    for i in range(1000):
        np.add.at(cnt[i], rng.integers(0, len(ub), len(ub)), 1)
    print(f'rows {rows.sum()}, bursts {len(ub)}, band {band} (human grades)')
    for fn in ('fa_p', 'tile75'):
        print(
            f'\n## {fn}: binary pair acc [CI] | d vs J [CI] | d vs PMHC_none [CI] | ordinal acc | pooled AUC | no tile'
        )
        res = {}
        for v in names:
            _, T = burst_counts(feats[v][fn], grp, g, rows)
            res[v] = T
        for v in names:
            T = res[v]
            acc = lambda T, c: (c @ T[:, 0]) / np.maximum(c @ T[:, 1], 1)
            ordacc = (T[:, 2].sum()) / max(T[:, 3].sum(), 1)
            a0 = acc(T, np.ones(len(ub)))
            bs = acc(T, cnt)
            line = f'  {v:12s} {a0:.3f} [{np.percentile(bs, 2.5):.3f}, {np.percentile(bs, 97.5):.3f}]'
            for ref in ('J', 'PMHC_none'):
                if ref == v or ref not in res:
                    line += ' ' * 28
                    continue
                d = bs - acc(res[ref], cnt)
                line += f' | {a0 - acc(res[ref], np.ones(len(ub))):+.3f} [{np.percentile(d, 2.5):+.3f}, {np.percentile(d, 97.5):+.3f}]'
            line += f' | ord {ordacc:.3f} | AUC {L.auc(feats[v][fn][rows], y[rows]):.3f} | miss {feats[v]["miss"]}'
            print(line)
    # per-burst binary accuracy of fa_p for the loss bursts
    print('\n## per burst binary pair accuracy, fa_p (pairs)')
    for b in ub:
        m = rows & (grp == b)
        parts = []
        for v in names:
            _, T = burst_counts(feats[v]['fa_p'], grp, g, m)
            parts.append(f'{v} {T[0, 0] / max(T[0, 1], 1):.2f}')
        print(f'  {b} iso {bmed[b]:.0f} pairs {int(T[0, 1])}: ' + ', '.join(parts))
    # median cost and noise sigma per variant
    print('\n## median ms (decode+luma+sharpen, numpy prototype, one thread) and library noise_sigma')
    for v in names:
        ms = [float(r['ms']) for r in by[v].values()]
        ns = [float(r['noise_sigma']) for r in by[v].values() if r['noise_sigma'] not in ('', 'nan')]
        print(f'  {v:12s} ms {np.median(ms):6.1f}  noise_sigma {np.median(ns):.2f}')


if __name__ == '__main__':
    main()
