"""Claim 5 part 2: batch13 in-focus share / mean |err| equivalence (A/D +2 - -2) under V0/X1/X2, own implementation;
batch15 first eligible twig crossing held, TS -2 vs +2, under V0/X1/X2."""

import sys

sys.path.insert(0, '.')
from vlib import *
from stall import loadb, X1, UNC, O1

rng = np.random.default_rng(99)


def per_tk(d, drop=frozenset(), skip=frozenset()):
    out = []
    for tk, h in d.groupby('tk', sort=False):
        if tk in skip:
            continue
        F = flight_keep(h[h.fly])
        F = F[[f not in drop for f in F.file]]
        if len(F) < 8:
            continue
        on = (F.af_overlap.fillna(0) >= 0.25) & (F.af_frozen.fillna(0) != 1)
        g = on & (F.focus_state == 'ok') & F.focus_err_mm.notna()
        out.append(
            dict(
                tk=tk,
                ad=int(h.AFAccelDecelTracking.iloc[0]),
                sc=int(h.scen.mode().iloc[0]),
                if_on=(F.focus_err_dof[g].abs() <= 1).mean() if g.sum() else np.nan,
                abserr=F.focus_err_mm[g].abs().mean() if g.sum() else np.nan,
            )
        )
    return pd.DataFrame(out)


def sdiff(T, key, nb=3000):
    A = T[T.ad == -2]
    B = T[T.ad == 2]

    def est(A, B):
        num = w = 0
        for s in set(A.sc) | set(B.sc):
            a = A[A.sc == s][key].dropna()
            b = B[B.sc == s][key].dropna()
            if len(a) and len(b):
                num += (len(a) + len(b)) * (b.mean() - a.mean())
                w += len(a) + len(b)
        return num / w

    bs = [est(A.iloc[rng.integers(0, len(A), len(A))], B.iloc[rng.integers(0, len(B), len(B))]) for _ in range(nb)]
    return est(A, B), np.percentile(bs, [2.5, 97.5]), np.percentile(bs, [5, 95])


for fn in ('bird_frames.csv', 'bird_edgefix_frames.csv'):
    d = loadb('batch13', fn)
    for v in ('V0', 'X1', 'X2'):
        drop = frozenset(f for (b, f) in (O1 | UNC) if b == 'batch13') if v == 'X2' else frozenset()
        T = per_tk(d, drop, X1 if v != 'V0' else frozenset())
        for key, sc, mg in (('if_on', 100, 5), ('abserr', 1, 5)):
            e, c95, c90 = sdiff(T, key)
            print(
                f'batch13 {fn[:14]:14} {v}: n {sum(T.ad == -2)}/{sum(T.ad == 2)} {key:6} d {e * sc:+.2f} 95% [{c95[0] * sc:+.2f}, {c95[1] * sc:+.2f}] 90% [{c90[0] * sc:+.2f}, {c90[1] * sc:+.2f}] '
                + ('EQUIV' if c90[0] * sc > -mg and c90[1] * sc < mg else 'not equiv')
            )

# batch 15 twig crossing
S = pd.read_pickle('S.pkl')
E = pd.read_pickle('ep.pkl')
FL = pd.read_pickle('fl.pkl')
epst = {(r.batch, f) for r in E.itertuples() for f in FL[FL.tk == r.tk].file.values[r.a : r.c + 1]}
d = S[S.batch == 'batch15']
for v in ('V0', 'X1', 'X2all'):
    res = {-2: [], 2: []}
    for tk, h in d.groupby('tk'):
        g = h[(h.t_ms >= 0) & (h.bird_in == 1)].sort_values('t_ms')
        if v == 'X2all':
            g = g[[('batch15', f) not in epst for f in g.file]]
        on = (g.af_overlap.fillna(0) >= 0.25).values
        occ = (g.occl.fillna(0) > 0).values
        i, n, el, held = 0, len(g), False, False
        while i < n:
            if not occ[i]:
                i += 1
                continue
            j = i
            while j < n and occ[j]:
                j += 1
            if i > 0 and on[i - 1] and j < n:
                el, held = True, bool(on[j])
                break
            i = j
        if el:
            res[int(h.AFTrackingSensitivity.iloc[0])].append(held)
    a, c = res[-2], res[2]
    print(
        f'batch15 twig {v}: TS -2 {sum(a)}/{len(a)}  +2 {sum(c)}/{len(c)}  Fisher p {fisher(sum(a), len(a) - sum(a), sum(c), len(c) - sum(c)):.2f}'
    )
print(
    'batch15 episode stills that fall inside a twig crossing (+-1 still):',
    sum(1 for (b, f) in epst if b == 'batch15' and (d.set_index('file').occl.get(f, 0) or 0) > 0),
)
