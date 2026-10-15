# THROWAWAY analysis code (Band Ladder weight refit on the final human picks, 2026-10-15). Not runtime. numpy only.
"""Refit of the Band Ladder ramp weight W (field/bandladder.py W_TERM, GATE_LN0, GATE_LNW) on the user's FINAL HUMAN picks.

Reuses 04_fit_bl_weight.py (set P pairs with the stored merged11 offset; high-ISO series pairs with no offset, Green Detail
logit 2.19 x gd_rel as the base). Differences to the first fit: series 0..11 (S06 and S08..S11 added; series 12 has no
features; bursts beyond series 12 in the picks file are not scored), the picks file is replayed here so that each final pair
keeps its note ('top' = the top-frames round, direct comparison of the best frames), and the fit takes pair weights.
Variants (all ramp gate, leave-one-burst-out with the grid re-selected per fold, burst = series for the high-ISO rows):
  all      every pair weight 1
  topx3    top pairs weight 3, others 1
  toponly  fit on top pairs only (weight 0 elsewhere); held-out rows are still every pair
each with and without S07 (S07 picks were made on the small plant in the back; the first fit's constants are no-S07).
Reference arms on the same held-out pairs: Green Detail only (W = 0, the shipped score) and the current constants
(5.27, 0.60, 0.25, not refit). Also pair accuracy of Band Ladder alone, Green Detail alone, and the combination on the top pairs.
CIs: bootstrap 2000 draws over bursts (a burst drawn k times weighs k) and over pairs.
Usage: python 09_refit.py <picks snapshot> <features.csv of 03_noise_features.py, series 0..11> <out dir>   (env MAGPIE_DATA)
"""

import csv
import importlib.util
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('fit04', os.path.join(HERE, '04_fit_bl_weight.py'))
m4 = importlib.util.module_from_spec(spec)
sys.modules['fit04'] = m4
spec.loader.exec_module(m4)
S0 = m4.S0
WGD = m4.WGD
CUR = (5.27, 0.60, 0.25)  # current constants: W, L0, w
FIRST = 6178
MARKS = ('unratable', 'ratable', 'motion')
RAMP = [(l0, w) for shape, l0, w in m4.GRID if shape == 'ramp']


def replay(path):
    """picks csv -> {series: [(winner, loser, is_top)]}; last pick of a pair counts, undo pops, ties/marks/anchors skipped"""
    kept = {}
    for r in csv.DictReader(open(path)):
        if r['a'].startswith('anchor:') or r['b'].startswith('anchor:'):
            continue
        st = kept.setdefault(r['burst'], [])
        if r['pick'] == 'undo':
            if st:
                st.pop()
        elif r['pick'] in MARKS or r['pick'] not in ('L', 'R', 'T'):
            continue
        else:
            st.append((frozenset((r['a'], r['b'])), r['a'], r['b'], r['pick'], r['note'] == 'top'))
    out = {}
    for b, st in kept.items():
        s = (int(b.split('R52_')[1].split('.')[0]) - FIRST) // 30
        last = {}
        for pair, a, bb, pk, top in st:
            last[pair] = (a, bb, pk, top)
        for a, bb, pk, top in last.values():
            if pk == 'T':
                continue
            ia, ib = (int(x.split('R52_')[1].split('.')[0]) - FIRST - 30 * s for x in (a, bb))
            out.setdefault(s, []).append((ia, ib, top) if pk == 'L' else (ib, ia, top))
    return out


def build_h(picks, feats, series):
    """high-ISO series dict as m4.build_h, plus the per-pair top flag"""
    F = {}
    for p in feats:
        for r in csv.DictReader(open(p)):
            F.setdefault(int(r['series']), []).append(r)
    off = 0
    out = dict(burst=[], iso=[], ln=[], off=[], x=[], t=[], I=[], J=[], top=[])
    for s in series:
        rows = sorted(F[s], key=lambda r: int(r['k']))
        col = lambda c: np.array([m4.num(r[c]) for r in rows])
        reg = np.array([int(r['registered']) for r in rows], bool)
        t = np.clip(col('bl_rel') / 5.0, -0.6, 0.5)
        x = col('gd_rel')
        ok = reg & np.isfinite(t) & np.isfinite(x)
        out['burst'] += [1000 + s] * len(rows)
        out['iso'] += list(col('iso'))
        out['ln'] += list(np.log2(col('rb_sn') / S0))
        out['off'] += [math.nan] * len(rows)
        out['x'] += list(np.where(ok, x, np.nan))
        out['t'] += list(np.where(ok, t, np.nan))
        for w, l, top in picks.get(s, []):
            out['I'].append(off + w)
            out['J'].append(off + l)
            out['top'].append(top)
        off += len(rows)
    for k in out:
        out[k] = np.array(out[k])
    out['I'], out['J'] = out['I'].astype(int), out['J'].astype(int)
    out['top'] = out['top'].astype(bool)
    out['S'] = np.ones(len(out['I']))
    return out


def merge(a, b):
    n = len(a['burst'])
    o = {k: np.concatenate([a[k], b[k]]) for k in ('burst', 'iso', 'ln', 'off', 'x', 't')}
    o['I'] = np.concatenate([a['I'], b['I'] + n])
    o['J'] = np.concatenate([a['J'], b['J'] + n])
    o['S'] = np.concatenate([a['S'], b['S']])
    o['top'] = np.concatenate([np.zeros(len(a['I']), bool), b['top']])
    return o


def prep(D):
    """m4.prep plus top flag, raw x and t differences (for the single-scorer arms); returns (pairs, n dropped)"""
    I, J, S = D['I'], D['J'], D['S']
    ok = np.isfinite(D['x'][I]) & np.isfinite(D['x'][J]) & np.isfinite(D['t'][I]) & np.isfinite(D['t'][J])
    ok &= np.isfinite(D['ln'][I]) & np.isfinite(D['ln'][J])
    I, J, S, top = I[ok], J[ok], S[ok], D['top'][ok]
    off = np.nan_to_num(D['off'], nan=0.0)
    bothoff = np.isfinite(D['off'][I]) & np.isfinite(D['off'][J])
    off_d = np.where(bothoff, off[I] - off[J], 0.0) * S
    gd = (D['x'][I] - D['x'][J]) * S
    return dict(
        I=I,
        J=J,
        S=S,
        base=off_d + WGD * gd,
        gd=gd,
        bl=(D['t'][I] - D['t'][J]) * S,
        top=top,
        ti=D['t'][I] * S,
        tj=D['t'][J] * S,
        li=D['ln'][I],
        lj=D['ln'][J],
        burst=D['burst'][I],
        iso=D['iso'][I],
    ), len(D['I']) - len(I)


def newton(f, base, wt, lam=0.01, iters=40):
    """weighted W of P(win) = sigmoid(base + W f), ridge lam; returns (W, weighted log likelihood)"""
    w = 0.0
    for _ in range(iters):
        z = base + w * f
        q = 1 / (1 + np.exp(-np.clip(z, -30, 30)))
        g = np.sum(wt * f * (q - 1)) + lam * w
        h = np.sum(wt * f * f * q * (1 - q)) + lam
        w -= g / h
    z = base + w * f
    return w, float(-np.sum(wt * np.logaddexp(0, -z)) - 0.5 * lam * w * w)


def fit(Q, wt):
    """best ramp (L0, w, W, ll) on the grid by weighted log likelihood"""
    best = None
    for l0, w in RAMP:
        W, ll = newton(m4.feat(Q, 'ramp', l0, w), Q['base'], wt)
        if best is None or ll > best[3]:
            best = (float(l0), float(w), float(W), ll)
    return best


def lobo(Q, wt):
    """held-out credit of the refit, the fold fits"""
    cm, fits = np.zeros(len(Q['base'])), {}
    for b in np.unique(Q['burst']):
        te = Q['burst'] == b
        l0, w, W, _ = fit(m4.sub(Q, ~te), wt[~te])
        T = m4.sub(Q, te)
        cm[te] = m4.credit(T['base'] + W * m4.feat(T, 'ramp', l0, w))
        fits[b] = (l0, w, W)
    return cm, fits


def arms(Q):
    """credit per pair of the fixed arms: GD only (shipped), current constants, BL alone, GD alone"""
    cur = m4.credit(Q['base'] + CUR[0] * m4.feat(Q, 'ramp', CUR[1], CUR[2]))
    return dict(shipped=m4.credit(Q['base']), cur=cur, bl_alone=m4.credit(Q['bl']), gd_alone=m4.credit(Q['gd']))


def fmt(b):
    return '%.3f [%.3f, %.3f]' % b[:3] if b[3] else 'n/a'


def fmtd(b):
    return '%+.3f [%+.3f, %+.3f]' % b[:3] if b[3] else 'n/a'


def main():
    picks_csv, feat_csv, outdir = sys.argv[1:4]
    os.makedirs(outdir, exist_ok=True)
    rng = np.random.default_rng(9)
    picks = replay(picks_csv)
    D = merge(m4.build_p(), build_h(picks, (feat_csv,), range(12)))
    Q, dropped = prep(D)
    is_h = Q['burst'] >= 1000
    out = ['human picks (Pair Rating, final), not agent labels; picks %s' % os.path.basename(picks_csv)]
    out.append(
        'pairs used: P %d (%d bursts), high-ISO %d (%d series), of which top %d; dropped for a missing reading %d'
        % (
            (~is_h).sum(),
            len(np.unique(Q['burst'][~is_h])),
            is_h.sum(),
            len(np.unique(Q['burst'][is_h])),
            Q['top'].sum(),
            dropped,
        )
    )
    for s in sorted(np.unique(Q['burst'][is_h])):
        mk = Q['burst'] == s
        out.append('  S%02d pairs %d top %d' % (s - 1000, mk.sum(), (mk & Q['top']).sum()))
    groups = [
        ('top pairs', Q['top']),
        ('high-ISO all', is_h),
        ('P only', ~is_h),
        ('pooled', np.ones(len(is_h), bool)),
        ('ISO>=6400', Q['iso'] >= 6400),
        ('ISO>=6400 non-top highISO', (Q['iso'] >= 6400) & is_h & ~Q['top']),
    ]
    for tag, keep in (('with S07', np.ones(len(is_h), bool)), ('without S07', Q['burst'] != 1007)):
        Qk = m4.sub(Q, keep)
        A = arms(Qk)
        for vname, wt in (
            ('all', np.ones(len(Qk['base']))),
            ('topx3', np.where(Qk['top'], 3.0, 1.0)),
            ('toponly', Qk['top'].astype(float)),
        ):
            full = fit(Qk, wt)
            cm, fits = lobo(Qk, wt)
            arr = np.array(list(fits.values()))
            out.append('\n==== %s, %s' % (vname, tag))
            out.append(
                'in-sample ramp: L0 %.2f w %.2f W %.3f (weighted ll %.1f); current W %.2f L0 %.2f w %.2f'
                % (*full[:3][::1], full[3], *CUR)
            )
            for i, n in enumerate(('L0', 'w', 'W')):
                lo, hi = arr[:, i].min(), arr[:, i].max()
                ref = (CUR[1], CUR[2], CUR[0])[i]
                out.append(
                    'fold %s %.2f..%.2f (median %.2f, IQR %.2f..%.2f); in-sample %.2f; current %.2f %s fold range'
                    % (
                        n,
                        lo,
                        hi,
                        np.median(arr[:, i]),
                        *np.percentile(arr[:, i], [25, 75]),
                        full[i],
                        ref,
                        'inside' if lo <= ref <= hi else 'OUTSIDE',
                    )
                )
            out.append(
                '%-26s %5s %4s | %-20s %-20s %-20s | %-22s %-22s | %-22s'
                % (
                    'group',
                    'pairs',
                    'bur.',
                    'refit LOBO',
                    'current const',
                    'GD only (shipped)',
                    'refit-GD burst CI',
                    'refit-current burst CI',
                    'refit-current pair CI',
                )
            )
            for g, mk0 in groups:
                mk = mk0[keep]
                if mk.sum() == 0:
                    continue
                a = m4.boot(Qk, cm, mk, rng)
                c = m4.boot(Qk, A['cur'], mk, rng)
                s = m4.boot(Qk, A['shipped'], mk, rng)
                d1 = m4.boot(Qk, cm - A['shipped'], mk, rng)
                d2 = m4.boot(Qk, cm - A['cur'], mk, rng)
                d3 = m4.boot(Qk, cm - A['cur'], mk, rng, False)
                out.append(
                    '%-26s %5d %4d | %-20s %-20s %-20s | %-22s %-22s | %-22s'
                    % (g, a[3], len(np.unique(Qk['burst'][mk])), fmt(a), fmt(c), fmt(s), fmtd(d1), fmtd(d2), fmtd(d3))
                )
            if vname == 'all':
                out.append('-- single scorers (fixed, no fit), accuracy with half credit for a tie')
                for g, mk0 in groups[:3]:
                    mk = mk0[keep]
                    if mk.sum() == 0:
                        continue
                    r = [m4.boot(Qk, A[k], mk, rng) for k in ('bl_alone', 'gd_alone', 'cur')]
                    r.append(m4.boot(Qk, cm, mk, rng))
                    out.append(
                        '%-26s %5d | BL alone %s | GD alone %s | current combo %s | refit combo %s'
                        % (g, r[0][3], fmt(r[0]), fmt(r[1]), fmt(r[2]), fmt(r[3]))
                    )
    open(os.path.join(outdir, 'refit.txt'), 'w').write('\n'.join(out) + '\n')
    print('\n'.join(out))


if __name__ == '__main__':
    main()
