"""Claim 4 analysis of the validator's image sample."""

import sys

sys.path.insert(0, '.')
from vlib import *

M = pd.read_pickle('img_metrics.pkl')
D = pd.read_csv('img_sample.csv')
S = pd.read_pickle('S.pkl')
print('errors', M.error.notna().sum() if 'error' in M else 0)
S['defb'] = (S.zf - S.z_box_mm) / (S.dof_mm / 2)
S['defh'] = S.focus_err_dof
X = D.merge(M, on=['batch', 'file'], how='left').merge(
    S[['batch', 'file', 'defb', 'defh', 'focus_u', 'z_head_mm', 'dof_mm', 'af_box_rel', 'eye_x']],
    on=['batch', 'file'],
    how='left',
)
X['grid'] = X.box_snr1
X['absdef'] = X.defb.abs()
X['ut'] = X.groupby('batch').box_u.transform(lambda x: pd.qcut(x, 3, labels=['t1', 't2', 't3']))
X['alias'] = X.box_pitch1 < 2.0
print('n with metrics', X.grid.notna().sum(), 'of', len(X))
print(
    '\n(4a) sensitivity: grid SNR (log10 peak/ring) and amplitude by |defocus at the box| (DOF/2 units), all sampled stills'
)
X['db'] = pd.cut(X.absdef, [0, 0.5, 1, 2, 4, 100], right=False)
print(
    X.groupby('db', observed=True)
    .agg(
        n=('grid', 'size'),
        snr_med=('grid', 'median'),
        amp_med=('box_amp1', 'median'),
        chroma_med=('box_chroma', 'median'),
    )
    .round(4)
    .to_string()
)
print('   perched sanity:', X[X.why == 'perch'][['grid', 'box_amp1', 'absdef']].median().round(3).to_dict())
print('   aliased (pitch1 < 2 px) share by u tercile:', X.groupby('ut', observed=True).alias.mean().round(2).to_dict())
X['case'] = X.why.isin(['pre3', 'pre2', 'pre1'])
print(
    '\n(4b) share in focus (|def_box| <= 1): '
    + ', '.join(
        f'{w} {X[X.why == w].absdef.le(1).mean():.2f} (n {X[X.why == w].absdef.notna().sum()})'
        for w in ('pre3', 'pre2', 'pre1', 'onset', 'ctl')
    )
)
print(
    '   median |def_box|: '
    + ', '.join(f'{w} {X[X.why == w].absdef.median():.2f}' for w in ('pre3', 'pre2', 'pre1', 'onset', 'ctl'))
)


def strat_boot(df, val, strata, n=1000, seed=6):
    """mean over case stills of (value - mean of control stills in the same stratum); two-sample cluster bootstrap
    (case takeoffs and control takeoffs resampled)"""
    df = df[df[val].notna()].copy()
    df['st'] = df[strata].astype(str).agg('|'.join, axis=1)
    c = df[df.case_]
    k = df[~df.case_]

    def est(ci, ki):
        cc = c.iloc[ci]
        kk = k.iloc[ki]
        mu = kk.groupby('st')[val].mean()
        ref = cc.st.map(mu).values
        return np.nanmean(cc[val].values - ref)

    rng = np.random.default_rng(seed)
    cg = [np.where(c.tk.values == t)[0] for t in c.tk.unique()]
    kg = [np.where(k.tk.values == t)[0] for t in k.tk.unique()]
    bs = []
    for _ in range(n):
        ci = np.concatenate([cg[i] for i in rng.integers(0, len(cg), len(cg))])
        ki = np.concatenate([kg[i] for i in rng.integers(0, len(kg), len(kg))])
        bs.append(est(ci, ki))
    return est(np.arange(len(c)), np.arange(len(k))), np.nanquantile(bs, 0.025), np.nanquantile(bs, 0.975)


print(
    '\n(4c) conditioned test: stills IN FOCUS at the box (|def| <= 1). Case = pre-onset stills (a-3..a-1) or onset; control = far from episodes.'
)
print(
    '     difference in grid SNR / amplitude / chroma, stratified by batch x box-u tercile x |def| (0-0.5, 0.5-1); bootstrap over takeoffs'
)
X['dbin'] = pd.cut(X.absdef, [0, 0.5, 1.0001], right=False)
for lab, cases in (('pre a-3..a-1', ['pre3', 'pre2', 'pre1']), ('pre1 only', ['pre1']), ('onset', ['onset'])):
    q = X[(X.why.isin(cases) | (X.why == 'ctl')) & (X.absdef <= 1) & X.grid.notna()].copy()
    q['case_'] = q.why.isin(cases)
    for val in ('grid', 'box_amp1', 'box_chroma'):
        m, lo, hi = strat_boot(q, val, ['batch', 'ut', 'dbin'])
        base = q[~q.case_][val].median()
        print(
            f'   {lab:13} {val:10}: cases {q.case_.sum():3d} ({q[q.case_].tk.nunique()} tk) vs controls {(~q.case_).sum()}: diff {m:+.4f} [{lo:+.4f}, {hi:+.4f}] (control median {base:.4f})'
        )
# hazard by grid tercile among in-focus stills
q = X[(X.why.isin(['pre3', 'pre2', 'pre1', 'ctl'])) & (X.absdef <= 1) & X.grid.notna()].copy()
q['case_'] = q.why != 'ctl'
q['gt'] = q.groupby(['batch', 'ut'], observed=True).grid.transform(
    lambda x: pd.qcut(x.rank(method='first'), 3, labels=['low', 'mid', 'high'])
)
print(
    '\n(4d) in-focus stills: share that are pre-onset, by grid tercile (within batch x u tercile):',
    q.groupby('gt', observed=True).case_.mean().round(3).to_dict(),
    ' n',
    q.groupby('gt', observed=True).size().to_dict(),
)
# aliased zone
print(
    '   in-focus stills, share pre-onset: aliased (pitch1<2) {:.3f} (n {}), resolved {:.3f} (n {})'.format(
        q[q.alias].case_.mean(), q.alias.sum(), q[~q.alias].case_.mean(), (~q.alias).sum()
    )
)
# unconditional (analyst-style) comparison for reference
print('\n(4e) unconditional (all |def|), stratified by batch x u tercile only: ')
for lab, cases in (('pre a-3..a-1', ['pre3', 'pre2', 'pre1']), ('onset', ['onset'])):
    q = X[(X.why.isin(cases) | (X.why == 'ctl')) & X.grid.notna()].copy()
    q['case_'] = q.why.isin(cases)
    for val in ('grid', 'absdef'):
        m, lo, hi = strat_boot(q, val, ['batch', 'ut'])
        print(f'   {lab:13} {val:7}: diff {m:+.3f} [{lo:+.3f}, {hi:+.3f}]')
X.to_pickle('img_joined.pkl')
