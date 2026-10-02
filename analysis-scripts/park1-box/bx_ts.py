"""TS -2 vs TS +2 (both A/D +2): box on the bird after takeoff, and box behaviour on perched birds in clutter
(FIELD-PARK1-BOX.md §4).

usage: python3 bx_ts.py > ts.txt

Part A = the pre-declared secondary box endpoint (FIELD-PARK1-ANALYSIS.md §4.1 item 6):
  sample  takeoff = yes (main rater), af_on_bird_pre = yes (so t0 >= 1), not the session's first 2 takeoffs in time
          order (B1, B2), >= 5 frames t0..t0+14 with a box_on_bird call (yes/no/none; unclear dropped)
  outcome share of those frames with box_on_bird = yes
  test    unpaired two-sided permutation over takeoffs; sensitivities: time-block stratum, run-level exact
          permutation (cluster), fly-only, >= 3 frames, clutter stratum, 6-25 m, bare lens only, first-2 = B1+B3.
Part B (exploratory): fate at first loss by TS (Canon: TS - = 'locked on' holds the old position; + = switches),
  Kaplan-Meier S(k) by TS.
Part C (exploratory): perched frames (no-takeoff bursts + pre-t0 of takeoff bursts): jump rate, no-subject share,
  head share, flip rate by TS, overall and within rater clutter = some/dense; run-level permutation.
MDE = 2.8 x bootstrap SE of the difference.
"""

import numpy as np, pandas as pd
from bx_load import OUT
from bx_stats import boot, diff_boot, mean_of, pooled, fmt, run_perm, strat_perm
from bx_fate import prep, fate, km

f = pd.read_pickle(OUT + 'frames_box2.pkl')
b = pd.read_csv(OUT + 'bursts_box.csv', index_col=0)
A, Bl = 'TS-2 AD+2', 'TS+2 AD+2'
RNG = np.random.default_rng(7)


def perm_takeoffs(d, col='share_on', n=20000, strata=None):
    x = d[col].values
    g = (d.set == Bl).values
    obs = x[g].mean() - x[~g].mean()
    if strata is None:
        st = [np.arange(len(d))]
    else:
        st = [
            np.flatnonzero(pd.factorize(d[strata].astype(str).agg('|'.join, axis=1))[0] == k)
            for k in range(d[strata].astype(str).agg('|'.join, axis=1).nunique())
        ]
    cnt = 0
    for _ in range(n):
        G = g.copy()
        for s in st:
            G[s] = RNG.permutation(G[s])
        if G.sum() == 0 or (~G).sum() == 0:
            continue
        cnt += abs(x[G].mean() - x[~G].mean()) >= abs(obs) - 1e-12
    return obs, (cnt + 1) / (n + 1)


def endpoint(sample_B, minf=5):
    t = prep(f, sample_B)
    tk = fate(t).join(
        b[['run', 'set', 'tone', 'clutter', 'ttype', 'fd_m', 'ext', 'block', 'species', 'area', 'bird_px']]
    )
    return tk[tk.n_rated >= minf]


def report(tk, name, strata_list=(('block',), ('clutter',))):
    a, c = tk[tk.set == A], tk[tk.set == Bl]
    d = diff_boot(a.assign(one=1), c.assign(one=1), mean_of('share_on'), cl='one', n=4000)  # over takeoffs
    dr = diff_boot(a, c, mean_of('share_on'), cl='run', n=4000)  # over runs
    obs, p = perm_takeoffs(tk)
    s = (
        '%-26s n %d vs %d (runs %d vs %d): TS-2 %.2f  TS+2 %.2f  diff(+2 - -2) %+.2f [%+.2f, %+.2f] (takeoffs), [%+.2f, %+.2f] (runs); perm p %.3f; MDE %.2f'
        % (
            name,
            len(a),
            len(c),
            a.run.nunique(),
            c.run.nunique(),
            a.share_on.mean(),
            c.share_on.mean(),
            d[0],
            d[1],
            d[2],
            dr[1],
            dr[2],
            p,
            2.8 * d[3],
        )
    )
    print(s)
    for stc in strata_list:
        o, ps = perm_takeoffs(tk, strata=list(stc))
        print('      stratified by %s: p %.3f' % ('x'.join(stc), ps))
    o, pr, nperm = run_perm(tk, 'set', mean_of('share_on'), A, Bl)
    print(
        '      run-level exact permutation (burst-weighted means): diff %+.2f, p %.3f over %d splits' % (o, pr, nperm)
    )
    rm = tk.groupby('run').agg(set=('set', 'first'), share=('share_on', 'mean')).reset_index()
    o, pr2, _ = run_perm(rm.assign(r=rm.run), 'set', mean_of('share'), A, Bl, cl='r')
    print('      run-level exact permutation (run means, each run weighs 1): diff %+.2f, p %.3f' % (o, pr2))


def main():
    takeoffs = b[(b.bset == 'takeoff')].sort_values('ts')
    first2 = list(takeoffs.index[:2])
    first2b = [takeoffs.index[0], takeoffs.index[2]]
    print(
        'first two takeoffs of the session in time order:',
        first2,
        '(alternative reading: first two with t0 >= 1:',
        first2b,
        ')',
    )
    base = b[(b.bset == 'takeoff') & (b.pre_on == 'yes') & (b.t0 >= 1) & b.set.isin([A, Bl])]
    S = base.index.difference(first2)
    tk = endpoint(S)
    print('\n== Part A: pre-declared secondary endpoint, share of frames t0..t0+14 with the box on the bird')
    print('runs per arm:', tk.groupby('set').run.unique().to_dict())
    report(tk, 'primary sample')
    report(endpoint(S, minf=3), '>= 3 rated frames', strata_list=())
    report(tk[tk.ttype == 'fly'], 'fly only', strata_list=(('block',),))
    report(tk[tk.ttype == 'hop'], 'hop only', strata_list=(('block',),))
    report(tk[(tk.fd_m >= 6) & (tk.fd_m <= 25)], 'distance 6-25 m', strata_list=(('block',),))
    report(tk[tk.ext == 'bare'], 'bare lens only', strata_list=(('block',),))
    report(tk[tk.clutter.isin(['some', 'dense'])], 'clutter some/dense', strata_list=(('block',), ('clutter',)))
    report(tk[tk.tone == 'light'], 'light birds only', strata_list=(('block',),))
    report(endpoint(base.index.difference(first2b)), 'first-2 = B1 + B3', strata_list=())
    print('\n   covariates per arm (takeoffs): ')
    print(
        tk.groupby('set')
        .agg(
            n=('share_on', 'size'),
            fly=('ttype', lambda v: (v == 'fly').mean()),
            dense=('clutter', lambda v: (v == 'dense').mean()),
            clear=('clutter', lambda v: (v == 'clear').mean()),
            light=('tone', lambda v: (v == 'light').mean()),
            fd=('fd_m', 'median'),
            ext14=('ext', lambda v: (v == '1.4x').mean()),
            spot=('area', lambda v: (v == 'Spot AF').mean()),
            bird_px=('bird_px', 'median'),
        )
        .round(2)
        .to_string()
    )
    print('\n   type-reweighted (mean of fly and hop arms within each TS):')
    for s_ in [A, Bl]:
        x = tk[tk.set == s_]
        print(
            '     %s  fly %.2f (n=%d)  hop %.2f (n=%d)  -> balanced %.2f'
            % (
                s_,
                x[x.ttype == 'fly'].share_on.mean(),
                (x.ttype == 'fly').sum(),
                x[x.ttype == 'hop'].share_on.mean(),
                (x.ttype == 'hop').sum(),
                0.5 * (x[x.ttype == 'fly'].share_on.mean() + x[x.ttype == 'hop'].share_on.mean()),
            )
        )

    print('\n== Part B (exploratory): fate at first loss and KM by TS (same sample)')
    print(pd.crosstab(tk.set, tk.fate, margins=True))
    for s_ in [A, Bl]:
        k = km(tk[tk.set == s_])
        print(
            '  %s  S(2)=%.2f S(5)=%.2f S(10)=%.2f S(14)=%.2f ; lost: perch share %.2f of lost'
            % (
                s_,
                k.S[2],
                k.S[5],
                k.S[10],
                k.S[14],
                (tk[(tk.set == s_)].fate == 'perch').sum() / max(1, (tk[(tk.set == s_)].fate != 'followed').sum()),
            )
        )
    lost = tk[tk.fate.isin(['perch', 'moved', 'multi'])].assign(
        perch=lambda d: (d.fate == 'perch').astype(float), moved=lambda d: (d.fate == 'moved').astype(float)
    )
    for m in ['perch', 'moved']:
        o, p = perm_takeoffs(lost, col=m)
        o2, pr, _ = run_perm(lost, 'set', mean_of(m), A, Bl)
        print(
            '  share of lost takeoffs with fate %-5s: TS-2 %.2f TS+2 %.2f diff %+.2f perm p %.3f (run-level p %.3f)'
            % (m, lost[lost.set == A][m].mean(), lost[lost.set == Bl][m].mean(), o, p, pr)
        )

    print(
        '\n== Part C (exploratory): perched frames, TS -2 vs +2 at A/D +2 (burst-phases: no-takeoff all + takeoff pre)'
    )
    ph = pd.read_csv(OUT + 'phase_metrics.csv')
    ph = ph[((ph.bset == 'no_takeoff') & (ph.phase == 'all')) | ((ph.bset == 'takeoff') & (ph.phase == 'pre'))]
    ph = ph[ph.set.isin([A, Bl])]
    for sub, d in [
        ('all', ph),
        ('clutter some/dense', ph[ph.clutter.isin(['some', 'dense'])]),
        ('clutter dense', ph[ph.clutter == 'dense']),
        ('clutter clear', ph[ph.clutter == 'clear']),
    ]:
        print(
            '  -- %s: bursts %d vs %d, runs %d vs %d'
            % (sub, (d.set == A).sum(), (d.set == Bl).sum(), d[d.set == A].run.nunique(), d[d.set == Bl].run.nunique())
        )
        dp = d[d.t_ss > 0]
        for m, st, dd in [
            ('jumps/s', pooled('jumps', 't_ss'), dp),
            ('flips/s', pooled('flips', 't_ss'), dp),
            ('no-subject share', mean_of('p_multi'), d),
            ('head share', mean_of('p_head'), d[d.n_single > 0]),
            ('frozen share', mean_of('p_frozen'), d[d.n_single > 0]),
        ]:
            a_, c_ = dd[dd.set == A], dd[dd.set == Bl]
            if len(a_) < 3 or len(c_) < 3:
                continue
            db = diff_boot(a_, c_, st, cl='run', n=2000)
            try:
                o, pr, nperm = run_perm(dd, 'set', st, A, Bl)
            except Exception:
                pr, nperm = np.nan, 0
            o2, ps = strat_perm(dd, 'set', st, A, Bl, ['clutter', 'tone'], n=2000)
            print(
                '     %-17s TS-2 %.3f TS+2 %.3f diff %+.3f [%+.3f, %+.3f] run-perm p %.3f (%d) | burst perm within clutter x tone p %.3f'
                % (m, st(a_), st(c_), db[0], db[1], db[2], pr, nperm, ps)
            )


if __name__ == '__main__':
    main()
