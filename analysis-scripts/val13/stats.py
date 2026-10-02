import numpy as np

rng = np.random.default_rng(20260924)


def sdiff(A, B, key, strat=lambda d: d['sc']):
    def est(A, B):
        ss = {strat(d) for d in A + B}
        num = w = 0
        for s in ss:
            a = [d[key] for d in A if strat(d) == s and np.isfinite(d.get(key, np.nan))]
            b = [d[key] for d in B if strat(d) == s and np.isfinite(d.get(key, np.nan))]
            if a and b:
                num += (len(a) + len(b)) * (np.mean(b) - np.mean(a))
                w += len(a) + len(b)
        return num / w if w else np.nan

    e = est(A, B)
    bs = []
    for _ in range(3000):
        bs.append(est([A[i] for i in rng.integers(0, len(A), len(A))], [B[i] for i in rng.integers(0, len(B), len(B))]))
    bs = np.array(bs)
    bs = bs[np.isfinite(bs)]
    return e, np.percentile(bs, [2.5, 97.5]), np.percentile(bs, [5, 95]), np.std(bs)


def cluster_diff(EA, EB, key):
    """event-level mean diff, bootstrap over takeoffs (clusters)"""

    def grp(E):
        g = {}
        for e in E:
            if np.isfinite(e.get(key, np.nan)):
                g.setdefault((e['b'], e['tk']), []).append(e[key])
        return list(g.values())

    ga, gb = grp(EA), grp(EB)
    m = lambda G: np.mean(np.concatenate(G)) if G else np.nan
    e = m(gb) - m(ga)
    bs = []
    for _ in range(3000):
        bs.append(
            m([gb[i] for i in rng.integers(0, len(gb), len(gb))])
            - m([ga[i] for i in rng.integers(0, len(ga), len(ga))])
        )
    bs = np.array(bs)
    return (
        e,
        np.percentile(bs, [2.5, 97.5]),
        np.percentile(bs, [5, 95]),
        len(ga),
        len(gb),
        sum(map(len, ga)),
        sum(map(len, gb)),
    )
