# SPDX-License-Identifier: GPL-3.0-or-later
"""Twig-crossing test between two settings: does the AF box stay on the bird
through a foreground twig? From af_bird.py's *_frames.csv (bird-sim.html or
bird-sim2.html with twigs=1).

This is the cleaned, parameterised form of analysis-scripts/an15/lib15.py and
primary15.py (reports notes/AF-BATCH15-ANALYSIS.md and AF-BATCH15-VALIDATION.md).
With the batch 15 arguments below it prints the same numbers as
analysis-scripts/an15/primary15.txt.

Definitions (the batch 15 primary, declared before shooting):
  flight stills  t_ms >= 0 and bird_in == 1, sorted by t_ms
  crossing       maximal run of flight stills with occl > THR (default 0)
  on (strict)    af_mode == 'single' and af_overlap >= 0.25 and af_frozen != 1
  on (loose)     af_overlap >= 0.25 (the af_compare.py variant)
  eligible       the run does not start at the first flight still, the flight still
                 before it is 'on', and a clear flight still follows the run
  held           'on' at the first clear flight still after the run
  unit           the first eligible crossing per takeoff; the first WARMUP flights
                 (capture order) are excluded from the primary
Test: exact conditional test stratified by flight type (scen), conditional MLE
and exact CI of the common odds ratio, Mantel-Haenszel risk difference with the
Sato CI, and a stratified bootstrap CI (takeoffs resampled within type x arm).
Differences are arm 1 minus arm 2 (--arms order).

Usage
  python3 core/af_twig.py CSV [--by AFTrackingSensitivity] [--arms -2,2] [--warmup 4]
          [--thr 0] [--on strict|loose] [--boot 20000] [--seed 15] [--power]
          [--list] [--csv OUT.csv]

  CSV       one af_bird.py *_frames.csv (one session)
  --by      column that defines the arms (default AFTrackingSensitivity)
  --arms    the two arm values, arm 1 first (default: the two values found, ascending)
  --warmup  flights excluded at the start of the session (default 4)
  --thr     occlusion threshold that makes a still part of a crossing (default 0.0)
  --on      box-on rule: strict (default) or loose
  --power   simulate the power of the primary test at this n (4000 runs per effect size)
  --list    print the per-takeoff listing
  --csv     write one row per takeoff (primary crossing) to this file

Reproduce the batch 15 primary:
  python3 core/af_twig.py cr3/batch15/bird_frames.csv --arms -2,2 --power --list
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from af_stats import exact_or_ci, exact_strat, mh_rd, strat_boot_rd  # noqa: E402

SHORT = {'AFTrackingSensitivity': 'TS', 'AFAccelDecelTracking': 'AD'}
TYPE = {
    1: 'slow',
    2: 'medium',
    3: 'fast',
    4: 'looks-away',
    5: 'fast+turn',
    11: 'wander',
    12: 'zigzag',
    13: 'stop-go',
    14: 'dart',
    15: 'hover',
    16: 'straight',
}


def load(path, by):
    d = pd.read_csv(path, low_memory=False)
    d = d[d.status == 'ok'].copy()
    d['ts'] = pd.to_datetime(d.time.str[:22], format='%Y:%m:%d %H:%M:%S.%f')
    d['arm'] = pd.to_numeric(d[by], errors='coerce')
    d['af_frozen'] = d['af_frozen'].fillna(0)
    d['af_overlap'] = d['af_overlap'].fillna(0)
    d['occl'] = d['occl'].fillna(0)
    d['on_s'] = (d.af_mode == 'single') & (d.af_overlap >= 0.25) & (d.af_frozen != 1)
    d['on_l'] = d.af_overlap >= 0.25
    return d


def takeoff_table(d):
    """one row per takeoff in capture-time order; flight = 1-based order in the session"""
    g = d.groupby('takeoff')
    t = pd.DataFrame(dict(arm=g.arm.first(), scen=g.scen.first(), t0=g.ts.min(), zh=g.z_head_mm.median()))
    t = t.sort_values('t0').reset_index()
    t['flight'] = np.arange(1, len(t) + 1)
    t['tmin'] = (t.t0 - t.t0.iloc[0]).dt.total_seconds() / 60
    t['run'] = (t.arm != t.arm.shift()).cumsum()  # runs of consecutive flights at the same setting
    t['type'] = t.scen.map(TYPE)
    return t


def crossings(seq, thr=0.0, on='on_s'):
    """all twig crossings of one takeoff (flight stills only), with eligibility and outcome"""
    s = seq[(seq.t_ms >= 0) & (seq.bird_in == 1)].sort_values('t_ms')
    occ = s.occl.values > thr
    onv = s[on].values
    t = s.t_ms.values
    out = []
    i, n, k = 0, len(s), 0
    while i < n:
        if not occ[i]:
            i += 1
            continue
        j = i
        while j < n and occ[j]:
            j += 1
        rec = dict(
            k=k,
            t_start=int(t[i]),
            t_clear=int(t[j]) if j < n else np.nan,
            n_occ=j - i,
            max_occl=float(s.occl.values[i:j].max()),
            pre_on=bool(i > 0 and onv[i - 1]),
            has_clear=j < n,
            held=bool(onv[j]) if j < n else np.nan,
            file_pre=s.file.values[i - 1] if i > 0 else None,
            file_clear=s.file.values[j] if j < n else None,
        )
        rec['eligible'] = rec['pre_on'] and rec['has_clear']
        out.append(rec)
        k += 1
        i = j
    return out


def per_takeoff(d, t, thr, on):
    rows = []
    for _, r in t.iterrows():
        cs = crossings(d[d.takeoff == r.takeoff], thr, on)
        c = next((x for x in cs if x['eligible']), None)
        why = ''
        if c is None:
            if not cs:
                why = 'no crossing'
            elif not any(x['pre_on'] for x in cs):
                why = 'box off before every crossing'
            else:
                why = 'no clear still after'
        rows.append(
            dict(
                flight=r.flight,
                takeoff=r.takeoff,
                arm=r.arm,
                scen=r.scen,
                type=r.type,
                run=r.run,
                tmin=r.tmin,
                zh=r.zh,
                ncross=len(cs),
                elig=c is not None,
                why=why,
                cross_k=c['k'] if c else np.nan,
                t_start=c['t_start'] if c else np.nan,
                t_clear=c['t_clear'] if c else np.nan,
                n_occ=c['n_occ'] if c else np.nan,
                max_occl=c['max_occl'] if c else np.nan,
                held=float(c['held']) if c else np.nan,
                file_pre=c['file_pre'] if c else None,
                file_clear=c['file_clear'] if c else None,
            )
        )
    return pd.DataFrame(rows)


def report(Q, label, a1, a2, B, seed, pre=''):
    L1, L2 = f'{a1:+g}', f'{a2:+g}'
    P1 = f'{pre} {L1}'.strip()
    E = Q[Q.elig]
    print(f'\n=== {label}: {len(Q)} takeoffs, {len(E)} with an eligible crossing ===')
    ne = Q[~Q.elig]
    if len(ne):
        print(
            '  not counted (no eligible crossing): '
            + '; '.join(f'flight {x.flight} arm {x.arm:+.0f} {x.type} ({x.why})' for x in ne.itertuples())
        )
    tabs = []
    print(f"  {'type':7} {P1 + ' held':>12} {(pre + ' ' + L2).strip() + ' held':>12}   RD ({L1} minus {L2})")
    for sc in sorted(E.scen.unique()):
        a = E[(E.scen == sc) & (E.arm == a1)].held
        b = E[(E.scen == sc) & (E.arm == a2)].held
        tabs.append((int(a.sum()), len(a), int(b.sum()), len(b)))
        fz = exact_strat([tabs[-1]])
        print(
            f'  {TYPE.get(sc, sc):7} {int(a.sum()):4d}/{len(a):<3d} {a.mean():4.0%} {int(b.sum()):4d}/{len(b):<3d} {b.mean():4.0%}   '
            f'{a.mean() - b.mean():+.3f}   Fisher p = {fz["p_two"]:.3f}'
        )
    a = E[E.arm == a1].held
    b = E[E.arm == a2].held
    print(
        f'  {"pooled":7} {int(a.sum()):4d}/{len(a):<3d} {a.mean():4.0%} {int(b.sum()):4d}/{len(b):<3d} {b.mean():4.0%}   crude {a.mean() - b.mean():+.3f}'
    )
    ex = exact_strat(tabs)
    mle, lo, hi = exact_or_ci(tabs)
    rd, rlo, rhi = mh_rd(tabs)
    cells = {
        s: (
            E[(E.scen == s) & (E.arm == a1)].held.values.astype(float),
            E[(E.scen == s) & (E.arm != a1)].held.values.astype(float),
        )
        for s in sorted(E.scen.unique())
    }
    cells = {s: (x if len(x) else None, y if len(y) else None) for s, (x, y) in cells.items()}
    brd, blo, bhi = strat_boot_rd(cells, np.random.default_rng(seed), B=B)
    print(
        f'  exact conditional test stratified by type: S = {ex["S"]} held at {P1} (E0 = {ex["ES"]:.2f}),'
        f' two-sided p = {ex["p_two"]:.3f} (mid-p {ex["p_mid_two"]:.3f}); one-sided P(S >= obs) = {ex["p_ge"]:.3f}, P(S <= obs) = {ex["p_le"]:.3f}'
    )
    print(f'  common odds ratio ({P1} vs {L2}), conditional MLE {mle:.2f}, exact 95% CI [{lo:.2f}, {hi:.2f}]')
    print(
        f'  MH risk difference {L1} minus {L2}: {rd * 100:+.1f} pts, 95% CI (Sato) [{rlo * 100:+.1f}, {rhi * 100:+.1f}];'
        f' stratified bootstrap ({B // 1000}k, takeoffs within type x arm) [{blo * 100:+.1f}, {bhi * 100:+.1f}]'
    )
    return tabs


def power_section(tab, seed, a1, a2):
    rng = np.random.default_rng(seed)
    ns = [(n1, n0) for _, n1, _, n0 in tab]
    p0 = [(x1 + x0) / (n1 + n0) for x1, n1, x0, n0 in tab]

    def power(delta, B=4000):
        rej = 0
        for _ in range(B):
            tabs = []
            for (n1, n0), p in zip(ns, p0):
                q1 = np.clip(p + delta * n0 / (n1 + n0), 0, 1)
                q0 = np.clip(p - delta * n1 / (n1 + n0), 0, 1)
                tabs.append((rng.binomial(n1, q1), n1, rng.binomial(n0, q0), n0))
            rej += exact_strat(tabs)['p_two'] < 0.05
        return rej / B

    print(
        f'\n=== power of the primary test at this n (per type n({a1:+g})/n({a2:+g}) = {ns}, null held rates per type {[round(x, 2) for x in p0]}) ==='
    )
    print(
        f'  true RD ({a1:+g} minus {a2:+g}, same in every type, rates centred on the pooled rate)  ->  power at two-sided alpha 0.05'
    )
    for g in [-0.40, -0.30, -0.25, -0.20, -0.15, -0.10, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40]:
        print(f'  RD {g * 100:+4.0f} pts: power {power(g):.2f}')
    print('  (MDE at 80% power = smallest |RD| in the grid with power >= 0.80, read in each direction above)')
    obs_rd = mh_rd(tab)[0]
    print(
        f'  power at the observed RD ({obs_rd * 100:+.1f} pts): {power(obs_rd):.2f}  (post-hoc; only a restatement of p)'
    )
    print(f'  power for the batch 7 effect size (+38 pts): {power(0.38):.2f}')


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument('csv', help='one af_bird.py *_frames.csv (one session)')
    ap.add_argument('--by', default='AFTrackingSensitivity')
    ap.add_argument('--arms', help='two arm values, arm 1 first')
    ap.add_argument('--warmup', type=int, default=4)
    ap.add_argument('--thr', type=float, default=0.0)
    ap.add_argument('--on', choices=('strict', 'loose'), default='strict')
    ap.add_argument('--boot', type=int, default=20000)
    ap.add_argument('--seed', type=int, default=15)
    ap.add_argument('--power', action='store_true')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--csv', dest='out_csv')
    a = ap.parse_args(argv)

    d = load(a.csv, a.by)
    t = takeoff_table(d)
    arms = [float(v) for v in a.arms.split(',')] if a.arms else sorted(t.arm.dropna().unique())
    if len(arms) != 2:
        sys.exit(f'need exactly two arms of {a.by}, found {arms}; use --arms')
    a1, a2 = arms
    P = per_takeoff(d, t, a.thr, 'on_s' if a.on == 'strict' else 'on_l')
    P['warm'] = P.flight <= a.warmup
    P = P[P.arm.isin(arms)]
    pre = SHORT.get(a.by, a.by)
    report(P, f'all {len(P)} flights', a1, a2, a.boot, a.seed, pre)
    tab = report(
        P[~P.warm],
        f'PRIMARY: flights {a.warmup + 1}+ (first {a.warmup} flights = warm-up, excluded)',
        a1,
        a2,
        a.boot,
        a.seed,
        pre,
    )
    if a.power:
        power_section(tab, a.seed, a1, a2)
    if a.list:
        print('\n=== per-takeoff listing (primary crossing) ===')
        print(
            f"{'flt':>3} {'tk':>3} {'arm':>3} {'type':>6} {'run':>3} {'z_head':>6} {'#cr':>3} {'elig':>4} {'k':>2} {'t_start':>7} {'t_clear':>7} {'n_occ':>5} {'maxocc':>6} {'held':>4} file_pre / file_clear"
        )
        for x in P.itertuples():
            print(
                f'{x.flight:3d} {x.takeoff:3d} {x.arm:+3.0f} {x.type:>6} {x.run:3d} {x.zh:6.0f} {x.ncross:3d} {str(x.elig)[0]:>4} '
                f'{x.cross_k if x.elig else "-":>2} {x.t_start if x.elig else "":>7} {x.t_clear if x.elig else "":>7} '
                f'{x.n_occ if x.elig else "":>5} {x.max_occl if x.elig else "":>6} {("" if not x.elig else int(x.held)):>4} '
                f'{x.file_pre or ""} / {x.file_clear or ""}'
                + ('   warm-up' if x.warm else '')
                + (f'   ({x.why})' if not x.elig else '')
            )
    if a.out_csv:
        P.to_csv(a.out_csv, index=False)


if __name__ == '__main__':
    main()
