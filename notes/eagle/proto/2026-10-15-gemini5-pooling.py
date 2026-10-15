# PROTOTYPE, not runtime code. eagle 2026-10-15, Gemini round-5 check (problem 1).
# Gemini's Rule 2 (concentration-gated pooling) and its ladder claim "near-focus C = 0.625 in 100 % of pairs".
#   H = sum of the 4 largest max(T, 0) / sum of max(T, 0) over the 16 tiles (per frame; a pair uses the mean of its two)
#   C = max(share of tiles with r_a > r_b, share with r_b > r_a), r = burst-relative log tile detail (round-4 definition)
#   Rule 2: full crop if H > 0.65 or C >= 0.75, else top8.
#   top8_r: mean of the 8 largest r of the frame; top8_T: mean r over the 8 tiles with the largest burst-median T.
# Part A: set P (D8, HUMAN pair scale, the user's own picks), ISO >= 6400. Run with cwd = the data package folder.
# Part B: ladders (PHYSICAL agent-made labels, cards 1014 / 1014b, ISO 12800 and 25600, zone 576 and 288), needs the
#   Band Ladder zone cache ($MAGPIE_DATA/_scratch/bandladder/zones) and analysis-scripts/bandladder on sys.path.
import importlib.util
import os
import sys

import numpy as np
import pandas as pd

H_CUT, C_CUT = 0.65, 0.75


def readings(T, full):
    """Per-frame readings of one burst / stack. T: (frames, 16) tile detail; full: whole-crop reading."""
    x = np.log(np.maximum(T, 0) + 0.1)
    r = x - np.nanmedian(x, 0, keepdims=True)
    Tp = np.maximum(np.nan_to_num(T), 0)
    H = np.sort(Tp, 1)[:, -4:].sum(1) / np.maximum(Tp.sum(1), 1e-9)
    top_tiles = np.argsort(np.nanmedian(T, 0))[-8:]
    rr = np.where(np.isfinite(r), r, -np.inf)
    return dict(
        r=r,
        H=H,
        full=full,
        tmed=np.nanmedian(r, 1),
        top8_r=np.sort(rr, 1)[:, -8:].mean(1),
        top8_T=np.nanmean(r[:, top_tiles], 1),
    )


def pair_rows(R, i, j):
    gt = np.nanmean(R["r"][i] > R["r"][j])
    lt = np.nanmean(R["r"][j] > R["r"][i])
    C = max(gt, lt)
    H = 0.5 * (R["H"][i] + R["H"][j])
    return C, H


def score(va, vb, a_sharper):
    if not np.isfinite(va) or not np.isfinite(vb) or va == vb:
        return 0.5
    return float((va > vb) == a_sharper)


READS = ("full", "tmed", "top8_r", "top8_T")


def part_p():
    fr = pd.read_csv("D8_P_tiles/frames.csv")
    T = np.load("D8_P_tiles/tiles_gd_4x4.npy").astype(float)
    fr["iso_b"] = fr.groupby("item").iso.transform("median")
    rows = []
    for item, g in fr.groupby("item"):
        if g.iso_b.iloc[0] < 6400:
            continue
        idx = g.index.to_numpy()
        R = readings(T[idx], fr.gd_full.to_numpy()[idx])
        u = g.u_log2.to_numpy()
        for a in range(len(idx)):
            for b in range(a + 1, len(idx)):
                du = u[a] - u[b]
                if abs(du) <= 0.28:
                    continue
                C, H = pair_rows(R, a, b)
                row = dict(item=item, adu=abs(du), C=C, H=H)
                for k in READS:
                    row[k] = score(R[k][a], R[k][b], du < 0)
                use_full = (H > H_CUT) or (C >= C_CUT)
                row["rule2_r"] = row["full"] if use_full else row["top8_r"]
                row["rule2_T"] = row["full"] if use_full else row["top8_T"]
                rows.append(row)
    P = pd.DataFrame(rows)
    print("P pairs %d bursts %d; share H > %.2f: %.3f" % (len(P), P.item.nunique(), H_CUT, (P.H > H_CUT).mean()))
    split = P.C < C_CUT
    cols = list(READS) + ["rule2_r", "rule2_T"]
    for nm, m in (("all", np.ones(len(P), bool)), ("split", split), ("consensus", ~split)):
        print("  %-9s n %3d " % (nm, m.sum()) + " ".join("%s %.3f" % (k, P[k][m].mean()) for k in cols))
    rng = np.random.default_rng(11)
    items = P.item.unique()
    by = {i: P[P.item == i] for i in items}
    for k in ("tmed", "top8_r", "top8_T", "rule2_r", "rule2_T"):
        d = []
        for _ in range(2000):
            B = pd.concat([by[i] for i in rng.choice(items, len(items))])
            d.append(B[k].mean() - B.full.mean())
        print(
            "  %-8s - full %+.3f [%+.3f, %+.3f] (burst bootstrap)"
            % (k, P[k].mean() - P.full.mean(), *np.percentile(d, [2.5, 97.5]))
        )


def part_ladder(repo):
    sys.path.insert(0, os.path.join(repo, "analysis-scripts/bandladder"))
    import bl_lib as B

    spec = importlib.util.spec_from_file_location("ev", os.path.join(repo, "analysis-scripts/bandladder/03_eval.py"))
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    zd = os.path.join(os.environ["MAGPIE_DATA"], "_scratch/bandladder/zones")
    w = np.random.default_rng(0).standard_normal((416, 416))
    ghp = float(np.mean((w - B._levels(w)[1])[100:300, 100:300] ** 2))

    def tile_g(card, stem, zone, a, b):
        # same tile Green Detail as 2026-10-14-gemini3-tiles_ladder2_inf.py
        z = np.load(os.path.join(zd, card, stem + ".npz"))
        g1 = z["g1"].astype(float) - float(z["black"])
        g2 = z["g2"].astype(float) - float(z["black"])
        s = B._s_plane(g1, g2, z["delta"])
        lv = B._levels(s)
        n = s.shape[0]
        h = zone // 4
        c = slice(n // 2 - h, n // 2 + h)
        hp2 = ((s - lv[1])[c, c]) ** 2
        m = np.maximum(B._box_mean(s / 2.0, 5), 0)
        pad = (n - m.shape[0]) // 2
        mm = np.pad(m, ((pad, n - m.shape[0] - pad),) * 2, mode="edge")[c, c]
        v = ghp * 2.0 * (a * mm + b)
        e = hp2 - v
        q = e.shape[0] // 4
        t = [
            e[i * q : (i + 1) * q, j * q : (j + 1) * q].sum() / v[i * q : (i + 1) * q, j * q : (j + 1) * q].sum()
            for i in range(4)
            for j in range(4)
        ]
        return e.sum() / v.sum(), np.array(t)

    for var in ("A",):
        stacks, _ = ev.load_stacks(var)
        for zone in (576, 288):
            sts = [s for s in stacks if s["iso"] in (12800, 25600)]
            res = {k: [0.0, 0] for k in list(READS) + ["rule2_r", "rule2_T"]}
            Cs, Hs, near_frac_split = [], [], []
            for st in sts:
                g = st["g"]
                a_ = g["c"].to_numpy()
                ap, bp = float(np.median(g.raw_a_used)), float(np.median(g.raw_bg))
                FT = [tile_g(st["card"], s_, zone, ap, bp) for s_ in g["stem"]]
                R = readings(np.array([t for _, t in FT]), np.array([f for f, _ in FT]))
                i, j = ev.pair_idx(a_)
                for p, q in zip(i, j):
                    if not (a_[p] < 10 and a_[q] < 10):
                        continue
                    C, H = pair_rows(R, p, q)
                    Cs.append(C)
                    Hs.append(H)
                    sh = a_[p] < a_[q]
                    sc = {k: score(R[k][p], R[k][q], sh) for k in READS}
                    use_full = (H > H_CUT) or (C >= C_CUT)
                    sc["rule2_r"] = sc["full"] if use_full else sc["top8_r"]
                    sc["rule2_T"] = sc["full"] if use_full else sc["top8_T"]
                    for k, v in sc.items():
                        res[k][0] += v
                        res[k][1] += 1
            Cs, Hs = np.array(Cs), np.array(Hs)
            print(
                "ladder labels %s zone %d, pairs with both |c| < 10: n %d; C median %.3f, share C == 0.625 %.3f, share C < 0.75 %.3f; H median %.3f, share H > 0.65 %.3f"
                % (
                    var,
                    zone,
                    len(Cs),
                    np.median(Cs),
                    np.mean(np.isclose(Cs, 0.625)),
                    np.mean(Cs < 0.75),
                    np.median(Hs),
                    np.mean(Hs > H_CUT),
                )
            )
            print("   " + " ".join("%s %.3f" % (k, v[0] / max(v[1], 1)) for k, v in res.items()))


if __name__ == "__main__":
    part_p()
    if len(sys.argv) > 1:
        part_ladder(sys.argv[1])
