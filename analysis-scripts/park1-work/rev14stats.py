import pandas as pd, numpy as np, itertools
from rev import load

E = pd.read_pickle('rev_batch14.pkl')
df = load('batch14')
fl = df[(df.t_ms >= 0)]
tk = (
    fl.groupby('takeoff')
    .agg(ts=('ts', 'min'), rep=('rep', 'median'), AD=('AFAccelDecelTracking', 'first'))
    .sort_values('ts')
)
# sessions: gap > 45 s and rep drop
gap = tk.ts.diff().dt.total_seconds().fillna(0).values
reps = tk.rep.values.astype(int)
sess = []
s = 0
unw = []
off = 0
prev = None
for i, (gp, r) in enumerate(zip(gap, reps)):
    if i > 0 and gp > 45 and r < prev:
        s += 1
        off = 0
    elif prev is not None and r < prev:
        off += 32
    sess.append(s)
    unw.append(r + off)
    prev = r
tk['sess'] = sess
tk['urep'] = unw
tk['block'] = tk.urep // 5
tk['blk'] = tk.sess.astype(str) + '_' + tk.block.astype(str)
tk['path'] = (tk.block // 2) * 5 + tk.urep % 5
print(tk.groupby(['sess', 'block']).agg(n=('AD', 'size'), AD=('AD', 'first'), ADn=('AD', 'nunique')).T.to_string())
E = E.merge(tk[['sess', 'block', 'blk', 'path']], left_on='takeoff', right_index=True)
tk.to_pickle('tk14.pkl')


def per_tk(E, kind, col):
    return (
        E[E.kind == kind]
        .groupby('takeoff')
        .agg(
            v=(col, 'mean'),
            AD=('AD', 'first'),
            blk=('blk', 'first'),
            sess=('sess', 'first'),
            block=('block', 'first'),
            path=('path', 'first'),
        )
    )


rng = np.random.default_rng(1)
for kind in ['near', 'far']:
    for col in ['ov', 'e_post', 'e_min']:
        T = per_tk(E, kind, col)
        a = T[T.AD == -2].v.values
        b = T[T.AD == 2].v.values
        d = b.mean() - a.mean()
        bs = [rng.choice(b, len(b)).mean() - rng.choice(a, len(a)).mean() for _ in range(4000)]
        # block-label permutation: shuffle AD over blocks
        B = T.groupby('blk').agg(s=('v', 'sum'), n=('v', 'size'), AD=('AD', 'first'))
        nb = len(B)
        k = (B.AD == 2).sum()
        sums = B.s.values
        ns = B.n.values
        ds = []
        for comb in itertools.combinations(range(nb), k):
            m = np.zeros(nb, bool)
            m[list(comb)] = True
            ds.append(sums[m].sum() / ns[m].sum() - sums[~m].sum() / ns[~m].sum())
        ds = np.array(ds)
        p = (np.abs(ds) >= abs(d) - 1e-9).mean()
        print(
            f'{kind:4s} {col:6s} n_tk {len(a)}/{len(b)}  -2 {a.mean():6.1f}  +2 {b.mean():6.1f}  diff {d:+6.1f} [{np.percentile(bs, 2.5):+.1f},{np.percentile(bs, 97.5):+.1f}]  block-perm p={p:.3f} ({len(ds)} perms, {nb} blocks)'
        )
E.to_pickle('rev14b.pkl')
