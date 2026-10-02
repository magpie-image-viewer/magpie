"""Perched-only bursts (NT) vs the pre-takeoff and post-takeoff phases of takeoff bursts (TO), with matched windows.
Windows (lens frames with fd2, lag 2; DOF at the window's reference):
  pre     frames 0 .. t0-1 (ref = their median; needs >= 3 lens frames)
  late    frames t0-3 .. t0-1 (the last 0.1 s before takeoff: crouch / lean) vs early = frames 0 .. t0-4
  post    frames t0 .. t0+14, offsets from the pre ref
NT bursts get pseudo-takeoffs: 200 draws per burst of t0 from the empirical TO t0 distribution (t0 >= 3), restricted to
  t0 <= n - 5; the same windows are computed and averaged per burst (so position in the burst and window length match).
Metrics per window: sd (DOF), rng (DOF), off05 / off1 (share of frames >= 0.5 / 1 DOF from the window median),
  med_step (median |step| DOF), travel (sum |step| / s), rev05 (reversals >= 0.5 DOF / s; h2 rule), for late/early
  mean |step|; post: share of frames >= 1 / >= 2 DOF from the pre ref, median |o| profile by k = t0 + k, and the net
  lens move over the post window (DOF, sign + = farther).
Contrasts TO - NT(pseudo): mean over bursts, 95 % CI by run bootstrap, p by permutation of the TO/NT label within run
  (runs holding both) and within run x scene. Within TO: late - early step (paired per burst) vs the same in NT pseudo.
Post: raters' box_on_bird (TO, frames t0 .. t0+14) x lens >= 1 DOF from the pre ref.
Usage: python3 lens_phases.py > phases.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys
import numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/park1')
from h2_metrics import turning_points  # noqa: E402
from lens_load import OUT  # noqa: E402
from lens_stats import boot, perm_within, rng  # noqa: E402

COC = 0.03
fr = pd.read_pickle(OUT + 'frames_lens.pkl').sort_values(['B', 'j'])
bt = pd.read_csv(OUT + 'bursts_all.csv')
to = bt[(bt.cls == 'TO')]
t0dist = to.t0[to.t0 >= 3].astype(int).values


def win(L, ref=None):
    """metrics on lens frames L (DataFrame rows with fd2, seg, j); ref = reference distance (default: median)"""
    if len(L) < 3:
        return None
    x = L.fd2.values
    r = np.median(x) if ref is None else ref
    dof = 2 * L.fnum.median() * COC * r**2 / L.fl.median() ** 2
    o = (x - r) / dof
    seg, jj = L.seg.values, L.j.values
    cons = (seg[1:] == seg[:-1]) & (np.diff(jj) == 1)
    st = np.abs(np.diff(x))[cons] / dof
    dur = len(L) / 30
    nrev = sum(len(turning_points(g.fd2.values, np.full(len(g), dof), 0.5)) for _, g in L.groupby('seg') if len(g) >= 3)
    return dict(
        sd=np.std(o, ddof=1),
        rng=np.ptp(o),
        off05=np.mean(np.abs(o) >= 0.5),
        off1=np.mean(np.abs(o) >= 1),
        med_step=np.median(st) if len(st) else np.nan,
        travel=st.sum() / dur,
        rev05=nrev / dur,
        n=len(L),
        ref=r,
        dof=dof,
        o=o,
        jj=jj,
    )


def windows(g, t0):
    L = g[g.fd2.notna()]
    pre = L[L.j < t0]
    w = win(pre)
    if w is None:
        return None
    out = {f'pre_{k}': v for k, v in w.items() if k not in ('o', 'jj', 'ref', 'dof')}

    # late vs early step (mean |step| in DOF at the pre ref)
    def mstep(sub):
        s = sub.fd2.values
        ok = (sub.seg.values[1:] == sub.seg.values[:-1]) & (np.diff(sub.j.values) == 1)
        v = np.abs(np.diff(s))[ok] / w['dof']
        return v.mean() if len(v) else np.nan

    out['late_step'] = mstep(L[(L.j >= t0 - 4) & (L.j <= t0 - 1)])  # steps into t0-3 .. t0-1
    out['early_step'] = mstep(L[L.j <= t0 - 4])
    post = L[(L.j >= t0) & (L.j <= t0 + 14)]
    if len(post) >= 3:
        op = (post.fd2.values - w['ref']) / w['dof']
        out.update(
            post_off1=np.mean(np.abs(op) >= 1),
            post_off2=np.mean(np.abs(op) >= 2),
            post_net=op[-1],
            post_absmax=np.max(np.abs(op)),
        )
        for k in range(0, 15, 2):
            v = op[post.j.values - t0 == k]
            out[f'post_o{k}'] = abs(v[0]) if len(v) else np.nan
        pw = win(post)
        out.update({f'post_{k}': v for k, v in pw.items() if k in ('med_step', 'travel', 'rev05')})
    return out


rows = []
for B, g in fr.groupby('B'):
    c = g.cls.iloc[0]
    if c == 'TO':
        t0 = int(g.t0.iloc[0])
        if t0 < 3:
            continue
        r = windows(g, t0)
        if r:
            rows.append(
                dict(
                    B=B,
                    grp='TO',
                    run=g.run.iloc[0],
                    scene=g.scene.iloc[0],
                    clutter=g.clutter.iloc[0],
                    t0=t0,
                    species=g.species.iloc[0],
                    set=g.set.iloc[0],
                    **r,
                )
            )
    elif c in ('NT', 'JAY'):
        n = g.j.max() + 1
        cand = t0dist[t0dist <= n - 5]
        if not len(cand):
            continue
        acc = []
        for t0 in rng.choice(cand, 200):
            r = windows(g, int(t0))
            if r:
                acc.append(r)
        if acc:
            m = pd.DataFrame(acc).mean(numeric_only=True).to_dict()
            rows.append(
                dict(
                    B=B,
                    grp='NT',
                    run=g.run.iloc[0],
                    scene=g.scene.iloc[0],
                    clutter=g.clutter.iloc[0],
                    t0=np.nan,
                    species=g.species.iloc[0],
                    set=g.set.iloc[0],
                    **m,
                )
            )
D = pd.DataFrame(rows)
D.to_csv(OUT + 'phase_windows.csv', index=False)
print(
    f'bursts: TO {int((D.grp == "TO").sum())} ({D[D.grp == "TO"].run.nunique()} runs), NT pseudo {int((D.grp == "NT").sum())} '
    f'({D[D.grp == "NT"].run.nunique()} runs); runs with both {len(set(D[D.grp == "TO"].run) & set(D[D.grp == "NT"].run))}'
)
print('scene mix:', pd.crosstab(D.scene, D.grp).to_dict())
D['lab'] = (D.grp == 'TO').astype(int)
D['rs'] = D.run.astype(str) + '_' + (D.scene == 'ground').astype(str)
MET = [
    'pre_sd',
    'pre_rng',
    'pre_off05',
    'pre_off1',
    'pre_med_step',
    'pre_travel',
    'pre_rev05',
    'late_step',
    'early_step',
    'post_off1',
    'post_off2',
    'post_absmax',
    'post_med_step',
    'post_travel',
    'post_rev05',
]
fn = lambda col: (
    lambda d, L=None: (
        np.nanmean(d[col].values[(d.lab.values if L is None else L) == 1])
        - np.nanmean(d[col].values[(d.lab.values if L is None else L) == 0])
    )
)
print('\n== TO - NT(pseudo-t0): mean TO, mean NT, diff [run-bootstrap CI], p within run, p within run x scene')
for col in MET:
    d = D[D[col].notna()]
    f = fn(col)
    obs = f(d)
    lo, hi, _ = boot(d, f, 'run', 2000)
    both = d.groupby('run').lab.transform('nunique') == 2
    _, p1 = perm_within(d[both], 'lab', lambda x, L: f(x, L), 'run', 2000)
    both2 = d.groupby('rs').lab.transform('nunique') == 2
    _, p2 = perm_within(d[both2], 'lab', lambda x, L: f(x, L), 'rs', 2000)
    print(
        f'  {col:14s} TO {np.nanmean(d[d.lab == 1][col]):.3f}  NT {np.nanmean(d[d.lab == 0][col]):.3f}  {obs:+.3f} [{lo:+.3f}, {hi:+.3f}]  '
        f'p_run {p1:.3f} ({d[both].run.nunique()} runs)  p_run_scene {p2:.3f} ({d[both2].rs.nunique()} strata)'
    )
# within-burst late - early
D['lme'] = D.late_step - D.early_step
d = D[D.lme.notna()]
for g in ('TO', 'NT'):
    x = d[d.grp == g]
    lo, hi, _ = boot(x, lambda v: v.lme.mean(), 'run', 2000)
    print(f'\n  late - early mean |step| (DOF), {g}: {x.lme.mean():+.3f} [{lo:+.3f}, {hi:+.3f}] (n {len(x)})')
f = fn('lme')
obs = f(d)
lo, hi, _ = boot(d, f, 'run', 2000)
both = d.groupby('run').lab.transform('nunique') == 2
_, p = perm_within(d[both], 'lab', lambda x, L: f(x, L), 'run', 2000)
print(f'  difference-in-differences TO - NT: {obs:+.3f} [{lo:+.3f}, {hi:+.3f}], p within run {p:.3f}')
# scene-restricted
for sc in ('ground', 'foliage'):
    x = D[D.scene == sc]
    print(f'\n-- scene {sc}: TO {int((x.grp == "TO").sum())}, NT {int((x.grp == "NT").sum())}')
    for col in ('pre_sd', 'pre_off05', 'pre_off1', 'pre_rev05', 'post_off1'):
        dd = x[x[col].notna()]
        if dd.lab.nunique() < 2:
            continue
        f = fn(col)
        obs = f(dd)
        lo, hi, _ = boot(dd, f, 'run', 2000)
        print(
            f'  {col:10s} TO {np.nanmean(dd[dd.lab == 1][col]):.3f} NT {np.nanmean(dd[dd.lab == 0][col]):.3f}  {obs:+.3f} [{lo:+.3f}, {hi:+.3f}]'
        )
print('\n== post-takeoff profile: median |o| from the pre ref at t0 + k (DOF)')
print(D.groupby('grp')[[f'post_o{k}' for k in range(0, 15, 2)]].median().round(2).to_string())
print(
    D.groupby('grp')[[f'post_o{k}' for k in range(0, 15, 2)]]
    .agg(lambda v: np.mean(v >= 1))
    .round(2)
    .rename(index=lambda s: s + ' share>=1')
    .to_string()
)
# box_on_bird x lens off (TO post)
p = fr[(fr.cls == 'TO') & (fr.phase == 'post') & fr.box_on_bird.notna()].copy()
p['k'] = p.j - p.t0
pre_ref = D[D.grp == 'TO'].set_index('B')
p = p[p.B.isin(pre_ref.index) & p.fd2.notna()]
refs = (
    fr[(fr.cls == 'TO') & (fr.phase == 'pre')]
    .groupby('B')
    .apply(
        lambda v: pd.Series(
            dict(pref=v.fd2.median(), pdof=2 * v.fnum.median() * COC * v.fd2.median() ** 2 / v.fl.median() ** 2)
        ),
        include_groups=False,
    )
)
p = p.merge(refs, left_on='B', right_index=True)
p['op'] = (p.fd2 - p.pref) / p.pdof
p['lens_off'] = np.where(p.op.abs() >= 1, 'lens >= 1 DOF off perch', 'lens at perch (< 1 DOF)')
print('\n== post-takeoff frames t0..t0+14 (TO, main rater box_on_bird) x lens position vs the pre-takeoff reference')
print(pd.crosstab(p.box_on_bird, p.lens_off, margins=True).to_string())
print(pd.crosstab(p.box_on_bird, p.lens_off, normalize='index').round(2).to_string())
print('by k (share of frames with the box on the bird, share with lens >= 1 DOF off):')
print(
    p.groupby(pd.cut(p.k, [-1, 2, 5, 8, 11, 14]))
    .agg(
        frames=('B', 'size'),
        box_on=('box_on_bird', lambda v: np.mean(v == 'yes')),
        lens_off=('op', lambda v: np.mean(v.abs() >= 1)),
        med_abs_o=('op', lambda v: v.abs().median()),
    )
    .round(2)
    .to_string()
)
