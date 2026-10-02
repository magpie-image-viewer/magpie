"""Stage-2 head-sharp share by frame relative to t0 (all stage-2 'frame' images, pooled with image means, cluster
bootstrap over bursts) next to perched E1; shows where the t0-1 dip sits."""

exec(open('v_c1.py').read().split("two_group(J, 'C1 main')")[0])
allimg = defaultdict(list)
for r in S2:
    if r['kind'] != 'frame':
        continue
    t0 = s1[r['B']]['t0']
    if t0 in ('', None):
        continue
    allimg[(r['B'], r['frame'] - int(float(t0)))].append(r)


def share(sel):
    v = defaultdict(list)
    for (b, rel_), rs in allimg.items():
        if not sel(rel_):
            continue
        j = [x['rating'] == 'sharp' for x in rs if x['rating'] in ('sharp', 'soft')]
        if j:
            v[b].append(np.mean(j))
    s = np.array([sum(x) for x in v.values()])
    n = np.array([len(x) for x in v.values()])
    rng = np.random.default_rng(21)
    ix = rng.integers(0, len(s), (5000, len(s)))
    bs = s[ix].sum(1) / n[ix].sum(1)
    return s.sum() / n.sum(), np.percentile(bs, [2.5, 97.5]), n.sum(), len(s)


for lab, f in (
    ('t0-8..t0-3', lambda d: -8 <= d <= -3),
    ('t0-2', lambda d: d == -2),
    ('t0-1', lambda d: d == -1),
    ('t0..t0+4', lambda d: 0 <= d <= 4),
    ('t0+5..t0+9', lambda d: 5 <= d <= 9),
    ('t0+10..t0+14', lambda d: 10 <= d <= 14),
    ('t0..t0+14', lambda d: 0 <= d <= 14),
):
    m, ci, n, nb = share(f)
    print(f'{lab:>13}: {m:.3f} [{ci[0]:.3f},{ci[1]:.3f}] images {n} bursts {nb}')
print('perched E1 pooled 0.717')
