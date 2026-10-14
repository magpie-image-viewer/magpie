# THROWAWAY analysis code (high-ISO ranker test, 2026-10-15). Not runtime. numpy (+ matplotlib for the plot) only.
"""Pairwise accuracy of per-frame scorers against the user's Pair Rating picks (HUMAN picks, not agent labels) in high-ISO series.

Input: the picks snapshot (csv: time,burst,a,b,pick,...) and features.csv of 01_features.py. A series qualifies with at least
MIN_PICKS frame-vs-frame non-tie picks after the replay (undo pops the last kept pick of the burst, marks are dropped, a pair
judged again keeps its last pick, anchor rows are excluded, ties are counted but not scored).

Scores are 'higher = sharper'. A pick row is correct when the picked frame has the higher scorer value; an exact scorer tie, or a
frame the scorer has no value for, counts half (explicit rule 'missing = tie'); 'defined' rows are those with a value for both frames.
mg_p (Fusion Score): the viewer gives none to these frames (AF mode multi); features.csv holds a counterfactual with the rated window
as the box. Where it has no p (overnoise) the row is 'missing' for mg_p; 'mg_p|lib_p' falls back to the box-only library p.
Bootstrap: over picks (2000 draws, percentile 95 % CI), and over series when there are 3 or more. One series alone gives a
pick-level CI, not a burst-level one. Picks share frames, so they are not independent.

Usage: python analysis-scripts/hiiso_rank/02_eval.py --picks <snapshot.csv> --feat <features.csv> --out <out dir>
"""

import argparse
import csv
import os

import numpy as np

FIRST = 6178  # file number of the first frame of series 0 (series k starts at FIRST + 30 k)
MIN_PICKS = 40  # frame-vs-frame non-tie picks a series needs to qualify
NBOOT = 2000
SCORERS = [
    'gd_z',
    'gd_rel',
    'bl_rel',
    'bl_x',
    'nn_run1',
    'nn_run2',
    'nn_run2s',
    'nn_run2-seed1',
    'mg_p',
    'lib_p',
    'neg_mach',
    'z_b2',
]
MARKS = ('unratable', 'ratable', 'motion')


def replay(path):
    """picks snapshot -> {series: [(winner, loser) ...]}, {series: n ties}, {series: n L}; indices are frame indices in the series"""
    kept = {}  # burst -> list of (pair, a, b, pick)
    for r in csv.DictReader(open(path)):
        b = r['burst']
        if r['a'].startswith('anchor:') or r['b'].startswith('anchor:'):
            continue
        st = kept.setdefault(b, [])
        if r['pick'] == 'undo':
            if st:
                st.pop()
        elif r['pick'] in MARKS or r['pick'] not in ('L', 'R', 'T'):
            continue
        else:
            st.append((frozenset((r['a'], r['b'])), r['a'], r['b'], r['pick']))
    out, ties, nl = {}, {}, {}
    for b, st in kept.items():
        s = (int(b.split('R52_')[1].split('.')[0]) - FIRST) // 30
        last = {}
        for pair, a, bb, pk in st:
            last[pair] = (a, bb, pk)
        for a, bb, pk in last.values():
            ia, ib = (int(x.split('R52_')[1].split('.')[0]) - FIRST - 30 * s for x in (a, bb))
            if pk == 'T':
                ties[s] = ties.get(s, 0) + 1
                continue
            out.setdefault(s, []).append((ia, ib) if pk == 'L' else (ib, ia))
            nl[s] = nl.get(s, 0) + (pk == 'L')
    return out, ties, nl


def bt(n, pairs, lam=0.1):
    """Bradley-Terry strength per frame (L2 on strengths, lam) by Newton steps; pairs = [(winner, loser)] -> array"""
    w = np.zeros(n)
    for _ in range(50):
        g, H = -lam * w, -lam * np.eye(n)
        for i, j in pairs:
            p = 1 / (1 + np.exp(-(w[i] - w[j])))
            g[i] += 1 - p
            g[j] -= 1 - p
            h = p * (1 - p)
            H[i, i] -= h
            H[j, j] -= h
            H[i, j] += h
            H[j, i] += h
        w -= np.linalg.solve(H, g)
    return w


def rank(x):
    """average ranks"""
    o = np.argsort(x, kind='mergesort')
    r = np.empty(len(x))
    r[o] = np.arange(len(x))
    for v in np.unique(x):
        m = x == v
        r[m] = r[m].mean()
    return r


def spearman(a, b):
    ra, rb = rank(a), rank(b)
    if ra.std() == 0 or rb.std() == 0:
        return float('nan')
    return float(np.corrcoef(ra, rb)[0, 1])


def kendall(a, b):
    """Kendall tau-b"""
    da, db = np.sign(a[:, None] - a[None]), np.sign(b[:, None] - b[None])
    iu = np.triu_indices(len(a), 1)
    x, y = da[iu], db[iu]
    den = np.sqrt((x != 0).sum() * (y != 0).sum())
    return float((x * y).sum() / den) if den else float('nan')


def credit(v, pairs):
    """per pick: 1 correct, 0 wrong, 0.5 tie or missing; and a defined flag -> arrays"""
    c, d = np.full(len(pairs), 0.5), np.zeros(len(pairs), bool)
    for n, (i, j) in enumerate(pairs):
        if np.isfinite(v[i]) and np.isfinite(v[j]):
            d[n] = True
            c[n] = 1.0 if v[i] > v[j] else (0.0 if v[i] < v[j] else 0.5)
    return c, d


def ci(x, rng, idx=None):
    """mean and bootstrap 95 % CI of x over picks"""
    if len(x) == 0:
        return float('nan'), float('nan'), float('nan')
    b = rng.integers(0, len(x), (NBOOT, len(x)))
    m = x[b].mean(1)
    return float(x.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def fmt(t):
    return f'{t[0]:.3f} [{t[1]:.3f}, {t[2]:.3f}]'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--picks', required=True)
    ap.add_argument('--feat', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    rng = np.random.default_rng(1)
    picks, ties, nl = replay(a.picks)
    F = {}
    for r in csv.DictReader(open(a.feat)):
        F.setdefault(int(r['series']), []).append(r)
    rep = []
    P = rep.append
    P(
        f'picks {os.path.basename(a.picks)}; features {os.path.basename(a.feat)}; human picks (Pair Rating), not agent labels'
    )
    P('series: picks(non-tie) / ties / frac L / qualifying')
    qual = []
    for s in sorted(picks):
        q = len(picks[s]) >= MIN_PICKS
        if q:
            qual.append(s)
        P(f'  S{s:02d}: {len(picks[s])} / {ties.get(s, 0)} / {nl.get(s, 0) / len(picks[s]):.2f} / {q}')
    S = {}  # per series: score arrays
    for s in qual:
        rows = sorted(F[s], key=lambda r: int(r['k']))
        n = len(rows)

        def col(c):
            return np.array([float(r[c]) if r[c] not in ('', 'None') else np.nan for r in rows])

        sc = {
            c: col(c)
            for c in [
                'gd_z',
                'gd_rel',
                'bl_rel',
                'bl_x',
                'nn_run1',
                'nn_run2',
                'nn_run2s',
                'nn_run2-seed1',
                'lib_p',
                'z_b2',
            ]
        }
        sc['mg_p'] = col('mg_p')
        sc['neg_mach'] = -col('mach')
        reg = np.array([int(r['registered']) for r in rows], bool)
        for c in sc:
            sc[c] = np.where(reg, sc[c], np.nan)
        sc['mg_p|lib_p'] = np.where(np.isfinite(sc['mg_p']), sc['mg_p'], sc['lib_p'])
        S[s] = dict(sc=sc, n=n, reg=reg)
        S[s]['bt'] = bt(n, picks[s])
        P(
            f'S{s:02d}: registered {int(reg.sum())}/{n}; mg_p present {int(np.isfinite(sc["mg_p"]).sum())}; lib_p present {int(np.isfinite(sc["lib_p"]).sum())}; '
            f'mach present {int(np.isfinite(sc["neg_mach"]).sum())}'
        )
    names = SCORERS + ['mg_p|lib_p']
    # 1) agreement with the BT order (frames that were in at least one pick, with a scorer value)
    P('\nSpearman / Kendall of scorer vs human BT score (registered frames with a value; n frames)')
    for s in qual:
        d = S[s]
        inpick = np.zeros(d['n'], bool)
        for i, j in picks[s]:
            inpick[[i, j]] = True
        P(f'  S{s:02d}:')
        for c in names:
            v = d['sc'][c]
            m = inpick & np.isfinite(v)
            if m.sum() >= 5:
                P(
                    f'    {c:14s} n={int(m.sum()):2d} rho={spearman(v[m], d["bt"][m]):+.2f} tau={kendall(v[m], d["bt"][m]):+.2f}'
                )
            else:
                P(f'    {c:14s} n={int(m.sum()):2d} (too few)')
    # 2) accuracy
    cred = {}  # (series, scorer) -> (credit, defined)
    for s in qual:
        for c in names:
            cred[s, c] = credit(S[s]['sc'][c], picks[s])
    P(
        '\nPairwise accuracy over human non-tie picks. all = every pick, missing counts half (rule "missing = tie"); defined = picks where both frames have a value'
    )
    for grp, ss in [(f'S{s:02d}', [s]) for s in qual] + [('pooled', qual)]:
        P(f'  {grp}: {sum(len(picks[s]) for s in ss)} picks')
        for c in names:
            cr = np.concatenate([cred[s, c][0] for s in ss])
            df = np.concatenate([cred[s, c][1] for s in ss])
            P(
                f'    {c:14s} all {fmt(ci(cr, rng))}  defined n={int(df.sum()):3d} {fmt(ci(cr[df], rng)) if df.sum() else "-"}'
            )
    # 3) paired differences on the same pick rows
    P(
        '\nPaired difference in accuracy (scorer - base) on the same pick rows, bootstrap over picks. mg_p base: only rows where mg_p is defined; others base: all rows (missing = half)'
    )
    for base in ['mg_p', 'gd_z']:
        for grp, ss in [(f'S{s:02d}', [s]) for s in qual] + [('pooled', qual)]:
            cb = np.concatenate([cred[s, base][0] for s in ss])
            db = np.concatenate([cred[s, base][1] for s in ss])
            msk = db if base == 'mg_p' else np.ones(len(cb), bool)
            if msk.sum() < 5:
                P(f'  vs {base} {grp}: {int(msk.sum())} rows (too few)')
                continue
            P(f'  vs {base} {grp}: {int(msk.sum())} rows')
            for c in names:
                if c == base:
                    continue
                cc = np.concatenate([cred[s, c][0] for s in ss])
                P(f'    {c:14s} {fmt(ci((cc - cb)[msk], rng))}')
    if len(qual) >= 3:
        P(
            '\nSeries-level bootstrap (resample series, pooled pick mean), accuracy of each scorer (missing = half) and paired diff vs gd_z'
        )
        k = len(qual)
        b = rng.integers(0, k, (NBOOT, k))
        for c in names:
            cs = [cred[s, c][0] for s in qual]
            gs = [cred[s, 'gd_z'][0] for s in qual]
            acc, dif = [], []
            for bb in b:
                x = np.concatenate([cs[i] for i in bb])
                y = np.concatenate([gs[i] for i in bb])
                acc.append(x.mean())
                dif.append((x - y).mean())
            full = np.concatenate(cs)
            P(
                f'  {c:14s} acc {full.mean():.3f} [{np.percentile(acc, 2.5):.3f}, {np.percentile(acc, 97.5):.3f}]  diff vs gd_z {(full - np.concatenate(gs)).mean():+.3f} [{np.percentile(dif, 2.5):+.3f}, {np.percentile(dif, 97.5):+.3f}]'
            )
    # 4) S06 table and plot
    if 6 in S:
        d = S[6]
        o = np.argsort(-d['bt'])
        cols = ['gd_z', 'bl_rel', 'nn_run2', 'nn_run2s', 'nn_run2-seed1', 'lib_p', 'z_b2', 'neg_mach']
        with open(os.path.join(a.out, 's06_by_bt.csv'), 'w', newline='') as f:
            w = csv.writer(f)
            w.writerow(['rank', 'frame_k', 'bt'] + cols)
            for r, k in enumerate(o):
                w.writerow([r + 1, k, f'{d["bt"][k]:.3f}'] + [f'{d["sc"][c][k]:.4g}' for c in cols])
        try:
            import matplotlib

            matplotlib.use('Agg')
            import matplotlib.pyplot as plt

            fig, ax = plt.subplots(len(cols) + 1, 1, figsize=(9, 14), sharex=True)
            ax[0].plot(d['bt'][o], 'ko-')
            ax[0].set_ylabel('human BT')
            for a_, c in zip(ax[1:], cols):
                a_.plot(d['sc'][c][o], 'o-', ms=3)
                a_.set_ylabel(c)
            ax[-1].set_xlabel('frames of S06, human best (left) to worst')
            fig.tight_layout()
            fig.savefig(os.path.join(a.out, 's06_by_bt.png'), dpi=80)
        except Exception as e:  # noqa: BLE001
            P(f'plot failed: {e}')
    open(os.path.join(a.out, 'report.txt'), 'w').write('\n'.join(rep) + '\n')
    print('\n'.join(rep))


if __name__ == '__main__':
    main()
