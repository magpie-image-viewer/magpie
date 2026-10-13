# PROTOTYPE, not runtime code. eagle, 2026-10-14. numpy only.
"""Alias certificate evaluation: "alias tiles present in the region => sharp", against the pair scale D (the user's
Pair Rating picks, human labels, frames_u.csv), and against merged11 at the shipped sharp cut 0.82.

  $MAGPIE_PY notes/eagle/proto/2026-10-14-alias-cert-eval.py [--no-item2]

Input: <magpie-data>/_scratch/alias-cert/frames.csv (2026-10-14-alias-cert-run.py). Burst bootstrap, 1000 draws.
"""

import argparse
import csv
import os

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
DATA = os.path.join(os.path.dirname(REPO), 'magpie-data')
OUT = os.path.join(DATA, '_scratch', 'alias-cert')
NB = 1000
CUT_SHARP, CUT_LIKELY = 0.82, 0.45
KS = (1, 2, 4, 8)
SHARES = (0.01, 0.02, 0.05, 0.10)
BANDS = (('all', 0, 1e9), ('<1600', 0, 1600), ('1600-5000', 1600, 6400), ('>=6400', 6400, 1e9))


def load(no_item2):
    rows = [
        r for r in csv.DictReader(open(os.path.join(OUT, 'frames.csv'))) if r['in_fits'] == '1' and not r.get('err')
    ]
    if no_item2:
        rows = [r for r in rows if r['item'] != '2']
    f = lambda k: np.array([float(r[k]) if r.get(k) not in (None, '') else np.nan for r in rows])  # noqa: E731
    d = dict(
        D=f('D_px'),
        p=f('p_merged11'),
        iso=f('iso'),
        c_n=f('c_n'),
        c_share=f('c_share'),
        b_n=f('b_n'),
        b_share=f('b_share'),
        c_valid=f('c_valid'),
        b_valid=f('b_valid'),
    )
    bursts = np.array([r['burst'] for r in rows])
    ub, d['bi'] = np.unique(bursts, return_inverse=True)
    d['nb'] = len(ub)
    d['item'] = np.array([int(r['item']) for r in rows])
    return d


def boot_idx(d, rng):
    """frame indices of one burst-bootstrap draw"""
    pick = rng.integers(0, d['nb'], d['nb'])
    members = [np.flatnonzero(d['bi'] == b) for b in range(d['nb'])]
    return np.concatenate([members[b] for b in pick])


def ci(vals):
    v = np.asarray(vals, float)
    v = v[np.isfinite(v)]
    return (np.percentile(v, 2.5), np.percentile(v, 97.5)) if len(v) > 20 else (np.nan, np.nan)


def stat_with_ci(d, fn, rng):
    pt = fn(d, np.arange(len(d['D'])))
    bs = [fn(d, boot_idx(d, rng)) for _ in range(NB)]
    bs = np.array(bs, float)
    if bs.ndim == 1:
        return pt, ci(bs)
    return pt, [ci(bs[:, j]) for j in range(bs.shape[1])]


def fmt(pt, c):
    return f'{pt:.3f} [{c[0]:.3f}, {c[1]:.3f}]'


def cert_table(d, rng, out):
    for reg in ('c', 'b'):
        for band, lo, hi in BANDS:
            m = (d['iso'] >= lo) & (d['iso'] < hi) & np.isfinite(d[f'{reg}_n'])
            sub = {k: (v[m] if isinstance(v, np.ndarray) else v) for k, v in d.items()}
            n3 = int((sub['D'] < 3).sum())
            out.append(
                f'\n[{reg}] ISO {band}: frames {m.sum()}, D<3 {n3}, D<2 {(sub["D"] < 2).sum()}, '
                f'bursts {len(np.unique(sub["bi"]))}'
            )
            rules = [(f'n>={k}', sub[f'{reg}_n'] >= k) for k in KS] + [
                (f'share>={s}', sub[f'{reg}_share'] >= s) for s in SHARES
            ]
            for name, cert in rules:

                def fn(dd, ix, cert=cert):
                    c, D = cert[ix], dd['D'][ix]
                    if c.sum() == 0:
                        return [np.nan, np.nan, np.nan, 0]
                    return [
                        (D[c] < 3).mean(),
                        (D[c] < 2).mean(),
                        c[D < 3].mean() if (D < 3).any() else np.nan,
                        c.mean(),
                    ]

                sub_b = dict(sub)
                sub_b['nb'] = d['nb']
                # bootstrap over the bursts present in the band
                bsel = np.unique(sub['bi'])
                remap = {b: i for i, b in enumerate(bsel)}
                sub_b['bi'] = np.array([remap[b] for b in sub['bi']])
                sub_b['nb'] = len(bsel)
                pt, cs = stat_with_ci(sub_b, fn, rng)
                out.append(
                    f'  {name:12s} cert {int(cert.sum()):3d} ({pt[3]:.2f})  P(D<3) {fmt(pt[0], cs[0])}  '
                    f'P(D<2) {fmt(pt[1], cs[1])}  recall(D<3) {fmt(pt[2], cs[2])}'
                )


def vs_merged(d, rng, out, reg, rule_name, cert_fn):
    """purity and reach of merged11 sharp (p >= 0.82) against the alias-assisted rules"""
    out.append(f'\n[{reg}] {rule_name} against merged11 sharp (p >= {CUT_SHARP}); y = D < 3 px (human pair scale)')
    for band, lo, hi in BANDS:
        m = (d['iso'] >= lo) & (d['iso'] < hi) & np.isfinite(d[f'{reg}_n'])
        bsel = np.unique(d['bi'][m])
        remap = {b: i for i, b in enumerate(bsel)}
        sub = {k: (v[m] if isinstance(v, np.ndarray) else v) for k, v in d.items()}
        sub['bi'] = np.array([remap[b] for b in sub['bi']])
        sub['nb'] = len(bsel)

        def fn(dd, ix):
            D, p = dd['D'][ix], dd['p'][ix]
            A = cert_fn(dd)[ix]
            y = D < 3
            M = p >= CUT_SHARP
            likely = (p >= CUT_LIKELY) & ~M
            U = M | (A & likely)  # promotion: likely + certified -> sharp
            I = M & A  # confirmation: sharp and certified
            pur = lambda s: y[s].mean() if s.any() else np.nan  # noqa: E731
            reach = lambda s: s[y].mean() if y.any() else np.nan  # noqa: E731
            return [
                pur(M),
                reach(M),
                pur(U),
                reach(U),
                pur(U) - pur(M),
                reach(U) - reach(M),
                pur(I),
                reach(I),
                pur(I) - pur(M),
                pur(A & likely),
                (A & likely).sum(),
                pur(likely & ~A),
                I.sum() / max(1, M.sum()),
            ]

        pt, cs = stat_with_ci(sub, fn, rng)
        names = [
            'pur M',
            'reach M',
            'pur M+promo',
            'reach M+promo',
            'dPur promo',
            'dReach promo',
            'pur M&A',
            'reach M&A',
            'dPur confirm',
            'pur likely&A',
            'n likely&A',
            'pur likely&~A',
            'share of M certified',
        ]
        out.append(f'  ISO {band} ({m.sum()} frames, {len(bsel)} bursts)')
        out.append('    ' + '; '.join(f'{n} {fmt(pt[j], cs[j])}' for j, n in enumerate(names)))


def tiebreak(d, rng, out, reg, cert_fn):
    """within-burst pairs in the same merged11 level with one certified frame and one not: P(certified is sharper)"""
    lv = np.digitize(d['p'], [0.10, CUT_LIKELY, CUT_SHARP])
    A = cert_fn(d)
    pairs = []
    for b in range(d['nb']):
        ix = np.flatnonzero(d['bi'] == b)
        for i in ix:
            for j in ix:
                if i < j and lv[i] == lv[j] and A[i] != A[j] and abs(np.log2(d['D'][i] / d['D'][j])) > 0.28:
                    c, n = (i, j) if A[i] else (j, i)
                    pairs.append((b, float(d['D'][c] < d['D'][n]), lv[i]))
    P = np.array(pairs) if pairs else np.zeros((0, 3))
    if len(P) == 0:
        out.append(f'\n[{reg}] tie-breaker: no pairs')
        return
    pt = P[:, 1].mean()
    bs = []
    for _ in range(NB):
        pick = rng.integers(0, d['nb'], d['nb'])
        vals = np.concatenate([P[P[:, 0] == b, 1] for b in pick])
        bs.append(vals.mean() if len(vals) else np.nan)
    out.append(
        f'\n[{reg}] tie-breaker (same level, one certified, |du| > 0.28): pairs {len(P)}, '
        f'bursts {len(np.unique(P[:, 0]))}, P(certified sharper) {fmt(pt, ci(bs))}; by level '
        + ', '.join(
            f'{["soft", "unsure", "likely", "sharp"][int(L)]} {P[P[:, 2] == L, 1].mean():.3f} '
            f'({int((P[:, 2] == L).sum())})'
            for L in np.unique(P[:, 2])
        )
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-item2', action='store_true')
    a = ap.parse_args()
    d = load(a.no_item2)
    rng = np.random.default_rng(14)
    out = [
        f'frames {len(d["D"])}, bursts {d["nb"]}, item 2 {"out" if a.no_item2 else "in"}; '
        f'base P(D<3) {(d["D"] < 3).mean():.3f}, P(D<2) {(d["D"] < 2).mean():.3f}'
    ]
    cert_table(d, rng, out)
    for reg, name, fn in (
        ('c', 'crop n>=2', lambda dd: dd['c_n'] >= 2),
        ('c', 'crop n>=4', lambda dd: dd['c_n'] >= 4),
        ('b', 'box n>=4', lambda dd: dd['b_n'] >= 4),
        ('b', 'box share>=0.02', lambda dd: dd['b_share'] >= 0.02),
    ):
        vs_merged(d, rng, out, reg, name, fn)
        tiebreak(d, rng, out, reg + ' ' + name, fn)
    txt = '\n'.join(out)
    print(txt)
    open(os.path.join(OUT, 'eval' + ('-no2' if a.no_item2 else '') + '.txt'), 'w').write(txt + '\n')


if __name__ == '__main__':
    main()
