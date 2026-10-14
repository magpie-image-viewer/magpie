# PROTOTYPE, not runtime code. eagle 2026-10-14, Gemini round-2 check. Paths are placeholders: set them for your machine.
# Label sizing from set P (HUMAN pair scale): disagreement rate q and burst-bootstrap SE of paired pacc differences.
import numpy as np, pandas as pd

S = '<MAGPIE_DATA>/_scratch'
g = pd.read_csv(S + '/rgd-spec/golden_P.csv')
fu = pd.read_csv(S + '/r1-weights/frames_u.csv')
t = fu.merge(g[['item', 'frame', 'gd_z', 'p_rgd', 'ok']], on=['item', 'frame'], how='left')
rows = []
for it, b in t.groupby('item'):
    b = b.reset_index(drop=True)
    for i in range(len(b)):
        for j in range(i + 1, len(b)):
            du = b.u_log2[i] - b.u_log2[j]
            if abs(du) <= 0.28:
                continue
            r = dict(item=it)
            for k in ('p_merged11', 'p_rgd', 'gd_z'):
                x, y = b[k][i], b[k][j]
                r[k] = (
                    np.nan
                    if not (np.isfinite(x) and np.isfinite(y))
                    else (0.5 if x == y else float((x > y) == (du < 0)))
                )
            rows.append(r)
P = pd.DataFrame(rows)
rng = np.random.default_rng(5)
for A, Bn in (('p_rgd', 'p_merged11'), ('gd_z', 'p_merged11'), ('gd_z', 'p_rgd')):
    Q = P.dropna(subset=[A, Bn])
    items = Q.item.unique()
    by = {k: Q[Q.item == k] for k in items}
    q = (Q[A] != Q[Bn]).mean()
    d = Q[A].mean() - Q[Bn].mean()
    bs = []
    for _ in range(2000):
        s = rng.choice(items, len(items))
        D = pd.concat([by[x] for x in s])
        bs.append(D[A].mean() - D[Bn].mean())
    se = np.std(bs)
    B0 = len(items)
    M = len(Q) / B0
    proj = ' '.join('B%d hw %.3f' % (B, 1.96 * se * np.sqrt(B0 / B)) for B in (10, 20, 35, 60))
    print(
        '%s vs %s: bursts %d pairs %d (%.0f/burst) q %.3f diff %+.3f SE %.4f | %s'
        % (A, Bn, B0, len(Q), M, q, d, se, proj)
    )
