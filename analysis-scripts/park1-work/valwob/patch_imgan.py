s = open('imgan_v.py').read()
old = s[s.index('def strat_diff') : s.index("print('\\n(4c)")]
new = '''def strat_boot(df, val, strata, n=1000, seed=6):
    """mean over case stills of (value - mean of control stills in the same stratum); two-sample cluster bootstrap
    (case takeoffs and control takeoffs resampled)"""
    df = df[df[val].notna()].copy()
    df['st'] = df[strata].astype(str).agg('|'.join, axis=1)
    c = df[df.case_]; k = df[~df.case_]
    def est(ci, ki):
        cc = c.iloc[ci]; kk = k.iloc[ki]
        mu = kk.groupby('st')[val].mean()
        ref = cc.st.map(mu).values
        return np.nanmean(cc[val].values - ref)
    rng = np.random.default_rng(seed)
    cg = [np.where(c.tk.values == t)[0] for t in c.tk.unique()]; kg = [np.where(k.tk.values == t)[0] for t in k.tk.unique()]
    bs = []
    for _ in range(n):
        ci = np.concatenate([cg[i] for i in rng.integers(0, len(cg), len(cg))]); ki = np.concatenate([kg[i] for i in rng.integers(0, len(kg), len(kg))])
        bs.append(est(ci, ki))
    return est(np.arange(len(c)), np.arange(len(k))), np.nanquantile(bs, .025), np.nanquantile(bs, .975)


'''
s = s.replace(old, new)
s = s.replace(
    "m, lo, hi = boot_tk(q, lambda d: strat_diff(d, val, ['batch', 'ut', 'dbin']), n=1000)",
    "m, lo, hi = strat_boot(q, val, ['batch', 'ut', 'dbin'])",
)
s = s.replace(
    "m, lo, hi = boot_tk(q, lambda d: strat_diff(d, val, ['batch', 'ut']), n=1000)",
    "m, lo, hi = strat_boot(q, val, ['batch', 'ut'])",
)
open('imgan_v.py', 'w').write(s)
print(s.count('strat_boot'))
