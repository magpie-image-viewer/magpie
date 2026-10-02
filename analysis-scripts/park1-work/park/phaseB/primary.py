"""Phase B primary (FIELD-PARK1-ANALYSIS.md §4.1 items 1-3), pre-declared sensitivities (items 4-5), the secondary
box_on_bird endpoint (item 6) and the locatable-frame counts (coordinator decision in §4.1).
Difference = TS +2 / A/D +2 minus TS -2 / A/D +2 (positive = TS +2 sharper).
Outputs: primary.txt (stdout), bursts_primary.csv, bursts_box.csv, locatable_bursts.csv (keyed by B, no blind IDs);
         ../phaseB_keyed/bursts_primary_keyed.csv (with IDs; stays outside the repo).
Usage: python3 primary.py > primary.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os
import numpy as np, pandas as pd
from common import (
    A,
    Bs,
    OUT,
    KEYED,
    stage1,
    stage2,
    burst_table,
    perm_test,
    strat_perm,
    boot_ci,
    exact_run_perm,
    mde,
    perm_mde,
    icc_runs,
    fmt_ci,
    diff,
)

NP = 50000
pd.set_option('display.width', 250)
pd.set_option('display.max_rows', 300)
os.makedirs(KEYED, exist_ok=True)


def summary(o, label, y='share', strata=None, strat_stat=False, extra=''):
    """one line: n per arm, means, diff, bootstrap CI, permutation p (optionally stratified)."""
    if o is None or not len(o) or o.arm.nunique() < 2:
        print(f'{label:58s} n/a (one arm empty)')
        return None
    yy, g = o[y].values, o.arm.values
    n1, n0 = int(g.sum()), int((1 - g).sum())
    if strata is not None and strat_stat:
        d, p, nused, null = strat_perm(yy, g, o[strata].values, n=NP)
        ci = [np.nan, np.nan]
        print(
            f'{label:58s} n {n0}/{n1}  TS-2 {yy[g == 0].mean():.3f}  TS+2 {yy[g == 1].mean():.3f}  '
            f'stratum-weighted diff {d:+.3f} (strata with both arms hold {int(nused)} bursts)  perm p {p:.3f} {extra}'
        )
        return d, p
    d, p, null = perm_test(yy, g, None if strata is None else o[strata].values, n=NP)
    ci = boot_ci(yy, g)
    print(
        f'{label:58s} n {n0}/{n1}  TS-2 {yy[g == 0].mean():.3f}  TS+2 {yy[g == 1].mean():.3f}  diff {d:+.3f} '
        f'{fmt_ci(ci)}  perm p {p:.3f} {extra}'
    )
    return d, p


def run_level(o, y='share', label=''):
    r = o.groupby('run').agg(y=(y, 'mean'), arm=('arm', 'first'), n=(y, 'size'), block=('block', 'first')).reset_index()
    d, p, nperm = exact_run_perm(r.y.values, r.arm.values)
    ci = boot_ci(o[y].values, o.arm.values, clusters=o.run.values)
    ci_r = boot_ci(r.y.values, r.arm.values)
    icc, icc_raw, mbar = icc_runs(o[y].values, o.run.values)
    deff = 1 + (mbar - 1) * icc
    print(
        f'{label} run-level: runs TS-2 {int((r.arm == 0).sum())} / TS+2 {int((r.arm == 1).sum())}; mean of run means '
        f'TS-2 {r.y[r.arm == 0].mean():.3f} TS+2 {r.y[r.arm == 1].mean():.3f} diff {d:+.3f} '
        f'(bootstrap over runs {fmt_ci(ci_r)}); exact run permutation p {p:.3f} ({nperm} splits)'
    )
    print(
        f'{label} burst-level diff with cluster bootstrap (runs within arm) {fmt_ci(ci)}; ICC(run) {icc_raw:+.2f} '
        f'(clipped {icc:.2f}), mean bursts/run {mbar:.1f}, design effect {deff:.2f}'
    )
    print(r.to_string(index=False))
    return r, deff


def box_endpoint():
    """secondary: share of frames t0..t0+14 with box_on_bird = yes (main rater), no/none = 0, unclear dropped."""
    b, f = stage1()
    s = b[b.set.isin([A, Bs]) & (b.takeoff == 'yes') & b.t0.notna() & (b.af_on_bird_pre == 'yes') & ~b.first2].copy()
    s['t0'] = s.t0.astype(int)
    x = f.merge(s[['id', 't0']], on='id')
    x = x[(x.frame >= x.t0) & (x.frame <= x.t0 + 14)]
    x = x[x.box_on_bird.isin(['yes', 'no', 'none'])]
    g = x.groupby('id').agg(n_call=('frame', 'size'), box=('box_on_bird', lambda v: (v == 'yes').mean())).reset_index()
    o = s.merge(g, on='id', how='left')
    o['n_call'] = o.n_call.fillna(0)
    o['arm'] = (o.set == Bs).astype(int)
    return o


def main():
    b, f1 = stage1()
    r, asg, k2 = stage2()
    print('=' * 110)
    print('PRIMARY (§4.1 items 1-3): share sharp over stage-2 frames t0..t0+14, >= 5 judged, TS+2 minus TS-2')
    print('=' * 110)
    print('sample flow per arm (stage-1 main-rater calls):')
    fl = []
    for st in (A, Bs):
        q = b[b.set == st]
        row = dict(
            set=st,
            candidates=len(q),
            takeoff_yes=int((q.takeoff == 'yes').sum()),
            unclear=int((q.takeoff == 'unclear').sum()),
            yes_with_t0=int(((q.takeoff == 'yes') & q.t0.notna()).sum()),
            t0_is_0=int(((q.takeoff == 'yes') & (q.t0 == 0)).sum()),
            af_pre_yes=int(((q.takeoff == 'yes') & (q.af_on_bird_pre == 'yes')).sum()),
            af_pre_no_or_unclear=int(((q.takeoff == 'yes') & q.af_on_bird_pre.isin(['no', 'unclear'])).sum()),
            first2=int((q.first2 & (q.takeoff == 'yes') & (q.af_on_bird_pre == 'yes')).sum()),
            runs=q.run.nunique(),
        )
        fl.append(row)
    print(pd.DataFrame(fl).to_string(index=False))
    first2 = b[b.first2][['B', 'set', 'run', 'takeoff', 't0', 'af_on_bird_pre']]
    print('first 2 takeoffs of the session (dropped):')
    print(first2.to_string(index=False))
    o, pr, s = burst_table()
    print(
        f'\nsample before the judged-frame rule (TS+-2, takeoff yes, af_pre yes, first 2 dropped): '
        f'TS-2 {int((s.set == A).sum())}, TS+2 {int((s.set == Bs).sum())}'
    )
    print(
        f'with >= 5 judged frames: TS-2 {int((o.arm == 0).sum())}, TS+2 {int((o.arm == 1).sum())} '
        f'(calibration bursts among them: {int(o.cal.sum())})'
    )
    yy, g = o.share.values, o.arm.values
    d, p, null = perm_test(yy, g, n=NP)
    ci = boot_ci(yy, g)
    m_norm, sd = mde(yy, g)
    m_perm = perm_mde(null)
    print(
        f'\nTS-2: n {int((g == 0).sum())}, mean {yy[g == 0].mean():.3f}, median {np.median(yy[g == 0]):.3f}, SD {yy[g == 0].std(ddof=1):.3f}'
    )
    print(
        f'TS+2: n {int((g == 1).sum())}, mean {yy[g == 1].mean():.3f}, median {np.median(yy[g == 1]):.3f}, SD {yy[g == 1].std(ddof=1):.3f}'
    )
    print(
        f'DIFF (TS+2 - TS-2) {d:+.3f}, bootstrap 95% CI {fmt_ci(ci)}, two-sided permutation p {p:.3f} ({NP} permutations, '
        f'MC SE {np.sqrt(p * (1 - p) / NP):.4f})'
    )
    print(
        f'MDE (alpha 0.05 two-sided, power 0.80): normal approx {m_norm:.3f} (pooled SD {sd:.3f}); from permutation null {m_perm:.3f}'
    )
    rl, deff = run_level(o, label='primary')
    print(f'MDE with the run design effect {deff:.2f}: {mde(yy, g, deff=deff)[0]:.3f}')
    mr, sdr = mde(rl.y.values, rl.arm.values)
    n1r, n0r = int(rl.arm.sum()), int((rl.arm == 0).sum())
    print(
        f'run-level MDE ({n0r} vs {n1r} runs, SD of run means {sdr:.3f}): normal {mr:.3f}; '
        f't(8 df) multipliers 2.306 + 0.889: {(2.306 + 0.889) * sdr * np.sqrt(1 / n1r + 1 / n0r):.3f}'
    )
    print('\nper time block (runs 1-4 / 5-10 / 11-14 / 15-19):')
    for k, q in o.groupby('block'):
        a0, a1 = q[q.arm == 0].share, q[q.arm == 1].share
        print(
            f'  block {k}: TS-2 n {len(a0)} mean {a0.mean():.3f} | TS+2 n {len(a1)} mean {a1.mean() if len(a1) else float("nan"):.3f} | '
            f'diff {a1.mean() - a0.mean() if len(a1) and len(a0) else float("nan"):+.3f}'
        )
    print('\nper-burst table (B order):')
    cols = [
        'B',
        'set',
        'run',
        'block',
        'rater',
        'cal',
        'n_judged',
        'share',
        'takeoff_type',
        'scene',
        'clutter',
        'fd_m',
        'ext',
    ]
    print(o[cols].round(3).to_string(index=False))
    o[cols + ['n_img', 'bird_judgeable', 'dof_mm', 'fl', 'fnum', 'iso']].to_csv(OUT + 'bursts_primary.csv', index=False)
    o[['id'] + cols].to_csv(KEYED + 'bursts_primary_keyed.csv', index=False)

    # ------------------------------------------------------------ sensitivities
    print('\n' + '=' * 110)
    print('PRE-DECLARED SENSITIVITIES (§4.1 items 4-5, plus the declared "unclear takeoff" variant of item 2)')
    print('=' * 110)
    summary(o, 'primary (repeat)')
    summary(o, '4a rater-stratified permutation (strata S1..S4, all)', strata='rater')
    # 4b rater-centred: centre each rater's per-burst share on that rater's mean over ALL their stage-2 bursts
    # (87-burst scope, frames t0..t0+14, bursts with >= 1 judged frame), then average for calibration bursts
    _, prall, _ = burst_table(min_judged=0, sets=tuple(b.set.unique()), takeoff_ok=('yes', 'unclear'), first2='none')
    prall = prall[prall.n_judged > 0]
    rmean = prall.groupby('rater').share.mean()
    print(
        '   rater mean share over all their stage-2 bursts (t0..t0+14, >=1 judged):',
        {k: round(v, 3) for k, v in rmean.items()},
        ' n bursts',
        prall.groupby('rater').size().to_dict(),
    )
    pc = pr.copy()
    pc['c'] = pc.share - pc.rater.map(rmean)
    cen = pc.groupby('id').c.mean()
    oc = o.copy()
    oc['share_c'] = oc.id.map(cen)
    summary(oc, '4b rater-centred outcome (rater mean over all stage-2 bursts)', y='share_c')
    rmean2 = pr[pr.id.isin(o.id)].groupby('rater').share.mean()
    pc['c2'] = pc.share - pc.rater.map(rmean2)
    oc['share_c2'] = oc.id.map(pc.groupby('id').c2.mean())
    summary(oc, '4b\' rater-centred (rater mean within the analysis sample)', y='share_c2')
    o3, _, _ = burst_table(min_judged=3)
    summary(o3, '5a >= 3 judged frames')
    o3e, _, _ = burst_table(min_judged=3, cal_rule='each')
    summary(o3e, '5a\' >= 3 judged, calibration: raters with >= 3 only')
    summary(o, '5b time-block stratum (blocks 1-4), plain diff', strata='block')
    summary(o, '5b\' time-block stratum, stratum-weighted diff', strata='block', strat_stat=True)
    summary(o[o.takeoff_type == 'fly'], '5c fly-only')
    summary(o[o.takeoff_type == 'hop'], '5c\' hop-only (not declared; context)')
    o['dband'] = pd.cut(o.fd_m, [0, 12, 25, 1000], labels=['<12m', '12-25m', '>25m']).astype(str)
    summary(o, '5d distance band (<12, 12-25, >25 m) stratum-weighted', strata='dband', strat_stat=True)
    summary(o[o.ext == 'bare'], '5d extender: bare lens only')
    summary(o, '5d extender stratum-weighted', strata='ext', strat_stat=True)
    summary(o, '5d clutter (clear/some/dense) stratum-weighted', strata='clutter', strat_stat=True)
    summary(o, '5d scene (rater: ground/foliage/branch/...) stratum-weighted (§4)', strata='scene', strat_stat=True)
    o['dce'] = o.dband + '|' + o.ext + '|' + o.clutter
    summary(o, '5d distance x extender x clutter cells, stratum-weighted', strata='dce', strat_stat=True)
    summary(o[o.fd_m.between(6, 25)], '5d distance matched: 6-25 m only')
    # Freedman-Lane permutation for the arm coefficient in share ~ arm + log(fd) + ext + clutter
    X0 = pd.get_dummies(o[['ext', 'clutter']], drop_first=True).astype(float)
    X0.insert(0, 'logfd', np.log(o.fd_m))
    X0.insert(0, 'c', 1.0)
    X0 = X0.values
    Xf = np.column_stack([o.arm.values.astype(float), X0])
    yv = o.share.values
    beta = np.linalg.lstsq(Xf, yv, rcond=None)[0][0]
    red = np.linalg.lstsq(X0, yv, rcond=None)[0]
    fit, res = X0 @ red, yv - X0 @ red
    rng = np.random.default_rng(7)
    nb = np.array([np.linalg.lstsq(Xf, fit + rng.permutation(res), rcond=None)[0][0] for _ in range(20000)])
    pfl = (np.sum(np.abs(nb) >= abs(beta)) + 1) / 20001
    print(
        f'{"5d regression share ~ arm + log(fd) + ext + clutter":58s} arm coef {beta:+.3f}, Freedman-Lane perm p {pfl:.3f} '
        f'(n {len(o)}, {Xf.shape[1]} params)'
    )
    print('--- run-level cluster analysis (5e) is printed above under PRIMARY')
    ou, _, _ = burst_table(takeoff_ok=('yes', 'unclear'))
    summary(ou, 'item 2: takeoff yes + unclear')
    oe, _, _ = burst_table(first2='eligible')
    summary(oe, 'first-2 rule = first 2 eligible takeoffs (not declared)')
    on, _, _ = burst_table(first2='none')
    summary(on, 'no first-2 exclusion (not declared)')
    summary(o[o.bird_judgeable == 'yes'], 'bird_judgeable = yes only (not declared)')
    print('\n--- rater-session sensitivity (S1 order 29, S2 orders 24-28 rated by a second agent session)')
    sec = r[r.second][['rater', 'order', 'id', 'calibration']].drop_duplicates()
    sec = sec.merge(b[['id', 'B', 'set']], on='id')
    print(sec[['rater', 'order', 'B', 'set', 'calibration']].to_string(index=False))
    print('   of these in the primary sample:', sorted(o[o.id.isin(sec.id)].B.tolist()))
    od, _, _ = burst_table(drop_second=True)
    summary(od, 'drop second-session bursts (cal. bursts: remaining raters)')
    od3, _, _ = burst_table(drop_second=True, min_judged=3)
    summary(od3, 'drop second-session bursts, >= 3 judged')
    for lab, oo in (('>= 3 judged', o3), ('fly-only', o[o.takeoff_type == 'fly'])):
        if oo.arm.nunique() == 2 and oo.groupby('arm').run.nunique().min() >= 1:
            print(f'--- run level for {lab}')
            run_level(oo, label=lab)

    # ------------------------------------------------------------ secondary
    print('\n' + '=' * 110)
    print('SECONDARY (§4.1 item 6): share of frames t0..t0+14 with box_on_bird = yes (stage-1 main rater), >= 5 calls')
    print('=' * 110)
    bx = box_endpoint()
    print(
        f'sample before the >= 5 calls rule: TS-2 {int((bx.arm == 0).sum())}, TS+2 {int((bx.arm == 1).sum())}; '
        f'bursts with < 5 calls: {int((bx.n_call < 5).sum())}'
    )
    bb = bx[bx.n_call >= 5].copy()
    y, g = bb.box.values, bb.arm.values
    d, p, null = perm_test(y, g, n=NP)
    ci = boot_ci(y, g)
    print(
        f'TS-2: n {int((g == 0).sum())} mean {y[g == 0].mean():.3f}; TS+2: n {int((g == 1).sum())} mean {y[g == 1].mean():.3f}; '
        f'diff {d:+.3f} {fmt_ci(ci)}, perm p {p:.3f}; MDE normal {mde(y, g)[0]:.3f}, perm {perm_mde(null):.3f}'
    )
    rlb, deffb = run_level(bb, y='box', label='box')
    mrb, sdrb = mde(rlb.y.values, rlb.arm.values)
    print(
        f'box MDE with design effect {deffb:.2f}: {mde(y, g, deff=deffb)[0]:.3f}; run-level MDE normal {mrb:.3f} (SD of run means {sdrb:.3f})'
    )
    for k, q in bb.groupby('block'):
        a0, a1 = q[q.arm == 0].box, q[q.arm == 1].box
        print(
            f'  box block {k}: TS-2 n {len(a0)} mean {a0.mean():.3f} | TS+2 n {len(a1)} mean {a1.mean() if len(a1) else float("nan"):.3f}'
        )
    for e, q in bb.groupby('ext'):
        print(
            f'  box {e}: TS-2 n {int((q.arm == 0).sum())} mean {q[q.arm == 0].box.mean():.3f} | TS+2 n {int(q.arm.sum())} mean {q[q.arm == 1].box.mean():.3f} | runs {sorted(q.run.unique())}'
        )
    summary(bb, 'box: time-block stratum, stratum-weighted', y='box', strata='block', strat_stat=True)
    summary(bb, 'box: stage-1 rater stratum (R1-R4), stratum-weighted', y='box', strata='s1rater', strat_stat=True)
    summary(bb[bb.takeoff_type == 'fly'], 'box: fly-only', y='box')
    bb['dband'] = pd.cut(bb.fd_m, [0, 12, 25, 1000], labels=['<12m', '12-25m', '>25m']).astype(str)
    summary(bb, 'box: distance band stratum-weighted', y='box', strata='dband', strat_stat=True)
    summary(bb[bb.ext == 'bare'], 'box: bare lens only', y='box')
    summary(bb, 'box: clutter stratum-weighted', y='box', strata='clutter', strat_stat=True)
    summary(bb[bb.id.isin(o.id)], 'box: restricted to the 26 primary bursts', y='box')
    bb[['B', 'set', 'run', 'block', 'n_call', 'box', 'takeoff_type', 'clutter', 'fd_m', 'ext']].to_csv(
        OUT + 'bursts_box.csv', index=False
    )

    # ------------------------------------------------------------ locatable frames
    print('\n' + '=' * 110)
    print(
        'LOCATABLE FRAMES (coordinator decision §4.1): per setting and per burst, sample before the judged-frame rule'
    )
    print('=' * 110)
    man = pd.read_csv(f'{PATHS.RAWS}/park1-work/park_blind/stage2/manifest_stage2.csv', dtype={'id': str})
    man = man[man.kind == 'frame']
    L = s.copy()
    L['n_win'] = np.minimum(L.t0 + 14, L.n - 1) - L.t0 + 1
    L['n_loc'] = [int(((man.id == i) & man.frame.between(t, t + 14)).sum()) for i, t in zip(L.id, L.t0)]
    nj = pr.groupby('id').n_judged.mean()
    L['n_judged'] = L.id.map(nj).fillna(0)
    L = L.merge(bx[['id', 'n_call', 'box']], on='id', how='left')
    L['arm'] = (L.set == Bs).astype(int)
    agg = L.groupby('set').agg(
        bursts=('B', 'size'),
        win_frames=('n_win', 'sum'),
        locatable=('n_loc', 'sum'),
        judged=('n_judged', 'sum'),
        med_win=('n_win', 'median'),
        med_loc=('n_loc', 'median'),
        ge5_loc=('n_loc', lambda v: int((v >= 5).sum())),
        ge5_judged=('n_judged', lambda v: int((v >= 5).sum())),
    )
    agg['loc_share'] = (agg.locatable / agg.win_frames).round(3)
    print(agg.to_string())
    L['loc_share'] = L.n_loc / L.n_win
    summary(L, 'per-burst locatable share of window frames', y='loc_share')
    L['judged_share'] = L.n_judged / L.n_win
    summary(L, 'per-burst judged share of window frames', y='judged_share')
    L['ge5'] = (L.n_judged >= 5).astype(float)
    summary(L, 'per-burst indicator: enters primary (>= 5 judged)', y='ge5')
    rl2 = L.groupby('run').agg(arm=('arm', 'first'), y=('loc_share', 'mean')).reset_index()
    dd, pp, npp = exact_run_perm(rl2.y.values, rl2.arm.values)
    print(f'locatable share, run level: diff {dd:+.3f}, exact run permutation p {pp:.3f} ({npp} splits)')
    print('\nper burst:')
    print(
        L[['B', 'set', 'run', 'n', 't0', 'n_win', 'n_loc', 'n_judged', 'n_call', 'box']].round(2).to_string(index=False)
    )
    L[['B', 'set', 'run', 'block', 'n', 't0', 'n_win', 'n_loc', 'n_judged', 'n_call', 'box']].to_csv(
        OUT + 'locatable_bursts.csv', index=False
    )


if __name__ == '__main__':
    main()
