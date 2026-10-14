# PROTOTYPE, not runtime code. eagle 2026-10-15, Gemini round-4 check. Run from the data package folder.
# Problem 5: Gemini's label-free tile concordance C(k, l) on set P (HUMAN pair scale u, D8), ISO >= 6400.
# Strata by |du| (label magnitude only) x C; pair accuracy of the whole-crop reading (full) and the tile median (tmed).
import numpy as np
import pandas as pd

fr = pd.read_csv("D8_P_tiles/frames.csv")
T = np.load("D8_P_tiles/tiles_gd_4x4.npy").astype(float)
fr["iso_b"] = fr.groupby("item").iso.transform("median")


def correct(va, vb, a_sharper):
    if not np.isfinite(va) or not np.isfinite(vb) or va == vb:
        return 0.5  # a tie scores half
    return float((va > vb) == a_sharper)


rows = []
for item, g in fr.groupby("item"):
    if g.iso_b.iloc[0] < 6400:
        continue
    idx = g.index.to_numpy()
    x = np.log(np.maximum(T[idx], 0) + 0.1)
    r = x - np.nanmedian(x, 0, keepdims=True)  # burst-relative log detail per tile
    full = fr.gd_full.to_numpy()[idx]
    tmed = np.nanmedian(r, 1)
    u = g.u_log2.to_numpy()
    for a in range(len(idx)):
        for b in range(a + 1, len(idx)):
            du = u[a] - u[b]
            if abs(du) <= 0.28:
                continue
            a_sharper = du < 0  # smaller u = smaller blur = sharper
            gt = np.mean(r[a] > r[b])
            lt = np.mean(r[b] > r[a])
            rows.append(
                dict(
                    item=item,
                    adu=abs(du),
                    C=max(gt, lt),
                    C_strict=max(gt, lt) / max(gt + lt, 1e-9),
                    full=correct(full[a], full[b], a_sharper),
                    tmed=correct(tmed[a], tmed[b], a_sharper),
                )
            )
P = pd.DataFrame(rows)
print("pairs", len(P), "bursts", P.item.nunique(), "full %.3f tmed %.3f" % (P.full.mean(), P.tmed.mean()))
for cname in ("C", "C_strict"):
    print("--", cname, "(C >= 0.75 = consensus)")
    clear = P.adu >= 0.5
    cons = P[cname] >= 0.75
    for nm, m in (
        ("clear & consensus", clear & cons),
        ("clear & split", clear & ~cons),
        ("close & consensus", ~clear & cons),
        ("close & split", ~clear & ~cons),
    ):
        print(
            "%-18s n %3d share %.3f full %.3f tmed %.3f" % (nm, m.sum(), m.mean(), P.full[m].mean(), P.tmed[m].mean())
        )
# Burst bootstrap of tmed - full per stratum (C as Gemini defined it)
rng = np.random.default_rng(11)
items = P.item.unique()
clear = P.adu >= 0.5
cons = P.C >= 0.75
for nm, m in (("clear & consensus", clear & cons), ("clear & split", clear & ~cons), ("all split", ~cons)):
    S = P[m]
    by = {i: S[S.item == i] for i in items}
    d = []
    for _ in range(2000):
        B = pd.concat([by[i] for i in rng.choice(items, len(items))])
        d.append(B.tmed.mean() - B.full.mean())
    lo, hi = np.percentile(d, [2.5, 97.5])
    print("%-18s tmed - full %+.3f [%+.3f, %+.3f] n %d" % (nm, S.tmed.mean() - S.full.mean(), lo, hi, len(S)))
