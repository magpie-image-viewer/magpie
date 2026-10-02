"""Perched baseline §6.7: the declared comparisons C2-C5 on per-burst E1 shares (FIELD-PARK1-PERCHED.md §1.5).
tests(b) returns the four main tests (Holm family) plus the declared variants; used by compare.py (full print) and
sens.py (sensitivity table).
  C2 tone      : dark vs light, 8-40 m, stratum-weighted difference over bands 8-16 / 16-40 m (weights = bursts in
                 band), tone labels permuted within band; CI: cluster bootstrap over runs (and over bursts).
  C3 clutter   : Spearman(clutter rank clear 0 / some 1 / dense 2, p_b), permutation of p_b; sensitivity: weighted mean
                 of within-band Spearman (4 bands), p_b permuted within band.
  C4 distance  : Spearman(log lens distance, p_b), permutation; the same with DOF; shares by band.
  C5 settings  : TS +2 / A/D +2 minus TS -2 / A/D +2, mean p_b; exact run-level permutation of run means; burst
                 permutation within time block and within distance band (stratum-weighted difference).
  rater variants: permutations stratified by list rater (calibration bursts = own stratum), and p_b centred on each
                 rater's mean over their own non-calibration bursts.
Sign conventions: C2 dark - light; C5 TS+2 - TS-2 (as FIELD-PARK1-ANALYSIS §8).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys
import numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.RAWS}/park1-work/perched/analysis')
import common as C


def centre(b, bnc=None):
    """p_b minus the list rater's mean over their own non-calibration bursts (calibration bursts: the mean over raters
    of p_r - mean_r is approximated by p_b - mean of the four rater means, identical because p_b is the raters' mean)."""
    bnc = b if bnc is None else bnc
    mu = bnc[bnc.cal == 0].groupby('lrater').p.mean()
    b = b.copy()
    b['pc'] = b.p - np.where(b.cal == 1, mu.mean(), b.lrater.map(mu))
    return b


def perm_labels(stat, lab, st, n=C.NP, seed=41):
    lab, st = np.asarray(lab), np.asarray(st)
    obs = stat(lab)
    rng = np.random.default_rng(seed)
    idx = [np.where(st == s)[0] for s in np.unique(st)]
    null = np.empty(n)
    for k in range(n):
        l2 = lab.copy()
        for ix in idx:
            l2[ix] = rng.permutation(lab[ix])
        null[k] = stat(l2)
    null = null[np.isfinite(null)]
    return obs, (np.sum(np.abs(null) >= abs(obs) - 1e-12) + 1) / (len(null) + 1)


def fast_spearman_perm(x, y, perm_st=None, stat_st=None, n=C.NP, seed=42):
    """Spearman(x, y) (overall, or weighted within stat_st) with y permuted within perm_st (perm_st must nest in
    stat_st when stat_st is given). Ranks computed once; permuting y permutes its ranks."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    N = len(x)
    perm_st = np.zeros(N, int) if perm_st is None else np.asarray(perm_st)
    rng = np.random.default_rng(seed)
    idx = [np.where(perm_st == s)[0] for s in np.unique(perm_st)]
    if stat_st is None:
        rx, ry = C.rank(x), C.rank(y)
        rx = (rx - rx.mean()) / rx.std()
        ry = (ry - ry.mean()) / ry.std()
        f = lambda r: np.mean(rx * r)
        base = ry
    else:
        stat_st = np.asarray(stat_st)
        rx = np.zeros(N)
        ry = np.zeros(N)
        w = np.zeros(N)
        ok = np.zeros(N, bool)
        for s in np.unique(stat_st):
            m = stat_st == s
            a, bb = C.rank(x[m]), C.rank(y[m])
            if m.sum() >= 3 and a.std() > 0 and bb.std() > 0:
                rx[m] = (a - a.mean()) / a.std()
                ry[m] = (bb - bb.mean()) / bb.std()
                ok[m] = True
                w[m] = 1.0  # weight n per stratum = sum over its units of (1/n_s)*n_s
        tot = ok.sum()
        f = lambda r: np.sum(rx * r * ok) / tot
        base = ry
    obs = f(base)
    null = np.empty(n)
    for k in range(n):
        r = base.copy()
        for ix in idx:
            r[ix] = base[ix][rng.permutation(len(ix))]
        null[k] = f(r)
    return obs, (np.sum(np.abs(null) >= abs(obs) - 1e-12) + 1) / (n + 1)


def tests(b, col='p', full=False, out=print, nperm=C.NP):
    """b: per-burst table from common.burst_p (E1 main). Returns dict of results; prints details if full."""
    R = {}
    y = b[col].values
    # ---------------- C2 tone
    c2 = b[(b.fd_m >= 8) & (b.fd_m < 40) & b.tone.isin(['dark', 'light'])].copy()
    c2['g'] = (c2.tone == 'dark').astype(int)
    d2, n2 = C.strat_diff(c2[col], c2.g, c2.band)
    _, p2 = perm_labels(
        lambda g: C.strat_diff(c2[col].values, g, c2.band.values)[0], c2.g.values, c2.band.values, nperm, 51
    )
    R['C2'] = dict(est=d2, p=p2, n=f'{int(c2.g.sum())} dark / {int((1 - c2.g).sum())} light, {c2.run.nunique()} runs')
    _, p2r = perm_labels(
        lambda g: C.strat_diff(c2[col].values, g, c2.band.values)[0],
        c2.g.values,
        (c2.band + '|' + c2.lrater).values,
        nperm,
        52,
    )
    R['C2']['p_rater'] = p2r
    # ---------------- C3 clutter
    r3, p3 = fast_spearman_perm(b.clut, b[col], n=nperm, seed=53)
    R['C3'] = dict(
        est=r3,
        p=p3,
        n=f'{len(b)} bursts ({(b.clutter == "clear").sum()}/{(b.clutter == "some").sum()}/'
        f'{(b.clutter == "dense").sum()} clear/some/dense)',
    )
    R['C3']['p_rater'] = fast_spearman_perm(b.clut, b[col], perm_st=b.lrater, n=nperm, seed=54)[1]
    r3b, p3b = fast_spearman_perm(b.clut, b[col], perm_st=b.band, stat_st=b.band, n=nperm, seed=55)
    R['C3']['band'] = (r3b, p3b)
    # ---------------- C4 distance
    r4, p4 = fast_spearman_perm(b.logd, b[col], n=nperm, seed=56)
    R['C4'] = dict(est=r4, p=p4, n=f'{len(b)} bursts')
    R['C4']['p_rater'] = fast_spearman_perm(b.logd, b[col], perm_st=b.lrater, n=nperm, seed=57)[1]
    R['C4']['dof'] = fast_spearman_perm(b.dof_mm, b[col], n=nperm, seed=58)
    # ---------------- C5 settings
    c5 = b[b.set.isin([C.TSm, C.TSp])].copy()
    c5['g'] = (c5.set == C.TSp).astype(int)
    d5 = C.diff(c5[col].values, c5.g.values)
    rm = c5.groupby('run').agg(y=(col, 'mean'), g=('g', 'first'), n=(col, 'size'))
    dr, p5, nsplit = C.exact_run_perm(rm.y, rm.g)
    R['C5'] = dict(
        est=d5,
        p=p5,
        run_diff=dr,
        nsplit=nsplit,
        n=f'{int((c5.g == 0).sum())} TS-2 / {int(c5.g.sum())} TS+2 bursts; {int((rm.g == 0).sum())} / '
        f'{int(rm.g.sum())} runs',
    )
    _, p5b = perm_labels(
        lambda g: C.strat_diff(c5[col].values, g, c5.block.values)[0], c5.g.values, c5.block.values, nperm, 59
    )
    _, p5d = perm_labels(
        lambda g: C.strat_diff(c5[col].values, g, c5.band.values)[0], c5.g.values, c5.band.values, nperm, 60
    )
    _, p5r = perm_labels(lambda g: C.diff(c5[col].values, g), c5.g.values, c5.lrater.values, nperm, 61)
    R['C5'].update(
        block=(C.strat_diff(c5[col], c5.g, c5.block)[0], p5b),
        band=(C.strat_diff(c5[col], c5.g, c5.band)[0], p5d),
        p_rater=p5r,
    )
    ps = [R[k]['p'] for k in ('C2', 'C3', 'C4', 'C5')]
    for k, a in zip(('C2', 'C3', 'C4', 'C5'), C.holm(ps)):
        R[k]['holm'] = a
    if not full:
        return R
    # ---------------------------------------------------------------- detailed print (compare.py)
    out('-' * 100)
    out('C2 tone: dark vs light, 8-40 m, stratified by band (8-16, 16-40 m)')
    out('-' * 100)
    tb = c2.groupby(['band', 'tone'])[col].agg(['size', 'mean']).round(3)
    out(tb.to_string())
    ci_run = C.boot_strat_diff_runs(c2[col], c2.g, c2.band, c2.run)
    rng = np.random.default_rng(62)
    bt = []
    for _ in range(C.NB):
        i = np.concatenate(
            [rng.choice(np.where(c2.band.values == s)[0], (c2.band.values == s).sum()) for s in c2.band.unique()]
        )
        bt.append(C.strat_diff(c2[col].values[i], c2.g.values[i], c2.band.values[i])[0])
    out(
        f'band-weighted dark - light = {d2:+.3f}; runs CI {C.ci(ci_run)}; bursts CI (within band) '
        f'{C.ci(np.nanpercentile(bt, [2.5, 97.5]))}; permutation within band p = {p2:.4f}; rater x band strata p = {p2r:.4f}'
    )
    out(f'  plain dark - light (8-40 m) {C.diff(c2[col].values, c2.g.values):+.3f}; n {R["C2"]["n"]}')
    sd = c2[col].std(ddof=1)
    out(
        f'  MDE (80 %, alpha 0.05, SD {sd:.3f}): {C.mde(sd, c2.g.sum(), (1 - c2.g).sum()):.3f} (burst level, no design effect)'
    )
    for t in ['jay', 'bw']:
        q = b[b.tone == t]
        out(
            f'  descriptive {t}: n {len(q)} bursts, {q.run.nunique()} runs, mean p_b {q[col].mean():.3f} '
            f'{C.ci0(C.boot_mean(q[col])) if len(q) > 1 else ""}, median fd {q.fd_m.median():.1f} m'
        )
    q = b[b.tone.isin(['dark', 'light'])]
    out(
        '  descriptive, all distances, dark / light by band: '
        + str(q.groupby(['band', 'tone'])[col].agg(['size', 'mean']).round(3).to_dict('index'))
    )
    out('\n' + '-' * 100)
    out('C3 clutter: Spearman(clutter rank, p_b)')
    out('-' * 100)
    out(
        b.groupby('clutter')[col]
        .agg(['size', 'mean', 'median'])
        .reindex(['clear', 'some', 'dense'])
        .round(3)
        .to_string()
    )
    out(
        f'Spearman rho = {r3:+.3f} bursts CI {C.ci(C.boot_spearman(b.clut, b[col]))} runs CI '
        f'{C.ci(C.boot_spearman(b.clut, b[col], b.run))}; permutation p = {p3:.4f}; rater-stratified p = {R["C3"]["p_rater"]:.4f}'
    )
    out(f'  sensitivity, within distance band (weighted within-band rho): {r3b:+.3f}, p within band {p3b:.4f}')
    out(
        '  clutter x band counts: '
        + str(pd.crosstab(b.clutter, b.band).reindex(['clear', 'some', 'dense']).to_dict('index'))
    )
    out('\n' + '-' * 100)
    out('C4 distance: Spearman(log lens distance, p_b)')
    out('-' * 100)
    tb = b.groupby('band')[col].agg(['size', 'mean', 'median']).reindex(C.BAND4_LAB)
    tb['CI'] = [C.ci0(C.boot_mean(b[b.band == s][col])) for s in C.BAND4_LAB]
    tb['runs'] = [b[b.band == s].run.nunique() for s in C.BAND4_LAB]
    out(tb.round(3).to_string())
    out(
        f'Spearman rho(log distance) = {r4:+.3f} bursts CI {C.ci(C.boot_spearman(b.logd, b[col]))} runs CI '
        f'{C.ci(C.boot_spearman(b.logd, b[col], b.run))}; permutation p = {p4:.4f}; rater-stratified p = {R["C4"]["p_rater"]:.4f}'
    )
    out(f'Spearman rho(DOF) = {R["C4"]["dof"][0]:+.3f}, permutation p = {R["C4"]["dof"][1]:.4f}')
    out('\n' + '-' * 100)
    out('C5 settings (exploratory): TS+2 / A/D+2 minus TS-2 / A/D+2')
    out('-' * 100)
    out(c5.groupby('set')[col].agg(['size', 'mean', 'median', 'std']).round(3).to_string())
    out(
        f'burst-level difference {d5:+.3f}; bursts CI {C.ci(C.boot_diff(c5[col], c5.g))}; runs (cluster) CI '
        f'{C.ci(C.boot_diff(c5[col], c5.g, c5.run))}'
    )
    rr = rm.reset_index()
    out(
        f'run level: mean of run means TS-2 {rm[rm.g == 0].y.mean():.3f} ({int((rm.g == 0).sum())} runs), TS+2 '
        f'{rm[rm.g == 1].y.mean():.3f} ({int(rm.g.sum())} runs): {dr:+.3f}, run bootstrap CI {C.ci(C.boot_diff(rr.y, rr.g))}; '
        f'EXACT run permutation p = {p5:.4f} over {nsplit} splits'
    )
    out(
        '  runs: '
        + '; '.join(f'run {int(r.run)} {"TS+2" if r.g else "TS-2"} n {int(r.n)} {r.y:.3f}' for r in rr.itertuples())
    )
    out(
        f'burst permutation within time block: stratum-weighted {R["C5"]["block"][0]:+.3f}, p {p5b:.4f}; within distance band '
        f'{R["C5"]["band"][0]:+.3f}, p {p5d:.4f}; within list rater (plain diff) p {p5r:.4f}'
    )
    out(
        '  per block TS+2 - TS-2: '
        + '; '.join(
            f'block {k}: '
            + (
                f'{g[g.g == 1][col].mean() - g[g.g == 0][col].mean():+.3f} ({int((g.g == 0).sum())} vs {int(g.g.sum())})'
                if g.g.nunique() == 2
                else f'one arm only ({len(g)})'
            )
            for k, g in c5.groupby('block')
        )
    )
    ic, kbar, m0 = C.icc(c5[col], c5.run)
    deff = 1 + max(ic, 0) * (m0 - 1)
    sd5 = np.sqrt(
        ((c5[c5.g == 0][col].var(ddof=1) * ((c5.g == 0).sum() - 1)) + c5[c5.g == 1][col].var(ddof=1) * (c5.g.sum() - 1))
        / (len(c5) - 2)
    )
    out(
        f'  MDE burst level {C.mde(sd5, c5.g.sum(), (c5.g == 0).sum()):.3f} (pooled SD {sd5:.3f}); ICC by run {ic:+.3f} '
        f'(m0 {m0:.1f}) -> design effect {deff:.2f} -> MDE {C.mde(sd5, c5.g.sum(), (c5.g == 0).sum(), deff):.3f}; run level '
        f'(SD of run means {rr.y.std(ddof=1):.3f}) {C.mde(rr.y.std(ddof=1), rr.g.sum(), (rr.g == 0).sum()):.3f}'
    )
    for s in ['TS-2 AD+0', 'TS+0 AD+2', 'TS+2 AD+0']:
        q = b[b.set == s]
        out(
            f'  descriptive {s}: {len(q)} bursts, runs {sorted(q.run.unique().tolist())}, mean p_b {q[col].mean():.3f}'
            + (f' {C.ci0(C.boot_mean(q[col]))}' if len(q) > 2 else '')
        )
    out('\n' + '-' * 100)
    out('Holm across the four main tests')
    out('-' * 100)
    for k, lab in (
        ('C2', 'tone within band (perm)'),
        ('C3', 'clutter Spearman (perm)'),
        ('C4', 'log distance Spearman (perm)'),
        ('C5', 'TS run level (exact)'),
    ):
        out(
            f'  {k} {lab:32s} est {R[k]["est"] if k != "C5" else R[k]["run_diff"]:+.3f}  p {R[k]["p"]:.4f}  Holm {R[k]["holm"]:.4f}  n {R[k]["n"]}'
        )
    return R
