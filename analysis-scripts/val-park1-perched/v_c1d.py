"""C1 declared sensitivity: runs holding both kinds; burst labels permuted within run (pooled difference)."""

exec(open('v_c1.py').read().split("two_group(J, 'C1 main')")[0])
g2 = defaultdict(list)
for (b, f), v in J.items():
    g2[('S', b)].append(v)
for (i, im), v in P.items():
    g2[('P', int(KB[i]['B']))].append(v)
runof = {
    k: (s1[k[1]]['run'] if k[0] == 'S' else int(KB[[i for i in KB if int(KB[i]['B']) == k[1]][0]]['run'])) for k in g2
}
runs_both = {
    r
    for r in set(runof.values())
    if any(runof[k] == r and k[0] == 'S' for k in g2) and any(runof[k] == r and k[0] == 'P' for k in g2)
}
K = [k for k in g2 if runof[k] in runs_both]
lab = np.array([k[0] == 'S' for k in K])
sm = np.array([sum(g2[k]) for k in K])
nn = np.array([len(g2[k]) for k in K])
ru = np.array([runof[k] for k in K])


def st(l):
    return sm[l].sum() / nn[l].sum() - sm[~l].sum() / nn[~l].sum()


obs = st(lab)
rng = np.random.default_rng(17)
nl = []
for _ in range(20000):
    l = lab.copy()
    for r in runs_both:
        ix = np.where(ru == r)[0]
        l[ix] = rng.permutation(lab[ix])
    nl.append(st(l))
print(
    f'runs both {sorted(runs_both)} n {len(runs_both)}; stage2 {sm[lab].sum() / nn[lab].sum():.3f} ({nn[lab].sum()}, {lab.sum()}) perched {sm[~lab].sum() / nn[~lab].sum():.3f} ({nn[~lab].sum()}, {(~lab).sum()}) diff {obs:+.3f} p {np.mean(np.abs(nl) >= abs(obs) - 1e-12):.3f}'
)
