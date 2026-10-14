# PROTOTYPE, not runtime code. eagle 2026-10-14, Gemini round-3 check. Paths are placeholders: set them for your machine.
# Error decomposition at ISO >= 6400 on set P (HUMAN pair scale), from D8. Also robust/weighted tile pooling variants.
import numpy as np, pandas as pd

D = 'D8_P_tiles/'
fr = pd.read_csv(D + 'frames.csv')
T = np.load(D + 'tiles_gd_4x4.npy').astype(float)
fr['iso_b'] = fr.groupby('item').iso.transform('median')


def scores(idx):
    x = np.log(np.maximum(T[idx], 0) + 0.1)
    r = x - np.nanmedian(x, 0, keepdims=True)
    Tm = np.nanmedian(T[idx], 0)  # burst-median tile detail
    w = (np.maximum(Tm, 0) + 0.1) ** 2 / (1 + 2 * np.maximum(Tm, 0))  # Gemini's inverse-variance weight
    out = {
        'full': fr.gd_full.to_numpy()[idx],
        'tmed': np.nanmedian(r, 1),
        'trim': np.sort(r, 1)[:, 4:12].mean(1),
        'wmean': np.nansum(r * w, 1) / np.nansum(w * np.isfinite(r), 1),
    }
    med = np.nanmedian(r, 1, keepdims=True)
    mad = 1.4826 * np.nanmedian(np.abs(r - med), 1, keepdims=True) + 1e-9
    keep = np.abs(r - med) <= 3 * mad
    e = np.maximum(T[idx], 0)  # energy-weighted (tile detail) hybrid after outlier drop
    out['hybrid3'] = np.nansum(np.where(keep, r * (Tm + 0.1), 0), 1) / np.nansum(np.where(keep, Tm + 0.1, 0), 1)
    keepw = keep
    inf = Tm > 0.3
    ri = np.where(inf[None, :], r, np.nan)
    out['tmed_inf'] = np.nanmedian(ri, 1) if inf.sum() >= 4 else out['full']
    out['trim_inf'] = (
        (np.nanmean(np.sort(ri, 1)[:, inf.sum() // 4 : inf.sum() - inf.sum() // 4], 1))
        if inf.sum() >= 4
        else out['full']
    )
    out['hyb_w'] = np.nansum(np.where(keepw, r * w, 0), 1) / np.nansum(np.where(keepw, w, 0), 1)
    return out, r


rows = []
for it, g in fr.groupby('item'):
    idx = g.index.to_numpy()
    sc, r = scores(idx)
    u = g.u_log2.to_numpy()
    for a in range(len(idx)):
        for b in range(a + 1, len(idx)):
            du = u[a] - u[b]
            if abs(du) <= 0.28:
                continue
            s = du < 0
            rec = dict(item=it, iso=g.iso_b.iloc[0], adu=abs(du))
            for k, v in sc.items():
                rec[k] = (
                    0.5
                    if (not np.isfinite(v[a]) or not np.isfinite(v[b]) or v[a] == v[b])
                    else float((v[a] > v[b]) == s)
                )
            vote = np.nanmean((r[a] > r[b]) == s) if True else 0
            rec['vote'] = vote
            rows.append(rec)
P = pd.DataFrame(rows)
P['band'] = np.where(P.iso < 1600, '<1600', np.where(P.iso < 6400, '1600-5000', '>=6400'))
H = P[P.band == '>=6400']
print('>=6400 pairs', len(H), 'bursts', H.item.nunique(), 'full acc %.3f' % H.full.mean())
s1 = H.adu < 0.5
print(
    '|du|<0.5: share %.3f n %d acc full %.3f; |du|>=0.5 acc %.3f'
    % (s1.mean(), s1.sum(), H.full[s1].mean(), H.full[~s1].mean())
)
sp = (H.vote > 0.25) & (H.vote < 0.75)
print(
    'split tile votes: share %.3f n %d full %.3f tmed %.3f'
    % (sp.mean(), sp.sum(), H.full[sp].mean(), H.tmed[sp].mean())
)
cl = (~s1) & ~sp
print('clear & consensus: n %d full %.3f' % (cl.sum(), H.full[cl].mean()))
for k in ("full", "tmed", "trim", "tmed_inf"):
    print(
        k,
        "tie share >=6400 %.3f all %.3f; acc on non-tie >=6400 %.3f"
        % ((H[k] == 0.5).mean(), (P[k] == 0.5).mean(), H[k][H[k] != 0.5].mean()),
    )
rng = np.random.default_rng(7)
for bname in ('all', '<1600', '1600-5000', '>=6400'):
    Q = P if bname == 'all' else P[P.band == bname]
    items = Q.item.unique()
    by = {i: Q[Q.item == i] for i in items}
    line = '%-9s n %4d full %.3f' % (bname, len(Q), Q.full.mean())
    for k in ('tmed', 'trim', 'tmed_inf', 'trim_inf'):
        d = [
            pd.concat([by[x] for x in rng.choice(items, len(items))]).pipe(lambda D: D[k].mean() - D.full.mean())
            for _ in range(1000)
        ]
        lo, hi = np.percentile(d, [2.5, 97.5])
        line += ' | %s %+.3f [%+.3f,%+.3f]' % (k, Q[k].mean() - Q.full.mean(), lo, hi)
    print(line)
